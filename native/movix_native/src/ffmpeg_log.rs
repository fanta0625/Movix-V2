//! Bounded routing for the shared FFmpeg logging boundary.
//!
//! FFmpeg's mov demuxer emits a benign `UDTA parsing failed retrying raw`
//! warning once per malformed metadata string while opening an MP4 container.
//! A single physical source is opened legitimately by more than one Preview
//! consumer (the video session and the audio mixer), and the same container is
//! reopened on session invalidation, so the identical warning would otherwise
//! be repeated on the terminal for every open.
//!
//! This module installs one process-wide FFmpeg log callback that forwards
//! every message unchanged (through FFmpeg's own default callback) except the
//! exact, known-benign container-metadata notice, which is emitted once and
//! afterwards reported only through a bounded aggregate counter.  The global
//! FFmpeg log level is never lowered, so real open/decode errors and every
//! other warning keep flowing to stderr exactly as before.

use std::ffi::{c_char, c_int, c_void, CStr};
use std::sync::{Mutex, Once};

use ffmpeg_next as ffmpeg;
use ffmpeg::ffi;

/// Exact `fmt` strings FFmpeg passes for benign, non-actionable container
/// metadata notices.  Matching the raw format string is precise: a genuine
/// error that uses a different format string is still forwarded verbatim.
const BENIGN_FORMAT_STRINGS: &[&str] = &["UDTA parsing failed retrying raw\n"];

static INSTALL: Once = Once::new();
static BENIGN_STATE: Mutex<BenignState> = Mutex::new(BenignState::new());

/// What to do with one benign-pattern occurrence.
#[derive(Debug, PartialEq, Eq)]
enum Disposition {
    /// Emit the original message (the first occurrence only).
    Forward,
    /// Suppress the duplicate without printing anything.
    Suppress,
    /// Emit a bounded aggregate line carrying the running count.
    Aggregate(usize),
}

/// First-occurrence-plus-bounded-aggregate counter for one benign pattern.
struct BenignState {
    first_emitted: bool,
    suppressed: usize,
}

impl BenignState {
    const fn new() -> Self {
        BenignState {
            first_emitted: false,
            suppressed: 0,
        }
    }

    fn observe(&mut self) -> Disposition {
        if !self.first_emitted {
            self.first_emitted = true;
            return Disposition::Forward;
        }
        self.suppressed += 1;
        if is_aggregate_step(self.suppressed) {
            Disposition::Aggregate(self.suppressed)
        } else {
            Disposition::Suppress
        }
    }
}

/// Install the bounded log filter exactly once, before any container is opened.
pub(crate) fn install() {
    INSTALL.call_once(|| unsafe {
        ffi::av_log_set_callback(Some(log_callback));
    });
}

/// FFmpeg's `va_list` in the fourth parameter position of `av_log_set_callback`
/// and `av_log_default_callback`.
///
/// The spelling follows the target ABI and therefore what `ffmpeg-sys-next`'s
/// bindgen output actually declared, so this alias never guesses:
///
/// * MSVC declares `va_list` as `char *`, and the LoongArch64 LP64 ABI declares
///   it as a pointer as well (`__builtin_va_list` is `void *`), which bindgen
///   both expose as `ffi::va_list`.
/// * The x86-64/aarch64 SysV ABI declares `va_list` as a one-element array
///   (`__va_list_tag[1]`) that decays to a pointer in a parameter list, so
///   bindgen takes `*mut __va_list_tag` there.
#[cfg(any(windows, target_arch = "loongarch64"))]
type LogVaList = ffi::va_list;
#[cfg(all(target_os = "linux", not(target_arch = "loongarch64")))]
type LogVaList = *mut ffi::__va_list_tag;

unsafe extern "C" fn log_callback(
    avcl: *mut c_void,
    level: c_int,
    fmt: *const c_char,
    vl: LogVaList,
) {
    if is_benign_format(fmt) {
        let disposition = BENIGN_STATE
            .lock()
            .map(|mut state| state.observe())
            .unwrap_or(Disposition::Suppress);
        match disposition {
            Disposition::Forward => unsafe {
                ffi::av_log_default_callback(avcl, level, fmt, vl);
            },
            Disposition::Suppress => {}
            Disposition::Aggregate(count) => {
                eprintln!(
                    "[ffmpeg] UDTA parsing failed retrying raw (benign, \
                     repeated {count} times; first occurrence reported once)"
                );
            }
        }
        return;
    }
    // Every other message keeps the exact default behavior and level.
    unsafe { ffi::av_log_default_callback(avcl, level, fmt, vl) };
}

fn is_benign_format(fmt: *const c_char) -> bool {
    if fmt.is_null() {
        return false;
    }
    let bytes = unsafe { CStr::from_ptr(fmt) }.to_bytes();
    BENIGN_FORMAT_STRINGS
        .iter()
        .any(|candidate| candidate.as_bytes() == bytes)
}

/// Bounded, deterministic aggregation points: the first duplicate, then
/// logarithmically widening milestones, so a long session never grows the
/// output linearly with the number of opens.
fn is_aggregate_step(count: usize) -> bool {
    matches!(count, 1 | 4 | 16 | 64 | 256 | 1024) || (count > 1024 && count % 4096 == 0)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn first_occurrence_is_forwarded_then_duplicates_are_bounded() {
        let mut state = BenignState::new();
        assert_eq!(state.observe(), Disposition::Forward);
        assert_eq!(state.observe(), Disposition::Aggregate(1));
        assert_eq!(state.observe(), Disposition::Suppress);
        assert_eq!(state.observe(), Disposition::Suppress);
        assert_eq!(state.observe(), Disposition::Aggregate(4));
        for _ in 0..11 {
            assert_eq!(state.observe(), Disposition::Suppress);
        }
        assert_eq!(state.observe(), Disposition::Aggregate(16));
        assert_eq!(state.suppressed, 16);
    }

    #[test]
    fn aggregate_steps_are_sparse_and_never_linear() {
        let steps: Vec<usize> = (1..5000).filter(|count| is_aggregate_step(*count)).collect();
        assert_eq!(steps, vec![1, 4, 16, 64, 256, 1024, 4096]);
    }

    #[test]
    fn benign_format_matching_is_exact() {
        let benign = c"UDTA parsing failed retrying raw\n";
        assert!(is_benign_format(benign.as_ptr()));
        let error = c"Error parsing cover art.\n";
        assert!(!is_benign_format(error.as_ptr()));
        assert!(!is_benign_format(std::ptr::null()));
    }

    #[test]
    fn benign_state_is_never_forwarded_twice() {
        let mut state = BenignState::new();
        let dispositions: Vec<Disposition> = (0..20).map(|_| state.observe()).collect();
        assert_eq!(
            dispositions
                .iter()
                .filter(|value| **value == Disposition::Forward)
                .count(),
            1
        );
    }
}
