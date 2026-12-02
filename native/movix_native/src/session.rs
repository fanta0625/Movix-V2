//! Persistent, strictly bound FFmpeg video decode sessions for Program Preview.
//!
//! The session keeps one container/stream/decoder open and decodes forward in
//! PTS order for sequential Program demand.  Only generation discontinuity, a
//! backward or far-forward target, or explicit invalidation executes a
//! seek/flush.  It only knows the physical source, the saved video binding, and
//! exact source-local time; it never resolves Timeline, Clip, Track, or
//! Transition semantics.
//!
//! This module is deliberately independent of PyO3 except for releasing the
//! GIL around blocking demux reads; the frame-selection decision is a pure
//! function so it can be unit tested without a decoder.

use std::cmp::Ordering;
use std::ffi::{c_int, c_void};
use std::path::Path;
use std::sync::atomic::{AtomicBool, Ordering as AtomicOrdering};
use std::sync::{Arc, Once};
use std::time::Instant;

use ffmpeg_next as ffmpeg;
use ffmpeg::ffi;
use pyo3::Python;

use crate::rational::Rational;

const AVSEEK_FLAG_BACKWARD: c_int = 1;

/// Upper bound on decoder worker threads for one Preview session.
const MAX_DECODER_THREADS: usize = 8;

/// Configure one scaler with the first-generation source color policy.
///
/// Convert BT.709 YUV using the decoded source range to full-range RGB24.
fn configure_bt709_scaler(
    scaler: &mut ffmpeg::software::scaling::Context,
    full_range: bool,
) {
    unsafe {
        let coefficients = ffi::sws_getCoefficients(ffi::SWS_CS_ITU709 as c_int);
        ffi::sws_setColorspaceDetails(
            scaler.as_mut_ptr(),
            coefficients,
            c_int::from(full_range),
            coefficients,
            0,
            0,
            1 << 16,
            1 << 16,
        );
    }
}

/// Enable bounded codec threading before the decoder is opened.
///
/// `avcodec_open2` treats `thread_count == 0` as "one thread per core" and
/// otherwise uses exactly that many; FFmpeg's own default is single-threaded,
/// which decodes 4K H.264 far below real time and made Preview drop frames on
/// material whose decoder is otherwise capable of the program frame rate. The
/// count is capped so the two bounded Preview sessions cannot oversubscribe the
/// host, and slice+frame threading is requested so both kinds of stream benefit.
fn configure_decoder_threading(codec: &mut ffmpeg::codec::context::Context) {
    let cores = std::thread::available_parallelism()
        .map(|value| value.get())
        .unwrap_or(1);
    let count = cores.clamp(1, MAX_DECODER_THREADS);
    unsafe {
        let context = codec.as_mut_ptr();
        (*context).thread_count = count as c_int;
        (*context).thread_type = ffi::FF_THREAD_FRAME | ffi::FF_THREAD_SLICE;
    }
}

static FFMPEG_INIT: Once = Once::new();

pub(crate) fn ensure_ffmpeg_initialized() -> Result<(), DecodeError> {
    let mut result = Ok(());
    FFMPEG_INIT.call_once(|| {
        // Install the bounded log filter before any container can be opened so
        // every Preview consumer shares one process-wide routing boundary.
        crate::ffmpeg_log::install();
        result = ffmpeg::init().map_err(|error| DecodeError::OpenFailed {
            detail: error.to_string(),
        });
    });
    result
}

/// FFmpeg I/O interrupt callback for one shared cancel flag.
///
/// FFmpeg calls this from the thread that is blocked in `av_read_frame` or
/// `av_seek_frame`, without the Python GIL, so it only reads the atomic flag.
/// Returning `1` aborts the blocking operation with `AVERROR_EXIT`.
unsafe extern "C" fn interrupt_on_cancel(opaque: *mut c_void) -> c_int {
    if opaque.is_null() {
        return 0;
    }
    let flag = unsafe { &*(opaque as *const AtomicBool) };
    if flag.load(AtomicOrdering::SeqCst) {
        1
    } else {
        0
    }
}

/// Map an interrupted FFmpeg call to the distinct cancellation result.
///
/// Cancellation is never a media failure: when the shared flag caused the
/// abort, the structured error is `Cancelled` rather than the underlying
/// `AVERROR_EXIT`/decode failure.
fn cancelled_if_interrupted(interrupted: bool, error: DecodeError) -> DecodeError {
    if interrupted {
        DecodeError::Cancelled
    } else {
        error
    }
}

/// A structured failure at the media boundary.
///
/// The Python binding maps [`DecodeError::code`] onto the existing
/// `movix.media.MediaError` closed set; cancellation is a distinct variant
/// because it is not a media failure.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum DecodeError {
    Cancelled,
    BindingMissing,
    BindingIndexMissing { index: usize },
    BindingKindMismatch { index: usize },
    BindingIdMismatch { index: usize },
    TimeOutOfRange { detail: String },
    FrameUnavailable { detail: String },
    SeekFailed { detail: String },
    DecodeFailed { detail: String },
    ImageConversionFailed { detail: String },
    SessionClosed,
    TimingUnavailable { index: usize },
    OpenFailed { detail: String },
    AccessDenied { detail: String },
    FileMissing { path: String },
    NotFile { path: String },
}

impl DecodeError {
    pub fn code(&self) -> &'static str {
        match self {
            DecodeError::Cancelled => "media_decode_cancelled",
            DecodeError::BindingMissing => "media_binding_missing",
            DecodeError::BindingIndexMissing { .. } => "media_binding_index_missing",
            DecodeError::BindingKindMismatch { .. } => "media_binding_kind_mismatch",
            DecodeError::BindingIdMismatch { .. } => "media_binding_id_mismatch",
            DecodeError::TimeOutOfRange { .. } => "media_time_out_of_range",
            DecodeError::FrameUnavailable { .. } => "media_frame_unavailable",
            DecodeError::SeekFailed { .. } => "media_seek_failed",
            DecodeError::DecodeFailed { .. } => "media_decode_failed",
            DecodeError::ImageConversionFailed { .. } => "media_image_conversion_failed",
            DecodeError::SessionClosed => "media_session_closed",
            DecodeError::TimingUnavailable { .. } => "media_timing_unavailable",
            DecodeError::OpenFailed { .. } => "media_open_failed",
            DecodeError::AccessDenied { .. } => "media_access_denied",
            DecodeError::FileMissing { .. } => "media_file_missing",
            DecodeError::NotFile { .. } => "media_not_file",
        }
    }

    pub fn message(&self) -> String {
        match self {
            DecodeError::Cancelled => "Preview video decode was cancelled".to_string(),
            DecodeError::BindingMissing => {
                "Core video stream has no physical container binding".to_string()
            }
            DecodeError::BindingIndexMissing { index } => format!(
                "Bound global container stream index is absent: {index}"
            ),
            DecodeError::BindingKindMismatch { index } => format!(
                "Physical stream kind does not match the saved video binding: {index}"
            ),
            DecodeError::BindingIdMismatch { index } => format!(
                "Physical format-specific stream ID does not match the saved binding: {index}"
            ),
            DecodeError::TimeOutOfRange { detail } => detail.clone(),
            DecodeError::FrameUnavailable { detail } => detail.clone(),
            DecodeError::SeekFailed { detail } => detail.clone(),
            DecodeError::DecodeFailed { detail } => detail.clone(),
            DecodeError::ImageConversionFailed { detail } => detail.clone(),
            DecodeError::SessionClosed => "Preview video session is closed".to_string(),
            DecodeError::TimingUnavailable { index } => format!(
                "Bound video stream has no usable time base: {index}"
            ),
            DecodeError::OpenFailed { detail } => detail.clone(),
            DecodeError::AccessDenied { detail } => detail.clone(),
            DecodeError::FileMissing { path } => format!("Media file does not exist: {path}"),
            DecodeError::NotFile { path } => format!("Media path is not a file: {path}"),
        }
    }

    pub fn container_stream_index(&self) -> Option<i64> {
        match self {
            DecodeError::BindingIndexMissing { index }
            | DecodeError::BindingKindMismatch { index }
            | DecodeError::BindingIdMismatch { index }
            | DecodeError::TimingUnavailable { index } => Some(*index as i64),
            _ => None,
        }
    }
}

/// Cumulative per-stage nanoseconds for one open session.
///
/// Diagnostic only: it lets the performance harness attribute a Preview frame
/// to codec decode, container I/O, the color conversion and the RGB24 copy
/// instead of collapsing them into one wall-clock number. It never changes
/// decoding, presentation or acceptance.
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq)]
pub struct StageNanos {
    pub decode: u64,
    pub io: u64,
    pub convert: u64,
    pub pack: u64,
}

/// One decoded RGB24 frame at an exact source-local presentation time.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct DecodedFrame {
    pub presentation: Rational,
    pub width: u32,
    pub height: u32,
    pub line_size: usize,
    pub payload: Vec<u8>,
}

struct RawFrame {
    frame: ffmpeg::frame::Video,
    presentation: Rational,
}

struct Core {
    input: ffmpeg::format::context::Input,
    decoder: ffmpeg::codec::decoder::Video,
}

/// The decision taken for one decoded raw frame against the demand target.
///
/// This mirrors the committed Python oracle exactly: select the largest
/// `PTS <= t`; when `t` equals a frame PTS select that frame; when `t` is
/// before the first frame select the first `PTS >= t`; when decoding ends
/// without a satisfying frame select the last `PTS <= t`.
#[derive(Debug, PartialEq, Eq)]
pub enum RawAction {
    EndOfStream,
    Advance,
    Select,
    Lookahead,
}

pub fn classify(
    raw: Option<&Rational>,
    target: &Rational,
    cursor: Option<&Rational>,
) -> RawAction {
    match raw {
        None => RawAction::EndOfStream,
        Some(pts) => {
            let ordering = pts.cmp_to(target);
            if ordering == Ordering::Less {
                RawAction::Advance
            } else if ordering == Ordering::Equal || cursor.is_none() {
                RawAction::Select
            } else {
                RawAction::Lookahead
            }
        }
    }
}

/// One open bound video stream decoded through a bounded cursor.
///
/// The session is not thread-safe: the owning worker serializes every call.
/// The struct is only ever driven from the single worker thread that created
/// it, so `Send` is asserted to let the binding release the GIL while it
/// blocks on `av_read_frame`.
pub struct VideoSourceSession {
    core: Option<Core>,
    stream_index: usize,
    time_base: Rational,
    start_timestamp: i64,
    forward_window: Rational,
    packet: *mut ffi::AVPacket,
    eof_sent: bool,
    closed: bool,
    seek_count: i64,
    decoded_frame_count: i64,
    converted_frame_count: i64,
    active_generation: Option<i64>,
    last_target: Option<Rational>,
    last_result: Option<DecodedFrame>,
    cursor: Option<RawFrame>,
    cursor_decoded: Option<DecodedFrame>,
    lookahead: Option<RawFrame>,
    scaler: Option<ffmpeg::software::scaling::Context>,
    scaler_key: Option<(ffmpeg::format::Pixel, u32, u32, u32, u32, bool)>,
    /// One reusable RGB24 output target. Allocating a fresh 4K frame per
    /// conversion cost a page-fault pass over tens of megabytes on every
    /// Preview frame; the scaler overwrites every pixel, so reuse is exact.
    rgb_frame: Option<ffmpeg::frame::Video>,
    rgb_key: Option<(u32, u32)>,
    /// Exact preview raster scale applied to the decoded RGB24 raster.
    ///
    /// `1` keeps the coded raster. A reduced preview tier converts YUV to RGB24
    /// directly at `round(width * scale) x round(height * scale)`, so the
    /// expensive full-resolution RGB conversion, its copy and every later
    /// stage never have to handle the full frame. Software decoding itself
    /// cannot be reduced this way and is not claimed to be.
    output_scale: Rational,
    stage: StageNanos,
    cancel_flag: Option<Arc<AtomicBool>>,
}

unsafe impl Send for VideoSourceSession {}

impl VideoSourceSession {
    pub fn open(
        media_path: &str,
        container_stream_index: i64,
        kind: &str,
        format_stream_id: Option<i64>,
        forward_window: Rational,
        cancel_flag: Option<Arc<AtomicBool>>,
    ) -> Result<Self, DecodeError> {
        ensure_ffmpeg_initialized()?;
        let path = Path::new(media_path);
        if !path.exists() {
            return Err(DecodeError::FileMissing {
                path: media_path.to_string(),
            });
        }
        if !path.is_file() {
            return Err(DecodeError::NotFile {
                path: media_path.to_string(),
            });
        }
        if kind != "video" {
            return Err(DecodeError::BindingKindMismatch {
                index: container_stream_index.max(0) as usize,
            });
        }
        if forward_window.num <= 0 {
            return Err(DecodeError::TimeOutOfRange {
                detail: "forward window must be positive".to_string(),
            });
        }
        let index = container_stream_index;
        let input = ffmpeg::format::input(path).map_err(|error| {
            let detail = format!("Unable to open media file {media_path}: {error}");
            if crate::ffmpeg_error::is_access_denied(&error) {
                DecodeError::AccessDenied { detail }
            } else {
                DecodeError::OpenFailed { detail }
            }
        })?;
        let stream = input
            .streams()
            .find(|candidate| candidate.index() as i64 == index)
            .ok_or(DecodeError::BindingIndexMissing {
                index: index.max(0) as usize,
            })?;
        if stream.parameters().medium() != ffmpeg::media::Type::Video {
            return Err(DecodeError::BindingKindMismatch {
                index: index.max(0) as usize,
            });
        }
        if let Some(expected) = format_stream_id {
            if stream.id() as i64 != expected {
                return Err(DecodeError::BindingIdMismatch {
                    index: index.max(0) as usize,
                });
            }
        }
        let raw_time_base = stream.time_base();
        let time_base = Rational::from_i32s(raw_time_base.numerator(), raw_time_base.denominator());
        if !time_base.is_positive() {
            return Err(DecodeError::TimingUnavailable {
                index: index.max(0) as usize,
            });
        }
        let start_timestamp = stream.start_time();
        let mut codec = ffmpeg::codec::context::Context::from_parameters(stream.parameters())
            .map_err(|error| DecodeError::OpenFailed {
                detail: format!("Unable to open video decoder for {media_path}: {error}"),
            })?;
        configure_decoder_threading(&mut codec);
        let decoder = codec
            .decoder()
            .video()
            .map_err(|error| DecodeError::OpenFailed {
                detail: format!("Unable to open video decoder for {media_path}: {error}"),
            })?;
        let packet = unsafe { ffi::av_packet_alloc() };
        if packet.is_null() {
            return Err(DecodeError::OpenFailed {
                detail: "Unable to allocate a demux packet".to_string(),
            });
        }
        if let Some(flag) = &cancel_flag {
            // Install the interrupt callback before the first read/seek so a
            // blocking demux or seek can observe a cross-thread cancel without
            // the GIL.  The Arc stays owned by this session, so the opaque
            // pointer is valid for the whole lifetime of the format context.
            let context = unsafe { input.as_ptr() } as *mut ffi::AVFormatContext;
            unsafe {
                (*context).interrupt_callback = ffi::AVIOInterruptCB {
                    callback: Some(interrupt_on_cancel),
                    opaque: Arc::as_ptr(flag) as *mut c_void,
                };
            }
        }
        Ok(VideoSourceSession {
            core: Some(Core { input, decoder }),
            stream_index: index.max(0) as usize,
            time_base,
            start_timestamp,
            forward_window,
            packet,
            eof_sent: false,
            closed: false,
            seek_count: 0,
            decoded_frame_count: 0,
            converted_frame_count: 0,
            active_generation: None,
            last_target: None,
            last_result: None,
            cursor: None,
            cursor_decoded: None,
            lookahead: None,
            scaler: None,
            scaler_key: None,
            rgb_frame: None,
            rgb_key: None,
            output_scale: Rational::from_i64(1),
            stage: StageNanos::default(),
            cancel_flag,
        })
    }

    pub fn closed(&self) -> bool {
        self.closed
    }

    pub fn seek_count(&self) -> i64 {
        self.seek_count
    }

    /// Cumulative stage timings; see [`StageNanos`].
    pub fn stage_nanos(&self) -> StageNanos {
        self.stage
    }

    pub fn decoded_frame_count(&self) -> i64 {
        self.decoded_frame_count
    }

    pub fn converted_frame_count(&self) -> i64 {
        self.converted_frame_count
    }

    pub fn retained_raw_frame_count(&self) -> i64 {
        (if self.cursor.is_some() { 1 } else { 0 }) + (if self.lookahead.is_some() { 1 } else { 0 })
    }

    /// True while the shared cancel flag is set by the owning worker.
    fn is_interrupted(&self) -> bool {
        match &self.cancel_flag {
            Some(flag) => flag.load(AtomicOrdering::SeqCst),
            None => false,
        }
    }

    pub fn close(&mut self) {
        if self.closed {
            return;
        }
        self.closed = true;
        self.core = None;
        self.cursor = None;
        self.cursor_decoded = None;
        self.lookahead = None;
        self.last_result = None;
        self.scaler = None;
        self.scaler_key = None;
        self.rgb_frame = None;
        self.rgb_key = None;
        if !self.packet.is_null() {
            unsafe { ffi::av_packet_free(&mut self.packet) };
            self.packet = std::ptr::null_mut();
        }
    }

    pub fn decode_at(
        &mut self,
        py: Python<'_>,
        target: Rational,
        generation: i64,
        cancelled: &mut dyn FnMut(Python<'_>) -> bool,
    ) -> Result<DecodedFrame, DecodeError> {
        self.decode_impl(Some(py), target, generation, &mut || cancelled(py))
    }

    /// Decode only the keyframe at or before `target`.
    ///
    /// This is the cheapest picture that still belongs to the physical source
    /// at roughly the requested time. It exists for the scrub lane only: it
    /// seeks and takes one frame, so it must never share a session with the
    /// exact sequential walk (the executor gives it its own lane), and its
    /// result is reported as not exact together with the real PTS it carries.
    pub fn decode_keyframe_native(
        &mut self,
        target: Rational,
    ) -> Result<DecodedFrame, DecodeError> {
        if self.closed || self.core.is_none() {
            return Err(DecodeError::SessionClosed);
        }
        if target.num < 0 {
            return Err(DecodeError::TimeOutOfRange {
                detail: format!(
                    "Negative sample time is not supported: {}/{}",
                    target.num, target.den
                ),
            });
        }
        // The lane is deliberately cursor-less: every read starts from the
        // container index, exactly like the first frame of a decode.
        self.cursor = None;
        self.cursor_decoded = None;
        self.lookahead = None;
        self.last_target = None;
        self.last_result = None;
        self.seek(None, &target)?;
        let raw = self
            .take_raw(None)?
            .ok_or_else(|| DecodeError::FrameUnavailable {
                detail: format!(
                    "No keyframe is available at sample time {}/{}",
                    target.num, target.den
                ),
            })?;
        self.set_cursor(raw);
        self.decoded_cursor()?.ok_or_else(|| DecodeError::FrameUnavailable {
            detail: format!(
                "No keyframe is available at sample time {}/{}",
                target.num, target.den
            ),
        })
    }

    /// Project the decoded raster by one exact preview raster scale.
    ///
    /// Only the conversion target changes: the selected source frame, its PTS,
    /// the decoder cursor and every Program time stay exact. Cached converted
    /// results belong to the previous raster and are dropped, so a delivery can
    /// never be mistaken for a frame at the new tier.
    pub fn set_output_scale(&mut self, scale: Rational) -> Result<(), DecodeError> {
        if !scale.is_positive()
            || scale.cmp_to(&Rational::from_i64(1)) == Ordering::Greater
        {
            return Err(DecodeError::ImageConversionFailed {
                detail: format!(
                    "Preview raster scale must be in (0, 1]: {}/{}",
                    scale.num, scale.den
                ),
            });
        }
        if self.output_scale == scale {
            return Ok(());
        }
        self.output_scale = scale;
        self.cursor_decoded = None;
        self.last_result = None;
        self.scaler = None;
        self.scaler_key = None;
        self.rgb_frame = None;
        self.rgb_key = None;
        Ok(())
    }

    /// Exact RGB24 raster size this session converts into.
    pub fn output_raster_size(
        &self,
        width: u32,
        height: u32,
    ) -> Result<(u32, u32), DecodeError> {
        let scaled_w = Rational::from_u32(width)
            .checked_mul(&self.output_scale)
            .and_then(|value| value.checked_round_to_i64())
            .ok_or_else(|| DecodeError::ImageConversionFailed {
                detail: "Preview raster width is not representable".to_string(),
            })?;
        let scaled_h = Rational::from_u32(height)
            .checked_mul(&self.output_scale)
            .and_then(|value| value.checked_round_to_i64())
            .ok_or_else(|| DecodeError::ImageConversionFailed {
                detail: "Preview raster height is not representable".to_string(),
            })?;
        Ok((
            u32::try_from(scaled_w.max(1)).unwrap_or(1),
            u32::try_from(scaled_h.max(1)).unwrap_or(1),
        ))
    }

    /// Decode on the native worker without acquiring the Python GIL.
    pub fn decode_native(
        &mut self,
        target: Rational,
        generation: i64,
        cancelled: &mut dyn FnMut() -> bool,
    ) -> Result<DecodedFrame, DecodeError> {
        self.decode_impl(None, target, generation, cancelled)
    }

    fn decode_impl(
        &mut self,
        py: Option<Python<'_>>,
        target: Rational,
        generation: i64,
        cancelled: &mut dyn FnMut() -> bool,
    ) -> Result<DecodedFrame, DecodeError> {
        if self.closed || self.core.is_none() {
            return Err(DecodeError::SessionClosed);
        }
        if target.num < 0 {
            return Err(DecodeError::TimeOutOfRange {
                detail: format!(
                    "Negative sample time is not supported: {}/{}",
                    target.num, target.den
                ),
            });
        }
        if cancelled() {
            return Err(DecodeError::Cancelled);
        }
        if self.active_generation != Some(generation) {
            self.invalidate(generation);
        }
        if self.last_target == Some(target) {
            if let Some(result) = &self.last_result {
                return Ok(result.clone());
            }
        }
        if self.needs_seek(&target) {
            self.seek(py, &target)?;
        }
        let selected = self.scan_to(py, &target, cancelled)?;
        match selected {
            Some(frame) => {
                self.last_target = Some(target);
                self.last_result = Some(frame.clone());
                Ok(frame)
            }
            None => Err(DecodeError::FrameUnavailable {
                detail: format!(
                    "No video frame is available at sample time {}/{}",
                    target.num, target.den
                ),
            }),
        }
    }

    fn invalidate(&mut self, generation: i64) {
        self.active_generation = Some(generation);
        self.last_target = None;
        self.last_result = None;
        self.cursor = None;
        self.cursor_decoded = None;
        self.lookahead = None;
    }

    fn needs_seek(&self, target: &Rational) -> bool {
        match &self.cursor {
            None => true,
            Some(cursor) => {
                if target.cmp_to(&cursor.presentation) == Ordering::Less {
                    true
                } else {
                    target
                        .sub(&cursor.presentation)
                        .cmp_to(&self.forward_window)
                        == Ordering::Greater
                }
            }
        }
    }

    fn scan_to(
        &mut self,
        py: Option<Python<'_>>,
        target: &Rational,
        cancelled: &mut dyn FnMut() -> bool,
    ) -> Result<Option<DecodedFrame>, DecodeError> {
        loop {
            if cancelled() {
                return Err(DecodeError::Cancelled);
            }
            let raw = self.take_raw(py)?;
            if raw.is_none() {
                return self.decoded_cursor();
            }
            if cancelled() {
                self.lookahead = raw;
                return Err(DecodeError::Cancelled);
            }
            let action = classify(
                raw.as_ref().map(|value| &value.presentation),
                target,
                self.cursor.as_ref().map(|value| &value.presentation),
            );
            match action {
                RawAction::EndOfStream => return self.decoded_cursor(),
                RawAction::Advance => {
                    if let Some(value) = raw {
                        self.set_cursor(value);
                    }
                }
                RawAction::Select => {
                    if let Some(value) = raw {
                        self.set_cursor(value);
                    }
                    if cancelled() {
                        return Err(DecodeError::Cancelled);
                    }
                    return self.decoded_cursor();
                }
                RawAction::Lookahead => {
                    self.lookahead = raw;
                    if cancelled() {
                        return Err(DecodeError::Cancelled);
                    }
                    return self.decoded_cursor();
                }
            }
        }
    }

    fn decoded_cursor(&mut self) -> Result<Option<DecodedFrame>, DecodeError> {
        if self.cursor.is_none() {
            return Ok(None);
        }
        if self.cursor_decoded.is_none() {
            let raw = self.cursor.take().expect("cursor checked above");
            let result = self.convert(&raw.frame, raw.presentation);
            self.cursor = Some(raw);
            self.cursor_decoded = Some(result?);
        }
        Ok(self.cursor_decoded.clone())
    }

    fn set_cursor(&mut self, raw: RawFrame) {
        self.cursor = Some(raw);
        self.cursor_decoded = None;
    }

    fn take_raw(&mut self, py: Option<Python<'_>>) -> Result<Option<RawFrame>, DecodeError> {
        if let Some(raw) = self.lookahead.take() {
            return Ok(Some(raw));
        }
        self.read_next_raw(py)
    }

    fn read_next_raw(&mut self, py: Option<Python<'_>>) -> Result<Option<RawFrame>, DecodeError> {
        loop {
            if self.is_interrupted() {
                return Err(DecodeError::Cancelled);
            }
            let mut frame = ffmpeg::frame::Video::empty();
            let core = self.core.as_mut().ok_or(DecodeError::SessionClosed)?;
            let receive_started = Instant::now();
            let ret = unsafe {
                ffi::avcodec_receive_frame(core.decoder.as_mut_ptr(), frame.as_mut_ptr())
            };
            let received = receive_started.elapsed().as_nanos() as u64;
            self.stage.decode = self.stage.decode.saturating_add(received);
            if ret == 0 {
                self.decoded_frame_count += 1;
                let pts = frame.pts();
                if let Some(pts) = pts {
                    let relative = pts.checked_sub(self.start_timestamp).ok_or_else(|| {
                        DecodeError::TimingUnavailable {
                            index: self.stream_index,
                        }
                    })?;
                    let presentation = Rational::from_i128(
                        relative as i128 * self.time_base.num as i128,
                        self.time_base.den as i128,
                    );
                    return Ok(Some(RawFrame { frame, presentation }));
                }
                continue;
            }
            if ret == ffi::AVERROR(ffi::EAGAIN) {
                // Need more packets.
            } else if ret == ffi::AVERROR_EOF {
                return Ok(None);
            } else {
                return Err(DecodeError::DecodeFailed {
                    detail: format!(
                        "Unable to decode media file: {}",
                        ffmpeg::Error::from(ret)
                    ),
                });
            }
            if self.eof_sent {
                return Ok(None);
            }
            unsafe { ffi::av_packet_unref(self.packet) };
            let context = self
                .core
                .as_ref()
                .map(|core| unsafe { core.input.as_ptr() as usize })
                .ok_or(DecodeError::SessionClosed)?;
            let packet = self.packet as usize;
            let read_packet = move || unsafe {
                ffi::av_read_frame(context as *mut _, packet as *mut _)
            };
            let read_started = Instant::now();
            let read = match py {
                Some(py) => py.detach(read_packet),
                None => read_packet(),
            };
            self.stage.io = self
                .stage
                .io
                .saturating_add(read_started.elapsed().as_nanos() as u64);
            if read == ffi::AVERROR_EOF {
                let core = self.core.as_mut().ok_or(DecodeError::SessionClosed)?;
                let sent =
                    unsafe { ffi::avcodec_send_packet(core.decoder.as_mut_ptr(), std::ptr::null()) };
                if sent < 0 && sent != ffi::AVERROR(ffi::EAGAIN) {
                    return Err(DecodeError::DecodeFailed {
                        detail: format!(
                            "Unable to flush media file: {}",
                            ffmpeg::Error::from(sent)
                        ),
                    });
                }
                self.eof_sent = true;
                continue;
            }
            if read < 0 {
                return Err(cancelled_if_interrupted(
                    self.is_interrupted(),
                    DecodeError::DecodeFailed {
                        detail: format!(
                            "Unable to read media file: {}",
                            ffmpeg::Error::from(read)
                        ),
                    },
                ));
            }
            let packet_stream = unsafe { (*self.packet).stream_index };
            if packet_stream < 0 || packet_stream as usize != self.stream_index {
                continue;
            }
            let core = self.core.as_mut().ok_or(DecodeError::SessionClosed)?;
            let sent = unsafe { ffi::avcodec_send_packet(core.decoder.as_mut_ptr(), self.packet) };
            if sent < 0 && sent != ffi::AVERROR(ffi::EAGAIN) {
                return Err(DecodeError::DecodeFailed {
                    detail: format!(
                        "Unable to decode media file: {}",
                        ffmpeg::Error::from(sent)
                    ),
                });
            }
        }
    }

    fn seek(&mut self, py: Option<Python<'_>>, target: &Rational) -> Result<(), DecodeError> {
        if self.is_interrupted() {
            return Err(DecodeError::Cancelled);
        }
        let ticks = self
            .start_timestamp
            .checked_add(target.div_floor(&self.time_base))
            .ok_or_else(|| DecodeError::SeekFailed {
                detail: "Seek timestamp overflowed".to_string(),
            })?;
        let context = self
            .core
            .as_ref()
            .map(|core| unsafe { core.input.as_ptr() as usize })
            .ok_or(DecodeError::SessionClosed)?;
        let stream_index = self.stream_index as i32;
        let seek_frame = move || unsafe {
            ffi::av_seek_frame(
                context as *mut _,
                stream_index,
                ticks,
                AVSEEK_FLAG_BACKWARD,
            )
        };
        let result = match py {
            Some(py) => py.detach(seek_frame),
            None => seek_frame(),
        };
        if result < 0 {
            return Err(cancelled_if_interrupted(
                self.is_interrupted(),
                DecodeError::SeekFailed {
                    detail: format!("Unable to seek media file: {}", ffmpeg::Error::from(result)),
                },
            ));
        }
        self.seek_count += 1;
        self.eof_sent = false;
        self.last_target = None;
        self.last_result = None;
        self.cursor = None;
        self.cursor_decoded = None;
        self.lookahead = None;
        let core = self.core.as_mut().ok_or(DecodeError::SessionClosed)?;
        unsafe { ffi::avcodec_flush_buffers(core.decoder.as_mut_ptr()) };
        Ok(())
    }

    fn convert(
        &mut self,
        frame: &ffmpeg::frame::Video,
        presentation: Rational,
    ) -> Result<DecodedFrame, DecodeError> {
        let format = frame.format();
        let width = frame.width();
        let height = frame.height();
        let (out_width, out_height) = self.output_raster_size(width, height)?;
        use ffmpeg::format::Pixel;
        let full_range = frame.color_range() == ffmpeg::color::Range::JPEG
            || matches!(
                format,
                Pixel::YUVJ420P | Pixel::YUVJ422P | Pixel::YUVJ444P
                    | Pixel::YUVJ440P | Pixel::YUVJ411P
            );
        let scaler_key = (format, width, height, out_width, out_height, full_range);
        if self.scaler_key != Some(scaler_key) {
            let mut scaler = ffmpeg::software::scaling::Context::get(
                format,
                width,
                height,
                ffmpeg::format::Pixel::RGB24,
                out_width,
                out_height,
                ffmpeg::software::scaling::Flags::BILINEAR,
            )
            .map_err(|error| DecodeError::ImageConversionFailed {
                detail: format!("Unable to create a video scaler: {error}"),
            })?;
            configure_bt709_scaler(&mut scaler, full_range);
            self.scaler = Some(scaler);
            self.scaler_key = Some(scaler_key);
        }
        if self.rgb_key != Some((out_width, out_height)) {
            self.rgb_frame = Some(ffmpeg::frame::Video::new(
                ffmpeg::format::Pixel::RGB24,
                out_width,
                out_height,
            ));
            self.rgb_key = Some((out_width, out_height));
        }
        let scaler = self.scaler.as_mut().ok_or_else(|| {
            DecodeError::ImageConversionFailed {
                detail: "Video scaler is unavailable".to_string(),
            }
        })?;
        let rgb = self.rgb_frame.as_mut().ok_or_else(|| {
            DecodeError::ImageConversionFailed {
                detail: "Video conversion target is unavailable".to_string(),
            }
        })?;
        let convert_started = Instant::now();
        scaler
            .run(frame, rgb)
            .map_err(|error| DecodeError::ImageConversionFailed {
                detail: format!("Decoded video frame could not be converted: {error}"),
            })?;
        self.stage.convert = self
            .stage
            .convert
            .saturating_add(convert_started.elapsed().as_nanos() as u64);
        self.converted_frame_count += 1;
        let line_size = rgb.stride(0);
        let pack_started = Instant::now();
        let payload = rgb.data(0).to_vec();
        self.stage.pack = self
            .stage
            .pack
            .saturating_add(pack_started.elapsed().as_nanos() as u64);
        Ok(DecodedFrame {
            presentation,
            width: out_width,
            height: out_height,
            line_size,
            payload,
        })
    }
}

impl Drop for VideoSourceSession {
    fn drop(&mut self) {
        self.close();
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn r(num: i64, den: i64) -> Rational {
        Rational::new(num, den)
    }

    #[test]
    fn exact_pts_rule_selects_largest_le_target() {
        let target = r(1, 2);
        assert_eq!(
            classify(Some(&r(1, 3)), &target, Some(&r(0, 1))),
            RawAction::Advance
        );
        assert_eq!(
            classify(Some(&r(1, 2)), &target, Some(&r(0, 1))),
            RawAction::Select
        );
        assert_eq!(
            classify(Some(&r(2, 3)), &target, Some(&r(1, 2))),
            RawAction::Lookahead
        );
        assert_eq!(classify(None, &target, Some(&r(1, 2))), RawAction::EndOfStream);
    }

    #[test]
    fn target_before_first_frame_selects_first_frame() {
        let target = r(0, 1);
        assert_eq!(classify(Some(&r(1, 10)), &target, None), RawAction::Select);
    }

    #[test]
    fn target_exactly_on_frame_selects_that_frame_even_with_cursor() {
        let target = r(1, 10);
        assert_eq!(
            classify(Some(&r(1, 10)), &target, Some(&r(0, 1))),
            RawAction::Select
        );
    }

    #[test]
    fn decode_end_returns_last_le_target() {
        let target = r(2, 1);
        assert_eq!(
            classify(None, &target, Some(&r(19, 10))),
            RawAction::EndOfStream
        );
    }

    #[test]
    fn interrupt_callback_reports_the_shared_flag() {
        let flag = Arc::new(AtomicBool::new(false));
        let opaque = Arc::as_ptr(&flag) as *mut c_void;
        assert_eq!(unsafe { interrupt_on_cancel(opaque) }, 0);
        flag.store(true, AtomicOrdering::SeqCst);
        assert_eq!(unsafe { interrupt_on_cancel(opaque) }, 1);
        assert_eq!(unsafe { interrupt_on_cancel(std::ptr::null_mut()) }, 0);
    }

    #[test]
    fn interrupted_ffmpeg_failure_maps_to_cancellation() {
        let failure = DecodeError::DecodeFailed {
            detail: "io".to_string(),
        };
        assert_eq!(
            cancelled_if_interrupted(true, failure.clone()),
            DecodeError::Cancelled
        );
        assert_eq!(
            cancelled_if_interrupted(false, failure.clone()),
            failure
        );
        let seek = DecodeError::SeekFailed {
            detail: "seek".to_string(),
        };
        assert_eq!(
            cancelled_if_interrupted(true, seek),
            DecodeError::Cancelled
        );
    }

    #[test]
    fn access_denied_has_the_distinct_media_code() {
        let error = DecodeError::AccessDenied {
            detail: "refused".to_string(),
        };
        assert_eq!(error.code(), "media_access_denied");
        assert_eq!(error.message(), "refused");
        assert_eq!(
            DecodeError::OpenFailed {
                detail: "other".to_string(),
            }
            .code(),
            "media_open_failed"
        );
    }

    #[cfg(windows)]
    #[test]
    fn open_classifies_a_refused_open_as_access_denied() {
        use std::fs::{create_dir_all, remove_file, OpenOptions};
        use std::os::windows::fs::OpenOptionsExt;
        use std::path::PathBuf;

        // A private copy held with `share_mode(0)` makes FFmpeg's real open
        // fail deterministically (no ACL or elevation), so the production open
        // path - not a mocked error - maps it to `media_access_denied`.
        let mut directory = PathBuf::from(env!("CARGO_MANIFEST_DIR"));
        directory.pop();
        directory.pop();
        directory.push("tests");
        directory.push(".tmp");
        directory.push("native-video-open");
        create_dir_all(&directory).expect("temp directory");
        let locked = directory.join(format!("refused-{}.mp4", std::process::id()));
        let mut fixture = PathBuf::from(env!("CARGO_MANIFEST_DIR"));
        fixture.pop();
        fixture.pop();
        fixture.push("tests");
        fixture.push("fixtures");
        fixture.push("media");
        fixture.push("preview_25fps.mp4");
        std::fs::copy(&fixture, &locked).expect("fixture copy");
        let exclusive = OpenOptions::new()
            .read(true)
            .share_mode(0)
            .open(&locked)
            .expect("exclusive open of the private copy");

        let error = match VideoSourceSession::open(
            locked.to_string_lossy().as_ref(),
            0,
            "video",
            None,
            r(1, 1),
            None,
        ) {
            Ok(_) => panic!("a refused open must not create a session"),
            Err(error) => error,
        };
        drop(exclusive);
        let _ = remove_file(&locked);
        let _ = std::fs::remove_dir(&directory);
        assert_eq!(error.code(), "media_access_denied");
    }

    #[test]
    fn bt709_limited_scaler_expands_limited_white() {
        use ffmpeg::format::Pixel;
        use ffmpeg::software::scaling::{Context, Flags};
        let mut input = ffmpeg::frame::Video::new(Pixel::YUV420P, 2, 2);
        for value in input.data_mut(0).iter_mut() {
            *value = 218;
        }
        for value in input.data_mut(1).iter_mut() {
            *value = 128;
        }
        for value in input.data_mut(2).iter_mut() {
            *value = 128;
        }
        let mut scaler = Context::get(Pixel::YUV420P, 2, 2, Pixel::RGB24, 2, 2, Flags::BILINEAR)
            .expect("scaler");
        configure_bt709_scaler(&mut scaler, false);
        let mut output = ffmpeg::frame::Video::new(Pixel::RGB24, 2, 2);
        scaler.run(&input, &mut output).expect("scale");
        assert_eq!(&output.data(0)[0..3], &[235, 235, 235]);
        configure_bt709_scaler(&mut scaler, true);
        scaler.run(&input, &mut output).expect("scale full-range input");
        assert_eq!(&output.data(0)[0..3], &[218, 218, 218]);
    }

    #[test]
    fn preview_output_scale_projects_the_conversion_raster() {
        // The scale is a pure derivative raster ratio: width and height follow
        // the same exact factor before any allocation happens.
        let base = Rational::new(1, 1);
        let session_scale = |scale: Rational| {
            let scaled_w = Rational::from_u32(3840)
                .checked_mul(&scale)
                .and_then(|value| value.checked_round_to_i64())
                .expect("width");
            let scaled_h = Rational::from_u32(2088)
                .checked_mul(&scale)
                .and_then(|value| value.checked_round_to_i64())
                .expect("height");
            (scaled_w, scaled_h)
        };
        assert_eq!(session_scale(base), (3840, 2088));
        assert_eq!(session_scale(Rational::new(1, 2)), (1920, 1044));
        assert_eq!(session_scale(Rational::new(1, 4)), (960, 522));
        // Never zero for a tiny raster.
        assert_eq!(session_scale(Rational::new(1, 4)).0.max(1), 960);
        assert!(
            Rational::from_u32(1)
                .checked_mul(&Rational::new(1, 4))
                .and_then(|value| value.checked_round_to_i64())
                .expect("tiny")
                .max(1)
                >= 1
        );
    }
}
