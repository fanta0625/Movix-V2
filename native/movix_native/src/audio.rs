//! Shared exact-Audio-Stream decode/resample and program-audio mixing.
//!
//! This module is the single local DSP owner behind both Program Preview and
//! Export.  It consumes resolved, already-ordered audio contributions and
//! never interprets Project/Timeline, re-derives contribution order, or
//! touches any device.  Program keeps contribution selection, ordering and
//! source mapping; `movix.media` keeps the pure value DTOs and the request
//! orchestration that calls into here.
//!
//! Two algorithms live here and nowhere else:
//!
//! * [`decode_segment`] performs the exact-Audio-Stream demux/decode/resample
//!   for one contribution: strict physical stream binding, the frozen physical
//!   first PTS, the absolute `Q_R(t) = ceil(t * R)` output grid, the §7 phase
//!   rebase and bounded contiguous output blocks.  It is deliberately not
//!   bit-exact across providers: PCM values depend on the resampler build, but
//!   ownership, count, coverage and phase do not.
//! * [`mix_pcm_payloads`] is the single sum/quantize kernel.  Contributions are
//!   summed at unity gain in an IEEE `float64` accumulator and converted to the
//!   requested [`AudioSpec`] exactly once, so headroom is preserved and integer
//!   samples saturate instead of wrapping.
//!
//! Cancellation is cooperative and never a media failure.  The caller supplies
//! the cancellation predicate and the blocking-I/O hooks, so the PyO3 binding
//! can release the GIL around real FFmpeg reads while unit tests call FFmpeg
//! directly.

use std::ffi::c_int;
use std::path::Path;
use std::ptr;
use std::sync::Arc;
use std::sync::atomic::{AtomicU64, Ordering};

use ffmpeg::format::sample::Type as SampleType;
use ffmpeg::format::Sample as FfSample;
use ffmpeg::ChannelLayout;
use ffmpeg_next as ffmpeg;
use ffmpeg::ffi;

use crate::audio_effects::{self as effects};
use crate::ffmpeg_error::open_failure_code;
use crate::rational::Rational;
use crate::session::ensure_ffmpeg_initialized;

#[cfg(test)]
const AVSEEK_FLAG_BACKWARD: c_int = 1;
const MAX_PHASE_DENOMINATOR: i128 = 2_147_483_647;
const PREROLL: (i64, i64) = (1, 10);
const _NORMALIZED_SAMPLE_BYTES: usize = 4;

/// The output sample format of the final mix.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum SampleFormat {
    Uint8,
    Int16,
    Int32,
    Float32,
}

impl SampleFormat {
    pub fn from_code(code: &str) -> Option<Self> {
        match code {
            "uint8" => Some(SampleFormat::Uint8),
            "int16" => Some(SampleFormat::Int16),
            "int32" => Some(SampleFormat::Int32),
            "float32" => Some(SampleFormat::Float32),
            _ => None,
        }
    }

    pub fn bytes_per_sample(self) -> usize {
        match self {
            SampleFormat::Uint8 => 1,
            SampleFormat::Int16 => 2,
            SampleFormat::Int32 => 4,
            SampleFormat::Float32 => 4,
        }
    }
}

/// The consumer output specification for one mixed chunk.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct AudioSpec {
    pub sample_rate: i64,
    pub channel_count: i64,
    pub sample_format: SampleFormat,
}

impl AudioSpec {
    pub fn bytes_per_frame(&self) -> usize {
        self.sample_format.bytes_per_sample() * self.channel_count as usize
    }
}

/// A structured failure at the shared audio DSP boundary.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum AudioError {
    Cancelled,
    Failure {
        code: &'static str,
        message: String,
        container_stream_index: Option<i64>,
    },
}

impl AudioError {
    fn new(code: &'static str, message: impl Into<String>) -> Self {
        AudioError::Failure {
            code,
            message: message.into(),
            container_stream_index: None,
        }
    }

    fn indexed(
        code: &'static str,
        message: impl Into<String>,
        index: i64,
    ) -> Self {
        AudioError::Failure {
            code,
            message: message.into(),
            container_stream_index: Some(index),
        }
    }

    pub fn code(&self) -> &'static str {
        match self {
            AudioError::Cancelled => "media_decode_cancelled",
            AudioError::Failure { code, .. } => code,
        }
    }

    pub fn message(&self) -> String {
        match self {
            AudioError::Cancelled => "Audio decode was cancelled".to_string(),
            AudioError::Failure { message, .. } => message.clone(),
        }
    }

    pub fn container_stream_index(&self) -> Option<i64> {
        match self {
            AudioError::Cancelled => None,
            AudioError::Failure {
                container_stream_index,
                ..
            } => *container_stream_index,
        }
    }

    pub fn is_cancelled(&self) -> bool {
        matches!(self, AudioError::Cancelled)
    }
}

/// One resolved contribution to decode.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct DecodeRequest {
    pub channels: Option<(i64, i64)>,
    pub media_path: String,
    pub timeline_start: Rational,
    pub timeline_duration: Rational,
    pub source_start: Rational,
    pub source_duration: Rational,
    pub physical_first_presentation_time: Rational,
    pub source_sample_rate: i64,
    pub binding_kind: String,
    pub container_stream_index: i64,
    pub format_stream_id: Option<i64>,
    pub output: AudioSpec,
    pub block_target: Rational,
    /// Exact positive constant speed of the owning Clip (``1/1`` = identity).
    pub speed: Rational,
}

/// One half-open contiguous PCM block on the absolute output grid.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct PcmBlock {
    pub output_start_frame: i64,
    pub output_end_frame: i64,
    pub payload: Vec<u8>,
}

/// The result of one exact-Audio-Stream decode.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct DecodedSegment {
    pub output_start_frame: i64,
    pub output_end_frame: i64,
    pub phase_time_base: Rational,
    pub first_rebased_input_time: Option<Rational>,
    pub blocks: Vec<PcmBlock>,
}

// ---------------------------------------------------------------------------
// Exact rational helpers
// ---------------------------------------------------------------------------

fn rat_add(left: &Rational, right: &Rational) -> Rational {
    Rational::from_i128(
        left.num as i128 * right.den as i128 + right.num as i128 * left.den as i128,
        left.den as i128 * right.den as i128,
    )
}

fn rat_sub(left: &Rational, right: &Rational) -> Rational {
    left.sub(right)
}

fn rat_max(left: &Rational, right: &Rational) -> Rational {
    if left.cmp_to(right) == std::cmp::Ordering::Less {
        *right
    } else {
        *left
    }
}

fn gcd(mut a: i128, mut b: i128) -> i128 {
    a = a.abs();
    b = b.abs();
    while b != 0 {
        let t = b;
        b = a % b;
        a = t;
    }
    if a == 0 {
        1
    } else {
        a
    }
}

fn lcm(a: i128, b: i128) -> i128 {
    if a == 0 || b == 0 {
        0
    } else {
        (a / gcd(a, b)) * b
    }
}

fn ceil_div(num: i128, den: i128) -> i128 {
    debug_assert!(den > 0);
    let quotient = num / den;
    if num % den != 0 && num > 0 {
        quotient + 1
    } else {
        quotient
    }
}

/// `Q_R(t) = ceil(t * R)` without float conversion.
fn sample_index_at_or_after(at: &Rational, sample_rate: i64) -> i64 {
    ceil_div(at.num as i128 * sample_rate as i128, at.den as i128) as i64
}

fn phase_time_base(
    timeline_start: &Rational,
    source_start: &Rational,
    physical_first: &Rational,
    stream_time_base: &Rational,
    source_sample_rate: i64,
    output_sample_rate: i64,
) -> Result<Rational, AudioError> {
    let mut denominator: i128 = 1;
    for value in [
        timeline_start.den,
        source_start.den,
        physical_first.den,
        stream_time_base.den,
        source_sample_rate,
        output_sample_rate,
    ] {
        denominator = lcm(denominator, value as i128);
    }
    if denominator > MAX_PHASE_DENOMINATOR {
        return Err(AudioError::new(
            "media_resample_phase_unrepresentable",
            "Exact Timeline phase exceeds FFmpeg rational time-base limits",
        ));
    }
    Ok(Rational::new(1, denominator as i64))
}

fn exact_ratio(value: &Rational, base: &Rational) -> Option<i64> {
    // value / base must be an integer.
    let num = value.num as i128 * base.den as i128;
    let den = value.den as i128 * base.num as i128;
    if den == 0 || num % den != 0 {
        None
    } else {
        Some((num / den) as i64)
    }
}

fn physical_time(pts: i64, time_base: &Rational) -> Rational {
    Rational::from_i128(pts as i128 * time_base.num as i128, time_base.den as i128)
}

// ---------------------------------------------------------------------------
// Exact-Audio-Stream decode
// ---------------------------------------------------------------------------

/// Blocking-I/O hooks so the binding can release the Python GIL.
pub trait BlockingIo {
    fn read_frame(
        &self,
        context: *mut ffi::AVFormatContext,
        packet: *mut ffi::AVPacket,
    ) -> c_int;
    fn seek_frame(
        &self,
        context: *mut ffi::AVFormatContext,
        stream_index: c_int,
        timestamp: i64,
    ) -> c_int;
    /// Run one native operation with the Python GIL released where the
    /// binding can do so.  Cancellation checks stay outside this call so the
    /// caller's predicate is always evaluated with the GIL held.
    fn detached<R: Send>(&self, f: impl FnOnce() -> R + Send) -> R;
}

/// Direct FFmpeg I/O with no GIL involvement (unit tests only).
#[cfg(test)]
pub struct DirectIo;

#[cfg(test)]
impl BlockingIo for DirectIo {
    fn read_frame(
        &self,
        context: *mut ffi::AVFormatContext,
        packet: *mut ffi::AVPacket,
    ) -> c_int {
        unsafe { ffi::av_read_frame(context, packet) }
    }

    fn seek_frame(
        &self,
        context: *mut ffi::AVFormatContext,
        stream_index: c_int,
        timestamp: i64,
    ) -> c_int {
        unsafe {
            ffi::av_seek_frame(context, stream_index, timestamp, AVSEEK_FLAG_BACKWARD)
        }
    }

    fn detached<R: Send>(&self, f: impl FnOnce() -> R + Send) -> R {
        f()
    }
}

struct OwnedPacket(*mut ffi::AVPacket);

impl OwnedPacket {
    fn new() -> Result<Self, AudioError> {
        let packet = unsafe { ffi::av_packet_alloc() };
        if packet.is_null() {
            return Err(AudioError::new(
                "media_open_failed",
                "Unable to allocate a demux packet",
            ));
        }
        Ok(OwnedPacket(packet))
    }

    fn as_ptr(&self) -> *mut ffi::AVPacket {
        self.0
    }
}

impl Drop for OwnedPacket {
    fn drop(&mut self) {
        if !self.0.is_null() {
            unsafe { ffi::av_packet_free(&mut self.0) };
        }
    }
}

struct SegmentDecoder {
    resampler: Option<ffmpeg::software::resampling::Context>,
    parts: Vec<(i64, Vec<u8>)>,
    previous_start: Option<Rational>,
    previous_end: Option<Rational>,
    first_rebased: Option<Rational>,
    fed_frames: i64,
    reached_end: bool,
}

impl SegmentDecoder {
    fn new() -> Self {
        SegmentDecoder {
            resampler: None,
            parts: Vec::new(),
            previous_start: None,
            previous_end: None,
            first_rebased: None,
            fed_frames: 0,
            reached_end: false,
        }
    }

    fn dst_format(_output: &AudioSpec) -> FfSample {
        // The resampler always emits unclamped packed float32 so a contribution
        // keeps its headroom for the shared mixer; integer target formats are
        // quantized once from that signal in `push_output`.
        FfSample::F32(SampleType::Packed)
    }

    fn dst_layout(output: &AudioSpec) -> ChannelLayout {
        ChannelLayout::default(output.channel_count as i32)
    }

    fn handle_frame(
        &mut self,
        request: &DecodeRequest,
        frame: &mut ffmpeg::frame::Audio,
        physical: &Rational,
        decode_start: &Rational,
        decode_end: &Rational,
        phase: &Rational,
    ) -> Result<(), AudioError> {
        let frame_rate = frame.rate() as i64;
        let samples = frame.samples();
        if frame_rate != request.source_sample_rate || samples == 0 {
            return Err(AudioError::new(
                "media_audio_sample_rate_mismatch",
                "Decoded audio frame rate/sample count is invalid",
            ));
        }
        let channels = frame.channel_layout().channels();
        if channels < 1 || channels > 64
            || (channels > 2 && request.channels.is_none()) {
            return Err(AudioError::new(
                "media_audio_layout_unsupported",
                "Audio layout requires an explicit supported channel selection",
            ));
        }
        if let Some((left, right)) = request.channels {
            if left < 0 || right < 0 || left >= channels as i64 || right >= channels as i64 {
                return Err(AudioError::new(
                    "media_audio_layout_unsupported", "Selected source channel is absent",
                ));
            }
        }
        let frame_end = rat_add(
            physical,
            &Rational::new(samples as i64, request.source_sample_rate),
        );
        if let Some(previous_start) = &self.previous_start {
            if physical.cmp_to(previous_start) != std::cmp::Ordering::Greater {
                return Err(AudioError::new(
                    "media_audio_pts_discontinuity",
                    "Decoded audio PTS is not strictly increasing",
                ));
            }
        }
        if let Some(previous_end) = &self.previous_end {
            if physical != previous_end {
                return Err(AudioError::new(
                    "media_audio_pts_discontinuity",
                    "Decoded audio PTS is not sample-contiguous",
                ));
            }
        }
        self.previous_start = Some(*physical);
        self.previous_end = Some(frame_end);
        if frame_end.cmp_to(decode_start) != std::cmp::Ordering::Greater {
            return Ok(());
        }
        if physical.cmp_to(decode_end) != std::cmp::Ordering::Less {
            self.reached_end = true;
            return Ok(());
        }
        let rebased = rat_add(
            &request.timeline_start,
            &rat_sub(
                &rat_sub(physical, &request.physical_first_presentation_time),
                &request.source_start,
            ),
        );
        if exact_ratio(&rebased, phase).is_none() {
            return Err(AudioError::new(
                "media_resample_phase_unrepresentable",
                "Timeline-rebased input PTS is not exact in the selected time base",
            ));
        }
        if self.first_rebased.is_none() {
            self.first_rebased = Some(rebased);
        }
        self.fed_frames += 1;
        self.feed(request, frame, &rebased, phase)
    }

    fn feed(
        &mut self,
        request: &DecodeRequest,
        frame: &mut ffmpeg::frame::Audio,
        rebased: &Rational,
        phase: &Rational,
    ) -> Result<(), AudioError> {
        let dst_format = Self::dst_format(&request.output);
        let dst_layout = Self::dst_layout(&request.output);
        if self.resampler.is_none() {
            let mut resampler = ffmpeg::software::resampling::Context::get(
                frame.format(),
                frame.channel_layout(),
                request.source_sample_rate as u32,
                dst_format,
                dst_layout,
                request.output.sample_rate as u32,
            )
            .map_err(|error| {
                AudioError::new(
                    "media_resample_failed",
                    format!("Unable to create audio resampler: {error}"),
                )
            })?;
            if let Some((left, right)) = request.channels {
                let inputs = frame.channel_layout().channels() as usize;
                let outputs = request.output.channel_count as usize;
                let mut matrix = vec![0.0f64; inputs * outputs];
                if outputs == 2 {
                    matrix[left as usize] = 1.0;
                    matrix[inputs + right as usize] = 1.0;
                } else {
                    matrix[left as usize] += 0.5;
                    matrix[right as usize] += 0.5;
                }
                let status = unsafe {
                    let ptr = resampler.as_mut_ptr();
                    ffi::swr_close(ptr);
                    let set = ffi::swr_set_matrix(ptr, matrix.as_ptr(), inputs as c_int);
                    if set < 0 { set } else { ffi::swr_init(ptr) }
                };
                if status < 0 {
                    return Err(AudioError::new(
                        "media_resample_failed", "Unable to configure source channel selection",
                    ));
                }
            }
            self.resampler = Some(resampler);
        }
        let rebased_pts = exact_ratio(rebased, phase).ok_or_else(|| {
            AudioError::new(
                "media_resample_phase_unrepresentable",
                "Timeline-rebased input PTS is not exact in the selected time base",
            )
        })?;
        if phase.num > i32::MAX as i64 || phase.den > i32::MAX as i64 {
            return Err(AudioError::new(
                "media_resample_phase_unrepresentable",
                "Timeline phase exceeds FFmpeg rational limits",
            ));
        }
        let in_rate = request.source_sample_rate;
        let out_rate = request.output.sample_rate;
        // Mirror libavfilter's `aresample`: scale the rebased input PTS into
        // the resampler's internal unit and let `swr_next_pts` compensate the
        // filter delay before converting, so the emitted frame's timeline
        // position matches the input phase instead of the raw group delay.
        let resampler = self.resampler.as_mut().expect("resampler present");
        let inpts = unsafe {
            ffi::av_rescale(rebased_pts, phase.num * out_rate * in_rate, phase.den)
        };
        let outpts = unsafe { ffi::swr_next_pts(resampler.as_mut_ptr(), inpts) };
        let start = rounded_div(outpts, in_rate);
        let samples = frame.samples();
        let bound =
            unsafe { ffi::swr_get_out_samples(resampler.as_mut_ptr(), samples as c_int) };
        let capacity = (if bound < 1 { 1 } else { bound as usize }) + 1024;
        let mut output = ffmpeg::frame::Audio::new(dst_format, capacity, dst_layout);
        let converted = unsafe {
            ffi::swr_convert(
                resampler.as_mut_ptr(),
                (*output.as_mut_ptr()).data.as_mut_ptr(),
                capacity as c_int,
                (*frame.as_ptr()).data.as_ptr() as *const *const u8,
                samples as c_int,
            )
        };
        if converted < 0 {
            return Err(AudioError::new(
                "media_resample_failed",
                "AudioResampler rejected Timeline-rebased input",
            ));
        }
        self.push_output(request, start, &output, converted as usize)
    }

    fn flush(&mut self, request: &DecodeRequest) -> Result<(), AudioError> {
        if self.resampler.is_none() {
            return Ok(());
        }
        let dst_format = Self::dst_format(&request.output);
        let dst_layout = Self::dst_layout(&request.output);
        let in_rate = request.source_sample_rate;
        loop {
            let resampler = self.resampler.as_mut().expect("checked above");
            let outpts = unsafe { ffi::swr_next_pts(resampler.as_mut_ptr(), i64::MIN) };
            let start = rounded_div(outpts, in_rate);
            let bound = unsafe { ffi::swr_get_out_samples(resampler.as_mut_ptr(), 0) };
            let capacity = (if bound < 1 { 1 } else { bound as usize }) + 1024;
            let mut output =
                ffmpeg::frame::Audio::new(dst_format, capacity, dst_layout);
            let converted = unsafe {
                ffi::swr_convert(
                    resampler.as_mut_ptr(),
                    (*output.as_mut_ptr()).data.as_mut_ptr(),
                    capacity as c_int,
                    ptr::null(),
                    0,
                )
            };
            if converted < 0 {
                return Err(AudioError::new(
                    "media_resample_failed",
                    "Unable to flush the audio resampler",
                ));
            }
            if converted == 0 {
                break;
            }
            self.push_output(request, start, &output, converted as usize)?;
        }
        Ok(())
    }

    fn push_output(
        &mut self,
        request: &DecodeRequest,
        start: i64,
        output: &ffmpeg::frame::Audio,
        converted: usize,
    ) -> Result<(), AudioError> {
        if converted == 0 {
            return Ok(());
        }
        let channel_count = request.output.channel_count as usize;
        let float_bytes = converted * channel_count * 4;
        let raw = output.data(0);
        if raw.len() < float_bytes {
            return Err(AudioError::new(
                "media_resample_output_short",
                "Resampled audio plane is shorter than its sample count",
            ));
        }
        let payload = convert_resampled_to_spec(&raw[..float_bytes], &request.output);
        self.parts.push((start, payload));
        Ok(())
    }
}

/// Convert unclamped compact float32 samples to the requested output format.
///
/// `Float32` is passed through unchanged so a contribution keeps its headroom
/// for the shared mixer; integer formats use the single documented quantize
/// policy (round half away from zero, then saturate).
fn convert_resampled_to_spec(raw: &[u8], output: &AudioSpec) -> Vec<u8> {
    if output.sample_format == SampleFormat::Float32 {
        return raw.to_vec();
    }
    let totals: Vec<f64> = raw
        .chunks_exact(4)
        .map(|chunk| f32::from_le_bytes([chunk[0], chunk[1], chunk[2], chunk[3]]) as f64)
        .collect();
    quantize(&totals, output)
}

/// `ROUNDED_DIV`, matching libavfilter's output PTS rounding.
fn rounded_div(value: i64, divisor: i64) -> i64 {
    if value > 0 {
        (value + (divisor >> 1)) / divisor
    } else {
        (value - (divisor >> 1)) / divisor
    }
}

/// One open bound Audio Stream reused across consecutive decodes.
///
/// The session is not thread-safe: its owning consumer serializes every call.
/// `Send` is asserted so the binding can release the GIL around the blocking
/// open/read/seek while the cache stays behind the mixer's mutex.
struct DecodeSession {
    media_path: String,
    container_stream_index: i64,
    format_stream_id: Option<i64>,
    input: ffmpeg::format::context::Input,
    parameters: ffmpeg::codec::Parameters,
    stream_time_base: Rational,
    physical_first: Rational,
    source_sample_rate: i64,
}

unsafe impl Send for DecodeSession {}

impl DecodeSession {
    fn matches(&self, request: &DecodeRequest) -> bool {
        self.media_path == request.media_path
            && self.container_stream_index == request.container_stream_index
            && self.format_stream_id == request.format_stream_id
    }
}

/// Bounded demux accounting for one DSP session owner.
///
/// These counters describe what the *demuxer* handed back through
/// `av_read_frame`: packet count and `AVPacket.size` payload bytes, split into
/// the stream the request bound and every other stream of the same container.
/// They are not physical disk I/O, not file size, and carry no timing; a
/// container demuxer may consume file bytes without returning a packet (for
/// example when a stream is discarded) or return packets of a stream this
/// session never decodes.  Counters accumulate across all decode calls of one
/// [`SessionCache`] and are reset explicitly.
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq)]
pub struct DemuxStats {
    pub consumed_packets: u64,
    pub consumed_payload_bytes: u64,
    pub foreign_packets: u64,
    pub foreign_payload_bytes: u64,
}

#[derive(Debug, Default)]
struct DemuxCounters {
    consumed_packets: AtomicU64,
    consumed_payload_bytes: AtomicU64,
    foreign_packets: AtomicU64,
    foreign_payload_bytes: AtomicU64,
}

impl DemuxCounters {
    fn record(&self, consumed: bool, payload_bytes: u64) {
        let (packets, bytes) = if consumed {
            (&self.consumed_packets, &self.consumed_payload_bytes)
        } else {
            (&self.foreign_packets, &self.foreign_payload_bytes)
        };
        packets.fetch_add(1, Ordering::Relaxed);
        bytes.fetch_add(payload_bytes, Ordering::Relaxed);
    }

    fn snapshot(&self) -> DemuxStats {
        DemuxStats {
            consumed_packets: self.consumed_packets.load(Ordering::Relaxed),
            consumed_payload_bytes: self.consumed_payload_bytes.load(Ordering::Relaxed),
            foreign_packets: self.foreign_packets.load(Ordering::Relaxed),
            foreign_payload_bytes: self.foreign_payload_bytes.load(Ordering::Relaxed),
        }
    }

    fn reset(&self) {
        self.consumed_packets.store(0, Ordering::Relaxed);
        self.consumed_payload_bytes.store(0, Ordering::Relaxed);
        self.foreign_packets.store(0, Ordering::Relaxed);
        self.foreign_payload_bytes.store(0, Ordering::Relaxed);
    }
}

/// Bounded LRU cache of open decode sessions owned by one DSP consumer.
///
/// Reusing the open container keeps the one-time demuxer parse (and its
/// benign container-metadata warnings) out of continuous playback while
/// keeping at most `budget` file handles alive.  `clear()` is the explicit
/// release boundary for tab switch and close.
pub struct SessionCache {
    budget: usize,
    sessions: Vec<DecodeSession>,
    opened: u64,
    demux: Arc<DemuxCounters>,
}

impl SessionCache {
    pub fn new(budget: usize) -> Self {
        SessionCache {
            budget: budget.max(1),
            sessions: Vec::new(),
            opened: 0,
            demux: Arc::new(DemuxCounters::default()),
        }
    }

    pub fn clear(&mut self) {
        self.sessions.clear();
    }

    pub fn retained(&self) -> usize {
        self.sessions.len()
    }

    pub fn opened(&self) -> u64 {
        self.opened
    }

    /// Demuxer-level packet/byte counters of this session owner.
    pub fn demux_stats(&self) -> DemuxStats {
        self.demux.snapshot()
    }

    pub fn reset_demux_stats(&self) {
        self.demux.reset();
    }

    fn demux_counters(&self) -> Arc<DemuxCounters> {
        Arc::clone(&self.demux)
    }

    fn acquire<IO: BlockingIo>(
        &mut self,
        request: &DecodeRequest,
        io: &IO,
        cancelled: &mut dyn FnMut() -> bool,
    ) -> Result<&mut DecodeSession, AudioError> {
        if let Some(position) = self
            .sessions
            .iter()
            .position(|session| session.matches(request))
        {
            let session = self.sessions.remove(position);
            self.sessions.insert(0, session);
            return Ok(&mut self.sessions[0]);
        }
        let session = open_session(request, io, cancelled, &self.demux)?;
        self.opened += 1;
        self.sessions.insert(0, session);
        self.sessions.truncate(self.budget);
        Ok(&mut self.sessions[0])
    }
}

/// Restrict one decode session's demuxing to the single stream it consumes.
///
/// `AVStream.discard` is libavformat's documented switch for packets that do
/// not need to be demuxed (`AVDISCARD_ALL`).  The MP4/MOV demuxer honours it on
/// the packet path: a discarded stream's samples are not read at all
/// (`mov_read_packet` guards its `avio_seek` with
/// `st->discard != AVDISCARD_ALL`) and are never returned by `av_read_frame`.
/// `av_seek_frame` only uses the requested stream as its time base; it is not
/// `avformat_seek_file`'s "closest point where every active stream can be
/// presented" search, and this session does not rely on such a guarantee —
/// after the seek the demuxer repositions every stream, and the discarded ones
/// then cost index bookkeeping instead of sample reads.  A session that keeps
/// unrelated streams active therefore reads and returns every packet between
/// the container's last video keyframe and the requested window; declaring them
/// discarded bounds the work to the bound Audio Stream, as mpv
/// (`select_tracks`) and MLT (`set_up_discard`) do per context.
///
/// The bound stream is set to `AVDISCARD_DEFAULT` (not `NONE`) so the demuxer
/// keeps its normal "useless packet" policy.  Nothing outside this session's
/// own `AVFormatContext` is touched, so other sessions, other audio tracks and
/// the video executor keep their own stream selection.
fn restrict_demux_to_stream(
    input: &mut ffmpeg::format::context::Input,
    target: i64,
) {
    let context = unsafe { input.as_mut_ptr() };
    unsafe {
        let streams = (*context).streams;
        for position in 0..(*context).nb_streams {
            let stream = *streams.add(position as usize);
            if stream.is_null() {
                continue;
            }
            (*stream).discard = if position as i64 == target {
                ffmpeg::Discard::Default.into()
            } else {
                ffmpeg::Discard::All.into()
            };
        }
    }
}

fn open_session<IO: BlockingIo>(
    request: &DecodeRequest,
    io: &IO,
    cancelled: &mut dyn FnMut() -> bool,
    demux: &DemuxCounters,
) -> Result<DecodeSession, AudioError> {
    let path = Path::new(&request.media_path);
    if !path.exists() {
        return Err(AudioError::new(
            "media_file_missing",
            format!("Media file does not exist: {}", request.media_path),
        ));
    }
    if !path.is_file() {
        return Err(AudioError::new(
            "media_not_file",
            format!("Media path is not a file: {}", request.media_path),
        ));
    }
    ensure_ffmpeg_initialized().map_err(|error| {
        AudioError::new(
            "media_open_failed",
            format!("Unable to initialize FFmpeg: {}", error.message()),
        )
    })?;

    let mut input = io
        .detached(|| ffmpeg::format::input(path))
        .map_err(|error| {
            AudioError::new(
                open_failure_code(&error),
                format!("Unable to open media file {}: {error}", request.media_path),
            )
        })?;

    let index = request.container_stream_index;
    let (parameters, stream_time_base, start_timestamp, mut decoder) = {
        let stream = input
            .streams()
            .find(|candidate| candidate.index() as i64 == index)
            .ok_or_else(|| {
                AudioError::indexed(
                    "media_binding_index_missing",
                    "Bound global container stream index is absent",
                    index,
                )
            })?;
        if stream.parameters().medium() != ffmpeg::media::Type::Audio {
            return Err(AudioError::indexed(
                "media_binding_kind_mismatch",
                "Physical stream kind does not match the saved binding",
                index,
            ));
        }
        if let Some(expected) = request.format_stream_id {
            if stream.id() as i64 != expected {
                return Err(AudioError::indexed(
                    "media_binding_id_mismatch",
                    "Physical format-specific stream ID does not match the saved binding",
                    index,
                ));
            }
        }
        let raw_time_base = stream.time_base();
        let stream_time_base =
            Rational::from_i32s(raw_time_base.numerator(), raw_time_base.denominator());
        if !stream_time_base.is_positive() {
            return Err(AudioError::indexed(
                "media_audio_timing_unavailable",
                "Bound stream has no usable time base",
                index,
            ));
        }
        let parameters = stream.parameters();
        let context = ffmpeg::codec::context::Context::from_parameters(parameters.clone())
            .map_err(|error| {
                AudioError::new(
                    "media_open_failed",
                    format!(
                        "Unable to open audio decoder for {}: {error}",
                        request.media_path
                    ),
                )
            })?;
        let decoder = context.decoder().audio().map_err(|error| {
            AudioError::new(
                "media_open_failed",
                format!(
                    "Unable to open audio decoder for {}: {error}",
                    request.media_path
                ),
            )
        })?;
        (
            parameters,
            stream_time_base,
            stream.start_time(),
            decoder,
        )
    };

    // Declare which container streams this session consumes *before* the first
    // read or seek, so no unrelated packet is demuxed for this session.
    restrict_demux_to_stream(&mut input, index);

    let source_rate = decoder.rate() as i64;
    if source_rate != request.source_sample_rate {
        return Err(AudioError::indexed(
            "media_audio_sample_rate_mismatch",
            "Physical and approved audio sample rates differ",
            index,
        ));
    }
    let physical_first = if start_timestamp == ffi::AV_NOPTS_VALUE {
        decode_first_presentation_time(
            &input,
            index,
            &mut decoder,
            &stream_time_base,
            io,
            cancelled,
            demux,
        )?
    } else {
        physical_time(start_timestamp, &stream_time_base)
    };
    if physical_first != request.physical_first_presentation_time {
        return Err(AudioError::indexed(
            "media_audio_timing_unavailable",
            "Physical audio first PTS differs from the approved observation",
            index,
        ));
    }
    Ok(DecodeSession {
        media_path: request.media_path.clone(),
        container_stream_index: index,
        format_stream_id: request.format_stream_id,
        input,
        parameters,
        stream_time_base,
        physical_first,
        source_sample_rate: source_rate,
    })
}

/// Decode one exact Audio Stream onto the absolute Timeline output grid.
pub fn decode_segment<IO: BlockingIo>(
    request: &DecodeRequest,
    cache: &mut SessionCache,
    io: &IO,
    cancelled: &mut dyn FnMut() -> bool,
) -> Result<DecodedSegment, AudioError> {
    if cancelled() {
        return Err(AudioError::Cancelled);
    }
    if request.speed.num != request.speed.den {
        return decode_stretched(request, cache, io, cancelled);
    }
    if request.binding_kind != "audio" {
        return Err(AudioError::indexed(
            "media_binding_kind_mismatch",
            "Saved binding is not an audio binding",
            request.container_stream_index,
        ));
    }

    let timeline_end = rat_add(&request.timeline_start, &request.timeline_duration);
    let source_end = rat_add(&request.source_start, &request.source_duration);
    let output_start_frame =
        sample_index_at_or_after(&request.timeline_start, request.output.sample_rate);
    let output_end_frame =
        sample_index_at_or_after(&timeline_end, request.output.sample_rate);

    let index = request.container_stream_index;
    let demux = cache.demux_counters();
    let session = cache.acquire(request, io, cancelled)?;
    if session.source_sample_rate != request.source_sample_rate {
        return Err(AudioError::indexed(
            "media_audio_sample_rate_mismatch",
            "Physical and approved audio sample rates differ",
            index,
        ));
    }
    if session.physical_first != request.physical_first_presentation_time {
        return Err(AudioError::indexed(
            "media_audio_timing_unavailable",
            "Physical audio first PTS differs from the approved observation",
            index,
        ));
    }
    let stream_time_base = session.stream_time_base;
    let physical_first = session.physical_first;
    // A fresh decoder per decode preserves the exact decoder-open semantics
    // (codec priming/delay) that the previous per-call container open had;
    // only the container parse is reused.
    let decoder_context =
        ffmpeg::codec::context::Context::from_parameters(session.parameters.clone()).map_err(
            |error| {
                AudioError::new(
                    "media_open_failed",
                    format!(
                        "Unable to open audio decoder for {}: {error}",
                        request.media_path
                    ),
                )
            },
        )?;
    let mut decoder = decoder_context.decoder().audio().map_err(|error| {
        AudioError::new(
            "media_open_failed",
            format!(
                "Unable to open audio decoder for {}: {error}",
                request.media_path
            ),
        )
    })?;

    let phase = phase_time_base(
        &request.timeline_start,
        &request.source_start,
        &physical_first,
        &stream_time_base,
        request.source_sample_rate,
        request.output.sample_rate,
    )?;

    if output_end_frame <= output_start_frame {
        return Ok(DecodedSegment {
            output_start_frame,
            output_end_frame,
            phase_time_base: phase,
            first_rebased_input_time: None,
            blocks: Vec::new(),
        });
    }

    let physical_start = rat_add(&physical_first, &request.source_start);
    let physical_end = rat_add(&physical_first, &source_end);
    let preroll = Rational::new(PREROLL.0, PREROLL.1);
    let decode_start = rat_max(&physical_first, &rat_sub(&physical_start, &preroll));
    let decode_end = rat_add(&physical_end, &preroll);

    let context = unsafe { session.input.as_ptr() } as *mut ffi::AVFormatContext;
    // Seek to the decode-window start rather than the output-window start so
    // the codec keeps the preroll history that makes a subrange decode phase
    // consistent with a continuous decode of the same source.
    let timestamp = decode_start.div_floor(&stream_time_base);
    let seek_result = io.seek_frame(context, index as c_int, timestamp);
    if seek_result < 0 {
        return Err(AudioError::new(
            "media_seek_failed",
            "Unable to seek media file",
        ));
    }
    io.detached(|| unsafe { ffi::avcodec_flush_buffers(decoder.as_mut_ptr()) });

    let packet = OwnedPacket::new()?;
    let mut state = SegmentDecoder::new();
    let is_aac = decoder.id() == ffmpeg::codec::Id::AAC;
    let mut aac_packet_span: Option<(Rational, Rational)> = None;
    let mut aac_packet_anchored = false;
    let mut eof_sent = false;
    loop {
        if cancelled() {
            return Err(AudioError::Cancelled);
        }
        let mut frame = ffmpeg::frame::Audio::empty();
        let received = io.detached(|| unsafe {
            ffi::avcodec_receive_frame(decoder.as_mut_ptr(), frame.as_mut_ptr())
        });
        if received == 0 {
            let physical = if let Some(pts) = frame.pts() {
                let physical = physical_time(pts, &stream_time_base);
                aac_packet_anchored =
                    aac_packet_span.is_some_and(|(start, _)| physical == start);
                physical
            } else {
                // AAC may return several frames from a single timestamped packet.
                // Recover continuation timing only inside that packet's duration.
                state.previous_end.filter(|start| {
                    aac_packet_anchored && aac_packet_span.is_some_and(|(_, end)| {
                        let duration =
                            Rational::new(frame.samples() as i64, request.source_sample_rate);
                        rat_add(start, &duration).cmp_to(&end) != std::cmp::Ordering::Greater
                    })
                }).ok_or_else(|| AudioError::new(
                    "media_audio_pts_discontinuity",
                    "Decoded audio frame has no usable PTS/time base",
                ))?
            };
            io.detached(|| {
                state.handle_frame(
                    request,
                    &mut frame,
                    &physical,
                    &decode_start,
                    &decode_end,
                    &phase,
                )
            })?;
            if state.reached_end {
                break;
            }
            continue;
        }
        if received == ffi::AVERROR(ffi::EAGAIN) {
            // Need more packets.
        } else if received == ffi::AVERROR_EOF {
            break;
        } else {
            return Err(AudioError::new(
                "media_decode_failed",
                "Unable to decode audio media file",
            ));
        }
        if eof_sent {
            break;
        }
        aac_packet_span = None;
        aac_packet_anchored = false;
        unsafe { ffi::av_packet_unref(packet.as_ptr()) };
        let packet_ptr = packet.as_ptr() as usize;
        let read = io.read_frame(context, packet.as_ptr());
        if read == ffi::AVERROR_EOF {
            let sent = io.detached(|| unsafe {
                ffi::avcodec_send_packet(decoder.as_mut_ptr(), ptr::null())
            });
            if sent < 0 && sent != ffi::AVERROR(ffi::EAGAIN) {
                return Err(AudioError::new(
                    "media_decode_failed",
                    "Unable to flush audio media file",
                ));
            }
            eof_sent = true;
            continue;
        }
        if read < 0 {
            return Err(AudioError::new(
                "media_decode_failed",
                "Unable to read media file",
            ));
        }
        let packet_stream = unsafe { (*packet.as_ptr()).stream_index } as i64;
        demux.record(
            packet_stream == index,
            unsafe { (*packet.as_ptr()).size }.max(0) as u64,
        );
        if packet_stream != index {
            continue;
        }
        let (packet_pts, packet_duration) = unsafe {
            ((*packet.as_ptr()).pts, (*packet.as_ptr()).duration)
        };
        let sent = io.detached(|| unsafe {
            ffi::avcodec_send_packet(
                decoder.as_mut_ptr(),
                packet_ptr as *mut ffi::AVPacket,
            )
        });
        if sent < 0 && sent != ffi::AVERROR(ffi::EAGAIN) {
            return Err(AudioError::new(
                "media_decode_failed",
                "Unable to decode audio media file",
            ));
        }
        if sent == 0 && is_aac && packet_pts != ffi::AV_NOPTS_VALUE && packet_duration > 0 {
            let start = physical_time(packet_pts, &stream_time_base);
            let duration = physical_time(packet_duration, &stream_time_base);
            aac_packet_span = Some((start, rat_add(&start, &duration)));
        }
    }

    if cancelled() {
        return Err(AudioError::Cancelled);
    }
    if state.fed_frames == 0 || state.first_rebased.is_none() {
        return Err(AudioError::new(
            "media_audio_sample_unavailable",
            "No decoded audio samples cover the requested source range",
        ));
    }
    io.detached(|| state.flush(request))?;
    let payload = crop_contiguous_output(
        &state.parts,
        output_start_frame,
        output_end_frame,
        request.output.bytes_per_frame(),
    )?;
    let blocks = split_payload(
        &payload,
        output_start_frame,
        output_end_frame,
        &request.output,
        &request.block_target,
    )?;
    Ok(DecodedSegment {
        output_start_frame,
        output_end_frame,
        phase_time_base: phase,
        first_rebased_input_time: state.first_rebased,
        blocks,
    })
}

/// Fixed-grain overlap-add hop in output frames.
///
/// A 1024-frame Hann grain at 48 kHz is a ~21 ms window with a 512-frame hop, so
/// two neighbouring grains sum to exactly unity gain. The grain grid is anchored
/// on absolute output frames and every analysis position is derived from the
/// contribution's invariant phase, so adjacent demand windows of the same
/// contribution produce identical samples at their shared boundary.
const STRETCH_HOP_FRAMES: i64 = 512;

/// Pitch-preserving constant-speed audio stretch (``TE-UC-001``, ``AUD-REQ-113``).
///
/// The source window is decoded through the ordinary exact path with an
/// identity mapping, then re-synthesized with a fixed-grain overlap-add: every
/// output grain reads its source at the mapped position and native rate, so the
/// Program length changes while the pitch does not. Length is exact by
/// construction. No alternative speed, no silence substitution and no second
/// decoder is used: an unusable window is a typed media error.
fn decode_stretched<IO: BlockingIo>(
    request: &DecodeRequest,
    cache: &mut SessionCache,
    io: &IO,
    cancelled: &mut dyn FnMut() -> bool,
) -> Result<DecodedSegment, AudioError> {
    let rate = request.output.sample_rate;
    let channels = request.output.channel_count;
    if rate <= 0 || channels <= 0 || channels > 8 {
        return Err(AudioError::new(
            "media_audio_timing_unavailable",
            "Audio time-stretch requires a supported output spec",
        ));
    }
    if !request.speed.is_positive() {
        return Err(AudioError::new(
            "media_audio_timing_unavailable",
            "Audio time-stretch requires a positive speed",
        ));
    }
    let channel_count = channels as usize;
    let timeline_end = rat_add(&request.timeline_start, &request.timeline_duration);
    let source_end = rat_add(&request.source_start, &request.source_duration);
    let out_start = sample_index_at_or_after(&request.timeline_start, rate);
    let out_end = sample_index_at_or_after(&timeline_end, rate);
    let source_first = sample_index_at_or_after(&request.source_start, rate);
    let source_last = sample_index_at_or_after(&source_end, rate);
    if out_end <= out_start || source_last <= source_first {
        return Err(AudioError::new(
            "media_audio_sample_unavailable",
            "Audio time-stretch window is empty",
        ));
    }

    let hop = STRETCH_HOP_FRAMES;
    let grain = hop * 2;
    // Analysis frame of the grain whose synthesis starts at output frame `k` is
    // `phase + k * speed`. `phase` is invariant for the whole contribution
    // because `source_first` and `out_start` shift together, so a window that
    // starts later in the same contribution keeps the same grain lattice.
    let phase = rat_sub(
        &Rational::from_i64(source_first),
        &rat_mul(&Rational::from_i64(out_start), &request.speed),
    );
    let extension = rat_mul(&Rational::from_i64(grain), &request.speed)
        .checked_round_to_i64()
        .unwrap_or(grain)
        .max(0);
    let head = extension.min(source_first);
    let tail = extension + grain;

    let (buffer_first, pcm) = decode_extended_source(
        request,
        cache,
        io,
        cancelled,
        source_first - head,
        source_last + tail,
        rate,
        channels,
        source_first,
        source_last,
    )?;
    let buffer_last = buffer_first + (pcm.len() as i64) / channels;

    let mut weights = Vec::with_capacity(grain as usize);
    for index in 0..grain {
        let angle = 2.0 * std::f64::consts::PI * (index as f64) / (grain as f64);
        weights.push(0.5 - 0.5 * angle.cos());
    }

    let out_frames = (out_end - out_start) as usize;
    let mut totals = vec![0.0f64; out_frames * channel_count];
    let first_grain = (out_start - hop).div_euclid(hop);
    let last_grain = out_end.div_euclid(hop);
    for grain_index in first_grain..=last_grain {
        if cancelled() {
            return Err(AudioError::Cancelled);
        }
        let synthesis_start = grain_index * hop;
        let analysis = rat_add(
            &phase,
            &rat_mul(&Rational::from_i64(synthesis_start), &request.speed),
        );
        let analysis_start = analysis.checked_round_to_i64().ok_or_else(|| {
            AudioError::new(
                "media_audio_timing_unavailable",
                "Audio time-stretch analysis position is not representable",
            )
        })?;
        let begin = synthesis_start.max(out_start);
        let finish = (synthesis_start + grain).min(out_end);
        if finish <= begin {
            continue;
        }
        for frame in begin..finish {
            let weight = weights[(frame - synthesis_start) as usize];
            if weight == 0.0 {
                continue;
            }
            let source_frame = analysis_start + (frame - synthesis_start);
            if source_frame < buffer_first || source_frame >= buffer_last {
                continue;
            }
            let source_offset =
                (source_frame - buffer_first) as usize * channel_count;
            let out_offset = ((frame - out_start) as usize) * channel_count;
            for channel in 0..channel_count {
                totals[out_offset + channel] +=
                    weight * pcm[source_offset + channel] as f64;
            }
        }
    }

    let payload = quantize(&totals, &request.output);
    let blocks = split_payload(
        &payload,
        out_start,
        out_end,
        &request.output,
        &request.block_target,
    )?;
    Ok(DecodedSegment {
        output_start_frame: out_start,
        output_end_frame: out_end,
        phase_time_base: Rational::new(1, rate),
        first_rebased_input_time: None,
        blocks,
    })
}

/// Decode ``[first, last)`` source frames as interleaved float32.
///
/// The window is widened by the grain context the overlap-add needs. When the
/// Stream has no material there, the extension is reduced step by step instead
/// of changing the speed or inventing audio.
fn decode_extended_source<IO: BlockingIo>(
    request: &DecodeRequest,
    cache: &mut SessionCache,
    io: &IO,
    cancelled: &mut dyn FnMut() -> bool,
    first: i64,
    last: i64,
    rate: i64,
    channels: i64,
    source_first: i64,
    source_last: i64,
) -> Result<(i64, Vec<f32>), AudioError> {
    let float_spec = AudioSpec {
        sample_rate: rate,
        channel_count: channels,
        sample_format: SampleFormat::Float32,
    };
    let head = source_first - first;
    let tail = last - source_last;
    let windows = [
        (source_first - head, source_last + tail),
        (source_first, source_last + tail),
        (source_first, source_last),
    ];
    let mut last_error = None;
    for (begin, finish) in windows {
        if finish <= begin {
            continue;
        }
        let sub = DecodeRequest {
            channels: request.channels,
            media_path: request.media_path.clone(),
            timeline_start: Rational::from_i128(begin as i128, rate as i128),
            timeline_duration: Rational::from_i128(
                (finish - begin) as i128,
                rate as i128,
            ),
            source_start: Rational::from_i128(begin as i128, rate as i128),
            source_duration: Rational::from_i128(
                (finish - begin) as i128,
                rate as i128,
            ),
            physical_first_presentation_time: request.physical_first_presentation_time,
            source_sample_rate: request.source_sample_rate,
            binding_kind: request.binding_kind.clone(),
            container_stream_index: request.container_stream_index,
            format_stream_id: request.format_stream_id,
            output: float_spec,
            block_target: request.block_target,
            speed: Rational::new(1, 1),
        };
        match decode_segment(&sub, cache, io, cancelled) {
            Ok(segment) => {
                let mut pcm = Vec::new();
                for block in &segment.blocks {
                    decode_f32_payload(&block.payload, &mut pcm)?;
                }
                return Ok((begin, pcm));
            }
            Err(AudioError::Cancelled) => return Err(AudioError::Cancelled),
            Err(error) => last_error = Some(error),
        }
    }
    Err(last_error.unwrap_or_else(|| {
        AudioError::new(
            "media_audio_sample_unavailable",
            "No decoded audio samples cover the requested source range",
        )
    }))
}

fn rat_mul(left: &Rational, right: &Rational) -> Rational {
    Rational::from_i128(
        left.num as i128 * right.num as i128,
        left.den as i128 * right.den as i128,
    )
}

fn decode_f32_payload(
    payload: &[u8],
    output: &mut Vec<f32>,
) -> Result<(), AudioError> {
    if payload.len() % 4 != 0 {
        return Err(AudioError::new(
            "media_resample_output_short",
            "Decoded float32 payload is not frame aligned",
        ));
    }
    for chunk in payload.chunks_exact(4) {
        output.push(f32::from_le_bytes([chunk[0], chunk[1], chunk[2], chunk[3]]));
    }
    Ok(())
}

fn decode_first_presentation_time<IO: BlockingIo>(
    input: &ffmpeg::format::context::Input,
    index: i64,
    decoder: &mut ffmpeg::decoder::Audio,
    stream_time_base: &Rational,
    io: &IO,
    cancelled: &mut dyn FnMut() -> bool,
    demux: &DemuxCounters,
) -> Result<Rational, AudioError> {
    let context = unsafe { input.as_ptr() } as *mut ffi::AVFormatContext;
    let packet = OwnedPacket::new()?;
    let mut eof_sent = false;
    loop {
        if cancelled() {
            return Err(AudioError::Cancelled);
        }
        let mut frame = ffmpeg::frame::Audio::empty();
        let received = io.detached(|| unsafe {
            ffi::avcodec_receive_frame(decoder.as_mut_ptr(), frame.as_mut_ptr())
        });
        if received == 0 {
            if let Some(pts) = frame.pts() {
                return Ok(physical_time(pts, stream_time_base));
            }
            continue;
        }
        if received == ffi::AVERROR(ffi::EAGAIN) {
            // Need more packets.
        } else if received == ffi::AVERROR_EOF {
            break;
        } else {
            return Err(AudioError::new(
                "media_audio_timing_unavailable",
                "Bound stream has no first presentation PTS",
            ));
        }
        if eof_sent {
            break;
        }
        unsafe { ffi::av_packet_unref(packet.as_ptr()) };
        let packet_ptr = packet.as_ptr() as usize;
        let read = io.read_frame(context, packet.as_ptr());
        if read == ffi::AVERROR_EOF {
            let sent = io.detached(|| unsafe {
                ffi::avcodec_send_packet(decoder.as_mut_ptr(), ptr::null())
            });
            if sent < 0 && sent != ffi::AVERROR(ffi::EAGAIN) {
                break;
            }
            eof_sent = true;
            continue;
        }
        if read < 0 {
            break;
        }
        let packet_stream = unsafe { (*packet.as_ptr()).stream_index } as i64;
        demux.record(
            packet_stream == index,
            unsafe { (*packet.as_ptr()).size }.max(0) as u64,
        );
        if packet_stream != index {
            continue;
        }
        let sent = io.detached(|| unsafe {
            ffi::avcodec_send_packet(decoder.as_mut_ptr(), packet_ptr as *mut ffi::AVPacket)
        });
        if sent < 0 && sent != ffi::AVERROR(ffi::EAGAIN) {
            break;
        }
    }
    Err(AudioError::new(
        "media_audio_timing_unavailable",
        "Bound stream has no first presentation PTS",
    ))
}

fn crop_contiguous_output(
    parts: &[(i64, Vec<u8>)],
    output_start: i64,
    output_end: i64,
    frame_bytes: usize,
) -> Result<Vec<u8>, AudioError> {
    let mut cursor = output_start;
    let mut payload = Vec::new();
    for (part_start, raw) in parts {
        let part_frames = (raw.len() / frame_bytes) as i64;
        let part_end = part_start + part_frames;
        if part_end <= cursor || *part_start >= output_end {
            continue;
        }
        let take_start = cursor.max(*part_start);
        if take_start > cursor {
            return Err(AudioError::new(
                "media_resample_output_short",
                "Resampled output has a gap before the canonical Timeline window",
            ));
        }
        let take_end = part_end.min(output_end);
        let byte_start = ((take_start - part_start) as usize) * frame_bytes;
        let byte_end = ((take_end - part_start) as usize) * frame_bytes;
        payload.extend_from_slice(&raw[byte_start..byte_end]);
        cursor = take_end;
        if cursor == output_end {
            break;
        }
    }
    if cursor != output_end {
        return Err(AudioError::new(
            "media_resample_output_short",
            "Resampled output does not cover the canonical Timeline window",
        ));
    }
    Ok(payload)
}

fn split_payload(
    payload: &[u8],
    output_start: i64,
    output_end: i64,
    output: &AudioSpec,
    block_target: &Rational,
) -> Result<Vec<PcmBlock>, AudioError> {
    let frame_bytes = output.bytes_per_frame();
    let expected = ((output_end - output_start) as usize) * frame_bytes;
    if payload.len() != expected {
        return Err(AudioError::new(
            "media_resample_output_short",
            "PCM payload length does not match the canonical output window",
        ));
    }
    let block_frames = sample_index_at_or_after(block_target, output.sample_rate).max(1);
    let mut blocks = Vec::new();
    let mut frame = output_start;
    while frame < output_end {
        let block_end = (frame + block_frames).min(output_end);
        let byte_start = ((frame - output_start) as usize) * frame_bytes;
        let byte_end = ((block_end - output_start) as usize) * frame_bytes;
        blocks.push(PcmBlock {
            output_start_frame: frame,
            output_end_frame: block_end,
            payload: payload[byte_start..byte_end].to_vec(),
        });
        frame = block_end;
    }
    Ok(blocks)
}

// ---------------------------------------------------------------------------
// Shared mix kernel
// ---------------------------------------------------------------------------

/// Sum normalized `float32` payloads and convert once to `output`.
pub fn mix_pcm_payloads(
    payloads: &[Vec<u8>],
    frame_count: i64,
    output: &AudioSpec,
) -> Result<Vec<u8>, AudioError> {
    if frame_count < 0 {
        return Err(AudioError::new(
            "media_audio_mix_invalid",
            "frame_count must be non-negative",
        ));
    }
    let item_count = (frame_count * output.channel_count) as usize;
    let expected_bytes = item_count * _NORMALIZED_SAMPLE_BYTES;
    for payload in payloads {
        if payload.len() != expected_bytes {
            return Err(AudioError::new(
                "media_audio_mix_invalid",
                "Contribution payload does not match the output window",
            ));
        }
    }
    let mut totals = vec![0.0f64; item_count];
    for payload in payloads {
        for (index, total) in totals.iter_mut().enumerate() {
            let offset = index * _NORMALIZED_SAMPLE_BYTES;
            let value = f32::from_le_bytes([
                payload[offset],
                payload[offset + 1],
                payload[offset + 2],
                payload[offset + 3],
            ]);
            *total += value as f64;
        }
    }
    Ok(quantize(&totals, output))
}

pub type MeterPeaks = Vec<(String, Vec<f64>)>;

/// One contribution's linear audio-fade envelope on the output frame grid.
///
/// All four values are output frame indices relative to the mixed window's
/// first sample; they may be negative or beyond the window, and the per-sample
/// gain clamps them. The head ramp runs from `start` to `fade_in_end`, the tail
/// ramp from `fade_out_start` to `end`, and the two multiply where they
/// overlap, so a preserved fade that outlives a shortened Clip stays
/// deterministic instead of being rewritten.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct FadeEnvelope {
    pub start: i64,
    pub fade_in_end: i64,
    pub fade_out_start: i64,
    pub end: i64,
}

impl FadeEnvelope {
    fn validate(self) -> Result<Self, AudioError> {
        if self.start > self.fade_in_end || self.fade_out_start > self.end {
            return Err(AudioError::new(
                "media_audio_mix_invalid",
                "Invalid audio fade envelope ordering",
            ));
        }
        Ok(self)
    }

    /// The exact linear fade gain of one output frame inside this window.
    pub fn gain_at(self, sample: i64) -> f64 {
        let mut gain = 1.0f64;
        let fade_in = self.fade_in_end - self.start;
        if fade_in > 0 {
            let position = (sample - self.start) as f64 / fade_in as f64;
            gain *= position.clamp(0.0, 1.0);
        }
        let fade_out = self.end - self.fade_out_start;
        if fade_out > 0 {
            let remaining = (self.end - sample) as f64 / fade_out as f64;
            gain *= remaining.clamp(0.0, 1.0);
        }
        gain
    }
}

/// One ordered contribution with its Program-decided controls.
///
/// ``state_key`` is the contribution identity (Clip plus Element) that carries
/// stateful effect DSP across adjacent output windows. ``gain_db`` is the
/// Program-composed Element plus Track gain, and ``envelope`` is the Clip-owned
/// fade. The insert chain is the fixed equalizer then compressor order.
pub struct ContributionControl {
    pub track_id: String,
    pub state_key: String,
    pub gain_db: f64,
    pub envelope: Option<FadeEnvelope>,
    pub equalizer: Option<effects::EqualizerSpec>,
    pub compressor: Option<effects::CompressorSpec>,
}

pub fn mix_controlled_pcm(
    payloads: &[Vec<u8>], controls: &[ContributionControl],
    limiter: Option<&effects::LimiterSpec>,
    state: &mut effects::EffectStateStore,
    window_start_frame: i64, frame_count: i64,
    output: &AudioSpec, block_frames: usize,
) -> Result<(Vec<u8>, Vec<MeterPeaks>), AudioError> {
    if frame_count < 0 || block_frames == 0 || payloads.len() != controls.len() {
        return Err(AudioError::new(
            "media_audio_mix_invalid", "Invalid controlled mix dimensions",
        ));
    }
    let channels = output.channel_count as usize;
    let items = frame_count as usize * channels;
    let mut totals = vec![0.0f64; items];
    let mut tracks: Vec<(String, Vec<f64>)> = Vec::new();
    for (payload, control) in payloads.iter().zip(controls) {
        if payload.len() != items * 4
            || !control.gain_db.is_finite()
            || control.gain_db < -120.0
            || control.gain_db > 48.0
        {
            return Err(AudioError::new(
                "media_audio_mix_invalid", "Invalid controlled contribution",
            ));
        }
        let envelope = match control.envelope {
            Some(value) => Some(value.validate()?),
            None => None,
        };
        let source: Vec<f32> = payload
            .chunks_exact(4)
            .map(|bytes| f32::from_le_bytes(bytes.try_into().unwrap()))
            .collect();
        let samples = if control.equalizer.is_some() || control.compressor.is_some() {
            effects::apply_element_chain(
                state, &control.state_key, window_start_frame,
                output.sample_rate as f64, channels,
                control.equalizer.as_ref(), control.compressor.as_ref(), &source,
            )
            .map_err(|message| {
                AudioError::new("media_audio_effect_failed", message)
            })?
        } else {
            effects::note_window(
                state, &control.state_key, window_start_frame, frame_count,
                output.sample_rate as f64, channels,
            );
            source.iter().map(|value| *value as f64).collect()
        };
        let index = tracks
            .iter()
            .position(|(id, _)| id == &control.track_id)
            .unwrap_or_else(|| {
                tracks.push((control.track_id.clone(), vec![0.0; items]));
                tracks.len() - 1
            });
        let gain = 10.0f64.powf(control.gain_db / 20.0);
        for (i, value) in samples.iter().enumerate() {
            // ``i`` is the interleaved sample index; the fade is a per-frame
            // envelope, so it uses the frame index on the output grid.
            let frame = (i / channels) as i64;
            let fade = envelope.map_or(1.0, |value| value.gain_at(frame));
            let value = value * gain * fade;
            if !value.is_finite() {
                return Err(AudioError::new(
                    "media_audio_mix_invalid", "Non-finite PCM sample",
                ));
            }
            totals[i] += value;
            tracks[index].1[i] += value;
        }
    }
    if let Some(limiter) = limiter {
        effects::apply_program_limiter(
            state, limiter, window_start_frame, output.sample_rate as f64,
            channels, &mut totals,
        )
        .map_err(|message| AudioError::new("media_audio_effect_failed", message))?;
    }
    let mut meters = Vec::new();
    for start in (0..frame_count as usize).step_by(block_frames) {
        let end = (start + block_frames).min(frame_count as usize);
        let peak = |samples: &[f64]| {
            let mut values = vec![0.0f64; channels];
            for frame in start..end {
                for channel in 0..channels {
                    values[channel] = values[channel].max(samples[frame * channels + channel].abs());
                }
            }
            values
        };
        let mut block: MeterPeaks = tracks.iter().map(|(id, pcm)| (id.clone(), peak(pcm))).collect();
        block.push((String::new(), peak(&totals)));
        meters.push(block);
    }
    Ok((quantize(&totals, output), meters))
}

fn quantize(totals: &[f64], output: &AudioSpec) -> Vec<u8> {
    match output.sample_format {
        SampleFormat::Float32 => {
            let mut out = Vec::with_capacity(totals.len() * 4);
            for total in totals {
                let value = total.clamp(-1.0, 1.0) as f32;
                out.extend_from_slice(&value.to_le_bytes());
            }
            out
        }
        SampleFormat::Int16 => quantize_integer(totals, 32_768.0, -32_768, 32_767, 2),
        SampleFormat::Int32 => quantize_integer(
            totals,
            2_147_483_648.0,
            -2_147_483_648,
            2_147_483_647,
            4,
        ),
        SampleFormat::Uint8 => {
            let mut out = Vec::with_capacity(totals.len());
            for total in totals {
                let value = round_half_away_f64(total * 128.0) + 128;
                let value = value.clamp(0, 255) as u8;
                out.push(value);
            }
            out
        }
    }
}

fn quantize_integer(
    totals: &[f64],
    scale: f64,
    minimum: i64,
    maximum: i64,
    bytes: usize,
) -> Vec<u8> {
    let mut out = Vec::with_capacity(totals.len() * bytes);
    for total in totals {
        let value = round_half_away_f64(total * scale).clamp(minimum, maximum);
        if bytes == 2 {
            out.extend_from_slice(&(value as i16).to_le_bytes());
        } else {
            out.extend_from_slice(&(value as i32).to_le_bytes());
        }
    }
    out
}

fn round_half_away_f64(value: f64) -> i64 {
    // Rust's `round` rounds half-way cases away from zero, matching the
    // documented §14.3 policy; the `as i64` cast saturates on overflow, and
    // the caller clamps to the target range.
    value.round() as i64
}

#[cfg(test)]
mod tests {
    use super::*;

    fn r(num: i64, den: i64) -> Rational {
        Rational::new(num, den)
    }

    #[test]
    fn ceil_grid_uses_exact_rationals() {
        assert_eq!(sample_index_at_or_after(&r(1, 30_000), 44_100), 2);
        assert_eq!(sample_index_at_or_after(&r(1, 88_200), 48_000), 1);
        assert_eq!(sample_index_at_or_after(&r(1, 88_200), 44_100), 1);
        assert_eq!(sample_index_at_or_after(&r(0, 1), 48_000), 0);
    }

    #[test]
    fn open_failure_classifies_permission_denial_and_keeps_other_failures() {
        // The Preview audio-worker typed-code closed set distinguishes a
        // refused permission from a generic open failure, so the native open
        // boundary must not collapse `EACCES`/`EPERM` into `media_open_failed`.
        assert_eq!(
            open_failure_code(&ffmpeg::Error::Other {
                errno: ffmpeg::error::EACCES
            }),
            "media_access_denied"
        );
        assert_eq!(
            open_failure_code(&ffmpeg::Error::Other {
                errno: ffmpeg::error::EPERM
            }),
            "media_access_denied"
        );
        assert_eq!(
            open_failure_code(&ffmpeg::Error::Other {
                errno: ffmpeg::error::EIO
            }),
            "media_open_failed"
        );
        assert_eq!(
            open_failure_code(&ffmpeg::Error::InvalidData),
            "media_open_failed"
        );
        assert_eq!(open_failure_code(&ffmpeg::Error::Eof), "media_open_failed");
    }

    #[cfg(windows)]
    #[test]
    fn open_session_classifies_a_refused_open_as_access_denied() {
        use std::fs::{create_dir_all, remove_file, OpenOptions};
        use std::os::windows::fs::OpenOptionsExt;
        use std::path::PathBuf;

        // Use a private copy of the fixture so the exclusive share mode below
        // cannot interfere with other parallel fixture consumers.  Holding
        // the copy with `share_mode(0)` makes the real `avformat_open_input`
        // call fail deterministically (no ACL or elevation), so the production
        // open path maps it to `media_access_denied` rather than a mocked error.
        let mut directory = PathBuf::from(env!("CARGO_MANIFEST_DIR"));
        directory.pop();
        directory.pop();
        directory.push("tests");
        directory.push(".tmp");
        directory.push("native-audio-open");
        create_dir_all(&directory).expect("temp directory");
        let locked = directory.join(format!("refused-{}.mp4", std::process::id()));
        std::fs::copy(fixture("av_multistream.mp4"), &locked).expect("fixture copy");
        let exclusive = OpenOptions::new()
            .read(true)
            .share_mode(0)
            .open(&locked)
            .expect("exclusive open of the private copy");

        let mut request = request(
            "av_multistream.mp4",
            r(0, 1),
            r(0, 1),
            r(1, 10),
            r(0, 1),
            48_000,
            int16_stereo(),
        );
        request.media_path = locked.to_string_lossy().into_owned();
        let mut cancel = || false;
        let mut cache = SessionCache::new(2);
        let error = decode_segment(&request, &mut cache, &DirectIo, &mut cancel)
            .expect_err("a refused open must not decode");
        drop(exclusive);
        let _ = remove_file(&locked);
        let _ = std::fs::remove_dir(&directory);
        assert_eq!(error.code(), "media_access_denied");
    }

    #[test]
    fn phase_time_base_is_the_lcm_of_all_denominators() {
        let phase = phase_time_base(
            &r(1, 30_000),
            &r(1, 88_200),
            &r(0, 1),
            &r(1, 48_000),
            44_100,
            48_000,
        )
        .expect("phase");
        assert_eq!(phase, r(1, 35_280_000));
    }

    #[test]
    fn mix_sums_ordered_contributions_at_unity_gain() {
        let first = f32_payload(&[0.5, -1.0, 0.25, -0.125]);
        let second = f32_payload(&[0.25, -0.5, -0.125, 0.5]);
        let mixed = mix_pcm_payloads(
            &[first, second],
            2,
            &AudioSpec {
                sample_rate: 48_000,
                channel_count: 2,
                sample_format: SampleFormat::Int16,
            },
        )
        .expect("mixed");
        assert_eq!(i16_values(&mixed), vec![24_576, -32_768, 4_096, 12_288]);
    }

    #[test]
    fn mix_preserves_headroom_before_final_quantization() {
        let above = f32_payload(&[1.5]);
        let below = f32_payload(&[-0.75]);
        let float = mix_pcm_payloads(
            &[above.clone(), below.clone()],
            1,
            &AudioSpec {
                sample_rate: 48_000,
                channel_count: 1,
                sample_format: SampleFormat::Float32,
            },
        )
        .expect("mixed");
        assert_eq!(f32_values(&float), vec![0.75]);
        let int16 = mix_pcm_payloads(
            &[above, below],
            1,
            &AudioSpec {
                sample_rate: 48_000,
                channel_count: 1,
                sample_format: SampleFormat::Int16,
            },
        )
        .expect("mixed");
        assert_eq!(i16_values(&int16), vec![24_576]);
    }

    #[test]
    fn mix_saturates_instead_of_wrapping() {
        let high = f32_payload(&[1.5, 0.5, -1.5, -0.5]);
        let low = f32_payload(&[1.5, -0.5, -1.5, 0.5]);
        let mixed = mix_pcm_payloads(
            &[high, low],
            2,
            &AudioSpec {
                sample_rate: 48_000,
                channel_count: 2,
                sample_format: SampleFormat::Int16,
            },
        )
        .expect("mixed");
        assert_eq!(i16_values(&mixed), vec![32_767, 0, -32_768, 0]);
    }

    #[test]
    fn mix_zero_contributions_is_canonical_silence() {
        let mixed = mix_pcm_payloads(
            &[],
            3,
            &AudioSpec {
                sample_rate: 48_000,
                channel_count: 2,
                sample_format: SampleFormat::Int16,
            },
        )
        .expect("mixed");
        assert_eq!(mixed.len(), 3 * 4);
        assert!(mixed.iter().all(|byte| *byte == 0));
    }

    #[test]
    fn mix_rejects_payload_length_mismatch() {
        let error = mix_pcm_payloads(
            &[vec![0, 0, 0, 0]],
            2,
            &AudioSpec {
                sample_rate: 48_000,
                channel_count: 2,
                sample_format: SampleFormat::Int16,
            },
        )
        .expect_err("short payload");
        assert_eq!(error.code(), "media_audio_mix_invalid");
    }

    fn f32_payload(values: &[f32]) -> Vec<u8> {
        let mut payload = Vec::with_capacity(values.len() * 4);
        for value in values {
            payload.extend_from_slice(&value.to_le_bytes());
        }
        payload
    }

    fn f32_values(payload: &[u8]) -> Vec<f32> {
        payload
            .chunks_exact(4)
            .map(|chunk| f32::from_le_bytes([chunk[0], chunk[1], chunk[2], chunk[3]]))
            .collect()
    }

    fn i16_values(payload: &[u8]) -> Vec<i16> {
        payload
            .chunks_exact(2)
            .map(|chunk| i16::from_le_bytes([chunk[0], chunk[1]]))
            .collect()
    }

    fn fixture(name: &str) -> String {
        let mut path = std::path::PathBuf::from(env!("CARGO_MANIFEST_DIR"));
        path.pop();
        path.pop();
        path.push("tests");
        path.push("fixtures");
        path.push("media");
        path.push(name);
        path.to_string_lossy().into_owned()
    }

    fn request(
        media: &str,
        timeline_start: Rational,
        source_start: Rational,
        duration: Rational,
        first_pts: Rational,
        source_rate: i64,
        output: AudioSpec,
    ) -> DecodeRequest {
        DecodeRequest {
            channels: None,
            media_path: fixture(media),
            timeline_start,
            timeline_duration: duration,
            source_start,
            source_duration: duration,
            physical_first_presentation_time: first_pts,
            source_sample_rate: source_rate,
            binding_kind: "audio".to_string(),
            container_stream_index: 1,
            format_stream_id: Some(2),
            output,
            block_target: Rational::new(1, 50),
            speed: Rational::new(1, 1),
        }
    }

    fn int16_stereo() -> AudioSpec {
        AudioSpec {
            sample_rate: 48_000,
            channel_count: 2,
            sample_format: SampleFormat::Int16,
        }
    }

    fn stereo(format: SampleFormat) -> AudioSpec {
        AudioSpec {
            sample_rate: 48_000,
            channel_count: 2,
            sample_format: format,
        }
    }

    /// Independent reference for the single documented quantization policy.
    fn reference_quantize(samples: &[f32], format: SampleFormat) -> Vec<u8> {
        let mut out = Vec::with_capacity(samples.len() * format.bytes_per_sample());
        for value in samples {
            match format {
                SampleFormat::Float32 => out.extend_from_slice(&value.to_le_bytes()),
                SampleFormat::Int16 => {
                    let quantized = (*value as f64 * 32_768.0)
                        .round()
                        .clamp(-32_768.0, 32_767.0) as i16;
                    out.extend_from_slice(&quantized.to_le_bytes());
                }
                SampleFormat::Int32 => {
                    let quantized = (*value as f64 * 2_147_483_648.0)
                        .round()
                        .clamp(-2_147_483_648.0, 2_147_483_647.0) as i32;
                    out.extend_from_slice(&quantized.to_le_bytes());
                }
                SampleFormat::Uint8 => {
                    let quantized = ((*value as f64 * 128.0).round() + 128.0)
                        .clamp(0.0, 255.0) as u8;
                    out.push(quantized);
                }
            }
        }
        out
    }

    fn decode_audio_format(media: &str, duration: Rational, output: AudioSpec) -> Vec<u8> {
        let request = request(media, r(0, 1), r(0, 1), duration, r(0, 1), 48_000, output);
        let mut cancel = || false;
        let mut cache = SessionCache::new(2);
        let segment =
            decode_segment(&request, &mut cache, &DirectIo, &mut cancel).expect("decode");
        join(&segment.blocks)
    }

    fn join(blocks: &[PcmBlock]) -> Vec<u8> {
        let mut payload = Vec::new();
        for block in blocks {
            payload.extend_from_slice(&block.payload);
        }
        payload
    }

    #[test]
    fn native_decode_converts_resampled_float_to_each_target_format() {
        let duration = r(1, 10);
        let float_payload = decode_audio_format(
            "av_multistream.mp4",
            duration,
            stereo(SampleFormat::Float32),
        );
        let samples: Vec<f32> = float_payload
            .chunks_exact(4)
            .map(|chunk| f32::from_le_bytes([chunk[0], chunk[1], chunk[2], chunk[3]]))
            .collect();
        assert!(samples.iter().any(|value| *value != 0.0), "fixture is silent");
        for format in [
            SampleFormat::Uint8,
            SampleFormat::Int16,
            SampleFormat::Int32,
            SampleFormat::Float32,
        ] {
            let actual = decode_audio_format(
                "av_multistream.mp4",
                duration,
                stereo(format),
            );
            assert_eq!(
                actual,
                reference_quantize(&samples, format),
                "target format {format:?}"
            );
        }
    }

    #[test]
    fn native_decode_int16_matches_single_contribution_mix() {
        let duration = r(1, 10);
        let float_payload = decode_audio_format(
            "av_multistream.mp4",
            duration,
            stereo(SampleFormat::Float32),
        );
        let int16_payload = decode_audio_format(
            "av_multistream.mp4",
            duration,
            stereo(SampleFormat::Int16),
        );
        let frame_count = 4_800;
        let mixed = mix_pcm_payloads(
            &[float_payload],
            frame_count,
            &stereo(SampleFormat::Int16),
        )
        .expect("mix");
        assert_eq!(int16_payload, mixed);
    }

    #[test]
    fn native_decode_covers_the_exact_output_grid() {
        let request = request(
            "av_sync_preview.mp4",
            r(0, 1),
            r(0, 1),
            r(1, 10),
            r(0, 1),
            48_000,
            int16_stereo(),
        );
        let mut cancel = || false;
        let mut cache = SessionCache::new(2);
        let segment =
            decode_segment(&request, &mut cache, &DirectIo, &mut cancel).expect("decode");
        assert_eq!(segment.output_start_frame, 0);
        assert_eq!(segment.output_end_frame, 4_800);
        assert_eq!(segment.phase_time_base, r(1, 48_000));
        assert_eq!(segment.first_rebased_input_time, Some(r(0, 1)));
        let mut expected = 0;
        for block in &segment.blocks {
            assert_eq!(block.output_start_frame, expected);
            assert!(block.output_end_frame > block.output_start_frame);
            expected = block.output_end_frame;
        }
        assert_eq!(expected, 4_800);
        assert_eq!(join(&segment.blocks).len(), 4_800 * 4);
    }

    #[test]
    fn native_decode_rebases_nonzero_first_pts_phase() {
        let request = request(
            "av_cfr_offset.mp4",
            r(1, 30_000),
            r(1, 88_200),
            r(1, 5),
            r(1, 4),
            48_000,
            AudioSpec {
                sample_rate: 44_100,
                channel_count: 1,
                sample_format: SampleFormat::Float32,
            },
        );
        let mut cancel = || false;
        let mut cache = SessionCache::new(2);
        let segment =
            decode_segment(&request, &mut cache, &DirectIo, &mut cancel).expect("decode");
        assert_eq!(segment.output_start_frame, 2);
        assert_eq!(segment.output_end_frame, 8_822);
        assert_eq!(
            segment.first_rebased_input_time,
            Some(rat_sub(&r(1, 30_000), &r(1, 88_200)))
        );
        assert_eq!(join(&segment.blocks).len(), 8_820 * 4);
    }

    #[test]
    fn native_decode_subranges_keep_resampler_phase() {
        let continuous_request = request(
            "av_sync_preview.mp4",
            r(0, 1),
            r(0, 1),
            r(1, 10),
            r(0, 1),
            48_000,
            int16_stereo(),
        );
        let left_request = request(
            "av_sync_preview.mp4",
            r(0, 1),
            r(0, 1),
            r(1, 20),
            r(0, 1),
            48_000,
            int16_stereo(),
        );
        let right_request = request(
            "av_sync_preview.mp4",
            r(1, 20),
            r(1, 20),
            r(1, 20),
            r(0, 1),
            48_000,
            int16_stereo(),
        );
        let mut cancel = || false;
        let mut cache = SessionCache::new(2);
        let continuous =
            decode_segment(&continuous_request, &mut cache, &DirectIo, &mut cancel)
                .expect("continuous");
        let left = decode_segment(&left_request, &mut cache, &DirectIo, &mut cancel)
            .expect("left");
        let right = decode_segment(&right_request, &mut cache, &DirectIo, &mut cancel)
            .expect("right");
        assert_eq!(cache.opened(), 1, "subranges must reuse one open session");
        assert_eq!(cache.retained(), 1);
        let continuous_payload = join(&continuous.blocks);
        let mut joined = join(&left.blocks);
        joined.extend_from_slice(&join(&right.blocks));
        assert_eq!(joined, continuous_payload);
    }

    #[test]
    fn native_decode_fails_structurally_without_zero_fill() {
        let request = request(
            "missing-audio-contribution.mp4",
            r(0, 1),
            r(0, 1),
            r(1, 10),
            r(0, 1),
            48_000,
            int16_stereo(),
        );
        let mut cancel = || false;
        let mut cache = SessionCache::new(2);
        let error = decode_segment(&request, &mut cache, &DirectIo, &mut cancel)
            .expect_err("missing");
        assert_eq!(error.code(), "media_file_missing");
        assert_eq!(cache.opened(), 0, "a missing file never opens a session");
    }

    #[test]
    fn session_cache_reuses_matching_sources_and_is_bounded() {
        let mut cache = SessionCache::new(2);
        let mut cancel = || false;
        let first = request(
            "av_multistream.mp4",
            r(0, 1),
            r(0, 1),
            r(1, 10),
            r(0, 1),
            48_000,
            int16_stereo(),
        );
        let second = request(
            "av_multistream.mp4",
            r(1, 10),
            r(1, 10),
            r(1, 10),
            r(0, 1),
            48_000,
            int16_stereo(),
        );
        decode_segment(&first, &mut cache, &DirectIo, &mut cancel).expect("first");
        decode_segment(&second, &mut cache, &DirectIo, &mut cancel).expect("second");
        assert_eq!(cache.opened(), 1, "same source must reuse the session");
        assert_eq!(cache.retained(), 1);

        let other = request(
            "av_sync_preview.mp4",
            r(0, 1),
            r(0, 1),
            r(1, 10),
            r(0, 1),
            48_000,
            int16_stereo(),
        );
        decode_segment(&other, &mut cache, &DirectIo, &mut cancel).expect("other");
        assert_eq!(cache.opened(), 2);
        assert_eq!(cache.retained(), 2);

        // A third distinct source evicts the least-recently-used entry.
        let third = request(
            "av_cfr_offset.mp4",
            r(0, 1),
            r(0, 1),
            r(1, 20),
            r(1, 4),
            48_000,
            int16_stereo(),
        );
        decode_segment(&third, &mut cache, &DirectIo, &mut cancel).expect("third");
        assert_eq!(cache.opened(), 3);
        assert_eq!(cache.retained(), 2, "cache budget stays bounded");

        cache.clear();
        assert_eq!(cache.retained(), 0);
        decode_segment(&first, &mut cache, &DirectIo, &mut cancel).expect("reopen");
        assert_eq!(cache.opened(), 4, "clear forces a fresh open");
    }

    #[test]
    fn session_reuse_rejects_a_changed_frozen_fact() {
        let mut cache = SessionCache::new(2);
        let mut cancel = || false;
        let request = request(
            "av_sync_preview.mp4",
            r(0, 1),
            r(0, 1),
            r(1, 10),
            r(0, 1),
            48_000,
            int16_stereo(),
        );
        decode_segment(&request, &mut cache, &DirectIo, &mut cancel).expect("open");
        assert_eq!(cache.opened(), 1);
        let mut changed = request.clone();
        changed.physical_first_presentation_time = r(1, 10);
        let error = decode_segment(&changed, &mut cache, &DirectIo, &mut cancel)
            .expect_err("mismatched first PTS");
        assert_eq!(error.code(), "media_audio_timing_unavailable");
        assert_eq!(cache.opened(), 1, "the mismatch is rejected without reopening");
    }

    /// Direct FFmpeg I/O that records what the demuxer actually handed back.
    ///
    /// The counters describe `av_read_frame` output only: packet count and
    /// `AVPacket.size` payload bytes per stream, plus the number of blocking
    /// calls and the wall time each call took. They are demux counters, not
    /// physical disk I/O.
    struct CountingIo {
        reads: std::cell::Cell<u64>,
        seeks: std::cell::Cell<u64>,
        read_micros: std::cell::Cell<u128>,
        seek_micros: std::cell::Cell<u128>,
        per_stream: std::cell::RefCell<std::collections::BTreeMap<i32, (u64, u64)>>,
    }

    impl CountingIo {
        fn new() -> Self {
            CountingIo {
                reads: std::cell::Cell::new(0),
                seeks: std::cell::Cell::new(0),
                read_micros: std::cell::Cell::new(0),
                seek_micros: std::cell::Cell::new(0),
                per_stream: std::cell::RefCell::new(std::collections::BTreeMap::new()),
            }
        }

        fn stream(&self, index: i32) -> (u64, u64) {
            *self.per_stream.borrow().get(&index).unwrap_or(&(0, 0))
        }

        fn foreign(&self, target: i32) -> (u64, u64) {
            let mut packets = 0;
            let mut bytes = 0;
            for (index, (count, size)) in self.per_stream.borrow().iter() {
                if *index != target {
                    packets += count;
                    bytes += size;
                }
            }
            (packets, bytes)
        }

        fn payload_bytes(&self) -> u64 {
            self.per_stream
                .borrow()
                .values()
                .map(|(_, size)| *size)
                .sum()
        }
    }

    impl BlockingIo for CountingIo {
        fn read_frame(
            &self,
            context: *mut ffi::AVFormatContext,
            packet: *mut ffi::AVPacket,
        ) -> c_int {
            let started = std::time::Instant::now();
            let result = unsafe { ffi::av_read_frame(context, packet) };
            self.read_micros
                .set(self.read_micros.get() + started.elapsed().as_micros());
            self.reads.set(self.reads.get() + 1);
            if result >= 0 {
                let index = unsafe { (*packet).stream_index };
                let size = unsafe { (*packet).size }.max(0) as u64;
                let mut per_stream = self.per_stream.borrow_mut();
                let entry = per_stream.entry(index).or_insert((0, 0));
                entry.0 += 1;
                entry.1 += size;
            }
            result
        }

        fn seek_frame(
            &self,
            context: *mut ffi::AVFormatContext,
            stream_index: c_int,
            timestamp: i64,
        ) -> c_int {
            self.seeks.set(self.seeks.get() + 1);
            let started = std::time::Instant::now();
            let result = unsafe {
                ffi::av_seek_frame(
                    context,
                    stream_index,
                    timestamp,
                    AVSEEK_FLAG_BACKWARD,
                )
            };
            self.seek_micros
                .set(self.seek_micros.get() + started.elapsed().as_micros());
            result
        }

        fn detached<R: Send>(&self, f: impl FnOnce() -> R + Send) -> R {
            f()
        }
    }

    fn stream_discards(session: &DecodeSession) -> Vec<ffmpeg::Discard> {
        session
            .input
            .streams()
            .map(|stream| stream.discard())
            .collect()
    }

    #[test]
    fn session_discards_every_stream_it_does_not_consume() {
        let mut cancel = || false;
        let long = request(
            "av_long_seek.mp4",
            r(220, 1),
            r(220, 1),
            r(1, 4),
            r(0, 1),
            22_050,
            int16_stereo(),
        );
        let session = open_session(
            &long,
            &DirectIo,
            &mut cancel,
            &DemuxCounters::default(),
        )
        .expect("open long fixture");
        assert_eq!(
            stream_discards(&session),
            vec![ffmpeg::Discard::All, ffmpeg::Discard::Default],
            "the video stream must be discarded and the bound audio stream kept"
        );

        // A four-stream container bound to its non-default audio track: both
        // video streams and the other audio track must stay out of this session.
        let mut multi = request(
            "av_multistream.mp4",
            r(0, 1),
            r(0, 1),
            r(1, 10),
            r(0, 1),
            44_100,
            int16_stereo(),
        );
        multi.container_stream_index = 3;
        multi.format_stream_id = Some(4);
        let session = open_session(
            &multi,
            &DirectIo,
            &mut cancel,
            &DemuxCounters::default(),
        )
        .expect("open multistream fixture");
        assert_eq!(
            stream_discards(&session),
            vec![
                ffmpeg::Discard::All,
                ffmpeg::Discard::All,
                ffmpeg::Discard::All,
                ffmpeg::Discard::Default,
            ]
        );
    }

    #[test]
    fn late_audio_window_demuxes_only_the_bound_stream() {
        let mut cache = SessionCache::new(2);
        let mut cancel = || false;
        let mut observed = Vec::new();
        for position in [r(0, 1), r(30, 1), r(120, 1), r(220, 1)] {
            let io = CountingIo::new();
            let request = request(
                "av_long_seek.mp4",
                position,
                position,
                r(1, 4),
                r(0, 1),
                22_050,
                int16_stereo(),
            );
            let segment =
                decode_segment(&request, &mut cache, &io, &mut cancel).expect("decode");
            let payload: usize = segment
                .blocks
                .iter()
                .map(|block| block.payload.len())
                .sum();
            assert_eq!(payload, 12_000 * 4, "250 ms of 48 kHz stereo int16");
            let (foreign_packets, foreign_bytes) = io.foreign(1);
            let (consumed_packets, _) = io.stream(1);
            assert_eq!(
                foreign_packets, 0,
                "position {position:?} demuxed a stream this session never decodes"
            );
            assert_eq!(foreign_bytes, 0);
            assert!(
                consumed_packets <= 32,
                "position {position:?} read {consumed_packets} audio packets for 250 ms"
            );
            observed.push((
                position,
                consumed_packets,
                io.payload_bytes(),
                io.reads.get(),
                io.read_micros.get(),
                io.seek_micros.get(),
            ));
        }
        for row in &observed {
            println!(
                "position={:?} consumed_packets={} payload_bytes={} reads={} read_us={} seek_us={}",
                row.0, row.1, row.2, row.3, row.4, row.5
            );
        }
        assert_eq!(cache.opened(), 1, "one container serves every window");
        assert_eq!(cache.retained(), 1);
        cache.clear();
        assert_eq!(cache.retained(), 0, "close releases the container");
    }

    #[test]
    fn bound_non_default_audio_track_is_the_only_one_demuxed() {
        let mut cache = SessionCache::new(2);
        let mut cancel = || false;
        let mut payloads = Vec::new();
        for index in [1_i64, 3_i64] {
            let io = CountingIo::new();
            let mut request = request(
                "av_multistream.mp4",
                r(0, 1),
                r(0, 1),
                r(1, 10),
                r(0, 1),
                if index == 1 { 48_000 } else { 44_100 },
                int16_stereo(),
            );
            request.container_stream_index = index;
            request.format_stream_id = Some(if index == 1 { 2 } else { 4 });
            let segment =
                decode_segment(&request, &mut cache, &io, &mut cancel).expect("decode");
            let (foreign_packets, foreign_bytes) = io.foreign(index as i32);
            assert_eq!(foreign_packets, 0, "stream {index} demuxed another stream");
            assert_eq!(foreign_bytes, 0);
            let (packets, _) = io.stream(index as i32);
            assert!(packets > 0, "stream {index} produced no packet");
            let payload = join(&segment.blocks);
            assert!(payload.iter().any(|byte| *byte != 0), "fixture is silent");
            payloads.push(payload);
        }
        assert_ne!(
            payloads[0], payloads[1],
            "the two audio tracks carry different content"
        );
    }
}
