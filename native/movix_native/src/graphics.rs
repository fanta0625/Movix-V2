//! The shared Title / Lower Third / Graphic rasterizer.
//!
//! This module owns the physical graphics stage of Program rendering: it turns
//! already-resolved Core graphics objects (per-object Fade alpha, static shapes
//! and text blocks) into pixels on the display-oriented Program Canvas RGB24
//! raster. Preview and Export both reach it through the same `movix.media`
//! entry, so there is no second text layout, font selection or pixel algorithm.
//!
//! Text blocks are painted by `caption::paint_text_block`, the one cosmic-text
//! layout and glyph rasterizer; this module only resolves the object stacking
//! order, the object alpha coming from the documented Fade policy, and the
//! static rectangle / ellipse / solid color fills.
//!
//! Painting order of one object is: its static shapes (background first), then
//! its text blocks in payload order. Objects arrive already ordered by the
//! visible Timeline Track order, so the last object is painted last (on top).

use std::panic::{catch_unwind, AssertUnwindSafe};

use crate::caption::{
    blend_pixel, paint_text_block, with_runtime, CaptionColor, CaptionError,
    TextBlockSpec, CAPTION_CANVAS_INVALID,
};
use crate::executor::{MAX_CANVAS_DIMENSION, MAX_CANVAS_FRAME_BYTES};
use crate::rational::Rational;

/// One static shape of a graphics object or of a Title/Lower Third background.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct GraphicsShapeSpec {
    pub kind: GraphicsShapeKind,
    pub x_fraction: Rational,
    pub y_fraction: Rational,
    pub width_fraction: Rational,
    pub height_fraction: Rational,
    pub color: CaptionColor,
    pub opacity: Rational,
}

/// Closed shape set shared with Core `GraphicsShape`.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum GraphicsShapeKind {
    Rectangle,
    Ellipse,
    Solid,
}

impl GraphicsShapeKind {
    pub fn parse(value: &str) -> Option<Self> {
        match value {
            "rectangle" => Some(GraphicsShapeKind::Rectangle),
            "ellipse" => Some(GraphicsShapeKind::Ellipse),
            "solid" => Some(GraphicsShapeKind::Solid),
            _ => None,
        }
    }
}

/// One pre-rasterized straight-alpha RGBA image placed on the canvas.
///
/// The shared graphics stage never decodes or rasterises animation documents
/// itself: the controlled `movix.media` animation entry renders one exact
/// animation-local frame into `rgba`, and this stage only composites it with
/// the same object stacking order, Fade alpha and straight-alpha policy used by
/// Title/Lower Third/Graphic objects. `rgba` is tightly packed R, G, B, A with
/// straight (non-premultiplied) alpha.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct GraphicsRasterSpec {
    pub x_fraction: Rational,
    pub y_fraction: Rational,
    pub width_fraction: Rational,
    pub height_fraction: Rational,
    pub raster_width: u32,
    pub raster_height: u32,
    pub rgba: Vec<u8>,
}

/// One graphics object: Fade alpha, static shapes and text blocks.
#[derive(Debug, Clone, PartialEq)]
pub struct GraphicsObjectSpec {
    /// Object alpha resolved from the documented Fade policy for this frame.
    pub opacity: Rational,
    pub shapes: Vec<GraphicsShapeSpec>,
    pub texts: Vec<TextBlockSpec>,
    /// Pre-rasterized animation sticker frames, painted in payload order.
    pub rasters: Vec<GraphicsRasterSpec>,
}

/// One graphics paint request: every visible object, bottom to top.
#[derive(Debug, Clone, PartialEq, Default)]
pub struct GraphicsRenderRequest {
    pub objects: Vec<GraphicsObjectSpec>,
}

/// One successful graphics paint result.
#[derive(Debug, Clone, PartialEq, Eq, Default)]
pub struct GraphicsRenderReport {
    pub painted_objects: u32,
    pub used_fallback: bool,
    pub missing_glyphs: Vec<u32>,
}

fn fraction(value: &Rational, field: &str) -> Result<f64, CaptionError> {
    if value.den == 0 {
        return Err(CaptionError::new(
            CAPTION_CANVAS_INVALID,
            format!("{field} has a zero denominator"),
        ));
    }
    Ok(value.num as f64 / value.den as f64)
}

fn scale(value: &Rational, extent: u32) -> f64 {
    value.num as f64 * extent as f64 / value.den as f64
}

fn scaled_color(color: CaptionColor, opacity: f64) -> CaptionColor {
    let alpha = (color.alpha as f64 * opacity.clamp(0.0, 1.0)).round();
    CaptionColor {
        red: color.red,
        green: color.green,
        blue: color.blue,
        alpha: alpha.clamp(0.0, 255.0) as u8,
    }
}

fn scaled_block(block: &TextBlockSpec, opacity: f64) -> TextBlockSpec {
    let mut value = block.clone();
    value.style.color = scaled_color(value.style.color, opacity);
    value.style.outline.color = scaled_color(value.style.outline.color, opacity);
    value.style.shadow.color = scaled_color(value.style.shadow.color, opacity);
    value
}

/// Paint every graphics object over an existing tightly packed RGB24 canvas.
///
/// `rgb` must be `width * height * 3` bytes and is modified in place.
/// `allow_fallback` is the only switch that permits a missing glyph to be drawn
/// from a system fallback face (restricted preview only); Export never sets it.
pub fn paint_rgb24(
    rgb: &mut [u8],
    width: u32,
    height: u32,
    request: &GraphicsRenderRequest,
    allow_fallback: bool,
) -> Result<GraphicsRenderReport, CaptionError> {
    let expected = (width as usize)
        .checked_mul(height as usize)
        .and_then(|pixels| pixels.checked_mul(3))
        .ok_or_else(|| {
            CaptionError::new(
                CAPTION_CANVAS_INVALID,
                "RGB24 canvas size is not representable",
            )
        })?;
    if width == 0 || height == 0 {
        return Err(CaptionError::new(
            CAPTION_CANVAS_INVALID,
            "Graphics canvas dimensions must be positive",
        ));
    }
    if width > MAX_CANVAS_DIMENSION || height > MAX_CANVAS_DIMENSION {
        return Err(CaptionError::new(
            CAPTION_CANVAS_INVALID,
            format!(
                "Graphics canvas {width}x{height} exceeds the maximum supported \
                 dimension {MAX_CANVAS_DIMENSION}"
            ),
        ));
    }
    if rgb.len() != expected {
        return Err(CaptionError::new(
            CAPTION_CANVAS_INVALID,
            format!(
                "Graphics canvas must be tightly packed RGB24: expected \
                 {expected} bytes, got {}",
                rgb.len()
            ),
        ));
    }
    if expected > MAX_CANVAS_FRAME_BYTES {
        return Err(CaptionError::new(
            CAPTION_CANVAS_INVALID,
            format!(
                "Graphics canvas requires {expected} bytes, above the shared \
                 frame budget {MAX_CANVAS_FRAME_BYTES}"
            ),
        ));
    }
    catch_unwind(AssertUnwindSafe(|| {
        paint_with_runtime(rgb, width, height, request, allow_fallback)
    }))
    .unwrap_or_else(|_| {
        Err(CaptionError::new(
            CAPTION_CANVAS_INVALID,
            "Graphics layout or rasterization failed unexpectedly",
        ))
    })
}

fn paint_with_runtime(
    rgb: &mut [u8],
    width: u32,
    height: u32,
    request: &GraphicsRenderRequest,
    allow_fallback: bool,
) -> Result<GraphicsRenderReport, CaptionError> {
    let mut report = GraphicsRenderReport::default();
    for object in &request.objects {
        let opacity = fraction(&object.opacity, "graphics opacity")?;
        if opacity <= 0.0 {
            continue;
        }
        for shape in &object.shapes {
            paint_shape(rgb, width, height, shape, opacity)?;
        }
        for block in &object.texts {
            let scaled = scaled_block(block, opacity);
            let block_report = with_runtime(|runtime| {
                paint_text_block(runtime, rgb, width, height, &scaled, allow_fallback)
            })?;
            report.used_fallback |= block_report.used_fallback;
            for codepoint in block_report.missing_glyphs {
                if !report.missing_glyphs.contains(&codepoint) {
                    report.missing_glyphs.push(codepoint);
                }
            }
        }
        for raster in &object.rasters {
            paint_raster(rgb, width, height, raster, opacity)?;
        }
        report.painted_objects += 1;
    }
    report.missing_glyphs.sort_unstable();
    Ok(report)
}

fn paint_raster(
    rgb: &mut [u8],
    width: u32,
    height: u32,
    raster: &GraphicsRasterSpec,
    object_opacity: f64,
) -> Result<(), CaptionError> {
    if raster.raster_width == 0 || raster.raster_height == 0 {
        return Ok(());
    }
    let expected = (raster.raster_width as usize)
        .checked_mul(raster.raster_height as usize)
        .and_then(|pixels| pixels.checked_mul(4))
        .ok_or_else(|| {
            CaptionError::new(
                CAPTION_CANVAS_INVALID,
                "Graphics raster size is not representable",
            )
        })?;
    if raster.rgba.len() != expected {
        return Err(CaptionError::new(
            CAPTION_CANVAS_INVALID,
            format!(
                "Graphics raster must be tightly packed straight-alpha RGBA: \
                 expected {expected} bytes, got {}",
                raster.rgba.len()
            ),
        ));
    }
    let left = scale(&raster.x_fraction, width).floor();
    let top = scale(&raster.y_fraction, height).floor();
    let dest_width = scale(&raster.width_fraction, width).round();
    let dest_height = scale(&raster.height_fraction, height).round();
    if dest_width <= 0.0 || dest_height <= 0.0 {
        return Ok(());
    }
    let left = left as i64;
    let top = top as i64;
    let right = (left as f64 + dest_width).round() as i64;
    let bottom = (top as f64 + dest_height).round() as i64;
    let left = left.max(0);
    let top = top.max(0);
    let right = right.min(width as i64);
    let bottom = bottom.min(height as i64);
    if right <= left || bottom <= top {
        return Ok(());
    }
    let source_width = raster.raster_width as i64;
    let source_height = raster.raster_height as i64;
    let full_left = scale(&raster.x_fraction, width).floor() as i64;
    let full_top = scale(&raster.y_fraction, height).floor() as i64;
    let full_right = (full_left as f64 + dest_width).round() as i64;
    let full_bottom = (full_top as f64 + dest_height).round() as i64;
    let full_width = (full_right - full_left).max(1);
    let full_height = (full_bottom - full_top).max(1);
    let opacity = object_opacity.clamp(0.0, 1.0);

    for dest_y in top..bottom {
        let source_y = ((dest_y - full_top) * source_height / full_height)
            .clamp(0, source_height - 1) as usize;
        let row_source = source_y * raster.raster_width as usize;
        let row_dest = dest_y as usize * width as usize;
        for dest_x in left..right {
            let source_x = ((dest_x - full_left) * source_width / full_width)
                .clamp(0, source_width - 1) as usize;
            let source = (row_source + source_x) * 4;
            let alpha = (raster.rgba[source + 3] as f64 / 255.0) * opacity;
            if alpha <= 0.0 {
                continue;
            }
            let target = (row_dest + dest_x as usize) * 3;
            for channel in 0..3 {
                let value = raster.rgba[source + channel] as f64;
                let blended = value * alpha
                    + rgb[target + channel] as f64 * (1.0 - alpha);
                rgb[target + channel] = blended.round().clamp(0.0, 255.0) as u8;
            }
        }
    }
    Ok(())
}

fn paint_shape(
    rgb: &mut [u8],
    width: u32,
    height: u32,
    shape: &GraphicsShapeSpec,
    object_opacity: f64,
) -> Result<(), CaptionError> {
    let shape_opacity = fraction(&shape.opacity, "graphics shape opacity")?;
    let opacity = object_opacity * shape_opacity.clamp(0.0, 1.0);
    if opacity <= 0.0 {
        return Ok(());
    }
    let color = scaled_color(shape.color, opacity);
    if color.alpha == 0 {
        return Ok(());
    }
    let (left, top, right, bottom) = match shape.kind {
        GraphicsShapeKind::Solid => (0i64, 0i64, width as i64, height as i64),
        _ => {
            let left = scale(&shape.x_fraction, width).floor() as i64;
            let top = scale(&shape.y_fraction, height).floor() as i64;
            let right = (left as f64 + scale(&shape.width_fraction, width)).ceil() as i64;
            let bottom = (top as f64 + scale(&shape.height_fraction, height)).ceil() as i64;
            (left, top, right, bottom)
        }
    };
    let left = left.max(0);
    let top = top.max(0);
    let right = right.min(width as i64);
    let bottom = bottom.min(height as i64);
    if right <= left || bottom <= top {
        return Ok(());
    }
    let region_width = (right - left) as usize;
    let region_height = (bottom - top) as usize;
    let mut accumulator = vec![0.0f32; region_width * region_height * 3];
    for row in 0..region_height {
        let source_row = (top as usize + row) * width as usize + left as usize;
        for column in 0..region_width {
            let source = (source_row + column) * 3;
            let target = (row * region_width + column) * 3;
            accumulator[target] = rgb[source] as f32;
            accumulator[target + 1] = rgb[source + 1] as f32;
            accumulator[target + 2] = rgb[source + 2] as f32;
        }
    }
    if shape.kind == GraphicsShapeKind::Ellipse {
        let center_x = region_width as f64 / 2.0;
        let center_y = region_height as f64 / 2.0;
        let radius_x = (region_width as f64 / 2.0).max(0.5);
        let radius_y = (region_height as f64 / 2.0).max(0.5);
        for y in 0..region_height {
            for x in 0..region_width {
                let dx = (x as f64 + 0.5 - center_x) / radius_x;
                let dy = (y as f64 + 0.5 - center_y) / radius_y;
                if dx * dx + dy * dy > 1.0 {
                    continue;
                }
                blend_pixel(&mut accumulator, y * region_width + x, color, 255);
            }
        }
    } else {
        for index in 0..region_width * region_height {
            blend_pixel(&mut accumulator, index, color, 255);
        }
    }
    for row in 0..region_height {
        let target_row = (top as usize + row) * width as usize + left as usize;
        for column in 0..region_width {
            let source = (row * region_width + column) * 3;
            let target = (target_row + column) * 3;
            rgb[target] = crate::caption::round_half_up(accumulator[source]);
            rgb[target + 1] = crate::caption::round_half_up(accumulator[source + 1]);
            rgb[target + 2] = crate::caption::round_half_up(accumulator[source + 2]);
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::caption::{
        font_families, CaptionAlignment, CaptionBackgroundSpec, CaptionFontSpec,
        CaptionOutlineSpec, CaptionShadowSpec, CaptionStyleSpec,
    };

    fn fraction_value(num: i64, den: i64) -> Rational {
        Rational::new(num, den)
    }

    fn color(red: u8, green: u8, blue: u8, alpha: u8) -> CaptionColor {
        CaptionColor {
            red,
            green,
            blue,
            alpha,
        }
    }

    fn first_family() -> Option<String> {
        let families = font_families();
        for candidate in ["Arial", "Segoe UI", "Calibri", "DejaVu Sans"] {
            if families
                .iter()
                .any(|family| family.eq_ignore_ascii_case(candidate))
            {
                return Some(candidate.to_string());
            }
        }
        families.first().cloned()
    }

    fn text_block(family: &str, text: &str) -> TextBlockSpec {
        TextBlockSpec {
            text: text.to_string(),
            style: CaptionStyleSpec {
                font: CaptionFontSpec {
                    family: family.to_string(),
                    weight: 400,
                    italic: false,
                },
                size_fraction: fraction_value(1, 10),
                color: color(255, 255, 255, 255),
                alignment: CaptionAlignment::Center,
                outline: CaptionOutlineSpec {
                    enabled: false,
                    width_fraction: fraction_value(1, 500),
                    color: color(0, 0, 0, 255),
                },
                shadow: CaptionShadowSpec {
                    enabled: false,
                    offset_x_fraction: fraction_value(0, 1),
                    offset_y_fraction: fraction_value(0, 1),
                    color: color(0, 0, 0, 0),
                },
                background: CaptionBackgroundSpec {
                    enabled: false,
                    color: color(0, 0, 0, 0),
                    padding_fraction: fraction_value(0, 1),
                },
                position_x_fraction: fraction_value(1, 2),
                position_y_fraction: fraction_value(1, 2),
                max_width_fraction: fraction_value(1, 1),
            },
            line_spacing: 1.2,
            letter_spacing: 0.0,
            reveal: None,
        }
    }

    fn rectangle_shape() -> GraphicsShapeSpec {
        GraphicsShapeSpec {
            kind: GraphicsShapeKind::Rectangle,
            x_fraction: fraction_value(1, 4),
            y_fraction: fraction_value(1, 4),
            width_fraction: fraction_value(1, 2),
            height_fraction: fraction_value(1, 2),
            color: color(200, 0, 0, 255),
            opacity: fraction_value(1, 1),
        }
    }

    fn pixel(rgb: &[u8], width: u32, x: u32, y: u32) -> (u8, u8, u8) {
        let offset = ((y * width + x) * 3) as usize;
        (rgb[offset], rgb[offset + 1], rgb[offset + 2])
    }

    #[test]
    fn rectangle_is_centered_and_opaque() {
        let mut rgb = vec![0u8; 64 * 64 * 3];
        let request = GraphicsRenderRequest {
            objects: vec![GraphicsObjectSpec {
                opacity: fraction_value(1, 1),
                shapes: vec![rectangle_shape()],
                texts: vec![],
                rasters: vec![],
            }],
        };
        let report = paint_rgb24(&mut rgb, 64, 64, &request, false).expect("paint");
        assert_eq!(report.painted_objects, 1);
        assert_eq!(pixel(&rgb, 64, 32, 32), (200, 0, 0));
        assert_eq!(pixel(&rgb, 64, 2, 2), (0, 0, 0));
    }

    #[test]
    fn solid_covers_the_whole_canvas() {
        let mut rgb = vec![0u8; 32 * 16 * 3];
        let request = GraphicsRenderRequest {
            objects: vec![GraphicsObjectSpec {
                opacity: fraction_value(1, 1),
                shapes: vec![GraphicsShapeSpec {
                    kind: GraphicsShapeKind::Solid,
                    x_fraction: fraction_value(0, 1),
                    y_fraction: fraction_value(0, 1),
                    width_fraction: fraction_value(1, 1),
                    height_fraction: fraction_value(1, 1),
                    color: color(0, 0, 255, 255),
                    opacity: fraction_value(1, 1),
                }],
                texts: vec![],
                rasters: vec![],
            }],
        };
        paint_rgb24(&mut rgb, 32, 16, &request, false).expect("paint");
        assert_eq!(pixel(&rgb, 32, 0, 0), (0, 0, 255));
        assert_eq!(pixel(&rgb, 32, 31, 15), (0, 0, 255));
    }

    #[test]
    fn ellipse_skips_the_corners() {
        let mut rgb = vec![0u8; 64 * 64 * 3];
        let request = GraphicsRenderRequest {
            objects: vec![GraphicsObjectSpec {
                opacity: fraction_value(1, 1),
                shapes: vec![GraphicsShapeSpec {
                    kind: GraphicsShapeKind::Ellipse,
                    ..rectangle_shape()
                }],
                texts: vec![],
                rasters: vec![],
            }],
        };
        paint_rgb24(&mut rgb, 64, 64, &request, false).expect("paint");
        assert_eq!(pixel(&rgb, 64, 32, 32), (200, 0, 0));
        assert_eq!(pixel(&rgb, 64, 16, 16), (0, 0, 0));
    }

    #[test]
    fn object_opacity_modulates_the_shape_alpha() {
        let mut rgb = vec![0u8; 64 * 64 * 3];
        let request = GraphicsRenderRequest {
            objects: vec![GraphicsObjectSpec {
                opacity: fraction_value(1, 2),
                shapes: vec![rectangle_shape()],
                texts: vec![],
                rasters: vec![],
            }],
        };
        paint_rgb24(&mut rgb, 64, 64, &request, false).expect("paint");
        let (red, green, blue) = pixel(&rgb, 64, 32, 32);
        assert_eq!(green, 0);
        assert_eq!(blue, 0);
        assert!((99..=101).contains(&red), "expected half alpha, got {red}");
    }

    #[test]
    fn text_is_painted_over_the_shape() {
        let Some(family) = first_family() else {
            return;
        };
        let mut rgb = vec![0u8; 128 * 128 * 3];
        let request = GraphicsRenderRequest {
            objects: vec![GraphicsObjectSpec {
                opacity: fraction_value(1, 1),
                shapes: vec![],
                texts: vec![text_block(&family, "Movix")],
                rasters: vec![],
            }],
        };
        let report = paint_rgb24(&mut rgb, 128, 128, &request, false).expect("paint");
        assert_eq!(report.painted_objects, 1);
        let mut bright = 0;
        for index in 0..128 * 128 {
            if rgb[index * 3] > 200 {
                bright += 1;
            }
        }
        assert!(bright > 0, "expected painted glyph pixels");
    }

    #[test]
    fn canvas_size_mismatch_is_a_typed_error() {
        let mut rgb = vec![0u8; 31];
        let request = GraphicsRenderRequest::default();
        let error = paint_rgb24(&mut rgb, 4, 4, &request, false).unwrap_err();
        assert_eq!(error.code, CAPTION_CANVAS_INVALID);
    }

    #[test]
    fn rendering_is_byte_deterministic() {
        let Some(family) = first_family() else {
            return;
        };
        let request = GraphicsRenderRequest {
            objects: vec![GraphicsObjectSpec {
                opacity: fraction_value(1, 1),
                shapes: vec![rectangle_shape()],
                texts: vec![text_block(&family, "Movix")],
                rasters: vec![],
            }],
        };
        let mut first = vec![0u8; 128 * 128 * 3];
        let mut second = vec![0u8; 128 * 128 * 3];
        paint_rgb24(&mut first, 128, 128, &request, false).expect("paint");
        paint_rgb24(&mut second, 128, 128, &request, false).expect("paint");
        assert_eq!(first, second);
    }
}
