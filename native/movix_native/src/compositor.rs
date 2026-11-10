//! The single shared physical compositor for Program video layers.
//!
//! This module owns the normalized sampling/compositing stage described by the
//! Effects / Compositing Contract §6.4/§6.5: each layer is an already
//! normalized RGB24 raster plus the caller's display transform, source pixel
//! aspect, Clip transform and opacity.  It applies the Core display transform,
//! the source pixel aspect ratio, the Clip Transform, four-tap bilinear
//! sampling with transparent (never clamped) out-of-bounds taps, the edge
//! alpha, the bottom-to-top Normal source-over accumulation in deterministic
//! `f64`, and exactly one final `round_half_up` to 8-bit.
//!
//! It never interprets Project/Timeline/Program semantics, never selects or
//! reorders layers, and never touches Python/Qt objects.  Both the Preview
//! executor and the Export PyAV backend call this one implementation through
//! the `movix.media` pure-value entry so there is no second compositor.

use std::borrow::Cow;

use crate::executor::{
    finalize_frame, FrameData, MAX_CANVAS_DIMENSION, MAX_CANVAS_FRAME_BYTES,
    MAX_CANVAS_WORKING_BYTES,
};
use crate::rational::Rational;
use crate::session::DecodeError;

/// Rows between cooperative cancellation checks during composition.
const CANVAS_CANCEL_CHECK_ROWS: u64 = 16;

/// Sentinel group for a plain layer: each such layer is its own group.
pub const NO_GROUP: u32 = u32::MAX;

/// Closed Clip blend-mode tokens shared with Core ``ClipBlendMode``.
pub const BLEND_NORMAL: u8 = 0;
pub const BLEND_MULTIPLY: u8 = 1;
pub const BLEND_SCREEN: u8 = 2;
pub const BLEND_OVERLAY: u8 = 3;

/// One Clip-owned basic grade resolved to the shared compositor kernel.
///
/// The kernel is produced by the single `movix.media` encoder from the exact
/// Core `ClipColorAdjustments`; it never carries a second copy of the
/// persistent values. White-balance gains, exposure gain, contrast exponent and
/// saturation are applied in BT.709 linear light and re-encoded exactly once.
/// A neutral kernel must not be sent at all, so neutral parameters keep the
/// pre-existing byte-exact path.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct ColorGradeSpec {
    pub exposure_gain: f64,
    pub contrast: f64,
    pub saturation: f64,
    pub red_gain: f64,
    pub green_gain: f64,
    pub blue_gain: f64,
}

const GRADE_PIVOT: f64 = 0.18;

impl ColorGradeSpec {
    pub fn is_valid(&self) -> bool {
        [
            self.exposure_gain,
            self.contrast,
            self.saturation,
            self.red_gain,
            self.green_gain,
            self.blue_gain,
        ]
        .iter()
        .all(|value| value.is_finite())
            && self.exposure_gain > 0.0
            && self.contrast >= 0.0
            && self.saturation >= 0.0
            && self.red_gain > 0.0
            && self.green_gain > 0.0
            && self.blue_gain > 0.0
    }

    fn is_neutral(&self) -> bool {
        (self.exposure_gain - 1.0).abs() < 1e-12
            && (self.contrast - 1.0).abs() < 1e-12
            && (self.saturation - 1.0).abs() < 1e-12
            && (self.red_gain - 1.0).abs() < 1e-12
            && (self.green_gain - 1.0).abs() < 1e-12
            && (self.blue_gain - 1.0).abs() < 1e-12
    }
}

/// BT.709 EOTF: full-range encoded value in [0, 1] to linear light.
#[inline]
fn bt709_to_linear(value: f64) -> f64 {
    if value <= 0.0 {
        0.0
    } else if value < 0.081 {
        value / 4.5
    } else {
        ((value + 0.099) / 1.099).powf(1.0 / 0.45)
    }
}

/// BT.709 inverse EOTF: linear light to a full-range encoded value.
#[inline]
fn linear_to_bt709(value: f64) -> f64 {
    if value <= 0.0 {
        0.0
    } else if value < 0.018 {
        4.5 * value
    } else {
        1.099 * value.powf(0.45) - 0.099
    }
}

/// Apply the Clip grade to one display-oriented RGB24 raster.
///
/// Contract order is decode -> color normalization -> Clip grade -> effect
/// stack -> Clip Transform -> opacity/blend. Grading therefore runs on the
/// layer raster before any effect and never changes geometry or alpha.
fn apply_color_grade(
    rgb: &[u8],
    width: usize,
    height: usize,
    grade: &ColorGradeSpec,
    cancel: &dyn Fn() -> bool,
) -> Result<Vec<u8>, DecodeError> {
    if rgb.len() != width * height * 3 {
        return Err(compositor_error("Grading input is not packed RGB24"));
    }
    let mut output = vec![0u8; rgb.len()];
    for y in 0..height {
        if y as u64 % CANVAS_CANCEL_CHECK_ROWS == 0 && cancel() {
            return Err(DecodeError::Cancelled);
        }
        for x in 0..width {
            let offset = (y * width + x) * 3;
            let mut linear = [
                bt709_to_linear(rgb[offset] as f64 / 255.0)
                    * grade.red_gain
                    * grade.exposure_gain,
                bt709_to_linear(rgb[offset + 1] as f64 / 255.0)
                    * grade.green_gain
                    * grade.exposure_gain,
                bt709_to_linear(rgb[offset + 2] as f64 / 255.0)
                    * grade.blue_gain
                    * grade.exposure_gain,
            ];
            for channel in 0..3 {
                let value = linear[channel];
                linear[channel] = if value <= 0.0 {
                    0.0
                } else if (grade.contrast - 1.0).abs() < 1e-12 {
                    value
                } else {
                    GRADE_PIVOT * (value / GRADE_PIVOT).powf(grade.contrast)
                };
            }
            let luma = 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2];
            for channel in 0..3 {
                let value =
                    luma + (linear[channel] - luma) * grade.saturation;
                let encoded = linear_to_bt709(value.clamp(0.0, 1.0));
                output[offset + channel] =
                    (encoded * 255.0 + 0.5).floor().clamp(0.0, 255.0) as u8;
            }
        }
    }
    Ok(output)
}

/// One Clip-owned creative 3D LUT resolved by the single `movix.media` entry.
///
/// The grid is the parsed `.cube` content in `.cube` order (red index fastest),
/// three `f32` values per grid point, and `intensity` is the exact blend amount
/// between the unprocessed raster and the full LUT result. The struct carries
/// no identity of its own: the caller already resolved the persistent content
/// identity, and the same value is embedded in the layer demand so a changed
/// LUT can never reuse a cached composed frame.
#[derive(Debug, Clone, PartialEq)]
pub struct LutSpec {
    pub size: u32,
    pub intensity: f64,
    pub grid: std::sync::Arc<Vec<f32>>,
}

impl LutSpec {
    pub fn is_valid(&self) -> bool {
        let edge = self.size as usize;
        (2..=65).contains(&edge)
            && self.intensity.is_finite()
            && (0.0..=1.0).contains(&self.intensity)
            && self.grid.len() == edge * edge * edge * 3
            && self.grid.iter().all(|value| value.is_finite())
    }

    fn is_neutral(&self) -> bool {
        self.intensity <= 0.0
    }
}

/// Apply one creative 3D LUT with trilinear interpolation.
///
/// Contract order is decode -> color normalization -> Clip grade -> creative
/// LUT -> effect stack. The LUT therefore reads the already graded normalized
/// 8-bit raster and writes back the same representation, blending each channel
/// linearly between the unprocessed value and the interpolated LUT result by
/// the exact intensity. A zero intensity never reaches this function, so the
/// identity case keeps the byte-exact pre-LUT raster.
fn apply_lut(
    rgb: &[u8],
    width: usize,
    height: usize,
    lut: &LutSpec,
    cancel: &dyn Fn() -> bool,
) -> Result<Vec<u8>, DecodeError> {
    if rgb.len() != width * height * 3 {
        return Err(compositor_error("LUT input is not packed RGB24"));
    }
    let edge = lut.size as usize;
    let last = (edge - 1) as f64;
    let mut output = vec![0u8; rgb.len()];
    for y in 0..height {
        if y as u64 % CANVAS_CANCEL_CHECK_ROWS == 0 && cancel() {
            return Err(DecodeError::Cancelled);
        }
        for x in 0..width {
            let offset = (y * width + x) * 3;
            let mut coordinates = [0.0f64; 3];
            let mut low = [0usize; 3];
            let mut high = [0usize; 3];
            let mut fraction = [0.0f64; 3];
            for channel in 0..3 {
                let normalized = rgb[offset + channel] as f64 / 255.0;
                let position = (normalized * last).clamp(0.0, last);
                let base = position.floor();
                let index = base as usize;
                low[channel] = index.min(edge - 1);
                high[channel] = (index + 1).min(edge - 1);
                fraction[channel] = position - base;
                coordinates[channel] = normalized;
            }
            let mut sampled = [0.0f64; 3];
            for (channel, value) in sampled.iter_mut().enumerate() {
                let mut total = 0.0f64;
                for corner in 0..8 {
                    let red = if corner & 1 == 0 { low[0] } else { high[0] };
                    let green = if corner & 2 == 0 { low[1] } else { high[1] };
                    let blue = if corner & 4 == 0 { low[2] } else { high[2] };
                    let weight = (if corner & 1 == 0 {
                        1.0 - fraction[0]
                    } else {
                        fraction[0]
                    }) * (if corner & 2 == 0 {
                        1.0 - fraction[1]
                    } else {
                        fraction[1]
                    }) * (if corner & 4 == 0 {
                        1.0 - fraction[2]
                    } else {
                        fraction[2]
                    });
                    if weight == 0.0 {
                        continue;
                    }
                    let index = ((blue * edge + green) * edge + red) * 3 + channel;
                    total += weight * lut.grid[index] as f64;
                }
                *value = coordinates[channel]
                    + (total - coordinates[channel]) * lut.intensity;
            }
            for channel in 0..3 {
                let encoded = sampled[channel].clamp(0.0, 1.0);
                output[offset + channel] =
                    (encoded * 255.0 + 0.5).floor().clamp(0.0, 255.0) as u8;
            }
        }
    }
    Ok(output)
}

/// One normalized RGB24 source layer with its exact compositing parameters.
///
/// `raster` is tightly packed RGB24 (`width * height * 3` bytes).
/// `display_rotation_degrees_cw` is the Core `VideoDisplayTransform` (mirror
/// first, then clockwise rotation); `rotation_degrees_cw` is the user
/// `ClipTransform` applied about the source display rectangle center in
/// continuous double geometry.  `source_pixel_aspect` is the admission
/// resource fact, applied exactly once on the pre-rotation horizontal axis.
#[derive(Debug, Clone)]
pub struct CompositorLayer {
    pub raster: Vec<u8>,
    pub width: u32,
    pub height: u32,
    /// Admitted logical source raster of this layer: the original media's coded
    /// raster (Core display transform not yet applied), which is the raster the
    /// Program's `ClipTransform`, effects and source-display coordinates are
    /// defined on.  `None` means the decoded raster *is* that raster.
    ///
    /// A physical decode source that is smaller than the admitted raster (a
    /// verified proxy) must not change Program geometry: the logical source
    /// display rectangle is placed on the canvas exactly as the original would
    /// be, and the smaller raster is only the sampling source of that
    /// rectangle.  Without it, `transform.scale = 1` would show a proxy at the
    /// proxy's pixel size instead of the source's Program display size.
    pub logical_width: Option<u32>,
    pub logical_height: Option<u32>,
    pub mirrored_horizontally: bool,
    pub display_rotation_degrees_cw: i64,
    pub source_pixel_aspect: Rational,
    pub position_x: Rational,
    pub position_y: Rational,
    pub scale: Rational,
    pub rotation_degrees_cw: Rational,
    /// Second closed geometry switch: the user's horizontal mirror about the
    /// source display rectangle center. It is applied after the enabled effect
    /// stack and before the user scale/rotation/position, so it is neither a
    /// negative scale nor the source metadata display-transform mirror.
    pub clip_mirrored_horizontally: bool,
    pub opacity: Rational,
    /// Closed blend mode token (0 normal, 1 multiply, 2 screen, 3 overlay).
    /// It is applied when the layer is composited over the accumulated lower
    /// layers; a non-Normal mode uses the exact same coverage/alpha rules.
    pub blend_mode: u8,
    /// Contiguous transition group identity. Every layer with the same group
    /// is first resolved into one premultiplied group contribution and only
    /// then composited over the accumulated lower layers. Normal layers use a
    /// per-layer unique group in the native demand.
    pub group: u32,
    /// Exact weight of this layer inside its group. Cross Dissolve uses
    /// (1 - p) / p; a one-sided Fade uses the Clip weight p and the
    /// complementary solid Fade color weight 1 - p.
    pub mix_weight: Rational,
    /// Optional pure Fade color for this layer's group. When present, the
    /// layer contributes the solid color with 1 - mix_weight and the Clip
    /// with mix_weight.
    pub fade_color: Option<[u8; 3]>,
    /// Enabled effect entries, in stack order (index 0 applied first). Each
    /// entry runs on the display-oriented raster before the Clip Transform.
    pub effects: Vec<EffectSpec>,
    /// Optional Clip-owned basic grade. It runs after color normalization and
    /// before the effect stack; a neutral grade is not sent at all.
    pub grade: Option<ColorGradeSpec>,
    /// Optional Clip-owned creative LUT. It runs after the basic grade and
    /// before the effect stack; a zero intensity is not sent at all.
    pub lut: Option<LutSpec>,
}

/// Closed static mask shape of one effect entry (Contract section 3.6).
pub const MASK_RECTANGLE: u8 = 0;
pub const MASK_ELLIPSE: u8 = 1;

/// Closed effect kind of one ordered Clip effect entry.
pub const EFFECT_CROP: u8 = 0;
pub const EFFECT_BLUR: u8 = 1;
pub const EFFECT_SHARPEN: u8 = 2;
pub const EFFECT_CHROMA_KEY: u8 = 3;

/// One static rectangle/ellipse mask, normalized to the source display raster.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct MaskSpec {
    pub shape: u8,
    pub center_x: Rational,
    pub center_y: Rational,
    pub width: Rational,
    pub height: Rational,
    pub feather: Rational,
    pub invert: bool,
}

/// One enabled Clip effect entry applied to the layer display raster.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct EffectSpec {
    pub kind: u8,
    pub crop_left: Rational,
    pub crop_top: Rational,
    pub crop_right: Rational,
    pub crop_bottom: Rational,
    pub blur_radius: Rational,
    pub sharpen_amount: Rational,
    /// Explicit chroma-key background color in the normalized RGB domain.
    /// Only read for `EFFECT_CHROMA_KEY`; every other kind keeps the neutral
    /// zero so an unused field can never reach the pixel stage.
    pub key_red: Rational,
    pub key_green: Rational,
    pub key_blue: Rational,
    /// Radius of the fully transparent tolerance band in [0, 1].
    pub key_similarity: Rational,
    /// Width of the partially transparent ramp above the tolerance band.
    pub key_feather: Rational,
    pub mask: Option<MaskSpec>,
}

impl EffectSpec {
    fn kind_is_valid(&self) -> bool {
        matches!(
            self.kind,
            EFFECT_CROP | EFFECT_BLUR | EFFECT_SHARPEN | EFFECT_CHROMA_KEY
        )
    }

    /// Whether the closed parameters of this entry are usable by the kernel.
    fn parameters_are_valid(&self) -> bool {
        if self.kind != EFFECT_CHROMA_KEY {
            return true;
        }
        [
            self.key_red,
            self.key_green,
            self.key_blue,
            self.key_similarity,
            self.key_feather,
        ]
        .iter()
        .all(|value| {
            let resolved = rational_to_f64(*value);
            resolved.is_finite() && (0.0..=1.0).contains(&resolved)
        })
    }
}

/// One display-transformed layer plus its exact sampling geometry.
struct PreparedLayer<'a> {
    /// The display-oriented RGB24 raster. An untouched layer borrows the
    /// caller's decoded raster; the transform/grade/LUT/effect stages own a
    /// new buffer only when they actually change pixels.
    payload: Cow<'a, [u8]>,
    rgba: Option<Vec<u8>>,
    width: usize,
    height: usize,
    /// Display units per *actual* raster pixel on each axis, i.e. the admitted
    /// source pixel aspect composed with the logical-to-actual raster ratio of
    /// the physical decode source.  Every sampling path divides the display
    /// coordinate by these, so the raster lookup and the Program geometry stay
    /// one computation.
    par_x: f64,
    par_y: f64,
    source_center_x: f64,
    source_center_y: f64,
    position_x: f64,
    position_y: f64,
    scale: f64,
    cos: f64,
    sin: f64,
    clip_mirrored_horizontally: bool,
    opacity: f64,
    blend_mode: u8,
    display_extent_w: f64,
    display_extent_h: f64,
}

#[cfg(test)]
fn prepare_layer<'a>(
    layer: &'a CompositorLayer,
    cancel: &dyn Fn() -> bool,
) -> Result<PreparedLayer<'a>, DecodeError> {
    prepare_layer_scaled(layer, Rational::from_i64(1), cancel)
}

fn prepare_layer_scaled<'a>(
    layer: &'a CompositorLayer,
    preview_scale: Rational,
    cancel: &dyn Fn() -> bool,
) -> Result<PreparedLayer<'a>, DecodeError> {
    if layer.width == 0 || layer.height == 0 {
        return Err(compositor_error("Composited source raster must be non-empty"));
    }
    let expected = raster_bytes(layer.width, layer.height)?;
    if layer.raster.len() != expected {
        return Err(compositor_error(
            "Composited source raster is not tightly packed RGB24",
        ));
    }
    if !layer.scale.is_positive() {
        return Err(compositor_error("Clip transform scale must be positive"));
    }
    if !layer.source_pixel_aspect.is_positive() {
        return Err(compositor_error("Source pixel aspect ratio must be positive"));
    }
    if layer.opacity.num < 0 || layer.opacity.num > layer.opacity.den || layer.opacity.den <= 0 {
        return Err(compositor_error("Clip opacity must be in [0, 1]"));
    }
    if !matches!(
        layer.blend_mode,
        BLEND_NORMAL | BLEND_MULTIPLY | BLEND_SCREEN | BLEND_OVERLAY
    ) {
        return Err(compositor_error(
            "Blend mode must be normal, multiply, screen or overlay",
        ));
    }
    if layer.effects.len() > 0 && !layer.effects.iter().all(EffectSpec::kind_is_valid) {
        return Err(compositor_error(
            "Effect kind must be crop, blur, sharpen or chroma_key",
        ));
    }
    if layer.effects.len() > 0
        && !layer.effects.iter().all(EffectSpec::parameters_are_valid)
    {
        return Err(compositor_error(
            "Chroma key parameters must be finite and in [0, 1]",
        ));
    }
    if let Some(grade) = &layer.grade {
        if !grade.is_valid() {
            return Err(compositor_error(
                "Clip color grade kernel is not finite or in range",
            ));
        }
    }
    if let Some(lut) = &layer.lut {
        if !lut.is_valid() {
            return Err(compositor_error(
                "Clip creative LUT grid is not finite, sized or in range",
            ));
        }
    }
    let opacity = rational_to_f64(layer.opacity);
    // The unchanged display transform borrows the decoded raster: cloning a 4K
    // frame per layer was a full extra frame copy on every Preview frame.
    let (display_width, display_height, payload): (usize, usize, Cow<'_, [u8]>) =
        if !layer.mirrored_horizontally && layer.display_rotation_degrees_cw == 0 {
            (
                layer.width as usize,
                layer.height as usize,
                Cow::Borrowed(layer.raster.as_slice()),
            )
        } else {
            let transformed = finalize_frame(
                FrameData {
                    presentation: Rational::from_i64(0),
                    width: layer.width,
                    height: layer.height,
                    line_size: layer.width as usize * 3,
                    payload: layer.raster.clone(),
                },
                layer.mirrored_horizontally,
                layer.display_rotation_degrees_cw,
                cancel,
            )?;
            (
                transformed.width as usize,
                transformed.height as usize,
                Cow::Owned(transformed.payload),
            )
        };
    let source_par = rational_to_f64(layer.source_pixel_aspect);
    if !source_par.is_finite() || source_par <= 0.0 {
        return Err(compositor_error(
            "Source pixel aspect ratio must be finite and positive",
        ));
    }
    let quarter_turn = matches!(layer.display_rotation_degrees_cw, 90 | 270);
    // The preview raster scale shrinks the whole render pipeline uniformly:
    // the canvas extent, the Clip position on that canvas and the decoded
    // source raster are all scaled by the same exact factor, so a normalized
    // geometry position is unchanged. Canvas-pixel Clip position therefore
    // scales with the canvas, and the Clip scale ratio does not change.
    let scale_factor = rational_to_f64(preview_scale);
    if !scale_factor.is_finite() || scale_factor <= 0.0 {
        return Err(compositor_error(
            "Preview raster scale must be finite and positive",
        ));
    }
    // The display rectangle is defined by the *logical* source raster, i.e. the
    // admitted raster of the Program source at this preview tier. When the
    // physical decode source is smaller (a proxy), only the sampling raster
    // shrinks: the rectangle, its centre, the Clip scale and the Clip position
    // keep exactly the geometry the original media would produce.
    let (logical_display_w, logical_display_h) = match (
        layer.logical_width,
        layer.logical_height,
    ) {
        (Some(logical_width), Some(logical_height)) => {
            if logical_width == 0 || logical_height == 0 {
                return Err(compositor_error(
                    "Logical source raster must be non-empty",
                ));
            }
            let (width, height) = (
                logical_width as f64 * scale_factor,
                logical_height as f64 * scale_factor,
            );
            if quarter_turn {
                (height, width)
            } else {
                (width, height)
            }
        }
        (None, None) => (display_width as f64, display_height as f64),
        _ => {
            return Err(compositor_error(
                "Logical source raster requires both a width and a height",
            ))
        }
    };
    let (display_extent_w, display_extent_h) = if quarter_turn {
        (logical_display_w, logical_display_h * source_par)
    } else {
        (logical_display_w * source_par, logical_display_h)
    };
    // One display unit per actual raster pixel: the source pixel aspect plus the
    // logical-to-actual raster ratio. With no compensation this is exactly the
    // admitted pixel aspect, so the byte-exact original path is unchanged.
    let par_x = display_extent_w / display_width as f64;
    let par_y = display_extent_h / display_height as f64;
    if !par_x.is_finite() || par_x <= 0.0 || !par_y.is_finite() || par_y <= 0.0 {
        return Err(compositor_error(
            "Logical source raster must keep a positive display extent",
        ));
    }
    // A source-display-pixel quantity (the blur radius) follows the uniform
    // physical scale of the decode source: its two axes carry the same proxy
    // scale up to the encoder's per-axis raster alignment, so their mean is the
    // physical pixels per logical source display pixel.
    let source_raster_ratio = (display_width as f64 / logical_display_w
        + display_height as f64 / logical_display_h)
        / 2.0;
    let source_center_x = display_extent_w / 2.0;
    let source_center_y = display_extent_h / 2.0;
    let position_x = rational_to_f64(layer.position_x) * scale_factor;
    let position_y = rational_to_f64(layer.position_y) * scale_factor;
    let scale = rational_to_f64(layer.scale);
    let rotation = rational_to_f64(layer.rotation_degrees_cw);
    if !scale.is_finite() || scale == 0.0 {
        return Err(compositor_error(
            "Clip transform scale must be finite and non-zero",
        ));
    }
    if !rotation.is_finite() {
        return Err(compositor_error("Clip rotation must be finite"));
    }
    let (cos, sin) = clip_rotation(rotation);
    // Each stage replaces the raster only when it is active, so a neutral grade,
    // an unused LUT and an empty effect stack keep the borrowed raster.
    let graded: Cow<'_, [u8]> = match &layer.grade {
        Some(grade) if !grade.is_neutral() => Cow::Owned(apply_color_grade(
            &payload,
            display_width,
            display_height,
            grade,
            cancel,
        )?),
        _ => payload,
    };
    // Creative LUT stage: after the Clip basic grade and before the effect
    // stack, so geometry, alpha and mask semantics never depend on it.
    let mapped: Cow<'_, [u8]> = match &layer.lut {
        Some(lut) if !lut.is_neutral() => Cow::Owned(apply_lut(
            &graded,
            display_width,
            display_height,
            lut,
            cancel,
        )?),
        _ => graded,
    };
    let rgba = if layer.effects.is_empty() {
        None
    } else {
        Some(apply_effects(
            &mapped,
            display_width,
            display_height,
            &layer.effects,
            scale_factor * source_raster_ratio,
            cancel,
        )?)
    };
    Ok(PreparedLayer {
        payload: mapped,
        rgba,
        width: display_width,
        height: display_height,
        par_x,
        par_y,
        source_center_x,
        source_center_y,
        position_x,
        position_y,
        scale,
        cos,
        sin,
        clip_mirrored_horizontally: layer.clip_mirrored_horizontally,
        opacity,
        blend_mode: layer.blend_mode,
        display_extent_w,
        display_extent_h,
    })
}

/// Sample one prepared layer at one canvas pixel centre.
///
/// Returns (coverage, color) where coverage is the exact four-tap in-bounds
/// weight sum and color is the coverage-normalized RGB value. The tap order and
/// out-of-bounds/zero-weight rules match Contract section 6.5.
#[inline]
fn sample_prepared(
    prepared: &PreparedLayer<'_>,
    canvas_center_x: f64,
    canvas_center_y: f64,
    pixel_x: f64,
    pixel_y: f64,
) -> Option<(f64, [f64; 3])> {
    let delta_x = pixel_x - canvas_center_x - prepared.position_x;
    let delta_y = pixel_y - canvas_center_y - prepared.position_y;
    let rotated_x = delta_x * prepared.cos + delta_y * prepared.sin;
    let rotated_y = -delta_x * prepared.sin + delta_y * prepared.cos;
    let source_y = prepared.source_center_y + rotated_y / prepared.scale;
    // The user mirror is the innermost Clip Transform stage: it flips the
    // display-oriented picture about the source display rectangle centre
    // before scale and rotation, so the inverse map negates x in display space
    // before the single PAR division. The source metadata mirror already ran
    // inside the display raster, so the two never substitute for each other.
    let source_x = if prepared.clip_mirrored_horizontally {
        prepared.display_extent_w - (prepared.source_center_x + rotated_x / prepared.scale)
    } else {
        prepared.source_center_x + rotated_x / prepared.scale
    };
    let raster_x = (source_x / prepared.par_x) - 0.5;
    let raster_y = (source_y / prepared.par_y) - 0.5;
    sample_raster(prepared, raster_x, raster_y)
}

#[inline]
fn sample_raster(
    prepared: &PreparedLayer<'_>,
    raster_x: f64,
    raster_y: f64,
) -> Option<(f64, [f64; 3])> {
    if raster_x <= -1.0
        || raster_y <= -1.0
        || raster_x >= prepared.width as f64
        || raster_y >= prepared.height as f64
    {
        return None;
    }
    let x0 = raster_x.floor();
    let y0 = raster_y.floor();
    let fx = raster_x - x0;
    let fy = raster_y - y0;
    let x0i = x0 as i64;
    let y0i = y0 as i64;
    let x1i = x0i + 1;
    let y1i = y0i + 1;
    if x0i >= 0 && y0i >= 0 && x1i < prepared.width as i64 && y1i < prepared.height as i64 {
        return match &prepared.rgba {
            Some(rgba) => {
                sample_rgba_interior(rgba, prepared.width, x0i as usize, y0i as usize, fx, fy)
            }
            None => Some(sample_rgb_interior(
                prepared,
                x0i as usize,
                y0i as usize,
                fx,
                fy,
            )),
        };
    }
    let w00 = (1.0 - fx) * (1.0 - fy);
    let w10 = fx * (1.0 - fy);
    let w01 = (1.0 - fx) * fy;
    let w11 = fx * fy;
    let mut coverage = 0.0f64;
    let mut color = [0.0f64; 3];
    for (x, y, weight) in [
        (x0i, y0i, w00),
        (x1i, y0i, w10),
        (x0i, y1i, w01),
        (x1i, y1i, w11),
    ] {
        if weight == 0.0 {
            continue;
        }
        if x < 0 || y < 0 || x >= prepared.width as i64 || y >= prepared.height as i64 {
            continue;
        }
        let (rgb, alpha) = prepared.pixel(x as usize, y as usize);
        let weighted_alpha = weight * alpha;
        coverage += weighted_alpha;
        color[0] += weighted_alpha * rgb[0];
        color[1] += weighted_alpha * rgb[1];
        color[2] += weighted_alpha * rgb[2];
    }
    if coverage == 0.0 {
        return None;
    }
    Some((
        coverage,
        [
            color[0] / coverage,
            color[1] / coverage,
            color[2] / coverage,
        ],
    ))
}

impl PreparedLayer<'_> {
    /// Return one display raster pixel as (RGB, alpha in [0, 1]).
    ///
    /// The un-effected path keeps the RGB24 raster and reports full alpha, so
    /// the pre-existing byte-exact sampling is unchanged. An effected layer is
    /// stored as straight-alpha RGBA24 produced by the effect pipeline.
    #[inline]
    fn pixel(&self, x: usize, y: usize) -> ([f64; 3], f64) {
        match &self.rgba {
            None => {
                let offset = y * self.width * 3 + x * 3;
                (
                    [
                        self.payload[offset] as f64,
                        self.payload[offset + 1] as f64,
                        self.payload[offset + 2] as f64,
                    ],
                    1.0,
                )
            }
            Some(rgba) => {
                let offset = y * self.width * 4 + x * 4;
                (
                    [
                        rgba[offset] as f64,
                        rgba[offset + 1] as f64,
                        rgba[offset + 2] as f64,
                    ],
                    rgba[offset + 3] as f64 / 255.0,
                )
            }
        }
    }
}

/// Bounded CPU parallelism within one frame, never a second frame scheduler.
/// The caller alone polls its cancellation callback (which may own Python's
/// GIL); row workers see only an atomic cancellation flag and disjoint output.
/// Largest number of row workers one composition may use.
///
/// Large canvases (a 4K source scaled into a 1080p Program canvas) are bound by
/// this per-pixel sampling, so the band count follows the host up to this
/// ceiling; a smaller host never gets more workers than it has cores, and
/// canvases below the parallel threshold stay on the calling thread.
const MAX_ROW_WORKERS: usize = 8;

fn render_row_bands<T: Send, F>(
    output: &mut [T],
    row_stride: usize,
    cancel: &dyn Fn() -> bool,
    render: F,
) -> Result<(), DecodeError>
where
    F: Fn(usize, &mut [T], &dyn Fn() -> bool) -> Result<(), DecodeError> + Sync,
{
    let rows = output.len() / row_stride;
    let workers = std::thread::available_parallelism()
        .map(|value| value.get().clamp(1, MAX_ROW_WORKERS))
        .unwrap_or(1);
    if output.len() < 256 * 1024 * 3 || rows < 64 || workers == 1 {
        return render(0, output, cancel);
    }
    if cancel() {
        return Err(DecodeError::Cancelled);
    }
    let stop = std::sync::atomic::AtomicBool::new(false);
    let band_rows = rows.div_ceil(workers);
    std::thread::scope(|scope| {
        let (sender, receiver) = std::sync::mpsc::channel();
        let mut handles = Vec::new();
        for (index, band) in output.chunks_mut(band_rows * row_stride).enumerate() {
            let sender = sender.clone();
            let render = &render;
            let stop = &stop;
            let handle = std::thread::Builder::new()
                .name("movix-compositor-row".into())
                .spawn_scoped(scope, move || {
                    let result = render(index * band_rows, band, &|| {
                        stop.load(std::sync::atomic::Ordering::Relaxed)
                    });
                    let _ = sender.send(result);
                })
                .map_err(|_| {
                    stop.store(true, std::sync::atomic::Ordering::Relaxed);
                    compositor_error("Could not start compositor row worker")
                })?;
            handles.push(handle);
        }
        drop(sender);
        let mut remaining = handles.len();
        let mut failure = None;
        while remaining > 0 {
            if cancel() {
                stop.store(true, std::sync::atomic::Ordering::Relaxed);
                failure.get_or_insert(DecodeError::Cancelled);
            }
            match receiver.recv_timeout(std::time::Duration::from_millis(1)) {
                Ok(result) => {
                    remaining -= 1;
                    if let Err(error) = result {
                        stop.store(true, std::sync::atomic::Ordering::Relaxed);
                        failure.get_or_insert(error);
                    }
                }
                Err(std::sync::mpsc::RecvTimeoutError::Timeout) => {}
                Err(std::sync::mpsc::RecvTimeoutError::Disconnected) => break,
            }
        }
        for handle in handles {
            if handle.join().is_err() {
                failure.get_or_insert_with(|| compositor_error("Compositor row worker failed"));
            }
        }
        match failure {
            Some(error) => Err(error),
            None => Ok(()),
        }
    })
}

fn compose_group(
    members: &[CompositorLayer],
    prepared: &[PreparedLayer<'_>],
    output_width: i64,
    _output_height: i64,
    canvas_center_x: f64,
    canvas_center_y: f64,
    accumulator: &mut [f64],
    cancel: &dyn Fn() -> bool,
) -> Result<(), DecodeError> {
    let weights: Vec<f64> = members
        .iter()
        .map(|layer| rational_to_f64(layer.mix_weight))
        .collect();
    let needs_backdrop = prepared
        .iter()
        .any(|layer| layer.blend_mode != BLEND_NORMAL);
    render_row_bands(
        accumulator,
        output_width as usize * 4,
        cancel,
        |first_row, accumulator, cancel| {
            for local_row in 0..accumulator.len() / (output_width as usize * 4) {
                let row = (first_row + local_row) as i64;
                if row as u64 % CANVAS_CANCEL_CHECK_ROWS == 0 && cancel() {
                    return Err(DecodeError::Cancelled);
                }
                let pixel_y = row as f64 + 0.5;
                let row_start = local_row * output_width as usize * 4;
                for column in 0..output_width {
                    let pixel_x = column as f64 + 0.5;
                    let mut rgb = [0.0f64; 3];
                    let mut alpha = 0.0f64;
                    let backdrop_index = row_start + column as usize * 4;
                    let backdrop_alpha = accumulator[backdrop_index + 3];
                    let backdrop = if needs_backdrop {
                        straight_backdrop(accumulator, backdrop_index, backdrop_alpha)
                    } else {
                        [0.0; 3]
                    };
                    for ((layer, prepared_layer), &weight) in
                        members.iter().zip(prepared.iter()).zip(weights.iter())
                    {
                        if let Some(color) = layer.fade_color {
                            let solid_weight = 1.0 - weight;
                            if solid_weight > 0.0 {
                                rgb[0] += color[0] as f64 * solid_weight;
                                rgb[1] += color[1] as f64 * solid_weight;
                                rgb[2] += color[2] as f64 * solid_weight;
                                alpha += solid_weight;
                            }
                        }
                        if weight == 0.0 {
                            continue;
                        }
                        if let Some((coverage, color)) = sample_prepared(
                            prepared_layer,
                            canvas_center_x,
                            canvas_center_y,
                            pixel_x,
                            pixel_y,
                        ) {
                            let a = coverage * prepared_layer.opacity;
                            let contribution = blended_source(
                                prepared_layer.blend_mode,
                                backdrop,
                                backdrop_alpha,
                                color,
                            );
                            rgb[0] += contribution[0] * a * weight;
                            rgb[1] += contribution[1] * a * weight;
                            rgb[2] += contribution[2] * a * weight;
                            alpha += a * weight;
                        }
                    }
                    if alpha > 0.0 {
                        let index = row_start + column as usize * 4;
                        for channel in 0..3 {
                            accumulator[index + channel] =
                                accumulator[index + channel] * (1.0 - alpha) + rgb[channel];
                        }
                        accumulator[index + 3] = backdrop_alpha + alpha * (1.0 - backdrop_alpha);
                    }
                }
            }
            Ok(())
        },
    )
}

fn compositor_error(detail: impl Into<String>) -> DecodeError {
    DecodeError::ImageConversionFailed {
        detail: detail.into(),
    }
}

fn raster_bytes(width: u32, height: u32) -> Result<usize, DecodeError> {
    (width as usize)
        .checked_mul(height as usize)
        .and_then(|pixels| pixels.checked_mul(3))
        .ok_or_else(|| compositor_error("RGB24 frame size is not representable"))
}

#[inline]
fn rational_to_f64(value: Rational) -> f64 {
    value.num as f64 / value.den as f64
}

/// Deterministic clockwise rotation matrix for the Clip Transform.
///
/// Quarter turns use the exact `(0, +-1)` values so `θ ∈ {0,90,180,270}` is
/// exact geometry.  Any other finite angle uses the platform `sin`/`cos`
/// double per Contract §6.4; the last-bit result is not promised across
/// platforms.
fn clip_rotation(degrees: f64) -> (f64, f64) {
    let normalized = degrees.rem_euclid(360.0);
    let quarter = normalized / 90.0;
    if quarter.fract() == 0.0 {
        return match (quarter as i64).rem_euclid(4) {
            0 => (1.0, 0.0),
            1 => (0.0, 1.0),
            2 => (-1.0, 0.0),
            _ => (0.0, -1.0),
        };
    }
    let radians = normalized.to_radians();
    (radians.cos(), radians.sin())
}

/// Separable blend function on straight 0..255 channel values.
///
/// ``multiply`` multiplies backdrop and source, ``screen`` is its inverted
/// complement and ``overlay`` picks multiply for a dark backdrop channel and
/// screen for a bright one (threshold 127.5, where both branches coincide).
fn blend_channel(mode: u8, backdrop: f64, source: f64) -> f64 {
    match mode {
        BLEND_MULTIPLY => backdrop * source / 255.0,
        BLEND_SCREEN => {
            255.0 - (255.0 - backdrop) * (255.0 - source) / 255.0
        }
        BLEND_OVERLAY => {
            if backdrop <= 127.5 {
                2.0 * backdrop * source / 255.0
            } else {
                255.0 - 2.0 * (255.0 - backdrop) * (255.0 - source) / 255.0
            }
        }
        _ => source,
    }
}

/// Return the straight backdrop color of one accumulated pixel.
///
/// The accumulator stores premultiplied RGB plus alpha. A zero-alpha backdrop
/// (the program black background) has no color; the caller then contributes the
/// source unchanged, which is exactly the ``alpha_b = 0`` branch of the
/// W3C blend formula.
fn straight_backdrop(accumulator: &[f64], index: usize, alpha: f64) -> [f64; 3] {
    if alpha <= 0.0 {
        return [0.0; 3];
    }
    [
        accumulator[index] / alpha,
        accumulator[index + 1] / alpha,
        accumulator[index + 2] / alpha,
    ]
}

/// Blend one straight source color over a straight backdrop.
///
/// ``B(cb, cs) = (1 - ab) * cs + ab * blend(cb, cs)`` per Contract §6.5; the
/// caller multiplies by the source coverage alpha and updates destination alpha
/// with ``ao = as + ab * (1 - as)``.
fn blended_source(
    mode: u8,
    backdrop: [f64; 3],
    backdrop_alpha: f64,
    source: [f64; 3],
) -> [f64; 3] {
    if mode == BLEND_NORMAL || backdrop_alpha <= 0.0 {
        return source;
    }
    let mut result = [0.0f64; 3];
    for channel in 0..3 {
        result[channel] = (1.0 - backdrop_alpha) * source[channel]
            + backdrop_alpha
                * blend_channel(mode, backdrop[channel], source[channel]);
    }
    result
}

/// Resolve the final Canvas RGB24 raster size for one `ProgramCanvas`.
///
/// The Preview executor owns the final frame dimensions and shares the exact
/// rounding/budget rules with [`compose_canvas_layers`], so it never has to
/// duplicate the geometry.
pub fn canvas_raster_size(
    canvas_width_pixels: i64,
    canvas_height_pixels: i64,
    canvas_pixel_aspect: Rational,
) -> Result<(u32, u32), DecodeError> {
    canvas_raster_size_scaled(
        canvas_width_pixels,
        canvas_height_pixels,
        canvas_pixel_aspect,
        Rational::from_i64(1),
    )
}

/// Exact display raster of one Program canvas at a preview raster scale.
///
/// The scale is a pure derivative execution parameter: the canonical raster is
/// `round(CW * CP) x CH` and a preview tier renders `round(CW * CP * S) x
/// round(CH * S)`, i.e. the width and height ratio the user picked.
pub fn canvas_raster_size_scaled(
    canvas_width_pixels: i64,
    canvas_height_pixels: i64,
    canvas_pixel_aspect: Rational,
    preview_scale: Rational,
) -> Result<(u32, u32), DecodeError> {
    if !preview_scale.is_positive() {
        return Err(compositor_error(
            "Preview raster scale must be positive",
        ));
    }
    if preview_scale.cmp_to(&Rational::from_i64(1)) == std::cmp::Ordering::Greater {
        return Err(compositor_error(
            "Preview raster scale must not exceed 1",
        ));
    }
    if canvas_width_pixels <= 0 || canvas_height_pixels <= 0 {
        return Err(compositor_error("Program canvas dimensions must be positive"));
    }
    if !canvas_pixel_aspect.is_positive() {
        return Err(compositor_error("Canvas pixel aspect ratio must be positive"));
    }
    let canvas_display_w = Rational::from_i64(canvas_width_pixels)
        .checked_mul(&canvas_pixel_aspect)
        .ok_or_else(|| compositor_error("Canvas display extent is not representable"))?;
    let scaled_w = canvas_display_w
        .checked_mul(&preview_scale)
        .ok_or_else(|| compositor_error("Canvas display extent is not representable"))?;
    let scaled_h = Rational::from_i64(canvas_height_pixels)
        .checked_mul(&preview_scale)
        .ok_or_else(|| compositor_error("Canvas display extent is not representable"))?;
    let output_width = scaled_w
        .checked_round_to_i64()
        .ok_or_else(|| compositor_error("Canvas width is not representable"))?
        .max(1);
    let output_height = scaled_h
        .checked_round_to_i64()
        .ok_or_else(|| compositor_error("Canvas height is not representable"))?
        .max(1);
    if output_width <= 0 || output_height <= 0 {
        return Err(compositor_error("Canvas raster must be positive"));
    }
    if output_width > MAX_CANVAS_DIMENSION as i64 || output_height > MAX_CANVAS_DIMENSION as i64 {
        return Err(compositor_error(format!(
            "Canvas raster {output_width}x{output_height} exceeds the maximum supported dimension {MAX_CANVAS_DIMENSION}"
        )));
    }
    let output_bytes = raster_bytes(output_width as u32, output_height as u32)?;
    if output_bytes > MAX_CANVAS_FRAME_BYTES {
        return Err(compositor_error(format!(
            "Program canvas frame requires {output_bytes} bytes, above the preview frame budget {MAX_CANVAS_FRAME_BYTES}"
        )));
    }
    Ok((output_width as u32, output_height as u32))
}

/// Compose ordered layers (bottom-to-top) onto the Program canvas.
///
/// Returns the tightly packed `round(CW * CP) x CH` RGB24 canvas.  Every
/// dimension and byte budget is validated before allocation; a layer with
/// zero coverage at a pixel contributes neither color nor alpha, so uncovered
/// pixels keep the program black background `A_0 = 0`.
pub fn compose_canvas_layers(
    canvas_width_pixels: i64,
    canvas_height_pixels: i64,
    canvas_pixel_aspect: Rational,
    layers: &[CompositorLayer],
    cancel: &dyn Fn() -> bool,
) -> Result<Vec<u8>, DecodeError> {
    compose_canvas_layers_with_scratch(
        canvas_width_pixels, canvas_height_pixels, canvas_pixel_aspect,
        layers, cancel, &mut Vec::new(),
    )
}

/// Reuse the worker-owned accumulator; output remains owned by its delivery.
pub(crate) fn compose_canvas_layers_with_scratch(
    canvas_width_pixels: i64,
    canvas_height_pixels: i64,
    canvas_pixel_aspect: Rational,
    layers: &[CompositorLayer],
    cancel: &dyn Fn() -> bool,
    accumulator: &mut Vec<f64>,
) -> Result<Vec<u8>, DecodeError> {
    compose_canvas_layers_scaled_with_scratch(
        canvas_width_pixels,
        canvas_height_pixels,
        canvas_pixel_aspect,
        Rational::from_i64(1),
        layers,
        cancel,
        accumulator,
    )
}

/// Compose at one exact preview raster scale.
///
/// `preview_scale` is a derived execution parameter, never Program state:
/// every canvas-pixel quantity (output raster, canvas centre, Clip position)
/// and every source-raster quantity (decoded raster, blur radius) is projected
/// by the same exact factor, so normalized geometry and effect strength are
/// preserved while the render costs a fraction of the pixels.
pub(crate) fn compose_canvas_layers_scaled_with_scratch(
    canvas_width_pixels: i64,
    canvas_height_pixels: i64,
    canvas_pixel_aspect: Rational,
    preview_scale: Rational,
    layers: &[CompositorLayer],
    cancel: &dyn Fn() -> bool,
    accumulator: &mut Vec<f64>,
) -> Result<Vec<u8>, DecodeError> {
    if canvas_width_pixels <= 0 || canvas_height_pixels <= 0 {
        return Err(compositor_error(
            "Program canvas dimensions must be positive",
        ));
    }
    if !canvas_pixel_aspect.is_positive() {
        return Err(compositor_error(
            "Canvas pixel aspect ratio must be positive",
        ));
    }
    if !preview_scale.is_positive()
        || preview_scale.cmp_to(&Rational::from_i64(1)) == std::cmp::Ordering::Greater
    {
        return Err(compositor_error(
            "Preview raster scale must be in (0, 1]",
        ));
    }
    let (output_width, output_height) = canvas_raster_size_scaled(
        canvas_width_pixels,
        canvas_height_pixels,
        canvas_pixel_aspect,
        preview_scale,
    )?;
    let output_width = output_width as i64;
    let output_height = output_height as i64;
    let output_bytes = raster_bytes(output_width as u32, output_height as u32)?;
    if cancel() {
        return Err(DecodeError::Cancelled);
    }
    // Canvas geometry in the projected raster: the centre is half of the
    // scaled display extent, exactly as the full-raster path uses half of the
    // canonical display extent.
    let canvas_center_x = rational_to_f64(
        canvas_pixel_aspect
            .checked_mul(&preview_scale)
            .and_then(|value| value.checked_mul(&Rational::from_i64(canvas_width_pixels)))
            .ok_or_else(|| {
                compositor_error("Canvas display extent is not representable")
            })?,
    ) / 2.0;
    let canvas_center_y = rational_to_f64(
        preview_scale
            .checked_mul(&Rational::from_i64(canvas_height_pixels))
            .ok_or_else(|| {
                compositor_error("Canvas display extent is not representable")
            })?,
    ) / 2.0;
    let par = rational_to_f64(canvas_pixel_aspect);
    if !par.is_finite() || par <= 0.0 {
        return Err(compositor_error(
            "Canvas pixel aspect ratio must be finite and positive",
        ));
    }
    if layers.is_empty() {
        return Ok(vec![0; output_bytes]);
    }
    // A single layer over a transparent backdrop needs no full-canvas f64
    // accumulator. Keep the same sampler, tap order and final quantization.
    if layers.len() == 1
        && layers[0].group == NO_GROUP
        && layers[0].fade_color.is_none()
        && layers[0].mix_weight == Rational::from_i64(1)
    {
        let prepared = prepare_layer_scaled(&layers[0], preview_scale, cancel)?;
        return compose_single_layer(
            &prepared,
            output_width as usize,
            output_height as usize,
            canvas_center_x,
            canvas_center_y,
            cancel,
        );
    }
    // Accumulator stores premultiplied RGB plus alpha per pixel as `f64`; it
    // is rounded only once at the end. Alpha is required by the non-Normal blend
    // formulas (a zero-alpha backdrop contributes the source unchanged).
    accumulator.resize(output_width as usize * output_height as usize * 4, 0.0);
    accumulator.fill(0.0);
    let mut index = 0usize;
    let mut closed_groups: std::collections::HashSet<u32> = std::collections::HashSet::new();
    while index < layers.len() {
        let group = layers[index].group;
        let mut end = index + 1;
        if group != NO_GROUP {
            while end < layers.len() && layers[end].group == group {
                end += 1;
            }
            if !closed_groups.insert(group) {
                return Err(compositor_error(
                    "Transition group members must be contiguous and appear once",
                ));
            }
        }
        let members = &layers[index..end];
        let mut weight_sum = 0.0f64;
        for member in members {
            let weight = rational_to_f64(member.mix_weight);
            if !weight.is_finite() || !(0.0..=1.0).contains(&weight) {
                return Err(compositor_error("Layer mix weight must be in [0, 1]"));
            }
            weight_sum += weight;
            if member.fade_color.is_some() {
                // A one-sided Fade contributes the complementary solid color
                // inside the same group, so its total coverage is still one.
                weight_sum += 1.0 - weight;
            }
        }
        if (weight_sum - 1.0).abs() > 1e-9 {
            return Err(compositor_error(
                "Layer mix weights must sum to one within one group",
            ));
        }
        let single_plain = members.len() == 1
            && members[0].fade_color.is_none()
            && rational_to_f64(members[0].mix_weight) == 1.0;
        if single_plain {
            compose_layer(
                &members[0],
                preview_scale,
                output_width,
                output_height,
                canvas_center_x,
                canvas_center_y,
                accumulator,
                cancel,
            )?;
        } else {
            let prepared: Vec<PreparedLayer<'_>> = members
                .iter()
                .map(|layer| prepare_layer_scaled(layer, preview_scale, cancel))
                .collect::<Result<_, _>>()?;
            compose_group(
                members,
                &prepared,
                output_width,
                output_height,
                canvas_center_x,
                canvas_center_y,
                accumulator,
                cancel,
            )?;
        }
        index = end;
    }
    let mut output = vec![0u8; output_bytes];
    let row_bytes = output_width as usize * 3;
    render_row_bands(
        &mut output,
        row_bytes,
        cancel,
        |first_row, output, cancel| {
            for local_row in 0..output.len() / row_bytes {
                let row = first_row + local_row;
                if row as u64 % CANVAS_CANCEL_CHECK_ROWS == 0 && cancel() {
                    return Err(DecodeError::Cancelled);
                }
                let row_start = local_row * row_bytes;
                for column in 0..output_width as usize {
                    let source = (row * output_width as usize + column) * 4;
                    let target = row_start + column * 3;
                    for channel in 0..3 {
                        output[target + channel] =
                            clamp_round_half_up(accumulator[source + channel]);
                    }
                }
            }
            Ok(())
        },
    )?;
    Ok(output)
}

/// Apply the ordered enabled effect stack to one display-oriented RGB24 raster.
///
/// Contract section 6.4 inserts the effect stack before the Clip Transform.
/// The raster is the Core display transform output (W' x H'); every effect is
/// applied in tuple order on that raster, so reordering the stack changes the
/// physical result. Crop turns outside pixels transparent, blur and sharpen
/// operate on premultiplied RGBA (a deterministic integer box filter), and a
/// static mask blends the effect result with the pre-effect raster. The return
/// value is straight-alpha RGBA24 consumed by the shared sampling stage.
fn apply_effects(
    rgb: &[u8],
    width: usize,
    height: usize,
    effects: &[EffectSpec],
    preview_scale: f64,
    cancel: &dyn Fn() -> bool,
) -> Result<Vec<u8>, DecodeError> {
    let pixels = width
        .checked_mul(height)
        .ok_or_else(|| compositor_error("Effect raster size is not representable"))?;
    let working = pixels
        .checked_mul(8)
        .ok_or_else(|| compositor_error("Effect working set is not representable"))?;
    if working > MAX_CANVAS_WORKING_BYTES {
        return Err(compositor_error(
            "Effect working set exceeds the shared compositor budget",
        ));
    }
    if rgb.len() != pixels * 3 {
        return Err(compositor_error("Effect input is not tightly packed RGB24"));
    }
    let mut rgba = vec![0u8; pixels * 4];
    for index in 0..pixels {
        rgba[index * 4] = rgb[index * 3];
        rgba[index * 4 + 1] = rgb[index * 3 + 1];
        rgba[index * 4 + 2] = rgb[index * 3 + 2];
        rgba[index * 4 + 3] = 255;
    }
    for effect in effects {
        if effect.mask.is_some() {
            let before = rgba.clone();
            apply_one_effect(
                &mut rgba,
                width,
                height,
                effect,
                preview_scale,
                cancel,
            )?;
            blend_masked(
                &mut rgba,
                &before,
                width,
                height,
                effect.mask.as_ref(),
                cancel,
            )?;
        } else {
            apply_one_effect(&mut rgba, width, height, effect, preview_scale, cancel)?;
        }
    }
    Ok(rgba)
}

fn apply_one_effect(
    rgba: &mut Vec<u8>,
    width: usize,
    height: usize,
    effect: &EffectSpec,
    preview_scale: f64,
    cancel: &dyn Fn() -> bool,
) -> Result<(), DecodeError> {
    match effect.kind {
        EFFECT_CROP => {
            let left = rational_to_f64(effect.crop_left);
            let top = rational_to_f64(effect.crop_top);
            let right = 1.0 - rational_to_f64(effect.crop_right);
            let bottom = 1.0 - rational_to_f64(effect.crop_bottom);
            for y in 0..height {
                if y as u64 % CANVAS_CANCEL_CHECK_ROWS == 0 && cancel() {
                    return Err(DecodeError::Cancelled);
                }
                let ny = (y as f64 + 0.5) / height as f64;
                for x in 0..width {
                    let nx = (x as f64 + 0.5) / width as f64;
                    if nx < left || nx > right || ny < top || ny > bottom {
                        rgba[(y * width + x) * 4 + 3] = 0;
                    }
                }
            }
            Ok(())
        }
        EFFECT_BLUR => {
            // Contract §6.4 defines the blur radius in source display pixels.
            // A reduced preview raster has the same number of display pixels
            // divided by the preview scale, so the radius is projected by the
            // same factor and the blur radius on screen never changes with the
            // preview tier. Crop, mask, key and grade parameters are already
            // normalized to the source display rectangle and stay exact.
            let radius = rational_to_f64(effect.blur_radius) * preview_scale;
            if !radius.is_finite() || radius <= 0.0 {
                return Ok(());
            }
            let radius = radius.round() as usize;
            let blurred = blur_rgba(rgba, width, height, radius, cancel)?;
            *rgba = blurred;
            Ok(())
        }
        EFFECT_SHARPEN => {
            let amount = rational_to_f64(effect.sharpen_amount);
            if !amount.is_finite() || amount <= 0.0 {
                return Ok(());
            }
            let sharpened = sharpen_rgba(rgba, width, height, amount, cancel)?;
            *rgba = sharpened;
            Ok(())
        }
        EFFECT_CHROMA_KEY => apply_chroma_key(rgba, width, height, effect, cancel),
        _ => Err(compositor_error("Unsupported effect kind")),
    }
}

/// Explicit non-AI chroma key over the straight-alpha working raster.
///
/// Contract §6.4: the key runs in stack order on the display-oriented raster
/// after the Clip basic grade and creative LUT, so it measures the normalized
/// BT.709 RGB24 the shared compositor received. The measured distance is the
/// normalized Euclidean RGB distance (divided by `sqrt(3)`) between the pixel
/// and the exact user key color, both in `[0, 1]`. Alpha becomes `0` inside
/// `similarity`, ramps linearly across `feather`, and is left untouched above
/// the band. The resulting key alpha multiplies the alpha already present, so
/// a previous crop or key keeps its own transparency instead of being
/// resurrected. No color is guessed, no pixel is discarded silently, and the
/// straight RGB is kept so a later stage still sees the keyed source color.
fn apply_chroma_key(
    rgba: &mut [u8],
    width: usize,
    height: usize,
    effect: &EffectSpec,
    cancel: &dyn Fn() -> bool,
) -> Result<(), DecodeError> {
    let key = [
        rational_to_f64(effect.key_red),
        rational_to_f64(effect.key_green),
        rational_to_f64(effect.key_blue),
    ];
    let similarity = rational_to_f64(effect.key_similarity);
    let feather = rational_to_f64(effect.key_feather);
    if !key
        .iter()
        .all(|value| value.is_finite() && (0.0..=1.0).contains(value))
        || !similarity.is_finite()
        || !feather.is_finite()
        || !(0.0..=1.0).contains(&similarity)
        || !(0.0..=1.0).contains(&feather)
    {
        return Err(compositor_error(
            "Chroma key parameters must be finite and in [0, 1]",
        ));
    }
    for y in 0..height {
        if y as u64 % CANVAS_CANCEL_CHECK_ROWS == 0 && cancel() {
            return Err(DecodeError::Cancelled);
        }
        for x in 0..width {
            let offset = (y * width + x) * 4;
            let red = rgba[offset] as f64 / 255.0 - key[0];
            let green = rgba[offset + 1] as f64 / 255.0 - key[1];
            let blue = rgba[offset + 2] as f64 / 255.0 - key[2];
            let distance =
                ((red * red + green * green + blue * blue) / 3.0).sqrt();
            let key_alpha = if feather <= 0.0 {
                if distance <= similarity {
                    0.0
                } else {
                    1.0
                }
            } else {
                ((distance - similarity) / feather).clamp(0.0, 1.0)
            };
            if key_alpha >= 1.0 {
                continue;
            }
            let alpha = rgba[offset + 3] as f64 / 255.0;
            let resolved = (alpha * key_alpha * 255.0).round().clamp(0.0, 255.0);
            rgba[offset + 3] = resolved as u8;
        }
    }
    Ok(())
}

/// Separable deterministic integer box blur over premultiplied RGBA24.
fn blur_rgba(
    src: &[u8],
    width: usize,
    height: usize,
    radius: usize,
    cancel: &dyn Fn() -> bool,
) -> Result<Vec<u8>, DecodeError> {
    if radius == 0 || width == 0 || height == 0 {
        return Ok(src.to_vec());
    }
    let mut horizontal = vec![0u32; width * height * 4];
    for y in 0..height {
        if y as u64 % CANVAS_CANCEL_CHECK_ROWS == 0 && cancel() {
            return Err(DecodeError::Cancelled);
        }
        let mut sums = [0u64; 4];
        let mut count = 0u64;
        let hi = radius.min(width - 1);
        for x in 0..=hi {
            add_premultiplied(src, width, x, y, &mut sums);
            count += 1;
        }
        for x in 0..width {
            let out = (y * width + x) * 4;
            for channel in 0..4 {
                horizontal[out + channel] =
                    ((sums[channel] + count / 2) / count) as u32;
            }
            if x >= radius {
                remove_premultiplied(
                    src,
                    width,
                    x - radius,
                    y,
                    &mut sums,
                );
                count -= 1;
            }
            let add = x + radius + 1;
            if add < width {
                add_premultiplied(src, width, add, y, &mut sums);
                count += 1;
            }
        }
    }
    let mut output = vec![0u8; width * height * 4];
    for x in 0..width {
        if x as u64 % CANVAS_CANCEL_CHECK_ROWS == 0 && cancel() {
            return Err(DecodeError::Cancelled);
        }
        let mut sums = [0u64; 4];
        let mut count = 0u64;
        let hi = radius.min(height - 1);
        for y in 0..=hi {
            add_horizontal(&horizontal, width, x, y, &mut sums);
            count += 1;
        }
        for y in 0..height {
            let out = (y * width + x) * 4;
            for channel in 0..4 {
                let average = ((sums[channel] + count / 2) / count) as u32;
                output[out + channel] = average as u8;
            }
            let alpha = output[out + 3] as u32;
            for channel in 0..3 {
                let premultiplied = output[out + channel] as u32;
                output[out + channel] = if alpha == 0 {
                    0
                } else {
                    let straight = (premultiplied * 255 + alpha / 2) / alpha;
                    straight.min(255) as u8
                };
            }
            if y >= radius {
                remove_horizontal(
                    &horizontal,
                    width,
                    x,
                    y - radius,
                    &mut sums,
                );
                count -= 1;
            }
            let add = y + radius + 1;
            if add < height {
                add_horizontal(&horizontal, width, x, add, &mut sums);
                count += 1;
            }
        }
    }
    Ok(output)
}

#[inline]
fn premultiplied_components(src: &[u8], width: usize, x: usize, y: usize) -> [u64; 4] {
    let offset = (y * width + x) * 4;
    let alpha = src[offset + 3] as u64;
    [
        ((src[offset] as u64 * alpha + 127) / 255),
        ((src[offset + 1] as u64 * alpha + 127) / 255),
        ((src[offset + 2] as u64 * alpha + 127) / 255),
        alpha,
    ]
}

fn add_premultiplied(
    src: &[u8],
    width: usize,
    x: usize,
    y: usize,
    sums: &mut [u64; 4],
) {
    let values = premultiplied_components(src, width, x, y);
    for channel in 0..4 {
        sums[channel] += values[channel];
    }
}

fn remove_premultiplied(
    src: &[u8],
    width: usize,
    x: usize,
    y: usize,
    sums: &mut [u64; 4],
) {
    let values = premultiplied_components(src, width, x, y);
    for channel in 0..4 {
        sums[channel] -= values[channel];
    }
}

fn add_horizontal(
    buffer: &[u32],
    width: usize,
    x: usize,
    y: usize,
    sums: &mut [u64; 4],
) {
    let offset = (y * width + x) * 4;
    for channel in 0..4 {
        sums[channel] += buffer[offset + channel] as u64;
    }
}

fn remove_horizontal(
    buffer: &[u32],
    width: usize,
    x: usize,
    y: usize,
    sums: &mut [u64; 4],
) {
    let offset = (y * width + x) * 4;
    for channel in 0..4 {
        sums[channel] -= buffer[offset + channel] as u64;
    }
}

/// Deterministic 3x3 unsharp mask on premultiplied color.
fn sharpen_rgba(
    src: &[u8],
    width: usize,
    height: usize,
    amount: f64,
    cancel: &dyn Fn() -> bool,
) -> Result<Vec<u8>, DecodeError> {
    let mut output = vec![0u8; width * height * 4];
    for y in 0..height {
        if y as u64 % CANVAS_CANCEL_CHECK_ROWS == 0 && cancel() {
            return Err(DecodeError::Cancelled);
        }
        for x in 0..width {
            let mut sums = [0u64; 4];
            let mut count = 0u64;
            for ny in y.saturating_sub(1)..=(y + 1).min(height - 1) {
                for nx in x.saturating_sub(1)..=(x + 1).min(width - 1) {
                    let offset = (ny * width + nx) * 4;
                    let alpha = src[offset + 3] as u64;
                    sums[0] += (src[offset] as u64 * alpha + 127) / 255;
                    sums[1] += (src[offset + 1] as u64 * alpha + 127) / 255;
                    sums[2] += (src[offset + 2] as u64 * alpha + 127) / 255;
                    sums[3] += alpha;
                    count += 1;
                }
            }
            let offset = (y * width + x) * 4;
            output[offset + 3] = src[offset + 3];
            let average_alpha = sums[3] as f64 / count as f64;
            if average_alpha <= 0.0 {
                continue;
            }
            for channel in 0..3 {
                let average = (sums[channel] as f64 / count as f64) * 255.0
                    / average_alpha;
                let current = src[offset + channel] as f64;
                let value = (current + amount * (current - average))
                    .round()
                    .clamp(0.0, 255.0);
                output[offset + channel] = value as u8;
            }
        }
    }
    Ok(output)
}

/// Blend one effect result with the pre-effect raster using the static mask.
fn blend_masked(
    rgba: &mut [u8],
    before: &[u8],
    width: usize,
    height: usize,
    mask: Option<&MaskSpec>,
    cancel: &dyn Fn() -> bool,
) -> Result<(), DecodeError> {
    let Some(mask) = mask else {
        return Ok(());
    };
    for y in 0..height {
        if y as u64 % CANVAS_CANCEL_CHECK_ROWS == 0 && cancel() {
            return Err(DecodeError::Cancelled);
        }
        let ny = (y as f64 + 0.5) / height as f64;
        for x in 0..width {
            let nx = (x as f64 + 0.5) / width as f64;
            let alpha = mask_alpha(mask, nx, ny);
            if alpha >= 1.0 {
                continue;
            }
            let weight = (alpha * 255.0).round().clamp(0.0, 255.0) as u32;
            if weight == 0 {
                let offset = (y * width + x) * 4;
                rgba[offset..offset + 4]
                    .copy_from_slice(&before[offset..offset + 4]);
                continue;
            }
            let offset = (y * width + x) * 4;
            for channel in 0..4 {
                let original = before[offset + channel] as u32;
                let effected = rgba[offset + channel] as u32;
                rgba[offset + channel] =
                    ((original * (255 - weight) + effected * weight + 127) / 255)
                        as u8;
            }
        }
    }
    Ok(())
}

/// Normalized static mask coverage at one display raster pixel center.
fn mask_alpha(mask: &MaskSpec, nx: f64, ny: f64) -> f64 {
    let center_x = rational_to_f64(mask.center_x);
    let center_y = rational_to_f64(mask.center_y);
    let half_w = rational_to_f64(mask.width) / 2.0;
    let half_h = rational_to_f64(mask.height) / 2.0;
    if half_w <= 0.0 || half_h <= 0.0 {
        return 0.0;
    }
    let dx = (nx - center_x).abs() / half_w;
    let dy = (ny - center_y).abs() / half_h;
    let distance = match mask.shape {
        MASK_ELLIPSE => (dx * dx + dy * dy).sqrt(),
        _ => dx.max(dy),
    };
    let feather = rational_to_f64(mask.feather);
    let coverage = if feather <= 0.0 {
        if distance <= 1.0 { 1.0 } else { 0.0 }
    } else {
        ((1.0 - distance) / feather).clamp(0.0, 1.0)
    };
    if mask.invert {
        1.0 - coverage
    } else {
        coverage
    }
}

#[inline]
fn clamp_round_half_up(value: f64) -> u8 {
    let rounded = (value + 0.5).floor();
    if rounded <= 0.0 {
        0
    } else if rounded >= 255.0 {
        255
    } else {
        rounded as u8
    }
}

/// The source raster for a layer that maps 1:1 onto every canvas pixel.
///
/// Returns `None` unless the whole sampling chain is provably the identity:
/// the prepared raster has canvas dimensions with unit pixel aspect, the Clip
/// transform is an unrotated scaled-by-one placement at the canvas centre, the
/// layer is opaque and un-effected, and no blend or mirror applies. Under those
/// conditions every canvas pixel centre maps to exactly one source pixel with
/// zero interpolation weight, so copying the raster is the same pixels the
/// general path computes (and it keeps the layer opacity multiply exact).
fn identity_single_layer<'a>(
    prepared: &'a PreparedLayer<'_>,
    width: usize,
    _height: usize,
    center_x: f64,
    center_y: f64,
) -> Option<&'a [u8]> {
    if prepared.rgba.is_some()
        || prepared.blend_mode != BLEND_NORMAL
        || prepared.width != width
        || prepared.height != _height
        || prepared.par_x != 1.0
        || prepared.par_y != 1.0
        || prepared.scale != 1.0
        || prepared.cos != 1.0
        || prepared.sin != 0.0
        || prepared.clip_mirrored_horizontally
    {
        return None;
    }
    let expected_x = center_x + prepared.position_x;
    let expected_y = center_y + prepared.position_y;
    if prepared.source_center_x != expected_x || prepared.source_center_y != expected_y {
        return None;
    }
    let bytes = width * _height * 3;
    let source = prepared.payload.as_ref();
    if source.len() != bytes {
        return None;
    }
    Some(source)
}

fn compose_single_layer(
    prepared: &PreparedLayer<'_>,
    width: usize,
    height: usize,
    center_x: f64,
    center_y: f64,
    cancel: &dyn Fn() -> bool,
) -> Result<Vec<u8>, DecodeError> {
    let mut output = vec![0; width * height * 3];
    if prepared.opacity == 0.0 {
        return Ok(output);
    }
    if let Some(source) = identity_single_layer(prepared, width, height, center_x, center_y) {
        // Byte-exact shortcut for the common case: a canvas-sized layer at
        // scale 1, no rotation, no mirror and no PAR correction samples every
        // pixel centre exactly on itself with a zero-weight bilinear kernel,
        // so the general path only ever reproduces the source bytes.
        let row_bytes = width * 3;
        let opacity = prepared.opacity;
        render_row_bands(&mut output, row_bytes, cancel, |first_row, band, cancel| {
            if first_row as u64 % CANVAS_CANCEL_CHECK_ROWS == 0 && cancel() {
                return Err(DecodeError::Cancelled);
            }
            let start = first_row * row_bytes;
            if opacity == 1.0 {
                band.copy_from_slice(&source[start..start + band.len()]);
            } else {
                let len = band.len();
                let source_band = &source[start..start + len];
                for (target, value) in band.iter_mut().zip(source_band) {
                    *target = clamp_round_half_up(*value as f64 * opacity);
                }
            }
            Ok(())
        })?;
        return Ok(output);
    }
    if prepared.sin != 0.0 || prepared.cos != 1.0 {
        render_row_bands(&mut output, width * 3, cancel, |first_row, band, cancel| {
            for local_row in 0..band.len() / (width * 3) {
                let row = first_row + local_row;
                if row as u64 % CANVAS_CANCEL_CHECK_ROWS == 0 && cancel() {
                    return Err(DecodeError::Cancelled);
                }
                for column in 0..width {
                    let Some((coverage, color)) = sample_prepared(
                        prepared,
                        center_x,
                        center_y,
                        column as f64 + 0.5,
                        row as f64 + 0.5,
                    ) else {
                        continue;
                    };
                    let alpha = coverage * prepared.opacity;
                    let offset = (local_row * width + column) * 3;
                    for channel in 0..3 {
                        band[offset + channel] = clamp_round_half_up(color[channel] * alpha);
                    }
                }
            }
            Ok(())
        })?;
        return Ok(output);
    }
    // Axis-aligned geometry is separable. Reuse column coordinates without
    // changing the floating-point operation order used by sample_prepared.
    let columns: Vec<AxisColumn> = (0..width)
        .map(|x| {
            let delta = x as f64 + 0.5 - center_x - prepared.position_x;
            let source_x = if prepared.clip_mirrored_horizontally {
                prepared.display_extent_w
                    - (prepared.source_center_x + delta / prepared.scale)
            } else {
                prepared.source_center_x + delta / prepared.scale
            };
            let coordinate = source_x / prepared.par_x - 0.5;
            let floor = coordinate.floor();
            let fx = coordinate - floor;
            AxisColumn {
                x: coordinate,
                x0: floor as i64,
                fx,
                one_minus_fx: 1.0 - fx,
            }
        })
        .collect();
    // Exact halving in x and y is the common "4K source in a 1080p Project"
    // geometry. When every column has `fx == 0.5` and the row has `fy == 0.5`
    // the four canonical weights are all exactly 0.25, every product is exact,
    // and the canonical tap sum is a whole multiple of 0.25 that no
    // intermediate rounding can change, so the integer sum below is the same
    // value the reference formula produces.
    let uniform_half_x = columns.iter().all(|axis| axis.fx == 0.5);
    if prepared.rgba.is_none() {
        // Opaque display raster: the hot axis-aligned case. Every value below is
        // computed with the exact expressions of `sample_rgb_interior` and the
        // canonical `alpha = coverage * opacity` plus one final
        // `round_half_up`, so this loop produces the same pixels as the
        // reference path. Hoisting the per-column/per-row factors, reading each
        // source row band once and skipping the division when coverage is
        // exactly 1.0 only removes repeated work.
        let opacity = prepared.opacity;
        let source_width = prepared.width;
        let source_height = prepared.height;
        let source_row_bytes = source_width * 3;
        let source = prepared.payload.as_ref();
        let source_width_i64 = prepared.width as i64;
        render_row_bands(&mut output, width * 3, cancel, |first_row, band, cancel| {
            for local_row in 0..band.len() / (width * 3) {
                let row = first_row + local_row;
                if row as u64 % CANVAS_CANCEL_CHECK_ROWS == 0 && cancel() {
                    return Err(DecodeError::Cancelled);
                }
                let delta = row as f64 + 0.5 - center_y - prepared.position_y;
                let y = (prepared.source_center_y + delta / prepared.scale) / prepared.par_y
                    - 0.5;
                if y <= -1.0 || y >= prepared.height as f64 {
                    continue;
                }
                let y_floor = y.floor();
                let y0 = y_floor as i64;
                let fy = y - y_floor;
                let one_minus_fy = 1.0 - fy;
                let interior_row = y0 >= 0 && y0 + 1 < source_height as i64;
                let top_row = usize::try_from(y0)
                    .ok()
                    .map(|index| &source[index * source_row_bytes..]);
                let bottom_row = usize::try_from(y0 + 1)
                    .ok()
                    .map(|index| &source[index * source_row_bytes..]);
                let band_row = &mut band[local_row * width * 3..(local_row + 1) * width * 3];
                if uniform_half_x && fy == 0.5 && interior_row {
                    let top = top_row.expect("interior row has a top source band");
                    let bottom = bottom_row.expect("interior row has a bottom source band");
                    let alpha = opacity;
                    for (column, axis) in columns.iter().enumerate() {
                        if axis.x0 < 0 || axis.x0 + 1 >= source_width_i64 {
                            let Some((coverage, color)) =
                                sample_raster(prepared, axis.x, y)
                            else {
                                continue;
                            };
                            let alpha = coverage * opacity;
                            let offset = column * 3;
                            for channel in 0..3 {
                                band_row[offset + channel] =
                                    clamp_round_half_up(color[channel] * alpha);
                            }
                            continue;
                        }
                        let x0 = axis.x0 as usize;
                        let a = &top[x0 * 3..x0 * 3 + 6];
                        let b = &bottom[x0 * 3..x0 * 3 + 6];
                        let offset = column * 3;
                        for channel in 0..3 {
                            let quarters = a[channel] as u32
                                + a[channel + 3] as u32
                                + b[channel] as u32
                                + b[channel + 3] as u32;
                            let value = quarters as f64 * 0.25;
                            band_row[offset + channel] =
                                clamp_round_half_up(value * alpha);
                        }
                    }
                    continue;
                }
                for (column, axis) in columns.iter().enumerate() {
                    if axis.x <= -1.0 || axis.x >= prepared.width as f64 {
                        continue;
                    }
                    let offset = column * 3;
                    let interior = interior_row
                        && axis.x0 >= 0
                        && axis.x0 + 1 < source_width_i64;
                    if !interior {
                        let Some((coverage, color)) = sample_raster(prepared, axis.x, y)
                        else {
                            continue;
                        };
                        let alpha = coverage * opacity;
                        for channel in 0..3 {
                            band_row[offset + channel] =
                                clamp_round_half_up(color[channel] * alpha);
                        }
                        continue;
                    }
                    let x0 = axis.x0 as usize;
                    let top = top_row.expect("interior row has a top source band");
                    let bottom = bottom_row.expect("interior row has a bottom source band");
                    let a = &top[x0 * 3..x0 * 3 + 6];
                    let b = &bottom[x0 * 3..x0 * 3 + 6];
                    let w00 = axis.one_minus_fx * one_minus_fy;
                    let w10 = axis.fx * one_minus_fy;
                    let w01 = axis.one_minus_fx * fy;
                    let w11 = axis.fx * fy;
                    let coverage = ((w00 + w10) + w01) + w11;
                    let alpha = coverage * opacity;
                    if coverage == 1.0 {
                        // `sum / 1.0` is the identity in IEEE-754, so the
                        // canonical expression reduces to the tap sum here.
                        for channel in 0..3 {
                            let sum = w00 * a[channel] as f64
                                + w10 * a[channel + 3] as f64;
                            let sum = sum + w01 * b[channel] as f64;
                            let sum = sum + w11 * b[channel + 3] as f64;
                            band_row[offset + channel] =
                                clamp_round_half_up(sum * alpha);
                        }
                    } else {
                        for channel in 0..3 {
                            let sum = w00 * a[channel] as f64
                                + w10 * a[channel + 3] as f64;
                            let sum = sum + w01 * b[channel] as f64;
                            let color = (sum + w11 * b[channel + 3] as f64) / coverage;
                            band_row[offset + channel] =
                                clamp_round_half_up(color * alpha);
                        }
                    }
                }
            }
            Ok(())
        })?;
        return Ok(output);
    }
    render_row_bands(&mut output, width * 3, cancel, |first_row, band, cancel| {
        for local_row in 0..band.len() / (width * 3) {
            let row = first_row + local_row;
            if row as u64 % CANVAS_CANCEL_CHECK_ROWS == 0 && cancel() {
                return Err(DecodeError::Cancelled);
            }
            let delta = row as f64 + 0.5 - center_y - prepared.position_y;
            let y = (prepared.source_center_y + delta / prepared.scale) / prepared.par_y - 0.5;
            if y <= -1.0 || y >= prepared.height as f64 {
                continue;
            }
            let y0 = y.floor() as i64;
            let fy = y - y.floor();
            for (column, axis) in columns.iter().enumerate() {
                if axis.x <= -1.0 || axis.x >= prepared.width as f64 {
                    continue;
                }
                let sample = if axis.x0 >= 0
                    && y0 >= 0
                    && axis.x0 + 1 < prepared.width as i64
                    && y0 + 1 < prepared.height as i64
                {
                    match &prepared.rgba {
                        Some(rgba) => sample_rgba_interior(
                            rgba,
                            prepared.width,
                            axis.x0 as usize,
                            y0 as usize,
                            axis.fx,
                            fy,
                        ),
                        None => Some(sample_rgb_interior(
                            prepared,
                            axis.x0 as usize,
                            y0 as usize,
                            axis.fx,
                            fy,
                        )),
                    }
                } else {
                    sample_raster(prepared, axis.x, y)
                };
                let Some((coverage, color)) = sample else {
                    continue;
                };
                let alpha = coverage * prepared.opacity;
                let offset = (local_row * width + column) * 3;
                for channel in 0..3 {
                    band[offset + channel] = clamp_round_half_up(color[channel] * alpha);
                }
            }
        }
        Ok(())
    })?;
    Ok(output)
}

/// One precomputed axis-aligned output column.
///
/// `one_minus_fx` is the same `1.0 - fx` the canonical tap weights use, stored
/// once per column instead of once per output pixel.
struct AxisColumn {
    x: f64,
    x0: i64,
    fx: f64,
    one_minus_fx: f64,
}

/// Four fully in-bounds opaque RGB taps, in the canonical accumulation order.
#[inline]
fn sample_rgb_interior(
    prepared: &PreparedLayer<'_>,
    x: usize,
    y: usize,
    fx: f64,
    fy: f64,
) -> (f64, [f64; 3]) {
    let w00 = (1.0 - fx) * (1.0 - fy);
    let w10 = fx * (1.0 - fy);
    let w01 = (1.0 - fx) * fy;
    let w11 = fx * fy;
    let coverage = ((w00 + w10) + w01) + w11;
    let top = (y * prepared.width + x) * 3;
    let bottom = top + prepared.width * 3;
    let a = &prepared.payload[top..top + 6];
    let b = &prepared.payload[bottom..bottom + 6];
    let mut color = [0.0; 3];
    for channel in 0..3 {
        let sum = w00 * a[channel] as f64 + w10 * a[channel + 3] as f64;
        let sum = sum + w01 * b[channel] as f64;
        color[channel] = (sum + w11 * b[channel + 3] as f64) / coverage;
    }
    (coverage, color)
}

/// Effect output carries straight alpha; preserve its weighted coverage.
#[inline]
fn sample_rgba_interior(
    rgba: &[u8],
    width: usize,
    x: usize,
    y: usize,
    fx: f64,
    fy: f64,
) -> Option<(f64, [f64; 3])> {
    let top = (y * width + x) * 4;
    let bottom = top + width * 4;
    let a = &rgba[top..top + 8];
    let b = &rgba[bottom..bottom + 8];
    let w00 = (1.0 - fx) * (1.0 - fy) * (a[3] as f64 / 255.0);
    let w10 = fx * (1.0 - fy) * (a[7] as f64 / 255.0);
    let w01 = (1.0 - fx) * fy * (b[3] as f64 / 255.0);
    let w11 = fx * fy * (b[7] as f64 / 255.0);
    let coverage = ((w00 + w10) + w01) + w11;
    if coverage == 0.0 {
        return None;
    }
    let mut color = [0.0; 3];
    for channel in 0..3 {
        let sum = w00 * a[channel] as f64 + w10 * a[channel + 4] as f64;
        let sum = sum + w01 * b[channel] as f64;
        color[channel] = (sum + w11 * b[channel + 4] as f64) / coverage;
    }
    Some((coverage, color))
}

fn compose_layer(
    layer: &CompositorLayer,
    preview_scale: Rational,
    output_width: i64,
    output_height: i64,
    canvas_center_x: f64,
    canvas_center_y: f64,
    accumulator: &mut [f64],
    cancel: &dyn Fn() -> bool,
) -> Result<(), DecodeError> {
    let prepared = prepare_layer_scaled(layer, preview_scale, cancel)?;
    if prepared.opacity == 0.0 {
        return Ok(());
    }
    if prepared.rgba.is_none()
        && prepared.blend_mode == BLEND_NORMAL
        && prepared.width as i64 == output_width
        && prepared.height as i64 == output_height
        && prepared.par_x == 1.0
        && prepared.par_y == 1.0
        && prepared.position_x == 0.0
        && prepared.position_y == 0.0
        && prepared.scale == 1.0
        && prepared.cos == 1.0
        && prepared.sin == 0.0
        // A Clip-owned horizontal mirror makes a canvas-sized layer a flipped
        // picture, not an identity copy, so it must use the sampling path.
        && !prepared.clip_mirrored_horizontally
    {
        compose_identity_layer(
            &prepared.payload,
            output_width,
            output_height,
            prepared.opacity,
            accumulator,
            cancel,
        )?;
        return Ok(());
    }
    // Bilinear filtering has half a source pixel of support beyond each edge.
    // Visit only its transformed bounding rectangle; pixels outside have zero
    // coverage and cannot change the accumulator.
    let half_w = (prepared.display_extent_w + prepared.par_x) * prepared.scale / 2.0;
    let half_h = (prepared.display_extent_h + prepared.par_y) * prepared.scale / 2.0;
    let radius_x = prepared.cos.abs() * half_w + prepared.sin.abs() * half_h;
    let radius_y = prepared.sin.abs() * half_w + prepared.cos.abs() * half_h;
    let center_x = canvas_center_x + prepared.position_x;
    let center_y = canvas_center_y + prepared.position_y;
    let left = ((center_x - radius_x - 0.5).floor() as i64).clamp(0, output_width);
    let right = ((center_x + radius_x + 0.5).ceil() as i64).clamp(0, output_width);
    let top = ((center_y - radius_y - 0.5).floor() as i64).clamp(0, output_height);
    let bottom = ((center_y + radius_y + 0.5).ceil() as i64).clamp(0, output_height);
    render_row_bands(
        accumulator,
        output_width as usize * 4,
        cancel,
        |first_row, accumulator, cancel| {
            let band_rows = accumulator.len() / (output_width as usize * 4);
            for row in top.max(first_row as i64)..bottom.min((first_row + band_rows) as i64) {
                if row as u64 % CANVAS_CANCEL_CHECK_ROWS == 0 && cancel() {
                    return Err(DecodeError::Cancelled);
                }
                let pixel_y = row as f64 + 0.5;
                for column in left..right {
                    let pixel_x = column as f64 + 0.5;
                    let Some((coverage, color)) = sample_prepared(
                        &prepared,
                        canvas_center_x,
                        canvas_center_y,
                        pixel_x,
                        pixel_y,
                    ) else {
                        continue;
                    };
                    let alpha = coverage * prepared.opacity;
                    if alpha <= 0.0 {
                        continue;
                    }
                    let index =
                        ((row as usize - first_row) * output_width as usize + column as usize) * 4;
                    let backdrop_alpha = accumulator[index + 3];
                    let contribution = blended_source(
                        prepared.blend_mode,
                        if prepared.blend_mode == BLEND_NORMAL {
                            [0.0; 3]
                        } else {
                            straight_backdrop(accumulator, index, backdrop_alpha)
                        },
                        backdrop_alpha,
                        color,
                    );
                    for channel in 0..3 {
                        accumulator[index + channel] = accumulator[index + channel] * (1.0 - alpha)
                            + contribution[channel] * alpha;
                    }
                    accumulator[index + 3] = backdrop_alpha + alpha * (1.0 - backdrop_alpha);
                }
            }
            Ok(())
        },
    )
}

#[inline]
fn compose_identity_layer(
    payload: &[u8],
    output_width: i64,
    _output_height: i64,
    opacity: f64,
    accumulator: &mut [f64],
    cancel: &dyn Fn() -> bool,
) -> Result<(), DecodeError> {
    let width = output_width as usize;
    render_row_bands(
        accumulator,
        width * 4,
        cancel,
        |first_row, accumulator, cancel| {
            for local_row in 0..accumulator.len() / (width * 4) {
                let row = first_row + local_row;
                if row as u64 % CANVAS_CANCEL_CHECK_ROWS == 0 && cancel() {
                    return Err(DecodeError::Cancelled);
                }
                let row_start = row * width;
                for column in 0..width {
                    let index = (local_row * width + column) * 4;
                    let source_base = (row_start + column) * 3;
                    for channel in 0..3 {
                        let source = payload[source_base + channel] as f64;
                        accumulator[index + channel] =
                            accumulator[index + channel] * (1.0 - opacity) + source * opacity;
                    }
                    let backdrop_alpha = accumulator[index + 3];
                    accumulator[index + 3] = backdrop_alpha + opacity * (1.0 - backdrop_alpha);
                }
            }
            Ok(())
        },
    )
}

#[cfg(test)]
mod tests {
    use super::*;

    fn one() -> Rational {
        Rational::new(1, 1)
    }

    fn zero() -> Rational {
        Rational::new(0, 1)
    }

    fn never_cancel() -> impl Fn() -> bool {
        || false
    }

    fn solid(width: u32, height: u32, rgb: [u8; 3]) -> Vec<u8> {
        let mut payload = Vec::with_capacity((width * height * 3) as usize);
        for _ in 0..width * height {
            payload.extend_from_slice(&rgb);
        }
        payload
    }

    fn identity_layer(raster: Vec<u8>, width: u32, height: u32) -> CompositorLayer {
        CompositorLayer {
            raster,
            width,
            height,
            logical_width: None,
            logical_height: None,
            mirrored_horizontally: false,
            display_rotation_degrees_cw: 0,
            source_pixel_aspect: one(),
            position_x: zero(),
            position_y: zero(),
            scale: one(),
            rotation_degrees_cw: zero(),
            clip_mirrored_horizontally: false,
            opacity: one(),
            blend_mode: BLEND_NORMAL,
            group: NO_GROUP,
            mix_weight: one(),
            fade_color: None,
            effects: Vec::new(),
            grade: None,
            lut: None,
        }
    }

    fn chroma_key_effect(
        key: [Rational; 3],
        similarity: Rational,
        feather: Rational,
    ) -> EffectSpec {
        EffectSpec {
            kind: EFFECT_CHROMA_KEY,
            crop_left: zero(),
            crop_top: zero(),
            crop_right: zero(),
            crop_bottom: zero(),
            blur_radius: zero(),
            sharpen_amount: zero(),
            key_red: key[0],
            key_green: key[1],
            key_blue: key[2],
            key_similarity: similarity,
            key_feather: feather,
            mask: None,
        }
    }

    #[test]
    fn chroma_key_removes_the_key_color_and_keeps_the_foreground() {
        // 2x1 display raster: pure key green, then an opaque foreground red.
        let mut layer = identity_layer(vec![0, 255, 0, 255, 0, 0], 2, 1);
        layer.effects = vec![chroma_key_effect(
            [zero(), one(), zero()],
            Rational::new(1, 10),
            zero(),
        )];
        let output = compose_canvas_layers(2, 1, one(), &[layer], &never_cancel())
            .expect("chroma key compose");
        // The keyed pixel is transparent, so the program black shows through.
        assert_eq!(&output[0..3], &[0, 0, 0]);
        // The foreground is outside the tolerance band and stays intact.
        assert_eq!(&output[3..6], &[255, 0, 0]);
    }

    #[test]
    fn chroma_key_feather_ramps_alpha_monotonically() {
        // Four pixels at increasing RGB distance from the green key color.
        let mut layer = identity_layer(
            vec![
                0, 255, 0, // exact key color
                0, 255, 64, // slightly off the key color
                0, 255, 160, // in the middle of the ramp
                255, 0, 255, // far above the band
            ],
            4,
            1,
        );
        layer.effects = vec![chroma_key_effect(
            [zero(), one(), zero()],
            Rational::new(1, 10),
            Rational::new(4, 5),
        )];
        let output = compose_canvas_layers(4, 1, one(), &[layer], &never_cancel())
            .expect("feathered chroma key compose");
        let luma = |index: usize| output[index * 3 + 1] as u32;
        assert_eq!(luma(0), 0, "the exact key color must be fully removed");
        assert!(luma(1) < luma(2), "the ramp must grow with the distance");
        assert!(luma(2) < 255, "the middle of the ramp stays translucent");
        assert_eq!(
            &output[9..12],
            &[255, 0, 255],
            "the foreground above the band is untouched"
        );
    }

    #[test]
    fn chroma_key_runs_inside_the_ordered_stack_and_keeps_prior_alpha() {
        // 2x1 raster: key green, red. Crop keeps only the right half first, so
        // the left pixel is already transparent before the key runs.
        let mut layer = identity_layer(vec![0, 255, 0, 255, 0, 0], 2, 1);
        layer.effects = vec![
            EffectSpec {
                kind: EFFECT_CROP,
                crop_left: Rational::new(1, 2),
                crop_top: zero(),
                crop_right: zero(),
                crop_bottom: zero(),
                blur_radius: zero(),
                sharpen_amount: zero(),
                key_red: zero(),
                key_green: zero(),
                key_blue: zero(),
                key_similarity: zero(),
                key_feather: zero(),
                mask: None,
            },
            chroma_key_effect(
                [one(), zero(), zero()],
                Rational::new(1, 10),
                zero(),
            ),
        ];
        let output = compose_canvas_layers(2, 1, one(), &[layer], &never_cancel())
            .expect("stacked chroma key compose");
        // Crop already removed the left pixel; the key removes the right one.
        assert_eq!(&output[0..3], &[0, 0, 0]);
        assert_eq!(&output[3..6], &[0, 0, 0]);
    }

    fn identity_4x3() -> Vec<u8> {
        let mut payload = Vec::new();
        for y in 0..3u32 {
            for x in 0..4u32 {
                payload.push((x * 10 + y) as u8);
                payload.push((x + y * 10) as u8);
                payload.push(((x + y) * 7) as u8);
            }
        }
        payload
    }

    #[test]
    fn single_axis_matches_accumulated_composition_byte_for_byte() {
        let raster: Vec<u8> = (0..17 * 11 * 3)
            .map(|i| ((i * 73 + i / 7) % 256) as u8)
            .collect();
        for scale in [one(), Rational::new(3454561, 897645), Rational::new(2, 5)] {
            for opacity in [zero(), one(), Rational::new(7, 13)] {
                for par in [one(), Rational::new(4, 3)] {
                    for rotation in [0, 90, 180, 270] {
                        for position in [zero(), Rational::new(-19, 7), Rational::new(40, 1)] {
                            let mut layer = identity_layer(raster.clone(), 17, 11);
                            layer.scale = scale;
                            layer.opacity = opacity;
                            layer.source_pixel_aspect = par;
                            layer.position_x = position;
                            layer.position_y = Rational::new(3, 7);
                            layer.display_rotation_degrees_cw = rotation;
                            layer.mirrored_horizontally = true;
                            let optimized = compose_canvas_layers(
                                31, 27, par, &[layer.clone()], &never_cancel(),
                            ).unwrap();
                            // A one-member transition group uses the general
                            // accumulator with the same weight and pixels.
                            layer.group = 0;
                            let reference = compose_canvas_layers(
                                31, 27, par, &[layer], &never_cancel(),
                            ).unwrap();
                            assert_eq!(optimized, reference,
                                "scale={scale:?}, opacity={opacity:?}, par={par:?}, rotation={rotation}, position={position:?}");
                        }
                    }
                }
            }
        }
    }

    #[test]
    fn single_axis_polls_cancellation_during_output() {
        let layer = identity_layer(solid(8, 8, [71, 129, 255]), 8, 8);
        let polls = std::cell::Cell::new(0);
        let result = compose_canvas_layers(128, 128, one(), &[layer], &|| {
            polls.set(polls.get() + 1);
            polls.get() > 4
        });
        assert!(matches!(result, Err(DecodeError::Cancelled)));
    }

    #[test]
    fn single_axis_effects_match_accumulated_composition() {
        let crop = EffectSpec {
            kind: EFFECT_CROP,
            crop_left: Rational::new(1, 4),
            crop_top: Rational::new(1, 5),
            crop_right: zero(),
            crop_bottom: zero(),
            blur_radius: zero(),
            sharpen_amount: zero(),
            key_red: zero(),
            key_green: zero(),
            key_blue: zero(),
            key_similarity: zero(),
            key_feather: zero(),
            mask: None,
        };
        let blur = EffectSpec {
            kind: EFFECT_BLUR,
            blur_radius: Rational::new(2, 1),
            ..crop.clone()
        };
        let sharpen = EffectSpec {
            kind: EFFECT_SHARPEN,
            sharpen_amount: Rational::new(3, 2),
            ..crop.clone()
        };
        let masked = EffectSpec {
            mask: Some(MaskSpec {
                shape: MASK_ELLIPSE,
                center_x: Rational::new(1, 2),
                center_y: Rational::new(1, 2),
                width: Rational::new(3, 4),
                height: Rational::new(3, 4),
                feather: Rational::new(1, 5),
                invert: true,
            }),
            ..blur.clone()
        };
        for effects in [
            vec![crop.clone()], vec![blur.clone()], vec![sharpen.clone()],
            vec![crop.clone(), blur.clone()], vec![blur, crop.clone()],
            vec![crop, masked, sharpen],
        ] {
            for scale in [one(), Rational::new(3454561, 897645)] {
                for opacity in [one(), Rational::new(7, 13)] {
                    let raster = (0..17 * 11 * 3)
                        .map(|i| ((i * 73 + i / 7) % 256) as u8).collect();
                    let mut layer = identity_layer(raster, 17, 11);
                    layer.effects = effects.clone();
                    layer.scale = scale;
                    layer.opacity = opacity;
                    layer.position_x = Rational::new(-19, 7);
                    layer.position_y = Rational::new(3, 7);
                    let optimized = compose_canvas_layers(
                        47, 39, one(), &[layer.clone()], &never_cancel(),
                    ).unwrap();
                    layer.group = 0;
                    let reference = compose_canvas_layers(
                        47, 39, one(), &[layer], &never_cancel(),
                    ).unwrap();
                    assert_eq!(optimized, reference,
                        "effects={effects:?}, scale={scale:?}, opacity={opacity:?}");
                }
            }
        }
    }

    #[test]
    fn single_axis_far_outside_canvas_stays_black() {
        let mut layer = identity_layer(solid(1, 1, [255, 255, 255]), 1, 1);
        layer.scale = Rational::new(1, i64::MAX);
        layer.position_x = Rational::from_i64(i64::MIN);
        let output = compose_canvas_layers(
            8, 8, one(), &[layer], &never_cancel(),
        ).unwrap();
        assert_eq!(output, vec![0; 8 * 8 * 3]);
    }

    #[test]
    fn row_bands_preserve_absolute_rows_and_join_before_returning() {
        let stride = 769 * 3;
        let mut output = vec![usize::MAX; stride * 389];
        render_row_bands(&mut output, stride, &never_cancel(),
            |first_row, band, _| {
                for (local_row, row) in band.chunks_mut(stride).enumerate() {
                    row.fill(first_row + local_row);
                }
                Ok(())
            },
        ).unwrap();
        for (row, pixels) in output.chunks(stride).enumerate() {
            assert!(pixels.iter().all(|&value| value == row));
        }
    }

    #[test]
    fn row_workers_never_poll_the_callers_thread_affine_callback() {
        let caller = std::thread::current().id();
        let polls = std::cell::Cell::new(0);
        let mut output = vec![0u8; 1024 * 256 * 4];
        let result = render_row_bands(&mut output, 1024 * 4, &|| {
            assert_eq!(std::thread::current().id(), caller);
            polls.set(polls.get() + 1);
            polls.get() >= 2
        }, |_, band, cancel| {
            for row in band.chunks_mut(1024 * 4) {
                if cancel() {
                    return Err(DecodeError::Cancelled);
                }
                row.fill(7);
            }
            Ok(())
        });
        assert!(matches!(result, Err(DecodeError::Cancelled)));
    }

    #[test]
    fn large_rotated_single_layer_matches_general_accumulation() {
        let raster = (0..17 * 11 * 3)
            .map(|i| ((i * 73 + i / 7) % 256) as u8).collect();
        let mut layer = identity_layer(raster, 17, 11);
        layer.scale = Rational::new(31, 1);
        layer.rotation_degrees_cw = Rational::new(13, 7);
        layer.opacity = Rational::new(7, 13);
        for mode in [BLEND_NORMAL, BLEND_MULTIPLY, BLEND_SCREEN, BLEND_OVERLAY] {
            layer.blend_mode = mode;
            layer.group = NO_GROUP;
            let direct = compose_canvas_layers(
                769, 389, one(), &[layer.clone()], &never_cancel(),
            ).unwrap();
            layer.group = 0;
            let accumulated = compose_canvas_layers(
                769, 389, one(), &[layer.clone()], &never_cancel(),
            ).unwrap();
            assert_eq!(direct, accumulated);
        }
    }

    #[test]
    fn row_worker_failure_is_returned_after_all_workers_finish() {
        let finished = std::sync::atomic::AtomicUsize::new(0);
        let mut output = vec![0u8; 1024 * 256 * 4];
        let result = render_row_bands(
            &mut output, 1024 * 4, &never_cancel(), |first_row, _, _| {
                finished.fetch_add(1, std::sync::atomic::Ordering::SeqCst);
                if first_row == 0 {
                    Err(compositor_error("test row failure"))
                } else {
                    Ok(())
                }
            },
        );
        assert!(matches!(result, Err(DecodeError::ImageConversionFailed { .. })));
        let workers = std::thread::available_parallelism()
            .map(|value| value.get().clamp(1, MAX_ROW_WORKERS))
            .unwrap_or(1);
        assert_eq!(finished.load(std::sync::atomic::Ordering::SeqCst), workers);
    }

    #[test]
    fn identity_is_byte_exact() {
        let source = identity_4x3();
        let layer = identity_layer(source.clone(), 4, 3);
        let output = compose_canvas_layers(4, 3, one(), &[layer], &never_cancel())
            .expect("identity compose");
        assert_eq!(output, source);
    }

    /// One deterministic, non-symmetric raster so every tap position and every
    /// channel is distinguishable.
    fn scale_probe_raster(width: u32, height: u32) -> Vec<u8> {
        let mut payload = Vec::with_capacity((width * height * 3) as usize);
        for y in 0..height {
            for x in 0..width {
                payload.push(((x * 37 + y * 11) % 251) as u8);
                payload.push(((x * 13 + y * 29) % 241) as u8);
                payload.push(((x * 7 + y * 53) % 239) as u8);
            }
        }
        payload
    }

    /// The contract formula for the axis-aligned case, sampled by the generic
    /// per-pixel oracle instead of the optimized loop.
    ///
    /// `sample_prepared` is the unchanged canonical sampler: with `cos = 1` and
    /// `sin = 0` its inverse map reduces to exactly the axis-aligned
    /// expressions. Comparing against it proves that hoisting the per-column
    /// and per-row factors, reading each source row band once and skipping the
    /// division when `coverage == 1.0` produce the same bytes as the reference
    /// sampling path.
    fn reference_axis_aligned(
        prepared: &PreparedLayer<'_>,
        width: usize,
        height: usize,
        center_x: f64,
        center_y: f64,
    ) -> Vec<u8> {
        let mut output = vec![0u8; width * height * 3];
        if prepared.opacity == 0.0 {
            return output;
        }
        for row in 0..height {
            for column in 0..width {
                let Some((coverage, color)) = sample_prepared(
                    prepared,
                    center_x,
                    center_y,
                    column as f64 + 0.5,
                    row as f64 + 0.5,
                ) else {
                    continue;
                };
                let alpha = coverage * prepared.opacity;
                let offset = (row * width + column) * 3;
                for channel in 0..3 {
                    output[offset + channel] = clamp_round_half_up(color[channel] * alpha);
                }
            }
        }
        output
    }

    #[test]
    fn axis_aligned_scale_matches_the_reference_sampler() {
        let ratios = [
            (1, 2),
            (1, 3),
            (2, 3),
            (3, 7),
            (1, 1),
            (5, 4),
            (17, 13),
            (2, 1),
        ];
        let positions = [
            (0, 1),
            (1, 4),
            (-1, 4),
            (3, 2),
            (-5, 6),
            (-7, 3),
        ];
        let canvases = [(1, 1), (3, 2), (7, 5), (16, 9), (17, 11), (31, 17)];
        let sources = [(1, 1), (3, 2), (4, 4), (5, 3), (8, 6), (7, 5)];
        let aspects = [(1, 1), (2, 1), (1, 2), (5, 4)];
        let opacities = [(1, 1), (3, 4), (1, 2), (1, 3)];
        let mut cases = 0usize;
        let mut interior_cases = 0usize;
        for (source_width, source_height) in sources {
            let raster = scale_probe_raster(source_width, source_height);
            for (scale_num, scale_den) in ratios {
                for (position_num, position_den) in positions {
                    for (canvas_width, canvas_height) in canvases {
                        for (aspect_num, aspect_den) in aspects {
                            for (opacity_num, opacity_den) in opacities {
                                for mirrored in [false, true] {
                                    let mut layer = identity_layer(
                                        raster.clone(),
                                        source_width,
                                        source_height,
                                    );
                                    layer.scale = Rational::new(scale_num, scale_den);
                                    layer.position_x =
                                        Rational::new(position_num, position_den);
                                    layer.position_y = Rational::new(
                                        position_num * 3,
                                        position_den * 2,
                                    );
                                    layer.source_pixel_aspect =
                                        Rational::new(aspect_num, aspect_den);
                                    layer.opacity =
                                        Rational::new(opacity_num, opacity_den);
                                    layer.clip_mirrored_horizontally = mirrored;
                                    let prepared =
                                        prepare_layer(&layer, &never_cancel())
                                            .expect("prepare scale probe");
                                    let center_x = canvas_width as f64 / 2.0;
                                    let center_y = canvas_height as f64 / 2.0;
                                    let optimized = compose_single_layer(
                                        &prepared,
                                        canvas_width,
                                        canvas_height,
                                        center_x,
                                        center_y,
                                        &never_cancel(),
                                    )
                                    .expect("optimized compose");
                                    let reference = reference_axis_aligned(
                                        &prepared,
                                        canvas_width,
                                        canvas_height,
                                        center_x,
                                        center_y,
                                    );
                                    assert_eq!(
                                        optimized,
                                        reference,
                                        "axis-aligned mismatch: source {}x{}, \
                                         canvas {}x{}, scale {}/{}, position {}/{}, \
                                         aspect {}/{}, opacity {}/{}, mirror {}",
                                        source_width,
                                        source_height,
                                        canvas_width,
                                        canvas_height,
                                        scale_num,
                                        scale_den,
                                        position_num,
                                        position_den,
                                        aspect_num,
                                        aspect_den,
                                        opacity_num,
                                        opacity_den,
                                        mirrored,
                                    );
                                    cases += 1;
                                    if prepared.rgba.is_none() && !mirrored {
                                        interior_cases += 1;
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
        assert!(cases > 10_000, "expected a wide differential matrix");
        assert!(interior_cases > 2_000);
    }

    #[test]
    fn axis_aligned_scale_matches_the_reference_with_effects() {
        // The effected layer samples RGBA instead of the opaque raster, so the
        // same matrix must hold for the straight-alpha interior path too.
        for (canvas_width, canvas_height) in [(7, 5), (17, 11)] {
            for (scale_num, scale_den) in [(1, 2), (3, 7), (5, 4)] {
                let raster = scale_probe_raster(8, 6);
                let mut layer = identity_layer(raster, 8, 6);
                layer.scale = Rational::new(scale_num, scale_den);
                layer.position_x = Rational::new(1, 3);
                layer.opacity = Rational::new(3, 4);
                layer.effects = vec![chroma_key_effect(
                    [Rational::new(1, 5), Rational::new(2, 5), Rational::new(1, 10)],
                    Rational::new(1, 3),
                    Rational::new(1, 4),
                )];
                let prepared =
                    prepare_layer(&layer, &never_cancel()).expect("prepare effected probe");
                assert!(prepared.rgba.is_some());
                let center_x = canvas_width as f64 / 2.0;
                let center_y = canvas_height as f64 / 2.0;
                let optimized = compose_single_layer(
                    &prepared,
                    canvas_width,
                    canvas_height,
                    center_x,
                    center_y,
                    &never_cancel(),
                )
                .expect("optimized effected compose");
                let reference = reference_axis_aligned(
                    &prepared,
                    canvas_width,
                    canvas_height,
                    center_x,
                    center_y,
                );
                assert_eq!(optimized, reference);
            }
        }
    }

    #[test]
    fn uniform_half_scale_is_the_exact_quarter_sum() {
        // A 2x2 source placed in a 1x1 canvas at scale 1/2 samples every pixel
        // centre exactly between four source pixels: fx = fy = 0.5, so all four
        // canonical weights are exactly 0.25 and the canonical tap sum is a
        // whole multiple of 0.25 that no intermediate rounding can change.
        let raster = vec![
            10, 20, 30, 40, 50, 60, //
            70, 80, 90, 100, 110, 120,
        ];
        let mut layer = identity_layer(raster, 2, 2);
        layer.scale = Rational::new(1, 2);
        let output = compose_canvas_layers(1, 1, one(), &[layer], &never_cancel())
            .expect("uniform half scale");
        assert_eq!(output, vec![55, 65, 75]);
        // A sub-pixel offset leaves the uniform phase, so the general path must
        // stay in charge and still agree with the reference sampler.
        let mut shifted = identity_layer(
            vec![10, 20, 30, 40, 50, 60, 70, 80, 90, 100, 110, 120],
            2,
            2,
        );
        shifted.scale = Rational::new(1, 2);
        shifted.position_x = Rational::new(1, 5);
        let prepared = prepare_layer(&shifted, &never_cancel()).expect("prepare");
        let optimized = compose_single_layer(
            &prepared,
            1,
            1,
            0.5,
            0.5,
            &never_cancel(),
        )
        .expect("shifted compose");
        assert_eq!(
            optimized,
            reference_axis_aligned(&prepared, 1, 1, 0.5, 0.5)
        );
    }

    #[test]
    fn axis_aligned_opaque_loop_is_not_the_identity_copy() {
        // Guard the exit condition: whenever the layer is not an exact canvas
        // sized 1:1 placement, the fast copy must not claim the work.
        let mut layer = identity_layer(scale_probe_raster(8, 6), 8, 6);
        let prepared = prepare_layer(&layer, &never_cancel()).expect("prepare");
        assert!(identity_single_layer(&prepared, 8, 6, 4.0, 3.0).is_some());
        assert!(identity_single_layer(&prepared, 16, 12, 8.0, 6.0).is_none());
        layer.scale = Rational::new(1, 2);
        let prepared = prepare_layer(&layer, &never_cancel()).expect("prepare");
        assert!(identity_single_layer(&prepared, 8, 6, 4.0, 3.0).is_none());
    }

    #[test]
    fn single_layer_identity_gate_rejects_every_non_identity_mapping() {
        // The copy shortcut is only allowed when the sampling chain is provably
        // the identity; each of these changes one term of the mapping.
        fn selected(layer: CompositorLayer) -> bool {
            let prepared = prepare_layer(&layer, &never_cancel()).expect("prepare");
            identity_single_layer(&prepared, 4, 3, 2.0, 1.5).is_some()
        }
        assert!(selected(identity_layer(identity_4x3(), 4, 3)));
        let mut positioned = identity_layer(identity_4x3(), 4, 3);
        positioned.position_x = Rational::new(1, 4);
        assert!(!selected(positioned));
        let mut scaled = identity_layer(identity_4x3(), 4, 3);
        scaled.scale = Rational::new(1, 2);
        assert!(!selected(scaled));
        let mut par = identity_layer(identity_4x3(), 4, 3);
        par.source_pixel_aspect = Rational::new(2, 1);
        assert!(!selected(par));
        // A source-metadata mirror is already applied inside the prepared
        // display raster, so a canvas-sized placement of it is still a copy.
        let mut mirrored = identity_layer(identity_4x3(), 4, 3);
        mirrored.mirrored_horizontally = true;
        assert!(selected(mirrored));
        let mut clip_mirrored = identity_layer(identity_4x3(), 4, 3);
        clip_mirrored.clip_mirrored_horizontally = true;
        assert!(!selected(clip_mirrored));
        let mut rotated = identity_layer(identity_4x3(), 4, 3);
        rotated.rotation_degrees_cw = Rational::new(15, 1);
        assert!(!selected(rotated));
        let mut blended = identity_layer(identity_4x3(), 4, 3);
        blended.blend_mode = BLEND_MULTIPLY;
        assert!(!selected(blended));
        let mut sized = identity_layer(identity_4x3(), 4, 3);
        sized.scale = Rational::new(1, 1);
        sized.width = 4;
        sized.height = 3;
        let prepared = prepare_layer(&sized, &never_cancel()).expect("prepare");
        assert!(identity_single_layer(&prepared, 8, 6, 4.0, 3.0).is_none());
    }

    #[test]
    fn one_by_one_source_center_is_full_coverage() {
        let layer = identity_layer(vec![10, 20, 30], 1, 1);
        let canvas = compose_canvas_layers(1, 1, one(), &[layer], &never_cancel())
            .expect("1x1 compose");
        assert_eq!(&canvas[..], &[10, 20, 30]);
    }

    #[test]
    fn one_by_one_source_left_edge_has_partial_alpha() {
        let lower = identity_layer(solid(1, 1, [0, 0, 255]), 1, 1);
        // Position -1/4 puts the source center 1/4 px right of the canvas
        // center: q.x = -0.25, so only the in-bounds tap contributes fx = 0.75.
        let mut upper = identity_layer(vec![10, 20, 30], 1, 1);
        upper.position_x = Rational::new(-1, 4);
        let output = compose_canvas_layers(1, 1, one(), &[lower, upper], &never_cancel())
            .expect("edge alpha compose");
        // 25% blue + 75% (10,20,30) = (7.5, 15, 86.25) -> round_half_up.
        assert_eq!(&output[..], &[8, 15, 86]);
    }

    #[test]
    fn integer_translation_is_byte_exact_and_uncovered_is_black() {
        let source = identity_4x3();
        let mut layer = identity_layer(source.clone(), 4, 3);
        layer.position_x = Rational::new(2, 1);
        layer.position_y = Rational::new(1, 1);
        let output = compose_canvas_layers(4, 3, one(), &[layer], &never_cancel())
            .expect("translate compose");
        for y in 0..3usize {
            for x in 0..4usize {
                let target = (y * 4 + x) * 3;
                let source_x = x as i64 - 2;
                let source_y = y as i64 - 1;
                if (0..4).contains(&source_x) && (0..3).contains(&source_y) {
                    let offset = (source_y as usize * 4 + source_x as usize) * 3;
                    assert_eq!(&output[target..target + 3], &source[offset..offset + 3]);
                } else {
                    assert_eq!(&output[target..target + 3], &[0, 0, 0]);
                }
            }
        }
    }

    #[test]
    fn half_pixel_translation_rounds_half_up_and_keeps_edge_alpha() {
        // Source row of two pixels: black then white.
        let source = vec![0u8, 0, 0, 255, 255, 255];
        let mut layer = identity_layer(source, 2, 1);
        layer.position_x = Rational::new(1, 2);
        let output = compose_canvas_layers(2, 1, one(), &[layer], &never_cancel())
            .expect("half pixel compose");
        // Column 0: q.x = -1/2, x0 out of bounds, only x1 weight fx = 1/2,
        // coverage 1/2, sampled black.  On the black background it stays black.
        assert_eq!(&output[0..3], &[0, 0, 0]);
        // Column 1: q.x = 1/2, both taps, coverage 1, value 127.5 -> 128.
        assert_eq!(&output[3..6], &[128, 128, 128]);
    }

    #[test]
    fn edge_alpha_blends_with_lower_layer() {
        // Lower layer: solid blue over the canvas.
        let lower = identity_layer(solid(2, 1, [0, 0, 255]), 2, 1);
        // Upper layer: a single black pixel shifted -1/4 px, so its right edge
        // covers the first canvas pixel at 75% and the second at 25%.
        let mut upper = identity_layer(vec![0, 0, 0], 1, 1);
        upper.position_x = Rational::new(-1, 4);
        let output = compose_canvas_layers(2, 1, one(), &[lower, upper], &never_cancel())
            .expect("edge alpha compose");
        // Left pixel: 75% black over 25% blue.
        assert_eq!(&output[0..3], &[0, 0, 64]);
        // Right pixel: 25% black over 75% blue.
        assert_eq!(&output[3..6], &[0, 0, 191]);
    }

    #[test]
    fn multi_layer_normal_opacity_accumulates_bottom_to_top() {
        let lower = identity_layer(solid(1, 1, [0, 0, 200]), 1, 1);
        let mut upper = identity_layer(solid(1, 1, [100, 0, 0]), 1, 1);
        upper.opacity = Rational::new(1, 2);
        let output = compose_canvas_layers(1, 1, one(), &[lower, upper], &never_cancel())
            .expect("opacity compose");
        // A = lower * (1 - 0.5) + upper * 0.5 = (50, 0, 100).
        assert_eq!(&output[..], &[50, 0, 100]);
    }

    #[test]
    fn reused_accumulator_matches_fresh_composition_and_clears_old_pixels() {
        let mut scratch = Vec::new();
        let mut layer = identity_layer(solid(4, 4, [200, 100, 40]), 4, 4);
        layer.group = 0;
        for opacity in [Rational::new(1, 1), Rational::new(3, 4), Rational::new(0, 1)] {
            layer.opacity = opacity;
            let expected = compose_canvas_layers(4, 4, one(), &[layer.clone()], &never_cancel())
                .unwrap();
            let actual = compose_canvas_layers_with_scratch(
                4, 4, one(), &[layer.clone()], &never_cancel(), &mut scratch,
            ).unwrap();
            assert_eq!(actual, expected);
        }
        let empty = compose_canvas_layers_with_scratch(
            2, 2, one(), &[], &never_cancel(), &mut scratch,
        ).unwrap();
        assert_eq!(empty, vec![0; 12]);
        // Empty canvases need no accumulator. A later general composition
        // must still resize and clear the retained storage.
        let transparent = compose_canvas_layers_with_scratch(
            2, 2, one(), &[layer], &never_cancel(), &mut scratch,
        ).unwrap();
        assert_eq!(transparent, vec![0; 12]);
        assert_eq!(scratch.len(), 16);
        assert!(scratch.iter().all(|value| *value == 0.0));
    }

    #[test]
    fn opacity_accepts_non_unit_numerators() {
        let mut layer = identity_layer(solid(4, 4, [200, 100, 40]), 4, 4);
        layer.opacity = Rational::new(3, 4);
        let output = compose_canvas_layers(4, 4, one(), &[layer], &never_cancel())
            .expect("three quarter opacity");
        assert_eq!(output, solid(4, 4, [150, 75, 30]));
    }

    #[test]
    fn transition_group_uses_premultiplied_weighted_sum() {
        let mut left = identity_layer(solid(1, 1, [255, 0, 0]), 1, 1);
        left.group = 7;
        left.mix_weight = Rational::new(1, 2);
        let mut right = identity_layer(solid(1, 1, [0, 255, 0]), 1, 1);
        right.group = 7;
        right.mix_weight = Rational::new(1, 2);
        let output = compose_canvas_layers(
            1,
            1,
            one(),
            &[left, right],
            &never_cancel(),
        )
        .expect("weighted group compose");
        assert_eq!(&output[..], &[128, 128, 0]);
    }

    #[test]
    fn transition_group_weights_edge_alpha_once() {
        let mut red = identity_layer(solid(1, 1, [255, 0, 0]), 1, 1);
        red.group = 9;
        red.mix_weight = Rational::new(1, 2);
        red.position_x = Rational::new(-1, 4);
        let mut green = identity_layer(solid(1, 1, [0, 255, 0]), 1, 1);
        green.group = 9;
        green.mix_weight = Rational::new(1, 2);
        green.position_x = Rational::new(-1, 4);
        let mut bottom = identity_layer(solid(1, 1, [0, 0, 255]), 1, 1);
        bottom.group = NO_GROUP;
        let output = compose_canvas_layers(
            1,
            1,
            one(),
            &[bottom, red, green],
            &never_cancel(),
        )
        .expect("edge alpha group compose");
        assert_eq!(&output[..], &[96, 96, 64]);
    }

    #[test]
    fn fade_group_adds_complementary_solid_color() {
        let mut layer = identity_layer(solid(1, 1, [255, 255, 255]), 1, 1);
        layer.group = 11;
        layer.mix_weight = Rational::new(1, 2);
        layer.fade_color = Some([0, 0, 0]);
        let output = compose_canvas_layers(
            1,
            1,
            one(),
            &[layer],
            &never_cancel(),
        )
        .expect("fade group compose");
        assert_eq!(&output[..], &[128, 128, 128]);
    }

    #[test]
    fn quarter_turn_clip_rotation_uses_exact_geometry() {
        // A 1x1 source rotated 90 degrees stays a 1x1 dot at the same center.
        let mut layer = identity_layer(vec![40, 50, 60], 1, 1);
        layer.rotation_degrees_cw = Rational::new(90, 1);
        let output = compose_canvas_layers(1, 1, one(), &[layer], &never_cancel())
            .expect("rotated compose");
        assert_eq!(&output[..], &[40, 50, 60]);
    }

    #[test]
    fn display_rotation_applies_before_clip_transform() {
        // A 1x2 source: top black, bottom white.  A 90 degree display rotation
        // makes it a 2x1 raster (left black, right white) before compositing.
        let layer = CompositorLayer {
            raster: vec![0, 0, 0, 255, 255, 255],
            width: 1,
            height: 2,
            logical_width: None,
            logical_height: None,
            mirrored_horizontally: false,
            display_rotation_degrees_cw: 90,
            source_pixel_aspect: one(),
            position_x: zero(),
            position_y: zero(),
            scale: one(),
            rotation_degrees_cw: zero(),
            clip_mirrored_horizontally: false,
            opacity: one(),
            blend_mode: BLEND_NORMAL,
            group: NO_GROUP,
            mix_weight: one(),
            fade_color: None,
            effects: Vec::new(),
            grade: None,
            lut: None,
        };
        let output = compose_canvas_layers(2, 1, one(), &[layer], &never_cancel())
            .expect("display rotation compose");
        // Clockwise rotation puts the bottom (white) pixel on the left.
        assert_eq!(&output[0..3], &[255, 255, 255]);
        assert_eq!(&output[3..6], &[0, 0, 0]);
    }

    #[test]
    fn clip_mirror_flips_the_display_oriented_picture() {
        // 2x1 source: left black, right white at its original display size.
        let mut layer = identity_layer(vec![0, 0, 0, 255, 255, 255], 2, 1);
        layer.clip_mirrored_horizontally = true;
        let output = compose_canvas_layers(2, 1, one(), &[layer], &never_cancel())
            .expect("mirrored compose");
        // The mirror is about the source display rectangle centre, so the
        // picture flips in place (no negative scale and no geometry change).
        assert_eq!(&output[0..3], &[255, 255, 255]);
        assert_eq!(&output[3..6], &[0, 0, 0]);
    }

    #[test]
    fn clip_mirror_keeps_identity_and_toggle_restores_the_picture() {
        let raster = identity_4x3();
        let plain = identity_layer(raster.clone(), 4, 3);
        let mut mirrored = identity_layer(raster, 4, 3);
        mirrored.clip_mirrored_horizontally = true;
        let once = compose_canvas_layers(4, 3, one(), &[mirrored.clone()], &never_cancel())
            .expect("mirrored compose");
        let mut second = identity_layer(once, 4, 3);
        second.clip_mirrored_horizontally = true;
        let twice = compose_canvas_layers(4, 3, one(), &[second], &never_cancel())
            .expect("toggled back compose");
        let expected = compose_canvas_layers(4, 3, one(), &[plain], &never_cancel())
            .expect("plain compose");
        // Toggling the flag back restores the exact picture: the mirror is its
        // own inverse and never accumulates state.
        assert_eq!(twice, expected);
    }

    #[test]
    fn clip_mirror_runs_after_the_display_transform_and_effect_stack() {
        // 4x1 source with four distinct colours; Crop keeps the right half.
        let mut layer = identity_layer(
            vec![10, 0, 0, 20, 0, 0, 30, 0, 0, 40, 0, 0],
            4,
            1,
        );
        layer.effects = vec![EffectSpec {
            kind: EFFECT_CROP,
            crop_left: Rational::new(1, 2),
            crop_top: zero(),
            crop_right: zero(),
            crop_bottom: zero(),
            blur_radius: zero(),
            sharpen_amount: zero(),
            key_red: zero(),
            key_green: zero(),
            key_blue: zero(),
            key_similarity: zero(),
            key_feather: zero(),
            mask: None,
        }];
        layer.clip_mirrored_horizontally = true;
        let output = compose_canvas_layers(4, 1, one(), &[layer], &never_cancel())
            .expect("mirrored crop compose");
        // Crop keeps source x=2 (30) and x=3 (40) in source display space; the
        // mirror then places the effect result on the left half in reverse
        // order, so the stage order is effect stack -> mirror -> sampling.
        assert_eq!(&output[0..3], &[40, 0, 0]);
        assert_eq!(&output[3..6], &[30, 0, 0]);
        // The cropped-away half stays transparent (black canvas), not shifted.
        assert_eq!(&output[6..12], &[0, 0, 0, 0, 0, 0]);
    }

    #[test]
    fn mirrored_canvas_sized_layer_in_a_stack_is_not_an_identity_copy() {
        // Two canvas-sized layers: the upper one is mirrored. The multi-layer
        // accumulation path must not take the identity copy shortcut for it.
        let lower = identity_layer(solid(4, 1, [0, 0, 0]), 4, 1);
        let mut upper = identity_layer(
            vec![10, 0, 0, 20, 0, 0, 30, 0, 0, 40, 0, 0],
            4,
            1,
        );
        upper.clip_mirrored_horizontally = true;
        let output = compose_canvas_layers(4, 1, one(), &[lower, upper], &never_cancel())
            .expect("stacked mirrored compose");
        assert_eq!(&output[0..12], &[40, 0, 0, 30, 0, 0, 20, 0, 0, 10, 0, 0]);
    }

    #[test]
    fn clip_mirror_composes_with_display_rotation_and_source_par() {
        // 1x2 source: top black, bottom white; a 90 degree metadata rotation
        // makes a 2x1 raster (left white, right black) at PAR 2, and the clip
        // mirror flips that display raster horizontally.
        let mut layer = CompositorLayer {
            raster: vec![0, 0, 0, 255, 255, 255],
            width: 1,
            height: 2,
            logical_width: None,
            logical_height: None,
            mirrored_horizontally: false,
            display_rotation_degrees_cw: 90,
            source_pixel_aspect: Rational::new(2, 1),
            position_x: zero(),
            position_y: zero(),
            scale: one(),
            rotation_degrees_cw: zero(),
            clip_mirrored_horizontally: true,
            opacity: one(),
            blend_mode: BLEND_NORMAL,
            group: NO_GROUP,
            mix_weight: one(),
            fade_color: None,
            effects: Vec::new(),
            grade: None,
            lut: None,
        };
        let output = compose_canvas_layers(4, 1, one(), &[layer.clone()], &never_cancel())
            .expect("mirrored rotated compose");
        // The display-oriented raster is 2x1 (white, black) at display extent
        // 2x2 and the object is centred on the 4x1 canvas, so columns 1 and 2
        // are the two visible display columns. The clip mirror puts the white
        // display column on the right, i.e. canvas column 2.
        assert_eq!(&output[3..6], &[0, 0, 0]);
        assert_eq!(&output[6..9], &[255, 255, 255]);
        layer.clip_mirrored_horizontally = false;
        let plain = compose_canvas_layers(4, 1, one(), &[layer], &never_cancel())
            .expect("plain rotated compose");
        assert_eq!(&plain[3..6], &[255, 255, 255]);
        assert_eq!(&plain[6..9], &[0, 0, 0]);
    }

    fn blend_layer(
        raster: Vec<u8>,
        width: u32,
        height: u32,
        mode: u8,
    ) -> CompositorLayer {
        let mut layer = identity_layer(raster, width, height);
        layer.blend_mode = mode;
        layer
    }

    #[test]
    fn normal_blend_keeps_source_over() {
        let lower = identity_layer(solid(1, 1, [200, 100, 50]), 1, 1);
        let upper = blend_layer(solid(1, 1, [100, 200, 150]), 1, 1, BLEND_NORMAL);
        let output = compose_canvas_layers(1, 1, one(), &[lower, upper], &never_cancel())
            .expect("normal compose");
        assert_eq!(&output[..], &[100, 200, 150]);
    }

    #[test]
    fn multiply_multiplies_backdrop_and_source() {
        let lower = identity_layer(solid(1, 1, [200, 100, 50]), 1, 1);
        let upper = blend_layer(solid(1, 1, [100, 200, 150]), 1, 1, BLEND_MULTIPLY);
        let output = compose_canvas_layers(1, 1, one(), &[lower, upper], &never_cancel())
            .expect("multiply compose");
        // 200*100/255=78.43, 100*200/255=78.43, 50*150/255=29.41.
        assert_eq!(&output[..], &[78, 78, 29]);
    }

    #[test]
    fn screen_uses_inverted_multiply() {
        let lower = identity_layer(solid(1, 1, [200, 100, 50]), 1, 1);
        let upper = blend_layer(solid(1, 1, [100, 200, 150]), 1, 1, BLEND_SCREEN);
        let output = compose_canvas_layers(1, 1, one(), &[lower, upper], &never_cancel())
            .expect("screen compose");
        assert_eq!(&output[..], &[222, 222, 171]);
    }

    #[test]
    fn overlay_selects_branch_from_backdrop_channel() {
        let lower = identity_layer(solid(1, 1, [200, 100, 50]), 1, 1);
        let upper = blend_layer(solid(1, 1, [100, 200, 150]), 1, 1, BLEND_OVERLAY);
        let output = compose_canvas_layers(1, 1, one(), &[lower, upper], &never_cancel())
            .expect("overlay compose");
        // Bright backdrop -> screen, dark backdrop -> multiply.
        assert_eq!(&output[..], &[188, 157, 59]);
    }

    #[test]
    fn blend_respects_clip_opacity() {
        let lower = identity_layer(solid(1, 1, [200, 100, 50]), 1, 1);
        let mut upper = blend_layer(
            solid(1, 1, [100, 200, 150]),
            1,
            1,
            BLEND_MULTIPLY,
        );
        upper.opacity = Rational::new(1, 2);
        let output = compose_canvas_layers(1, 1, one(), &[lower, upper], &never_cancel())
            .expect("opacity blend compose");
        // (lower + multiply) / 2.
        assert_eq!(&output[..], &[139, 89, 40]);
    }

    #[test]
    fn blend_over_transparent_background_is_source() {
        let layer = blend_layer(vec![10, 20, 30], 1, 1, BLEND_MULTIPLY);
        let output = compose_canvas_layers(1, 1, one(), &[layer], &never_cancel())
            .expect("transparent backdrop compose");
        assert_eq!(&output[..], &[10, 20, 30]);
    }

    #[test]
    fn blend_keeps_edge_alpha_over_lower_layer() {
        let lower = identity_layer(solid(2, 1, [0, 0, 255]), 2, 1);
        let mut upper = blend_layer(
            vec![200, 200, 200],
            1,
            1,
            BLEND_MULTIPLY,
        );
        upper.position_x = Rational::new(-1, 4);
        let output = compose_canvas_layers(2, 1, one(), &[lower, upper], &never_cancel())
            .expect("edge alpha blend compose");
        // Multiply of (0,0,255) and (200,200,200) is (0,0,200); the edge alpha
        // then mixes it with the lower blue at 75% / 25%.
        assert_eq!(&output[0..3], &[0, 0, 214]);
        assert_eq!(&output[3..6], &[0, 0, 241]);
    }

    #[test]
    fn transition_group_blends_each_member_before_weighting() {
        let bottom = identity_layer(solid(1, 1, [128, 128, 128]), 1, 1);
        let mut white = blend_layer(
            solid(1, 1, [255, 255, 255]),
            1,
            1,
            BLEND_MULTIPLY,
        );
        white.group = 3;
        white.mix_weight = Rational::new(1, 2);
        let mut black = blend_layer(
            solid(1, 1, [0, 0, 0]),
            1,
            1,
            BLEND_MULTIPLY,
        );
        black.group = 3;
        black.mix_weight = Rational::new(1, 2);
        let output = compose_canvas_layers(
            1,
            1,
            one(),
            &[bottom, white, black],
            &never_cancel(),
        )
        .expect("group blend compose");
        assert_eq!(&output[..], &[64, 64, 64]);
    }

    #[test]
    fn zero_area_coverage_does_not_fill_black() {
        let layer = identity_layer(vec![255, 255, 255], 1, 1);
        let mut shifted = layer;
        shifted.position_x = Rational::new(10, 1);
        let output = compose_canvas_layers(2, 2, one(), &[shifted], &never_cancel())
            .expect("off canvas compose");
        assert!(output.iter().all(|value| *value == 0));
    }

    // ---- Preview raster scale (derived preview execution parameter) ----

    /// A source raster whose left half is red and right half is blue.
    fn half_red_half_blue(width: u32, height: u32) -> Vec<u8> {
        let mut payload = Vec::with_capacity((width * height * 3) as usize);
        for _row in 0..height {
            for column in 0..width {
                if column < width / 2 {
                    payload.extend_from_slice(&[255, 0, 0]);
                } else {
                    payload.extend_from_slice(&[0, 0, 255]);
                }
            }
        }
        payload
    }

    fn first_row_column(
        output: &[u8],
        width: u32,
        height: u32,
        predicate: impl Fn(u8, u8) -> bool,
    ) -> Option<u32> {
        let row = height / 2;
        for column in 0..width {
            let index = ((row * width + column) * 3) as usize;
            if predicate(output[index], output[index + 2]) {
                return Some(column);
            }
        }
        None
    }

    #[test]
    fn canvas_raster_size_scales_width_and_height_by_the_preview_ratio() {
        assert_eq!(
            canvas_raster_size_scaled(3840, 2160, one(), Rational::new(1, 2))
                .expect("half raster"),
            (1920, 1080)
        );
        assert_eq!(
            canvas_raster_size_scaled(3840, 2160, one(), Rational::new(1, 4))
                .expect("quarter raster"),
            (960, 540)
        );
        assert_eq!(
            canvas_raster_size_scaled(3840, 2160, one(), one()).expect("full raster"),
            (3840, 2160)
        );
        // A non-unit canvas pixel aspect applies before the scale, so the
        // canonical raster is always scaled by the same exact factor.
        assert_eq!(
            canvas_raster_size_scaled(720, 576, Rational::new(4, 3), Rational::new(1, 2))
                .expect("anamorphic half raster"),
            (480, 288)
        );
        assert!(
            canvas_raster_size_scaled(3840, 2160, one(), Rational::new(3, 2)).is_err()
        );
        assert!(
            canvas_raster_size_scaled(3840, 2160, one(), Rational::new(0, 1)).is_err()
        );
    }

    #[test]
    fn preview_scale_keeps_normalized_geometry() {
        // The full tier renders an 8x8 source into an 8x8 canvas; the 1/2 tier
        // decodes the same content as a 4x4 raster into a 4x4 canvas. Every
        // normalized boundary must agree.
        let full = compose_canvas_layers(
            8,
            8,
            one(),
            &[identity_layer(half_red_half_blue(8, 8), 8, 8)],
            &never_cancel(),
        )
        .expect("full raster compose");
        let half = compose_canvas_layers_scaled_with_scratch(
            8,
            8,
            one(),
            Rational::new(1, 2),
            &[identity_layer(half_red_half_blue(4, 4), 4, 4)],
            &never_cancel(),
            &mut Vec::new(),
        )
        .expect("half raster compose");
        assert_eq!(full.len(), 8 * 8 * 3);
        assert_eq!(half.len(), 4 * 4 * 3);
        let full_boundary =
            first_row_column(&full, 8, 8, |red, blue| red < 128 && blue > 128)
                .expect("blue region");
        let half_boundary =
            first_row_column(&half, 4, 4, |red, blue| red < 128 && blue > 128)
                .expect("blue region");
        assert_eq!(full_boundary, 4);
        assert_eq!(half_boundary, 2);

        // Clip position is a canvas-pixel quantity, so it projects by the same
        // factor: 1 px on a 1/2 raster is the same normalized offset as 2 px on
        // the full raster, and the red/blue boundary lands on the same
        // normalized x on both tiers.
        let mut full_shifted = identity_layer(half_red_half_blue(8, 8), 8, 8);
        full_shifted.position_x = Rational::new(2, 1);
        let mut half_shifted = identity_layer(half_red_half_blue(4, 4), 4, 4);
        half_shifted.position_x = Rational::new(1, 1);
        let full_out =
            compose_canvas_layers(8, 8, one(), &[full_shifted], &never_cancel())
                .expect("full shifted compose");
        let half_out = compose_canvas_layers_scaled_with_scratch(
            8,
            8,
            one(),
            Rational::new(1, 2),
            &[half_shifted],
            &never_cancel(),
            &mut Vec::new(),
        )
        .expect("half shifted compose");
        let full_blue = first_row_column(&full_out, 8, 8, |red, blue| {
            red < 128 && blue > 128
        })
        .expect("shifted blue region");
        let half_blue = first_row_column(&half_out, 4, 4, |red, blue| {
            red < 128 && blue > 128
        })
        .expect("shifted blue region");
        assert_eq!(full_blue, 6);
        assert_eq!(half_blue, 3);
    }

    fn blurred_edge_layer(width: u32, height: u32, radius: Rational) -> CompositorLayer {
        let mut layer = identity_layer(half_red_half_blue(width, height), width, height);
        layer.effects = vec![EffectSpec {
            kind: EFFECT_BLUR,
            crop_left: zero(),
            crop_top: zero(),
            crop_right: zero(),
            crop_bottom: zero(),
            blur_radius: radius,
            sharpen_amount: zero(),
            key_red: zero(),
            key_green: zero(),
            key_blue: zero(),
            key_similarity: zero(),
            key_feather: zero(),
            mask: None,
        }];
        layer
    }

    /// Count the columns whose middle-row colour is a blend of red and blue.
    fn blurred_transition_width(output: &[u8], width: u32, height: u32) -> usize {
        let row = height / 2;
        let mut count = 0;
        for column in 0..width {
            let index = ((row * width + column) * 3) as usize;
            let red = output[index];
            let blue = output[index + 2];
            if red > 0 && red < 255 && blue > 0 && blue < 255 {
                count += 1;
            }
        }
        count
    }

    #[test]
    fn preview_scale_projects_the_blur_radius_in_source_display_pixels() {
        // Contract §6.4 defines blur radius in source display pixels. A 1/2
        // preview raster halves the display pixel count, so radius 8 must blur
        // like radius 16 on the full raster: the visible blur is unchanged.
        let full = compose_canvas_layers(
            64,
            16,
            one(),
            &[blurred_edge_layer(64, 16, Rational::new(4, 1))],
            &never_cancel(),
        )
        .expect("full blur compose");
        let half = compose_canvas_layers_scaled_with_scratch(
            64,
            16,
            one(),
            Rational::new(1, 2),
            // The same Core effect value: radius 4 in source display pixels.
            &[blurred_edge_layer(32, 8, Rational::new(4, 1))],
            &never_cancel(),
            &mut Vec::new(),
        )
        .expect("half blur compose");
        let full_width = blurred_transition_width(&full, 64, 16);
        let half_width = blurred_transition_width(&half, 32, 8);
        assert!(full_width > 0);
        // The visible blur is unchanged, so the reduced transition spans half
        // the columns within the integer box-filter radius rounding.
        let expected = full_width as f64 / 2.0;
        assert!(
            (half_width as f64 - expected).abs() <= 1.0,
            "full {full_width} / half {half_width}"
        );
    }

    /// Inclusive bounding box of the pixels that differ from the canvas
    /// background, so a test can assert the *area the picture occupies* instead
    /// of only the output raster size.
    fn content_bbox(
        output: &[u8],
        width: u32,
        height: u32,
    ) -> Option<(u32, u32, u32, u32)> {
        let mut bounds: Option<(u32, u32, u32, u32)> = None;
        for y in 0..height {
            for x in 0..width {
                let index = ((y * width + x) * 3) as usize;
                if output[index] == 0 && output[index + 1] == 0 && output[index + 2] == 0 {
                    continue;
                }
                bounds = match bounds {
                    None => Some((x, y, x, y)),
                    Some((min_x, min_y, max_x, max_y)) => Some((
                        min_x.min(x),
                        min_y.min(y),
                        max_x.max(x),
                        max_y.max(y),
                    )),
                };
            }
        }
        bounds
    }

    fn compensated_proxy_layer(
        logical_width: u32,
        logical_height: u32,
        width: u32,
        height: u32,
        rgb: [u8; 3],
    ) -> CompositorLayer {
        let mut layer = identity_layer(solid(width, height, rgb), width, height);
        layer.logical_width = Some(logical_width);
        layer.logical_height = Some(logical_height);
        layer
    }

    #[test]
    fn smaller_decode_raster_keeps_the_program_display_rectangle() {
        // The Program places a 24x12 source on a 24x12 canvas at scale 1. A
        // verified proxy of the same media decodes at 8x4; its admitted logical
        // raster is still 24x12, so the picture must occupy the same rectangle
        // and not the proxy's own pixel size in the canvas centre.
        let original = identity_layer(solid(24, 12, [200, 40, 60]), 24, 12);
        let proxy = compensated_proxy_layer(24, 12, 8, 4, [200, 40, 60]);
        let original_out =
            compose_canvas_layers(24, 12, one(), &[original], &never_cancel())
                .expect("original compose");
        let proxy_out = compose_canvas_layers(24, 12, one(), &[proxy.clone()], &never_cancel())
            .expect("proxy compose");
        assert_eq!(content_bbox(&original_out, 24, 12), Some((0, 0, 23, 11)));
        assert_eq!(content_bbox(&proxy_out, 24, 12), Some((0, 0, 23, 11)));
        // Interior pixels are the same colour: the proxy is resampled, not
        // shrunk or brightened.
        let centre = ((6 * 24) + 12) * 3;
        for channel in 0..3 {
            let original_value = original_out[centre + channel] as i32;
            let proxy_value = proxy_out[centre + channel] as i32;
            assert!(
                (original_value - proxy_value).abs() <= 2,
                "channel {channel}: {original_value} vs {proxy_value}"
            );
        }
        // Without the admitted logical raster the same proxy really would be
        // drawn at its own raster size in the canvas centre: this is the defect
        // the compensation exists for, so the assertion above stays load-bearing.
        let mut uncompensated = proxy;
        uncompensated.logical_width = None;
        uncompensated.logical_height = None;
        let uncompensated_out =
            compose_canvas_layers(24, 12, one(), &[uncompensated], &never_cancel())
                .expect("uncompensated compose");
        assert_eq!(
            content_bbox(&uncompensated_out, 24, 12),
            Some((8, 4, 15, 7))
        );
    }

    #[test]
    fn decode_raster_ratios_are_applied_per_axis() {
        // The proxy raster rule fits one uniform scale and then floors each axis
        // to the encoder alignment, so the two axes need not carry the same
        // integer ratio. Compensating with one width ratio would leave the other
        // axis short.
        let original = identity_layer(solid(24, 12, [90, 160, 210]), 24, 12);
        let proxy = compensated_proxy_layer(24, 12, 7, 5, [90, 160, 210]);
        let original_out =
            compose_canvas_layers(24, 12, one(), &[original], &never_cancel())
                .expect("original compose");
        let proxy_out = compose_canvas_layers(24, 12, one(), &[proxy], &never_cancel())
            .expect("proxy compose");
        assert_eq!(content_bbox(&original_out, 24, 12), Some((0, 0, 23, 11)));
        assert_eq!(content_bbox(&proxy_out, 24, 12), Some((0, 0, 23, 11)));
    }

    #[test]
    fn logical_raster_composes_with_display_rotation_and_source_par() {
        // A 12x6 anamorphic source (PAR 2) displayed with a quarter turn keeps
        // its 6x24 display rectangle when it decodes from a 4x2 proxy.
        let mut original = identity_layer(solid(12, 6, [30, 200, 120]), 12, 6);
        original.display_rotation_degrees_cw = 90;
        original.source_pixel_aspect = Rational::new(2, 1);
        let mut proxy = compensated_proxy_layer(12, 6, 4, 2, [30, 200, 120]);
        proxy.display_rotation_degrees_cw = 90;
        proxy.source_pixel_aspect = Rational::new(2, 1);
        let original_out =
            compose_canvas_layers(6, 24, one(), &[original], &never_cancel())
                .expect("original compose");
        let proxy_out = compose_canvas_layers(6, 24, one(), &[proxy], &never_cancel())
            .expect("proxy compose");
        assert_eq!(content_bbox(&original_out, 6, 24), Some((0, 0, 5, 23)));
        assert_eq!(content_bbox(&proxy_out, 6, 24), Some((0, 0, 5, 23)));
    }

    #[test]
    fn blur_radius_follows_the_physical_decode_raster() {
        // The blur radius is a source display pixel quantity. A 1/2 proxy has
        // half the physical pixels per logical source display pixel, so the same
        // Core radius must blur twice as many proxy pixels to look unchanged.
        let original = blurred_edge_layer(64, 16, Rational::new(4, 1));
        let mut proxy = blurred_edge_layer(32, 8, Rational::new(4, 1));
        proxy.logical_width = Some(64);
        proxy.logical_height = Some(16);
        let original_out = compose_canvas_layers(64, 16, one(), &[original], &never_cancel())
            .expect("original blur compose");
        let proxy_out = compose_canvas_layers(64, 16, one(), &[proxy], &never_cancel())
            .expect("proxy blur compose");
        let original_width = blurred_transition_width(&original_out, 64, 16);
        let proxy_width = blurred_transition_width(&proxy_out, 64, 16);
        assert!(original_width > 0);
        assert!(
            (proxy_width as f64 - original_width as f64).abs() <= 2.0,
            "original {original_width} / proxy {proxy_width}"
        );
    }

    #[test]
    fn full_tier_is_byte_identical_to_the_unscaled_composition() {
        let layer = blurred_edge_layer(6, 4, Rational::new(2, 1));
        let canonical =
            compose_canvas_layers(6, 4, one(), &[layer.clone()], &never_cancel())
                .expect("canonical compose");
        let explicit = compose_canvas_layers_scaled_with_scratch(
            6,
            4,
            one(),
            one(),
            &[layer],
            &never_cancel(),
            &mut Vec::new(),
        )
        .expect("explicit full-tier compose");
        assert_eq!(canonical, explicit);
    }

    /// Bounding box (in normalized coordinates) of the red pixels.
    fn red_bounds(
        output: &[u8],
        width: u32,
        height: u32,
    ) -> (f64, f64, f64, f64) {
        let mut min_x = f64::MAX;
        let mut min_y = f64::MAX;
        let mut max_x = -1.0f64;
        let mut max_y = -1.0f64;
        for row in 0..height {
            for column in 0..width {
                let index = ((row * width + column) * 3) as usize;
                if output[index] > 128 && output[index + 2] < 128 {
                    let x = column as f64 / width as f64;
                    let y = row as f64 / height as f64;
                    min_x = min_x.min(x);
                    min_y = min_y.min(y);
                    max_x = max_x.max(x);
                    max_y = max_y.max(y);
                }
            }
        }
        (min_x, min_y, max_x, max_y)
    }

    #[test]
    fn preview_scale_keeps_rotated_and_masked_geometry() {
        // A 90-degree source display transform plus a static ellipse mask must
        // occupy the same normalized region on both tiers.
        let mut full_layer = identity_layer(half_red_half_blue(8, 4), 8, 4);
        full_layer.display_rotation_degrees_cw = 90;
        full_layer.effects = vec![EffectSpec {
            kind: EFFECT_BLUR,
            crop_left: zero(),
            crop_top: zero(),
            crop_right: zero(),
            crop_bottom: zero(),
            blur_radius: zero(),
            sharpen_amount: zero(),
            key_red: zero(),
            key_green: zero(),
            key_blue: zero(),
            key_similarity: zero(),
            key_feather: zero(),
            mask: Some(MaskSpec {
                shape: MASK_ELLIPSE,
                center_x: Rational::new(1, 2),
                center_y: Rational::new(1, 2),
                width: Rational::new(1, 2),
                height: Rational::new(1, 2),
                feather: Rational::new(1, 10),
                invert: false,
            }),
        }];
        let mut half_layer = identity_layer(half_red_half_blue(4, 2), 4, 2);
        half_layer.display_rotation_degrees_cw = 90;
        half_layer.effects = full_layer.effects.clone();

        let full = compose_canvas_layers(8, 8, one(), &[full_layer], &never_cancel())
            .expect("full rotated compose");
        let half = compose_canvas_layers_scaled_with_scratch(
            8,
            8,
            one(),
            Rational::new(1, 2),
            &[half_layer],
            &never_cancel(),
            &mut Vec::new(),
        )
        .expect("half rotated compose");
        let (fx0, fy0, fx1, fy1) = red_bounds(&full, 8, 8);
        let (hx0, hy0, hx1, hy1) = red_bounds(&half, 4, 4);
        // One reduced pixel is two full-tier pixels, so the normalized bounds
        // may differ by at most that sampling step.
        for (full_value, half_value) in [
            (fx0, hx0),
            (fy0, hy0),
            (fx1, hx1),
            (fy1, hy1),
        ] {
            assert!(
                (full_value - half_value).abs() <= 0.25 + 1e-9,
                "full {full_value} vs half {half_value}"
            );
        }
    }

    #[test]
    fn empty_canvas_keeps_the_scaled_raster_size() {
        let output = compose_canvas_layers_scaled_with_scratch(
            3840,
            2160,
            one(),
            Rational::new(1, 4),
            &[],
            &never_cancel(),
            &mut Vec::new(),
        )
        .expect("scaled empty canvas");
        assert_eq!(output.len(), 960 * 540 * 3);
        assert!(output.iter().all(|value| *value == 0));
    }
}
