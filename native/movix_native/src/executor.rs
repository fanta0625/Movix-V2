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
//! * **session reuse** validates the physical `SourceIdentity` (media path,
//!   stream index, format stream id, binding kind, media revision), so two
//!   clips with the same source/Program offset reuse one playback cursor;
//!   different offsets and cut prewarm use independent cursors. A different binding or
//!   a different media observation revision opens a new one;
//! * **speculative promotion** requires the whole `VideoDemand` to match
//!   exactly (source identity plus generation, Program/source/sample time and
//!   the Program contribution), so only the authoritative demand that was
//!   prewarmed may consume the cached frame.

use std::collections::{HashMap, VecDeque};
use std::sync::atomic::{AtomicBool, AtomicU64, AtomicUsize, Ordering};
use std::sync::{Arc, Condvar, Mutex};
use std::thread::{self, JoinHandle};
use std::time::Instant;

use pyo3::prelude::*;

use crate::rational::Rational;
use crate::session::{DecodeError, VideoSourceSession};
use crate::compositor::{
    canvas_raster_size_scaled, compose_canvas_layers_scaled_with_scratch,
    ColorGradeSpec, CompositorLayer, EffectSpec, LutSpec, NO_GROUP,
};

/// Base LRU session budget, extended only for the protected active work set.
///
/// Concurrent source-time offsets and prewarm lanes need independent cursors.
/// A task protects its complete context set and the latest authoritative set;
/// unused contexts are reclaimed after each task, not retained per Clip.
pub const MAX_SESSIONS: usize = 2;
/// Per-frame byte ceiling for a retained speculative frame.
pub const MAX_SPECULATIVE_BYTES: usize = 96 * 1024 * 1024;
/// Total byte ceiling across all retained speculative frames.
pub const MAX_SPECULATIVE_TOTAL_BYTES: usize = 192 * 1024 * 1024;
/// Maximum number of retained speculative frames (one lookahead, one prewarm).
/// Completed speculative frames retained for promotion: the same-source
/// lookahead window plus the cross-source cut prewarm lanes.
pub const MAX_SPECULATIVE_SLOTS: usize = 10;

/// How far a temporary scrub picture may be from the exact demanded sample.
///
/// Half a second is well inside what a viewer reads as "the picture under the
/// pointer" during a drag, and it is small enough that a borrowed frame never
/// depicts a different shot of the same source.
pub fn approximate_sample_span() -> Rational {
    Rational::new(1, 2)
}

/// Bounded future-frame window the Program may ask the executor to decode
/// ahead. The count is one of three independent bounds; the byte caps below and
/// the Program demand's own time span limit the window in practice.
pub const MAX_LOOKAHEAD_FRAMES: usize = 8;
/// Bound on queued deliveries so a slow bridge cannot grow memory.
pub const MAX_DELIVERIES: usize = 8;
/// Upper bound on either Program canvas raster dimension.
///
/// A `ProgramCanvas` is a Core project value with no renderer-specific limit,
/// so the native renderer bounds its own capability here instead of changing
/// the persisted schema or rejecting the project edit.
pub const MAX_CANVAS_DIMENSION: u32 = 16_384;
/// Per-composed-frame byte ceiling.  A frame the executor could not retain
/// within the speculative per-frame budget is never composed at all.
pub const MAX_CANVAS_FRAME_BYTES: usize = MAX_SPECULATIVE_BYTES;
/// Simultaneous working-buffer ceiling for one composition: the tight source
/// copy, the resampled content and the canvas output can coexist.
pub const MAX_CANVAS_WORKING_BYTES: usize = 192 * 1024 * 1024;
/// Rows between cooperative cancellation checks during composition.
const CANVAS_CANCEL_CHECK_ROWS: usize = 16;

/// Largest number of cached decoded frames one video source may occupy.
pub const MAX_GOP_FRAMES_PER_SOURCE: usize = 64;
/// Process-wide byte budget of the executor-owned GOP frame cache.
pub const DEFAULT_GOP_FRAME_CACHE_BYTES: usize = 256 * 1024 * 1024;
/// Version of the Preview decoded-frame selection/decoding implementation.
///
/// Every cached frame is bound to this value, so a change in frame selection,
/// swizzling or the scaler policy invalidates older pixels instead of mixing
/// two decoder implementations in one cache.
pub const DECODER_IMPLEMENTATION_VERSION: u32 = 1;
/// Colour interpretation identity of the shared Preview scaler.
///
/// The decoded RGB24 bytes depend on this policy as much as on the codec, so it
/// is part of the cache identity: a future colour change must not reuse pixels
/// produced under the previous interpretation.
const DECODER_COLOR_IDENTITY: &str = "bt709-source-range-to-rgb24-full/bilinear";

/// One resolved video demand derived from the Program execution window.
///
/// The contribution also carries the Core-issued video display transform, so
/// the executor can produce the final display-oriented Program frame without
/// the Qt boundary re-interpreting Program display semantics.
#[derive(Debug, Clone, PartialEq)]
pub struct WindowVideoContribution {
    pub clip_id: String,
    pub asset_id: String,
    pub stream_id: String,
    pub media_path: String,
    pub container_stream_index: i64,
    pub format_stream_id: Option<i64>,
    pub binding_kind: String,
    pub media_revision: i64,
    pub mirrored_horizontally: bool,
    pub rotation_degrees_cw: i64,
    /// Clip-owned static position on the horizontal canvas axis (exact).
    pub position_x: Rational,
    /// Clip-owned static position on the vertical canvas axis (exact).
    pub position_y: Rational,
    /// Clip-owned uniform scale (`1` keeps the original display size).
    pub scale: Rational,
    /// Clip-owned static rotation about the display rectangle centre.
    pub clip_rotation_degrees_cw: Rational,
    /// Clip-owned horizontal mirror about the display rectangle centre.
    /// Applied by the shared compositor after the effect stack and before the
    /// Clip scale/rotation; it is not a negative scale and not the source
    /// metadata display-transform mirror.
    pub clip_mirrored_horizontally: bool,
    /// Clip-owned opacity within `[0, 1]`.
    pub opacity: Rational,
    /// Closed Clip blend-mode token (0 normal, 1 multiply, 2 screen, 3 overlay).
    pub blend_mode: u8,
    /// Which physical file this contribution decodes from: `original` or
    /// `proxy`.  It is a runtime-only decode-source fact resolved by
    /// `movix.app`; it never comes from the Project and never changes Program
    /// semantics.  It is part of the source identity so a proxy frame can never
    /// be served, promoted or cached for the original (or the reverse).
    pub decode_source_kind: String,
    /// Admitted logical source raster of the Program source (the original
    /// media's coded raster, Core display transform not yet applied).  It is set
    /// only when the physical decode raster is smaller than that raster, i.e. a
    /// verified proxy: the Program geometry, the Clip transform and the
    /// source-display-pixel quantities stay those of the admitted raster, and
    /// the proxy raster is only what is sampled.  `None` keeps the decoded
    /// raster as the geometry reference, which is the pre-proxy behaviour.
    pub source_logical_width_pixels: Option<i64>,
    pub source_logical_height_pixels: Option<i64>,
    /// Core Program canvas raster width in pixels (`ProgramCanvas.width_pixels`).
    pub canvas_width_pixels: i64,
    /// Core Program canvas raster height in pixels (`ProgramCanvas.height_pixels`).
    pub canvas_height_pixels: i64,
    /// Core Program canvas pixel aspect ratio (`ProgramCanvas.pixel_aspect_ratio`).
    pub canvas_pixel_aspect: Rational,
    /// Transition group for this exact frame: -1 means a plain layer.
    pub transition_group: i64,
    /// Exact layer weight inside its transition group (1 for plain layers).
    pub mix_weight: Rational,
    /// Pure Fade color of a one-sided Fade layer, if any.
    pub fade_color: Option<[u8; 3]>,
    /// Enabled ordered effect stack of the owning Clip, applied before the
    /// Clip Transform by the shared compositor.
    pub effects: Vec<EffectSpec>,
    /// Optional Clip-owned basic grade, applied after color normalization and
    /// before the effect stack by the same shared compositor.
    pub grade: Option<ColorGradeSpec>,
    /// Optional Clip-owned creative LUT, applied after the basic grade and
    /// before the effect stack by the same shared compositor.
    pub lut: Option<LutSpec>,
}

impl WindowVideoContribution {
    pub fn source_identity(&self) -> SourceIdentity {
        SourceIdentity {
            media_path: self.media_path.clone(),
            container_stream_index: self.container_stream_index,
            format_stream_id: self.format_stream_id,
            binding_kind: self.binding_kind.clone(),
            source_revision: self.media_revision,
            decode_source_kind: self.decode_source_kind.clone(),
        }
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
    /// Runtime decode source kind (`original` or `proxy`).  A different path
    /// already implies a different session, but the identity states the kind
    /// explicitly so diagnostics and the frame cache can never conflate them.
    pub decode_source_kind: String,
}

/// Exact cache identity of one decoded Preview source frame.
///
/// A cached frame is only ever reused for the same physical source (path,
/// binding, media revision and decode source kind), the same exact demanded
/// source sample time, the same preview raster scale, the same decoder
/// implementation version and the same colour interpretation.  No field may be
/// omitted to improve the hit rate: two frames that differ in any of them are
/// different pictures.
#[derive(Debug, Clone, PartialEq, Eq, Hash)]
pub struct GopFrameKey {
    pub source: SourceIdentity,
    pub source_sample_time: Rational,
    pub preview_scale: Rational,
    pub decoder_version: u32,
    pub color_identity: &'static str,
}

impl GopFrameKey {
    fn new(
        source: SourceIdentity,
        source_sample_time: Rational,
        preview_scale: Rational,
    ) -> Self {
        GopFrameKey {
            source,
            source_sample_time,
            preview_scale,
            decoder_version: DECODER_IMPLEMENTATION_VERSION,
            color_identity: DECODER_COLOR_IDENTITY,
        }
    }
}

/// Diagnostic counters of one executor-owned GOP frame cache.
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq)]
pub struct GopFrameCacheStats {
    pub frames: usize,
    pub bytes: usize,
    pub hits: u64,
    pub misses: u64,
    pub evictions: u64,
    pub refused: u64,
}

#[derive(Debug)]
struct GopFrameEntry {
    frame: FrameData,
    byte_size: usize,
}

/// Bounded LRU cache of decoded source frames owned by the executor.
///
/// It exists so a scrub that returns to an already decoded region does not pay
/// for the same long-GOP seek again.  It is runtime state only: it never enters
/// the Project, history, revision or Export, and the worker loop owns (and
/// therefore drops) it, so closing an executor/tab releases every cached frame.
#[derive(Debug)]
pub struct GopFrameCache {
    entries: HashMap<GopFrameKey, GopFrameEntry>,
    order: VecDeque<GopFrameKey>,
    bytes: usize,
    max_bytes: usize,
    max_frames_per_source: usize,
    hits: u64,
    misses: u64,
    evictions: u64,
    refused: u64,
}

impl GopFrameCache {
    pub fn new(max_bytes: usize, max_frames_per_source: usize) -> Self {
        GopFrameCache {
            entries: HashMap::new(),
            order: VecDeque::new(),
            bytes: 0,
            max_bytes,
            max_frames_per_source,
            hits: 0,
            misses: 0,
            evictions: 0,
            refused: 0,
        }
    }

    /// The cached frame for this exact identity, or `None` (counted as a miss).
    pub fn lookup(&mut self, key: &GopFrameKey) -> Option<FrameData> {
        let frame = match self.entries.get(key) {
            Some(entry) => entry.frame.clone(),
            None => {
                self.misses += 1;
                return None;
            }
        };
        self.order.retain(|existing| existing != key);
        self.order.push_back(key.clone());
        self.hits += 1;
        Some(frame)
    }

    /// Cache one decoded frame; returns whether it stayed cached.
    ///
    /// The stored payload is exactly the bytes the decode path produced, so a
    /// later hit is byte-identical to a miss of the same demand.
    pub fn store(&mut self, key: GopFrameKey, frame: &FrameData) -> bool {
        let byte_size = frame.payload.len();
        if byte_size > self.max_bytes || byte_size == 0 {
            self.refused += 1;
            return false;
        }
        if let Some(existing) = self.entries.remove(&key) {
            self.bytes = self.bytes.saturating_sub(existing.byte_size);
            self.order.retain(|candidate| candidate != &key);
        }
        self.bytes = self.bytes.saturating_add(byte_size);
        self.entries.insert(
            key.clone(),
            GopFrameEntry {
                frame: frame.clone(),
                byte_size,
            },
        );
        self.order.push_back(key.clone());
        self.enforce_per_source(&key.source);
        self.enforce_byte_budget(&key);
        self.entries.contains_key(&key)
    }

    /// The nearest cached frame of one source within `span`, and its sample.
    ///
    /// Only the same physical source, preview scale, decoder implementation and
    /// colour interpretation qualify, so a temporary picture can never mix a
    /// revision, a proxy identity or another raster tier. Ties prefer the frame
    /// before the target, which is the direction a scrub came from.
    pub fn lookup_nearest(
        &mut self,
        source: &SourceIdentity,
        preview_scale: Rational,
        target: Rational,
        span: Rational,
    ) -> Option<(FrameData, Rational)> {
        let mut best: Option<(GopFrameKey, Rational)> = None;
        for key in self.entries.keys() {
            if &key.source != source || key.preview_scale != preview_scale {
                continue;
            }
            let distance = if key.source_sample_time.cmp_to(&target)
                == std::cmp::Ordering::Less
            {
                target.sub(&key.source_sample_time)
            } else {
                key.source_sample_time.sub(&target)
            };
            if distance.cmp_to(&span) == std::cmp::Ordering::Greater {
                continue;
            }
            let better = match &best {
                None => true,
                Some((best_key, best_distance)) => {
                    let best_before = best_key
                        .source_sample_time
                        .cmp_to(&target)
                        != std::cmp::Ordering::Greater;
                    let candidate_before = key.source_sample_time.cmp_to(&target)
                        != std::cmp::Ordering::Greater;
                    match distance.cmp_to(best_distance) {
                        std::cmp::Ordering::Less => true,
                        std::cmp::Ordering::Equal => {
                            candidate_before && !best_before
                        }
                        std::cmp::Ordering::Greater => false,
                    }
                }
            };
            if better {
                best = Some((key.clone(), distance));
            }
        }
        let (key, _) = best?;
        let frame = self.entries.get(&key)?.frame.clone();
        self.order.retain(|existing| existing != &key);
        self.order.push_back(key.clone());
        self.hits += 1;
        let sample = key.source_sample_time;
        Some((frame, sample))
    }

    /// Drop every frame of one source (a revision or decode-source change).
    pub fn discard_source(&mut self, source: &SourceIdentity) {
        let stale: Vec<GopFrameKey> = self
            .entries
            .keys()
            .filter(|key| &key.source == source)
            .cloned()
            .collect();
        for key in stale {
            self.remove(&key, false);
        }
    }

    pub fn clear(&mut self) {
        self.entries.clear();
        self.order.clear();
        self.bytes = 0;
    }

    pub fn stats(&self) -> GopFrameCacheStats {
        GopFrameCacheStats {
            frames: self.entries.len(),
            bytes: self.bytes,
            hits: self.hits,
            misses: self.misses,
            evictions: self.evictions,
            refused: self.refused,
        }
    }

    fn enforce_per_source(&mut self, source: &SourceIdentity) {
        loop {
            let source_keys: Vec<GopFrameKey> = self
                .order
                .iter()
                .filter(|key| &key.source == source)
                .cloned()
                .collect();
            if source_keys.len() <= self.max_frames_per_source {
                return;
            }
            self.remove(&source_keys[0], true);
        }
    }

    fn enforce_byte_budget(&mut self, keep: &GopFrameKey) {
        while self.bytes > self.max_bytes {
            let victim = self.order.iter().find(|key| *key != keep).cloned();
            let Some(victim) = victim else {
                return;
            };
            self.remove(&victim, true);
        }
    }

    fn remove(&mut self, key: &GopFrameKey, count_eviction: bool) {
        if let Some(entry) = self.entries.remove(key) {
            self.bytes = self.bytes.saturating_sub(entry.byte_size);
            if count_eviction {
                self.evictions += 1;
            }
        }
        self.order.retain(|candidate| candidate != key);
    }
}

/// A continuous source-time mapping, independent of Clip presentation parameters.
///
/// Equal physical sources share a cursor only when they advance along the same
/// exact source/Program offset. Cut prewarm has a separate lane so a future
/// sample cannot seek a live playback cursor away from its next frame.
#[derive(Debug, Clone, PartialEq, Eq, Hash)]
struct DecodeContextIdentity {
    source: SourceIdentity,
    offset_num: i64,
    offset_den: i64,
    prewarm: bool,
    /// A scrub's temporary-picture lane. A keyframe-only read disturbs its
    /// cursor, so it must never share one with the exact sequential walk.
    approximate: bool,
}

fn decode_context(
    layer: &VideoLayerDemand,
    program_time: Rational,
    prewarm: bool,
) -> DecodeContextIdentity {
    decode_context_lane(layer, program_time, prewarm, false)
}

fn decode_context_lane(
    layer: &VideoLayerDemand,
    program_time: Rational,
    prewarm: bool,
    approximate: bool,
) -> DecodeContextIdentity {
    let offset = layer.source_time.sub(&program_time);
    DecodeContextIdentity {
        source: layer.source_identity(),
        offset_num: offset.num,
        offset_den: offset.den,
        prewarm,
        approximate,
    }
}

/// One exact sample demand derived from one ordered Program video layer.
#[derive(Debug, Clone, PartialEq)]
pub struct VideoLayerDemand {
    pub contribution: Arc<WindowVideoContribution>,
    pub source_time: Rational,
    pub sample_time: Rational,
    pub source_frame: Option<i64>,
    /// Admitted source pixel aspect ratio for the bound stream.
    ///
    /// This is a media observation resource fact, not Program semantics.  It is
    /// part of the layer identity so a changed pixel aspect can never promote
    /// a cached frame composed under the previous geometry.
    pub source_pixel_aspect: Rational,
}

impl VideoLayerDemand {
    #[inline]
    pub fn source_identity(&self) -> SourceIdentity {
        self.contribution.source_identity()
    }
}

/// One authoritative frame demand: the complete ordered layer stack.
#[derive(Debug, Clone, PartialEq)]
pub struct VideoDemand {
    pub layers: Vec<VideoLayerDemand>,
    pub generation: i64,
    pub timeline_id: String,
    pub program_time: Rational,
    /// Exact preview raster scale of this demand (`1` = canonical raster).
    ///
    /// This is a derived execution parameter, never Program state: it belongs
    /// to the demand identity so a completed frame composed at another tier
    /// can never be promoted into this demand.
    pub preview_scale: Rational,
    /// Whether a layer whose exact sample is not already decoded may answer
    /// with the nearest cached source frame (or the keyframe lane) instead.
    ///
    /// Only a continuous scrub sets this. The delivered frame then reports
    /// `exact = false`, keeps the real Program time of the demand and the real
    /// source PTS of the frame it used, and can never promote into an exact
    /// demand.
    pub approximate: bool,
}

impl VideoDemand {
    /// The topmost layer (bottom-to-top order, so the last layer is on top).
    #[inline]
    pub fn top_layer(&self) -> &VideoLayerDemand {
        self.layers
            .last()
            .expect("a video demand always carries at least one layer")
    }

    #[inline]
    pub fn top_contribution(&self) -> &Arc<WindowVideoContribution> {
        &self.top_layer().contribution
    }

    #[inline]
    pub fn clip_id(&self) -> &str {
        &self.top_contribution().clip_id
    }

    #[inline]
    pub fn asset_id(&self) -> &str {
        &self.top_contribution().asset_id
    }

    #[inline]
    pub fn stream_id(&self) -> &str {
        &self.top_contribution().stream_id
    }

    #[inline]
    pub fn media_path(&self) -> &str {
        &self.top_contribution().media_path
    }

    #[inline]
    pub fn container_stream_index(&self) -> i64 {
        self.top_contribution().container_stream_index
    }

    #[inline]
    pub fn format_stream_id(&self) -> Option<i64> {
        self.top_contribution().format_stream_id
    }

    #[inline]
    pub fn binding_kind(&self) -> &str {
        &self.top_contribution().binding_kind
    }

    #[inline]
    pub fn source_revision(&self) -> i64 {
        self.top_contribution().media_revision
    }

}

#[derive(Debug, Clone)]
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
pub(crate) fn finalize_frame(
    frame: FrameData,
    mirrored_horizontally: bool,
    rotation_degrees_cw: i64,
    cancel: &dyn Fn() -> bool,
) -> Result<FrameData, DecodeError> {
    if !mirrored_horizontally && rotation_degrees_cw == 0 {
        return Ok(frame);
    }
    if !matches!(rotation_degrees_cw, 0 | 90 | 180 | 270) {
        return Err(canvas_error(format!(
            "Video rotation must be one of 0, 90, 180, or 270 degrees: {rotation_degrees_cw}"
        )));
    }
    let FrameData {
        presentation,
        width,
        height,
        line_size: stride,
        payload,
    } = frame;
    let width = width as usize;
    let height = height as usize;
    let row_bytes = width
        .checked_mul(3)
        .ok_or_else(|| canvas_error("Source row size is not representable"))?;
    let source_len = stride
        .checked_mul(height)
        .ok_or_else(|| canvas_error("Source frame size is not representable"))?;
    if stride < row_bytes || payload.len() < source_len {
        return Err(canvas_error("Decoded RGB24 frame has an invalid layout"));
    }
    let input_bytes = payload.len();
    let tight_bytes = row_bytes
        .checked_mul(height)
        .ok_or_else(|| canvas_error("Source frame size is not representable"))?;
    let (out_width, out_height) = match rotation_degrees_cw {
        90 | 270 => (height, width),
        _ => (width, height),
    };
    let out_row_bytes = out_width
        .checked_mul(3)
        .ok_or_else(|| canvas_error("Output row size is not representable"))?;
    // A stride-tight input is moved into the tight buffer; only a padded input
    // needs a copy, which is released as soon as the tight rows exist.
    let reuse_input = stride == row_bytes;
    let writes_output = rotation_degrees_cw != 0;
    let budget = display_transform_budget(
        input_bytes,
        tight_bytes,
        reuse_input,
        writes_output,
    )?;
    if cancel() {
        return Err(DecodeError::Cancelled);
    }
    let mut pixels = if budget.reuse_input {
        payload
    } else {
        let mut pixels = vec![0u8; budget.tight_bytes];
        for y in 0..height {
            if y % CANVAS_CANCEL_CHECK_ROWS == 0 && cancel() {
                return Err(DecodeError::Cancelled);
            }
            let source = &payload[y * stride..y * stride + row_bytes];
            pixels[y * row_bytes..(y + 1) * row_bytes].copy_from_slice(source);
        }
        // The padded input is consumed by the tight copy; release it before any
        // rotated output is allocated so the peak matches the budget model.
        drop(payload);
        pixels
    };
    if mirrored_horizontally {
        for y in 0..height {
            if y % CANVAS_CANCEL_CHECK_ROWS == 0 && cancel() {
                return Err(DecodeError::Cancelled);
            }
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
    if !writes_output {
        // Mirror-only: the tight buffer is the result; no second allocation.
        return Ok(FrameData {
            presentation,
            width: out_width as u32,
            height: out_height as u32,
            line_size: out_row_bytes,
            payload: pixels,
        });
    }
    let mut output = vec![0u8; budget.tight_bytes];
    match rotation_degrees_cw {
        90 => {
            for out_y in 0..out_height {
                if out_y % CANVAS_CANCEL_CHECK_ROWS == 0 && cancel() {
                    return Err(DecodeError::Cancelled);
                }
                for out_x in 0..out_width {
                    let source = (height - 1 - out_x) * row_bytes + out_y * 3;
                    let target = out_y * out_row_bytes + out_x * 3;
                    output[target..target + 3].copy_from_slice(&pixels[source..source + 3]);
                }
            }
        }
        180 => {
            let check_stride = CANVAS_CANCEL_CHECK_ROWS * width.max(1);
            for index in 0..width * height {
                if index % check_stride == 0 && cancel() {
                    return Err(DecodeError::Cancelled);
                }
                let source = (width * height - 1 - index) * 3;
                let target = index * 3;
                output[target..target + 3].copy_from_slice(&pixels[source..source + 3]);
            }
        }
        270 => {
            for out_y in 0..out_height {
                if out_y % CANVAS_CANCEL_CHECK_ROWS == 0 && cancel() {
                    return Err(DecodeError::Cancelled);
                }
                for out_x in 0..out_width {
                    let source = out_x * row_bytes + (width - 1 - out_y) * 3;
                    let target = out_y * out_row_bytes + out_x * 3;
                    output[target..target + 3].copy_from_slice(&pixels[source..source + 3]);
                }
            }
        }
        _ => unreachable!("rotation was validated above"),
    }
    // The tight source buffer is consumed by the rotated output.
    drop(pixels);
    Ok(FrameData {
        presentation,
        width: out_width as u32,
        height: out_height as u32,
        line_size: out_row_bytes,
        payload: output,
    })
}

/// Exact canvas geometry resolved at the renderer sampling boundary.
///
/// Every value is an exact rational until [`canvas_layout`] rounds the output
/// raster, the uniform display scale and the centered content rectangle.  All
/// dimension conversions and byte budgets are checked before any allocation,
/// so an unrepresentable or oversized canvas becomes a typed failure instead
/// of a truncated value or an unbounded allocation.  The native executor is
/// the only place the Program canvas composition is applied to pixels; the Qt
/// panel only adapts the final canvas frame to its widget.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
struct CanvasLayout {
    canvas_width: u32,
    canvas_height: u32,
    content_width: u32,
    content_height: u32,
    offset_x: u32,
    offset_y: u32,
    tight_bytes: usize,
    content_bytes: usize,
    output_bytes: usize,
}

fn canvas_error(detail: impl Into<String>) -> DecodeError {
    DecodeError::ImageConversionFailed {
        detail: detail.into(),
    }
}

/// Validate and convert one rounded exact geometry value into a bounded raster
/// dimension.
fn checked_dimension(value: Option<i64>, field: &str) -> Result<u32, DecodeError> {
    let value = value
        .ok_or_else(|| canvas_error(format!("Canvas {field} is not representable")))?;
    if value <= 0 {
        return Err(canvas_error(format!("Canvas {field} must be positive")));
    }
    let value = u32::try_from(value)
        .map_err(|_| canvas_error(format!("Canvas {field} is out of range: {value}")))?;
    if value > MAX_CANVAS_DIMENSION {
        return Err(canvas_error(format!(
            "Canvas {field} {value} exceeds the maximum supported dimension {MAX_CANVAS_DIMENSION}"
        )));
    }
    Ok(value)
}

/// Checked RGB24 byte size of one tightly packed raster.
fn raster_bytes(width: u32, height: u32) -> Result<usize, DecodeError> {
    (width as usize)
        .checked_mul(height as usize)
        .and_then(|pixels| pixels.checked_mul(3))
        .ok_or_else(|| canvas_error("RGB24 frame size is not representable"))
}

fn checked_sum(a: usize, b: usize, what: &str) -> Result<usize, DecodeError> {
    a.checked_add(b)
        .ok_or_else(|| canvas_error(format!("{what} is not representable")))
}

fn enforce_working_peak(
    peak_bytes: usize,
    operation: &str,
) -> Result<(), DecodeError> {
    if peak_bytes > MAX_CANVAS_WORKING_BYTES {
        return Err(canvas_error(format!(
            "{operation} peak {peak_bytes} bytes is above the preview working budget {MAX_CANVAS_WORKING_BYTES}"
        )));
    }
    Ok(())
}

/// True simultaneous-buffer peak for one display transform (mirror/rotation).
///
/// The model follows the actual ownership: `input_and_tight` is the input
/// `frame.payload` together with the tightly packed copy (or only the reused
/// payload), while `tight_and_output` is the tight buffer together with the
/// rotated output.  `writes_output` is false for a mirror-only transform, which
/// mutates and returns the tight buffer in place.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
struct DisplayTransformBudget {
    input_bytes: usize,
    tight_bytes: usize,
    reuse_input: bool,
    input_and_tight: usize,
    tight_and_output: usize,
    peak_bytes: usize,
}

fn display_transform_budget(
    input_bytes: usize,
    tight_bytes: usize,
    reuse_input: bool,
    writes_output: bool,
) -> Result<DisplayTransformBudget, DecodeError> {
    // When the input is stride-tight it is moved into the tight buffer, so the
    // retained buffer is its real (possibly larger) length; otherwise the
    // padded input and the new tight copy coexist.
    let retained_tight = if reuse_input { input_bytes } else { tight_bytes };
    let input_and_tight = if reuse_input {
        input_bytes
    } else {
        checked_sum(input_bytes, tight_bytes, "Display transform tight-copy peak")?
    };
    let tight_and_output = if writes_output {
        checked_sum(retained_tight, tight_bytes, "Display transform output peak")?
    } else {
        retained_tight
    };
    let peak_bytes = input_and_tight.max(tight_and_output);
    enforce_working_peak(peak_bytes, "Display transform")?;
    Ok(DisplayTransformBudget {
        input_bytes,
        tight_bytes,
        reuse_input,
        input_and_tight,
        tight_and_output,
        peak_bytes,
    })
}

/// True simultaneous-buffer peak for one canvas composition.
///
/// Stages mirror the real lifetime: `input_and_tight` counts the still-live
/// input payload beside the tight copy (or only the reused payload);
/// `tight_and_content` counts the tight buffer beside the resampled content
/// (only when a resampling happens); `content_and_output` counts the content
/// beside the canvas output after the tight buffer has been released.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
struct CanvasCompositionBudget {
    input_bytes: usize,
    tight_bytes: usize,
    content_bytes: usize,
    output_bytes: usize,
    reuse_input: bool,
    scale_needed: bool,
    input_and_tight: usize,
    tight_and_content: usize,
    content_and_output: usize,
    peak_bytes: usize,
}

fn canvas_composition_budget(
    input_bytes: usize,
    tight_bytes: usize,
    content_bytes: usize,
    output_bytes: usize,
    reuse_input: bool,
    scale_needed: bool,
) -> Result<CanvasCompositionBudget, DecodeError> {
    // The retained tight buffer is the moved input when stride-tight, otherwise
    // the freshly packed copy.  Its real length is what later stages hold.
    let retained_tight = if reuse_input { input_bytes } else { tight_bytes };
    let input_and_tight = if reuse_input {
        input_bytes
    } else {
        checked_sum(input_bytes, tight_bytes, "Canvas tight-copy peak")?
    };
    let (tight_and_content, content_and_output) = if scale_needed {
        (
            checked_sum(retained_tight, content_bytes, "Canvas resample peak")?,
            checked_sum(content_bytes, output_bytes, "Canvas output peak")?,
        )
    } else {
        (
            retained_tight,
            checked_sum(retained_tight, output_bytes, "Canvas output peak")?,
        )
    };
    let peak_bytes = input_and_tight
        .max(tight_and_content)
        .max(content_and_output);
    enforce_working_peak(peak_bytes, "Canvas composition")?;
    Ok(CanvasCompositionBudget {
        input_bytes,
        tight_bytes,
        content_bytes,
        output_bytes,
        reuse_input,
        scale_needed,
        input_and_tight,
        tight_and_content,
        content_and_output,
        peak_bytes,
    })
}

fn canvas_layout(
    raster_width: u32,
    raster_height: u32,
    rotation_degrees_cw: i64,
    source_pixel_aspect: Rational,
    canvas_width_pixels: i64,
    canvas_height_pixels: i64,
    canvas_pixel_aspect: Rational,
) -> Result<CanvasLayout, DecodeError> {
    if !matches!(rotation_degrees_cw, 0 | 90 | 180 | 270) {
        return Err(canvas_error(format!(
            "Video rotation must be one of 0, 90, 180, or 270 degrees: {rotation_degrees_cw}"
        )));
    }
    if raster_width == 0 || raster_height == 0 {
        return Err(canvas_error("Decoded video raster must be non-empty"));
    }
    if canvas_width_pixels <= 0 || canvas_height_pixels <= 0 {
        return Err(canvas_error("Program canvas dimensions must be positive"));
    }
    if !source_pixel_aspect.is_positive() || !canvas_pixel_aspect.is_positive() {
        return Err(canvas_error("Pixel aspect ratios must be positive"));
    }
    let raster_w = Rational::from_u32(raster_width);
    let raster_h = Rational::from_u32(raster_height);
    // The source display extent after the clockwise rotation: 90/270 swap the
    // coded raster and move the horizontal pixel aspect to the display height.
    let (display_w, display_h) = if rotation_degrees_cw == 90 || rotation_degrees_cw == 270 {
        (
            raster_w,
            raster_h
                .checked_mul(&source_pixel_aspect)
                .ok_or_else(|| canvas_error("Source display extent is not representable"))?,
        )
    } else {
        (
            raster_w
                .checked_mul(&source_pixel_aspect)
                .ok_or_else(|| canvas_error("Source display extent is not representable"))?,
            raster_h,
        )
    };
    if !display_w.is_positive() || !display_h.is_positive() {
        return Err(canvas_error("Source display extent must be positive"));
    }
    let canvas_display_w = Rational::from_i64(canvas_width_pixels)
        .checked_mul(&canvas_pixel_aspect)
        .ok_or_else(|| canvas_error("Canvas display extent is not representable"))?;
    let canvas_display_h = Rational::from_i64(canvas_height_pixels);

    let canvas_width = checked_dimension(canvas_display_w.checked_round_to_i64(), "width")?;
    let canvas_height = checked_dimension(canvas_display_h.checked_round_to_i64(), "height")?;

    let scale_w = canvas_display_w
        .checked_div(&display_w)
        .ok_or_else(|| canvas_error("Canvas fit scale is not representable"))?;
    let scale_h = canvas_display_h
        .checked_div(&display_h)
        .ok_or_else(|| canvas_error("Canvas fit scale is not representable"))?;
    let scale = if scale_w.cmp_to(&scale_h) == std::cmp::Ordering::Greater {
        scale_h
    } else {
        scale_w
    };
    let content_value = |extent: &Rational| -> Result<u32, DecodeError> {
        checked_dimension(
            extent
                .checked_mul(&scale)
                .and_then(|value| value.checked_round_to_i64()),
            "content",
        )
    };
    let content_width = content_value(&display_w)?.min(canvas_width);
    let content_height = content_value(&display_h)?.min(canvas_height);
    let offset_x = (canvas_width - content_width) / 2;
    let offset_y = (canvas_height - content_height) / 2;

    // The per-frame ceiling is independent of the working-set model: a frame
    // the executor cannot retain is never composed.  The simultaneous-buffer
    // budget is enforced by the caller's `canvas_composition_budget`, which
    // knows the live input payload and the actual reuse/scale path.
    let tight_bytes = raster_bytes(raster_width, raster_height)?;
    let content_bytes = raster_bytes(content_width, content_height)?;
    let output_bytes = raster_bytes(canvas_width, canvas_height)?;
    if output_bytes > MAX_CANVAS_FRAME_BYTES {
        return Err(canvas_error(format!(
            "Program canvas frame requires {output_bytes} bytes, above the preview frame budget {MAX_CANVAS_FRAME_BYTES}"
        )));
    }
    Ok(CanvasLayout {
        canvas_width,
        canvas_height,
        content_width,
        content_height,
        offset_x,
        offset_y,
        tight_bytes,
        content_bytes,
        output_bytes,
    })
}

/// Compose one display-transformed RGB24 frame onto the Program canvas.
///
/// The frame has already had the Core display transform (mirror first, then
/// clockwise rotation) applied.  It is uniformly scaled to fit the canvas
/// display extent, centered, and left on a black background with no crop and no
/// anisotropic stretch.  Source and canvas pixel aspect ratios are applied as
/// exact display geometry before the single resampling step.  Geometry and
/// buffer budgets are validated before allocation, and the pixel loops poll
/// `cancel` so a supersede/close can reclaim the worker instead of waiting for
/// a large canvas to finish.
fn compose_canvas_frame(
    frame: FrameData,
    rotation_degrees_cw: i64,
    source_pixel_aspect: Rational,
    canvas_width_pixels: i64,
    canvas_height_pixels: i64,
    canvas_pixel_aspect: Rational,
    cancel: &dyn Fn() -> bool,
) -> Result<FrameData, DecodeError> {
    let layout = canvas_layout(
        frame.width,
        frame.height,
        rotation_degrees_cw,
        source_pixel_aspect,
        canvas_width_pixels,
        canvas_height_pixels,
        canvas_pixel_aspect,
    )?;
    if cancel() {
        return Err(DecodeError::Cancelled);
    }
    if layout.content_width == frame.width
        && layout.content_height == frame.height
        && layout.offset_x == 0
        && layout.offset_y == 0
        && layout.canvas_width == frame.width
        && layout.canvas_height == frame.height
    {
        return Ok(frame);
    }
    let FrameData {
        presentation,
        width,
        height,
        line_size: stride,
        payload,
    } = frame;
    let width = width as usize;
    let height = height as usize;
    let source_row = width
        .checked_mul(3)
        .ok_or_else(|| canvas_error("Source row size is not representable"))?;
    let source_len = stride
        .checked_mul(height)
        .ok_or_else(|| canvas_error("Source frame size is not representable"))?;
    if stride < source_row || payload.len() < source_len {
        return Err(canvas_error("Decoded RGB24 frame has an invalid layout"));
    }
    let reuse_input = stride == source_row;
    let scale_needed = !(layout.content_width == width as u32
        && layout.content_height == height as u32);
    // Validate the true simultaneous-buffer peak before the first allocation.
    let budget = canvas_composition_budget(
        payload.len(),
        layout.tight_bytes,
        layout.content_bytes,
        layout.output_bytes,
        reuse_input,
        scale_needed,
    )?;
    // Stage 1: tight rows.  A stride-tight input is moved; a padded input is
    // copied and then released so it does not overlap the later buffers.
    let tight = if budget.reuse_input {
        payload
    } else {
        let mut tight = vec![0u8; budget.tight_bytes];
        for y in 0..height {
            if y % CANVAS_CANCEL_CHECK_ROWS == 0 && cancel() {
                return Err(DecodeError::Cancelled);
            }
            let start = y * stride;
            tight[y * source_row..(y + 1) * source_row]
                .copy_from_slice(&payload[start..start + source_row]);
        }
        drop(payload);
        tight
    };
    // Stage 2: resample, or reuse the tight buffer when the content size
    // matches.  The tight source is explicitly released once resampling is
    // complete so the output stage peak matches the budget model.
    let content = if budget.scale_needed {
        let scaled = scale_rgb24(
            &tight,
            width,
            height,
            layout.content_width as usize,
            layout.content_height as usize,
            budget.content_bytes,
            cancel,
        )?;
        drop(tight);
        scaled
    } else {
        tight
    };
    if cancel() {
        return Err(DecodeError::Cancelled);
    }
    let canvas_row = budget
        .output_bytes
        .checked_div(layout.canvas_height as usize)
        .ok_or_else(|| canvas_error("Canvas row size is not representable"))?;
    let content_row = (layout.content_width as usize)
        .checked_mul(3)
        .ok_or_else(|| canvas_error("Content row size is not representable"))?;
    let mut output = vec![0u8; budget.output_bytes];
    for y in 0..layout.content_height as usize {
        if y % CANVAS_CANCEL_CHECK_ROWS == 0 && cancel() {
            return Err(DecodeError::Cancelled);
        }
        let source = &content[y * content_row..(y + 1) * content_row];
        let target_start =
            (layout.offset_y as usize + y) * canvas_row + layout.offset_x as usize * 3;
        output[target_start..target_start + content_row].copy_from_slice(source);
    }
    // The resampled content is consumed by the canvas output.
    drop(content);
    Ok(FrameData {
        presentation,
        width: layout.canvas_width,
        height: layout.canvas_height,
        line_size: canvas_row,
        payload: output,
    })
}

/// Bilinear RGB24 resampling for the canvas composition.
///
/// This is the single renderer-owned filtering step; it never changes the
/// canvas geometry, alignment or background decided by `canvas_layout`.  The
/// caller has already validated the exact `output_bytes` budget.
fn scale_rgb24(
    source: &[u8],
    source_width: usize,
    source_height: usize,
    target_width: usize,
    target_height: usize,
    output_bytes: usize,
    cancel: &dyn Fn() -> bool,
) -> Result<Vec<u8>, DecodeError> {
    if source_width == target_width && source_height == target_height {
        return Ok(source.to_vec());
    }
    let mut output = vec![0u8; output_bytes];
    let scale_x = if target_width > 1 && source_width > 1 {
        (source_width as f64 - 1.0) / (target_width as f64 - 1.0)
    } else {
        0.0
    };
    let scale_y = if target_height > 1 && source_height > 1 {
        (source_height as f64 - 1.0) / (target_height as f64 - 1.0)
    } else {
        0.0
    };
    let max_x = source_width.saturating_sub(1);
    let max_y = source_height.saturating_sub(1);
    for ty in 0..target_height {
        if ty % CANVAS_CANCEL_CHECK_ROWS == 0 && cancel() {
            return Err(DecodeError::Cancelled);
        }
        let sample_y = ty as f64 * scale_y;
        let y0 = sample_y.floor() as usize;
        let y1 = (y0 + 1).min(max_y);
        let fy = sample_y - y0 as f64;
        for tx in 0..target_width {
            let sample_x = tx as f64 * scale_x;
            let x0 = sample_x.floor() as usize;
            let x1 = (x0 + 1).min(max_x);
            let fx = sample_x - x0 as f64;
            let p00 = (y0 * source_width + x0) * 3;
            let p01 = (y0 * source_width + x1) * 3;
            let p10 = (y1 * source_width + x0) * 3;
            let p11 = (y1 * source_width + x1) * 3;
            let target = (ty * target_width + tx) * 3;
            for channel in 0..3 {
                let top = source[p00 + channel] as f64 * (1.0 - fx)
                    + source[p01 + channel] as f64 * fx;
                let bottom = source[p10 + channel] as f64 * (1.0 - fx)
                    + source[p11 + channel] as f64 * fx;
                let value = top * (1.0 - fy) + bottom * fy;
                output[target + channel] = value.round().clamp(0.0, 255.0) as u8;
            }
        }
    }
    Ok(output)
}

/// One completed delivery for the Qt bridge.
#[derive(Debug)]
pub enum Delivery {
    Frame {
        serial: i64,
        promoted: bool,
        /// Whether every video layer is the exact Program sample of this demand.
        exact: bool,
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
    must_finish: bool,
}

struct SpeculativeSlot {
    demand: VideoDemand,
    frame: FrameData,
    kind: TaskKind,
    /// Whether the completed picture is the exact sample of its own demand. A
    /// temporary scrub picture can never be promoted as an exact frame.
    exact: bool,
}

struct State {
    authoritative: Option<Task>,
    /// Queued same-source future frames, nearest first.
    lookahead: VecDeque<Task>,
    prewarm: Option<Task>,
    prewarm_following: Option<Task>,
    slots: Vec<SpeculativeSlot>,
    deliveries: VecDeque<Delivery>,
    cancel_below: i64,
    latest_serial: i64,
    lookahead_token: u64,
    prewarm_token: u64,
    /// Last issued lookahead window; keeps a completed slot promotable after
    /// the worker has taken (and finished) the queued task.
    lookahead_demands: Vec<VideoDemand>,
    /// Last issued prewarm target; survives steady authoritative submits and
    /// the worker taking the task.
    prewarm_demand: Option<VideoDemand>,
    prewarm_following_demand: Option<VideoDemand>,
    prewarm_authority: bool,
    pinned_sources: Vec<DecodeContextIdentity>,
    /// Authoritative frames promoted from a cross-source cut prewarm slot.
    promoted_prewarms: u64,
    /// Already delivered by submit; the worker only adopts cursors and prunes.
    inline_promotion: Option<i64>,
    closed: bool,
}

impl State {
    fn new() -> Self {
        State {
            authoritative: None,
            lookahead: VecDeque::new(),
            prewarm: None,
            prewarm_following: None,
            slots: Vec::new(),
            deliveries: VecDeque::new(),
            cancel_below: 0,
            latest_serial: 0,
            lookahead_token: 0,
            prewarm_token: 0,
            lookahead_demands: Vec::new(),
            prewarm_demand: None,
            prewarm_following_demand: None,
            prewarm_authority: false,
            pinned_sources: Vec::new(),
            promoted_prewarms: 0,
            inline_promotion: None,
            closed: false,
        }
    }

    fn submit(&mut self, demand: VideoDemand, serial: i64) {
        if self.closed {
            return;
        }
        self.latest_serial = serial;
        self.inline_promotion = None;
        self.pinned_sources = demand.layers.iter()
            .map(|layer| decode_context(layer, demand.program_time, false))
            .collect();
        // A new authoritative request invalidates any *queued* same-source
        // lookahead; completed speculative slots survive as promotion
        // candidates.  The cut prewarm is intentionally left queued: it is a
        // bounded best-effort future decode that must survive the steady
        // authoritative frames until its exact demand arrives, it is replaced
        // or it is cancelled.
        self.lookahead.clear();
        self.lookahead_token += 1;
        self.authoritative = Some(Task {
            demand,
            serial,
            token: 0,
            kind: TaskKind::Authoritative,
            must_finish: false,
        });
    }

    /// Establish authority before consuming an exact completed private frame.
    /// No decode or composition is performed while holding the state lock.
    fn submit_ready(&mut self, demand: VideoDemand, serial: i64) -> Option<Delivery> {
        self.submit(demand.clone(), serial);
        if self.closed || demand.generation <= self.cancel_below {
            return None;
        }
        let (frame, exact) = self.take_promotable(&demand)?;
        self.inline_promotion = Some(serial);
        Some(Delivery::Frame {
            serial,
            promoted: true,
            exact,
            presentation: frame.presentation,
            width: frame.width,
            height: frame.height,
            line_size: frame.line_size,
            payload: frame.payload,
        })
    }

    fn submit_prepared(
        &mut self,
        demand: VideoDemand,
        serial: i64,
    ) -> Option<Delivery> {
        self.set_prewarm_pair(Some(demand.clone()), None);
        self.prewarm_authority = true;
        if let Some(task) = self.prewarm.as_mut() {
            task.must_finish = true;
        }
        self.submit_ready(demand, serial)
    }

    /// Replace the bounded same-source lookahead window.
    ///
    /// The Program owns which future demands are legal and in what order; this
    /// owner only bounds the count, drops duplicates and never invents a
    /// neighbour. An empty window clears the queued frames and their slots.
    fn prefetch(&mut self, demands: Vec<VideoDemand>, serial: i64) {
        if self.closed || serial != self.latest_serial {
            return;
        }
        self.lookahead_token += 1;
        self.lookahead.clear();
        self.lookahead_demands.clear();
        for demand in demands {
            if self.lookahead_demands.len() >= MAX_LOOKAHEAD_FRAMES {
                break;
            }
            if self.lookahead_demands.contains(&demand) {
                continue;
            }
            self.lookahead_demands.push(demand.clone());
            self.lookahead.push_back(Task {
                demand,
                serial,
                token: self.lookahead_token,
                kind: TaskKind::Lookahead,
                must_finish: false,
            });
        }
        // A replaced window invalidates a completed slot for an old target
        // before it could ever be promoted; a prewarm slot is untouched.
        self.prune_slots();
    }

    /// Set or clear the cross-source cut prewarm target.
    ///
    /// Unlike the same-source lookahead the prewarm is not tied to the latest
    /// authoritative serial; it is valid while its token is current and its
    /// generation is above the cancel floor.  Passing `None` clears it.
    fn set_prewarm(&mut self, demand: Option<VideoDemand>) {
        self.set_prewarm_pair(demand, None);
    }

    fn set_prewarm_pair(
        &mut self,
        demand: Option<VideoDemand>,
        following: Option<VideoDemand>,
    ) {
        if self.closed {
            return;
        }
        self.prewarm_token += 1;
        self.prewarm_authority = false;
        self.prewarm_demand = demand.clone();
        self.prewarm_following_demand = following.clone();
        self.prewarm = demand.map(|demand| Task {
            demand,
            serial: self.latest_serial,
            token: self.prewarm_token,
            kind: TaskKind::Prewarm,
            must_finish: false,
        });
        self.prewarm_following = following.map(|demand| Task {
            demand,
            serial: self.latest_serial,
            token: self.prewarm_token,
            kind: TaskKind::Prewarm,
            must_finish: false,
        });
        self.prune_slots();
    }

    /// Invalidate the same-source lookahead target and its completed slot.
    fn drop_lookahead(&mut self) {
        self.lookahead.clear();
        self.lookahead_demands.clear();
        self.lookahead_token += 1;
        self.prune_slots();
    }

    fn cancel(&mut self, generation: i64) {
        if generation > self.cancel_below {
            self.cancel_below = generation;
        }
        if self
            .lookahead
            .iter()
            .any(|task| task.demand.generation <= self.cancel_below)
        {
            self.lookahead
                .retain(|task| task.demand.generation > self.cancel_below);
            self.lookahead_token += 1;
        }
        if let Some(task) = &self.prewarm {
            if task.demand.generation <= self.cancel_below {
                self.prewarm = None;
                self.prewarm_token += 1;
            }
        }
        self.lookahead_demands
            .retain(|demand| demand.generation > self.cancel_below);
        if self
            .prewarm_demand
            .as_ref()
            .is_some_and(|demand| demand.generation <= self.cancel_below)
        {
            self.prewarm_demand = None;
        }
        if let Some(task) = &self.prewarm_following {
            if task.demand.generation <= self.cancel_below {
                self.prewarm_following = None;
                self.prewarm_token += 1;
            }
        }
        if self
            .prewarm_following_demand
            .as_ref()
            .is_some_and(|demand| demand.generation <= self.cancel_below)
        {
            self.prewarm_following_demand = None;
        }
        self.prune_slots();
    }

    fn close(&mut self) {
        self.closed = true;
        self.inline_promotion = None;
        self.authoritative = None;
        self.lookahead.clear();
        self.prewarm = None;
        self.prewarm_following = None;
        self.lookahead_demands.clear();
        self.prewarm_demand = None;
        self.prewarm_following_demand = None;
        self.slots.clear();
        self.deliveries.clear();
    }

    fn push(&mut self, delivery: Delivery) {
        if self.deliveries.len() >= MAX_DELIVERIES {
            // The bounded queue exists to cap *frame* memory, not to lose the
            // end of a request. The Qt bridge releases its interactive decode
            // lease on a frame/error/finished delivery, so a dropped terminal
            // delivery leaves that handle to the bridge's own supersede and
            // staleness bounds instead of an immediate release.
            //
            // Drop the oldest *frame* first. Only when every queued delivery is
            // already terminal does the oldest terminal go, which keeps the
            // newest serial's end in the queue: a superseded serial can never
            // be displayed again, while the newest one is the demand the user
            // is watching. Bounded, not lossless - the bridge's lease handles
            // are bounded and expire, so losing an old terminal cannot pin an
            // interactive lease or grow the bridge map.
            let victim = self
                .deliveries
                .iter()
                .position(|queued| matches!(queued, Delivery::Frame { .. }))
                .unwrap_or(0);
            self.deliveries.remove(victim);
        }
        self.deliveries.push_back(delivery);
    }

    fn take_promotable(&mut self, demand: &VideoDemand) -> Option<(FrameData, bool)> {
        let index = self.slots.iter().position(|slot| &slot.demand == demand)?;
        let slot = self.slots.remove(index);
        // Only an exact cut prewarm counts as a promoted prewarm: a temporary
        // scrub picture is not the frame the cut was prepared for.
        if slot.kind == TaskKind::Prewarm && slot.exact {
            self.promoted_prewarms += 1;
        }
        Some((slot.frame, slot.exact))
    }

    #[cfg(test)]
    fn store_speculative(&mut self, demand: VideoDemand, frame: FrameData) {
        let kind = if self.prewarm_following_demand.as_ref() == Some(&demand)
            || self.prewarm_demand.as_ref() == Some(&demand)
        {
            TaskKind::Prewarm
        } else {
            TaskKind::Lookahead
        };
        self.insert_slot(demand, frame, kind, true);
    }

    /// Validate a completed speculative task and insert its frame under the
    /// same state lock.  Once `prewarm(None)`, a replacement, `cancel` or
    /// `close` has completed, a previously in-flight result can no longer be
    /// inserted or later promoted.
    fn store_speculative_if_current(&mut self, task: &Task, frame: FrameData, exact: bool) {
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
        self.insert_slot(task.demand.clone(), frame, task.kind, exact);
    }

    fn insert_slot(
        &mut self,
        demand: VideoDemand,
        frame: FrameData,
        kind: TaskKind,
        exact: bool,
    ) {
        if self.closed || frame.byte_len() > MAX_SPECULATIVE_BYTES {
            return;
        }
        if let Some(index) = self.slots.iter().position(|slot| slot.demand == demand) {
            self.slots.remove(index);
        } else if self.slots.len() >= MAX_SPECULATIVE_SLOTS {
            self.slots.remove(0);
        }
        self.slots.push(SpeculativeSlot {
            demand,
            frame,
            kind,
            exact,
        });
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
        let lookahead = self.lookahead_demands.clone();
        let prewarm_following = self.prewarm_following_demand.clone();
        let prewarm = self.prewarm_demand.clone();
        let authoritative = self
            .authoritative
            .as_ref()
            .filter(|task| task.demand.generation > self.cancel_below)
            .map(|task| task.demand.clone());
        self.slots.retain(|slot| {
            lookahead.contains(&slot.demand)
                || prewarm.as_ref() == Some(&slot.demand)
                || prewarm_following.as_ref() == Some(&slot.demand)
                || authoritative.as_ref() == Some(&slot.demand)
        });
    }

    fn speculative_source_identities(&self) -> Vec<DecodeContextIdentity> {
        let mut identities = Vec::new();
        for demand in &self.lookahead_demands {
            identities.extend(demand.layers.iter().map(|layer| {
                decode_context(layer, demand.program_time, false)
            }));
        }
        for (demand, prewarm) in [
            (&self.prewarm_demand, true),
            (&self.prewarm_following_demand, true),
        ] {
            if let Some(demand) = demand {
                identities.extend(demand.layers.iter().map(|layer| {
                    decode_context(layer, demand.program_time, prewarm)
                }));
            }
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
    /// Diagnostic per-stage costs of the last batch, in nanoseconds.  They
    /// exist so a measurement harness can attribute one Preview frame to the
    /// codec, container I/O, color conversion, RGB24 copy and shared
    /// compositor instead of reporting a single opaque wall time.
    stage_decode: AtomicU64,
    stage_io: AtomicU64,
    stage_convert: AtomicU64,
    stage_pack: AtomicU64,
    stage_compose: AtomicU64,
    frames_composed: AtomicUsize,
    /// Diagnostics of the executor-owned GOP frame cache.  The cache itself is
    /// worker-owned; these atomics only publish its bounded counters.
    cache_hits: AtomicU64,
    cache_misses: AtomicU64,
    cache_evictions: AtomicU64,
    cache_refused: AtomicU64,
    cache_bytes: AtomicUsize,
    cache_frames: AtomicUsize,
    /// Cumulative explicit seek/flush operations executed by this executor.
    seek_count: AtomicU64,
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
            stage_decode: AtomicU64::new(0),
            stage_io: AtomicU64::new(0),
            stage_convert: AtomicU64::new(0),
            stage_pack: AtomicU64::new(0),
            stage_compose: AtomicU64::new(0),
            frames_composed: AtomicUsize::new(0),
            cache_hits: AtomicU64::new(0),
            cache_misses: AtomicU64::new(0),
            cache_evictions: AtomicU64::new(0),
            cache_refused: AtomicU64::new(0),
            cache_bytes: AtomicUsize::new(0),
            cache_frames: AtomicUsize::new(0),
            seek_count: AtomicU64::new(0),
        });
        let worker_shared = Arc::clone(&shared);
        let worker = thread::spawn(move || worker_loop(worker_shared));
        VideoExecutor {
            shared,
            worker: Mutex::new(Some(worker)),
        }
    }

    pub fn submit(&self, demand: VideoDemand, serial: i64) -> Option<Delivery> {
        let ready = self.shared.state.lock().unwrap().submit_ready(demand, serial);
        self.shared.cancel_flag.store(false, Ordering::SeqCst);
        self.shared.condvar.notify_all();
        ready
    }

    pub fn submit_prepared(
        &self,
        demand: VideoDemand,
        serial: i64,
    ) -> Option<Delivery> {
        let ready = self
            .shared
            .state
            .lock()
            .unwrap()
            .submit_prepared(demand, serial);
        self.shared.cancel_flag.store(false, Ordering::SeqCst);
        self.shared.condvar.notify_all();
        ready
    }

    pub fn prefetch(&self, demands: Vec<VideoDemand>, serial: i64) {
        {
            let mut state = self.shared.state.lock().unwrap();
            state.prefetch(demands, serial);
        }
        self.shared.condvar.notify_all();
    }

    pub fn set_prewarm(
        &self,
        demand: Option<VideoDemand>,
        following: Option<VideoDemand>,
    ) {
        {
            let mut state = self.shared.state.lock().unwrap();
            state.set_prewarm_pair(demand, following);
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
        py.detach(|| self.next_delivery(None))
    }

    /// Block at most `timeout` for the next delivery, releasing the GIL.
    ///
    /// ``None`` means "no delivery yet" *or* "closed"; the caller
    /// distinguishes them with :meth:`is_closed`.  The wait ends on the same
    /// condition variable the executor already notifies, so a delivery still
    /// wakes the reader immediately; the timeout only bounds how long a host
    /// that has its own pending work can sleep before it looks at it again.
    pub fn run_next_timeout(
        &self,
        py: Python<'_>,
        timeout: std::time::Duration,
    ) -> Option<Delivery> {
        py.detach(|| self.next_delivery(Some(timeout)))
    }

    /// Wake a waiting reader without changing any executor state.
    ///
    /// The host publishes its own work on its side of the boundary; this only
    /// ends the bounded wait so that work is picked up promptly.  It never
    /// cancels, replaces or reorders a decode task.
    pub fn wake(&self) {
        let _guard = self.shared.state.lock().unwrap();
        self.shared.condvar.notify_all();
    }

    /// Drop the retained same-source lookahead target and its completed slot.
    ///
    /// A replacement lookahead is resolved and encoded on the host side, so the
    /// slot of the target it replaces must be invalidated now rather than when
    /// the replacement reaches the executor.  The authoritative demand, the cut
    /// prewarm and the queued task of either lane are untouched.
    pub fn drop_lookahead(&self) {
        {
            let mut state = self.shared.state.lock().unwrap();
            state.drop_lookahead();
        }
        self.shared.condvar.notify_all();
    }

    fn next_delivery(&self, timeout: Option<std::time::Duration>) -> Option<Delivery> {
        let mut state = self.shared.state.lock().unwrap();
        let mut remaining = timeout;
        loop {
            if let Some(delivery) = state.deliveries.pop_front() {
                return Some(delivery);
            }
            if state.closed {
                return None;
            }
            match remaining {
                None => {
                    state = self.shared.condvar.wait(state).unwrap();
                }
                Some(budget) => {
                    let waited = self.shared.condvar.wait_timeout(state, budget).unwrap();
                    state = waited.0;
                    if waited.1.timed_out() {
                        return state.deliveries.pop_front();
                    }
                    // A notify without a delivery (a submission, a cancel or a
                    // host wake) ends the bounded wait too: the caller then
                    // looks at its own pending work before waiting again.
                    return state.deliveries.pop_front();
                }
            }
        }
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

    /// Cumulative nanoseconds spent inside FFmpeg decode.
    pub fn stage_decode_nanos(&self) -> u64 {
        self.shared.stage_decode.load(Ordering::SeqCst)
    }

    /// Cumulative nanoseconds spent in container I/O (`av_read_frame`).
    pub fn stage_io_nanos(&self) -> u64 {
        self.shared.stage_io.load(Ordering::SeqCst)
    }

    /// Cumulative nanoseconds spent in the YUV -> RGB24 color conversion.
    pub fn stage_convert_nanos(&self) -> u64 {
        self.shared.stage_convert.load(Ordering::SeqCst)
    }

    /// Cumulative nanoseconds spent copying the converted RGB24 payload.
    pub fn stage_pack_nanos(&self) -> u64 {
        self.shared.stage_pack.load(Ordering::SeqCst)
    }

    /// Cumulative nanoseconds spent in the shared Program compositor.
    pub fn stage_compose_nanos(&self) -> u64 {
        self.shared.stage_compose.load(Ordering::SeqCst)
    }

    /// Number of frames this executor composed and delivered.
    pub fn frames_composed(&self) -> usize {
        self.shared.frames_composed.load(Ordering::SeqCst)
    }

    /// GOP frame cache hits (a decoded source frame answered without a seek).
    pub fn cache_hits(&self) -> u64 {
        self.shared.cache_hits.load(Ordering::SeqCst)
    }

    /// GOP frame cache misses (the exact frame had to be decoded).
    pub fn cache_misses(&self) -> u64 {
        self.shared.cache_misses.load(Ordering::SeqCst)
    }

    /// Frames evicted by the per-source or global byte budget.
    pub fn cache_evictions(&self) -> u64 {
        self.shared.cache_evictions.load(Ordering::SeqCst)
    }

    /// Frames refused because one frame alone exceeded the byte budget.
    pub fn cache_refused(&self) -> u64 {
        self.shared.cache_refused.load(Ordering::SeqCst)
    }

    /// Bytes currently retained by the GOP frame cache.
    pub fn cache_bytes(&self) -> usize {
        self.shared.cache_bytes.load(Ordering::SeqCst)
    }

    /// Frames currently retained by the GOP frame cache.
    pub fn cache_frames(&self) -> usize {
        self.shared.cache_frames.load(Ordering::SeqCst)
    }

    /// Cumulative explicit seek/flush operations this executor executed.
    pub fn seek_count(&self) -> u64 {
        self.shared.seek_count.load(Ordering::SeqCst)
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
    if state.authoritative.is_some() && !task.must_finish {
        // Entering a new stacked contribution is the deadline-sensitive case:
        // the complete target has more layers than the current authoritative
        // frame. Let that bounded prewarm finish once started; otherwise every
        // steady frame can interrupt it before the new layer is ready. Exit
        // prewarms remain yieldable because their target is cheaper and the
        // authoritative frame must stay responsive.
        let entering_layer = task.kind == TaskKind::Prewarm
            && task.demand.layers.len() > state.pinned_sources.len();
        if !entering_layer {
            return Some(SpeculativeStop::Yield);
        }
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
            if task.token == state.lookahead_token
                && task.serial == state.latest_serial
                && state.lookahead_demands.contains(&task.demand)
            {
                state.lookahead.push_front(task);
            }
        }
        TaskKind::Prewarm => {
            if task.token == state.prewarm_token {
                if state.prewarm_demand.as_ref() == Some(&task.demand) {
                    state.prewarm = Some(task);
                } else if state.prewarm_following_demand.as_ref() == Some(&task.demand) {
                    state.prewarm_following = Some(task);
                }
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
        promoted: Option<(FrameData, bool)>,
    },
    /// Its exact frame was delivered by submit; only cursor adoption remains.
    InlinePromoted(Task),
    /// An authoritative task that was already superseded when selected.
    SupersededAuthoritative { serial: i64 },
    /// A valid speculative task (lookahead or prewarm).
    Speculative(Task),
}

/// Pick the next unit of work by deterministic priority: authoritative first,
/// then the cross-source cut prewarm, then the same-source lookahead.  Cut
/// preparation has a real playback deadline; ordinary lookahead is useful only
/// after that deadline-sensitive work has had a chance to run.  A bounded
/// prewarm can never starve the authoritative frame.
fn next_work(shared: &Shared) -> Option<Work> {
    let mut state = shared.state.lock().unwrap();
    loop {
        if state.closed {
            return None;
        }
        if state.prewarm_authority {
            if let Some(task) = state.prewarm.take() {
                return Some(Work::Speculative(task));
            }
        }
        if let Some(task) = state.authoritative.take() {
            state.prewarm_authority = false;
            if task.demand.generation <= state.cancel_below
                || task.serial != state.latest_serial
            {
                return Some(Work::SupersededAuthoritative {
                    serial: task.serial,
                });
            }
            if state.inline_promotion.take() == Some(task.serial) {
                return Some(Work::InlinePromoted(task));
            }
            let promoted = state.take_promotable(&task.demand);
            return Some(Work::Authoritative { task, promoted });
        }
        if let Some(task) = state.prewarm.take() {
            return Some(Work::Speculative(task));
        }
        if let Some(task) = state.prewarm_following.take() {
            return Some(Work::Speculative(task));
        }
        if !state.lookahead.is_empty() {
            let task = state.lookahead.remove(0).expect("checked non-empty");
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
    sessions: &mut HashMap<DecodeContextIdentity, VideoSourceSession>,
    order: &mut VecDeque<DecodeContextIdentity>,
    keep: &[DecodeContextIdentity],
) {
    let protected = shared.state.lock().unwrap().speculative_source_identities();
    let victims: Vec<DecodeContextIdentity> = sessions
        .keys()
        .filter(|identity| !keep.contains(*identity) && !protected.contains(*identity))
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

/// Promotion transfers prepared cursors without touching an existing live one.
fn adopt_prewarm_sessions(
    sessions: &mut HashMap<DecodeContextIdentity, VideoSourceSession>,
    order: &mut VecDeque<DecodeContextIdentity>,
    demand: &VideoDemand,
) {
    for layer in &demand.layers {
        let warm = decode_context(layer, demand.program_time, true);
        let live = decode_context(layer, demand.program_time, false);
        if !sessions.contains_key(&live) {
            if let Some(session) = sessions.remove(&warm) {
                order.retain(|key| key != &warm);
                sessions.insert(live.clone(), session);
                order.push_back(live);
            }
        }
    }
}

fn worker_loop(shared: Arc<Shared>) {
    let mut sessions: HashMap<DecodeContextIdentity, VideoSourceSession> = HashMap::new();
    let mut order: VecDeque<DecodeContextIdentity> = VecDeque::new();
    let mut accumulator = Vec::new();
    // The decoded-frame cache is owned by this worker loop, exactly like the
    // source sessions: closing the executor (tab close) ends the loop and drops
    // every cached frame, so no native decoder or cache outlives its tab.
    let mut frame_cache = GopFrameCache::new(
        DEFAULT_GOP_FRAME_CACHE_BYTES,
        MAX_GOP_FRAMES_PER_SOURCE,
    );
    while let Some(work) = next_work(&shared) {
        let task = match work {
            Work::InlinePromoted(task) => {
                if !is_task_superseded(&shared, &task) {
                    adopt_prewarm_sessions(&mut sessions, &mut order, &task.demand);
                }
                // The submit caller delivers both frame and completion in
                // order. Never race its request lookup with a worker finish.
                let keep = shared.state.lock().unwrap().pinned_sources.clone();
                prune_sessions(&shared, &mut sessions, &mut order, &keep);
                continue;
            }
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
                if let Some((frame, exact)) = promoted {
                    adopt_prewarm_sessions(&mut sessions, &mut order, &task.demand);
                    push_delivery(
                        &shared,
                        Delivery::Frame {
                            serial: task.serial,
                            promoted: true,
                            // A prepared speculative frame carries its own
                            // exactness: a temporary scrub picture stays
                            // temporary even when it was prepared in advance.
                            exact,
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
                    let keep: Vec<_> = task.demand.layers.iter()
                        .map(|layer| decode_context(layer, task.demand.program_time, false))
                        .collect();
                    prune_sessions(&shared, &mut sessions, &mut order, &keep);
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
        match decode_task(
            &shared,
            &mut sessions,
            &mut order,
            &mut frame_cache,
            &task,
            &mut accumulator,
        ) {
            Ok((frame, exact)) => {
                if task.kind.is_authoritative() {
                    push_delivery(
                        &shared,
                        Delivery::Frame {
                            serial: task.serial,
                            promoted: false,
                            exact,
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
                        .store_speculative_if_current(&task, frame, exact);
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
        publish_cache_stats(&shared, &frame_cache);
        let keep = shared.state.lock().unwrap().pinned_sources.clone();
        prune_sessions(&shared, &mut sessions, &mut order, &keep);
    }
    sessions.clear();
    frame_cache.clear();
    publish_cache_stats(&shared, &frame_cache);
    shared.retained_sessions.store(0, Ordering::SeqCst);
}

/// Publish the worker-owned cache counters for the executor's diagnostics.
fn publish_cache_stats(shared: &Shared, cache: &GopFrameCache) {
    let stats = cache.stats();
    shared.cache_hits.store(stats.hits, Ordering::SeqCst);
    shared.cache_misses.store(stats.misses, Ordering::SeqCst);
    shared.cache_evictions.store(stats.evictions, Ordering::SeqCst);
    shared.cache_refused.store(stats.refused, Ordering::SeqCst);
    shared.cache_bytes.store(stats.bytes, Ordering::SeqCst);
    shared.cache_frames.store(stats.frames, Ordering::SeqCst);
}

/// Choose the session to evict when the budget is reached: the oldest entry
/// that is neither the source being opened nor the pinned authoritative source.
/// Pinned contexts are never evicted by another layer or speculative work.
fn eviction_victim<T: PartialEq>(
    order: &VecDeque<T>,
    keep: &T,
    pinned: &[T],
) -> Option<usize> {
    order
        .iter()
        .position(|key| key != keep && !pinned.contains(key))
}

/// Open (or refresh LRU order of) the physical source session for one layer.
///
/// Protect all contexts of both the latest authoritative frame and this task.
/// A multi-layer decode cannot evict its own earlier layers. Retention is
/// bounded by the base budget or this protected union, whichever is larger;
/// post-task pruning removes obsolete offsets and speculative lanes.
fn ensure_session(
    shared: &Shared,
    sessions: &mut HashMap<DecodeContextIdentity, VideoSourceSession>,
    order: &mut VecDeque<DecodeContextIdentity>,
    contribution: &WindowVideoContribution,
    identity: &DecodeContextIdentity,
    task_contexts: &[DecodeContextIdentity],
) -> Result<(), DecodeError> {
    if !sessions.contains_key(identity) {
        let mut pinned = shared.state.lock().unwrap().pinned_sources.clone();
        pinned.extend_from_slice(task_contexts);
        while sessions.len() >= MAX_SESSIONS {
            match eviction_victim(order, identity, &pinned) {
                Some(index) => {
                    if let Some(oldest) = order.remove(index) {
                        sessions.remove(&oldest);
                    }
                }
                None => break,
            }
        }
        let session = VideoSourceSession::open(
            &contribution.media_path,
            contribution.container_stream_index,
            &contribution.binding_kind,
            contribution.format_stream_id,
            shared.forward_window,
            Some(Arc::clone(&shared.cancel_flag)),
        )?;
        sessions.insert(identity.clone(), session);
        order.push_back(identity.clone());
        shared.sessions_opened.fetch_add(1, Ordering::SeqCst);
        shared
            .retained_sessions
            .store(sessions.len(), Ordering::SeqCst);
    } else if let Some(position) = order.iter().position(|key| key == identity) {
        order.remove(position);
        order.push_back(identity.clone());
    }
    Ok(())
}

/// Add the per-session stage delta to the batch totals.
///
/// Called once per decoded layer, so the totals describe the real cost of the
/// frames this executor delivered rather than an average over idle time.
fn accumulate_stage(
    shared: &Shared,
    before: &crate::session::StageNanos,
    after: &crate::session::StageNanos,
) {
    shared
        .stage_decode
        .fetch_add(after.decode.saturating_sub(before.decode), Ordering::SeqCst);
    shared
        .stage_io
        .fetch_add(after.io.saturating_sub(before.io), Ordering::SeqCst);
    shared
        .stage_convert
        .fetch_add(after.convert.saturating_sub(before.convert), Ordering::SeqCst);
    shared
        .stage_pack
        .fetch_add(after.pack.saturating_sub(before.pack), Ordering::SeqCst);
}

fn decode_task(
    shared: &Shared,
    sessions: &mut HashMap<DecodeContextIdentity, VideoSourceSession>,
    order: &mut VecDeque<DecodeContextIdentity>,
    frame_cache: &mut GopFrameCache,
    task: &Task,
    accumulator: &mut Vec<f64>,
) -> Result<(FrameData, bool), DecodeError> {
    // Composition and every layer decode poll the same supersede/close
    // predicate so a large frame cannot monopolise the worker.
    let composition_cancel = || {
        shared.cancel_flag.load(Ordering::SeqCst) || task_should_abort(shared, task)
    };
    let mut compositor_layers: Vec<CompositorLayer> =
        Vec::with_capacity(task.demand.layers.len());
    let mut presentation: Option<Rational> = None;
    let mut all_exact = true;
    // The prepared path (a scrub's first demand) runs on the prewarm lane to
    // keep its completed frame promotable, but it is still an authoritative
    // scrub demand: it may answer with a temporary picture.
    let approximate = task.demand.approximate
        && (task.kind.is_authoritative() || task.must_finish);
    let task_contexts: Vec<_> = task.demand.layers.iter().map(|layer| {
        decode_context_lane(
            layer,
            task.demand.program_time,
            task.kind == TaskKind::Prewarm,
            approximate,
        )
    }).collect();
    for layer in &task.demand.layers {
        let contribution = &layer.contribution;
        if contribution.binding_kind.is_empty() {
            return Err(DecodeError::BindingMissing);
        }
        let identity = decode_context_lane(
            layer,
            task.demand.program_time,
            task.kind == TaskKind::Prewarm,
            approximate,
        );
        // The key names the exact demanded source sample time: the session's
        // selection rule (largest PTS <= target, first frame when the target is
        // before the stream) is a pure function of the file, so an equal demand
        // always selects the same frame and a hit is byte-identical to a miss.
        // A neighbouring frame is never substituted for a different demand.
        let cache_key = GopFrameKey::new(
            layer.source_identity(),
            layer.sample_time,
            task.demand.preview_scale,
        );
        // A leftover interrupt from the previous in-flight decode must not
        // cancel this one: only a cancel that arrives after this point may
        // abort the work, exactly like the decode path below.
        shared.cancel_flag.store(false, Ordering::SeqCst);
        if task_should_abort(shared, task) {
            return Err(DecodeError::Cancelled);
        }
        let cached = frame_cache.lookup(&cache_key);
        // Only the two temporary-picture branches below may mark a layer as
        // not exact; a cache hit and the ordinary decode are the demanded
        // sample by construction.
        let mut layer_exact = true;
        let decode_result = match cached {
            Some(frame) => frame,
            None => {
                // A continuous scrub may answer with the nearest cached source
                // frame of the same physical source and raster tier. The frame
                // keeps its own real PTS; it is reported as not exact so the
                // exact demand after the release always replaces it.
                let borrowed = if approximate {
                    frame_cache.lookup_nearest(
                        &cache_key.source,
                        task.demand.preview_scale,
                        layer.sample_time,
                        approximate_sample_span(),
                    )
                } else {
                    None
                };
                let borrowed = borrowed.filter(|_| !composition_cancel());
                if let Some((frame, sample)) = borrowed {
                    // Exact only when the borrowed sample really is the
                    // demanded one (the exact lookup above already missed, but
                    // a nearby keyframe may still be the exact frame).
                    layer_exact = sample == layer.sample_time;
                    frame
                } else {
                    ensure_session(
                        shared,
                        sessions,
                        order,
                        contribution,
                        &identity,
                        &task_contexts,
                    )?;
                    shared.cancel_flag.store(false, Ordering::SeqCst);
                    // Reset the previous interrupt before a new decode: only a
                    // cancel that arrives after this point may abort it.
                    let session = sessions
                        .get_mut(&identity)
                        .expect("session inserted above");
                    session.set_output_scale(task.demand.preview_scale)?;
                    let stage_before = session.stage_nanos();
                    let seek_before = session.seek_count();
                    if approximate {
                        // One keyframe read: the cheapest picture that still
                        // belongs to this source at roughly this time. It runs
                        // on its own lane so the exact sequential walk of the
                        // same file keeps its cursor.
                        let decoded = session.decode_keyframe_native(layer.sample_time)?;
                        // The keyframe read is only reported as exact when the
                        // keyframe is the demanded sample itself.
                        layer_exact = decoded.presentation == layer.sample_time;
                        let decoded = FrameData {
                            presentation: decoded.presentation,
                            width: decoded.width,
                            height: decoded.height,
                            line_size: decoded.line_size,
                            payload: decoded.payload,
                        };
                        let stage_after = session.stage_nanos();
                        accumulate_stage(&shared, &stage_before, &stage_after);
                        let seeks = session.seek_count().saturating_sub(seek_before);
                        if seeks > 0 {
                            shared
                                .seek_count
                                .fetch_add(seeks as u64, Ordering::SeqCst);
                        }
                        decoded
                    } else {
                        let decoded = session.decode_native(
                            layer.sample_time,
                            task.demand.generation,
                            &mut || composition_cancel(),
                        )?;
                        let decoded = FrameData {
                            presentation: decoded.presentation,
                            width: decoded.width,
                            height: decoded.height,
                            line_size: decoded.line_size,
                            payload: decoded.payload,
                        };
                        let stage_after = session.stage_nanos();
                        accumulate_stage(&shared, &stage_before, &stage_after);
                        let seeks = session.seek_count().saturating_sub(seek_before);
                        if seeks > 0 {
                            shared
                                .seek_count
                                .fetch_add(seeks as u64, Ordering::SeqCst);
                        }
                        if !composition_cancel() {
                            // Only a result that still belongs to a live demand
                            // may enter the cache: a superseded or cancelled
                            // decode must never publish pixels for a demand
                            // nobody asked for.
                            frame_cache.store(cache_key, &decoded);
                        }
                        decoded
                    }
                }
            }
        };
        if !layer_exact {
            all_exact = false;
        }
        if presentation.is_none() {
            presentation = Some(decode_result.presentation);
        }
        // The shared compositor owns the Core display transform, so hand it the
        // raw decoded raster tightly packed (never pre-transformed) to avoid
        // applying mirror/rotation twice.
        let row_bytes = decode_result.width as usize * 3;
        let raster = if decode_result.line_size == row_bytes {
            decode_result.payload
        } else {
            let mut tight = Vec::with_capacity(row_bytes * decode_result.height as usize);
            for row in 0..decode_result.height as usize {
                let start = row * decode_result.line_size;
                tight.extend_from_slice(&decode_result.payload[start..start + row_bytes]);
            }
            tight
        };
        let group = if contribution.transition_group < 0 {
            NO_GROUP
        } else {
            u32::try_from(contribution.transition_group).map_err(|_| {
                canvas_error("Transition group is not representable")
            })?
        };
        // The admitted logical source raster keeps Program geometry independent
        // of which physical file answered the demand (a smaller proxy changes
        // only the sampling raster, never the displayed rectangle).
        let (logical_width, logical_height) = match (
            contribution.source_logical_width_pixels,
            contribution.source_logical_height_pixels,
        ) {
            (None, None) => (None, None),
            (Some(width), Some(height)) if width > 0 && height > 0 => {
                let width = u32::try_from(width).map_err(|_| {
                    canvas_error("Logical source raster width is not representable")
                })?;
                let height = u32::try_from(height).map_err(|_| {
                    canvas_error("Logical source raster height is not representable")
                })?;
                (Some(width), Some(height))
            }
            _ => {
                return Err(canvas_error(
                    "Logical source raster requires a positive width and height",
                ))
            }
        };
        compositor_layers.push(CompositorLayer {
            raster,
            width: decode_result.width,
            height: decode_result.height,
            logical_width,
            logical_height,
            mirrored_horizontally: contribution.mirrored_horizontally,
            display_rotation_degrees_cw: contribution.rotation_degrees_cw,
            source_pixel_aspect: layer.source_pixel_aspect,
            position_x: contribution.position_x,
            position_y: contribution.position_y,
            scale: contribution.scale,
            rotation_degrees_cw: contribution.clip_rotation_degrees_cw,
            clip_mirrored_horizontally: contribution.clip_mirrored_horizontally,
            opacity: contribution.opacity,
            blend_mode: contribution.blend_mode,
            group,
            mix_weight: contribution.mix_weight,
            fade_color: contribution.fade_color,
            effects: contribution.effects.clone(),
            grade: contribution.grade.clone(),
            lut: contribution.lut.clone(),
        });
    }
    let canvas = task.demand.top_contribution();
    let compose_started = Instant::now();
    let payload = compose_canvas_layers_scaled_with_scratch(
        canvas.canvas_width_pixels,
        canvas.canvas_height_pixels,
        canvas.canvas_pixel_aspect,
        task.demand.preview_scale,
        &compositor_layers,
        &composition_cancel,
        accumulator,
    )?;
    shared.stage_compose.fetch_add(
        compose_started.elapsed().as_nanos() as u64,
        Ordering::SeqCst,
    );
    shared.frames_composed.fetch_add(1, Ordering::SeqCst);
    let (output_width, output_height) = canvas_raster_size_scaled(
        canvas.canvas_width_pixels,
        canvas.canvas_height_pixels,
        canvas.canvas_pixel_aspect,
        task.demand.preview_scale,
    )?;
    let line_size = output_width as usize * 3;
    Ok((
        FrameData {
            presentation: presentation.unwrap_or(task.demand.program_time),
            width: output_width,
            height: output_height,
            line_size,
            payload,
        },
        all_exact,
    ))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn contribution(asset: &str, revision: i64) -> Arc<WindowVideoContribution> {
        Arc::new(WindowVideoContribution {
            clip_id: format!("clip-{asset}"),
            asset_id: asset.to_string(),
            stream_id: "video".to_string(),
            media_path: format!("/media/{asset}.mp4"),
            container_stream_index: 0,
            decode_source_kind: "original".to_string(),
            source_logical_width_pixels: None,
            source_logical_height_pixels: None,
            format_stream_id: Some(0),
            binding_kind: "video".to_string(),
            media_revision: revision,
            mirrored_horizontally: false,
            rotation_degrees_cw: 0,
            position_x: Rational::new(0, 1),
            position_y: Rational::new(0, 1),
            scale: Rational::new(1, 1),
            clip_rotation_degrees_cw: Rational::new(0, 1),
            clip_mirrored_horizontally: false,
            opacity: Rational::new(1, 1),
            blend_mode: 0,
            canvas_width_pixels: 100,
            canvas_height_pixels: 40,
            canvas_pixel_aspect: Rational::new(1, 1),
            transition_group: -1,
            mix_weight: Rational::new(1, 1),
            fade_color: None,
            effects: Vec::new(),
            grade: None,
            lut: None,
        })
    }

    fn layer(asset: &str, timeline_num: i64) -> VideoLayerDemand {
        VideoLayerDemand {
            contribution: contribution(asset, 1),
            source_time: Rational::new(timeline_num, 25),
            sample_time: Rational::new(timeline_num, 25),
            source_frame: Some(timeline_num),
            source_pixel_aspect: Rational::new(1, 1),
        }
    }

    fn demand(generation: i64, asset: &str, timeline_num: i64) -> VideoDemand {
        VideoDemand {
            layers: vec![layer(asset, timeline_num)],
            generation,
            timeline_id: "timeline".to_string(),
            program_time: Rational::new(timeline_num, 25),
            preview_scale: Rational::new(1, 1),
            approximate: false,
        }
    }

    fn source(asset: &str, revision: i64, kind: &str) -> SourceIdentity {
        SourceIdentity {
            media_path: format!("/media/{asset}.mp4"),
            container_stream_index: 0,
            format_stream_id: Some(0),
            binding_kind: "video".to_string(),
            source_revision: revision,
            decode_source_kind: kind.to_string(),
        }
    }

    fn cache_key(asset: &str, revision: i64, kind: &str, sample: i64) -> GopFrameKey {
        GopFrameKey::new(
            source(asset, revision, kind),
            Rational::new(sample, 25),
            Rational::new(1, 1),
        )
    }

    #[test]
    fn gop_cache_hit_returns_the_exact_cached_bytes() {
        let mut cache = GopFrameCache::new(1024 * 1024, 4);
        let key = cache_key("a", 1, "original", 0);
        let decoded = frame(7);
        assert!(cache.store(key.clone(), &decoded));
        let hit = cache.lookup(&key).expect("exact identity must hit");
        assert_eq!(hit.payload, decoded.payload);
        assert_eq!(hit.presentation, decoded.presentation);
        assert_eq!(hit.line_size, decoded.line_size);
        let stats = cache.stats();
        assert_eq!(stats.hits, 1);
        assert_eq!(stats.misses, 0);
        assert_eq!(stats.frames, 1);
        assert_eq!(stats.bytes, 3);
    }

    #[test]
    fn gop_cache_is_isolated_by_source_revision_and_decode_kind() {
        let mut cache = GopFrameCache::new(1024 * 1024, 4);
        let original = cache_key("a", 1, "original", 0);
        assert!(cache.store(original.clone(), &frame(1)));
        // A newer media revision is a different picture, never a hit.
        assert!(cache.lookup(&cache_key("a", 2, "original", 0)).is_none());
        // A proxy frame can never answer an original demand (or the reverse).
        assert!(cache.lookup(&cache_key("a", 1, "proxy", 0)).is_none());
        // Another asset is another source.
        assert!(cache.lookup(&cache_key("b", 1, "original", 0)).is_none());
        // The exact original identity still hits.
        assert!(cache.lookup(&original).is_some());
        let stats = cache.stats();
        assert_eq!(stats.misses, 3);
        assert_eq!(stats.hits, 1);
    }

    #[test]
    fn gop_cache_is_isolated_by_sample_time_and_raster_scale() {
        let mut cache = GopFrameCache::new(1024 * 1024, 4);
        let key = cache_key("a", 1, "original", 0);
        assert!(cache.store(key.clone(), &frame(1)));
        assert!(cache.lookup(&cache_key("a", 1, "original", 1)).is_none());
        let other_scale = GopFrameKey::new(
            source("a", 1, "original"),
            Rational::new(0, 1),
            Rational::new(1, 2),
        );
        assert!(cache.lookup(&other_scale).is_none());
        assert!(cache.lookup(&key).is_some());
    }

    #[test]
    fn gop_cache_evicts_the_oldest_frame_to_stay_inside_its_byte_budget() {
        let mut cache = GopFrameCache::new(6, 64);
        let first = cache_key("a", 1, "original", 0);
        let second = cache_key("a", 1, "original", 1);
        let third = cache_key("a", 1, "original", 2);
        assert!(cache.store(first.clone(), &frame(1)));
        assert!(cache.store(second.clone(), &frame(2)));
        assert!(cache.store(third.clone(), &frame(3)));
        let stats = cache.stats();
        assert!(stats.bytes <= 6);
        assert_eq!(stats.frames, 2);
        assert!(stats.evictions >= 1);
        assert!(cache.lookup(&first).is_none());
        assert!(cache.lookup(&third).is_some());
    }

    #[test]
    fn gop_cache_keeps_at_most_the_per_source_frame_limit() {
        let mut cache = GopFrameCache::new(1024 * 1024, 2);
        let keys: Vec<GopFrameKey> = (0..4)
            .map(|index| cache_key("a", 1, "original", index))
            .collect();
        for (index, key) in keys.iter().enumerate() {
            assert!(cache.store(key.clone(), &frame(index as u8)));
        }
        let stats = cache.stats();
        assert_eq!(stats.frames, 2);
        assert!(cache.lookup(&keys[0]).is_none());
        assert!(cache.lookup(&keys[3]).is_some());
        // Another source still gets its own per-source allowance.
        let other = cache_key("b", 1, "original", 0);
        assert!(cache.store(other.clone(), &frame(9)));
        assert_eq!(cache.stats().frames, 3);
    }

    #[test]
    fn gop_cache_refuses_a_single_frame_larger_than_its_budget() {
        let mut cache = GopFrameCache::new(2, 8);
        let key = cache_key("a", 1, "original", 0);
        assert!(!cache.store(key.clone(), &frame(1)));
        let stats = cache.stats();
        assert_eq!(stats.refused, 1);
        assert_eq!(stats.frames, 0);
        assert_eq!(stats.bytes, 0);
    }

    #[test]
    fn gop_cache_discard_source_drops_only_that_source() {
        let mut cache = GopFrameCache::new(1024 * 1024, 8);
        let proxy = cache_key("a", 1, "proxy", 0);
        let original = cache_key("a", 1, "original", 0);
        assert!(cache.store(proxy.clone(), &frame(1)));
        assert!(cache.store(original.clone(), &frame(2)));
        cache.discard_source(&source("a", 1, "proxy"));
        assert!(cache.lookup(&proxy).is_none());
        assert!(cache.lookup(&original).is_some());
        cache.clear();
        assert_eq!(cache.stats().frames, 0);
        assert_eq!(cache.stats().bytes, 0);
    }

    #[test]
    fn gop_cache_revision_change_is_a_new_session_identity() {
        // Session reuse and cache identity must both move with the revision.
        let before = demand(1, "a", 0);
        let mut after = demand(1, "a", 0);
        after.layers = vec![VideoLayerDemand {
            contribution: contribution("a", 2),
            source_time: Rational::new(0, 1),
            sample_time: Rational::new(0, 1),
            source_frame: Some(0),
            source_pixel_aspect: Rational::new(1, 1),
        }];
        assert_ne!(
            before.top_layer().source_identity(),
            after.top_layer().source_identity()
        );
    }

    #[test]
    fn gop_cache_proxy_and_original_have_distinct_source_identities() {
        let mut proxy = contribution("a", 1);
        Arc::get_mut(&mut proxy)
            .expect("sole owner")
            .decode_source_kind = "proxy".to_string();
        let mut contribution_value = (*proxy).clone();
        contribution_value.decode_source_kind = "proxy".to_string();
        assert_eq!(contribution_value.decode_source_kind, "proxy");
        assert_ne!(
            contribution_value.source_identity(),
            contribution("a", 1).source_identity()
        );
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
    fn nearest_cached_frame_stays_inside_one_source_and_one_tier() {
        let mut cache = GopFrameCache::new(DEFAULT_GOP_FRAME_CACHE_BYTES, 8);
        let target = Rational::new(10, 25);
        for sample in [8, 9, 12] {
            let key = cache_key("a", 1, "proxy", sample);
            assert!(cache.store(key, &frame(sample as u8)));
        }
        let hit = cache
            .lookup_nearest(
                &source("a", 1, "proxy"),
                Rational::new(1, 1),
                target.clone(),
                approximate_sample_span(),
            )
            .expect("a nearby frame of the same source and tier");
        assert_eq!(hit.1, Rational::new(9, 25));
        assert_eq!(hit.0.payload, vec![9, 9, 9]);
        // Another revision, decode source or raster tier never qualifies.
        assert!(cache
            .lookup_nearest(
                &source("a", 2, "proxy"),
                Rational::new(1, 1),
                target.clone(),
                approximate_sample_span(),
            )
            .is_none());
        assert!(cache
            .lookup_nearest(
                &source("a", 1, "original"),
                Rational::new(1, 1),
                target.clone(),
                approximate_sample_span(),
            )
            .is_none());
        assert!(cache
            .lookup_nearest(
                &source("a", 1, "proxy"),
                Rational::new(1, 2),
                target.clone(),
                approximate_sample_span(),
            )
            .is_none());
        // Outside the span nothing may be borrowed either.
        assert!(cache
            .lookup_nearest(
                &source("a", 1, "proxy"),
                Rational::new(1, 1),
                Rational::new(10, 1),
                approximate_sample_span(),
            )
            .is_none());
    }

    #[test]
    fn an_approximate_demand_borrows_a_nearby_frame_and_reports_not_exact() {
        let shared = shared_state();
        let path = std::path::Path::new(env!("CARGO_MANIFEST_DIR"))
            .join("../../tests/fixtures/media/preview_25fps.mp4");
        let mut video = (*contribution("a", 1)).clone();
        video.media_path = path.to_str().unwrap().to_string();
        video.format_stream_id = None;
        let video = Arc::new(video);
        let mut sessions = HashMap::new();
        let mut order = VecDeque::new();
        let mut scratch = Vec::new();
        let mut cache = GopFrameCache::new(DEFAULT_GOP_FRAME_CACHE_BYTES, 8);

        // Decode one exact source frame and cache it under its own key.
        let mut exact = demand(1, "a", 5);
        exact.layers[0].contribution = Arc::clone(&video);
        let task = {
            let mut state = shared.state.lock().unwrap();
            state.submit(exact.clone(), 1);
            state.authoritative.take().unwrap()
        };
        let (decoded, exact_flag) = decode_task(
            &shared, &mut sessions, &mut order, &mut cache, &task, &mut scratch,
        )
        .expect("exact frame");
        assert!(exact_flag);
        let key = GopFrameKey::new(
            exact.layers[0].source_identity(),
            exact.layers[0].sample_time.clone(),
            exact.preview_scale.clone(),
        );
        assert!(cache.store(key, &decoded));

        // A scrub demand two frames later borrows it instead of decoding and
        // reports the frame as not exact, keeping its own Program time.
        let mut scrub = demand(2, "a", 7);
        scrub.layers[0].contribution = Arc::clone(&video);
        scrub.approximate = true;
        let task = {
            let mut state = shared.state.lock().unwrap();
            state.submit(scrub.clone(), 2);
            state.authoritative.take().unwrap()
        };
        let (borrowed, borrowed_exact) = decode_task(
            &shared, &mut sessions, &mut order, &mut cache, &task, &mut scratch,
        )
        .expect("temporary scrub picture");
        assert!(!borrowed_exact);
        assert_eq!(borrowed.presentation, exact.layers[0].sample_time);
        assert_eq!(borrowed.payload, decoded.payload);
        assert_eq!(task.demand.program_time, Rational::new(7, 25));

        // An exact demand for the same Program time never reports inexact.
        let mut strict = demand(3, "a", 7);
        strict.layers[0].contribution = Arc::clone(&video);
        let task = {
            let mut state = shared.state.lock().unwrap();
            state.submit(strict, 3);
            state.authoritative.take().unwrap()
        };
        let (_, strict_exact) = decode_task(
            &shared, &mut sessions, &mut order, &mut cache, &task, &mut scratch,
        )
        .expect("exact frame at the same time");
        assert!(strict_exact);
    }

    #[test]
    fn cursor_identity_shares_equal_offsets_but_isolates_prewarm() {
        let first = layer("a", 0);
        let mut second = layer("a", 1);
        let mut parameters = (*second.contribution).clone();
        parameters.clip_id = "other-clip".into();
        parameters.opacity = Rational::new(1, 2);
        second.contribution = Arc::new(parameters);
        assert_eq!(
            decode_context(&first, Rational::new(0, 1), false),
            decode_context(&second, Rational::new(1, 25), false),
        );
        assert_ne!(
            decode_context(&first, Rational::new(0, 1), false),
            decode_context(&first, Rational::new(0, 1), true),
        );
        assert_ne!(
            decode_context(&first, Rational::new(0, 1), false),
            decode_context(&second, Rational::new(0, 1), false),
        );
    }

    #[test]
    fn overlapping_source_offsets_decode_forward_without_seek_thrashing() {
        let shared = shared_state();
        let path = std::path::Path::new(env!("CARGO_MANIFEST_DIR"))
            .join("../../tests/fixtures/media/preview_25fps.mp4");
        let mut video = (*contribution("a", 1)).clone();
        video.media_path = path.to_str().unwrap().to_string();
        video.format_stream_id = None;
        let video = Arc::new(video);
        let mut sessions = HashMap::new();
        let mut order = VecDeque::new();
        let mut scratch = Vec::new();
        let mut baseline = VideoSourceSession::open(
            &video.media_path, 0, "video", None, Rational::new(1, 1), None,
        ).unwrap();
        for index in 0..8 {
            let mut current = demand(1, "a", index);
            for offset in [0, 30] {
                let mut sample = layer("a", index + offset);
                sample.contribution = Arc::clone(&video);
                if offset == 0 {
                    current.layers.clear();
                }
                current.layers.push(sample);
            }
            let task = {
                let mut state = shared.state.lock().unwrap();
                state.submit(current, index);
                state.authoritative.take().unwrap()
            };
            let mut cache = GopFrameCache::new(DEFAULT_GOP_FRAME_CACHE_BYTES, 8);
            let (output, exact) = decode_task(
                &shared, &mut sessions, &mut order, &mut cache, &task, &mut scratch,
            ).expect("multi-layer frame");
            assert!(exact);
            assert_eq!(output.payload.len(), 100 * 40 * 3);
            assert_eq!(sessions.len(), 2);
            for sample in &task.demand.layers {
                let key = decode_context(sample, task.demand.program_time, false);
                let session = sessions.get_mut(&key).unwrap();
                let actual = session.decode_native(sample.sample_time, 1, &mut || false)
                    .unwrap();
                let expected = baseline.decode_native(sample.sample_time, 1, &mut || false)
                    .unwrap();
                assert_eq!(actual.presentation, sample.sample_time);
                assert_eq!(actual.presentation, expected.presentation);
                assert_eq!(actual.payload, expected.payload);
                assert_eq!(session.seek_count(), 1, "only the initial seek");
                assert!(session.decoded_frame_count() <= index + 32);
            }
        }
        assert_eq!(shared.sessions_opened.load(Ordering::SeqCst), 2);
        assert_eq!(baseline.seek_count(), 16, "shared cursor seeks for every layer");
        assert_eq!(sessions.values().map(|s| s.seek_count()).sum::<i64>(), 2);
        // Future composition must not advance either of the live cursors.
        let mut future = demand(1, "a", 12);
        future.layers = [12, 42].into_iter().map(|index| {
            let mut sample = layer("a", index);
            sample.contribution = Arc::clone(&video);
            sample
        }).collect();
        let warm = {
            let mut state = shared.state.lock().unwrap();
            state.set_prewarm(Some(future));
            state.prewarm.take().unwrap()
        };
        let mut cache = GopFrameCache::new(DEFAULT_GOP_FRAME_CACHE_BYTES, 8);
        decode_task(&shared, &mut sessions, &mut order, &mut cache, &warm, &mut scratch)
            .unwrap();
        assert_eq!(sessions.len(), 4, "two live and two isolated warm cursors");
        let mut current = demand(1, "a", 8);
        current.layers = [8, 38].into_iter().map(|index| {
            let mut sample = layer("a", index);
            sample.contribution = Arc::clone(&video);
            sample
        }).collect();
        let next = {
            let mut state = shared.state.lock().unwrap();
            state.submit(current, 8);
            state.authoritative.take().unwrap()
        };
        decode_task(&shared, &mut sessions, &mut order, &mut cache, &next, &mut scratch)
            .unwrap();
        let keep: Vec<_> = next.demand.layers.iter().map(|sample| {
            decode_context(sample, next.demand.program_time, false)
        }).collect();
        for key in &keep {
            assert_eq!(sessions.get(key).unwrap().seek_count(), 1);
        }
        shared.state.lock().unwrap().set_prewarm(None);
        prune_sessions(&shared, &mut sessions, &mut order, &keep);
        assert_eq!(sessions.len(), 2, "cleared prewarm contexts are reclaimed");
        prune_sessions(&shared, &mut sessions, &mut order, &[]);
        assert!(sessions.is_empty());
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
        state.prefetch(vec![demand(1, "a", 1)], 1);
        state.set_prewarm(Some(demand(1, "b", 50)));
        assert!(!state.lookahead.is_empty());
        assert!(state.prewarm.is_some());
        state.submit(demand(1, "a", 0), 2);
        assert!(state.lookahead.is_empty());
        assert!(state.prewarm.is_some());
        assert_eq!(state.latest_serial, 2);
    }

    #[test]
    fn lookahead_window_is_ordered_bounded_and_deduplicated() {
        let mut state = State::new();
        state.submit(demand(1, "a", 0), 1);
        let window: Vec<VideoDemand> = (1..=(MAX_LOOKAHEAD_FRAMES as i64 + 3))
            .map(|offset| demand(1, "a", offset))
            .collect();
        state.prefetch(window.clone(), 1);
        assert_eq!(state.lookahead.len(), MAX_LOOKAHEAD_FRAMES);
        assert_eq!(state.lookahead_demands.len(), MAX_LOOKAHEAD_FRAMES);
        // Nearest first: the Program order is preserved, not re-sorted.
        assert_eq!(state.lookahead.front().unwrap().demand.program_time,
                   window[0].program_time);
        // A duplicate in the window is not queued twice.
        state.prefetch(
            vec![window[0].clone(), window[0].clone(), window[1].clone()],
            1,
        );
        assert_eq!(state.lookahead.len(), 2);
        assert_eq!(state.lookahead_demands.len(), 2);
        // An empty window clears both the queue and the promotable demands.
        state.prefetch(Vec::new(), 1);
        assert!(state.lookahead.is_empty());
        assert!(state.lookahead_demands.is_empty());
    }

    #[test]
    fn prefetch_requires_the_live_serial() {
        let mut state = State::new();
        state.submit(demand(1, "a", 0), 1);
        state.prefetch(vec![demand(1, "a", 1)], 0);
        assert!(state.lookahead.is_empty());
        state.prefetch(vec![demand(1, "a", 1)], 1);
        assert!(!state.lookahead.is_empty());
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
        state.prefetch(vec![demand(3, "a", 1)], 1);
        state.set_prewarm(Some(demand(3, "b", 50)));
        state.store_speculative(demand(3, "a", 1), frame(1));
        state.store_speculative(demand(3, "b", 50), frame(2));
        state.cancel(3);
        assert!(state.lookahead.is_empty());
        assert!(state.prewarm.is_none());
        assert!(state.slots.is_empty());
        assert_eq!(state.cancel_below, 3);
    }

    #[test]
    fn close_clears_all_pending_work() {
        let mut state = State::new();
        state.submit(demand(1, "a", 0), 1);
        state.prefetch(vec![demand(1, "a", 1)], 1);
        state.set_prewarm(Some(demand(1, "b", 50)));
        state.store_speculative(demand(1, "a", 1), frame(1));
        state.push(Delivery::Finished {
            serial: 1,
            cancelled: false,
        });
        state.close();
        assert!(state.closed);
        assert!(state.authoritative.is_none());
        assert!(state.lookahead.is_empty());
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
    fn a_full_queue_drops_a_frame_before_a_terminal_delivery() {
        let mut state = State::new();
        state.push(Delivery::Finished {
            serial: 1,
            cancelled: false,
        });
        for serial in 2..(MAX_DELIVERIES as i64 + 1) {
            state.push(Delivery::Frame {
                serial,
                promoted: false,
                exact: true,
                presentation: Rational::new(0, 1),
                width: 2,
                height: 2,
                line_size: 6,
                payload: vec![0; 12],
            });
        }
        state.push(Delivery::Finished {
            serial: MAX_DELIVERIES as i64 + 1,
            cancelled: false,
        });

        assert_eq!(state.deliveries.len(), MAX_DELIVERIES);
        // The end of serial 1 survives; the oldest superseded frame is the
        // delivery that is dropped.
        match state.deliveries.front().unwrap() {
            Delivery::Finished { serial, .. } => assert_eq!(*serial, 1),
            other => panic!("unexpected delivery: {other:?}"),
        }
        assert!(
            !state.deliveries.iter().any(|queued| matches!(
                queued,
                Delivery::Frame { serial, .. } if *serial == 2
            )),
            "the oldest frame must be the evicted delivery"
        );
    }

    #[test]
    fn a_full_terminal_queue_keeps_the_newest_serial_end() {
        // A superseded serial can never be displayed again, so an all-terminal
        // queue may drop an old end; the newest serial's end must survive or the
        // Qt bridge would never observe the demand the user is watching end.
        let mut state = State::new();
        for serial in 0..(MAX_DELIVERIES as i64 + 3) {
            state.push(Delivery::Finished {
                serial,
                cancelled: true,
            });
        }

        assert_eq!(state.deliveries.len(), MAX_DELIVERIES);
        match state.deliveries.back().unwrap() {
            Delivery::Finished { serial, .. } => {
                assert_eq!(*serial, MAX_DELIVERIES as i64 + 2)
            }
            other => panic!("unexpected delivery: {other:?}"),
        }
        match state.deliveries.front().unwrap() {
            Delivery::Finished { serial, .. } => assert_eq!(*serial, 3),
            other => panic!("unexpected delivery: {other:?}"),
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
    fn a_temporary_scrub_slot_is_promoted_as_not_exact() {
        let mut state = State::new();
        let mut scrub = demand(1, "a", 1);
        scrub.approximate = true;
        let mut other = demand(1, "a", 1);
        other.approximate = true;
        state.insert_slot(other.clone(), frame(3), TaskKind::Lookahead, false);
        // Promotion finds the frame, but the delivery must say it is not exact.
        let delivery = state
            .submit_ready(other.clone(), 1)
            .expect("prepared temporary picture");
        match delivery {
            Delivery::Frame { exact, .. } => assert!(!exact),
            _ => panic!("expected a frame delivery"),
        }
        assert!(state.slots.is_empty());
    }

    #[test]
    fn promotion_takes_only_an_exact_match() {
        let mut state = State::new();
        state.store_speculative(demand(1, "a", 1), frame(9));
        assert!(state.take_promotable(&demand(1, "a", 2)).is_none());
        assert_eq!(state.slots.len(), 1);
        let (promoted, exact) = state.take_promotable(&demand(1, "a", 1)).expect("promote");
        assert!(exact);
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

        let mut diff_rev = demand(1, "a", 1);
        diff_rev.layers[0].contribution = contribution("a", 2);
        assert!(state.take_promotable(&diff_rev).is_none());

        let (promoted, exact) = state.take_promotable(&target).expect("promoted");
        assert!(exact);
        assert_eq!(promoted.payload, vec![42, 42, 42]);
        assert!(state.slots.is_empty());
    }

    #[test]
    fn promotion_rejects_changed_canvas_or_source_pixel_aspect() {
        let mut state = State::new();
        let target = demand(1, "a", 1);
        state.store_speculative(target.clone(), frame(7));

        let mut changed_canvas = demand(1, "a", 1);
        let mut contribution = (*contribution("a", 1)).clone();
        contribution.canvas_width_pixels = 200;
        changed_canvas.layers[0].contribution = Arc::new(contribution);
        assert!(state.take_promotable(&changed_canvas).is_none());

        let mut changed_par = demand(1, "a", 1);
        changed_par.layers[0].source_pixel_aspect = Rational::new(2, 1);
        assert!(state.take_promotable(&changed_par).is_none());

        let (promoted, exact) = state.take_promotable(&target).expect("promoted");
        assert!(exact);
        assert_eq!(promoted.payload, vec![7, 7, 7]);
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
        other_clip_demand.layers[0].contribution = Arc::new(second_clip);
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
        assert!(state.slots.len() <= MAX_SPECULATIVE_SLOTS);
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
        state.prefetch(vec![demand(1, "a", 2)], 1);
        assert!(state.slots.is_empty());
        // A repeated identical lookahead keeps the completed slot.
        state.store_speculative(demand(1, "a", 2), frame(2));
        state.prefetch(vec![demand(1, "a", 2)], 1);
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
        state.prefetch(vec![demand(1, "a", 1)], 1);
        assert_eq!(state.slots.len(), 1);
        let (promoted, exact) = state.take_promotable(&demand(1, "b", 50)).expect("promote");
        assert!(exact);
        assert_eq!(promoted.payload, vec![9, 9, 9]);
        assert_eq!(state.promoted_prewarms, 1);
    }

    #[test]
    fn lookahead_promotion_does_not_count_as_a_cut_prewarm() {
        let mut state = State::new();
        state.submit(demand(1, "a", 0), 1);
        state.prefetch(vec![demand(1, "a", 1)], 1);
        let task = state.lookahead.pop_front().expect("lookahead");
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
        state.store_speculative_if_current(&task, frame(9), true);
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
        state.store_speculative_if_current(&task, frame(9), true);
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
        state.store_speculative_if_current(&task, frame(9), true);
        assert!(state.slots.is_empty());

        let mut state = State::new();
        state.submit(demand(1, "a", 0), 1);
        state.set_prewarm(Some(demand(1, "b", 50)));
        let task = state.prewarm.take().expect("prewarm");
        state.close();
        state.store_speculative_if_current(&task, frame(9), true);
        assert!(state.slots.is_empty());
    }

    #[test]
    fn current_prewarm_result_enters_the_slot_and_promotes() {
        let mut state = State::new();
        state.submit(demand(1, "a", 0), 1);
        state.set_prewarm(Some(demand(1, "b", 50)));
        let task = state.prewarm.take().expect("prewarm");
        state.store_speculative_if_current(&task, frame(7), true);
        assert_eq!(state.slots.len(), 1);
        let (promoted, exact) = state.take_promotable(&demand(1, "b", 50)).expect("promote");
        assert!(exact);
        assert_eq!(promoted.payload, vec![7, 7, 7]);
        assert_eq!(state.promoted_prewarms, 1);
    }

    #[test]
    fn replaced_lookahead_result_never_enters_the_slot() {
        let mut state = State::new();
        state.submit(demand(1, "a", 0), 1);
        state.prefetch(vec![demand(1, "a", 1)], 1);
        let task = state.lookahead.pop_front().expect("lookahead");
        // A newer authoritative serial invalidates the in-flight lookahead.
        state.submit(demand(1, "a", 2), 2);
        state.store_speculative_if_current(&task, frame(9), true);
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
            stage_decode: AtomicU64::new(0),
            stage_io: AtomicU64::new(0),
            stage_convert: AtomicU64::new(0),
            stage_pack: AtomicU64::new(0),
            stage_compose: AtomicU64::new(0),
            frames_composed: AtomicUsize::new(0),
            cache_hits: AtomicU64::new(0),
            cache_misses: AtomicU64::new(0),
            cache_evictions: AtomicU64::new(0),
            cache_refused: AtomicU64::new(0),
            cache_bytes: AtomicUsize::new(0),
            cache_frames: AtomicUsize::new(0),
            seek_count: AtomicU64::new(0),
        }
    }

    fn task(serial: i64, kind: TaskKind) -> Task {
        Task {
            demand: demand(1, "a", serial),
            serial,
            token: 0,
            kind,
            must_finish: false,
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
            must_finish: false,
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
            must_finish: false,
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
    fn next_work_prefers_authoritative_then_prewarm_then_lookahead() {
        let shared = shared_state();
        {
            let mut state = shared.state.lock().unwrap();
            state.submit(demand(1, "a", 0), 1);
            state.prefetch(vec![demand(1, "a", 1)], 1);
            state.set_prewarm(Some(demand(1, "b", 50)));
        }
        assert!(matches!(
            next_work(&shared).unwrap(),
            Work::Authoritative { .. }
        ));
        assert!(matches!(
            next_work(&shared).unwrap(),
            Work::Speculative(task) if task.kind == TaskKind::Prewarm
        ));
        assert!(matches!(
            next_work(&shared).unwrap(),
            Work::Speculative(task) if task.kind == TaskKind::Lookahead
        ));
    }

    #[test]
    fn entering_prewarm_is_not_yielded_by_steady_authority() {
        let shared = shared_state();
        let task = {
            let mut state = shared.state.lock().unwrap();
            state.submit(demand(1, "a", 0), 1);
            let mut entering = demand(1, "a", 1);
            entering.layers.push(layer("b", 1));
            state.set_prewarm(Some(entering));
            state.prewarm.take().expect("prewarm")
        };
        shared.state.lock().unwrap().submit(demand(1, "a", 1), 2);

        assert_eq!(speculative_stop(&shared, &task), None);
    }

    #[test]
    fn submit_preserves_a_matching_slot_through_prewarm_clear() {
        let mut state = State::new();
        state.submit(demand(1, "a", 0), 1);
        state.set_prewarm(Some(demand(1, "b", 50)));
        let task = state.prewarm.take().expect("prewarm");
        state.store_speculative_if_current(&task, frame(7), true);
        assert_eq!(state.slots.len(), 1);

        // The matching V2 authoritative demand arrives, then the old cut
        // target is cleared before the worker processes the authoritative.
        state.submit(demand(1, "b", 50), 2);
        state.set_prewarm(None);

        // The frame is now owned by the pending authoritative demand and must
        // still promote.
        assert_eq!(state.slots.len(), 1);
        let (promoted, exact) = state.take_promotable(&demand(1, "b", 50)).expect("promote");
        assert!(exact);
        assert_eq!(promoted.payload, vec![7, 7, 7]);
        assert_eq!(state.promoted_prewarms, 1);
    }

    #[test]
    fn ready_overlay_exit_is_promoted_in_submit_and_not_delivered_twice() {
        let shared = shared_state();
        let mut before = demand(1, "a", 0);
        before.layers.push(layer("b", 0));
        let after = demand(1, "a", 1);
        {
            let mut state = shared.state.lock().unwrap();
            state.submit(before, 1);
            state.set_prewarm(Some(after.clone()));
            state.store_speculative(after.clone(), frame(23));
            let ready = state.submit_ready(after, 2).expect("inline frame");
            assert!(matches!(ready, Delivery::Frame {
                serial: 2, promoted: true, ref payload, ..
            } if payload == &[23, 23, 23]));
            state.set_prewarm(None);
            assert!(state.slots.is_empty());
            assert_eq!(state.promoted_prewarms, 1);
        }
        assert!(matches!(next_work(&shared), Some(Work::InlinePromoted(task))
            if task.serial == 2));
        let state = shared.state.lock().unwrap();
        assert!(state.authoritative.is_none());
        assert!(state.inline_promotion.is_none());
    }

    #[test]
    fn inline_promotion_requires_the_complete_exact_demand() {
        let target = demand(1, "a", 1);
        let mut state = State::new();
        state.submit(demand(1, "a", 0), 1);
        state.set_prewarm(Some(target.clone()));
        state.store_speculative(target.clone(), frame(7));
        let mut wrong_stack = target.clone();
        wrong_stack.layers.push(layer("b", 1));
        assert!(state.submit_ready(wrong_stack, 2).is_none());
        let mut wrong_sample = target.clone();
        wrong_sample.layers[0].sample_time = Rational::new(2, 25);
        assert!(state.submit_ready(wrong_sample, 3).is_none());
        let mut wrong_revision = target.clone();
        wrong_revision.layers[0].contribution = contribution("a", 2);
        assert!(state.submit_ready(wrong_revision, 4).is_none());
        assert_eq!(state.slots.len(), 1);
        assert!(state.submit_ready(target, 5).is_some());
    }

    #[test]
    fn cancelled_or_closed_preparation_cannot_deliver_inline() {
        for close in [false, true] {
            let mut state = State::new();
            let target = demand(1, "a", 1);
            state.submit(demand(1, "a", 0), 1);
            state.set_prewarm(Some(target.clone()));
            state.store_speculative(target.clone(), frame(7));
            if close {
                state.close();
            } else {
                state.cancel(1);
            }
            assert!(state.submit_ready(target, 2).is_none());
            assert!(state.inline_promotion.is_none());
            assert_eq!(state.promoted_prewarms, 0);
        }
    }

    #[test]
    fn replacing_inline_authority_keeps_only_the_newest_work() {
        let shared = shared_state();
        {
            let mut state = shared.state.lock().unwrap();
            let target = demand(1, "a", 1);
            state.submit(demand(1, "a", 0), 1);
            state.set_prewarm(Some(target.clone()));
            state.store_speculative(target.clone(), frame(7));
            assert!(state.submit_ready(target, 2).is_some());
            state.submit(demand(1, "b", 2), 3);
        }
        assert!(matches!(next_work(&shared), Some(Work::Authoritative {
            task, promoted: None,
        }) if task.serial == 3));
    }

    #[test]
    fn next_work_promotes_the_matching_slot_atomically_with_the_authoritative() {
        let shared = shared_state();
        {
            let mut state = shared.state.lock().unwrap();
            state.submit(demand(1, "a", 0), 1);
            state.set_prewarm(Some(demand(1, "b", 50)));
            let task = state.prewarm.take().expect("prewarm");
            state.store_speculative_if_current(&task, frame(7), true);
            state.submit(demand(1, "b", 50), 2);
            state.set_prewarm(None);
        }
        match next_work(&shared).unwrap() {
            Work::Authoritative { task, promoted } => {
                assert_eq!(task.serial, 2);
                let (frame, exact) = promoted.expect("promoted");
                assert!(exact);
                assert_eq!(frame.payload, vec![7, 7, 7]);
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
        state.store_speculative_if_current(&task, frame(7), true);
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
        state.store_speculative_if_current(&task, frame(7), true);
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
        state.store_speculative_if_current(&task, frame(7), true);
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
        assert_eq!(eviction_victim(&order, &c, &[a.clone()]), Some(1));
        // With only pinned sources left there is no eviction victim.
        let mut only_pinned: VecDeque<SourceIdentity> = VecDeque::new();
        only_pinned.push_back(a.clone());
        assert_eq!(eviction_victim(&only_pinned, &c, &[a.clone()]), None);
        // Below budget there is nothing to evict.
        let empty: VecDeque<SourceIdentity> = VecDeque::new();
        assert_eq!(eviction_victim(&empty, &c, &[a.clone()]), None);
        assert_eq!(MAX_SESSIONS, 2);
    }

    #[test]
    fn eviction_never_evicts_another_pinned_layer_of_the_frame() {
        let a = contribution("a", 1).source_identity();
        let b = contribution("b", 1).source_identity();
        let c = contribution("c", 1).source_identity();
        let mut order: VecDeque<SourceIdentity> = VecDeque::new();
        order.push_back(a.clone());
        order.push_back(b.clone());
        // Both a and b belong to the current multi-layer frame; only c (a
        // prewarm source) may be evicted.
        assert_eq!(eviction_victim(&order, &c, &[a.clone(), b.clone()]), None);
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
        let out = finalize_frame(frame, false, 0, &never_cancel).expect("identity");
        assert_eq!((out.width, out.height, out.line_size), (3, 2, 9));
        assert_eq!(pixel(&out, 0, 0), 0);
        assert_eq!(pixel(&out, 2, 1), 5);
    }

    #[test]
    fn horizontal_mirror_reverses_each_row() {
        let out = finalize_frame(rgb_frame(3, 2, 0), true, 0, &never_cancel).expect("mirror");
        assert_eq!((out.width, out.height), (3, 2));
        assert_eq!(pixel(&out, 0, 0), 2);
        assert_eq!(pixel(&out, 1, 0), 1);
        assert_eq!(pixel(&out, 2, 0), 0);
        assert_eq!(pixel(&out, 0, 1), 5);
        assert_eq!(pixel(&out, 2, 1), 3);
    }

    #[test]
    fn rotation_90_swaps_dimensions_and_maps_clockwise() {
        let out = finalize_frame(rgb_frame(3, 2, 0), false, 90, &never_cancel).expect("rotate 90");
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
        let out180 = finalize_frame(rgb_frame(3, 2, 0), false, 180, &never_cancel).expect("rotate 180");
        assert_eq!((out180.width, out180.height), (3, 2));
        assert_eq!(pixel(&out180, 0, 0), 5);
        assert_eq!(pixel(&out180, 2, 1), 0);

        let out270 = finalize_frame(rgb_frame(3, 2, 0), false, 270, &never_cancel).expect("rotate 270");
        assert_eq!((out270.width, out270.height, out270.line_size), (2, 3, 6));
        assert_eq!(pixel(&out270, 0, 0), 2);
        assert_eq!(pixel(&out270, 1, 0), 5);
        assert_eq!(pixel(&out270, 0, 2), 0);
        assert_eq!(pixel(&out270, 1, 2), 3);
    }

    #[test]
    fn finalize_frame_strips_decoder_stride_padding() {
        let out = finalize_frame(rgb_frame(3, 2, 5), true, 0, &never_cancel).expect("padded mirror");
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
            finalize_frame(broken, true, 0, &never_cancel),
            Err(DecodeError::ImageConversionFailed { .. })
        ));
        let unsupported = finalize_frame(rgb_frame(3, 2, 0), false, 45, &never_cancel);
        assert!(matches!(
            unsupported,
            Err(DecodeError::ImageConversionFailed { .. })
        ));
    }

    fn one() -> Rational {
        Rational::new(1, 1)
    }

    #[test]
    fn canvas_layout_is_identity_for_matching_square_raster() {
        let layout = canvas_layout(4, 4, 0, one(), 4, 4, one()).expect("layout");
        assert_eq!(layout.canvas_width, 4);
        assert_eq!(layout.canvas_height, 4);
        assert_eq!(layout.content_width, 4);
        assert_eq!(layout.content_height, 4);
        assert_eq!(layout.offset_x, 0);
        assert_eq!(layout.offset_y, 0);
    }

    #[test]
    fn canvas_layout_letterboxes_a_wide_source() {
        let layout = canvas_layout(4, 2, 0, one(), 4, 4, one()).expect("layout");
        assert_eq!(layout.content_width, 4);
        assert_eq!(layout.content_height, 2);
        assert_eq!(layout.offset_x, 0);
        assert_eq!(layout.offset_y, 1);
    }

    #[test]
    fn canvas_layout_pillarboxes_a_tall_source() {
        let layout = canvas_layout(2, 4, 0, one(), 4, 4, one()).expect("layout");
        assert_eq!(layout.content_width, 2);
        assert_eq!(layout.content_height, 4);
        assert_eq!(layout.offset_x, 1);
        assert_eq!(layout.offset_y, 0);
    }

    #[test]
    fn canvas_layout_applies_non_square_source_pixel_aspect() {
        // A 4x4 raster with 2:1 pixels has an 8x4 display extent and fills an
        // 8x4 square-pixel canvas without any letterbox.
        let layout = canvas_layout(4, 4, 0, Rational::new(2, 1), 8, 4, one()).expect("layout");
        assert_eq!((layout.canvas_width, layout.canvas_height), (8, 4));
        assert_eq!((layout.content_width, layout.content_height), (8, 4));
        assert_eq!((layout.offset_x, layout.offset_y), (0, 0));
    }

    #[test]
    fn canvas_layout_moves_source_par_to_height_after_quarter_turn() {
        // Rotation 90/270 is already applied when the frame reaches the
        // composition, so the raster is the swapped 2x4 and the horizontal
        // pixel aspect becomes a display-height factor: 2 x (4 * 2) = 2 x 8.
        let layout = canvas_layout(2, 4, 90, Rational::new(2, 1), 2, 8, one()).expect("layout");
        assert_eq!(layout.content_width, 2);
        assert_eq!(layout.content_height, 8);
        assert_eq!((layout.offset_x, layout.offset_y), (0, 0));
    }

    #[test]
    fn canvas_layout_applies_non_square_canvas_pixel_aspect() {
        let layout = canvas_layout(4, 4, 0, one(), 4, 4, Rational::new(2, 1)).expect("layout");
        assert_eq!((layout.canvas_width, layout.canvas_height), (8, 4));
        assert_eq!((layout.content_width, layout.content_height), (4, 4));
        assert_eq!((layout.offset_x, layout.offset_y), (2, 0));
    }

    #[test]
    fn canvas_layout_rejects_degenerate_geometry() {
        assert!(matches!(
            canvas_layout(4, 4, 0, one(), 0, 4, one()),
            Err(DecodeError::ImageConversionFailed { .. })
        ));
        assert!(matches!(
            canvas_layout(4, 4, 0, Rational::new(-1, 1), 4, 4, one()),
            Err(DecodeError::ImageConversionFailed { .. })
        ));
    }

    #[test]
    fn canvas_layout_handles_every_rotation_orientation() {
        // Post-rotation raster for an original 4x2 source is 4x2 at 0/180 and
        // 2x4 at 90/270; a square-par source keeps its display extent.
        let at_0 = canvas_layout(4, 2, 0, one(), 8, 8, one()).expect("0");
        let at_180 = canvas_layout(4, 2, 180, one(), 8, 8, one()).expect("180");
        let at_90 = canvas_layout(2, 4, 90, one(), 8, 8, one()).expect("90");
        let at_270 = canvas_layout(2, 4, 270, one(), 8, 8, one()).expect("270");
        assert_eq!((at_0.content_width, at_0.content_height), (8, 4));
        assert_eq!((at_180.content_width, at_180.content_height), (8, 4));
        assert_eq!((at_0.offset_x, at_0.offset_y), (0, 2));
        assert_eq!((at_180.offset_x, at_180.offset_y), (0, 2));
        assert_eq!((at_90.content_width, at_90.content_height), (4, 8));
        assert_eq!((at_270.content_width, at_270.content_height), (4, 8));
        assert_eq!((at_90.offset_x, at_90.offset_y), (2, 0));
        assert_eq!((at_270.offset_x, at_270.offset_y), (2, 0));
    }

    fn never_cancel() -> bool {
        false
    }

    #[test]
    fn compose_canvas_frame_centers_content_on_black() {
        let frame = rgb_frame(4, 2, 0);
        let out = compose_canvas_frame(frame, 0, one(), 4, 4, one(), &never_cancel)
            .expect("compose");
        assert_eq!((out.width, out.height, out.line_size), (4, 4, 12));
        // The 4x2 source fills a 4x2 content box at (0, 1); rows 0 and 3 are black.
        assert_eq!(pixel(&out, 0, 0), 0);
        assert_eq!(pixel(&out, 3, 3), 0);
        assert_eq!(pixel(&out, 0, 1), 0);
        assert_eq!(pixel(&out, 3, 1), 3);
        assert_eq!(pixel(&out, 3, 2), 7);
    }

    #[test]
    fn compose_canvas_frame_is_a_no_op_when_geometry_matches() {
        let frame = rgb_frame(4, 4, 0);
        let out = compose_canvas_frame(frame, 0, one(), 4, 4, one(), &never_cancel)
            .expect("compose");
        assert_eq!((out.width, out.height, out.line_size), (4, 4, 12));
        assert_eq!(pixel(&out, 0, 0), 0);
        assert_eq!(pixel(&out, 3, 3), 15);
    }

    #[test]
    fn canvas_layout_rejects_unrepresentable_geometry_without_panicking() {
        // A huge canvas display extent overflows the checked i64 rational.
        assert!(canvas_layout(
            4,
            4,
            0,
            one(),
            i64::MAX,
            4,
            Rational::new(i64::MAX, 1),
        )
        .is_err());
        // A huge source pixel aspect overflows the source display extent.
        assert!(canvas_layout(
            4,
            4,
            0,
            Rational::new(i64::MAX, 1),
            4,
            4,
            Rational::new(i64::MAX, 1),
        )
        .is_err());
        // A non-positive canvas dimension is rejected, not coerced.
        assert!(canvas_layout(4, 4, 0, one(), 0, 4, one()).is_err());
    }

    #[test]
    fn canvas_layout_rejects_dimensions_above_the_renderer_limit() {
        assert!(matches!(
            canvas_layout(4, 4, 0, one(), MAX_CANVAS_DIMENSION as i64 + 1, 4, one()),
            Err(DecodeError::ImageConversionFailed { .. })
        ));
    }

    #[test]
    fn canvas_layout_rejects_frames_above_the_frame_budget() {
        // 16384x16384 RGB24 is far above the 96 MiB per-frame budget; the check
        // happens before any allocation.
        assert!(matches!(
            canvas_layout(
                4,
                4,
                0,
                one(),
                MAX_CANVAS_DIMENSION as i64,
                MAX_CANVAS_DIMENSION as i64,
                one(),
            ),
            Err(DecodeError::ImageConversionFailed { .. })
        ));
    }

    fn bytes(width: u32, height: u32) -> usize {
        raster_bytes(width, height).expect("raster bytes")
    }

    #[test]
    fn canvas_composition_budget_counts_the_live_input_payload() {
        // 4096x4096 input beside a 4608x4608 content/output: the per-frame cap
        // and the old tight+content+output sum both pass, but the input payload
        // must still be counted while its tight copy exists.
        let input = bytes(4_096, 4_096);
        let tight = bytes(4_096, 4_096);
        let content = bytes(4_608, 4_608);
        let output = bytes(4_608, 4_608);
        assert!(output <= MAX_CANVAS_FRAME_BYTES);
        assert!(tight + content + output <= MAX_CANVAS_WORKING_BYTES);
        // The leak the old check missed: input alive through the whole pipeline.
        assert!(input + tight + content + output > MAX_CANVAS_WORKING_BYTES);

        // A padded input is copied and then explicitly released before the
        // rotated/scaled work, so the modeled peak is the output stage.
        let budget = canvas_composition_budget(input, tight, content, output, false, true)
            .expect("optimized peak stays within budget");
        assert_eq!(budget.input_and_tight, input + tight);
        assert_eq!(budget.tight_and_content, tight + content);
        assert_eq!(budget.content_and_output, content + output);
        assert_eq!(budget.peak_bytes, content + output);
        assert!(budget.peak_bytes < input + tight + content + output);
        assert!(budget.peak_bytes <= MAX_CANVAS_WORKING_BYTES);

        // A stride-tight input is moved, so the first stage does not double it.
        let reused = canvas_composition_budget(tight, tight, content, output, true, true)
            .expect("reused input stays within budget");
        assert_eq!(reused.input_and_tight, tight);
        assert_eq!(reused.peak_bytes, content + output);
    }

    #[test]
    fn canvas_composition_budget_rejects_peaks_above_the_working_budget() {
        let tight = bytes(9_000, 4_000);
        let content = bytes(8_000, 4_000);
        let output = bytes(8_000, 4_000);
        assert!(output <= MAX_CANVAS_FRAME_BYTES);
        // Copying the padded input already exceeds the budget.
        assert!(canvas_composition_budget(
            tight + 4_000,
            tight,
            content,
            output,
            false,
            true,
        )
        .is_err());
        // Even a reused stride-tight input cannot hold tight + content.
        assert!(canvas_composition_budget(tight, tight, content, output, true, true).is_err());
    }

    #[test]
    fn display_transform_budget_counts_the_padded_input_and_output() {
        let tight = bytes(8_000, 4_000);
        // Padded input plus its tight copy exceeds the budget.
        assert!(display_transform_budget(tight + 10_000_000, tight, false, true).is_err());
        // A stride-tight reused input only ever holds tight + output, which the
        // model reports exactly.
        let budget = display_transform_budget(tight, tight, true, true)
            .expect("reused input transform stays within budget");
        assert_eq!(budget.input_and_tight, tight);
        assert_eq!(budget.tight_and_output, tight + tight);
        assert_eq!(budget.peak_bytes, tight + tight);
        // A mirror-only transform never allocates the rotated output.
        let mirror = display_transform_budget(tight, tight, true, false)
            .expect("mirror-only transform stays within budget");
        assert_eq!(mirror.tight_and_output, tight);
        assert_eq!(mirror.peak_bytes, tight);
    }

    #[test]
    fn canvas_layout_reports_bounded_byte_fields_for_a_normal_canvas() {
        let layout = canvas_layout(4, 4, 0, one(), 8, 8, one()).expect("layout");
        assert_eq!(layout.output_bytes, 8 * 8 * 3);
        assert_eq!(layout.content_bytes, layout.content_width as usize * layout.content_height as usize * 3);
        assert_eq!(layout.tight_bytes, 4 * 4 * 3);
    }

    #[test]
    fn finalize_frame_honours_cooperative_cancellation() {
        use std::cell::Cell;

        assert!(matches!(
            finalize_frame(rgb_frame(4, 4, 0), true, 0, &|| true),
            Err(DecodeError::Cancelled)
        ));
        let calls = Cell::new(0u32);
        let cancel = || {
            let next = calls.get() + 1;
            calls.set(next);
            next >= 2
        };
        assert!(matches!(
            finalize_frame(rgb_frame(64, 64, 0), false, 90, &cancel),
            Err(DecodeError::Cancelled)
        ));
    }

    #[test]
    fn compose_canvas_frame_honours_cooperative_cancellation() {
        use std::cell::Cell;

        // A pre-cancelled composition never allocates a canvas frame.
        assert!(matches!(
            compose_canvas_frame(rgb_frame(4, 2, 0), 0, one(), 8, 8, one(), &|| true),
            Err(DecodeError::Cancelled)
        ));

        // Cancellation during the pixel loops stops before the frame is built.
        let calls = Cell::new(0u32);
        let cancel = || {
            let next = calls.get() + 1;
            calls.set(next);
            next >= 2
        };
        assert!(matches!(
            compose_canvas_frame(rgb_frame(4, 2, 0), 0, one(), 8, 8, one(), &cancel),
            Err(DecodeError::Cancelled)
        ));
    }

    #[test]
    fn preview_scale_is_part_of_the_demand_identity() {
        // A frame completed at the full tier must never be promoted into a
        // reduced-tier demand: the whole demand value, including the preview
        // raster scale, is the promotion identity.
        let mut state = State::new();
        let full = demand(1, "a", 0);
        state.submit(full.clone(), 1);
        state.store_speculative(full.clone(), frame(1));
        assert!(state.take_promotable(&full).is_some());

        state.store_speculative(full.clone(), frame(2));
        let mut reduced = full.clone();
        reduced.preview_scale = Rational::new(1, 2);
        assert!(state.take_promotable(&reduced).is_none());
        // The full-tier slot is still exactly promotable by its own demand.
        assert!(state.take_promotable(&full).is_some());
    }

    #[test]
    fn dropping_the_lookahead_keeps_the_prewarm_and_authoritative_task() {
        // A replacing lookahead is resolved and encoded on the host side, so
        // its own slot is dropped explicitly instead of waiting for the
        // replacement demand to arrive.  It must never take the cut prewarm
        // slot or the pending authoritative demand with it.
        let mut state = State::new();
        let current = demand(1, "a", 0);
        let next = demand(1, "a", 1);
        let cut = demand(1, "b", 2);
        state.submit(current.clone(), 1);
        state.prefetch(vec![next.clone()], 1);
        state.set_prewarm(Some(cut.clone()));
        state.store_speculative(next.clone(), frame(1));
        state.store_speculative(cut.clone(), frame(2));

        state.drop_lookahead();

        assert!(state.lookahead_demands.is_empty());
        assert!(state.lookahead.is_empty());
        assert!(state.authoritative.is_some());
        // The replaced lookahead's completed frame can no longer be promoted.
        assert!(state.take_promotable(&next).is_none());
        // The cut prewarm still promotes for its own exact demand.
        assert!(state.take_promotable(&cut).is_some());
        assert_eq!(state.promoted_prewarms, 1);
    }

    #[test]
    fn bounded_wait_returns_without_a_delivery_instead_of_blocking_forever() {
        // The bridge owns a bounded mailbox of its own work, so its reader wait
        // must end on a timeout *and* on a bare wake, without ever seeing a
        // delivery and without closing the executor.
        let executor = VideoExecutor::new(Rational::new(1, 1));
        let began = Instant::now();
        assert!(executor
            .next_delivery(Some(std::time::Duration::from_millis(30)))
            .is_none());
        assert!(began.elapsed() >= std::time::Duration::from_millis(25));
        assert!(!executor.is_closed());

        // A pure wake ends the bounded wait early and still delivers nothing.
        let shared = executor.shared.clone();
        let waker = std::thread::spawn(move || {
            std::thread::sleep(std::time::Duration::from_millis(5));
            let _guard = shared.state.lock().unwrap();
            shared.condvar.notify_all();
        });
        let began = Instant::now();
        assert!(executor
            .next_delivery(Some(std::time::Duration::from_millis(5_000)))
            .is_none());
        assert!(began.elapsed() < std::time::Duration::from_millis(2_000));
        waker.join().unwrap();
        executor.signal_close();
        executor.join();
    }

    #[test]
    fn bounded_wait_still_delivers_a_ready_delivery_immediately() {
        // A delivery the executor already queued must be returned by the
        // bounded wait without waiting for the timeout, so the bridge never
        // adds latency to a frame the decoder already produced.
        let executor = VideoExecutor::new(Rational::new(1, 1));
        executor.shared.state.lock().unwrap().deliveries.push_back(
            Delivery::Frame {
                serial: 7,
                promoted: false,
                exact: true,
                presentation: Rational::new(0, 1),
                width: 1,
                height: 1,
                line_size: 3,
                payload: vec![0, 0, 0],
            },
        );
        let began = Instant::now();
        let delivery = executor
            .next_delivery(Some(std::time::Duration::from_millis(5_000)))
            .expect("a queued delivery must be returned");
        assert!(began.elapsed() < std::time::Duration::from_millis(1_000));
        assert!(matches!(delivery, Delivery::Frame { serial: 7, .. }));
        // A closed executor ends the bounded wait too.
        executor.signal_close();
        executor.join();
        assert!(executor
            .next_delivery(Some(std::time::Duration::from_millis(50)))
            .is_none());
        assert!(executor.is_closed());
    }
}
