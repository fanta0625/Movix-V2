//! The shared controlled Lottie (animation sticker) rasterizer.
//!
//! Final production consumer: the `movix.media` animation-rendering entry that
//! Program Preview and Export both call; reachable today only through
//! `cargo test`.
//! Next wiring gate: `movix.core` `AnimationResource`/`AnimationStickerObject`
//! + `Project JSON v0.16` + the `movix.media` wrapper (implementation step 2 of
//! [Titles / Graphics Contract §12]).  Until that gate lands, nothing outside
//! this module may import it and no Python surface is exported.
//! Deletion condition: only replaced if the accepted ThorVG decision in
//! [Titles / Graphics Contract §12] is superseded by a new accepted renderer.
//!
//! This module owns two things and nothing else:
//!
//! 1. the **controlled subset validator**: the document is inspected before a
//!    single byte reaches ThorVG.  Engine-level support is *not* the contract:
//!    a measured probe (see `tests/manual_smoke/2026-10-29-lottie-renderer-selection.md`)
//!    showed that ThorVG silently drops an image layer whose file is missing,
//!    so unsupported content must be rejected here, with a named feature token,
//!    instead of rendering an incomplete sticker;
//! 2. the **thin safe render primitive**: engine/bookkeeping lifetime, one
//!    offscreen canvas, exact frame selection and straight-alpha RGBA output.
//!
//! What it deliberately does not own: Program time mapping (which frame to show
//! is decided by Core), placement/opacity/Fade, file identity or lifetime
//! (Media), caching, and the composition of the returned RGBA onto the Program
//! Canvas (the shared graphics stage).  The animation's own playback clock is
//! never used: callers pass an absolute frame index.
//!
//! ThorVG is initialised once per process with `tvg_engine_init(0)`
//! (single-threaded, deterministic) and never terminated.  Every engine-touching
//! section is serialised by one process mutex: ThorVG 1.1.2 is not safe to
//! rasterise into two canvases from two threads at once (measured: parallel runs
//! of this module's suite produced a native access violation in 2 of 10 runs,
//! single-threaded runs were clean).  Callers may therefore call this module from
//! any thread; the frames are queued, not interleaved.  Each call owns its own
//! canvas, animation and target buffer.
//!
//! The module file is compiled into the extension from the first foundation
//! step, so its public items are exercised by `cargo test` only until the
//! wiring gate above lands.
#![allow(dead_code)]

use std::ffi::CString;
use std::sync::{Mutex, OnceLock};

use serde_json::{Map, Value};
use thorvg_sys::{
    tvg_animation_del, tvg_animation_get_picture, tvg_animation_new, tvg_animation_set_frame,
    tvg_canvas_add, tvg_canvas_destroy, tvg_canvas_draw, tvg_canvas_sync, tvg_canvas_update,
    tvg_engine_init, tvg_paint_ref, tvg_picture_load_data, tvg_picture_set_size,
    tvg_swcanvas_create, tvg_swcanvas_set_target, Tvg_Animation, Tvg_Canvas, Tvg_Colorspace,
    Tvg_Engine_Option, Tvg_Paint, Tvg_Result,
};

use crate::executor::{MAX_CANVAS_DIMENSION, MAX_CANVAS_FRAME_BYTES};
use crate::rational::Rational;

/// Stable error codes returned by this module.
pub const LOTTIE_RESOURCE_TOO_LARGE: &str = "lottie_resource_too_large";
pub const LOTTIE_METADATA_INVALID: &str = "lottie_metadata_invalid";
pub const LOTTIE_STRUCTURE_LIMIT: &str = "lottie_structure_limit";
pub const LOTTIE_FEATURE_UNSUPPORTED: &str = "lottie_feature_unsupported";
pub const LOTTIE_DOCUMENT_INVALID: &str = "lottie_document_invalid";
pub const LOTTIE_FRAME_OUT_OF_RANGE: &str = "lottie_frame_out_of_range";
pub const LOTTIE_OUTPUT_INVALID: &str = "lottie_output_invalid";
pub const LOTTIE_RENDER_FAILED: &str = "lottie_render_failed";

/// Maximum accepted document size.
pub const LOTTIE_RESOURCE_MAX_BYTES: usize = 8 * 1024 * 1024;
/// Maximum declared composition width/height.
pub const LOTTIE_MAX_SOURCE_DIMENSION: u32 = 4096;
/// Maximum declared frame rate numerator comparison bound (frames per second).
pub const LOTTIE_MAX_FRAME_RATE: i64 = 120;
/// Maximum declared frame count.
pub const LOTTIE_MAX_FRAME_COUNT: u32 = 100_000;
/// Maximum total layer count across the root composition and every pre-comp.
pub const LOTTIE_MAX_LAYERS: u32 = 512;
/// Maximum pre-composition nesting depth.
pub const LOTTIE_MAX_PRECOMP_DEPTH: u32 = 4;

/// Layer types accepted by the controlled subset.
///
/// `0` pre-composition, `1` solid, `3` null, `4` shape.  Image (`2`), text
/// (`5`), audio (`6`), image sequence (`13`) and any unknown type are rejected.
const SUPPORTED_LAYER_TYPES: [i64; 4] = [0, 1, 3, 4];

/// Shape item type tokens accepted by the controlled subset.
///
/// Group, rectangle, ellipse, polystar, path, gradient/solid fill, gradient
/// stroke, stroke, transform, trim path, repeater, merge path and "no style".
/// Anything else (pucker/bloat, twist, zig-zag, unknown) is rejected instead of
/// being silently dropped by the engine.
const SUPPORTED_SHAPE_TYPES: [&str; 14] = [
    "gr", "rc", "el", "sr", "sh", "fl", "gf", "gs", "st", "tr", "tm", "rp", "mm", "no",
];

/// The exact metadata of one accepted document.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct LottieInfo {
    /// Declared composition width in animation pixels.
    pub width: u32,
    /// Declared composition height in animation pixels.
    pub height: u32,
    /// Playable frame count (`op - ip`); frame indices are `0..frame_count`.
    pub frame_count: u32,
    /// Declared exact frame rate, parsed from the JSON number without float
    /// rounding (for example `29.97` becomes `2997/100`).
    pub frame_rate: Rational,
}

/// A typed rejection or render failure.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct LottieError {
    pub code: String,
    pub message: String,
    /// The rejected feature token for [`LOTTIE_FEATURE_UNSUPPORTED`].
    pub feature: Option<String>,
}

impl LottieError {
    pub fn new(code: &str, message: impl Into<String>) -> Self {
        LottieError {
            code: code.to_string(),
            message: message.into(),
            feature: None,
        }
    }

    fn unsupported(feature: &str, message: impl Into<String>) -> Self {
        LottieError {
            code: LOTTIE_FEATURE_UNSUPPORTED.to_string(),
            message: message.into(),
            feature: Some(feature.to_string()),
        }
    }
}

/// Exact rational value of a JSON number.
///
/// Integers stay integers; a fractional literal is parsed from its shortest
/// round-trip decimal text (`29.97` -> `2997/100`, `23.976` -> `2997/125`), so
/// the persisted frame rate never inherits binary floating point error.
/// Exponent notation is rejected: it is not emitted by Lottie exporters and
/// would make the exact value ambiguous.
fn rational_from_number(value: &Value) -> Option<Rational> {
    let number = value.as_number()?;
    if let Some(integer) = number.as_i64() {
        return Some(Rational::new(integer, 1));
    }
    if let Some(integer) = number.as_u64() {
        let integer = i64::try_from(integer).ok()?;
        return Some(Rational::new(integer, 1));
    }
    rational_from_decimal_text(&number.to_string())
}

fn rational_from_decimal_text(text: &str) -> Option<Rational> {
    if text.contains('e') || text.contains('E') {
        return None;
    }
    let (negative, magnitude) = match text.strip_prefix('-') {
        Some(rest) => (true, rest),
        None => (false, text),
    };
    let (integral, fractional) = match magnitude.split_once('.') {
        Some((integral, fractional)) => (integral, fractional),
        None => (magnitude, ""),
    };
    if integral.is_empty() && fractional.is_empty() {
        return None;
    }
    if !integral.chars().all(|digit| digit.is_ascii_digit())
        || !fractional.chars().all(|digit| digit.is_ascii_digit())
    {
        return None;
    }
    let mut digits = String::with_capacity(integral.len() + fractional.len());
    digits.push_str(if integral.is_empty() { "0" } else { integral });
    digits.push_str(fractional);
    let magnitude_value: i128 = digits.parse().ok()?;
    let denominator: i128 = 10i128.checked_pow(u32::try_from(fractional.len()).ok()?)?;
    let numerator = if negative {
        -magnitude_value
    } else {
        magnitude_value
    };
    Rational::checked_from_i128(numerator, denominator)
}

fn metadata_invalid(message: impl Into<String>) -> LottieError {
    LottieError::new(LOTTIE_METADATA_INVALID, message)
}

fn document_invalid(message: impl Into<String>) -> LottieError {
    LottieError::new(LOTTIE_DOCUMENT_INVALID, message)
}

fn structure_limit(message: impl Into<String>) -> LottieError {
    LottieError::new(LOTTIE_STRUCTURE_LIMIT, message)
}

fn require_object<'a>(
    value: &'a Value,
    field: &str,
) -> Result<&'a Map<String, Value>, LottieError> {
    value
        .as_object()
        .ok_or_else(|| document_invalid(format!("Lottie {field} must be a JSON object")))
}

fn require_array<'a>(value: &'a Value, field: &str) -> Result<&'a Vec<Value>, LottieError> {
    value
        .as_array()
        .ok_or_else(|| document_invalid(format!("Lottie {field} must be a JSON array")))
}

fn require_positive_integer(value: &Value, field: &str) -> Result<u32, LottieError> {
    let number = value
        .as_i64()
        .ok_or_else(|| metadata_invalid(format!("Lottie {field} must be an integer")))?;
    if number <= 0 {
        return Err(metadata_invalid(format!(
            "Lottie {field} must be a positive integer, got {number}"
        )));
    }
    u32::try_from(number)
        .map_err(|_| metadata_invalid(format!("Lottie {field} {number} is out of range")))
}

fn require_integer(value: &Value, field: &str) -> Result<i64, LottieError> {
    value
        .as_i64()
        .ok_or_else(|| metadata_invalid(format!("Lottie {field} must be an integer")))
}

/// Number as an exact-ish comparison against an integer bound.
fn is_integral_one(value: &Value) -> bool {
    match rational_from_number(value) {
        Some(value) => value == Rational::new(1, 1),
        None => false,
    }
}

fn is_integral_zero(value: &Value) -> bool {
    match rational_from_number(value) {
        Some(value) => value == Rational::new(0, 1),
        None => false,
    }
}

fn reject_unsupported_feature_tokens(
    value: &Value,
    path: &str,
) -> Result<(), LottieError> {
    match value {
        Value::Object(object) => {
            if object.contains_key("fonts") {
                return Err(LottieError::unsupported(
                    "fonts",
                    format!("{path}: embedded or referenced fonts are not supported"),
                ));
            }
            if object.contains_key("chars") {
                return Err(LottieError::unsupported(
                    "text_glyphs",
                    format!("{path}: text glyph assets are not supported"),
                ));
            }
            if object.contains_key("ef") {
                return Err(LottieError::unsupported(
                    "effects",
                    format!("{path}: layer effects are not supported"),
                ));
            }
            if object.contains_key("tm") {
                return Err(LottieError::unsupported(
                    "time_remap",
                    format!("{path}: time remapping is not supported"),
                ));
            }
            if object.contains_key("au") {
                return Err(LottieError::unsupported(
                    "audio",
                    format!("{path}: audio layers are not supported"),
                ));
            }
            // A string-valued `x` is a Lottie expression on that property;
            // mask expansion uses an object-valued `x` property and is not an
            // expression.
            if matches!(object.get("x"), Some(Value::String(_))) {
                return Err(LottieError::unsupported(
                    "expression",
                    format!("{path}: expressions are not supported"),
                ));
            }
            if object.get("ddd").and_then(Value::as_i64) == Some(1) {
                return Err(LottieError::unsupported(
                    "layer_3d",
                    format!("{path}: 3D layers are not supported"),
                ));
            }
            for (key, child) in object {
                reject_unsupported_feature_tokens(child, &format!("{path}.{key}"))?;
            }
            Ok(())
        }
        Value::Array(items) => {
            for (index, child) in items.iter().enumerate() {
                reject_unsupported_feature_tokens(child, &format!("{path}[{index}]"))?;
            }
            Ok(())
        }
        _ => Ok(()),
    }
}

fn validate_shape_items(items: &[Value], path: &str) -> Result<(), LottieError> {
    for (index, item) in items.iter().enumerate() {
        let object = require_object(item, &format!("{path}[{index}]"))?;
        let token = object
            .get("ty")
            .and_then(Value::as_str)
            .ok_or_else(|| document_invalid(format!("{path}[{index}] is missing a shape type")))?;
        if !SUPPORTED_SHAPE_TYPES.contains(&token) {
            return Err(LottieError::unsupported(
                &format!("shape_type:{token}"),
                format!("{path}[{index}]: shape type {token:?} is not supported"),
            ));
        }
        validate_supported_shape_parameters(
            object,
            token,
            &format!("{path}[{index}]"),
        )?;
        if let Some(children) = object.get("it") {
            let children = require_array(children, &format!("{path}[{index}].it"))?;
            validate_shape_items(children, &format!("{path}[{index}].it"))?;
        }
    }
    Ok(())
}

/// Validate the parameters of every allowed shape type whose engine support we
/// verified with an independent oracle.
///
/// The engine does not validate these itself: a malformed gradient or trim path
/// can load and then paint something silently different. Rejecting the document
/// here keeps the accepted subset honest. The structural checks are deliberately
/// minimal but exact: required keys, closed/numeric value shapes and the fixed
/// ranges the shared rasterizer needs.
fn validate_supported_shape_parameters(
    object: &Map<String, Value>,
    token: &str,
    path: &str,
) -> Result<(), LottieError> {
    match token {
        "gf" | "gs" => validate_gradient(object, path, token == "gs"),
        "tm" => {
            for key in ["s", "e", "o"] {
                if !object.contains_key(key) {
                    return Err(document_invalid(format!(
                        "{path}: trim path is missing {key}"
                    )));
                }
            }
            let mode = object
                .get("m")
                .and_then(Value::as_i64)
                .ok_or_else(|| document_invalid(format!("{path}: trim path has no mode")))?;
            if !(1..=4).contains(&mode) {
                return Err(document_invalid(format!(
                    "{path}: trim path mode {mode} is outside 1..=4"
                )));
            }
            Ok(())
        }
        "rp" => {
            if !object.contains_key("c") {
                return Err(document_invalid(format!(
                    "{path}: repeater has no copy count"
                )));
            }
            if !matches!(object.get("tr"), Some(Value::Object(_))) {
                return Err(document_invalid(format!(
                    "{path}: repeater has no transform"
                )));
            }
            Ok(())
        }
        "sr" => {
            let star_type = object
                .get("sy")
                .and_then(Value::as_i64)
                .ok_or_else(|| document_invalid(format!("{path}: polystar has no type")))?;
            if star_type != 1 && star_type != 2 {
                return Err(document_invalid(format!(
                    "{path}: polystar type {star_type} is not star (1) or polygon (2)"
                )));
            }
            for key in ["pt", "or", "os", "ir", "is"] {
                if !object.contains_key(key) {
                    return Err(document_invalid(format!(
                        "{path}: polystar is missing {key}"
                    )));
                }
            }
            Ok(())
        }
        _ => Ok(()),
    }
}

fn validate_gradient(
    object: &Map<String, Value>,
    path: &str,
    stroke: bool,
) -> Result<(), LottieError> {
    let gradient = object
        .get("g")
        .ok_or_else(|| document_invalid(format!("{path}: gradient has no definition")))?;
    let gradient = require_object(gradient, &format!("{path}.g"))?;
    let stops = gradient
        .get("k")
        .ok_or_else(|| document_invalid(format!("{path}.g: gradient has no stops")))?;
    let stops = require_object(stops, &format!("{path}.g.k"))?;
    if stops.get("a").and_then(Value::as_i64) != Some(0) {
        return Err(document_invalid(format!(
            "{path}.g.k: animated gradients are not supported"
        )));
    }
    let stops = stops
        .get("k")
        .ok_or_else(|| document_invalid(format!("{path}.g.k: gradient has no stop array")))
        .and_then(|value| require_array(value, &format!("{path}.g.k.k")))?;
    if stops.len() < 8 || stops.len() % 4 != 0 || stops.len() > 256 {
        return Err(document_invalid(format!(
            "{path}.g.k: gradient stop array must contain 2..=64 RGBA stops"
        )));
    }
    let mut previous_stop = -1.0f64;
    for (index, value) in stops.iter().enumerate() {
        let value = value
            .as_f64()
            .ok_or_else(|| document_invalid(format!("{path}.g.k[{index}] is not numeric")))?;
        if !value.is_finite() {
            return Err(document_invalid(format!(
                "{path}.g.k[{index}] is not finite"
            )));
        }
        if index % 4 == 0 {
            if !(0.0..=1.0).contains(&value) || value < previous_stop {
                return Err(document_invalid(format!(
                    "{path}.g.k[{index}] is not a monotonic stop in 0..=1"
                )));
            }
            previous_stop = value;
        } else if !(0.0..=1.0).contains(&value) {
            return Err(document_invalid(format!(
                "{path}.g.k[{index}] color component is outside 0..=1"
            )));
        }
    }
    let gradient_type = object
        .get("t")
        .and_then(Value::as_i64)
        .ok_or_else(|| document_invalid(format!("{path}: gradient has no type")))?;
    if gradient_type != 1 && gradient_type != 2 {
        return Err(document_invalid(format!(
            "{path}: gradient type {gradient_type} is not linear (1) or radial (2)"
        )));
    }
    for key in ["s", "e"] {
        if !object.contains_key(key) {
            return Err(document_invalid(format!(
                "{path}: gradient is missing {key}"
            )));
        }
    }
    if stroke && !object.contains_key("w") {
        return Err(document_invalid(format!(
            "{path}: gradient stroke is missing its width"
        )));
    }
    Ok(())
}

fn validate_layer(
    layer: &Value,
    path: &str,
    precomp_ids: &Map<String, Value>,
    layer_count: &mut u32,
) -> Result<(), LottieError> {
    *layer_count = layer_count
        .checked_add(1)
        .ok_or_else(|| structure_limit("Lottie layer count overflowed"))?;
    if *layer_count > LOTTIE_MAX_LAYERS {
        return Err(structure_limit(format!(
            "Lottie layer count {} exceeds the supported maximum {LOTTIE_MAX_LAYERS}",
            *layer_count
        )));
    }
    let object = require_object(layer, path)?;
    let layer_type = object
        .get("ty")
        .and_then(Value::as_i64)
        .ok_or_else(|| document_invalid(format!("{path} is missing an integer layer type")))?;
    if !SUPPORTED_LAYER_TYPES.contains(&layer_type) {
        let feature = match layer_type {
            2 => "layer_image".to_string(),
            5 => "layer_text".to_string(),
            6 => "layer_audio".to_string(),
            13 => "layer_image_sequence".to_string(),
            other => format!("layer_type:{other}"),
        };
        return Err(LottieError::unsupported(
            &feature,
            format!("{path}: layer type {layer_type} is not supported"),
        ));
    }
    if let Some(track_matte) = object.get("tt") {
        if !is_integral_zero(track_matte) {
            return Err(LottieError::unsupported(
                "track_matte",
                format!("{path}: track mattes are not supported"),
            ));
        }
    }
    if object.contains_key("td") {
        return Err(LottieError::unsupported(
            "track_matte",
            format!("{path}: track matte targets are not supported"),
        ));
    }
    // `sr`/`st` are rejected because ThorVG 1.1.2 *ignores* them: a measured
    // fixture with `st:30` or `sr:2` rendered byte-identical to `st:0`/`sr:1`.
    // Accepting such files would silently mis-time every layer instead of
    // failing visibly, so they are refused until the engine honours them and a
    // fixture proves it.
    // `bm` is rejected because ThorVG 1.1.2 *ignores* it: `bm:3` rendered
    // identically to normal. Accepting it would silently composite a layer with
    // the wrong mode.
    if let Some(blend_mode) = object.get("bm") {
        if !is_integral_zero(blend_mode) {
            return Err(LottieError::unsupported(
                "blend_mode",
                format!("{path}: layer blend modes are not supported"),
            ));
        }
    }
    if let Some(stretch) = object.get("sr") {
        if !is_integral_one(stretch) {
            return Err(LottieError::unsupported(
                "time_stretch",
                format!("{path}: layer time stretch is not supported"),
            ));
        }
    }
    if let Some(start) = object.get("st") {
        if !is_integral_zero(start) {
            return Err(LottieError::unsupported(
                "time_offset",
                format!("{path}: layer start time offset is not supported"),
            ));
        }
    }
    if layer_type == 0 {
        let reference = object
            .get("refId")
            .and_then(Value::as_str)
            .ok_or_else(|| document_invalid(format!("{path}: pre-composition layer has no refId")))?;
        if !precomp_ids.contains_key(reference) {
            return Err(document_invalid(format!(
                "{path}: pre-composition {reference:?} is not declared in assets"
            )));
        }
    }
    if let Some(shapes) = object.get("shapes") {
        let shapes = require_array(shapes, &format!("{path}.shapes"))?;
        validate_shape_items(shapes, &format!("{path}.shapes"))?;
    }
    Ok(())
}

fn precomp_depth(
    id: &str,
    precomp_layers: &Map<String, Value>,
    visiting: &mut Vec<String>,
) -> Result<u32, LottieError> {
    if visiting.iter().any(|entry| entry == id) {
        return Err(structure_limit(format!(
            "Lottie pre-composition {id:?} references itself"
        )));
    }
    let layers = precomp_layers
        .get(id)
        .and_then(Value::as_array)
        .ok_or_else(|| document_invalid(format!("Lottie pre-composition {id:?} is not an array")))?;
    visiting.push(id.to_string());
    let mut deepest = 0u32;
    for layer in layers {
        if let Some(object) = layer.as_object() {
            if object.get("ty").and_then(Value::as_i64) == Some(0) {
                if let Some(reference) = object.get("refId").and_then(Value::as_str) {
                    let child = precomp_depth(reference, precomp_layers, visiting)?;
                    deepest = deepest.max(child);
                }
            }
        }
    }
    visiting.pop();
    Ok(deepest + 1)
}

/// Validate one document and return its exact metadata.
///
/// This is the only gate between untrusted bytes and the engine.  It rejects,
/// in order: oversized documents, invalid JSON, unusable metadata, unsupported
/// features (with a feature token), and structures above the documented limits.
pub fn inspect(data: &[u8]) -> Result<LottieInfo, LottieError> {
    if data.is_empty() {
        return Err(document_invalid("Lottie document is empty"));
    }
    if data.len() > LOTTIE_RESOURCE_MAX_BYTES {
        return Err(LottieError::new(
            LOTTIE_RESOURCE_TOO_LARGE,
            format!(
                "Lottie document is {} bytes, above the supported maximum {LOTTIE_RESOURCE_MAX_BYTES}",
                data.len()
            ),
        ));
    }
    let root: Value = serde_json::from_slice(data)
        .map_err(|error| document_invalid(format!("Lottie document is not valid JSON: {error}")))?;
    let root_object = require_object(&root, "document")?;

    let width_field = root_object
        .get("w")
        .ok_or_else(|| metadata_invalid("Lottie document has no declared width"))?;
    let height_field = root_object
        .get("h")
        .ok_or_else(|| metadata_invalid("Lottie document has no declared height"))?;
    let width = require_positive_integer(width_field, "w")?;
    let height = require_positive_integer(height_field, "h")?;
    if width > LOTTIE_MAX_SOURCE_DIMENSION || height > LOTTIE_MAX_SOURCE_DIMENSION {
        return Err(metadata_invalid(format!(
            "Lottie declared size {width}x{height} exceeds the supported maximum \
             {LOTTIE_MAX_SOURCE_DIMENSION}"
        )));
    }

    let frame_rate = root_object
        .get("fr")
        .ok_or_else(|| metadata_invalid("Lottie document has no declared frame rate"))
        .and_then(|value| {
            rational_from_number(value).ok_or_else(|| {
                metadata_invalid("Lottie frame rate must be a finite decimal number")
            })
        })?;
    if !frame_rate.is_positive()
        || frame_rate.cmp_to(&Rational::new(LOTTIE_MAX_FRAME_RATE, 1)) == std::cmp::Ordering::Greater
    {
        return Err(metadata_invalid(format!(
            "Lottie frame rate {}/{} is outside the supported range (0, {LOTTIE_MAX_FRAME_RATE}]",
            frame_rate.num, frame_rate.den
        )));
    }

    let in_point = root_object
        .get("ip")
        .ok_or_else(|| metadata_invalid("Lottie document has no declared in point"))
        .and_then(|value| require_integer(value, "ip"))?;
    let out_point = root_object
        .get("op")
        .ok_or_else(|| metadata_invalid("Lottie document has no declared out point"))
        .and_then(|value| require_integer(value, "op"))?;
    if out_point <= in_point {
        return Err(metadata_invalid(format!(
            "Lottie out point {out_point} must be greater than in point {in_point}"
        )));
    }
    let span = u32::try_from(out_point - in_point)
        .map_err(|_| metadata_invalid("Lottie frame span is out of range"))?;
    if span > LOTTIE_MAX_FRAME_COUNT {
        return Err(metadata_invalid(format!(
            "Lottie frame count {span} exceeds the supported maximum {LOTTIE_MAX_FRAME_COUNT}"
        )));
    }

    reject_unsupported_feature_tokens(&root, "document")?;

    let mut layer_count = 0u32;
    let mut precomp_layers: Map<String, Value> = Map::new();
    let mut precomp_ids: Map<String, Value> = Map::new();
    let mut comp_assets: Vec<(String, Vec<Value>)> = Vec::new();
    if let Some(assets) = root_object.get("assets") {
        let assets = require_array(assets, "assets")?;
        for (index, asset) in assets.iter().enumerate() {
            let path = format!("assets[{index}]");
            let object = require_object(asset, &path)?;
            let has_external_source = object.contains_key("p")
                || object.contains_key("u")
                || object.get("e").and_then(Value::as_i64) == Some(1);
            if has_external_source {
                return Err(LottieError::unsupported(
                    "external_asset",
                    format!("{path}: image and external assets are not supported"),
                ));
            }
            let id = object
                .get("id")
                .and_then(Value::as_str)
                .ok_or_else(|| document_invalid(format!("{path} has no string id")))?;
            let layers = object.get("layers").ok_or_else(|| {
                LottieError::unsupported(
                    "unknown_asset",
                    format!("{path}: only pre-composition assets are supported"),
                )
            })?;
            let layers = require_array(layers, &format!("{path}.layers"))?;
            if precomp_ids.insert(id.to_string(), asset.clone()).is_some() {
                return Err(document_invalid(format!(
                    "Lottie asset id {id:?} is declared more than once"
                )));
            }
            precomp_layers.insert(id.to_string(), Value::Array(layers.clone()));
            comp_assets.push((id.to_string(), layers.clone()));
        }
    }

    // Every layer of every pre-composition is validated with the same rules as
    // the root composition, and contributes to the shared layer budget.
    for (id, layers) in &comp_assets {
        for (index, layer) in layers.iter().enumerate() {
            validate_layer(
                layer,
                &format!("asset {id:?} layers[{index}]"),
                &precomp_ids,
                &mut layer_count,
            )?;
        }
    }

    let root_layers = root_object
        .get("layers")
        .ok_or_else(|| document_invalid("Lottie document has no layers array"))
        .and_then(|value| require_array(value, "layers"))?;
    for (index, layer) in root_layers.iter().enumerate() {
        validate_layer(
            layer,
            &format!("layers[{index}]"),
            &precomp_ids,
            &mut layer_count,
        )?;
    }

    let mut deepest = 0u32;
    for (id, _) in &comp_assets {
        let depth = precomp_depth(id, &precomp_layers, &mut Vec::new())?;
        deepest = deepest.max(depth);
    }
    if deepest > LOTTIE_MAX_PRECOMP_DEPTH {
        return Err(structure_limit(format!(
            "Lottie pre-composition nesting depth {deepest} exceeds the supported maximum \
             {LOTTIE_MAX_PRECOMP_DEPTH}"
        )));
    }

    Ok(LottieInfo {
        width,
        height,
        frame_count: span,
        frame_rate,
    })
}

/// Process-global ThorVG engine initialisation.
///
/// The engine is initialised exactly once per process and deliberately never
/// terminated.  Preview and Export can be rendering concurrently (and the test
/// harness runs cases in parallel), so a balanced `tvg_engine_init`/
/// `tvg_engine_term` pair per call would let one caller shut the engine down
/// while another is mid-render; that race produced a native access violation
/// when this module's suite first ran multi-threaded.  The process owns the
/// engine lifetime, which matches the real consumer lifetimes (Workspace and
/// Export workers both outlive individual frames).
static LOTTIE_ENGINE: OnceLock<Option<String>> = OnceLock::new();

/// Serialises every engine-touching section in this module.
///
/// ThorVG 1.1.2 is not safe to render into two canvases from two threads at the
/// same time: with one process engine and per-call canvases, a parallel run of
/// this module's suite produced `STATUS_ACCESS_VIOLATION` in 2 of 10 runs,
/// while ten consecutive single-threaded runs were clean.  Rendering a sticker
/// frame costs ~1.7 ms at 512x512, so serialising Preview and Export demand is
/// far cheaper than a native crash; the caller-visible API stays thread-safe.
static LOTTIE_RENDER_LOCK: Mutex<()> = Mutex::new(());

fn ensure_engine() -> Result<(), LottieError> {
    let failure = LOTTIE_ENGINE.get_or_init(|| {
        // SAFETY: `tvg_engine_init` is the documented process initializer.  A
        // thread count of zero keeps rasterisation synchronous and
        // deterministic, and one initialisation is enough for every canvas.
        let result = unsafe { tvg_engine_init(0) };
        if result == Tvg_Result::TVG_RESULT_SUCCESS {
            None
        } else {
            Some(format!("ThorVG engine initialization failed with {result:?}"))
        }
    });
    match failure {
        None => Ok(()),
        Some(message) => Err(LottieError::new(LOTTIE_RENDER_FAILED, message.clone())),
    }
}

struct CanvasGuard(Tvg_Canvas);

impl Drop for CanvasGuard {
    fn drop(&mut self) {
        // SAFETY: the handle was returned non-null by `tvg_swcanvas_create` and
        // is destroyed exactly once here.
        unsafe {
            tvg_canvas_destroy(self.0);
        }
    }
}

struct AnimationGuard(Tvg_Animation);

impl Drop for AnimationGuard {
    fn drop(&mut self) {
        // SAFETY: the handle was returned non-null by `tvg_animation_new` and
        // owns its picture; it is released exactly once here.
        unsafe {
            tvg_animation_del(self.0);
        }
    }
}

fn render_failed(stage: &str, result: Tvg_Result) -> LottieError {
    LottieError::new(
        LOTTIE_RENDER_FAILED,
        format!("ThorVG {stage} failed with {result:?}"),
    )
}

/// Render one absolute frame of an accepted document as straight-alpha RGBA.
///
/// `frame` is the animation-local frame index (`0..info.frame_count`); the
/// caller owns all time mapping, looping and speed policy.  The returned buffer
/// is tightly packed `out_width * out_height * 4` bytes in R, G, B, A order with
/// straight (non-premultiplied) alpha, ready for the shared graphics stage.
pub fn render_frame(
    data: &[u8],
    out_width: u32,
    out_height: u32,
    frame: u32,
) -> Result<Vec<u8>, LottieError> {
    let info = inspect(data)?;
    if frame >= info.frame_count {
        return Err(LottieError::new(
            LOTTIE_FRAME_OUT_OF_RANGE,
            format!(
                "Lottie frame {frame} is outside the accepted range 0..{}",
                info.frame_count
            ),
        ));
    }
    if out_width == 0
        || out_height == 0
        || out_width > MAX_CANVAS_DIMENSION
        || out_height > MAX_CANVAS_DIMENSION
    {
        return Err(LottieError::new(
            LOTTIE_OUTPUT_INVALID,
            format!(
                "Lottie output size {out_width}x{out_height} is outside the supported range \
                 1..={MAX_CANVAS_DIMENSION}"
            ),
        ));
    }
    let pixel_count = (out_width as usize)
        .checked_mul(out_height as usize)
        .ok_or_else(|| {
            LottieError::new(
                LOTTIE_OUTPUT_INVALID,
                "Lottie output pixel count overflowed",
            )
        })?;
    let byte_count = pixel_count.checked_mul(4).ok_or_else(|| {
        LottieError::new(LOTTIE_OUTPUT_INVALID, "Lottie output byte count overflowed")
    })?;
    if byte_count > MAX_CANVAS_FRAME_BYTES {
        return Err(LottieError::new(
            LOTTIE_OUTPUT_INVALID,
            format!(
                "Lottie output requires {byte_count} bytes, above the canvas frame budget \
                 {MAX_CANVAS_FRAME_BYTES}"
            ),
        ));
    }

    ensure_engine()?;
    // Every engine interaction below is serialised; see `LOTTIE_RENDER_LOCK`.
    // A panic inside a previous render must not disable sticker rendering, so a
    // poisoned lock is recovered instead of propagated.
    let _render_guard = match LOTTIE_RENDER_LOCK.lock() {
        Ok(guard) => guard,
        Err(poisoned) => poisoned.into_inner(),
    };
    // SAFETY: the canvas handle is checked non-null immediately and owned by
    // `CanvasGuard` for the rest of this function.
    let canvas = unsafe { tvg_swcanvas_create(Tvg_Engine_Option::TVG_ENGINE_OPTION_NONE) };
    if canvas.is_null() {
        return Err(LottieError::new(
            LOTTIE_RENDER_FAILED,
            "ThorVG could not create a software canvas",
        ));
    }
    let canvas = CanvasGuard(canvas);

    let mut buffer: Vec<u32> = vec![0; pixel_count];
    // SAFETY: `buffer` is a live, correctly sized allocation that outlives the
    // canvas (declared before it is used and kept alive past every draw/sync),
    // and the canvas is not rendering at this point.
    let result = unsafe {
        tvg_swcanvas_set_target(
            canvas.0,
            buffer.as_mut_ptr(),
            out_width,
            out_width,
            out_height,
            Tvg_Colorspace::TVG_COLORSPACE_ABGR8888S,
        )
    };
    if result != Tvg_Result::TVG_RESULT_SUCCESS {
        return Err(render_failed("canvas target", result));
    }

    // SAFETY: the animation handle is checked non-null and owned by
    // `AnimationGuard`; its picture is owned by the animation.
    let animation = unsafe { tvg_animation_new() };
    if animation.is_null() {
        return Err(LottieError::new(
            LOTTIE_RENDER_FAILED,
            "ThorVG could not create an animation",
        ));
    }
    let animation = AnimationGuard(animation);
    // SAFETY: the picture belongs to the live animation handle above.
    let picture: Tvg_Paint = unsafe { tvg_animation_get_picture(animation.0) };
    if picture.is_null() {
        return Err(LottieError::new(
            LOTTIE_RENDER_FAILED,
            "ThorVG animation has no picture",
        ));
    }

    let mime = CString::new("lottie").expect("static mime type has no interior nul");
    // SAFETY: `data` is a live byte slice of the declared length; ThorVG copies
    // it (`copy = true`); no resource path is passed, so no file system access
    // can happen (external assets are rejected by `inspect`).
    let result = unsafe {
        tvg_picture_load_data(
            picture,
            data.as_ptr().cast(),
            u32::try_from(data.len()).map_err(|_| {
                LottieError::new(LOTTIE_RESOURCE_TOO_LARGE, "Lottie document is too large")
            })?,
            mime.as_ptr(),
            std::ptr::null(),
            true,
        )
    };
    if result != Tvg_Result::TVG_RESULT_SUCCESS {
        return Err(document_invalid(format!(
            "ThorVG rejected the Lottie document with {result:?}"
        )));
    }

    // SAFETY: `picture` is a valid picture handle owned by the animation.
    let result = unsafe { tvg_picture_set_size(picture, out_width as f32, out_height as f32) };
    if result != Tvg_Result::TVG_RESULT_SUCCESS {
        return Err(render_failed("picture size", result));
    }
    // The canvas takes its own reference; the animation keeps ownership of the
    // picture, which is what makes later frame changes visible to the canvas.
    // SAFETY: `picture` is a valid, live paint handle.
    unsafe {
        tvg_paint_ref(picture);
    }
    // SAFETY: canvas and picture are both live; ownership of the added
    // reference transfers to the canvas as documented.
    let result = unsafe { tvg_canvas_add(canvas.0, picture) };
    if result != Tvg_Result::TVG_RESULT_SUCCESS {
        // The canvas did not take the reference, so release it ourselves.
        // SAFETY: the extra reference created above is still ours.
        unsafe {
            thorvg_sys::tvg_paint_unref(picture, true);
        }
        return Err(render_failed("canvas add", result));
    }

    // SAFETY: `animation` is a live animation handle for the loaded document.
    let result = unsafe { tvg_animation_set_frame(animation.0, frame as f32) };
    // `INSUFFICIENT_CONDITION` means the requested frame equals the current one;
    // the following draw still renders that frame.
    if result != Tvg_Result::TVG_RESULT_SUCCESS
        && result != Tvg_Result::TVG_RESULT_INSUFFICIENT_CONDITION
    {
        return Err(render_failed("frame selection", result));
    }

    // SAFETY: canvas, target buffer and picture are all live and unaliased.
    let update = unsafe { tvg_canvas_update(canvas.0) };
    if update != Tvg_Result::TVG_RESULT_SUCCESS {
        return Err(render_failed("canvas update", update));
    }
    // SAFETY: as above; `clear = true` zeroes the target before drawing.
    let draw = unsafe { tvg_canvas_draw(canvas.0, true) };
    if draw != Tvg_Result::TVG_RESULT_SUCCESS {
        return Err(render_failed("canvas draw", draw));
    }
    // SAFETY: as above; `sync` guarantees the (possibly threaded) draw finished
    // before the buffer is read.
    let sync = unsafe { tvg_canvas_sync(canvas.0) };
    if sync != Tvg_Result::TVG_RESULT_SUCCESS {
        return Err(render_failed("canvas sync", sync));
    }

    let mut rgba = Vec::with_capacity(byte_count);
    for pixel in &buffer {
        // `ABGR8888S` in little-endian memory is R, G, B, A per pixel.
        rgba.push((*pixel & 0xff) as u8);
        rgba.push(((*pixel >> 8) & 0xff) as u8);
        rgba.push(((*pixel >> 16) & 0xff) as u8);
        rgba.push(((*pixel >> 24) & 0xff) as u8);
    }
    Ok(rgba)
}

#[cfg(test)]
mod tests {
    use std::time::Instant;

    use super::*;

    const BASE_LAYER: &str = r#"{"ddd":0,"ind":9,"ty":4,"nm":"base","sr":1,
     "ks":{"o":{"a":0,"k":100},"r":{"a":0,"k":0},"p":{"a":0,"k":[32,32,0]},
           "a":{"a":0,"k":[0,0,0]},"s":{"a":0,"k":[100,100,100]}},
     "ao":0,
     "shapes":[{"ty":"gr","it":[
       {"ty":"rc","d":1,"s":{"a":0,"k":[64,64]},"p":{"a":0,"k":[0,0]},"r":{"a":0,"k":0}},
       {"ty":"fl","c":{"a":0,"k":[1,0,0,1]},"o":{"a":0,"k":100},"r":1},
       {"ty":"tr","p":{"a":0,"k":[0,0]},"a":{"a":0,"k":[0,0]},"s":{"a":0,"k":[100,100]},
        "r":{"a":0,"k":0},"o":{"a":0,"k":100}}]}],
     "ip":0,"op":60,"st":0,"bm":0}"#;

    const MOVER_LAYER: &str = r#"{"ddd":0,"ind":1,"ty":4,"nm":"mover","sr":1,
     "ks":{"o":{"a":0,"k":100},"r":{"a":0,"k":0},
           "p":{"a":1,"k":[
             {"t":0,"s":[8,8,0],"e":[40,8,0],
              "i":{"x":[0.5],"y":[0.5]},"o":{"x":[0.5],"y":[0.5]}},
             {"t":60,"s":[40,8,0]}]},
           "a":{"a":0,"k":[0,0,0]},"s":{"a":0,"k":[100,100,100]}},
     "ao":0,
     "shapes":[{"ty":"gr","it":[
       {"ty":"rc","d":1,"s":{"a":0,"k":[16,16]},"p":{"a":0,"k":[0,0]},"r":{"a":0,"k":0}},
       {"ty":"fl","c":{"a":0,"k":[0,1,0,1]},"o":{"a":0,"k":100},"r":1},
       {"ty":"tr","p":{"a":0,"k":[0,0]},"a":{"a":0,"k":[0,0]},"s":{"a":0,"k":[100,100]},
        "r":{"a":0,"k":0},"o":{"a":0,"k":100}}]}],
     "ip":0,"op":60,"st":0,"bm":0}"#;

    fn document(layers: &[&str]) -> Vec<u8> {
        format!(
            r#"{{"v":"5.7.4","fr":30,"ip":0,"op":60,"w":64,"h":64,"nm":"probe","ddd":0,
                "assets":[],"layers":[{}]}}"#,
            layers.join(",")
        )
        .into_bytes()
    }

    fn document_with_assets(layers: &[&str], assets: &str) -> Vec<u8> {
        format!(
            r#"{{"v":"5.7.4","fr":30,"ip":0,"op":60,"w":64,"h":64,"nm":"probe","ddd":0,
                "assets":[{assets}],"layers":[{}]}}"#,
            layers.join(",")
        )
        .into_bytes()
    }

    fn pixel(rgba: &[u8], width: u32, x: u32, y: u32) -> [u8; 4] {
        let offset = (((y * width) + x) * 4) as usize;
        [
            rgba[offset],
            rgba[offset + 1],
            rgba[offset + 2],
            rgba[offset + 3],
        ]
    }

    /// Bounding box of pixels whose green channel dominates (the moving layer).
    fn green_bounds(rgba: &[u8], width: u32, height: u32) -> Option<(u32, u32)> {
        let mut min_x = u32::MAX;
        let mut min_y = u32::MAX;
        for y in 0..height {
            for x in 0..width {
                let color = pixel(rgba, width, x, y);
                if color[1] > color[0] && color[1] > color[2] && color[3] > 0 {
                    min_x = min_x.min(x);
                    min_y = min_y.min(y);
                }
            }
        }
        if min_x == u32::MAX {
            None
        } else {
            Some((min_x, min_y))
        }
    }

    #[test]
    fn reads_exact_metadata_without_float_rounding() {
        let info = inspect(&document(&[BASE_LAYER])).expect("valid document");
        assert_eq!(info.width, 64);
        assert_eq!(info.height, 64);
        assert_eq!(info.frame_count, 60);
        assert_eq!(info.frame_rate, Rational::new(30, 1));

        let ntsc = String::from_utf8(document(&[BASE_LAYER])).unwrap().replace(
            r#""fr":30"#,
            r#""fr":29.97"#,
        );
        let info = inspect(ntsc.as_bytes()).expect("valid NTSC document");
        assert_eq!(info.frame_rate, Rational::new(2997, 100));

        let ntsc23 = String::from_utf8(document(&[BASE_LAYER]))
            .unwrap()
            .replace(r#""fr":30"#, r#""fr":23.976"#);
        let info = inspect(ntsc23.as_bytes()).expect("valid 23.976 document");
        assert_eq!(info.frame_rate, Rational::new(2997, 125));
    }

    #[test]
    fn renders_animated_geometry_for_the_requested_frame() {
        let data = document(&[MOVER_LAYER, BASE_LAYER]);
        // Independent oracle: the square centre moves linearly from x=8 to x=40
        // over frames 0..60, and its left edge is centre - 8.
        for frame in [0u32, 15, 30, 45, 59] {
            let rgba = render_frame(&data, 64, 64, frame).expect("render");
            let (min_x, min_y) = green_bounds(&rgba, 64, 64).expect("moving layer painted");
            let expected_center = 8.0 + 32.0 * (frame as f64) / 60.0;
            let expected_left = expected_center - 8.0;
            assert!(
                (min_x as f64 - expected_left).abs() <= 1.0,
                "frame {frame}: left edge {min_x} is not within 1px of {expected_left}"
            );
            assert!(
                (min_y as f64 - 0.0).abs() <= 1.0,
                "frame {frame}: top edge {min_y} is not within 1px of 0"
            );
        }
    }

    #[test]
    fn out_of_order_seek_is_byte_identical() {
        let data = document(&[MOVER_LAYER, BASE_LAYER]);
        let first_59 = render_frame(&data, 64, 64, 59).expect("render 59");
        let third = render_frame(&data, 64, 64, 3).expect("render 3");
        let second_59 = render_frame(&data, 64, 64, 59).expect("render 59 again");
        let second_3 = render_frame(&data, 64, 64, 3).expect("render 3 again");
        assert_eq!(first_59, second_59);
        assert_eq!(third, second_3);
        assert_ne!(first_59, third);
    }

    #[test]
    fn repeated_frame_is_byte_identical() {
        let data = document(&[MOVER_LAYER, BASE_LAYER]);
        let first = render_frame(&data, 64, 64, 30).expect("render");
        let second = render_frame(&data, 64, 64, 30).expect("render again");
        assert_eq!(first, second);
    }

    #[test]
    fn transparent_alpha_is_straight_and_analytically_correct() {
        // Only the 50% green square on an otherwise empty canvas.
        let half_green = MOVER_LAYER.replace(
            r#""o":{"a":0,"k":100},"r":{"a":0,"k":0},
           "p""#,
            r#""o":{"a":0,"k":50},"r":{"a":0,"k":0},
           "p""#,
        );
        let data = document(&[&half_green]);
        let rgba = render_frame(&data, 64, 64, 30).expect("render");
        // Empty corner stays fully transparent, with zero color contamination.
        assert_eq!(pixel(&rgba, 64, 63, 63), [0, 0, 0, 0]);
        // The square is painted at ~50% opacity over nothing: straight alpha
        // means the color channels stay saturated and only alpha carries 50%.
        let (min_x, min_y) = green_bounds(&rgba, 64, 64).expect("square painted");
        let sample = pixel(&rgba, 64, min_x + 4, min_y + 4);
        assert!(
            (sample[3] as i32 - 128).abs() <= 2,
            "expected alpha ~128 for 50% opacity, got {sample:?}"
        );
        assert!(
            sample[1] >= 250 && sample[0] <= 2 && sample[2] <= 2,
            "straight alpha must not premultiply the color channels: {sample:?}"
        );
    }

    #[test]
    fn composites_half_alpha_layers_analytically() {
        // 50% red base + 50% green square: independent source-over oracle.
        let half = |source: &str| -> String {
            source.replace(
                r#""o":{"a":0,"k":100},"r":{"a":0,"k":0}"#,
                r#""o":{"a":0,"k":50},"r":{"a":0,"k":0}"#,
            )
        };
        let base = half(BASE_LAYER);
        let mover = half(MOVER_LAYER);
        let data = document(&[&mover, &base]);
        let rgba = render_frame(&data, 64, 64, 30).expect("render");

        // Outside the square: red at alpha 127 (0.5 * 255 -> 127.5 rounded once).
        let red_area = pixel(&rgba, 64, 63, 63);
        assert!((red_area[3] as i32 - 127).abs() <= 1, "{red_area:?}");

        // Inside the square: src-over of green 0.5 over red 0.5.
        let (min_x, min_y) = green_bounds(&rgba, 64, 64).expect("square painted");
        let sample = pixel(&rgba, 64, min_x + 4, min_y + 4);
        let expected_alpha = 0.5 + 0.5 * (1.0 - 0.5);
        let expected_red = (0.25 * 255.0) / expected_alpha;
        let expected_green = (0.5 * 255.0) / expected_alpha;
        assert!(
            (sample[3] as f64 - expected_alpha * 255.0).abs() <= 2.0,
            "alpha {sample:?} vs {expected_alpha}"
        );
        assert!(
            (sample[0] as f64 - expected_red).abs() <= 2.0,
            "red {sample:?} vs {expected_red}"
        );
        assert!(
            (sample[1] as f64 - expected_green).abs() <= 2.0,
            "green {sample:?} vs {expected_green}"
        );
    }

    #[test]
    fn output_size_scales_the_animation() {
        let data = document(&[MOVER_LAYER, BASE_LAYER]);
        let small = render_frame(&data, 64, 64, 0).expect("render 64");
        let large = render_frame(&data, 128, 128, 0).expect("render 128");
        assert_eq!(small.len(), 64 * 64 * 4);
        assert_eq!(large.len(), 128 * 128 * 4);
        let mut small_green = 0;
        let mut large_green = 0;
        for y in 0..64u32 {
            for x in 0..64u32 {
                if pixel(&small, 64, x, y)[1] > 128 && pixel(&small, 64, x, y)[0] < 64 {
                    small_green += 1;
                }
            }
        }
        for y in 0..128u32 {
            for x in 0..128u32 {
                if pixel(&large, 128, x, y)[1] > 128 && pixel(&large, 128, x, y)[0] < 64 {
                    large_green += 1;
                }
            }
        }
        // The 16x16 square occupies 1/16 of the canvas at both sizes.
        assert!((small_green as f64 - 256.0).abs() <= 16.0, "{small_green}");
        assert!((large_green as f64 - 1024.0).abs() <= 64.0, "{large_green}");
    }

    #[test]
    fn rejects_out_of_range_frames() {
        let data = document(&[BASE_LAYER]);
        let error = render_frame(&data, 64, 64, 60).expect_err("frame 60 is out of range");
        assert_eq!(error.code, LOTTIE_FRAME_OUT_OF_RANGE);
        let error = render_frame(&data, 64, 64, u32::MAX).expect_err("frame overflow");
        assert_eq!(error.code, LOTTIE_FRAME_OUT_OF_RANGE);
    }

    #[test]
    fn rejects_invalid_output_geometry() {
        let data = document(&[BASE_LAYER]);
        for (width, height) in [(0u32, 64u32), (64, 0), (MAX_CANVAS_DIMENSION + 1, 8)] {
            let error = render_frame(&data, width, height, 0).expect_err("invalid output");
            assert_eq!(error.code, LOTTIE_OUTPUT_INVALID, "{width}x{height}");
        }
    }

    #[test]
    fn rejects_empty_and_oversized_documents_before_parsing() {
        assert_eq!(inspect(b"").expect_err("empty").code, LOTTIE_DOCUMENT_INVALID);
        let oversized = vec![b' '; LOTTIE_RESOURCE_MAX_BYTES + 1];
        let error = inspect(&oversized).expect_err("oversized");
        assert_eq!(error.code, LOTTIE_RESOURCE_TOO_LARGE);
    }

    #[test]
    fn rejects_invalid_json() {
        let error = inspect(br#"{"v":"5.7.4","#).expect_err("truncated json");
        assert_eq!(error.code, LOTTIE_DOCUMENT_INVALID);
    }

    #[test]
    fn rejects_unusable_metadata() {
        let cases = [
            (r#""w":64"#, r#""w":0"#),
            (r#""w":64"#, r#""w":5000"#),
            (r#""h":64"#, r#""h":-8"#),
            (r#""fr":30"#, r#""fr":0"#),
            (r#""fr":30"#, r#""fr":240"#),
            (r#""op":60"#, r#""op":0"#),
            (r#""op":60"#, r#""op":200000"#),
            (r#""ip":0"#, r#""ip":"0""#),
        ];
        let base = String::from_utf8(document(&[BASE_LAYER])).unwrap();
        for (from, to) in cases {
            let mutated = base.replace(from, to);
            assert_ne!(mutated, base, "mutation {from} -> {to} did not apply");
            let error = inspect(mutated.as_bytes()).expect_err(&format!("{from} -> {to}"));
            assert_eq!(error.code, LOTTIE_METADATA_INVALID, "{from} -> {to}");
        }
    }

    #[test]
    fn rejects_unsupported_features_with_named_tokens() {
        let text_layer = r#"{"ddd":0,"ind":1,"ty":5,"nm":"txt","sr":1,
             "ks":{"o":{"a":0,"k":100},"r":{"a":0,"k":0},"p":{"a":0,"k":[32,32,0]},
                   "a":{"a":0,"k":[0,0,0]},"s":{"a":0,"k":[100,100,100]}},
             "ao":0,
             "t":{"d":{"k":[{"t":0,"s":{"f":"Arial","s":20,"t":"MOVIX","j":0,"tr":0,
                        "lh":24,"ls":0,"fc":[1,1,1]}}]},"a":[],"m":{"g":1,"a":{"a":0,"k":[0,0]}},"p":{}},
             "ip":0,"op":60,"st":0,"bm":0}"#;
        let image_layer = r#"{"ddd":0,"ind":1,"ty":2,"nm":"img","refId":"image_0","sr":1,
             "ks":{"o":{"a":0,"k":100},"r":{"a":0,"k":0},"p":{"a":0,"k":[32,32,0]},
                   "a":{"a":0,"k":[16,16,0]},"s":{"a":0,"k":[100,100,100]}},
             "ao":0,"ip":0,"op":60,"st":0,"bm":0}"#;
        let audio_layer = r#"{"ddd":0,"ind":1,"ty":6,"nm":"audio","sr":1,
             "ks":{"o":{"a":0,"k":100},"r":{"a":0,"k":0},"p":{"a":0,"k":[0,0,0]},
                   "a":{"a":0,"k":[0,0,0]},"s":{"a":0,"k":[100,100,100]}},
             "ao":0,"ip":0,"op":60,"st":0,"bm":0}"#;
        let matte_layer = MOVER_LAYER.replace(r#""ao":0,"#, r#""ao":0,"tt":1,"#);
        let stretched_layer = MOVER_LAYER.replace(r#""sr":1"#, r#""sr":2"#);
        let shifted_layer = MOVER_LAYER.replace(r#""st":0"#, r#""st":5"#);
        let blended_layer = MOVER_LAYER.replace(r#""bm":0"#, r#""bm":3"#);
        let effect_layer = MOVER_LAYER.replace(
            r#""ao":0,"#,
            r#""ao":0,"ef":[{"ty":21,"nm":"Fill","ef":[]}],"#,
        );
        let expression_layer = MOVER_LAYER.replace(
            r#""p":{"a":1,"k":["#,
            r#""p":{"a":1,"x":"var $bm_rt = 32;","k":["#,
        );
        let remap_layer = MOVER_LAYER.replace(
            r#""ao":0,"#,
            r#""ao":0,"tm":{"a":1,"k":[{"t":0,"s":[0]},{"t":60,"s":[2]}]},"#,
        );
        let unknown_layer = MOVER_LAYER.replace(r#""ty":4"#, r#""ty":99"#);
        let unknown_shape = MOVER_LAYER.replace(r#""ty":"rc""#, r#""ty":"zz""#);
        let three_d = MOVER_LAYER.replace(r#""ddd":0"#, r#""ddd":1"#);

        let cases: [(&str, &str, &str); 12] = [
            ("layer_text", "text layer", text_layer),
            ("layer_image", "image layer", image_layer),
            ("layer_audio", "audio layer", audio_layer),
            ("track_matte", "track matte", matte_layer.as_str()),
            ("time_stretch", "stretched layer", stretched_layer.as_str()),
            ("time_offset", "shifted layer", shifted_layer.as_str()),
            ("blend_mode", "blended layer", blended_layer.as_str()),
            ("effects", "effect layer", effect_layer.as_str()),
            ("expression", "expression", expression_layer.as_str()),
            ("time_remap", "time remap", remap_layer.as_str()),
            ("layer_type:99", "unknown layer type", unknown_layer.as_str()),
            ("shape_type:zz", "unknown shape type", unknown_shape.as_str()),
        ];
        for (token, label, layer) in cases {
            let error = inspect(&document(&[layer, BASE_LAYER]))
                .expect_err(&format!("{label} must be rejected"));
            assert_eq!(
                error.code, LOTTIE_FEATURE_UNSUPPORTED,
                "{label} produced {error:?}"
            );
            assert_eq!(error.feature.as_deref(), Some(token), "{label}");
        }

        let error = inspect(&document(&[three_d.as_str(), BASE_LAYER])).expect_err("3D layer");
        assert_eq!(error.feature.as_deref(), Some("layer_3d"));
    }

    #[test]
    fn rejects_external_image_assets_before_the_engine_can_drop_them() {
        let image_asset = r#"{"id":"image_0","w":32,"h":32,"u":"","p":"missing.png","e":0}"#;
        let error = document_with_assets(&[BASE_LAYER], image_asset);
        let error = inspect(&error).expect_err("external asset");
        assert_eq!(error.code, LOTTIE_FEATURE_UNSUPPORTED);
        assert_eq!(error.feature.as_deref(), Some("external_asset"));

        let embedded = r#"{"id":"image_0","w":32,"h":32,"u":"","p":"data:image/png;base64,AA","e":1}"#;
        let embedded_document = document_with_assets(&[BASE_LAYER], embedded);
        let error = inspect(&embedded_document).expect_err("embedded asset");
        assert_eq!(error.feature.as_deref(), Some("external_asset"));

        let fonts = String::from_utf8(document(&[BASE_LAYER]))
            .unwrap()
            .replace(r#""assets":[],"#, r#""assets":[],"fonts":{"list":[]},"#);
        let error = inspect(fonts.as_bytes()).expect_err("fonts");
        assert_eq!(error.feature.as_deref(), Some("fonts"));
    }

    #[test]
    fn accepts_a_single_level_precomposition() {
        let inner = r#"{"id":"comp_0","layers":[{"ddd":0,"ind":1,"ty":4,"nm":"inner","sr":1,
             "ks":{"o":{"a":0,"k":100},"r":{"a":0,"k":0},"p":{"a":0,"k":[32,32,0]},
                   "a":{"a":0,"k":[0,0,0]},"s":{"a":0,"k":[100,100,100]}},
             "ao":0,
             "shapes":[{"ty":"gr","it":[
               {"ty":"rc","d":1,"s":{"a":0,"k":[32,32]},"p":{"a":0,"k":[0,0]},"r":{"a":0,"k":0}},
               {"ty":"fl","c":{"a":0,"k":[0,0,1,1]},"o":{"a":0,"k":100},"r":1},
               {"ty":"tr","p":{"a":0,"k":[0,0]},"a":{"a":0,"k":[0,0]},"s":{"a":0,"k":[100,100]},
                "r":{"a":0,"k":0},"o":{"a":0,"k":100}}]}],
             "ip":0,"op":60,"st":0,"bm":0}]}"#;
        let precomp_layer = r#"{"ddd":0,"ind":2,"ty":0,"nm":"comp","refId":"comp_0","sr":1,
             "ks":{"o":{"a":0,"k":100},"r":{"a":0,"k":0},"p":{"a":0,"k":[32,32,0]},
                   "a":{"a":0,"k":[32,32,0]},"s":{"a":0,"k":[100,100,100]}},
             "ao":0,"w":64,"h":64,"ip":0,"op":60,"st":0,"bm":0}"#;
        let data = document_with_assets(&[precomp_layer, BASE_LAYER], inner);
        let info = inspect(&data).expect("single level precomp is supported");
        assert_eq!(info.frame_count, 60);
        let rgba = render_frame(&data, 64, 64, 0).expect("render precomp");
        assert_eq!(rgba.len(), 64 * 64 * 4);

        // A missing pre-composition reference is a document error, not a silent
        // empty render.
        let broken = document(&[precomp_layer, BASE_LAYER]);
        let error = inspect(&broken).expect_err("missing precomp");
        assert_eq!(error.code, LOTTIE_DOCUMENT_INVALID);
    }

    #[test]
    fn rejects_self_referencing_and_too_deep_precompositions() {
        let nested = |depth: usize| -> Vec<u8> {
            let mut assets = Vec::new();
            for index in 0..depth {
                if index == 0 {
                    assets.push(
                        r#"{"id":"comp_0","layers":[{"ddd":0,"ind":1,"ty":4,"nm":"leaf","sr":1,
                         "ks":{"o":{"a":0,"k":100},"r":{"a":0,"k":0},"p":{"a":0,"k":[32,32,0]},
                               "a":{"a":0,"k":[0,0,0]},"s":{"a":0,"k":[100,100,100]}},
                         "ao":0,
                         "shapes":[{"ty":"gr","it":[
                           {"ty":"rc","d":1,"s":{"a":0,"k":[32,32]},"p":{"a":0,"k":[0,0]},"r":{"a":0,"k":0}},
                           {"ty":"fl","c":{"a":0,"k":[0,1,1,1]},"o":{"a":0,"k":100},"r":1},
                           {"ty":"tr","p":{"a":0,"k":[0,0]},"a":{"a":0,"k":[0,0]},"s":{"a":0,"k":[100,100]},
                            "r":{"a":0,"k":0},"o":{"a":0,"k":100}}]}],
                         "ip":0,"op":60,"st":0,"bm":0}]}"#
                            .to_string(),
                    );
                } else {
                    assets.push(format!(
                        r#"{{"id":"comp_{index}","layers":[{{"ddd":0,"ind":1,"ty":0,"nm":"n",
                         "refId":"comp_{}","sr":1,
                         "ks":{{"o":{{"a":0,"k":100}},"r":{{"a":0,"k":0}},"p":{{"a":0,"k":[32,32,0]}},
                               "a":{{"a":0,"k":[32,32,0]}},"s":{{"a":0,"k":[100,100,100]}}}},
                         "ao":0,"w":64,"h":64,"ip":0,"op":60,"st":0,"bm":0}}]}}"#,
                        index - 1
                    ));
                }
            }
            let top = format!(
                r#"{{"ddd":0,"ind":2,"ty":0,"nm":"top","refId":"comp_{}","sr":1,
                 "ks":{{"o":{{"a":0,"k":100}},"r":{{"a":0,"k":0}},"p":{{"a":0,"k":[32,32,0]}},
                       "a":{{"a":0,"k":[0,0,0]}},"s":{{"a":{{"a":0,"k":[100,100,100]}}}}}},
                 "ao":0,"w":64,"h":64,"ip":0,"op":60,"st":0,"bm":0}}"#,
                depth - 1
            );
            document_with_assets(&[top.as_str(), BASE_LAYER], &assets.join(","))
        };

        // Depth 4 is accepted, depth 5 is rejected by the documented limit.
        inspect(&nested(LOTTIE_MAX_PRECOMP_DEPTH as usize)).expect("depth 4 accepted");
        let error = inspect(&nested(LOTTIE_MAX_PRECOMP_DEPTH as usize + 1))
            .expect_err("depth 5 rejected");
        assert_eq!(error.code, LOTTIE_STRUCTURE_LIMIT);

        let cycle = r#"{"id":"comp_0","layers":[{"ddd":0,"ind":1,"ty":0,"nm":"n","refId":"comp_1","sr":1,
             "ks":{"o":{"a":0,"k":100},"r":{"a":0,"k":0},"p":{"a":0,"k":[32,32,0]},
                   "a":{"a":0,"k":[0,0,0]},"s":{"a":0,"k":[100,100,100]}},
             "ao":0,"w":64,"h":64,"ip":0,"op":60,"st":0,"bm":0}]},
          {"id":"comp_1","layers":[{"ddd":0,"ind":1,"ty":0,"nm":"n","refId":"comp_0","sr":1,
             "ks":{"o":{"a":0,"k":100},"r":{"a":0,"k":0},"p":{"a":0,"k":[32,32,0]},
                   "a":{"a":0,"k":[0,0,0]},"s":{"a":0,"k":[100,100,100]}},
             "ao":0,"w":64,"h":64,"ip":0,"op":60,"st":0,"bm":0}]}"#;
        let data = document_with_assets(&[BASE_LAYER], cycle);
        let error = inspect(&data).expect_err("cyclic precomp");
        assert_eq!(error.code, LOTTIE_STRUCTURE_LIMIT);
    }

    #[test]
    fn rejects_excessive_layer_counts() {
        let mut layers: Vec<String> = Vec::new();
        for index in 0..=LOTTIE_MAX_LAYERS {
            layers.push(format!(
                r#"{{"ddd":0,"ind":{index},"ty":3,"nm":"null","sr":1,
                 "ks":{{"o":{{"a":0,"k":0}},"r":{{"a":0,"k":0}},"p":{{"a":0,"k":[0,0,0]}},
                       "a":{{"a":0,"k":[0,0,0]}},"s":{{"a":0,"k":[100,100,100]}}}},
                 "ao":0,"ip":0,"op":60,"st":0,"bm":0}}"#
            ));
        }
        let refs: Vec<&str> = layers.iter().map(String::as_str).collect();
        let error = inspect(&document(&refs)).expect_err("too many layers");
        assert_eq!(error.code, LOTTIE_STRUCTURE_LIMIT);
    }

    #[test]
    fn engine_reference_survives_rejected_and_failed_documents() {
        // A rejected document must not leak the engine reference or the canvas:
        // a subsequent valid render still has to succeed.
        let _ = inspect(b"{}").expect_err("invalid metadata");
        let data = document(&[MOVER_LAYER, BASE_LAYER]);
        let rgba = render_frame(&data, 32, 32, 10).expect("render after rejection");
        assert_eq!(rgba.len(), 32 * 32 * 4);
        // And repeated calls keep balancing the engine reference count.
        for _ in 0..8 {
            let rgba = render_frame(&data, 16, 16, 1).expect("render");
            assert_eq!(rgba.len(), 16 * 16 * 4);
        }
    }


    #[test]
    fn rejects_time_keys_the_engine_silently_ignores() {
        // ThorVG 1.1.2 ignores both keys: `st:30` and `sr:2` render
        // byte-identical to the unshifted/unstretched document.  The validator
        // therefore rejects them, because accepting them would silently
        // mis-time layers instead of failing visibly.
        let make = |sr: &str, st: &str| -> Vec<u8> {
            let layer = MOVER_LAYER
                .replace(r#""sr":1"#, &format!(r#""sr":{sr}"#))
                .replace(r#""st":0"#, &format!(r#""st":{st}"#));
            document(&[&layer, BASE_LAYER])
        };
        for (sr, st, token) in [
            ("1", "30", "time_offset"),
            ("2", "0", "time_stretch"),
            ("0.5", "0", "time_stretch"),
        ] {
            let error = inspect(&make(sr, st)).expect_err("time key must be rejected");
            assert_eq!(error.code, LOTTIE_FEATURE_UNSUPPORTED);
            assert_eq!(error.feature.as_deref(), Some(token), "sr={sr} st={st}");
        }
        // The unshifted, unstretched document still renders normally.
        inspect(&make("1", "0")).expect("plain document accepted");
    }

    #[test]
    fn single_frame_cost_is_bounded_for_preview_demand() {
        // Not a performance gate: this only records that per-demand render,
        // including document validation and engine load, stays in the
        // millisecond range at sticker sizes.
        let data = document(&[MOVER_LAYER, BASE_LAYER]);
        let start = Instant::now();
        let frames = 10u32;
        for frame in 0..frames {
            let rgba = render_frame(&data, 512, 512, frame).expect("render");
            assert_eq!(rgba.len(), 512 * 512 * 4);
        }
        let average = start.elapsed().as_secs_f64() * 1000.0 / frames as f64;
        println!("lottie 512x512 stateless render average: {average:.2} ms");
        assert!(average < 250.0, "unexpected per-frame cost {average} ms");
    }
    fn shape_layer(shapes: &str) -> String {
        format!(
            r#"{{"ddd":0,"ind":1,"ty":4,"nm":"shape","sr":1,
             "ks":{{"o":{{"a":0,"k":100}},"r":{{"a":0,"k":0}},
                   "p":{{"a":0,"k":[32,32,0]}},
                   "a":{{"a":0,"k":[0,0,0]}},
                   "s":{{"a":0,"k":[100,100,100]}}}},
             "ao":0,"shapes":[{shapes}],"ip":0,"op":60,"st":0,"bm":0}}"#
        )
    }

    const GRADIENT_RED_BLUE: &str = r#""g":{"p":2,"k":{"a":0,"k":[0,1,0,0,1,0,0,1]}},
        "s":{"a":0,"k":[-32,0]},"e":{"a":0,"k":[32,0]},"t":1"#;

    fn gradient_fill_layer() -> String {
        shape_layer(&format!(
            r#"{{"ty":"gr","it":[
              {{"ty":"rc","d":1,"s":{{"a":0,"k":[64,64]}},"p":{{"a":0,"k":[0,0]}},"r":{{"a":0,"k":0}}}},
              {{"ty":"gf","o":{{"a":0,"k":100}},"r":1,"bm":0,{GRADIENT_RED_BLUE}}},
              {{"ty":"tr","p":{{"a":0,"k":[0,0]}},"a":{{"a":0,"k":[0,0]}},"s":{{"a":0,"k":[100,100]}},"r":{{"a":0,"k":0}},"o":{{"a":0,"k":100}}}}]}}"#
        ))
    }

    fn gradient_stroke_layer() -> String {
        shape_layer(&format!(
            r#"{{"ty":"gr","it":[
              {{"ty":"sh","ks":{{"a":0,"k":{{"i":[[0,0],[0,0]],"o":[[0,0],[0,0]],"v":[[-32,0],[32,0]],"c":false}}}}}},
              {{"ty":"gs","o":{{"a":0,"k":100}},"w":{{"a":0,"k":8}},"lc":2,"lj":2,"bm":0,{GRADIENT_RED_BLUE}}},
              {{"ty":"tr","p":{{"a":0,"k":[0,0]}},"a":{{"a":0,"k":[0,0]}},"s":{{"a":0,"k":[100,100]}},"r":{{"a":0,"k":0}},"o":{{"a":0,"k":100}}}}]}}"#
        ))
    }

    #[test]
    fn gradient_fill_matches_the_analytic_linear_ramp() {
        let layer = gradient_fill_layer();
        let rgba = render_frame(&document(&[&layer, BASE_LAYER]), 64, 64, 0).expect("render");
        let left = pixel(&rgba, 64, 0, 32);
        let right = pixel(&rgba, 64, 63, 32);
        let middle = pixel(&rgba, 64, 32, 32);
        // Independent oracle: linear sRGB interpolation from red to blue over
        // the exact display span 0..64, with the fixed channel tolerance of the
        // engine's 8-bit write-back.
        assert!(left[0] >= 248 && left[2] <= 8, "left {left:?}");
        assert!(right[2] >= 248 && right[0] <= 8, "right {right:?}");
        assert!((middle[0] as i32 - 127).abs() <= 4, "middle {middle:?}");
        assert!((middle[2] as i32 - 127).abs() <= 4, "middle {middle:?}");
        let mut previous = 256i32;
        for x in 0..64 {
            let red = pixel(&rgba, 64, x, 32)[0] as i32;
            assert!(red <= previous, "ramp is not monotonic at x={x}");
            previous = red;
        }
    }

    #[test]
    fn gradient_stroke_keeps_its_width_and_ramp() {
        let layer = gradient_stroke_layer();
        let rgba = render_frame(&document(&[&layer, BASE_LAYER]), 64, 64, 0).expect("render");
        let left = pixel(&rgba, 64, 0, 32);
        let right = pixel(&rgba, 64, 63, 32);
        assert!(left[0] >= 248 && left[2] <= 8, "left {left:?}");
        assert!(right[2] >= 248 && right[0] <= 8, "right {right:?}");
        // The stroke is 8px wide, centred on y=32; rows outside it stay black.
        assert_eq!(pixel(&rgba, 64, 32, 20), [255, 0, 0, 255]);
        assert_eq!(pixel(&rgba, 64, 32, 44), [255, 0, 0, 255]);
    }

    #[test]
    fn trim_path_keeps_exactly_the_trimmed_half() {
        let layer = shape_layer(
            r#"{"ty":"gr","it":[
              {"ty":"sh","ks":{"a":0,"k":{"i":[[0,0],[0,0]],"o":[[0,0],[0,0]],"v":[[-32,0],[32,0]],"c":false}}},
              {"ty":"tm","s":{"a":0,"k":0},"e":{"a":0,"k":50},"o":{"a":0,"k":0},"m":1},
              {"ty":"st","c":{"a":0,"k":[1,1,1,1]},"o":{"a":0,"k":100},"w":{"a":0,"k":4},"lc":2,"lj":2,"bm":0},
              {"ty":"tr","p":{"a":0,"k":[0,0]},"a":{"a":0,"k":[0,0]},"s":{"a":0,"k":[100,100]},"r":{"a":0,"k":0},"o":{"a":0,"k":100}}]}"#,
        );
        let rgba = render_frame(&document(&[&layer, BASE_LAYER]), 64, 64, 0).expect("render");
        assert_eq!(pixel(&rgba, 64, 10, 32), [255, 255, 255, 255]);
        assert_eq!(pixel(&rgba, 64, 50, 32), [255, 0, 0, 255]);
        let right = (0..64)
            .rev()
            .find(|x| {
                let color = pixel(&rgba, 64, *x, 32);
                color[0] > 200 && color[1] > 200 && color[2] > 200
            })
            .expect("trimmed path paints the left half");
        assert!(right <= 34, "trimmed path extends too far right: {right}");
    }

    #[test]
    fn repeater_places_exactly_three_copies_at_the_documented_offsets() {
        let layer = shape_layer(
            r#"{"ty":"gr","it":[
              {"ty":"rc","d":1,"s":{"a":0,"k":[8,8]},"p":{"a":0,"k":[0,0]},"r":{"a":0,"k":0}},
              {"ty":"fl","c":{"a":0,"k":[1,1,0,1]},"o":{"a":0,"k":100},"r":1},
              {"ty":"rp","c":{"a":0,"k":3},"o":{"a":0,"k":0},
               "tr":{"p":{"a":0,"k":[16,0]},"a":{"a":0,"k":[0,0]},"s":{"a":0,"k":[100,100]},
                     "r":{"a":0,"k":0},"so":{"a":0,"k":100},"eo":{"a":0,"k":100}}},
              {"ty":"tr","p":{"a":0,"k":[0,0]},"a":{"a":0,"k":[0,0]},"s":{"a":0,"k":[100,100]},"r":{"a":0,"k":0},"o":{"a":0,"k":100}}]}"#,
        );
        let rgba = render_frame(&document(&[&layer, BASE_LAYER]), 64, 64, 0).expect("render");
        let mut spans = Vec::new();
        let mut start: Option<u32> = None;
        for x in 0..64 {
            let painted = pixel(&rgba, 64, x, 32)[0] > 200
                && pixel(&rgba, 64, x, 32)[1] > 200
                && pixel(&rgba, 64, x, 32)[2] < 60;
            match (painted, start) {
                (true, None) => start = Some(x),
                (false, Some(first)) => {
                    spans.push((first, x - 1));
                    start = None;
                }
                _ => {}
            }
        }
        if let Some(first) = start {
            spans.push((first, 63));
        }
        // Independent oracle: an 8px square centred on x=32 repeated at +16px
        // offsets, clipped by the 64px composition.
        assert_eq!(spans, vec![(28, 35), (44, 51), (60, 63)]);
    }

    fn star_contains(x: f64, y: f64) -> bool {
        let mut points = Vec::new();
        for k in 0..5 {
            for (radius, offset) in [(28.0f64, 0.0f64), (12.0f64, 36.0f64)] {
                let angle = (-90.0 + offset + k as f64 * 72.0).to_radians();
                points.push((
                    32.0 + radius * angle.cos(),
                    32.0 + radius * angle.sin(),
                ));
            }
        }
        let mut inside = false;
        let mut previous = points.len() - 1;
        for current in 0..points.len() {
            let (x1, y1) = points[current];
            let (x2, y2) = points[previous];
            if (y1 > y) != (y2 > y)
                && x < x1 + (y - y1) * (x2 - x1) / (y2 - y1)
            {
                inside = !inside;
            }
            previous = current;
        }
        inside
    }

    #[test]
    fn polystar_matches_an_analytic_polygon_mask() {
        let layer = shape_layer(
            r#"{"ty":"gr","it":[
              {"ty":"sr","sy":1,"pt":{"a":0,"k":5},"p":{"a":0,"k":[0,0]},"r":{"a":0,"k":0},
               "or":{"a":0,"k":28},"os":{"a":0,"k":0},"ir":{"a":0,"k":12},"is":{"a":0,"k":0}},
              {"ty":"fl","c":{"a":0,"k":[1,0,1,1]},"o":{"a":0,"k":100},"r":1},
              {"ty":"tr","p":{"a":0,"k":[0,0]},"a":{"a":0,"k":[0,0]},"s":{"a":0,"k":[100,100]},"r":{"a":0,"k":0},"o":{"a":0,"k":100}}]}"#,
        );
        let rgba = render_frame(&document(&[&layer, BASE_LAYER]), 64, 64, 0).expect("render");
        let mut mismatch = 0;
        let mut covered = 0;
        for y in 0..64 {
            for x in 0..64 {
                let color = pixel(&rgba, 64, x, y);
                let actual = color[0] > 150 && color[2] > 150 && color[1] < 100;
                let expected = star_contains(x as f64 + 0.5, y as f64 + 0.5);
                if actual || expected {
                    covered += 1;
                    if actual != expected {
                        mismatch += 1;
                    }
                }
            }
        }
        assert!(covered > 500, "star did not paint: {covered}");
        assert!(
            mismatch <= 30,
            "star mask differs from the analytic polygon by {mismatch} pixels"
        );
        assert!(pixel(&rgba, 64, 32, 32)[0] > 150);
        assert_eq!(pixel(&rgba, 64, 2, 2), [255, 0, 0, 255]);
    }

    #[test]
    fn malformed_verified_shape_parameters_are_rejected() {
        // Gradient stop array with 6 numbers (not an RGBA stop count).
        let short_gradient = gradient_fill_layer().replace(
            r#"[0,1,0,0,1,0,0,1]"#,
            r#"[0,1,0,0,1,0]"#,
        );
        assert_eq!(
            inspect(&document(&[&short_gradient, BASE_LAYER]))
                .expect_err("short gradient must be rejected")
                .code,
            LOTTIE_DOCUMENT_INVALID
        );
        // A stop outside 0..=1.
        let bad_stop = gradient_fill_layer().replace(
            r#"[0,1,0,0,1,0,0,1]"#,
            r#"[0,1,0,0,1.5,0,0,1]"#,
        );
        assert_eq!(
            inspect(&document(&[&bad_stop, BASE_LAYER]))
                .expect_err("out-of-range stop must be rejected")
                .code,
            LOTTIE_DOCUMENT_INVALID
        );
        // Animated gradient stops are outside the first-batch subset.
        let animated = gradient_fill_layer().replace(
            r#""a":0,"k":[0,1,0,0,1,0,0,1]"#,
            r#""a":1,"k":[0,1,0,0,1,0,0,1]"#,
        );
        assert_eq!(
            inspect(&document(&[&animated, BASE_LAYER]))
                .expect_err("animated gradient must be rejected")
                .code,
            LOTTIE_DOCUMENT_INVALID
        );
        // Trim path without its mode.
        let trim = shape_layer(
            r#"{"ty":"gr","it":[
              {"ty":"sh","ks":{"a":0,"k":{"i":[[0,0],[0,0]],"o":[[0,0],[0,0]],"v":[[-32,0],[32,0]],"c":false}}},
              {"ty":"tm","s":{"a":0,"k":0},"e":{"a":0,"k":50},"o":{"a":0,"k":0}},
              {"ty":"st","c":{"a":0,"k":[1,1,1,1]},"o":{"a":0,"k":100},"w":{"a":0,"k":4},"lc":2,"lj":2,"bm":0},
              {"ty":"tr","p":{"a":0,"k":[0,0]},"a":{"a":0,"k":[0,0]},"s":{"a":0,"k":[100,100]},"r":{"a":0,"k":0},"o":{"a":0,"k":100}}]}"#,
        );
        assert_eq!(
            inspect(&document(&[&trim, BASE_LAYER]))
                .expect_err("trim without mode must be rejected")
                .code,
            LOTTIE_DOCUMENT_INVALID
        );
        // Repeater without its transform.
        let repeater = shape_layer(
            r#"{"ty":"gr","it":[
              {"ty":"rc","d":1,"s":{"a":0,"k":[8,8]},"p":{"a":0,"k":[0,0]},"r":{"a":0,"k":0}},
              {"ty":"fl","c":{"a":0,"k":[1,1,0,1]},"o":{"a":0,"k":100},"r":1},
              {"ty":"rp","c":{"a":0,"k":3},"o":{"a":0,"k":0}},
              {"ty":"tr","p":{"a":0,"k":[0,0]},"a":{"a":0,"k":[0,0]},"s":{"a":0,"k":[100,100]},"r":{"a":0,"k":0},"o":{"a":0,"k":100}}]}"#,
        );
        assert_eq!(
            inspect(&document(&[&repeater, BASE_LAYER]))
                .expect_err("repeater without transform must be rejected")
                .code,
            LOTTIE_DOCUMENT_INVALID
        );
        // Polystar without its type token.
        let star = shape_layer(
            r#"{"ty":"gr","it":[
              {"ty":"sr","pt":{"a":0,"k":5},"p":{"a":0,"k":[0,0]},"r":{"a":0,"k":0},
               "or":{"a":0,"k":28},"os":{"a":0,"k":0},"ir":{"a":0,"k":12},"is":{"a":0,"k":0}},
              {"ty":"fl","c":{"a":0,"k":[1,0,1,1]},"o":{"a":0,"k":100},"r":1},
              {"ty":"tr","p":{"a":0,"k":[0,0]},"a":{"a":0,"k":[0,0]},"s":{"a":0,"k":[100,100]},"r":{"a":0,"k":0},"o":{"a":0,"k":100}}]}"#,
        );
        assert_eq!(
            inspect(&document(&[&star, BASE_LAYER]))
                .expect_err("polystar without type must be rejected")
                .code,
            LOTTIE_DOCUMENT_INVALID
        );
    }

}
