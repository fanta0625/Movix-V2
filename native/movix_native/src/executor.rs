//! Bounded Rust video execution engine for Program Preview.
//!
//! The executor consumes resolved video demands (video identity, exact sample
//! time and media observation revision derived from the Program execution
//! window by `movix.app`) and owns this batch's runtime work:
//!
//! * multi-source session reuse with an explicit session budget and eviction,
//! * the latest-wins authoritative task,
//! * a bounded same-source lookahead slot and a bounded cross-source cut
//!   prewarm with exact-demand promotion,
//! * cooperative cancellation of the active decode.
//!
//! It never interprets Project/Timeline, never chooses contributions or source
//! mapping, and never touches Python/Qt objects.  Task validity (generation,
//! media revision, exact demand identity) is owned here; the UI delivery serial
//! and final stale-result defence remain in the Qt bridge.
//!
//! Two distinct equality rules are intentional and must not be merged:
//!
//! * **session reuse** keys on the physical `SourceIdentity` (media path,
//!   stream index, format stream id, binding kind, media revision), so two
//!   clips that share one file reuse one session, while a different binding or
//!   a different media observation revision opens a new one;
//! * **speculative promotion** requires the whole `VideoDemand` to match
//!   exactly (source identity plus generation, Program/source/sample time and
//!   the Program contribution), so only the authoritative demand that was
//!   prewarmed may consume the cached frame.

use std::collections::{HashMap, VecDeque};
use std::sync::atomic::{AtomicBool, AtomicUsize, Ordering};
use std::sync::{Arc, Condvar, Mutex};
use std::thread::{self, JoinHandle};

use pyo3::prelude::*;

use crate::rational::Rational;
use crate::session::{DecodeError, VideoSourceSession};

/// Maximum number of simultaneously retained physical source sessions.
///
/// One session serves the authoritative/lookahead source, one serves the
/// cross-source cut prewarm target.  A hard cut or media revision change
/// evicts the least-recently-used session that is not the pinned authoritative
/// source; the budget never grows with playback length.
pub const MAX_SESSIONS: usize = 2;
/// Per-frame byte ceiling for a retained speculative frame.
pub const MAX_SPECULATIVE_BYTES: usize = 96 * 1024 * 1024;
/// Total byte ceiling across all retained speculative frames.
pub const MAX_SPECULATIVE_TOTAL_BYTES: usize = 192 * 1024 * 1024;
/// Maximum number of retained speculative frames (one lookahead, one prewarm).
pub const MAX_SPECULATIVE_SLOTS: usize = 2;
/// Bound on queued deliveries so a slow bridge cannot grow memory.
pub const MAX_DELIVERIES: usize = 8;

/// One resolved video demand derived from the Program execution window.
///
/// The contribution also carries the Core-issued video display transform, so
/// the executor can produce the final display-oriented Program frame without
/// the Qt boundary re-interpreting Program display semantics.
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
    pub mirrored_horizontally: bool,
    pub rotation_degrees_cw: i64,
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

/// Physical source identity used for session reuse.
#[derive(Debug, Clone, PartialEq, Eq, Hash)]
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

impl FrameData {
    fn byte_len(&self) -> usize {
        self.payload.len()
    }
}

/// Produce the final display-oriented Program frame from one decoded RGB24
/// frame.
///
/// The Core `VideoDisplayTransform` is applied here, in the executor that owns
/// the final CPU picture, using the documented order: horizontal mirror first,
/// then clockwise rotation.  The returned frame is tightly packed (rows are
/// `width * 3` bytes) and 90/270 degree rotation swaps the frame dimensions.
/// This is the single CPU presentation path for the first production
/// milestone; the RGB24 shape is not a long-term cross-language contract.
fn finalize_frame(
    frame: FrameData,
    mirrored_horizontally: bool,
    rotation_degrees_cw: i64,
) -> Result<FrameData, DecodeError> {
    if !mirrored_horizontally && rotation_degrees_cw == 0 {
        return Ok(frame);
    }
    if !matches!(rotation_degrees_cw, 0 | 90 | 180 | 270) {
        return Err(DecodeError::ImageConversionFailed {
            detail: format!(
                "Video rotation must be one of 0, 90, 180, or 270 degrees: {rotation_degrees_cw}"
            ),
        });
    }
    let width = frame.width as usize;
    let height = frame.height as usize;
    let stride = frame.line_size;
    if stride < width * 3 || frame.payload.len() < stride * height {
        return Err(DecodeError::ImageConversionFailed {
            detail: "Decoded RGB24 frame has an invalid layout".to_string(),
        });
    }
    // Tight, top-down RGB24 rows independent of the decoder stride.
    let row_bytes = width * 3;
    let mut pixels = vec![0u8; row_bytes * height];
    for y in 0..height {
        let source = &frame.payload[y * stride..y * stride + row_bytes];
        pixels[y * row_bytes..(y + 1) * row_bytes].copy_from_slice(source);
    }
    if mirrored_horizontally {
        for y in 0..height {
            let row = &mut pixels[y * row_bytes..(y + 1) * row_bytes];
            for x in 0..width / 2 {
                let left = x * 3;
                let right = (width - 1 - x) * 3;
                for channel in 0..3 {
                    row.swap(left + channel, right + channel);
                }
            }
        }
    }
    let (out_width, out_height) = match rotation_degrees_cw {
        90 | 270 => (height, width),
        _ => (width, height),
    };
    let out_row_bytes = out_width * 3;
    let mut output = vec![0u8; out_row_bytes * out_height];
    match rotation_degrees_cw {
        0 => output.copy_from_slice(&pixels),
        90 => {
            for out_y in 0..out_height {
                for out_x in 0..out_width {
                    let source = (height - 1 - out_x) * row_bytes + out_y * 3;
                    let target = out_y * out_row_bytes + out_x * 3;
                    output[target..target + 3].copy_from_slice(&pixels[source..source + 3]);
                }
            }
        }
        180 => {
            for index in 0..width * height {
                let source = (width * height - 1 - index) * 3;
                let target = index * 3;
                output[target..target + 3].copy_from_slice(&pixels[source..source + 3]);
            }
        }
        270 => {
            for out_y in 0..out_height {
                for out_x in 0..out_width {
                    let source = out_x * row_bytes + (width - 1 - out_y) * 3;
                    let target = out_y * out_row_bytes + out_x * 3;
                    output[target..target + 3].copy_from_slice(&pixels[source..source + 3]);
                }
            }
        }
        _ => unreachable!("rotation was validated above"),
    }
    Ok(FrameData {
        presentation: frame.presentation,
        width: out_width as u32,
        height: out_height as u32,
        line_size: out_row_bytes,
        payload: output,
    })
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

/// The scheduling lane of a task.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum TaskKind {
    /// The single latest-wins authoritative demand; the only frame path to the
    /// panel.
    Authoritative,
    /// The same-source next-frame lookahead; speculative, never delivered.
    Lookahead,
    /// The cross-source cut-point prewarm; speculative, never delivered.
    Prewarm,
}

impl TaskKind {
    #[inline]
    pub fn is_authoritative(self) -> bool {
        matches!(self, TaskKind::Authoritative)
    }
}

/// Why an in-flight speculative task stopped before it produced a frame.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum SpeculativeStop {
    /// The task is no longer valid (replaced, cleared, cancelled, closed or a
    /// newer generation): the result must be dropped.
    Superseded,
    /// The task is still valid but a newer authoritative demand is waiting:
    /// requeue the cut target and resume it after the authoritative frame.
    Yield,
}

struct Task {
    demand: VideoDemand,
    serial: i64,
    token: u64,
    kind: TaskKind,
}

struct SpeculativeSlot {
    demand: VideoDemand,
    frame: FrameData,
    kind: TaskKind,
}

struct State {
    authoritative: Option<Task>,
    lookahead: Option<Task>,
    prewarm: Option<Task>,
    slots: Vec<SpeculativeSlot>,
    deliveries: VecDeque<Delivery>,
    cancel_below: i64,
    latest_serial: i64,
    lookahead_token: u64,
    prewarm_token: u64,
    /// Last issued lookahead target; keeps a completed slot promotable after
    /// the worker has taken (and finished) the queued task.
    lookahead_demand: Option<VideoDemand>,
    /// Last issued prewarm target; survives steady authoritative submits and
    /// the worker taking the task.
    prewarm_demand: Option<VideoDemand>,
    pinned_source: Option<SourceIdentity>,
    /// Authoritative frames promoted from a cross-source cut prewarm slot.
    promoted_prewarms: u64,
    closed: bool,
}

impl State {
    fn new() -> Self {
        State {
            authoritative: None,
            lookahead: None,
            prewarm: None,
            slots: Vec::new(),
            deliveries: VecDeque::new(),
            cancel_below: 0,
            latest_serial: 0,
            lookahead_token: 0,
            prewarm_token: 0,
            lookahead_demand: None,
            prewarm_demand: None,
            pinned_source: None,
            promoted_prewarms: 0,
            closed: false,
        }
    }

    fn submit(&mut self, demand: VideoDemand, serial: i64) {
        if self.closed {
            return;
        }
        self.latest_serial = serial;
        self.pinned_source = Some(demand.source_identity());
        // A new authoritative request invalidates any *queued* same-source
        // lookahead; completed speculative slots survive as promotion
        // candidates.  The cut prewarm is intentionally left queued: it is a
        // bounded best-effort future decode that must survive the steady
        // authoritative frames until its exact demand arrives, it is replaced
        // or it is cancelled.
        self.lookahead = None;
        self.lookahead_token += 1;
        self.authoritative = Some(Task {
            demand,
            serial,
            token: 0,
            kind: TaskKind::Authoritative,
        });
    }

    fn prefetch(&mut self, demand: VideoDemand, serial: i64) {
        if self.closed || serial != self.latest_serial {
            return;
        }
        self.lookahead_token += 1;
        self.lookahead_demand = Some(demand.clone());
        self.lookahead = Some(Task {
            demand,
            serial,
            token: self.lookahead_token,
            kind: TaskKind::Lookahead,
        });
        // A replaced lookahead invalidates a completed slot for the old target
        // before it could ever be promoted; a prewarm slot is untouched.
        self.prune_slots();
    }

    /// Set or clear the cross-source cut prewarm target.
    ///
    /// Unlike the same-source lookahead the prewarm is not tied to the latest
    /// authoritative serial; it is valid while its token is current and its
    /// generation is above the cancel floor.  Passing `None` clears it.
    fn set_prewarm(&mut self, demand: Option<VideoDemand>) {
        if self.closed {
            return;
        }
        self.prewarm_token += 1;
        self.prewarm_demand = demand.clone();
        self.prewarm = demand.map(|demand| Task {
            demand,
            serial: self.latest_serial,
            token: self.prewarm_token,
            kind: TaskKind::Prewarm,
        });
        self.prune_slots();
    }

    fn cancel(&mut self, generation: i64) {
        if generation > self.cancel_below {
            self.cancel_below = generation;
        }
        if let Some(task) = &self.lookahead {
            if task.demand.generation <= self.cancel_below {
                self.lookahead = None;
                self.lookahead_token += 1;
            }
        }
        if let Some(task) = &self.prewarm {
            if task.demand.generation <= self.cancel_below {
                self.prewarm = None;
                self.prewarm_token += 1;
            }
        }
        if self
            .lookahead_demand
            .as_ref()
            .is_some_and(|demand| demand.generation <= self.cancel_below)
        {
            self.lookahead_demand = None;
        }
        if self
            .prewarm_demand
            .as_ref()
            .is_some_and(|demand| demand.generation <= self.cancel_below)
        {
            self.prewarm_demand = None;
        }
        self.prune_slots();
    }

    fn close(&mut self) {
        self.closed = true;
        self.authoritative = None;
        self.lookahead = None;
        self.prewarm = None;
        self.lookahead_demand = None;
        self.prewarm_demand = None;
        self.slots.clear();
        self.deliveries.clear();
    }

    fn push(&mut self, delivery: Delivery) {
        if self.deliveries.len() >= MAX_DELIVERIES {
            self.deliveries.pop_front();
        }
        self.deliveries.push_back(delivery);
    }

    fn take_promotable(&mut self, demand: &VideoDemand) -> Option<FrameData> {
        let index = self.slots.iter().position(|slot| &slot.demand == demand)?;
        let slot = self.slots.remove(index);
        if slot.kind == TaskKind::Prewarm {
            self.promoted_prewarms += 1;
        }
        Some(slot.frame)
    }

    #[cfg(test)]
    fn store_speculative(&mut self, demand: VideoDemand, frame: FrameData) {
        let kind = if self.prewarm_demand.as_ref() == Some(&demand) {
            TaskKind::Prewarm
        } else {
            TaskKind::Lookahead
        };
        self.insert_slot(demand, frame, kind);
    }

    /// Validate a completed speculative task and insert its frame under the
    /// same state lock.  Once `prewarm(None)`, a replacement, `cancel` or
    /// `close` has completed, a previously in-flight result can no longer be
    /// inserted or later promoted.
    fn store_speculative_if_current(&mut self, task: &Task, frame: FrameData) {
        if self.closed || task.demand.generation <= self.cancel_below {
            return;
        }
        let valid = match task.kind {
            TaskKind::Lookahead => {
                task.token == self.lookahead_token && task.serial == self.latest_serial
            }
            TaskKind::Prewarm => task.token == self.prewarm_token,
            TaskKind::Authoritative => false,
        };
        if !valid {
            return;
        }
        self.insert_slot(task.demand.clone(), frame, task.kind);
    }

    fn insert_slot(&mut self, demand: VideoDemand, frame: FrameData, kind: TaskKind) {
        if self.closed || frame.byte_len() > MAX_SPECULATIVE_BYTES {
            return;
        }
        if let Some(index) = self.slots.iter().position(|slot| slot.demand == demand) {
            self.slots.remove(index);
        } else if self.slots.len() >= MAX_SPECULATIVE_SLOTS {
            self.slots.remove(0);
        }
        self.slots.push(SpeculativeSlot { demand, frame, kind });
        let mut total: usize = self.slots.iter().map(|slot| slot.frame.byte_len()).sum();
        while total > MAX_SPECULATIVE_TOTAL_BYTES && self.slots.len() > 1 {
            let dropped = self.slots.remove(0);
            total -= dropped.frame.byte_len();
        }
    }

    /// Drop completed slots that no live demand can promote.
    ///
    /// A slot is kept while it matches the current lookahead target, the
    /// current prewarm target, or the **pending authoritative demand**.  The
    /// last case is the ownership handoff: once `submit` has made a matching
    /// speculative frame the pending authoritative demand, clearing the old
    /// cut target must not discard that frame before the worker can promote
    /// it.  A superseded generation (<= cancel floor) never keeps a slot.
    fn prune_slots(&mut self) {
        let lookahead = self.lookahead_demand.clone();
        let prewarm = self.prewarm_demand.clone();
        let authoritative = self
            .authoritative
            .as_ref()
            .filter(|task| task.demand.generation > self.cancel_below)
            .map(|task| task.demand.clone());
        self.slots.retain(|slot| {
            lookahead.as_ref() == Some(&slot.demand)
                || prewarm.as_ref() == Some(&slot.demand)
                || authoritative.as_ref() == Some(&slot.demand)
        });
    }

    fn speculative_source_identities(&self) -> Vec<SourceIdentity> {
        let mut identities = Vec::new();
        if let Some(demand) = &self.lookahead_demand {
            identities.push(demand.source_identity());
        }
        if let Some(demand) = &self.prewarm_demand {
            identities.push(demand.source_identity());
        }
        identities
    }
}

struct Shared {
    state: Mutex<State>,
    condvar: Condvar,
    cancel_flag: Arc<AtomicBool>,
    forward_window: Rational,
    retained_sessions: AtomicUsize,
    sessions_opened: AtomicUsize,
    yielded_speculatives: AtomicUsize,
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
            yielded_speculatives: AtomicUsize::new(0),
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

    pub fn set_prewarm(&self, demand: Option<VideoDemand>) {
        {
            let mut state = self.shared.state.lock().unwrap();
            state.set_prewarm(demand);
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
        self.shared.state.lock().unwrap().slots.len()
    }

    pub fn promoted_prewarms(&self) -> u64 {
        self.shared.state.lock().unwrap().promoted_prewarms
    }

    pub fn retained_sessions(&self) -> usize {
        self.shared.retained_sessions.load(Ordering::SeqCst)
    }

    pub fn sessions_opened(&self) -> usize {
        self.shared.sessions_opened.load(Ordering::SeqCst)
    }

    pub fn yielded_speculatives(&self) -> usize {
        self.shared.yielded_speculatives.load(Ordering::SeqCst)
    }
}

fn is_task_superseded(shared: &Shared, task: &Task) -> bool {
    let state = shared.state.lock().unwrap();
    if state.closed || task.demand.generation <= state.cancel_below {
        return true;
    }
    match task.kind {
        TaskKind::Authoritative => task.serial != state.latest_serial,
        TaskKind::Lookahead => {
            task.token != state.lookahead_token || task.serial != state.latest_serial
        }
        TaskKind::Prewarm => task.token != state.prewarm_token,
    }
}

/// Classify an in-flight speculative task under one state lock.
///
/// `Superseded` means the result must be dropped; `Yield` means the task is
/// still valid but a newer authoritative demand is waiting, so it must be
/// requeued and resumed after that authoritative frame.  A newer generation is
/// handled by `cancel_below` and never becomes a `Yield`.
fn speculative_stop(shared: &Shared, task: &Task) -> Option<SpeculativeStop> {
    if task.kind.is_authoritative() {
        return None;
    }
    let state = shared.state.lock().unwrap();
    if state.closed || task.demand.generation <= state.cancel_below {
        return Some(SpeculativeStop::Superseded);
    }
    let valid = match task.kind {
        TaskKind::Lookahead => {
            task.token == state.lookahead_token && task.serial == state.latest_serial
        }
        TaskKind::Prewarm => task.token == state.prewarm_token,
        TaskKind::Authoritative => false,
    };
    if !valid {
        return Some(SpeculativeStop::Superseded);
    }
    if state.authoritative.is_some() {
        return Some(SpeculativeStop::Yield);
    }
    None
}

/// The cooperative-abort predicate used inside `session.decode_at`.
fn task_should_abort(shared: &Shared, task: &Task) -> bool {
    if task.kind.is_authoritative() {
        is_task_superseded(shared, task)
    } else {
        speculative_stop(shared, task).is_some()
    }
}

/// Requeue a yielded speculative task so its cut target is preserved and
/// resumed.  The task is re-validated under the state lock; a task that was
/// replaced, cleared, cancelled or closed while it was yielding is dropped.
fn requeue_speculative(shared: &Shared, task: Task) {
    let mut state = shared.state.lock().unwrap();
    if state.closed || task.demand.generation <= state.cancel_below {
        return;
    }
    match task.kind {
        TaskKind::Lookahead => {
            if task.token == state.lookahead_token && task.serial == state.latest_serial {
                state.lookahead = Some(task);
            }
        }
        TaskKind::Prewarm => {
            if task.token == state.prewarm_token {
                state.prewarm = Some(task);
            }
        }
        TaskKind::Authoritative => {}
    }
}

/// One unit of worker work.
enum Work {
    /// The latest authoritative demand together with the speculative frame
    /// promoted to it, resolved under one state lock so a concurrent prewarm
    /// clear cannot discard the matching slot between selection and promotion.
    Authoritative {
        task: Task,
        promoted: Option<FrameData>,
    },
    /// An authoritative task that was already superseded when selected.
    SupersededAuthoritative { serial: i64 },
    /// A valid speculative task (lookahead or prewarm).
    Speculative(Task),
}

/// Pick the next unit of work by deterministic priority: authoritative first,
/// then the same-source lookahead, then the cross-source cut prewarm.  The
/// authoritative selection and its promotion lookup happen under one state
/// lock, so promotion is deterministic regardless of when a concurrent
/// `prewarm(None)` runs.  A bounded prewarm can never starve the authoritative
/// frame.
fn next_work(shared: &Shared) -> Option<Work> {
    let mut state = shared.state.lock().unwrap();
    loop {
        if state.closed {
            return None;
        }
        if let Some(task) = state.authoritative.take() {
            if task.demand.generation <= state.cancel_below
                || task.serial != state.latest_serial
            {
                return Some(Work::SupersededAuthoritative {
                    serial: task.serial,
                });
            }
            let promoted = state.take_promotable(&task.demand);
            return Some(Work::Authoritative { task, promoted });
        }
        if let Some(task) = state.lookahead.take() {
            return Some(Work::Speculative(task));
        }
        if let Some(task) = state.prewarm.take() {
            return Some(Work::Speculative(task));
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

/// Release every session except the pinned authoritative source and the
/// sources of queued speculative tasks.  Called after a promoted cut so the
/// old source is freed promptly instead of lingering until the next eviction.
fn prune_sessions(
    shared: &Shared,
    sessions: &mut HashMap<SourceIdentity, VideoSourceSession>,
    order: &mut VecDeque<SourceIdentity>,
    keep: &SourceIdentity,
) {
    let protected = shared.state.lock().unwrap().speculative_source_identities();
    let victims: Vec<SourceIdentity> = sessions
        .keys()
        .filter(|identity| *identity != keep && !protected.contains(*identity))
        .cloned()
        .collect();
    for victim in victims {
        sessions.remove(&victim);
        order.retain(|identity| identity != &victim);
    }
    shared
        .retained_sessions
        .store(sessions.len(), Ordering::SeqCst);
}

fn worker_loop(shared: Arc<Shared>) {
    let mut sessions: HashMap<SourceIdentity, VideoSourceSession> = HashMap::new();
    let mut order: VecDeque<SourceIdentity> = VecDeque::new();
    while let Some(work) = next_work(&shared) {
        let task = match work {
            Work::SupersededAuthoritative { serial } => {
                push_delivery(
                    &shared,
                    Delivery::Finished {
                        serial,
                        cancelled: true,
                    },
                );
                continue;
            }
            Work::Authoritative { task, promoted } => {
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
                    prune_sessions(
                        &shared,
                        &mut sessions,
                        &mut order,
                        &task.demand.source_identity(),
                    );
                    continue;
                }
                task
            }
            Work::Speculative(task) => {
                if is_task_superseded(&shared, &task) {
                    continue;
                }
                task
            }
        };
        match decode_task(&shared, &mut sessions, &mut order, &task) {
            Ok(frame) => {
                if task.kind.is_authoritative() {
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
                } else {
                    shared
                        .state
                        .lock()
                        .unwrap()
                        .store_speculative_if_current(&task, frame);
                }
            }
            Err(DecodeError::Cancelled) => {
                if task.kind.is_authoritative() {
                    push_delivery(
                        &shared,
                        Delivery::Finished {
                            serial: task.serial,
                            cancelled: true,
                        },
                    );
                } else if matches!(
                    speculative_stop(&shared, &task),
                    Some(SpeculativeStop::Yield)
                ) {
                    // The cut target is still valid; a newer authoritative
                    // demand is waiting.  Preserve the target and resume it
                    // after the authoritative frame instead of dropping it or
                    // letting the prewarm finish its full scan first.
                    shared.yielded_speculatives.fetch_add(1, Ordering::SeqCst);
                    requeue_speculative(&shared, task);
                }
            }
            Err(error) => {
                // A failed speculative (lookahead/prewarm) decode only drops
                // that speculation; the next authoritative demand still
                // reports the real media failure through the normal path.
                if task.kind.is_authoritative() {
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

/// Choose the session to evict when the budget is reached: the oldest entry
/// that is neither the source being opened nor the pinned authoritative source.
/// The pinned source is only evicted when nothing else is available.
fn eviction_victim(
    order: &VecDeque<SourceIdentity>,
    keep: &SourceIdentity,
    pinned: Option<&SourceIdentity>,
) -> Option<usize> {
    order
        .iter()
        .position(|key| key != keep && Some(key) != pinned)
        .or(if order.is_empty() { None } else { Some(0) })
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
        let pinned = shared.state.lock().unwrap().pinned_source.clone();
        while sessions.len() >= MAX_SESSIONS {
            match eviction_victim(order, &identity, pinned.as_ref()) {
                Some(index) => {
                    if let Some(oldest) = order.remove(index) {
                        sessions.remove(&oldest);
                    }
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
            task_should_abort(shared_ref, task_ref)
        };
        session.decode_at(
            py,
            task.demand.sample_time,
            task.demand.generation,
            &mut cancel,
        )
    });
    decode_result.and_then(|frame| {
        finalize_frame(
            FrameData {
                presentation: frame.presentation,
                width: frame.width,
                height: frame.height,
                line_size: frame.line_size,
                payload: frame.payload,
            },
            task.demand.contribution.mirrored_horizontally,
            task.demand.contribution.rotation_degrees_cw,
        )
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
            mirrored_horizontally: false,
            rotation_degrees_cw: 0,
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
        assert_eq!(task.kind, TaskKind::Authoritative);
    }

    #[test]
    fn submit_invalidates_a_queued_lookahead_but_keeps_prewarm() {
        let mut state = State::new();
        state.submit(demand(1, "a", 0), 1);
        state.prefetch(demand(1, "a", 1), 1);
        state.set_prewarm(Some(demand(1, "b", 50)));
        assert!(state.lookahead.is_some());
        assert!(state.prewarm.is_some());
        state.submit(demand(1, "a", 0), 2);
        assert!(state.lookahead.is_none());
        assert!(state.prewarm.is_some());
        assert_eq!(state.latest_serial, 2);
    }

    #[test]
    fn prefetch_requires_the_live_serial() {
        let mut state = State::new();
        state.submit(demand(1, "a", 0), 1);
        state.prefetch(demand(1, "a", 1), 0);
        assert!(state.lookahead.is_none());
        state.prefetch(demand(1, "a", 1), 1);
        assert!(state.lookahead.is_some());
    }

    #[test]
    fn prewarm_does_not_require_the_latest_serial() {
        let mut state = State::new();
        state.submit(demand(1, "a", 0), 1);
        state.set_prewarm(Some(demand(1, "b", 50)));
        // A later authoritative frame for the current source must not drop it.
        state.submit(demand(1, "a", 1), 2);
        assert!(state.prewarm.is_some());
        // Clearing is explicit.
        state.set_prewarm(None);
        assert!(state.prewarm.is_none());
    }

    #[test]
    fn replacement_prewarm_token_supersedes_the_old_task() {
        let mut state = State::new();
        state.submit(demand(1, "a", 0), 1);
        state.set_prewarm(Some(demand(1, "b", 50)));
        let old_token = state.prewarm_token;
        state.set_prewarm(Some(demand(1, "c", 60)));
        assert_ne!(state.prewarm_token, old_token);
        let task = state.prewarm.as_ref().expect("prewarm");
        assert_eq!(task.kind, TaskKind::Prewarm);
        assert_eq!(task.token, state.prewarm_token);
    }

    #[test]
    fn cancel_drops_speculation_at_or_below_the_floor() {
        let mut state = State::new();
        state.submit(demand(3, "a", 0), 1);
        state.prefetch(demand(3, "a", 1), 1);
        state.set_prewarm(Some(demand(3, "b", 50)));
        state.store_speculative(demand(3, "a", 1), frame(1));
        state.store_speculative(demand(3, "b", 50), frame(2));
        state.cancel(3);
        assert!(state.lookahead.is_none());
        assert!(state.prewarm.is_none());
        assert!(state.slots.is_empty());
        assert_eq!(state.cancel_below, 3);
    }

    #[test]
    fn close_clears_all_pending_work() {
        let mut state = State::new();
        state.submit(demand(1, "a", 0), 1);
        state.prefetch(demand(1, "a", 1), 1);
        state.set_prewarm(Some(demand(1, "b", 50)));
        state.store_speculative(demand(1, "a", 1), frame(1));
        state.push(Delivery::Finished {
            serial: 1,
            cancelled: false,
        });
        state.close();
        assert!(state.closed);
        assert!(state.authoritative.is_none());
        assert!(state.lookahead.is_none());
        assert!(state.prewarm.is_none());
        assert!(state.slots.is_empty());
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
        assert_eq!(state.slots.len(), 1);
        let promoted = state.take_promotable(&demand(1, "a", 1)).expect("promote");
        assert_eq!(promoted.payload, vec![9, 9, 9]);
        assert!(state.slots.is_empty());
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
        assert!(state.slots.is_empty());
    }

    #[test]
    fn distinct_bindings_or_revisions_are_distinct_sessions_but_contribution_identity_drives_promotion() {
        let mut state = State::new();
        // Same file, different binding kind: distinct physical sessions.
        let mut other_binding = (*contribution("a", 1)).clone();
        other_binding.binding_kind = "audio".to_string();
        assert_ne!(
            contribution("a", 1).source_identity(),
            Arc::new(other_binding).source_identity()
        );
        // Same file, different media revision: distinct physical sessions.
        assert_ne!(
            contribution("a", 1).source_identity(),
            contribution("a", 2).source_identity()
        );
        // A different clip that reuses the same file/revision shares a session
        // but still needs its own exact contribution for promotion.
        let mut second_clip = (*contribution("a", 1)).clone();
        second_clip.clip_id = "clip-shared-file".to_string();
        assert_eq!(
            contribution("a", 1).source_identity(),
            Arc::new(second_clip.clone()).source_identity()
        );
        let mut other_clip_demand = demand(1, "a", 5);
        other_clip_demand.contribution = Arc::new(second_clip);
        state.store_speculative(other_clip_demand.clone(), frame(7));
        assert!(state.take_promotable(&demand(1, "a", 5)).is_none());
        assert!(state.take_promotable(&other_clip_demand).is_some());
    }

    #[test]
    fn speculative_slots_are_bounded_and_pruned_to_live_demands() {
        let mut state = State::new();
        state.set_prewarm(Some(demand(1, "b", 50)));
        state.store_speculative(demand(1, "b", 50), frame(1));
        state.store_speculative(demand(1, "c", 60), frame(2));
        assert_eq!(state.slots.len(), MAX_SPECULATIVE_SLOTS);
        // Replacing the prewarm target drops the slot that can no longer be
        // promoted, keeping the cache bounded across repeated hard cuts.
        state.set_prewarm(Some(demand(1, "d", 70)));
        assert!(state.slots.is_empty());
    }

    #[test]
    fn oversized_speculative_frame_is_dropped() {
        let mut state = State::new();
        let mut big = frame(1);
        big.payload = vec![0; MAX_SPECULATIVE_BYTES + 1];
        state.store_speculative(demand(1, "a", 1), big);
        assert!(state.slots.is_empty());
    }

    #[test]
    fn replacement_prefetch_clears_a_different_completed_slot() {
        let mut state = State::new();
        state.submit(demand(1, "a", 0), 1);
        state.store_speculative(demand(1, "a", 1), frame(1));
        state.prefetch(demand(1, "a", 2), 1);
        assert!(state.slots.is_empty());
        // A repeated identical lookahead keeps the completed slot.
        state.store_speculative(demand(1, "a", 2), frame(2));
        state.prefetch(demand(1, "a", 2), 1);
        assert_eq!(state.slots.len(), 1);
    }

    #[test]
    fn completed_prewarm_slot_survives_steady_prefetches() {
        let mut state = State::new();
        state.submit(demand(1, "a", 0), 1);
        state.set_prewarm(Some(demand(1, "b", 50)));
        // The worker takes the prewarm task; the demand target stays live.
        let task = state.prewarm.take().expect("prewarm");
        state.store_speculative(task.demand, frame(9));
        // A steady same-source lookahead must not prune the prewarm slot.
        state.prefetch(demand(1, "a", 1), 1);
        assert_eq!(state.slots.len(), 1);
        let promoted = state.take_promotable(&demand(1, "b", 50)).expect("promote");
        assert_eq!(promoted.payload, vec![9, 9, 9]);
        assert_eq!(state.promoted_prewarms, 1);
    }

    #[test]
    fn lookahead_promotion_does_not_count_as_a_cut_prewarm() {
        let mut state = State::new();
        state.submit(demand(1, "a", 0), 1);
        state.prefetch(demand(1, "a", 1), 1);
        let task = state.lookahead.take().expect("lookahead");
        state.store_speculative(task.demand, frame(4));
        assert!(state.take_promotable(&demand(1, "a", 1)).is_some());
        assert_eq!(state.promoted_prewarms, 0);
    }

    #[test]
    fn authoritative_pending_yields_a_valid_in_flight_prewarm() {
        let shared = shared_state();
        let task = {
            let mut state = shared.state.lock().unwrap();
            state.submit(demand(1, "a", 0), 1);
            state.set_prewarm(Some(demand(1, "b", 50)));
            // The worker took the prewarm and is decoding it.
            state.prewarm.take().expect("prewarm")
        };
        // A newer authoritative frame arrives while the prewarm is in flight.
        shared.state.lock().unwrap().submit(demand(1, "a", 1), 2);
        assert_eq!(
            speculative_stop(&shared, &task),
            Some(SpeculativeStop::Yield)
        );
        assert!(task_should_abort(&shared, &task));
    }

    #[test]
    fn yielded_prewarm_is_requeued_and_authoritative_runs_first() {
        let shared = shared_state();
        let task = {
            let mut state = shared.state.lock().unwrap();
            state.submit(demand(1, "a", 0), 1);
            state.set_prewarm(Some(demand(1, "b", 50)));
            state.prewarm.take().expect("prewarm")
        };
        shared.state.lock().unwrap().submit(demand(1, "a", 1), 2);

        requeue_speculative(&shared, task);

        assert!(shared.state.lock().unwrap().prewarm.is_some());
        // The authoritative frame is scheduled before the resumed prewarm.
        assert!(matches!(
            next_work(&shared).unwrap(),
            Work::Authoritative { .. }
        ));
        assert!(matches!(
            next_work(&shared).unwrap(),
            Work::Speculative(task) if task.kind == TaskKind::Prewarm
        ));
    }

    #[test]
    fn cleared_prewarm_is_not_requeued() {
        let shared = shared_state();
        let task = {
            let mut state = shared.state.lock().unwrap();
            state.submit(demand(1, "a", 0), 1);
            state.set_prewarm(Some(demand(1, "b", 50)));
            state.prewarm.take().expect("prewarm")
        };
        shared.state.lock().unwrap().set_prewarm(None);
        assert_eq!(
            speculative_stop(&shared, &task),
            Some(SpeculativeStop::Superseded)
        );
        requeue_speculative(&shared, task);
        assert!(shared.state.lock().unwrap().prewarm.is_none());
    }

    #[test]
    fn newer_generation_cancel_drops_the_prewarm_without_touching_authoritative() {
        let shared = shared_state();
        let task = {
            let mut state = shared.state.lock().unwrap();
            state.submit(demand(1, "a", 0), 1);
            state.set_prewarm(Some(demand(1, "b", 50)));
            state.prewarm.take().expect("prewarm")
        };
        {
            let mut state = shared.state.lock().unwrap();
            state.cancel(2);
            state.submit(demand(2, "a", 0), 5);
        }
        assert_eq!(
            speculative_stop(&shared, &task),
            Some(SpeculativeStop::Superseded)
        );
        requeue_speculative(&shared, task);
        let state = shared.state.lock().unwrap();
        assert!(state.prewarm.is_none());
        assert_eq!(
            state.authoritative.as_ref().unwrap().demand.generation,
            2
        );
    }

    #[test]
    fn speculative_result_after_clear_never_enters_the_slot() {
        let mut state = State::new();
        state.submit(demand(1, "a", 0), 1);
        state.set_prewarm(Some(demand(1, "b", 50)));
        let task = state.prewarm.take().expect("prewarm");
        state.set_prewarm(None);
        state.store_speculative_if_current(&task, frame(9));
        assert!(state.slots.is_empty());
        assert!(state.take_promotable(&demand(1, "b", 50)).is_none());
    }

    #[test]
    fn speculative_result_after_replacement_never_enters_the_slot() {
        let mut state = State::new();
        state.submit(demand(1, "a", 0), 1);
        state.set_prewarm(Some(demand(1, "b", 50)));
        let task = state.prewarm.take().expect("prewarm");
        state.set_prewarm(Some(demand(1, "c", 60)));
        state.store_speculative_if_current(&task, frame(9));
        assert!(state.slots.is_empty());
        assert!(state.take_promotable(&demand(1, "b", 50)).is_none());
    }

    #[test]
    fn speculative_result_after_cancel_or_close_never_enters_the_slot() {
        let mut state = State::new();
        state.submit(demand(1, "a", 0), 1);
        state.set_prewarm(Some(demand(1, "b", 50)));
        let task = state.prewarm.take().expect("prewarm");
        state.cancel(1);
        state.store_speculative_if_current(&task, frame(9));
        assert!(state.slots.is_empty());

        let mut state = State::new();
        state.submit(demand(1, "a", 0), 1);
        state.set_prewarm(Some(demand(1, "b", 50)));
        let task = state.prewarm.take().expect("prewarm");
        state.close();
        state.store_speculative_if_current(&task, frame(9));
        assert!(state.slots.is_empty());
    }

    #[test]
    fn current_prewarm_result_enters_the_slot_and_promotes() {
        let mut state = State::new();
        state.submit(demand(1, "a", 0), 1);
        state.set_prewarm(Some(demand(1, "b", 50)));
        let task = state.prewarm.take().expect("prewarm");
        state.store_speculative_if_current(&task, frame(7));
        assert_eq!(state.slots.len(), 1);
        let promoted = state.take_promotable(&demand(1, "b", 50)).expect("promote");
        assert_eq!(promoted.payload, vec![7, 7, 7]);
        assert_eq!(state.promoted_prewarms, 1);
    }

    #[test]
    fn replaced_lookahead_result_never_enters_the_slot() {
        let mut state = State::new();
        state.submit(demand(1, "a", 0), 1);
        state.prefetch(demand(1, "a", 1), 1);
        let task = state.lookahead.take().expect("lookahead");
        // A newer authoritative serial invalidates the in-flight lookahead.
        state.submit(demand(1, "a", 2), 2);
        state.store_speculative_if_current(&task, frame(9));
        assert!(state.slots.is_empty());
    }

    fn shared_state() -> Shared {
        Shared {
            state: Mutex::new(State::new()),
            condvar: Condvar::new(),
            cancel_flag: Arc::new(AtomicBool::new(false)),
            forward_window: Rational::new(1, 1),
            retained_sessions: AtomicUsize::new(0),
            sessions_opened: AtomicUsize::new(0),
            yielded_speculatives: AtomicUsize::new(0),
        }
    }

    fn task(serial: i64, kind: TaskKind) -> Task {
        Task {
            demand: demand(1, "a", serial),
            serial,
            token: 0,
            kind,
        }
    }

    #[test]
    fn newer_serial_supersedes_an_in_flight_authoritative_task() {
        let shared = shared_state();
        let in_flight = task(1, TaskKind::Authoritative);
        shared.state.lock().unwrap().latest_serial = 1;
        assert!(!is_task_superseded(&shared, &in_flight));
        shared.state.lock().unwrap().latest_serial = 2;
        assert!(is_task_superseded(&shared, &in_flight));
    }

    #[test]
    fn cancel_floor_supersedes_at_or_below_it() {
        let shared = shared_state();
        let in_flight = task(1, TaskKind::Authoritative);
        shared.state.lock().unwrap().cancel_below = 1;
        assert!(is_task_superseded(&shared, &in_flight));
    }

    #[test]
    fn lookahead_task_is_superseded_when_its_token_or_serial_changes() {
        let shared = shared_state();
        {
            let mut state = shared.state.lock().unwrap();
            state.latest_serial = 5;
            state.lookahead_token = 3;
        }
        let spec = Task {
            demand: demand(1, "a", 1),
            serial: 5,
            token: 3,
            kind: TaskKind::Lookahead,
        };
        assert!(!is_task_superseded(&shared, &spec));
        shared.state.lock().unwrap().lookahead_token = 4;
        assert!(is_task_superseded(&shared, &spec));
        let mut by_serial = spec;
        by_serial.token = 4;
        shared.state.lock().unwrap().lookahead_token = 4;
        shared.state.lock().unwrap().latest_serial = 6;
        assert!(is_task_superseded(&shared, &by_serial));
    }

    #[test]
    fn prewarm_task_ignores_the_authoritative_serial() {
        let shared = shared_state();
        {
            let mut state = shared.state.lock().unwrap();
            state.latest_serial = 5;
            state.prewarm_token = 3;
        }
        let prewarm = Task {
            demand: demand(1, "b", 50),
            serial: 5,
            token: 3,
            kind: TaskKind::Prewarm,
        };
        assert!(!is_task_superseded(&shared, &prewarm));
        // Steady authoritative frames advance the serial; the prewarm stays.
        shared.state.lock().unwrap().latest_serial = 9;
        assert!(!is_task_superseded(&shared, &prewarm));
        shared.state.lock().unwrap().prewarm_token = 4;
        assert!(is_task_superseded(&shared, &prewarm));
    }

    #[test]
    fn close_supersedes_every_task() {
        let shared = shared_state();
        let in_flight = task(1, TaskKind::Authoritative);
        shared.state.lock().unwrap().close();
        assert!(is_task_superseded(&shared, &in_flight));
    }

    #[test]
    fn next_work_prefers_authoritative_then_lookahead_then_prewarm() {
        let shared = shared_state();
        {
            let mut state = shared.state.lock().unwrap();
            state.submit(demand(1, "a", 0), 1);
            state.prefetch(demand(1, "a", 1), 1);
            state.set_prewarm(Some(demand(1, "b", 50)));
        }
        assert!(matches!(
            next_work(&shared).unwrap(),
            Work::Authoritative { .. }
        ));
        assert!(matches!(
            next_work(&shared).unwrap(),
            Work::Speculative(task) if task.kind == TaskKind::Lookahead
        ));
        assert!(matches!(
            next_work(&shared).unwrap(),
            Work::Speculative(task) if task.kind == TaskKind::Prewarm
        ));
    }

    #[test]
    fn submit_preserves_a_matching_slot_through_prewarm_clear() {
        let mut state = State::new();
        state.submit(demand(1, "a", 0), 1);
        state.set_prewarm(Some(demand(1, "b", 50)));
        let task = state.prewarm.take().expect("prewarm");
        state.store_speculative_if_current(&task, frame(7));
        assert_eq!(state.slots.len(), 1);

        // The matching V2 authoritative demand arrives, then the old cut
        // target is cleared before the worker processes the authoritative.
        state.submit(demand(1, "b", 50), 2);
        state.set_prewarm(None);

        // The frame is now owned by the pending authoritative demand and must
        // still promote.
        assert_eq!(state.slots.len(), 1);
        let promoted = state.take_promotable(&demand(1, "b", 50)).expect("promote");
        assert_eq!(promoted.payload, vec![7, 7, 7]);
        assert_eq!(state.promoted_prewarms, 1);
    }

    #[test]
    fn next_work_promotes_the_matching_slot_atomically_with_the_authoritative() {
        let shared = shared_state();
        {
            let mut state = shared.state.lock().unwrap();
            state.submit(demand(1, "a", 0), 1);
            state.set_prewarm(Some(demand(1, "b", 50)));
            let task = state.prewarm.take().expect("prewarm");
            state.store_speculative_if_current(&task, frame(7));
            state.submit(demand(1, "b", 50), 2);
            state.set_prewarm(None);
        }
        match next_work(&shared).unwrap() {
            Work::Authoritative { task, promoted } => {
                assert_eq!(task.serial, 2);
                assert_eq!(promoted.expect("promoted").payload, vec![7, 7, 7]);
            }
            _ => panic!("expected authoritative work"),
        }
        assert!(shared.state.lock().unwrap().slots.is_empty());
    }

    #[test]
    fn clearing_the_cut_target_prunes_a_non_matching_slot() {
        let mut state = State::new();
        state.submit(demand(1, "a", 0), 1);
        state.set_prewarm(Some(demand(1, "b", 50)));
        let task = state.prewarm.take().expect("prewarm");
        state.store_speculative_if_current(&task, frame(7));
        // The pending authoritative is a different contribution, so the b
        // slot is not owned by it and must be dropped when the target clears.
        state.submit(demand(1, "c", 60), 2);
        state.set_prewarm(None);
        assert!(state.slots.is_empty());
    }

    #[test]
    fn cancel_floor_prunes_a_slot_reserved_for_a_superseded_authoritative() {
        let mut state = State::new();
        state.submit(demand(1, "a", 0), 1);
        state.set_prewarm(Some(demand(1, "b", 50)));
        let task = state.prewarm.take().expect("prewarm");
        state.store_speculative_if_current(&task, frame(7));
        state.submit(demand(1, "b", 50), 2);
        state.cancel(1);
        assert!(state.slots.is_empty());
    }

    #[test]
    fn aba_promotion_rejects_the_old_identity() {
        let mut state = State::new();
        state.submit(demand(1, "a", 0), 1);
        state.set_prewarm(Some(demand(1, "b", 50)));
        let task = state.prewarm.take().expect("prewarm");
        state.store_speculative_if_current(&task, frame(7));
        // A -> B -> A: the authoritative returns to the old contribution, which
        // must not consume the B slot or promote it.
        state.submit(demand(1, "a", 0), 3);
        assert!(state.take_promotable(&demand(1, "a", 0)).is_none());
        assert_eq!(state.promoted_prewarms, 0);
        assert_eq!(state.slots.len(), 1);
    }

    #[test]
    fn session_eviction_protects_the_pinned_authoritative_source() {
        let a = contribution("a", 1).source_identity();
        let b = contribution("b", 1).source_identity();
        let c = contribution("c", 1).source_identity();
        let mut order: VecDeque<SourceIdentity> = VecDeque::new();
        order.push_back(a.clone());
        order.push_back(b.clone());
        // Opening c must evict the unpinned prewarm session b, not the pinned a.
        assert_eq!(eviction_victim(&order, &c, Some(&a)), Some(1));
        // With only the pinned source left, it is the last resort.
        let mut only_pinned: VecDeque<SourceIdentity> = VecDeque::new();
        only_pinned.push_back(a.clone());
        assert_eq!(eviction_victim(&only_pinned, &c, Some(&a)), Some(0));
        // Below budget there is nothing to evict.
        let empty: VecDeque<SourceIdentity> = VecDeque::new();
        assert_eq!(eviction_victim(&empty, &c, Some(&a)), None);
        assert_eq!(MAX_SESSIONS, 2);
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

    fn rgb_frame(width: u32, height: u32, pad: usize) -> FrameData {
        let line_size = width as usize * 3 + pad;
        let mut payload = vec![0u8; line_size * height as usize];
        for y in 0..height as usize {
            for x in 0..width as usize {
                let value = (y * width as usize + x) as u8;
                let offset = y * line_size + x * 3;
                payload[offset..offset + 3].copy_from_slice(&[value, value, value]);
            }
        }
        FrameData {
            presentation: Rational::new(0, 1),
            width,
            height,
            line_size,
            payload,
        }
    }

    fn pixel(frame: &FrameData, x: u32, y: u32) -> u8 {
        frame.payload[y as usize * frame.line_size + x as usize * 3]
    }

    #[test]
    fn identity_transform_keeps_the_frame() {
        let frame = rgb_frame(3, 2, 0);
        let out = finalize_frame(frame, false, 0).expect("identity");
        assert_eq!((out.width, out.height, out.line_size), (3, 2, 9));
        assert_eq!(pixel(&out, 0, 0), 0);
        assert_eq!(pixel(&out, 2, 1), 5);
    }

    #[test]
    fn horizontal_mirror_reverses_each_row() {
        let out = finalize_frame(rgb_frame(3, 2, 0), true, 0).expect("mirror");
        assert_eq!((out.width, out.height), (3, 2));
        assert_eq!(pixel(&out, 0, 0), 2);
        assert_eq!(pixel(&out, 1, 0), 1);
        assert_eq!(pixel(&out, 2, 0), 0);
        assert_eq!(pixel(&out, 0, 1), 5);
        assert_eq!(pixel(&out, 2, 1), 3);
    }

    #[test]
    fn rotation_90_swaps_dimensions_and_maps_clockwise() {
        let out = finalize_frame(rgb_frame(3, 2, 0), false, 90).expect("rotate 90");
        assert_eq!((out.width, out.height, out.line_size), (2, 3, 6));
        assert_eq!(pixel(&out, 0, 0), 3);
        assert_eq!(pixel(&out, 1, 0), 0);
        assert_eq!(pixel(&out, 0, 1), 4);
        assert_eq!(pixel(&out, 1, 1), 1);
        assert_eq!(pixel(&out, 0, 2), 5);
        assert_eq!(pixel(&out, 1, 2), 2);
    }

    #[test]
    fn rotation_180_and_270_map_pixels() {
        let out180 = finalize_frame(rgb_frame(3, 2, 0), false, 180).expect("rotate 180");
        assert_eq!((out180.width, out180.height), (3, 2));
        assert_eq!(pixel(&out180, 0, 0), 5);
        assert_eq!(pixel(&out180, 2, 1), 0);

        let out270 = finalize_frame(rgb_frame(3, 2, 0), false, 270).expect("rotate 270");
        assert_eq!((out270.width, out270.height, out270.line_size), (2, 3, 6));
        assert_eq!(pixel(&out270, 0, 0), 2);
        assert_eq!(pixel(&out270, 1, 0), 5);
        assert_eq!(pixel(&out270, 0, 2), 0);
        assert_eq!(pixel(&out270, 1, 2), 3);
    }

    #[test]
    fn finalize_frame_strips_decoder_stride_padding() {
        let out = finalize_frame(rgb_frame(3, 2, 5), true, 0).expect("padded mirror");
        assert_eq!(out.line_size, 9);
        assert_eq!(pixel(&out, 0, 0), 2);
        assert_eq!(pixel(&out, 2, 1), 3);
    }

    #[test]
    fn finalize_frame_rejects_an_invalid_layout() {
        let broken = FrameData {
            presentation: Rational::new(0, 1),
            width: 3,
            height: 2,
            line_size: 4,
            payload: vec![0u8; 8],
        };
        assert!(matches!(
            finalize_frame(broken, true, 0),
            Err(DecodeError::ImageConversionFailed { .. })
        ));
        let unsupported = finalize_frame(rgb_frame(3, 2, 0), false, 45);
        assert!(matches!(
            unsupported,
            Err(DecodeError::ImageConversionFailed { .. })
        ));
    }
}
