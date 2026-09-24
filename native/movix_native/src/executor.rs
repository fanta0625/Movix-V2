//! Bounded Rust video execution engine for Program Preview.
//!
//! The executor consumes resolved video demands (video identity, exact sample
//! time and media observation revision derived from the Program execution
//! window by `movix.app`) and owns this batch's runtime work:
//!
//! * source-session reuse with an explicit session budget,
//! * the latest-wins authoritative task,
//! * the bounded same-source speculative slot with exact-demand promotion,
//! * cooperative cancellation of the active decode.
//!
//! It never interprets Project/Timeline, never chooses contributions or source
//! mapping, and never touches Python/Qt objects.  Task validity (generation,
//! media revision, exact demand identity) is owned here; the UI delivery serial
//! and final stale-result defence remain in the Qt bridge.

use std::collections::{HashMap, VecDeque};
use std::sync::atomic::{AtomicBool, AtomicUsize, Ordering};
use std::sync::{Arc, Condvar, Mutex};
use std::thread::{self, JoinHandle};

use pyo3::prelude::*;

use crate::rational::Rational;
use crate::session::{DecodeError, VideoSourceSession};

/// Maximum number of simultaneously retained source sessions.
///
/// This batch keeps the current single-active-source semantics: sequential
/// demands of one strictly bound source reuse the open session, while a hard
/// cut or media revision change evicts the previous one.  The budget stays
/// explicit and does not grow with playback length.
pub const MAX_SESSIONS: usize = 1;
/// Byte ceiling for the single retained speculative frame.
pub const MAX_SPECULATIVE_BYTES: usize = 96 * 1024 * 1024;
/// Bound on queued deliveries so a slow bridge cannot grow memory.
pub const MAX_DELIVERIES: usize = 8;

/// One resolved video demand derived from the Program execution window.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct WindowVideoContribution {
    pub clip_id: String,
    pub asset_id: String,
    pub stream_id: String,
    pub timeline_start: Rational,
    pub timeline_duration: Rational,
    pub media_path: String,
    pub container_stream_index: i64,
    pub format_stream_id: Option<i64>,
    pub binding_kind: String,
    pub media_revision: i64,
}

impl WindowVideoContribution {
    pub fn source_identity(&self) -> SourceIdentity {
        SourceIdentity {
            media_path: self.media_path.clone(),
            container_stream_index: self.container_stream_index,
            format_stream_id: self.format_stream_id,
            binding_kind: self.binding_kind.clone(),
            source_revision: self.media_revision,
        }
    }

    pub fn contains_program_time(&self, time: Rational) -> bool {
        let end = Rational::from_i128(
            self.timeline_start.num as i128 * self.timeline_duration.den as i128
                + self.timeline_duration.num as i128 * self.timeline_start.den as i128,
            self.timeline_start.den as i128 * self.timeline_duration.den as i128,
        );
        time.cmp_to(&self.timeline_start) != std::cmp::Ordering::Less
            && time.cmp_to(&end) == std::cmp::Ordering::Less
    }
}

#[derive(Clone, PartialEq, Eq, Hash)]
pub struct SourceIdentity {
    pub media_path: String,
    pub container_stream_index: i64,
    pub format_stream_id: Option<i64>,
    pub binding_kind: String,
    pub source_revision: i64,
}

/// One exact sample demand derived from the Program execution window.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct VideoDemand {
    pub contribution: Arc<WindowVideoContribution>,
    pub generation: i64,
    pub timeline_id: String,
    pub program_time: Rational,
    pub source_time: Rational,
    pub sample_time: Rational,
    pub source_frame: Option<i64>,
}

impl VideoDemand {
    #[inline]
    pub fn clip_id(&self) -> &str {
        &self.contribution.clip_id
    }

    #[inline]
    pub fn asset_id(&self) -> &str {
        &self.contribution.asset_id
    }

    #[inline]
    pub fn stream_id(&self) -> &str {
        &self.contribution.stream_id
    }

    #[inline]
    pub fn media_path(&self) -> &str {
        &self.contribution.media_path
    }

    #[inline]
    pub fn container_stream_index(&self) -> i64 {
        self.contribution.container_stream_index
    }

    #[inline]
    pub fn format_stream_id(&self) -> Option<i64> {
        self.contribution.format_stream_id
    }

    #[inline]
    pub fn binding_kind(&self) -> &str {
        &self.contribution.binding_kind
    }

    #[inline]
    pub fn source_revision(&self) -> i64 {
        self.contribution.media_revision
    }

    #[inline]
    pub fn source_identity(&self) -> SourceIdentity {
        self.contribution.source_identity()
    }
}


pub struct FrameData {
    pub presentation: Rational,
    pub width: u32,
    pub height: u32,
    pub line_size: usize,
    pub payload: Vec<u8>,
}

/// One completed delivery for the Qt bridge.
pub enum Delivery {
    Frame {
        serial: i64,
        promoted: bool,
        presentation: Rational,
        width: u32,
        height: u32,
        line_size: usize,
        payload: Vec<u8>,
    },
    Error {
        serial: i64,
        code: String,
        message: String,
    },
    Finished {
        serial: i64,
        cancelled: bool,
    },
}

struct Task {
    demand: VideoDemand,
    serial: i64,
    token: u64,
    authoritative: bool,
}

struct SpeculativeSlot {
    demand: VideoDemand,
    frame: FrameData,
}

struct State {
    authoritative: Option<Task>,
    speculative: Option<Task>,
    speculative_slot: Option<SpeculativeSlot>,
    deliveries: VecDeque<Delivery>,
    cancel_below: i64,
    latest_serial: i64,
    prefetch_token: u64,
    closed: bool,
}

impl State {
    fn new() -> Self {
        State {
            authoritative: None,
            speculative: None,
            speculative_slot: None,
            deliveries: VecDeque::new(),
            cancel_below: 0,
            latest_serial: 0,
            prefetch_token: 0,
            closed: false,
        }
    }

    fn submit(&mut self, demand: VideoDemand, serial: i64) {
        if self.closed {
            return;
        }
        self.latest_serial = serial;
        // A new authoritative request invalidates any *queued* lookahead; a
        // completed speculative slot survives only as a promotion candidate.
        self.speculative = None;
        self.prefetch_token += 1;
        self.authoritative = Some(Task {
            demand,
            serial,
            token: 0,
            authoritative: true,
        });
    }

    fn prefetch(&mut self, demand: VideoDemand, serial: i64) {
        if self.closed || serial != self.latest_serial {
            return;
        }
        self.prefetch_token += 1;
        // A replacement lookahead invalidates the completed slot it replaces
        // before that stale result could ever be promoted.
        let replaces_slot = self
            .speculative_slot
            .as_ref()
            .map(|slot| slot.demand != demand)
            .unwrap_or(false);
        if replaces_slot {
            self.speculative_slot = None;
        }
        self.speculative = Some(Task {
            demand,
            serial,
            token: self.prefetch_token,
            authoritative: false,
        });
    }

    fn cancel(&mut self, generation: i64) {
        if generation > self.cancel_below {
            self.cancel_below = generation;
        }
        if let Some(task) = &self.speculative {
            if task.demand.generation <= self.cancel_below {
                self.speculative = None;
                self.prefetch_token += 1;
            }
        }
        if let Some(slot) = &self.speculative_slot {
            if slot.demand.generation <= self.cancel_below {
                self.speculative_slot = None;
            }
        }
    }

    fn close(&mut self) {
        self.closed = true;
        self.authoritative = None;
        self.speculative = None;
        self.speculative_slot = None;
        self.deliveries.clear();
    }

    fn push(&mut self, delivery: Delivery) {
        if self.deliveries.len() >= MAX_DELIVERIES {
            self.deliveries.pop_front();
        }
        self.deliveries.push_back(delivery);
    }

    fn take_promotable(&mut self, demand: &VideoDemand) -> Option<FrameData> {
        let matches = self
            .speculative_slot
            .as_ref()
            .map(|slot| &slot.demand == demand)
            .unwrap_or(false);
        if matches {
            return self.speculative_slot.take().map(|slot| slot.frame);
        }
        None
    }

    fn store_speculative(&mut self, demand: VideoDemand, frame: FrameData) {
        if self.closed || frame.payload.len() > MAX_SPECULATIVE_BYTES {
            return;
        }
        self.speculative_slot = Some(SpeculativeSlot { demand, frame });
    }
}

struct Shared {
    state: Mutex<State>,
    condvar: Condvar,
    cancel_flag: Arc<AtomicBool>,
    forward_window: Rational,
    retained_sessions: AtomicUsize,
    sessions_opened: AtomicUsize,
}

/// A live executor worker.  Dropping/closing it stops the worker thread.
pub struct VideoExecutor {
    shared: Arc<Shared>,
    worker: Mutex<Option<JoinHandle<()>>>,
}

impl VideoExecutor {
    pub fn new(forward_window: Rational) -> Self {
        let shared = Arc::new(Shared {
            state: Mutex::new(State::new()),
            condvar: Condvar::new(),
            cancel_flag: Arc::new(AtomicBool::new(false)),
            forward_window,
            retained_sessions: AtomicUsize::new(0),
            sessions_opened: AtomicUsize::new(0),
        });
        let worker_shared = Arc::clone(&shared);
        let worker = thread::spawn(move || worker_loop(worker_shared));
        VideoExecutor {
            shared,
            worker: Mutex::new(Some(worker)),
        }
    }

    pub fn submit(&self, demand: VideoDemand, serial: i64) {
        {
            let mut state = self.shared.state.lock().unwrap();
            state.submit(demand, serial);
        }
        self.shared.cancel_flag.store(false, Ordering::SeqCst);
        self.shared.condvar.notify_all();
    }

    pub fn prefetch(&self, demand: VideoDemand, serial: i64) {
        {
            let mut state = self.shared.state.lock().unwrap();
            state.prefetch(demand, serial);
        }
        self.shared.condvar.notify_all();
    }

    pub fn cancel(&self, generation: i64) {
        {
            let mut state = self.shared.state.lock().unwrap();
            state.cancel(generation);
        }
        // Interrupt a blocking read/seek that the host thread is running.
        self.shared.cancel_flag.store(true, Ordering::SeqCst);
        self.shared.condvar.notify_all();
    }

    /// Signal `close` without blocking.  The caller must release the GIL
    /// before :meth:`join` so a worker blocked attaching to the interpreter
    /// cannot deadlock against the closing thread.
    pub fn signal_close(&self) {
        {
            let mut state = self.shared.state.lock().unwrap();
            state.close();
        }
        self.shared.cancel_flag.store(true, Ordering::SeqCst);
        self.shared.condvar.notify_all();
    }

    pub fn join(&self) {
        let worker = self.worker.lock().unwrap().take();
        if let Some(handle) = worker {
            let _ = handle.join();
        }
    }

    /// Block until the next delivery is ready, releasing the Python GIL while
    /// waiting.  Returns `None` only after `close`.
    pub fn run_next(&self, py: Python<'_>) -> Option<Delivery> {
        py.detach(|| {
            let mut state = self.shared.state.lock().unwrap();
            loop {
                if let Some(delivery) = state.deliveries.pop_front() {
                    return Some(delivery);
                }
                if state.closed {
                    return None;
                }
                state = self.shared.condvar.wait(state).unwrap();
            }
        })
    }

    pub fn is_closed(&self) -> bool {
        self.shared.state.lock().unwrap().closed
    }

    pub fn retained_speculative(&self) -> usize {
        usize::from(
            self.shared
                .state
                .lock()
                .unwrap()
                .speculative_slot
                .is_some(),
        )
    }

    pub fn retained_sessions(&self) -> usize {
        self.shared.retained_sessions.load(Ordering::SeqCst)
    }

    pub fn sessions_opened(&self) -> usize {
        self.shared.sessions_opened.load(Ordering::SeqCst)
    }
}

fn is_task_superseded(shared: &Shared, task: &Task) -> bool {
    let state = shared.state.lock().unwrap();
    if state.closed || task.demand.generation <= state.cancel_below {
        return true;
    }
    if task.authoritative {
        task.serial != state.latest_serial
    } else {
        task.token != state.prefetch_token || task.serial != state.latest_serial
    }
}

fn next_task(shared: &Shared) -> Option<Task> {
    let mut state = shared.state.lock().unwrap();
    loop {
        if state.closed {
            return None;
        }
        if let Some(task) = state.authoritative.take() {
            return Some(task);
        }
        if let Some(task) = state.speculative.take() {
            return Some(task);
        }
        state = shared.condvar.wait(state).unwrap();
    }
}

fn push_delivery(shared: &Shared, delivery: Delivery) {
    {
        let mut state = shared.state.lock().unwrap();
        state.push(delivery);
    }
    shared.condvar.notify_all();
}

fn worker_loop(shared: Arc<Shared>) {
    let mut sessions: HashMap<SourceIdentity, VideoSourceSession> = HashMap::new();
    let mut order: VecDeque<SourceIdentity> = VecDeque::new();
    while let Some(task) = next_task(&shared) {
        if is_task_superseded(&shared, &task) {
            if task.authoritative {
                push_delivery(
                    &shared,
                    Delivery::Finished {
                        serial: task.serial,
                        cancelled: true,
                    },
                );
            }
            continue;
        }
        if task.authoritative {
            let promoted = {
                let mut state = shared.state.lock().unwrap();
                state.take_promotable(&task.demand)
            };
            if let Some(frame) = promoted {
                push_delivery(
                    &shared,
                    Delivery::Frame {
                        serial: task.serial,
                        promoted: true,
                        presentation: frame.presentation,
                        width: frame.width,
                        height: frame.height,
                        line_size: frame.line_size,
                        payload: frame.payload,
                    },
                );
                push_delivery(
                    &shared,
                    Delivery::Finished {
                        serial: task.serial,
                        cancelled: false,
                    },
                );
                continue;
            }
        }
        match decode_task(&shared, &mut sessions, &mut order, &task) {
            Ok(frame) => {
                if task.authoritative {
                    push_delivery(
                        &shared,
                        Delivery::Frame {
                            serial: task.serial,
                            promoted: false,
                            presentation: frame.presentation,
                            width: frame.width,
                            height: frame.height,
                            line_size: frame.line_size,
                            payload: frame.payload,
                        },
                    );
                    push_delivery(
                        &shared,
                        Delivery::Finished {
                            serial: task.serial,
                            cancelled: is_task_superseded(&shared, &task),
                        },
                    );
                } else if !is_task_superseded(&shared, &task) {
                    shared
                        .state
                        .lock()
                        .unwrap()
                        .store_speculative(task.demand.clone(), frame);
                }
            }
            Err(DecodeError::Cancelled) => {
                if task.authoritative {
                    push_delivery(
                        &shared,
                        Delivery::Finished {
                            serial: task.serial,
                            cancelled: true,
                        },
                    );
                }
            }
            Err(error) => {
                if task.authoritative {
                    push_delivery(
                        &shared,
                        Delivery::Error {
                            serial: task.serial,
                            code: error.code().to_string(),
                            message: error.message(),
                        },
                    );
                    push_delivery(
                        &shared,
                        Delivery::Finished {
                            serial: task.serial,
                            cancelled: true,
                        },
                    );
                }
            }
        }
    }
    sessions.clear();
    shared.retained_sessions.store(0, Ordering::SeqCst);
}

fn decode_task(
    shared: &Shared,
    sessions: &mut HashMap<SourceIdentity, VideoSourceSession>,
    order: &mut VecDeque<SourceIdentity>,
    task: &Task,
) -> Result<FrameData, DecodeError> {
    if task.demand.binding_kind().is_empty() {
        return Err(DecodeError::BindingMissing);
    }
    let identity = task.demand.source_identity();
    if !sessions.contains_key(&identity) {
        while sessions.len() >= MAX_SESSIONS {
            match order.pop_front() {
                Some(oldest) => {
                    sessions.remove(&oldest);
                }
                None => break,
            }
        }
        let session = VideoSourceSession::open(
            task.demand.media_path(),
            task.demand.container_stream_index(),
            task.demand.binding_kind(),
            task.demand.format_stream_id(),
            shared.forward_window,
            Some(Arc::clone(&shared.cancel_flag)),
        )?;
        sessions.insert(identity.clone(), session);
        order.push_back(identity.clone());
        shared.sessions_opened.fetch_add(1, Ordering::SeqCst);
        shared
            .retained_sessions
            .store(sessions.len(), Ordering::SeqCst);
    } else if let Some(position) = order.iter().position(|key| key == &identity) {
        order.remove(position);
        order.push_back(identity.clone());
    }
    shared.cancel_flag.store(false, Ordering::SeqCst);
    // Reset the previous interrupt before a new decode: only a cancel that
    // arrives after this point may abort it.
    let session = sessions.get_mut(&identity).expect("session inserted above");
    let decode_result = Python::attach(|py| {
        let cancel_flag = Arc::clone(&shared.cancel_flag);
        let task_ref = task;
        let shared_ref = shared;
        let mut cancel = move |_py: Python<'_>| -> bool {
            if cancel_flag.load(Ordering::SeqCst) {
                return true;
            }
            is_task_superseded(shared_ref, task_ref)
        };
        session.decode_at(
            py,
            task.demand.sample_time,
            task.demand.generation,
            &mut cancel,
        )
    });
    decode_result.map(|frame| FrameData {
        presentation: frame.presentation,
        width: frame.width,
        height: frame.height,
        line_size: frame.line_size,
        payload: frame.payload,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

        fn contribution(asset: &str, revision: i64) -> Arc<WindowVideoContribution> {
        Arc::new(WindowVideoContribution {
            clip_id: format!("clip-{asset}"),
            asset_id: asset.to_string(),
            stream_id: "video".to_string(),
            timeline_start: Rational::new(0, 25),
            timeline_duration: Rational::new(100, 25),
            media_path: format!("/media/{asset}.mp4"),
            container_stream_index: 0,
            format_stream_id: Some(0),
            binding_kind: "video".to_string(),
            media_revision: revision,
        })
    }

    fn demand(generation: i64, asset: &str, timeline_num: i64) -> VideoDemand {
        VideoDemand {
            contribution: contribution(asset, 1),
            generation,
            timeline_id: "timeline".to_string(),
            program_time: Rational::new(timeline_num, 25),
            source_time: Rational::new(timeline_num, 25),
            sample_time: Rational::new(timeline_num, 25),
            source_frame: Some(timeline_num),
        }
    }

    fn frame(marker: u8) -> FrameData {
        FrameData {
            presentation: Rational::new(0, 1),
            width: 1,
            height: 1,
            line_size: 3,
            payload: vec![marker, marker, marker],
        }
    }

    #[test]
    fn submit_keeps_only_the_latest_authoritative_task() {
        let mut state = State::new();
        state.submit(demand(1, "a", 0), 1);
        state.submit(demand(1, "a", 1), 2);
        let task = state.authoritative.take().expect("authoritative");
        assert_eq!(task.serial, 2);
        assert_eq!(task.demand.program_time, Rational::new(1, 25));
    }

    #[test]
    fn submit_invalidates_a_queued_speculative_task() {
        let mut state = State::new();
        state.submit(demand(1, "a", 0), 1);
        state.prefetch(demand(1, "a", 1), 1);
        assert!(state.speculative.is_some());
        state.submit(demand(1, "a", 0), 2);
        assert!(state.speculative.is_none());
        assert_eq!(state.latest_serial, 2);
    }

    #[test]
    fn prefetch_requires_the_live_serial() {
        let mut state = State::new();
        state.submit(demand(1, "a", 0), 1);
        state.prefetch(demand(1, "a", 1), 0);
        assert!(state.speculative.is_none());
        state.prefetch(demand(1, "a", 1), 1);
        assert!(state.speculative.is_some());
    }

    #[test]
    fn cancel_drops_speculative_at_or_below_the_floor() {
        let mut state = State::new();
        state.submit(demand(3, "a", 0), 1);
        state.prefetch(demand(3, "a", 1), 1);
        state.store_speculative(demand(3, "a", 1), frame(1));
        state.cancel(3);
        assert!(state.speculative.is_none());
        assert!(state.speculative_slot.is_none());
        assert_eq!(state.cancel_below, 3);
    }

    #[test]
    fn close_clears_all_pending_work() {
        let mut state = State::new();
        state.submit(demand(1, "a", 0), 1);
        state.prefetch(demand(1, "a", 1), 1);
        state.store_speculative(demand(1, "a", 1), frame(1));
        state.push(Delivery::Finished {
            serial: 1,
            cancelled: false,
        });
        state.close();
        assert!(state.closed);
        assert!(state.authoritative.is_none());
        assert!(state.speculative.is_none());
        assert!(state.speculative_slot.is_none());
        assert!(state.deliveries.is_empty());
    }

    #[test]
    fn deliveries_are_bounded() {
        let mut state = State::new();
        for serial in 0..(MAX_DELIVERIES as i64 + 5) {
            state.push(Delivery::Finished {
                serial,
                cancelled: false,
            });
        }
        assert_eq!(state.deliveries.len(), MAX_DELIVERIES);
        let first = state.deliveries.front().unwrap();
        match first {
            Delivery::Finished { serial, .. } => assert_eq!(*serial, 5),
            _ => panic!("unexpected delivery"),
        }
    }

    #[test]
    fn exact_demand_match_is_required_for_promotion() {
        let base = demand(1, "a", 0);
        assert_eq!(base, demand(1, "a", 0));
        assert_ne!(base, demand(2, "a", 0));
        assert_ne!(base, demand(1, "b", 0));
        assert_ne!(base, demand(1, "a", 1));
    }

    #[test]
    fn promotion_takes_only_an_exact_match() {
        let mut state = State::new();
        state.store_speculative(demand(1, "a", 1), frame(9));
        assert!(state.take_promotable(&demand(1, "a", 2)).is_none());
        assert!(state.speculative_slot.is_some());
        let promoted = state.take_promotable(&demand(1, "a", 1)).expect("promote");
        assert_eq!(promoted.payload, vec![9, 9, 9]);
        assert!(state.speculative_slot.is_none());
    }

    #[test]
    fn replacement_prefetch_clears_a_different_completed_slot() {
        let mut state = State::new();
        state.submit(demand(1, "a", 0), 1);
        state.store_speculative(demand(1, "a", 1), frame(1));
        state.prefetch(demand(1, "a", 2), 1);
        assert!(state.speculative_slot.is_none());
        // A repeated identical lookahead keeps the completed slot.
        state.store_speculative(demand(1, "a", 2), frame(2));
        state.prefetch(demand(1, "a", 2), 1);
        assert!(state.speculative_slot.is_some());
    }

    #[test]
    fn oversized_speculative_frame_is_dropped() {
        let mut state = State::new();
        let mut big = frame(1);
        big.payload = vec![0; MAX_SPECULATIVE_BYTES + 1];
        state.store_speculative(demand(1, "a", 1), big);
        assert!(state.speculative_slot.is_none());
    }

    fn shared_state() -> Shared {
        Shared {
            state: Mutex::new(State::new()),
            condvar: Condvar::new(),
            cancel_flag: Arc::new(AtomicBool::new(false)),
            forward_window: Rational::new(1, 1),
            retained_sessions: AtomicUsize::new(0),
            sessions_opened: AtomicUsize::new(0),
        }
    }

    fn task(serial: i64, authoritative: bool) -> Task {
        Task {
            demand: demand(1, "a", serial),
            serial,
            token: 0,
            authoritative,
        }
    }

    #[test]
    fn newer_serial_supersedes_an_in_flight_authoritative_task() {
        let shared = shared_state();
        let in_flight = task(1, true);
        shared.state.lock().unwrap().latest_serial = 1;
        assert!(!is_task_superseded(&shared, &in_flight));
        shared.state.lock().unwrap().latest_serial = 2;
        assert!(is_task_superseded(&shared, &in_flight));
    }

    #[test]
    fn cancel_floor_supersedes_at_or_below_it() {
        let shared = shared_state();
        let in_flight = task(1, true);
        shared.state.lock().unwrap().cancel_below = 1;
        assert!(is_task_superseded(&shared, &in_flight));
    }

    #[test]
    fn speculative_task_is_superseded_when_its_token_changes() {
        let shared = shared_state();
        {
            let mut state = shared.state.lock().unwrap();
            state.latest_serial = 5;
            state.prefetch_token = 3;
        }
        let spec = Task {
            demand: demand(1, "a", 1),
            serial: 5,
            token: 3,
            authoritative: false,
        };
        assert!(!is_task_superseded(&shared, &spec));
        shared.state.lock().unwrap().prefetch_token = 4;
        assert!(is_task_superseded(&shared, &spec));
    }

    #[test]
    fn close_supersedes_every_task() {
        let shared = shared_state();
        let in_flight = task(1, true);
        shared.state.lock().unwrap().close();
        assert!(is_task_superseded(&shared, &in_flight));
    }

    #[test]
    fn promotion_requires_exact_window_contribution_and_sample_match() {
        let mut state = State::new();
        let target = demand(1, "a", 1);
        state.store_speculative(target.clone(), frame(42));

        assert!(state.take_promotable(&demand(1, "b", 1)).is_none());
        assert!(state.take_promotable(&demand(2, "a", 1)).is_none());
        assert!(state.take_promotable(&demand(1, "a", 2)).is_none());

        let diff_rev = VideoDemand {
            contribution: contribution("a", 2),
            generation: 1,
            timeline_id: "timeline".to_string(),
            program_time: Rational::new(1, 25),
            source_time: Rational::new(1, 25),
            sample_time: Rational::new(1, 25),
            source_frame: Some(1),
        };
        assert!(state.take_promotable(&diff_rev).is_none());

        let promoted = state.take_promotable(&target).expect("promoted");
        assert_eq!(promoted.payload, vec![42, 42, 42]);
        assert!(state.speculative_slot.is_none());
    }

    #[test]
    fn window_video_contribution_contains_program_time_bounds() {
        let contrib = contribution("a", 1);
        assert!(contrib.contains_program_time(Rational::new(0, 25)));
        assert!(contrib.contains_program_time(Rational::new(50, 25)));
        assert!(contrib.contains_program_time(Rational::new(99, 25)));
        assert!(!contrib.contains_program_time(Rational::new(100, 25)));
        assert!(!contrib.contains_program_time(Rational::new(-1, 25)));
    }
}
