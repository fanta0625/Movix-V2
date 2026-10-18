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
};
use crate::rational::Rational;
use crate::session::DecodeError;

/// Rows between cooperative cancellation checks during composition.
const CANVAS_CANCEL_CHECK_ROWS: u64 = 16;

/// Sentinel group for a plain layer: each such layer is its own group.
pub const NO_GROUP: u32 = u32::MAX;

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
}

/// One display-transformed layer plus its exact sampling geometry.
struct PreparedLayer {
    payload: Vec<u8>,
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
    Ok(PreparedLayer {
        payload,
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
        coverage += weight;
        let offset = y as usize * prepared.width * 3 + x as usize * 3;
        color[0] += weight * prepared.payload[offset] as f64;
        color[1] += weight * prepared.payload[offset + 1] as f64;
        color[2] += weight * prepared.payload[offset + 2] as f64;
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
        let row_start = row as usize * output_width as usize * 3;
        for column in 0..output_width {
            let pixel_x = column as f64 + 0.5;
            let mut rgb = [0.0f64; 3];
            let mut alpha = 0.0f64;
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
                    rgb[0] += color[0] * a * weight;
                    rgb[1] += color[1] * a * weight;
                    rgb[2] += color[2] * a * weight;
                    alpha += a * weight;
                }
            }
            if alpha > 0.0 {
                let index = row_start + column as usize * 3;
                for channel in 0..3 {
                    accumulator[index + channel] =
                        accumulator[index + channel] * (1.0 - alpha) + rgb[channel];
                }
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
    // Accumulator channels are `f64` and are rounded only once at the end.
    accumulator.resize(output_width as usize * output_height as usize * 3, 0.0);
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
        let start = row * row_bytes;
        for index in start..start + row_bytes {
            output[index] = clamp_round_half_up(accumulator[index]);
        }
    }
    Ok(output)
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
    let opacity = rational_to_f64(layer.opacity);
    if !(0.0..=1.0).contains(&opacity) {
        return Err(compositor_error("Clip opacity must be in [0, 1]"));
    }
    if opacity == 0.0 {
        return Ok(());
    }
    // Apply the Core display transform; the returned frame is the W' x H'
    // raster used by the source display extent and sampling.
    let transformed;
    let (display_width, display_height, display_payload) =
        if !layer.mirrored_horizontally && layer.display_rotation_degrees_cw == 0 {
            (layer.width as usize, layer.height as usize, layer.raster.as_slice())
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
                transformed.payload.as_slice(),
            )
        };
    let source_par = rational_to_f64(layer.source_pixel_aspect);
    if !source_par.is_finite() || source_par <= 0.0 {
        return Err(compositor_error(
            "Source pixel aspect ratio must be finite and positive",
        ));
    }
    // The source PAR applies exactly once to the pre-rotation horizontal axis,
    // which becomes the display height after a quarter turn (Contract §6.4).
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
    let inverse_scale = 1.0 / scale;
    let source_stride = display_width * 3;
    if display_width as i64 == output_width
        && display_height as i64 == output_height
        && source_par == 1.0
        && position_x == 0.0
        && position_y == 0.0
        && scale == 1.0
        && rotation == 0.0
    {
        compose_identity_layer(
            display_payload,
            output_width,
            output_height,
            opacity,
            accumulator,
            cancel,
        )?;
        return Ok(());
    }
    // Bilinear filtering has half a source pixel of support beyond each
    // edge. Visit only its transformed bounding rectangle; pixels outside
    // have zero coverage and cannot change the accumulator.
    let half_w = (display_extent_w + par_x) * scale / 2.0;
    let half_h = (display_extent_h + par_y) * scale / 2.0;
    let radius_x = cos.abs() * half_w + sin.abs() * half_h;
    let radius_y = sin.abs() * half_w + cos.abs() * half_h;
    let center_x = canvas_center_x + position_x;
    let center_y = canvas_center_y + position_y;
    let left = ((center_x - radius_x - 0.5).floor() as i64).clamp(0, output_width);
    let right = ((center_x + radius_x + 0.5).ceil() as i64).clamp(0, output_width);
    let top = ((center_y - radius_y - 0.5).floor() as i64).clamp(0, output_height);
    let bottom = ((center_y + radius_y + 0.5).ceil() as i64).clamp(0, output_height);
    for row in top..bottom {
        if row as u64 % CANVAS_CANCEL_CHECK_ROWS == 0 && cancel() {
            return Err(DecodeError::Cancelled);
        }
        let pixel_y = row as f64 + 0.5;
        let delta_y = pixel_y - canvas_center_y - position_y;
        for column in left..right {
            let pixel_x = column as f64 + 0.5;
            let delta_x = pixel_x - canvas_center_x - position_x;
            // Inverse Clip Transform: s = source_center + (1/scale) R(-θ) d.
            let rotated_x = delta_x * cos + delta_y * sin;
            let rotated_y = -delta_x * sin + delta_y * cos;
            let source_x = source_center_x + rotated_x * inverse_scale;
            let source_y = source_center_y + rotated_y * inverse_scale;
            let raster_x = (source_x / par_x) - 0.5;
            let raster_y = (source_y / par_y) - 0.5;
            let x0 = raster_x.floor();
            let y0 = raster_y.floor();
            let fx = raster_x - x0;
            let fy = raster_y - y0;
            let x0i = x0 as i64;
            let y0i = y0 as i64;
            let x1i = x0i + 1;
            let y1i = y0i + 1;
            // Fixed tap order: (x0,y0), (x1,y0), (x0,y1), (x1,y1).
            let w00 = (1.0 - fx) * (1.0 - fy);
            let w10 = fx * (1.0 - fy);
            let w01 = (1.0 - fx) * fy;
            let w11 = fx * fy;
            // Interior samples have full coverage. Keep the same tap and
            // arithmetic order as the edge path, without checking every
            // tap's bounds and weight for every pixel.
            if x0i >= 0 && y0i >= 0
                && x1i < display_width as i64 && y1i < display_height as i64
            {
                let a = y0i as usize * source_stride + x0i as usize * 3;
                let b = a + 3;
                let c = a + source_stride;
                let d = c + 3;
                let coverage = ((w00 + w10) + w01) + w11;
                let alpha = coverage * opacity;
                let index = (row as usize * output_width as usize + column as usize) * 3;
                for channel in 0..3 {
                    let color = ((w00 * display_payload[a + channel] as f64
                        + w10 * display_payload[b + channel] as f64)
                        + w01 * display_payload[c + channel] as f64)
                        + w11 * display_payload[d + channel] as f64;
                    accumulator[index + channel] = accumulator[index + channel]
                        * (1.0 - alpha) + (color / coverage) * alpha;
                }
                continue;
            }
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
                if x < 0 || y < 0 || x >= display_width as i64 || y >= display_height as i64 {
                    continue;
                }
                coverage += weight;
                let offset = y as usize * source_stride + x as usize * 3;
                color[0] += weight * display_payload[offset] as f64;
                color[1] += weight * display_payload[offset + 1] as f64;
                color[2] += weight * display_payload[offset + 2] as f64;
            }
            if coverage == 0.0 {
                continue;
            }
            let alpha = coverage * opacity;
            let index = (row as usize * output_width as usize + column as usize) * 3;
            for channel in 0..3 {
                let sampled = color[channel] / coverage;
                accumulator[index + channel] =
                    accumulator[index + channel] * (1.0 - alpha) + sampled * alpha;
            }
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
        let row_start = row * width * 3;
        for pixel in 0..width * 3 {
            let index = row_start + pixel;
            let source = payload[index] as f64;
            accumulator[index] = accumulator[index] * (1.0 - opacity) + source * opacity;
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
            group: NO_GROUP,
            mix_weight: one(),
            fade_color: None,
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
        assert_eq!(scratch.len(), 12);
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
            group: NO_GROUP,
            mix_weight: one(),
            fade_color: None,
        };
        let output = compose_canvas_layers(2, 1, one(), &[layer], &never_cancel())
            .expect("display rotation compose");
        // Clockwise rotation puts the bottom (white) pixel on the left.
        assert_eq!(&output[0..3], &[255, 255, 255]);
        assert_eq!(&output[3..6], &[0, 0, 0]);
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
