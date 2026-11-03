//! The single shared Caption text layout and rasterization boundary.
//!
//! This module owns the physical caption stage described by the Titles /
//! Graphics / Captions requirements and the shared Program Canvas contract:
//! it turns one already-resolved Core `CaptionStyle` plus cue text into
//! pixels on the display-oriented Program Canvas RGB24 raster.  Preview and
//! Export both reach it through the same `movix.media` entry, so there is no
//! second text layout or glyph rasterizer.
//!
//! Layout uses cosmic-text (fontdb font discovery, HarfRust shaping,
//! unicode-linebreak wrapping and swash glyph rasterization).  The module never
//! reads Project/Timeline semantics, never selects cues, never owns the
//! persistent style values and never touches Python/Qt objects.
//!
//! Documented line layout facts:
//!
//! * explicit `\n` line breaks are preserved;
//! * automatic wrapping uses UAX#14 opportunities and never exceeds
//!   `max_width_fraction * canvas_width`;
//! * the line height is exactly `round(1.2 * font_size_pixels)`; this is the
//!   single line-height contract for caption burn-in;
//! * the font size is `round(size_fraction * canvas_height)` pixels, at
//!   least one pixel;
//! * alignment is resolved inside the tight text block, and `position` is the
//!   block anchor (x = alignment edge, y = vertical centre);
//! * a hard-offset shadow is a shifted copy of the glyph alpha mask with no
//!   blur, and an outline is a separable max-filter dilation of the same mask;
//! * every glyph contributes an 8-bit alpha coverage mask; the caption stage
//!   composites background, shadow, outline and glyphs as straight-alpha
//!   source-over and performs the single final round-half-up when it writes the
//!   region back to RGB24.  The result is byte-deterministic for one input.

use std::collections::{BTreeSet, VecDeque};
use std::panic::{catch_unwind, AssertUnwindSafe};
use std::sync::{Mutex, OnceLock};

use cosmic_text::fontdb;
use cosmic_text::skrifa::{FontRef, MetadataProvider as _};
use cosmic_text::{
    Attrs, Buffer, Color, Family, FontSystem, Metrics, Shaping, Style, SwashCache, Weight,
    Wrap,
};

use crate::executor::{
    MAX_CANVAS_DIMENSION, MAX_CANVAS_FRAME_BYTES, MAX_CANVAS_WORKING_BYTES,
};
use crate::rational::Rational;

/// Maximum caption text length, matching Core `CAPTION_TEXT_MAX_CHARACTERS`.
pub const CAPTION_TEXT_MAX_CHARACTERS: usize = 2048;

/// Fixed caption line height, as a multiple of the resolved font size.
pub const CAPTION_LINE_HEIGHT_SCALE: f64 = 1.2;

/// Runtime peak bytes per caption-region pixel: three f32 channels, the glyph
/// and outline alpha masks, and the two max-filter scratch rows.
const CAPTION_BYTES_PER_REGION_PIXEL: usize = 16;

/// Stable error codes returned across the native/Python boundary.
pub const CAPTION_TEXT_TOO_LONG: &str = "caption_text_too_long";
pub const CAPTION_TEXT_EMPTY: &str = "caption_text_empty";
pub const CAPTION_FONT_MISSING: &str = "caption_font_missing";
pub const CAPTION_LAYOUT_FAILED: &str = "caption_layout_failed";
pub const CAPTION_CANVAS_INVALID: &str = "caption_canvas_invalid";
pub const CAPTION_BUDGET_EXCEEDED: &str = "caption_budget_exceeded";
pub const CAPTION_INVALID_STYLE: &str = "caption_invalid_style";

/// One caption font identity: family + weight + italic posture.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct CaptionFontSpec {
    pub family: String,
    pub weight: u16,
    pub italic: bool,
}

/// One 8-bit RGBA color in the Program color intent.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct CaptionColor {
    pub red: u8,
    pub green: u8,
    pub blue: u8,
    pub alpha: u8,
}

impl CaptionColor {
    pub const fn from_rgba_u32(value: u32) -> Self {
        CaptionColor {
            red: (value >> 24) as u8,
            green: (value >> 16) as u8,
            blue: (value >> 8) as u8,
            alpha: value as u8,
        }
    }

}

/// Closed horizontal alignment inside the tight caption text block.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum CaptionAlignment {
    Left,
    Center,
    Right,
}

impl CaptionAlignment {
    pub fn parse(value: &str) -> Option<Self> {
        match value {
            "left" => Some(CaptionAlignment::Left),
            "center" => Some(CaptionAlignment::Center),
            "right" => Some(CaptionAlignment::Right),
            _ => None,
        }
    }
}

/// One enabled/disabled outline around every glyph.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct CaptionOutlineSpec {
    pub enabled: bool,
    pub width_fraction: Rational,
    pub color: CaptionColor,
}

/// One hard-offset shadow behind every glyph.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct CaptionShadowSpec {
    pub enabled: bool,
    pub offset_x_fraction: Rational,
    pub offset_y_fraction: Rational,
    pub color: CaptionColor,
}

/// One solid padded rectangle behind the text block.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct CaptionBackgroundSpec {
    pub enabled: bool,
    pub color: CaptionColor,
    pub padding_fraction: Rational,
}

/// The resolved, immutable visual style of one caption paint.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct CaptionStyleSpec {
    pub font: CaptionFontSpec,
    pub size_fraction: Rational,
    pub color: CaptionColor,
    pub alignment: CaptionAlignment,
    pub outline: CaptionOutlineSpec,
    pub shadow: CaptionShadowSpec,
    pub background: CaptionBackgroundSpec,
    pub position_x_fraction: Rational,
    pub position_y_fraction: Rational,
    pub max_width_fraction: Rational,
}

/// One text + style render request.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct CaptionRenderRequest {
    pub text: String,
    pub style: CaptionStyleSpec,
}

/// One resolved text block painted by the shared text rasterizer.
///
/// Both the Caption stage and the Title/Lower Third stage reach the same
/// cosmic-text layout and glyph rasterizer through `paint_text_block`. The style
/// carries the already-validated Core fractions; `line_spacing` and
/// `letter_spacing` are rendering-only multipliers resolved by the caller from
/// its own exact persistent values (captions use a fixed line height and no
/// letter spacing, Titles/Lower Thirds use their own Core fractions).
#[derive(Debug, Clone, PartialEq)]
pub(crate) struct TextBlockSpec {
    pub text: String,
    pub style: CaptionStyleSpec,
    pub line_spacing: f64,
    pub letter_spacing: f64,
    pub reveal: Option<TextRevealSpec>,
}

/// Closed per-character reveal presets of one text block.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum TextRevealPreset {
    /// Snap each grapheme cluster on at its slot start.
    Appear,
    /// Ramp each grapheme cluster over exactly one slot.
    Fade,
}

impl TextRevealPreset {
    pub fn parse(value: &str) -> Option<Self> {
        match value {
            "appear" => Some(TextRevealPreset::Appear),
            "fade" => Some(TextRevealPreset::Fade),
            _ => None,
        }
    }
}

/// Closed easing set applied to the whole reveal progress.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum TextRevealEasing {
    Linear,
    EaseIn,
    EaseOut,
    EaseInOut,
}

impl TextRevealEasing {
    pub fn parse(value: &str) -> Option<Self> {
        match value {
            "linear" => Some(TextRevealEasing::Linear),
            "ease_in" => Some(TextRevealEasing::EaseIn),
            "ease_out" => Some(TextRevealEasing::EaseOut),
            "ease_in_out" => Some(TextRevealEasing::EaseInOut),
            _ => None,
        }
    }

    /// Apply this easing to one already-clamped progress value in `[0, 1]`.
    fn apply(self, progress: f64) -> f64 {
        let u = progress.clamp(0.0, 1.0);
        match self {
            TextRevealEasing::Linear => u,
            TextRevealEasing::EaseIn => u * u,
            TextRevealEasing::EaseOut => 1.0 - (1.0 - u) * (1.0 - u),
            TextRevealEasing::EaseInOut => {
                if u < 0.5 {
                    2.0 * u * u
                } else {
                    1.0 - 2.0 * (1.0 - u) * (1.0 - u)
                }
            }
        }
    }
}

/// One resolved per-character reveal of a text block for one program frame.
///
/// `elapsed` and `duration` are exact rational seconds measured from the
/// owning object's start; the text stage owns the grapheme segmentation, the
/// slot schedule and the alpha policy, so Preview and Export resolve one frame
/// identically without a second Python implementation.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) struct TextRevealSpec {
    pub preset: TextRevealPreset,
    pub easing: TextRevealEasing,
    pub elapsed: Rational,
    pub duration: Rational,
}

impl TextRevealSpec {
    /// The reveal progress in `[0, 1]` after easing, or `None` when the exact
    /// duration is not a usable positive value.
    fn eased_progress(&self) -> Option<f64> {
        if self.duration.den == 0 || self.duration.num <= 0 {
            return None;
        }
        if self.elapsed.den == 0 {
            return None;
        }
        let elapsed = self.elapsed.num as f64 / self.elapsed.den as f64;
        let duration = self.duration.num as f64 / self.duration.den as f64;
        if !elapsed.is_finite() || !duration.is_finite() || duration <= 0.0 {
            return None;
        }
        Some(self.easing.apply((elapsed / duration).clamp(0.0, 1.0)))
    }

    /// Alpha of one grapheme slot at the eased progress.
    fn slot_alpha(&self, progress: f64, slot: usize, slots: usize) -> f64 {
        if slots == 0 {
            return 1.0;
        }
        let position = progress * slots as f64 - slot as f64;
        match self.preset {
            TextRevealPreset::Appear => {
                if position >= 0.0 {
                    1.0
                } else {
                    0.0
                }
            }
            TextRevealPreset::Fade => position.clamp(0.0, 1.0),
        }
    }
}

/// Font observation used by reliability gating before a burn-in.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct CaptionFontObservation {
    pub available: bool,
    pub resolved_family: Option<String>,
    pub matched_weight: u16,
    pub matched_italic: bool,
}

/// One successful caption paint result.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct CaptionRenderReport {
    pub used_fallback: bool,
    pub missing_glyphs: Vec<u32>,
    pub resolved_family: String,
    pub layout_width: u32,
    pub layout_height: u32,
}

/// A typed caption failure.  `code` is the stable token mapped to
/// `movix.media.MediaError`.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct CaptionError {
    pub code: String,
    pub message: String,
}

impl CaptionError {
    pub fn new(code: &str, message: impl Into<String>) -> Self {
        CaptionError {
            code: code.to_string(),
            message: message.into(),
        }
    }

    fn text_too_long(length: usize) -> Self {
        CaptionError::new(
            CAPTION_TEXT_TOO_LONG,
            format!(
                "Caption text length {length} exceeds the supported maximum \
                 {CAPTION_TEXT_MAX_CHARACTERS}"
            ),
        )
    }

    fn text_empty() -> Self {
        CaptionError::new(
            CAPTION_TEXT_EMPTY,
            "Caption text must not be empty or whitespace only",
        )
    }

    fn font_missing(family: &str) -> Self {
        CaptionError::new(
            CAPTION_FONT_MISSING,
            format!("Caption font family '{family}' is not installed"),
        )
    }

    fn layout_failed(detail: impl Into<String>) -> Self {
        CaptionError::new(CAPTION_LAYOUT_FAILED, detail)
    }

    fn canvas_invalid(detail: impl Into<String>) -> Self {
        CaptionError::new(CAPTION_CANVAS_INVALID, detail)
    }

    fn budget_exceeded(detail: impl Into<String>) -> Self {
        CaptionError::new(CAPTION_BUDGET_EXCEEDED, detail)
    }

    fn invalid_style(detail: impl Into<String>) -> Self {
        CaptionError::new(CAPTION_INVALID_STYLE, detail)
    }
}

pub(crate) struct SelectedFace {
    pub id: fontdb::ID,
    pub canonical_family: String,
    pub matched_weight: u16,
    pub matched_italic: bool,
}

pub(crate) struct FontRuntime {
    font_system: FontSystem,
    swash_cache: SwashCache,
}

impl FontRuntime {
    fn new() -> Self {
        FontRuntime {
            font_system: FontSystem::new(),
            swash_cache: SwashCache::new(),
        }
    }
}

static FONT_RUNTIME: OnceLock<Mutex<FontRuntime>> = OnceLock::new();

pub(crate) fn with_runtime<T>(f: impl FnOnce(&mut FontRuntime) -> T) -> T {
    let runtime = FONT_RUNTIME.get_or_init(|| Mutex::new(FontRuntime::new()));
    let mut guard = match runtime.lock() {
        Ok(guard) => guard,
        // A previous third-party panic must not permanently disable captions.
        Err(poisoned) => poisoned.into_inner(),
    };
    f(&mut guard)
}

fn style_distance(italic: bool, style: Style) -> u32 {
    match (italic, style) {
        (false, Style::Normal) | (true, Style::Italic) => 0,
        (true, Style::Oblique) | (false, Style::Oblique) => 1,
        (false, Style::Italic) | (true, Style::Normal) => 2,
    }
}

pub(crate) fn select_face(
    db: &fontdb::Database,
    font: &CaptionFontSpec,
) -> Option<SelectedFace> {
    let requested = font.family.trim().to_lowercase();
    if requested.is_empty() {
        return None;
    }
    let mut best: Option<(u32, u32, u16, fontdb::ID, String)> = None;
    for face in db.faces() {
        let Some((canonical, _)) = face
            .families
            .iter()
            .find(|(name, _)| name.trim().to_lowercase() == requested)
        else {
            continue;
        };
        let weight_diff = (face.weight.0 as i32 - font.weight as i32).unsigned_abs();
        let style_diff = style_distance(font.italic, face.style);
        let candidate = (weight_diff, style_diff, face.weight.0, face.id, canonical.clone());
        let replace = match &best {
            None => true,
            Some(current) => {
                (candidate.0, candidate.1, candidate.2, candidate.3)
                    < (current.0, current.1, current.2, current.3)
            }
        };
        if replace {
            best = Some(candidate);
        }
    }
    best.map(|(_, _, weight, id, canonical)| SelectedFace {
        id,
        canonical_family: canonical,
        matched_weight: weight,
        matched_italic: db
            .face(id)
            .map(|face| face.style != Style::Normal)
            .unwrap_or(false),
    })
}

pub(crate) fn face_missing_codepoints(
    db: &fontdb::Database,
    id: fontdb::ID,
    codepoints: &BTreeSet<u32>,
) -> BTreeSet<u32> {
    let mut missing = BTreeSet::new();
    if codepoints.is_empty() {
        return missing;
    }
    let covered = db
        .with_face_data(id, |data, index| {
            let Ok(font) = FontRef::from_index(data, index) else {
                return BTreeSet::new();
            };
            let charmap = font.charmap();
            codepoints
                .iter()
                .copied()
                .filter(|codepoint| charmap.map(*codepoint).is_some())
                .collect::<BTreeSet<u32>>()
        })
        .unwrap_or_default();
    for codepoint in codepoints {
        if !covered.contains(codepoint) {
            missing.insert(*codepoint);
        }
    }
    missing
}

pub(crate) fn wanted_codepoints(texts: &[String]) -> BTreeSet<u32> {
    let mut codepoints = BTreeSet::new();
    for text in texts {
        for character in text.chars() {
            if character == '\n' || character == '\r' || character == ' ' {
                continue;
            }
            codepoints.insert(character as u32);
        }
    }
    codepoints
}

/// Return every installed font family, sorted and deduplicated.
pub fn font_families() -> Vec<String> {
    catch_unwind(AssertUnwindSafe(|| {
        with_runtime(|runtime| {
            let mut families: Vec<String> = runtime
                .font_system
                .db()
                .faces()
                .flat_map(|face| face.families.iter().map(|(name, _)| name.clone()))
                .filter(|name| !name.trim().is_empty())
                .collect();
            families.sort();
            families.dedup();
            families
        })
    }))
    .unwrap_or_default()
}

/// Observe whether the requested family exists and which face is the closest
/// installed match for weight/posture.
pub fn observe_font(font: &CaptionFontSpec) -> CaptionFontObservation {
    let unavailable = CaptionFontObservation {
        available: false,
        resolved_family: None,
        matched_weight: font.weight,
        matched_italic: font.italic,
    };
    catch_unwind(AssertUnwindSafe(|| {
        with_runtime(|runtime| match select_face(runtime.font_system.db(), font) {
            Some(face) => CaptionFontObservation {
                available: true,
                resolved_family: Some(face.canonical_family),
                matched_weight: face.matched_weight,
                matched_italic: face.matched_italic,
            },
            None => CaptionFontObservation {
                available: false,
                resolved_family: None,
                matched_weight: font.weight,
                matched_italic: font.italic,
            },
        })
    }))
    .unwrap_or(unavailable)
}

/// Return the sorted, deduplicated code points that the selected face itself
/// does not cover.  Space and newline are ignored; no fallback face is used.
pub fn missing_glyphs(font: &CaptionFontSpec, texts: &[String]) -> Vec<u32> {
    catch_unwind(AssertUnwindSafe(|| {
        with_runtime(|runtime| {
            let Some(face) = select_face(runtime.font_system.db(), font) else {
                return Vec::new();
            };
            let codepoints = wanted_codepoints(texts);
            face_missing_codepoints(runtime.font_system.db(), face.id, &codepoints)
                .into_iter()
                .collect()
        })
    }))
    .unwrap_or_default()
}

pub(crate) fn rounded_scale(
    value: &Rational,
    scale: u32,
    field: &str,
) -> Result<i64, CaptionError> {
    let product = Rational::from_i64(scale as i64)
        .checked_mul(value)
        .ok_or_else(|| CaptionError::invalid_style(format!("{field} is not representable")))?;
    product
        .checked_round_to_i64()
        .ok_or_else(|| CaptionError::invalid_style(format!("{field} is not representable")))
}

fn checked_region_bytes(pixels: usize) -> Result<usize, CaptionError> {
    pixels
        .checked_mul(CAPTION_BYTES_PER_REGION_PIXEL)
        .ok_or_else(|| CaptionError::budget_exceeded("Caption region working set is not representable"))
}

struct PlacedGlyph {
    physical: cosmic_text::PhysicalGlyph,
    missing: bool,
    fallback: bool,
    reveal: f64,
}

struct RunLayout {
    line_w: f32,
    baseline_offset: f32,
    glyphs: Vec<cosmic_text::LayoutGlyph>,
    text: String,
}

/// Assign one reveal slot to every grapheme cluster of the laid-out text.
///
/// A glyph keeps its cluster range (glyph.start..glyph.end) from the shaper, so
/// combining marks, emoji sequences and ligatures that expand to several glyphs
/// share one slot instead of being cut per code unit. Whitespace-only clusters
/// (spaces, tabs, and the implicit line boundaries between runs) advance the
/// layout but consume no slot, so a reveal never waits on invisible characters.
/// Returns one slot index per glyph (``None`` for whitespace) and the total.
fn reveal_slot_indices(runs: &[RunLayout]) -> (Vec<Vec<Option<usize>>>, usize) {
    let mut slots_by_run: Vec<Vec<Option<usize>>> = Vec::with_capacity(runs.len());
    let mut next_slot = 0usize;
    for run in runs {
        let mut slots: Vec<Option<usize>> = Vec::with_capacity(run.glyphs.len());
        let mut previous: Option<(usize, usize)> = None;
        let mut current: Option<usize> = None;
        for glyph in &run.glyphs {
            let start = glyph.start.min(run.text.len());
            let end = glyph.end.min(run.text.len()).max(start);
            if previous == Some((start, end)) {
                slots.push(current);
                continue;
            }
            previous = Some((start, end));
            let cluster = &run.text[start..end];
            if cluster.chars().any(|character| !character.is_whitespace()) {
                current = Some(next_slot);
                next_slot += 1;
            } else {
                current = None;
            }
            slots.push(current);
        }
        slots_by_run.push(slots);
    }
    (slots_by_run, next_slot)
}

/// Paint one caption over an existing tightly packed RGB24 canvas.
///
/// `rgb` must be `width * height * 3` bytes.  The canvas is modified in
/// place; a fully out-of-canvas block leaves it untouched and still returns a
/// report.  `allow_fallback` is the only switch that permits a missing glyph
/// to be drawn from a system fallback face (restricted preview only).
pub fn paint_rgb24(
    rgb: &mut [u8],
    width: u32,
    height: u32,
    request: &CaptionRenderRequest,
    allow_fallback: bool,
) -> Result<CaptionRenderReport, CaptionError> {
    let expected = (width as usize)
        .checked_mul(height as usize)
        .and_then(|pixels| pixels.checked_mul(3))
        .ok_or_else(|| CaptionError::canvas_invalid("RGB24 canvas size is not representable"))?;
    if width == 0 || height == 0 {
        return Err(CaptionError::canvas_invalid(
            "Caption canvas dimensions must be positive",
        ));
    }
    if width > MAX_CANVAS_DIMENSION || height > MAX_CANVAS_DIMENSION {
        return Err(CaptionError::canvas_invalid(format!(
            "Caption canvas {width}x{height} exceeds the maximum supported dimension \
             {MAX_CANVAS_DIMENSION}"
        )));
    }
    if rgb.len() != expected {
        return Err(CaptionError::canvas_invalid(format!(
            "Caption canvas must be tightly packed RGB24: expected {expected} bytes, got {}",
            rgb.len()
        )));
    }
    if expected > MAX_CANVAS_FRAME_BYTES {
        return Err(CaptionError::canvas_invalid(format!(
            "Caption canvas requires {expected} bytes, above the shared frame budget \
             {MAX_CANVAS_FRAME_BYTES}"
        )));
    }
    let text_length = request.text.chars().count();
    if text_length > CAPTION_TEXT_MAX_CHARACTERS {
        return Err(CaptionError::text_too_long(text_length));
    }
    if request.text.trim().is_empty() {
        return Err(CaptionError::text_empty());
    }
    let block = TextBlockSpec {
        text: request.text.clone(),
        style: request.style.clone(),
        line_spacing: CAPTION_LINE_HEIGHT_SCALE,
        letter_spacing: 0.0,
        reveal: None,
    };
    catch_unwind(AssertUnwindSafe(|| {
        with_runtime(|runtime| {
            paint_text_block(runtime, rgb, width, height, &block, allow_fallback)
        })
    }))
    .unwrap_or_else(|_| {
        Err(CaptionError::layout_failed(
            "Caption layout or rasterization failed unexpectedly",
        ))
    })
}

/// Paint one resolved text block over an existing tightly packed RGB24 canvas.
///
/// This is the one text layout and glyph rasterization entry: the Caption stage
/// and the Title/Lower Third stage both call it, so Preview and Export can never
/// disagree about font selection, line breaking, line/letter spacing, outline,
/// shadow, background, alpha compositing or canvas-normalised placement.
pub(crate) fn paint_text_block(
    runtime: &mut FontRuntime,
    rgb: &mut [u8],
    width: u32,
    height: u32,
    block: &TextBlockSpec,
    allow_fallback: bool,
) -> Result<CaptionRenderReport, CaptionError> {
    let style = &block.style;
    let face = select_face(runtime.font_system.db(), &style.font)
        .ok_or_else(|| CaptionError::font_missing(&style.font.family))?;

    let codepoints = wanted_codepoints(std::slice::from_ref(&block.text));
    let missing = face_missing_codepoints(runtime.font_system.db(), face.id, &codepoints);
    let missing_glyphs: Vec<u32> = missing.iter().copied().collect();

    let font_size_i = rounded_scale(&style.size_fraction, height, "size_fraction")?;
    if font_size_i < 1 {
        return Err(CaptionError::invalid_style(
            "Caption font size must resolve to at least one pixel",
        ));
    }
    let font_size = u32::try_from(font_size_i)
        .map_err(|_| CaptionError::invalid_style("Caption font size is not representable"))?;
    let line_height = (block.line_spacing * font_size as f64).max(1.0);
    let letter_spacing_px = (block.letter_spacing * font_size as f64) as f32;

    let max_width_i = rounded_scale(&style.max_width_fraction, width, "max_width_fraction")?;
    let max_width = max_width_i.max(1) as f32;

    let attrs = Attrs::new()
        .family(Family::Name(&face.canonical_family))
        .weight(Weight(style.font.weight))
        .style(if style.font.italic {
            Style::Italic
        } else {
            Style::Normal
        });
    let metrics = Metrics::new(font_size as f32, line_height as f32);
    let mut buffer = Buffer::new(&mut runtime.font_system, metrics);
    buffer.set_size(Some(max_width), None);
    buffer.set_wrap(Wrap::WordOrGlyph);
    buffer.set_text(&block.text, &attrs, Shaping::Advanced, None);
    buffer.shape_until_scroll(&mut runtime.font_system, false);

    let runs: Vec<RunLayout> = buffer
        .layout_runs()
        .map(|run| RunLayout {
            line_w: run.line_w,
            baseline_offset: run.line_y - run.line_top,
            glyphs: run.glyphs.to_vec(),
            text: run.text.to_string(),
        })
        .collect();
    if runs.is_empty() {
        return Err(CaptionError::layout_failed(
            "Caption layout produced no visual line",
        ));
    }
    let line_count = runs.len();
    let layout_width_f = runs
        .iter()
        .map(|run| run.line_w)
        .fold(0.0f32, f32::max);
    if !layout_width_f.is_finite() {
        return Err(CaptionError::layout_failed(
            "Caption layout width is not finite",
        ));
    }
    let layout_width = (layout_width_f.ceil().max(0.0) as u64)
        .try_into()
        .map_err(|_| CaptionError::layout_failed("Caption layout width is not representable"))?;
    let layout_height_f = (line_count as f64) * line_height;
    if !layout_height_f.is_finite() {
        return Err(CaptionError::layout_failed(
            "Caption layout height is not finite",
        ));
    }
    let layout_height = ((layout_height_f + 0.5).floor().max(1.0) as u64)
        .try_into()
        .map_err(|_| CaptionError::layout_failed("Caption layout height is not representable"))?;

    let anchor_x = rounded_scale(&style.position_x_fraction, width, "position_x_fraction")?;
    let anchor_y = rounded_scale(&style.position_y_fraction, height, "position_y_fraction")?;
    let alignment_offset = match style.alignment {
        CaptionAlignment::Left => 0.0,
        CaptionAlignment::Center => layout_width as f64 / 2.0,
        CaptionAlignment::Right => layout_width as f64,
    };
    let block_left = anchor_x as f64 - alignment_offset;
    let block_top = anchor_y as f64 - layout_height as f64 / 2.0;

    let padding = if style.background.enabled {
        rounded_scale(&style.background.padding_fraction, height, "padding_fraction")?
    } else {
        0
    };
    let outline_radius = if style.outline.enabled {
        rounded_scale(&style.outline.width_fraction, height, "outline_width_fraction")?.max(0)
    } else {
        0
    };
    let shadow_dx = if style.shadow.enabled {
        rounded_scale(&style.shadow.offset_x_fraction, height, "shadow_offset_x_fraction")?
    } else {
        0
    };
    let shadow_dy = if style.shadow.enabled {
        rounded_scale(&style.shadow.offset_y_fraction, height, "shadow_offset_y_fraction")?
    } else {
        0
    };

    let (reveal_slots, reveal_slot_count) = reveal_slot_indices(&runs);
    let reveal_progress = block.reveal.and_then(|spec| spec.eased_progress());
    let mut placed: Vec<PlacedGlyph> = Vec::new();
    for (line_index, run) in runs.iter().enumerate() {
        let line_top = block_top + line_index as f64 * line_height;
        let baseline = (line_top + run.baseline_offset as f64) as f32;
        let line_offset = match style.alignment {
            CaptionAlignment::Left => 0.0,
            CaptionAlignment::Center => ((layout_width_f - run.line_w) / 2.0).max(0.0),
            CaptionAlignment::Right => (layout_width_f - run.line_w).max(0.0),
        };
        let mut origin_x = (block_left + line_offset as f64) as f32;
        for (glyph_index, glyph) in run.glyphs.iter().enumerate() {
            let start = glyph.start.min(run.text.len());
            let end = glyph.end.min(run.text.len()).max(start);
            let cluster = &run.text[start..end];
            let missing_glyph = glyph.glyph_id == 0
                || cluster
                    .chars()
                    .any(|character| missing.contains(&(character as u32)));
            let fallback = glyph.font_id != face.id;
            let reveal = match (block.reveal, reveal_progress) {
                (Some(spec), Some(progress)) => reveal_slots
                    .get(line_index)
                    .and_then(|slots| slots.get(glyph_index))
                    .and_then(|slot| *slot)
                    .map_or(1.0, |slot| {
                        spec.slot_alpha(progress, slot, reveal_slot_count)
                    }),
                _ => 1.0,
            };
            placed.push(PlacedGlyph {
                physical: glyph.physical((origin_x, baseline), 1.0),
                missing: missing_glyph,
                fallback,
                reveal,
            });
            if letter_spacing_px != 0.0 && run.text[start..end].chars().next().is_some() {
                origin_x += letter_spacing_px;
            }
        }
    }

    let glyph_margin = font_size as f64 * 2.0;
    let effect_margin = padding.max(0) as f64
        + outline_radius as f64
        + (shadow_dx.unsigned_abs() as f64).max(shadow_dy.unsigned_abs() as f64);
    let margin = glyph_margin + effect_margin + 2.0;
    let text_left = block_left;
    let text_right = block_left + layout_width as f64;
    let text_top = block_top;
    let text_bottom = block_top + layout_height as f64;
    let region_left = (text_left - margin).floor().max(0.0) as i64;
    let region_top = (text_top - margin).floor().max(0.0) as i64;
    let region_right = (text_right + margin).ceil().min(width as f64) as i64;
    let region_bottom = (text_bottom + margin).ceil().min(height as f64) as i64;
    if region_right <= region_left || region_bottom <= region_top {
        return Ok(CaptionRenderReport {
            used_fallback: false,
            missing_glyphs,
            resolved_family: face.canonical_family,
            layout_width,
            layout_height,
        });
    }
    let region_width = (region_right - region_left) as usize;
    let region_height = (region_bottom - region_top) as usize;
    let region_pixels = region_width
        .checked_mul(region_height)
        .ok_or_else(|| CaptionError::budget_exceeded("Caption region is not representable"))?;
    let working_bytes = checked_region_bytes(region_pixels)?;
    if working_bytes > MAX_CANVAS_WORKING_BYTES {
        return Err(CaptionError::budget_exceeded(format!(
            "Caption region requires {working_bytes} working bytes, above the shared \
             budget {MAX_CANVAS_WORKING_BYTES}"
        )));
    }

    let mut accumulator = vec![0.0f32; region_pixels * 3];
    for row in 0..region_height {
        let source_row = (region_top as usize + row) * width as usize + region_left as usize;
        let target_row = row * region_width;
        for column in 0..region_width {
            let source = (source_row + column) * 3;
            let target = (target_row + column) * 3;
            accumulator[target] = rgb[source] as f32;
            accumulator[target + 1] = rgb[source + 1] as f32;
            accumulator[target + 2] = rgb[source + 2] as f32;
        }
    }

    let mut glyph_mask = vec![0u8; region_pixels];
    let mut used_fallback = false;
    for glyph in &placed {
        let paint_glyph = if glyph.missing {
            allow_fallback && glyph.fallback && glyph.physical.cache_key.glyph_id != 0
        } else {
            glyph.physical.cache_key.glyph_id != 0
        };
        if !paint_glyph {
            continue;
        }
        if glyph.missing && glyph.fallback {
            used_fallback = true;
        }
        let origin_x = glyph.physical.x - region_left as i32;
        let origin_y = glyph.physical.y - region_top as i32;
        let cache_key = glyph.physical.cache_key;
        runtime.swash_cache.with_pixels(
            &mut runtime.font_system,
            cache_key,
            Color::rgba(255, 255, 255, 255),
            |x, y, color| {
                let alpha = round_half_up(color.a() as f32 * glyph.reveal as f32);
                if alpha == 0 {
                    return;
                }
                let target_x = origin_x + x;
                let target_y = origin_y + y;
                if target_x < 0
                    || target_y < 0
                    || target_x >= region_width as i32
                    || target_y >= region_height as i32
                {
                    return;
                }
                let index = target_y as usize * region_width + target_x as usize;
                if alpha > glyph_mask[index] {
                    glyph_mask[index] = alpha;
                }
            },
        );
    }

    if style.background.enabled {
        let background_left = text_left - padding as f64;
        let background_right = text_right + padding as f64;
        let background_top = text_top - padding as f64;
        let background_bottom = text_bottom + padding as f64;
        let left = (background_left.floor() as i64).max(region_left);
        let right = (background_right.ceil() as i64).min(region_right);
        let top = (background_top.floor() as i64).max(region_top);
        let bottom = (background_bottom.ceil() as i64).min(region_bottom);
        for y in top..bottom {
            for x in left..right {
                let index = (y - region_top) as usize * region_width + (x - region_left) as usize;
                blend_pixel(&mut accumulator, index, style.background.color, 255);
            }
        }
    }

    if style.shadow.enabled {
        for y in 0..region_height {
            for x in 0..region_width {
                let coverage = glyph_mask[y * region_width + x];
                if coverage == 0 {
                    continue;
                }
                let target_x = x as i64 + shadow_dx;
                let target_y = y as i64 + shadow_dy;
                if target_x < 0
                    || target_y < 0
                    || target_x >= region_width as i64
                    || target_y >= region_height as i64
                {
                    continue;
                }
                let index = target_y as usize * region_width + target_x as usize;
                blend_pixel(&mut accumulator, index, style.shadow.color, coverage);
            }
        }
    }

    if style.outline.enabled && outline_radius > 0 {
        let outline_mask = max_filter(
            &glyph_mask,
            region_width,
            region_height,
            outline_radius as usize,
        );
        for index in 0..region_pixels {
            let coverage = outline_mask[index];
            if coverage != 0 {
                blend_pixel(&mut accumulator, index, style.outline.color, coverage);
            }
        }
    }

    for index in 0..region_pixels {
        let coverage = glyph_mask[index];
        if coverage != 0 {
            blend_pixel(&mut accumulator, index, style.color, coverage);
        }
    }

    for row in 0..region_height {
        let target_row = (region_top as usize + row) * width as usize + region_left as usize;
        let source_row = row * region_width;
        for column in 0..region_width {
            let source = (source_row + column) * 3;
            let target = (target_row + column) * 3;
            rgb[target] = round_half_up(accumulator[source]);
            rgb[target + 1] = round_half_up(accumulator[source + 1]);
            rgb[target + 2] = round_half_up(accumulator[source + 2]);
        }
    }

    Ok(CaptionRenderReport {
        used_fallback,
        missing_glyphs,
        resolved_family: face.canonical_family,
        layout_width,
        layout_height,
    })
}

#[inline]
pub(crate) fn blend_pixel(accumulator: &mut [f32], index: usize, color: CaptionColor, coverage: u8) {
    if coverage == 0 || color.alpha == 0 {
        return;
    }
    let alpha = (coverage as f32 / 255.0) * (color.alpha as f32 / 255.0);
    if alpha <= 0.0 {
        return;
    }
    let target = index * 3;
    accumulator[target] = color.red as f32 * alpha + accumulator[target] * (1.0 - alpha);
    accumulator[target + 1] =
        color.green as f32 * alpha + accumulator[target + 1] * (1.0 - alpha);
    accumulator[target + 2] =
        color.blue as f32 * alpha + accumulator[target + 2] * (1.0 - alpha);
}

#[inline]
pub(crate) fn round_half_up(value: f32) -> u8 {
    let rounded = (value + 0.5).floor();
    if rounded <= 0.0 {
        0
    } else if rounded >= 255.0 {
        255
    } else {
        rounded as u8
    }
}

/// Separable two-pass maximum filter; used to dilate the glyph alpha mask into
/// the hard outline mask.  A monotonic deque keeps the pass O(pixels).
fn max_filter(source: &[u8], width: usize, height: usize, radius: usize) -> Vec<u8> {
    if width == 0 || height == 0 || radius == 0 {
        return source.to_vec();
    }
    let mut horizontal = vec![0u8; width * height];
    let mut deque: VecDeque<usize> = VecDeque::new();
    for y in 0..height {
        deque.clear();
        let row = y * width;
        let high = radius.min(width - 1);
        for x in 0..=high {
            while let Some(&back) = deque.back() {
                if source[row + back] <= source[row + x] {
                    deque.pop_back();
                } else {
                    break;
                }
            }
            deque.push_back(x);
        }
        for x in 0..width {
            horizontal[row + x] = source[row + deque[0]];
            if x >= radius {
                while deque.front().is_some_and(|front| *front <= x - radius) {
                    deque.pop_front();
                }
            }
            let add = x + radius + 1;
            if add < width {
                while let Some(&back) = deque.back() {
                    if source[row + back] <= source[row + add] {
                        deque.pop_back();
                    } else {
                        break;
                    }
                }
                deque.push_back(add);
            }
        }
    }
    let mut output = vec![0u8; width * height];
    for x in 0..width {
        deque.clear();
        let high = radius.min(height - 1);
        for y in 0..=high {
            while let Some(&back) = deque.back() {
                if horizontal[back * width + x] <= horizontal[y * width + x] {
                    deque.pop_back();
                } else {
                    break;
                }
            }
            deque.push_back(y);
        }
        for y in 0..height {
            output[y * width + x] = horizontal[deque[0] * width + x];
            if y >= radius {
                while deque.front().is_some_and(|front| *front <= y - radius) {
                    deque.pop_front();
                }
            }
            let add = y + radius + 1;
            if add < height {
                while let Some(&back) = deque.back() {
                    if horizontal[back * width + x] <= horizontal[add * width + x] {
                        deque.pop_back();
                    } else {
                        break;
                    }
                }
                deque.push_back(add);
            }
        }
    }
    output
}

#[cfg(test)]
mod tests {
    use super::*;

    fn fraction(numerator: i64, denominator: i64) -> Rational {
        Rational::new(numerator, denominator)
    }

    fn color(red: u8, green: u8, blue: u8, alpha: u8) -> CaptionColor {
        CaptionColor {
            red,
            green,
            blue,
            alpha,
        }
    }

    fn style(family: &str) -> CaptionStyleSpec {
        CaptionStyleSpec {
            font: CaptionFontSpec {
                family: family.to_string(),
                weight: 400,
                italic: false,
            },
            size_fraction: fraction(1, 10),
            color: color(255, 255, 255, 255),
            alignment: CaptionAlignment::Center,
            outline: CaptionOutlineSpec {
                enabled: false,
                width_fraction: fraction(1, 500),
                color: color(0, 0, 0, 255),
            },
            shadow: CaptionShadowSpec {
                enabled: false,
                offset_x_fraction: fraction(3, 1000),
                offset_y_fraction: fraction(3, 1000),
                color: color(0, 0, 0, 160),
            },
            background: CaptionBackgroundSpec {
                enabled: false,
                color: color(0, 0, 0, 160),
                padding_fraction: fraction(1, 125),
            },
            position_x_fraction: fraction(1, 2),
            position_y_fraction: fraction(1, 2),
            max_width_fraction: fraction(4, 5),
        }
    }

    fn request(text: &str, style: CaptionStyleSpec) -> CaptionRenderRequest {
        CaptionRenderRequest {
            text: text.to_string(),
            style,
        }
    }

    fn render(
        text: &str,
        style: CaptionStyleSpec,
        width: u32,
        height: u32,
        allow_fallback: bool,
    ) -> (Vec<u8>, CaptionRenderReport) {
        let mut rgb = vec![0u8; width as usize * height as usize * 3];
        let report = paint_rgb24(
            &mut rgb,
            width,
            height,
            &request(text, style),
            allow_fallback,
        )
        .expect("caption paint should succeed");
        (rgb, report)
    }

    fn first_family() -> Option<String> {
        let families = font_families();
        for candidate in [
            "Arial",
            "Segoe UI",
            "Calibri",
            "DejaVu Sans",
            "Liberation Sans",
        ] {
            if families
                .iter()
                .any(|family| family.eq_ignore_ascii_case(candidate))
            {
                return Some(candidate.to_string());
            }
        }
        families.first().cloned()
    }

    fn latin_font() -> Option<String> {
        let families = font_families();
        for candidate in ["Arial", "Segoe UI", "Calibri"] {
            if families
                .iter()
                .any(|family| family.eq_ignore_ascii_case(candidate))
            {
                let font = CaptionFontSpec {
                    family: candidate.to_string(),
                    weight: 400,
                    italic: false,
                };
                if missing_glyphs(&font, &["A".to_string()]).is_empty() {
                    return Some(candidate.to_string());
                }
            }
        }
        first_family()
    }

    fn bbox(
        rgb: &[u8],
        width: u32,
        height: u32,
        predicate: impl Fn(u8, u8, u8) -> bool,
    ) -> Option<(u32, u32, u32, u32)> {
        let mut left = width;
        let mut right = 0u32;
        let mut top = height;
        let mut bottom = 0u32;
        let mut found = false;
        for y in 0..height {
            for x in 0..width {
                let offset = ((y * width + x) * 3) as usize;
                if predicate(rgb[offset], rgb[offset + 1], rgb[offset + 2]) {
                    found = true;
                    left = left.min(x);
                    right = right.max(x);
                    top = top.min(y);
                    bottom = bottom.max(y);
                }
            }
        }
        found.then_some((left, top, right, bottom))
    }

    fn white(rgb: &[u8], width: u32, height: u32) -> Option<(u32, u32, u32, u32)> {
        bbox(rgb, width, height, |red, green, blue| {
            red > 200 && green > 200 && blue > 200
        })
    }

    /// Bounding box of the shadow pixels at the same coverage threshold as
    /// [`white`].  A looser threshold would include the glyph's antialiased
    /// edge column and shift the measured box by one pixel, which depends on
    /// the host font's rasterisation rather than on the hard offset under test.
    fn red(rgb: &[u8], width: u32, height: u32) -> Option<(u32, u32, u32, u32)> {
        bbox(rgb, width, height, |red, green, blue| {
            red > 200 && green < 55 && blue < 55
        })
    }

    #[test]
    fn font_families_are_sorted_unique_and_non_empty() {
        let families = font_families();
        assert!(!families.is_empty());
        let mut sorted = families.clone();
        sorted.sort();
        sorted.dedup();
        assert_eq!(families, sorted);
    }

    #[test]
    fn unknown_font_is_unavailable_and_render_is_typed_error() {
        let font = CaptionFontSpec {
            family: "Movix Caption Font That Does Not Exist".to_string(),
            weight: 400,
            italic: false,
        };
        assert!(!observe_font(&font).available);
        let mut rgb = vec![0u8; 32 * 32 * 3];
        let error = paint_rgb24(
            &mut rgb,
            32,
            32,
            &request("Hello", style(&font.family)),
            false,
        )
        .unwrap_err();
        assert_eq!(error.code, CAPTION_FONT_MISSING);
    }

    #[test]
    fn layout_preserves_explicit_newlines_and_uses_fixed_line_height() {
        let Some(family) = first_family() else {
            return;
        };
        let mut one = style(&family);
        one.size_fraction = fraction(1, 10);
        let (_, one_report) = render("A", one.clone(), 200, 200, false);
        assert_eq!(one_report.layout_height, 24);
        assert!(one_report.layout_width > 0);
        let (_, three_report) = render("A\nB\nC", one, 200, 200, false);
        assert_eq!(three_report.layout_height, 72);
    }

    #[test]
    fn automatic_wrap_never_exceeds_max_width() {
        let Some(family) = first_family() else {
            return;
        };
        let mut value = style(&family);
        value.size_fraction = fraction(1, 10);
        value.max_width_fraction = fraction(1, 5);
        let (_, report) = render("iiiiiiiiiiiiiiiiiiiiiiii", value, 200, 200, false);
        assert!(report.layout_width <= 40);
        assert!(report.layout_height >= 24);
    }

    #[test]
    fn alignment_uses_the_alignment_edge_of_the_block() {
        let Some(family) = first_family() else {
            return;
        };
        let mut left = style(&family);
        left.size_fraction = fraction(1, 8);
        left.alignment = CaptionAlignment::Left;
        left.position_x_fraction = fraction(1, 2);
        let (left_rgb, left_report) = render("WW\nii", left.clone(), 200, 200, false);
        let left_bbox = white(&left_rgb, 200, 200).expect("left text pixels");
        assert!(left_bbox.0 >= 98 && left_bbox.0 <= 104);
        let mut center = left.clone();
        center.alignment = CaptionAlignment::Center;
        let (center_rgb, center_report) = render("WW\nii", center, 200, 200, false);
        let center_bbox = white(&center_rgb, 200, 200).expect("center text pixels");
        let center_x = (center_bbox.0 + center_bbox.2) as f32 / 2.0;
        assert!((center_x - 100.0).abs() <= 5.0);
        let mut right = left;
        right.alignment = CaptionAlignment::Right;
        let (right_rgb, right_report) = render("WW\nii", right, 200, 200, false);
        let right_bbox = white(&right_rgb, 200, 200).expect("right text pixels");
        assert!(right_bbox.2 >= 96 && right_bbox.2 <= 102);
        assert_eq!(left_report.layout_width, center_report.layout_width);
        assert_eq!(left_report.layout_width, right_report.layout_width);
    }

    #[test]
    fn position_y_centers_the_text_block() {
        let Some(family) = first_family() else {
            return;
        };
        let mut value = style(&family);
        value.size_fraction = fraction(1, 10);
        value.position_y_fraction = fraction(1, 4);
        let (rgb, report) = render("A", value, 200, 200, false);
        let bbox = white(&rgb, 200, 200).expect("glyph pixels");
        let center = (bbox.1 + bbox.3) as f32 / 2.0;
        assert!((center - 50.0).abs() <= 4.0, "center={center}, report={report:?}");
    }

    #[test]
    fn outline_dilates_the_glyph_alpha_mask() {
        let Some(family) = latin_font() else {
            return;
        };
        let mut value = style(&family);
        value.size_fraction = fraction(1, 8);
        let (plain_rgb, _) = render("L", value.clone(), 200, 200, false);
        let plain_bbox = white(&plain_rgb, 200, 200).expect("plain glyph");
        value.outline.enabled = true;
        value.outline.width_fraction = fraction(3, 200);
        value.outline.color = color(255, 0, 0, 255);
        let (outline_rgb, _) = render("L", value, 200, 200, false);
        let outline_bbox = red(&outline_rgb, 200, 200).expect("outline pixels");
        assert!(outline_bbox.0 + 2 <= plain_bbox.0);
        assert!(outline_bbox.1 + 2 <= plain_bbox.1);
        assert!(outline_bbox.2 >= plain_bbox.2 + 2);
        assert!(outline_bbox.3 >= plain_bbox.3 + 2);
    }

    #[test]
    fn shadow_is_a_hard_offset_without_blur() {
        let Some(family) = latin_font() else {
            return;
        };
        let mut value = style(&family);
        value.size_fraction = fraction(1, 8);
        value.shadow.enabled = true;
        value.shadow.offset_x_fraction = fraction(6, 200);
        value.shadow.offset_y_fraction = fraction(4, 200);
        value.shadow.color = color(255, 0, 0, 255);
        let (rgb, _) = render("L", value, 200, 200, false);
        let shadow_bbox = red(&rgb, 200, 200).expect("shadow pixels");
        let glyph_bbox = white(&rgb, 200, 200).expect("glyph pixels");
        assert_eq!(shadow_bbox.0, glyph_bbox.0 + 6);
        assert_eq!(shadow_bbox.1, glyph_bbox.1 + 4);
    }

    #[test]
    fn background_fills_the_padded_block_before_glyphs() {
        let Some(family) = latin_font() else {
            return;
        };
        let mut value = style(&family);
        value.size_fraction = fraction(1, 10);
        value.background.enabled = true;
        value.background.color = color(0, 0, 255, 255);
        value.background.padding_fraction = fraction(4, 200);
        let (rgb, report) = render("A", value, 200, 200, false);
        let glyph_bbox = white(&rgb, 200, 200).expect("glyph pixels");
        assert!(glyph_bbox.1 > 0);
        let padding = 4i64;
        let block_left = (100.0 - report.layout_width as f64 / 2.0).floor() as i64;
        let block_top = (100.0 - report.layout_height as f64 / 2.0).floor() as i64;
        let inside_x = (block_left - padding + 1).max(0) as usize;
        let inside_y = block_top.max(0) as usize;
        let offset = (inside_y * 200 + inside_x) * 3;
        assert_eq!(&rgb[offset..offset + 3], &[0, 0, 255]);
        let outside_x = (block_left - padding - 2).max(0) as usize;
        if outside_x < inside_x {
            let outside = (inside_y * 200 + outside_x) * 3;
            assert_eq!(&rgb[outside..outside + 3], &[0, 0, 0]);
        }
    }

    #[test]
    fn straight_alpha_source_over_rounds_once() {
        let Some(family) = latin_font() else {
            return;
        };
        let mut value = style(&family);
        value.color = color(255, 255, 255, 0);
        value.background.enabled = true;
        value.background.color = color(200, 100, 50, 128);
        let (rgb, _) = render(".", value, 200, 200, false);
        let mut found = None;
        for index in 0..200 * 200 {
            let offset = index * 3;
            if &rgb[offset..offset + 3] != &[0, 0, 0] {
                found = Some((rgb[offset], rgb[offset + 1], rgb[offset + 2]));
                break;
            }
        }
        assert_eq!(found, Some((100, 50, 25)));
    }

    #[test]
    fn missing_glyphs_are_reported_and_not_substituted() {
        let families = font_families();
        let mut latin = None;
        for candidate in ["Arial", "Segoe UI", "Calibri"] {
            if !families
                .iter()
                .any(|family| family.eq_ignore_ascii_case(candidate))
            {
                continue;
            }
            let font = CaptionFontSpec {
                family: candidate.to_string(),
                weight: 400,
                italic: false,
            };
            if !missing_glyphs(&font, &["中".to_string()]).is_empty() {
                latin = Some(candidate.to_string());
                break;
            }
        }
        let Some(family) = latin else {
            return;
        };
        let font = CaptionFontSpec {
            family: family.clone(),
            weight: 400,
            italic: false,
        };
        let missing = missing_glyphs(&font, &["中文".to_string()]);
        assert!(missing.contains(&('中' as u32)));
        let mut value = style(&family);
        value.font = font;
        let (rgb, report) = render("中文", value, 200, 200, false);
        assert!(!report.missing_glyphs.is_empty());
        assert!(!report.used_fallback);
        assert_eq!(white(&rgb, 200, 200), None);
    }

    #[test]
    fn text_longer_than_the_limit_is_a_typed_error() {
        let Some(family) = first_family() else {
            return;
        };
        let text = "A".repeat(CAPTION_TEXT_MAX_CHARACTERS + 1);
        let mut rgb = vec![0u8; 32 * 32 * 3];
        let error = paint_rgb24(
            &mut rgb,
            32,
            32,
            &request(&text, style(&family)),
            false,
        )
        .unwrap_err();
        assert_eq!(error.code, CAPTION_TEXT_TOO_LONG);
    }

    #[test]
    fn rendering_is_byte_deterministic() {
        let Some(family) = first_family() else {
            return;
        };
        let mut value = style(&family);
        value.size_fraction = fraction(1, 7);
        value.outline.enabled = true;
        value.outline.color = color(10, 20, 30, 200);
        value.shadow.enabled = true;
        value.shadow.color = color(40, 50, 60, 180);
        value.background.enabled = true;
        value.background.color = color(70, 80, 90, 120);
        let first = render("Movix\nCaption", value.clone(), 320, 180, false).0;
        let second = render("Movix\nCaption", value, 320, 180, false).0;
        assert_eq!(first, second);
    }

    #[test]
    fn out_of_canvas_block_is_clipped_without_panic() {
        let Some(family) = first_family() else {
            return;
        };
        let mut value = style(&family);
        value.size_fraction = fraction(1, 5);
        value.position_x_fraction = fraction(0, 1);
        value.position_y_fraction = fraction(1, 1);
        value.max_width_fraction = fraction(1, 1);
        let (rgb, report) = render("Clipped caption text", value, 48, 32, false);
        assert_eq!(rgb.len(), 48 * 32 * 3);
        assert!(report.layout_width > 0);
        assert!(report.layout_height > 0);
    }

    #[test]
    fn buffer_length_mismatch_is_a_typed_error() {
        let Some(family) = first_family() else {
            return;
        };
        let mut rgb = vec![0u8; 31];
        let error = paint_rgb24(&mut rgb, 4, 4, &request("A", style(&family)), false)
            .unwrap_err();
        assert_eq!(error.code, CAPTION_CANVAS_INVALID);
    }
}
