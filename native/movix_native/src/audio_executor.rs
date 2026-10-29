//! Bounded Rust scheduling engine for Program Preview audio execution.
//!
//! The executor consumes resolved audio demands derived from one immutable
//! Program execution window: an exact Timeline range, the consumer
//! `AudioOutputSpec`, and the independently ordered 0..N exact audio
//! contributions.  It owns this batch's Preview audio work management:
//!
//! * the latest-wins authoritative task selection,
//! * the single bounded pending/work queue,
//! * cooperative cancellation by generation and close, and
//! * the result acceptance identity (generation, device epoch, request id).
//!
//! It never interprets Project/Timeline, never chooses contributions or their
//! order, never decodes or mixes, and never touches the audio device.  The
//! shared Preview/Export DSP owner remains `movix.media.decode_and_mix_audio`;
//! the Qt worker that drives [`AudioExecutor::acquire_work`] only executes the
//! work item this executor selected and forwards the result the executor
//! accepted.  That bridge is not a second scheduling authority: it has no
//! queue, no latest-wins rule and no acceptance decision of its own.

use std::sync::{Arc, Condvar, Mutex};

use pyo3::prelude::*;

use crate::rational::Rational;

/// One Clip-owned audio fade resolved to its Clip's program anchors.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct WindowAudioFade {
    pub fade_in: Rational,
    pub fade_out: Rational,
    pub clip_start: Rational,
    pub clip_duration: Rational,
}

/// One resolved audio contribution from the Program execution window.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct WindowAudioContribution {
    pub track_id: String,
    pub level_db: Rational,
    pub channels: Option<(i64, i64)>,
    pub clip_id: String,
    pub asset_id: String,
    pub stream_id: String,
    pub media_path: String,
    pub source_start: Rational,
    pub source_duration: Rational,
    pub physical_first_presentation_time: Rational,
    pub source_sample_rate: i64,
    pub binding_kind: String,
    pub container_stream_index: i64,
    pub format_stream_id: Option<i64>,
    pub fade: Option<WindowAudioFade>,
    /// Exact positive constant speed of the owning Clip (``1/1`` = identity).
    pub speed: Rational,
    /// Element identity inside the Clip. Together with ``clip_id`` it keys the
    /// stateful insert-chain DSP so adjacent windows continue one chain.
    pub element_id: String,
    /// Opaque transport of the Core-validated insert chain of this Element.
    ///
    /// The executor never parses or interprets it: it only carries the value
    /// through to the mixed request, where Python decodes it back into the Core
    /// value that produced it. A second effect model therefore does not exist.
    pub effects: Option<String>,
}

/// One exact audio execution demand derived from the Program execution window.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct AudioDemand {
    pub generation: i64,
    pub device_epoch: i64,
    pub request_id: i64,
    pub timeline_id: String,
    pub timeline_start: Rational,
    pub timeline_duration: Rational,
    pub output_sample_rate: i64,
    pub output_channel_count: i64,
    pub output_sample_format: String,
    pub block_target: Rational,
    pub contributions: Vec<WindowAudioContribution>,
    /// Opaque transport of the Sequence-owned Program limiter value.
    pub limiter: Option<String>,
}

/// Delivery acceptance identity.  A result is accepted only while it matches
/// the latest submitted request and the generation floor.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
struct AudioIdentity {
    generation: i64,
    device_epoch: i64,
    request_id: i64,
}

struct AudioState {
    closed: bool,
    latest_serial: i64,
    latest_identity: Option<AudioIdentity>,
    pending: Option<(i64, Arc<AudioDemand>)>,
    in_flight: bool,
    submissions: u64,
    superseded: u64,
}

impl AudioState {
    fn new() -> Self {
        AudioState {
            closed: false,
            latest_serial: 0,
            latest_identity: None,
            pending: None,
            in_flight: false,
            submissions: 0,
            superseded: 0,
        }
    }

    fn submit(&mut self, demand: AudioDemand, serial: i64) {
        if self.closed {
            return;
        }
        if self.pending.is_some() || self.in_flight {
            self.superseded += 1;
        }
        self.submissions += 1;
        self.latest_serial = serial;
        self.latest_identity = Some(AudioIdentity {
            generation: demand.generation,
            device_epoch: demand.device_epoch,
            request_id: demand.request_id,
        });
        self.pending = Some((serial, Arc::new(demand)));
    }

    fn take_pending(&mut self) -> Option<(i64, Arc<AudioDemand>)> {
        let (serial, demand) = self.pending.take()?;
        self.in_flight = true;
        Some((serial, demand))
    }

    fn is_current(&self, serial: i64) -> bool {
        !self.closed
            && self.latest_identity.is_some()
            && self.latest_serial == serial
    }

    /// Mark one delivered result finished and report whether it is accepted.
    fn finish(&mut self, serial: i64) -> bool {
        let accepted = self.is_current(serial);
        if self.latest_serial == serial {
            self.in_flight = false;
        }
        accepted
    }

    /// One-shot cancellation of the current generation.
    ///
    /// The coordinator cancels and re-submits the *same* generation after a
    /// pause or an audio-device rebuffer, so this must invalidate the current
    /// work rather than install a monotonic floor.  A matching generation
    /// clears the acceptance identity and the queued work; an in-flight result
    /// is then rejected because its serial is no longer the latest, and the
    /// next `submit` establishes a fresh identity at the same generation.
    fn cancel(&mut self, generation: i64) {
        match self.latest_identity {
            Some(identity) if identity.generation == generation => {
                self.latest_identity = None;
                self.pending = None;
            }
            _ => {}
        }
    }

    fn close(&mut self) {
        self.closed = true;
        self.pending = None;
    }
}

/// The single Preview audio work scheduler.
pub struct AudioExecutor {
    state: Mutex<AudioState>,
    condvar: Condvar,
}

impl AudioExecutor {
    pub fn new() -> Self {
        AudioExecutor {
            state: Mutex::new(AudioState::new()),
            condvar: Condvar::new(),
        }
    }

    /// Submit the latest authoritative demand.  Any queued or in-flight work
    /// is superseded: its result is rejected even if the value matches.
    pub fn submit(&self, demand: AudioDemand, serial: i64) {
        {
            let mut state = self.state.lock().unwrap();
            state.submit(demand, serial);
        }
        self.condvar.notify_all();
    }

    /// Block until the next valid work item is available, releasing the
    /// Python GIL while waiting.  Returns `None` only after `close`.
    pub fn acquire_work(&self, py: Python<'_>) -> Option<(i64, Arc<AudioDemand>)> {
        py.detach(|| {
            let mut state = self.state.lock().unwrap();
            loop {
                if state.closed {
                    return None;
                }
                if let Some(item) = state.take_pending() {
                    return Some(item);
                }
                state = self.condvar.wait(state).unwrap();
            }
        })
    }

    pub fn is_current(&self, serial: i64) -> bool {
        self.state.lock().unwrap().is_current(serial)
    }

    /// Accept or reject one completed result.  `true` means the result is the
    /// current authoritative delivery and may be forwarded.
    pub fn finish(&self, serial: i64) -> bool {
        self.state.lock().unwrap().finish(serial)
    }

    pub fn cancel(&self, generation: i64) {
        {
            let mut state = self.state.lock().unwrap();
            state.cancel(generation);
        }
        self.condvar.notify_all();
    }

    pub fn close(&self) {
        {
            let mut state = self.state.lock().unwrap();
            state.close();
        }
        self.condvar.notify_all();
    }

    pub fn is_closed(&self) -> bool {
        self.state.lock().unwrap().closed
    }

    pub fn pending_work(&self) -> usize {
        self.state.lock().unwrap().pending.iter().count()
    }

    pub fn in_flight(&self) -> bool {
        self.state.lock().unwrap().in_flight
    }

    pub fn submissions(&self) -> u64 {
        self.state.lock().unwrap().submissions
    }

    pub fn superseded(&self) -> u64 {
        self.state.lock().unwrap().superseded
    }
}

impl Default for AudioExecutor {
    fn default() -> Self {
        AudioExecutor::new()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn demand(generation: i64, request_id: i64) -> AudioDemand {
        AudioDemand {
            generation,
            device_epoch: 1,
            request_id,
            timeline_id: "timeline".to_string(),
            timeline_start: Rational::new(0, 1),
            timeline_duration: Rational::new(1, 10),
            output_sample_rate: 48_000,
            output_channel_count: 2,
            output_sample_format: "int16".to_string(),
            block_target: Rational::new(1, 50),
            contributions: Vec::new(),
            limiter: None,
        }
    }

    #[test]
    fn latest_submission_supersedes_queued_work() {
        let executor = AudioExecutor::new();
        executor.submit(demand(3, 5), 1);
        executor.submit(demand(3, 6), 2);
        assert_eq!(executor.pending_work(), 1);
        assert_eq!(executor.submissions(), 2);
        assert_eq!(executor.superseded(), 1);
    }

    #[test]
    fn only_the_latest_serial_and_generation_are_accepted() {
        let executor = AudioExecutor::new();
        executor.submit(demand(3, 5), 1);
        assert!(executor.is_current(1));
        executor.submit(demand(3, 6), 2);
        assert!(!executor.is_current(1));
        assert!(executor.is_current(2));
        assert!(executor.finish(2));
    }

    #[test]
    fn cancel_is_one_shot_and_allows_same_generation_resubmission() {
        let executor = AudioExecutor::new();
        executor.submit(demand(3, 5), 1);
        executor.cancel(3);
        assert!(!executor.is_current(1));
        // The coordinator cancels and re-submits the same generation after a
        // pause or device rebuffer; that must become a fresh, valid request.
        executor.submit(demand(3, 5), 2);
        assert!(executor.is_current(2));
        assert!(executor.finish(2));
    }

    #[test]
    fn close_releases_a_waiting_worker() {
        let executor = AudioExecutor::new();
        executor.close();
        assert!(executor.is_closed());
        assert_eq!(executor.pending_work(), 0);
    }

    #[test]
    fn take_pending_marks_the_work_in_flight() {
        let mut state = AudioState::new();
        state.submit(demand(3, 5), 1);
        let (serial, _) = state.take_pending().expect("valid pending work");
        assert_eq!(serial, 1);
        assert!(state.in_flight);
    }
}
