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
    pub mirrored_horizontally: bool,
    pub display_rotation_degrees_cw: i64,
    pub source_pixel_aspect: Rational,
    pub position_x: Rational,
    pub position_y: Rational,
    pub scale: Rational,
    pub rotation_degrees_cw: Rational,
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
}

/// Closed static mask shape of one effect entry (Contract section 3.6).
pub const MASK_RECTANGLE: u8 = 0;
pub const MASK_ELLIPSE: u8 = 1;

/// Closed effect kind of one ordered Clip effect entry.
pub const EFFECT_CROP: u8 = 0;
pub const EFFECT_BLUR: u8 = 1;
pub const EFFECT_SHARPEN: u8 = 2;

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
    pub mask: Option<MaskSpec>,
}

impl EffectSpec {
    fn kind_is_valid(&self) -> bool {
        matches!(self.kind, EFFECT_CROP | EFFECT_BLUR | EFFECT_SHARPEN)
    }
}

/// One display-transformed layer plus its exact sampling geometry.
struct PreparedLayer {
    payload: Vec<u8>,
    rgba: Option<Vec<u8>>,
    width: usize,
    height: usize,
    par_x: f64,
    par_y: f64,
    source_center_x: f64,
    source_center_y: f64,
    position_x: f64,
    position_y: f64,
    scale: f64,
    cos: f64,
    sin: f64,
    opacity: f64,
    blend_mode: u8,
    display_extent_w: f64,
    display_extent_h: f64,
}

fn prepare_layer(
    layer: &CompositorLayer,
    cancel: &dyn Fn() -> bool,
) -> Result<PreparedLayer, DecodeError> {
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
        return Err(compositor_error("Effect kind must be crop, blur or sharpen"));
    }
    if let Some(grade) = &layer.grade {
        if !grade.is_valid() {
            return Err(compositor_error(
                "Clip color grade kernel is not finite or in range",
            ));
        }
    }
    let opacity = rational_to_f64(layer.opacity);
    let transformed;
    let (display_width, display_height, payload) =
        if !layer.mirrored_horizontally && layer.display_rotation_degrees_cw == 0 {
            (
                layer.width as usize,
                layer.height as usize,
                layer.raster.clone(),
            )
        } else {
            transformed = finalize_frame(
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
                transformed.payload,
            )
        };
    let source_par = rational_to_f64(layer.source_pixel_aspect);
    if !source_par.is_finite() || source_par <= 0.0 {
        return Err(compositor_error(
            "Source pixel aspect ratio must be finite and positive",
        ));
    }
    let quarter_turn = matches!(layer.display_rotation_degrees_cw, 90 | 270);
    let (display_extent_w, display_extent_h) = if quarter_turn {
        (display_width as f64, display_height as f64 * source_par)
    } else {
        (display_width as f64 * source_par, display_height as f64)
    };
    let (par_x, par_y) = if quarter_turn {
        (1.0, source_par)
    } else {
        (source_par, 1.0)
    };
    let source_center_x = display_extent_w / 2.0;
    let source_center_y = display_extent_h / 2.0;
    let position_x = rational_to_f64(layer.position_x);
    let position_y = rational_to_f64(layer.position_y);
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
    let graded;
    let graded_payload: &[u8] = match &layer.grade {
        Some(grade) if !grade.is_neutral() => {
            graded = apply_color_grade(
                &payload,
                display_width,
                display_height,
                grade,
                cancel,
            )?;
            &graded
        }
        _ => &payload,
    };
    let rgba = if layer.effects.is_empty() {
        None
    } else {
        Some(apply_effects(
            graded_payload,
            display_width,
            display_height,
            &layer.effects,
            cancel,
        )?)
    };
    Ok(PreparedLayer {
        payload: graded_payload.to_vec(),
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
fn sample_prepared(
    prepared: &PreparedLayer,
    canvas_center_x: f64,
    canvas_center_y: f64,
    pixel_x: f64,
    pixel_y: f64,
) -> Option<(f64, [f64; 3])> {
    let delta_x = pixel_x - canvas_center_x - prepared.position_x;
    let delta_y = pixel_y - canvas_center_y - prepared.position_y;
    let rotated_x = delta_x * prepared.cos + delta_y * prepared.sin;
    let rotated_y = -delta_x * prepared.sin + delta_y * prepared.cos;
    let source_x = prepared.source_center_x + rotated_x / prepared.scale;
    let source_y = prepared.source_center_y + rotated_y / prepared.scale;
    let raster_x = (source_x / prepared.par_x) - 0.5;
    let raster_y = (source_y / prepared.par_y) - 0.5;
    let x0 = raster_x.floor();
    let y0 = raster_y.floor();
    let fx = raster_x - x0;
    let fy = raster_y - y0;
    let x0i = x0 as i64;
    let y0i = y0 as i64;
    let x1i = x0i + 1;
    let y1i = y0i + 1;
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

impl PreparedLayer {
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

fn compose_group(
    members: &[CompositorLayer],
    prepared: &[PreparedLayer],
    output_width: i64,
    output_height: i64,
    canvas_center_x: f64,
    canvas_center_y: f64,
    accumulator: &mut [f64],
    cancel: &dyn Fn() -> bool,
) -> Result<(), DecodeError> {
    for row in 0..output_height {
        if row as u64 % CANVAS_CANCEL_CHECK_ROWS == 0 && cancel() {
            return Err(DecodeError::Cancelled);
        }
        let pixel_y = row as f64 + 0.5;
        let row_start = row as usize * output_width as usize * 4;
        for column in 0..output_width {
            let pixel_x = column as f64 + 0.5;
            let mut rgb = [0.0f64; 3];
            let mut alpha = 0.0f64;
            let backdrop_index = row_start + column as usize * 4;
            let backdrop_alpha = accumulator[backdrop_index + 3];
            let backdrop = straight_backdrop(
                accumulator,
                backdrop_index,
                backdrop_alpha,
            );
            for (layer, prepared_layer) in members.iter().zip(prepared.iter()) {
                let weight = rational_to_f64(layer.mix_weight);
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
                accumulator[index + 3] =
                    backdrop_alpha + alpha * (1.0 - backdrop_alpha);
            }
        }
    }
    Ok(())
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
    if canvas_width_pixels <= 0 || canvas_height_pixels <= 0 {
        return Err(compositor_error("Program canvas dimensions must be positive"));
    }
    if !canvas_pixel_aspect.is_positive() {
        return Err(compositor_error("Canvas pixel aspect ratio must be positive"));
    }
    let canvas_display_w = Rational::from_i64(canvas_width_pixels)
        .checked_mul(&canvas_pixel_aspect)
        .ok_or_else(|| compositor_error("Canvas display extent is not representable"))?;
    let output_width = canvas_display_w
        .checked_round_to_i64()
        .ok_or_else(|| compositor_error("Canvas width is not representable"))?;
    let output_height = canvas_height_pixels;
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
    if canvas_width_pixels <= 0 || canvas_height_pixels <= 0 {
        return Err(compositor_error("Program canvas dimensions must be positive"));
    }
    if !canvas_pixel_aspect.is_positive() {
        return Err(compositor_error("Canvas pixel aspect ratio must be positive"));
    }
    let canvas_display_w = Rational::from_i64(canvas_width_pixels)
        .checked_mul(&canvas_pixel_aspect)
        .ok_or_else(|| compositor_error("Canvas display extent is not representable"))?;
    let canvas_display_h = Rational::from_i64(canvas_height_pixels);
    let output_width = canvas_display_w
        .checked_round_to_i64()
        .ok_or_else(|| compositor_error("Canvas width is not representable"))?;
    let output_height = canvas_display_h
        .checked_round_to_i64()
        .ok_or_else(|| compositor_error("Canvas height is not representable"))?;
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
    if cancel() {
        return Err(DecodeError::Cancelled);
    }
    let canvas_center_x = rational_to_f64(canvas_display_w) / 2.0;
    let canvas_center_y = rational_to_f64(canvas_display_h) / 2.0;
    let par = rational_to_f64(canvas_pixel_aspect);
    if !par.is_finite() || par <= 0.0 {
        return Err(compositor_error(
            "Canvas pixel aspect ratio must be finite and positive",
        ));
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
                output_width,
                output_height,
                canvas_center_x,
                canvas_center_y,
                accumulator,
                cancel,
            )?;
        } else {
            let prepared: Vec<PreparedLayer> = members
                .iter()
                .map(|layer| prepare_layer(layer, cancel))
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
    for row in 0..output_height as usize {
        if row as u64 % CANVAS_CANCEL_CHECK_ROWS == 0 && cancel() {
            return Err(DecodeError::Cancelled);
        }
        let row_start = row * row_bytes;
        for column in 0..output_width as usize {
            let source = (row * output_width as usize + column) * 4;
            let target = row_start + column * 3;
            for channel in 0..3 {
                output[target + channel] =
                    clamp_round_half_up(accumulator[source + channel]);
            }
        }
    }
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
            apply_one_effect(&mut rgba, width, height, effect, cancel)?;
            blend_masked(
                &mut rgba,
                &before,
                width,
                height,
                effect.mask.as_ref(),
                cancel,
            )?;
        } else {
            apply_one_effect(&mut rgba, width, height, effect, cancel)?;
        }
    }
    Ok(rgba)
}

fn apply_one_effect(
    rgba: &mut Vec<u8>,
    width: usize,
    height: usize,
    effect: &EffectSpec,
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
            let radius = rational_to_f64(effect.blur_radius);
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
        _ => Err(compositor_error("Unsupported effect kind")),
    }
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

fn compose_layer(
    layer: &CompositorLayer,
    output_width: i64,
    output_height: i64,
    canvas_center_x: f64,
    canvas_center_y: f64,
    accumulator: &mut [f64],
    cancel: &dyn Fn() -> bool,
) -> Result<(), DecodeError> {
    let prepared = prepare_layer(layer, cancel)?;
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
    for row in top..bottom {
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
            let index = (row as usize * output_width as usize + column as usize) * 4;
            let backdrop_alpha = accumulator[index + 3];
            let contribution = blended_source(
                prepared.blend_mode,
                straight_backdrop(accumulator, index, backdrop_alpha),
                backdrop_alpha,
                color,
            );
            for channel in 0..3 {
                accumulator[index + channel] = accumulator[index + channel]
                    * (1.0 - alpha)
                    + contribution[channel] * alpha;
            }
            accumulator[index + 3] =
                backdrop_alpha + alpha * (1.0 - backdrop_alpha);
        }
    }
    Ok(())
}

#[inline]
fn compose_identity_layer(
    payload: &[u8],
    output_width: i64,
    output_height: i64,
    opacity: f64,
    accumulator: &mut [f64],
    cancel: &dyn Fn() -> bool,
) -> Result<(), DecodeError> {
    let width = output_width as usize;
    for row in 0..output_height as usize {
        if row as u64 % CANVAS_CANCEL_CHECK_ROWS == 0 && cancel() {
            return Err(DecodeError::Cancelled);
        }
        let row_start = row * width;
        for column in 0..width {
            let index = (row_start + column) * 4;
            let source_base = (row_start + column) * 3;
            for channel in 0..3 {
                let source = payload[source_base + channel] as f64;
                accumulator[index + channel] =
                    accumulator[index + channel] * (1.0 - opacity) + source * opacity;
            }
            let backdrop_alpha = accumulator[index + 3];
            accumulator[index + 3] =
                backdrop_alpha + opacity * (1.0 - backdrop_alpha);
        }
    }
    Ok(())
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
            mirrored_horizontally: false,
            display_rotation_degrees_cw: 0,
            source_pixel_aspect: one(),
            position_x: zero(),
            position_y: zero(),
            scale: one(),
            rotation_degrees_cw: zero(),
            opacity: one(),
            blend_mode: BLEND_NORMAL,
            group: NO_GROUP,
            mix_weight: one(),
            fade_color: None,
            effects: Vec::new(),
            grade: None,
        }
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
    fn identity_is_byte_exact() {
        let source = identity_4x3();
        let layer = identity_layer(source.clone(), 4, 3);
        let output = compose_canvas_layers(4, 3, one(), &[layer], &never_cancel())
            .expect("identity compose");
        assert_eq!(output, source);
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
        // The reusable accumulator now stores premultiplied RGB plus alpha.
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
            mirrored_horizontally: false,
            display_rotation_degrees_cw: 90,
            source_pixel_aspect: one(),
            position_x: zero(),
            position_y: zero(),
            scale: one(),
            rotation_degrees_cw: zero(),
            opacity: one(),
            blend_mode: BLEND_NORMAL,
            group: NO_GROUP,
            mix_weight: one(),
            fade_color: None,
            effects: Vec::new(),
            grade: None,
        };
        let output = compose_canvas_layers(2, 1, one(), &[layer], &never_cancel())
            .expect("display rotation compose");
        // Clockwise rotation puts the bottom (white) pixel on the left.
        assert_eq!(&output[0..3], &[255, 255, 255]);
        assert_eq!(&output[3..6], &[0, 0, 0]);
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
}
