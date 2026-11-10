//! PyO3 binding for the Movix native Program Preview video decode session.
//!
//! The module is imported as `movix._native`.  It exposes one strictly bound,
//! persistent video decode session and the two typed exceptions the Python
//! media boundary maps onto `movix.media.MediaError` and
//! `movix.media.PreviewVideoDecodeCancelled`.

mod audio;
mod audio_effects;
mod audio_executor;
mod audio_loudness;
mod caption;
mod compositor;
mod executor;
mod ffmpeg_error;
mod ffmpeg_log;
mod graphics;
mod lottie;
mod rational;
mod scopes;
mod session;

use std::ffi::c_int;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};

use ffmpeg::ffi;
use ffmpeg_next as ffmpeg;
use pyo3::exceptions::PyValueError;
use pyo3::exceptions::PyException;
use pyo3::prelude::*;
use pyo3::types::{PyByteArray, PyBytes, PyList};

use audio::{AudioSpec, BlockingIo, SampleFormat};
use caption::{
    CaptionAlignment, CaptionBackgroundSpec, CaptionColor, CaptionFontSpec, CaptionOutlineSpec,
    CaptionRenderRequest, CaptionShadowSpec, CaptionStyleSpec,
};
use compositor::{
    ColorGradeSpec, CompositorLayer, EffectSpec, LutSpec, MaskSpec, EFFECT_BLUR,
    EFFECT_CHROMA_KEY, EFFECT_CROP, EFFECT_SHARPEN, MASK_ELLIPSE,
    MASK_RECTANGLE, NO_GROUP,
};
use audio_effects::{CompressorSpec, EffectStateStore, EqualizerSpec, EqBandSpec, LimiterSpec};
use audio_executor::{AudioDemand, AudioExecutor, WindowAudioContribution};
use audio_loudness::LoudnessMeter;
use executor::{
    Delivery, VideoDemand, VideoExecutor, VideoLayerDemand, WindowVideoContribution,
};
use rational::Rational;
use session::{DecodeError, DecodedFrame, VideoSourceSession};

pyo3::create_exception!(_native, NativeMediaError, PyException);
pyo3::create_exception!(_native, NativeDecodeCancelled, PyException);
pyo3::create_exception!(_native, NativeLottieError, PyException);

fn lottie_pyerr(error: lottie::LottieError) -> PyErr {
    NativeLottieError::new_err((
        error.code,
        error.message,
        error.feature.unwrap_or_default(),
    ))
}

fn to_pyerr(error: DecodeError) -> PyErr {
    if matches!(error, DecodeError::Cancelled) {
        return NativeDecodeCancelled::new_err(());
    }
    NativeMediaError::new_err((
        error.code().to_string(),
        error.message(),
        error.container_stream_index(),
    ))
}

/// A thread-safe cancel flag shared between the Qt worker and one native
/// decode session.
///
/// The owning worker flips the flag from the UI thread; FFmpeg observes it
/// inside the I/O interrupt callback without acquiring the GIL, so a blocking
/// read or seek can be aborted while the worker is detached from Python.
#[pyclass(module = "movix._native", frozen)]
struct NativeCancelToken {
    flag: Arc<AtomicBool>,
}

#[pymethods]
impl NativeCancelToken {
    #[new]
    fn new() -> Self {
        NativeCancelToken {
            flag: Arc::new(AtomicBool::new(false)),
        }
    }

    fn cancel(&self) {
        self.flag.store(true, Ordering::SeqCst);
    }

    fn reset(&self) {
        self.flag.store(false, Ordering::SeqCst);
    }

    #[getter]
    fn cancelled(&self) -> bool {
        self.flag.load(Ordering::SeqCst)
    }
}

/// One decoded RGB24 frame at an exact source-local presentation time.
#[pyclass(module = "movix._native", frozen)]
struct NativeDecodedFrame {
    presentation_num: i64,
    presentation_den: i64,
    width: u32,
    height: u32,
    line_size: usize,
    payload: Vec<u8>,
}

impl From<DecodedFrame> for NativeDecodedFrame {
    fn from(frame: DecodedFrame) -> Self {
        NativeDecodedFrame {
            presentation_num: frame.presentation.num,
            presentation_den: frame.presentation.den,
            width: frame.width,
            height: frame.height,
            line_size: frame.line_size,
            payload: frame.payload,
        }
    }
}

#[pymethods]
impl NativeDecodedFrame {
    #[getter]
    fn presentation_num(&self) -> i64 {
        self.presentation_num
    }

    #[getter]
    fn presentation_den(&self) -> i64 {
        self.presentation_den
    }

    #[getter]
    fn width(&self) -> u32 {
        self.width
    }

    #[getter]
    fn height(&self) -> u32 {
        self.height
    }

    #[getter]
    fn line_size(&self) -> usize {
        self.line_size
    }

    #[getter]
    fn payload<'py>(&self, py: Python<'py>) -> Bound<'py, PyBytes> {
        PyBytes::new(py, &self.payload)
    }
}

/// One open bound video stream decoded through a bounded cursor.
#[pyclass(module = "movix._native", unsendable)]
struct NativeVideoSourceSession {
    inner: VideoSourceSession,
}

#[pymethods]
impl NativeVideoSourceSession {
    #[new]
    #[pyo3(signature = (
        media_path,
        container_stream_index,
        kind,
        format_stream_id=None,
        forward_window_num=1,
        forward_window_den=1,
        cancel_token=None,
    ))]
    fn new(
        py: Python<'_>,
        media_path: String,
        container_stream_index: i64,
        kind: String,
        format_stream_id: Option<i64>,
        forward_window_num: i64,
        forward_window_den: i64,
        cancel_token: Option<Py<NativeCancelToken>>,
    ) -> PyResult<Self> {
        if forward_window_den == 0 {
            return Err(pyo3::exceptions::PyValueError::new_err(
                "forward window denominator must be non-zero",
            ));
        }
        let forward_window = Rational::new(forward_window_num, forward_window_den);
        let cancel_flag = cancel_token.map(|token| token.bind(py).get().flag.clone());
        let inner = VideoSourceSession::open(
            &media_path,
            container_stream_index,
            &kind,
            format_stream_id,
            forward_window,
            cancel_flag,
        )
        .map_err(to_pyerr)?;
        Ok(NativeVideoSourceSession { inner })
    }

    #[pyo3(signature = (
        presentation_num,
        presentation_den,
        *,
        generation,
        cancelled=None,
    ))]
    fn decode_at(
        &mut self,
        py: Python<'_>,
        presentation_num: i64,
        presentation_den: i64,
        generation: i64,
        cancelled: Option<Py<PyAny>>,
    ) -> PyResult<NativeDecodedFrame> {
        if presentation_den == 0 {
            return Err(pyo3::exceptions::PyValueError::new_err(
                "presentation denominator must be non-zero",
            ));
        }
        if generation < 0 {
            return Err(pyo3::exceptions::PyValueError::new_err(
                "generation must be a non-negative integer",
            ));
        }
        let target = Rational::new(presentation_num, presentation_den);
        let mut cancel = |py: Python<'_>| -> bool {
            match &cancelled {
                Some(callback) => match callback.bind(py).call0() {
                    Ok(value) => value.is_truthy().unwrap_or(true),
                    Err(_) => true,
                },
                None => false,
            }
        };
        let frame = self
            .inner
            .decode_at(py, target, generation, &mut cancel)
            .map_err(to_pyerr)?;
        Ok(frame.into())
    }

    fn close(&mut self) {
        self.inner.close();
    }

    #[getter]
    fn closed(&self) -> bool {
        self.inner.closed()
    }

    #[getter]
    fn seek_count(&self) -> i64 {
        self.inner.seek_count()
    }

    #[getter]
    fn decoded_frame_count(&self) -> i64 {
        self.inner.decoded_frame_count()
    }

    #[getter]
    fn converted_frame_count(&self) -> i64 {
        self.inner.converted_frame_count()
    }

    #[getter]
    fn retained_raw_frame_count(&self) -> i64 {
        self.inner.retained_raw_frame_count()
    }
}

/// One canonical video contribution compiled into a Program execution window.
#[pyclass(module = "movix._native", frozen)]
struct NativeExecutionWindowVideo {
    inner: Arc<WindowVideoContribution>,
}

#[pymethods]
impl NativeExecutionWindowVideo {
    #[new]
    #[pyo3(signature = (
        clip_id,
        asset_id,
        stream_id,
        media_path,
        container_stream_index,
        binding_kind,
        media_revision,
        canvas_width_pixels,
        canvas_height_pixels,
        canvas_pixel_aspect_num,
        canvas_pixel_aspect_den,
        format_stream_id=None,
        mirrored_horizontally=false,
        rotation_degrees_cw=0,
        position_x_num=0,
        position_x_den=1,
        position_y_num=0,
        position_y_den=1,
        scale_num=1,
        scale_den=1,
        clip_rotation_num=0,
        clip_rotation_den=1,
        opacity_num=1,
        opacity_den=1,
        transition_group=-1,
        mix_weight_num=1,
        mix_weight_den=1,
        fade_red=None,
        fade_green=None,
        fade_blue=None,
        blend_mode=None,
        effects=None,
        color_grade=None,
        clip_mirrored_horizontally=false,
        creative_lut=None,
        decode_source_kind=None,
        source_logical_width_pixels=None,
        source_logical_height_pixels=None,
    ))]
    #[allow(clippy::too_many_arguments)]
    fn new(
        py: Python<'_>,
        clip_id: String,
        asset_id: String,
        stream_id: String,
        media_path: String,
        container_stream_index: i64,
        binding_kind: String,
        media_revision: i64,
        canvas_width_pixels: i64,
        canvas_height_pixels: i64,
        canvas_pixel_aspect_num: i64,
        canvas_pixel_aspect_den: i64,
        format_stream_id: Option<i64>,
        mirrored_horizontally: bool,
        rotation_degrees_cw: i64,
        position_x_num: i64,
        position_x_den: i64,
        position_y_num: i64,
        position_y_den: i64,
        scale_num: i64,
        scale_den: i64,
        clip_rotation_num: i64,
        clip_rotation_den: i64,
        opacity_num: i64,
        opacity_den: i64,
        transition_group: i64,
        mix_weight_num: i64,
        mix_weight_den: i64,
        fade_red: Option<u8>,
        fade_green: Option<u8>,
        fade_blue: Option<u8>,
        blend_mode: Option<String>,
        effects: Option<Vec<Py<NativeEffect>>>,
        color_grade: Option<&Bound<'_, NativeColorGrade>>,
        clip_mirrored_horizontally: bool,
        creative_lut: Option<&Bound<'_, NativeLut>>,
        decode_source_kind: Option<String>,
        source_logical_width_pixels: Option<i64>,
        source_logical_height_pixels: Option<i64>,
    ) -> PyResult<Self> {
        if !matches!(rotation_degrees_cw, 0 | 90 | 180 | 270) {
            return Err(pyo3::exceptions::PyValueError::new_err(
                "rotation_degrees_cw must be one of 0, 90, 180, or 270",
            ));
        }
        if canvas_width_pixels <= 0 || canvas_height_pixels <= 0 {
            return Err(pyo3::exceptions::PyValueError::new_err(
                "canvas pixel dimensions must be positive",
            ));
        }
        if canvas_pixel_aspect_num <= 0 || canvas_pixel_aspect_den <= 0 {
            return Err(pyo3::exceptions::PyValueError::new_err(
                "canvas pixel aspect ratio must be positive",
            ));
        }
        if position_x_den == 0
            || position_y_den == 0
            || scale_den == 0
            || clip_rotation_den == 0
            || opacity_den == 0
        {
            return Err(pyo3::exceptions::PyValueError::new_err(
                "rational denominator must be non-zero",
            ));
        }
        if scale_num <= 0 {
            return Err(pyo3::exceptions::PyValueError::new_err(
                "clip scale must be positive",
            ));
        }
        if opacity_num < 0 || opacity_num > opacity_den {
            return Err(pyo3::exceptions::PyValueError::new_err(
                "clip opacity must be within [0, 1]",
            ));
        }
        if mix_weight_den == 0
            || mix_weight_num < 0
            || mix_weight_num > mix_weight_den
        {
            return Err(pyo3::exceptions::PyValueError::new_err(
                "layer mix weight must be within [0, 1]",
            ));
        }
        let fade_color = match (fade_red, fade_green, fade_blue) {
            (None, None, None) => None,
            (Some(red), Some(green), Some(blue)) => Some([red, green, blue]),
            _ => {
                return Err(pyo3::exceptions::PyValueError::new_err(
                    "fade color requires red, green and blue",
                ))
            }
        };
        if let (Some(width), Some(height)) = (
            source_logical_width_pixels,
            source_logical_height_pixels,
        ) {
            if width <= 0 || height <= 0 {
                return Err(pyo3::exceptions::PyValueError::new_err(
                    "logical source raster must be positive",
                ));
            }
        } else if source_logical_width_pixels.is_some()
            || source_logical_height_pixels.is_some()
        {
            return Err(pyo3::exceptions::PyValueError::new_err(
                "logical source raster requires both a width and a height",
            ));
        }
        Ok(NativeExecutionWindowVideo {
            inner: Arc::new(WindowVideoContribution {
                clip_id,
                asset_id,
                stream_id,
                media_path,
                container_stream_index,
                format_stream_id,
                binding_kind,
                media_revision,
                decode_source_kind: decode_source_kind
                    .unwrap_or_else(|| "original".to_string()),
                source_logical_width_pixels,
                source_logical_height_pixels,
                mirrored_horizontally,
                rotation_degrees_cw,
                position_x: Rational::new(position_x_num, position_x_den),
                position_y: Rational::new(position_y_num, position_y_den),
                scale: Rational::new(scale_num, scale_den),
                clip_rotation_degrees_cw: Rational::new(
                    clip_rotation_num,
                    clip_rotation_den,
                ),
                clip_mirrored_horizontally,
                opacity: Rational::new(opacity_num, opacity_den),
                blend_mode: blend_mode_token(blend_mode)?,
                canvas_width_pixels,
                canvas_height_pixels,
                canvas_pixel_aspect: Rational::new(
                    canvas_pixel_aspect_num,
                    canvas_pixel_aspect_den,
                ),
                transition_group,
                mix_weight: Rational::new(mix_weight_num, mix_weight_den),
                fade_color,
                effects: effect_specs(py, effects),
                grade: color_grade.map(|value| {
                    let borrowed = value.borrow();
                    ColorGradeSpec {
                        exposure_gain: borrowed.exposure_gain,
                        contrast: borrowed.contrast,
                        saturation: borrowed.saturation,
                        red_gain: borrowed.red_gain,
                        green_gain: borrowed.green_gain,
                        blue_gain: borrowed.blue_gain,
                    }
                }),
                lut: lut_spec(creative_lut),
            }),
        })
    }

    #[getter]
    fn clip_id(&self) -> &str {
        &self.inner.clip_id
    }

    #[getter]
    fn asset_id(&self) -> &str {
        &self.inner.asset_id
    }

    #[getter]
    fn stream_id(&self) -> &str {
        &self.inner.stream_id
    }

    #[getter]
    fn media_path(&self) -> &str {
        &self.inner.media_path
    }

    #[getter]
    fn container_stream_index(&self) -> i64 {
        self.inner.container_stream_index
    }

    /// Runtime decode source kind (`original` or `proxy`).
    #[getter]
    fn decode_source_kind(&self) -> &str {
        &self.inner.decode_source_kind
    }

    /// Admitted logical source raster of a smaller physical decode source.
    #[getter]
    fn source_logical_width_pixels(&self) -> Option<i64> {
        self.inner.source_logical_width_pixels
    }

    #[getter]
    fn source_logical_height_pixels(&self) -> Option<i64> {
        self.inner.source_logical_height_pixels
    }

    #[getter]
    fn format_stream_id(&self) -> Option<i64> {
        self.inner.format_stream_id
    }

    #[getter]
    fn binding_kind(&self) -> &str {
        &self.inner.binding_kind
    }

    #[getter]
    fn media_revision(&self) -> i64 {
        self.inner.media_revision
    }

    #[getter]
    fn mirrored_horizontally(&self) -> bool {
        self.inner.mirrored_horizontally
    }

    #[getter]
    fn rotation_degrees_cw(&self) -> i64 {
        self.inner.rotation_degrees_cw
    }

    #[getter]
    fn canvas_width_pixels(&self) -> i64 {
        self.inner.canvas_width_pixels
    }

    #[getter]
    fn canvas_height_pixels(&self) -> i64 {
        self.inner.canvas_height_pixels
    }

    #[getter]
    fn canvas_pixel_aspect_num(&self) -> i64 {
        self.inner.canvas_pixel_aspect.num
    }

    #[getter]
    fn canvas_pixel_aspect_den(&self) -> i64 {
        self.inner.canvas_pixel_aspect.den
    }

    #[getter]
    fn position_x_num(&self) -> i64 {
        self.inner.position_x.num
    }

    #[getter]
    fn position_x_den(&self) -> i64 {
        self.inner.position_x.den
    }

    #[getter]
    fn position_y_num(&self) -> i64 {
        self.inner.position_y.num
    }

    #[getter]
    fn position_y_den(&self) -> i64 {
        self.inner.position_y.den
    }

    #[getter]
    fn scale_num(&self) -> i64 {
        self.inner.scale.num
    }

    #[getter]
    fn scale_den(&self) -> i64 {
        self.inner.scale.den
    }

    #[getter]
    fn clip_rotation_num(&self) -> i64 {
        self.inner.clip_rotation_degrees_cw.num
    }

    #[getter]
    fn clip_rotation_den(&self) -> i64 {
        self.inner.clip_rotation_degrees_cw.den
    }

    #[getter]
    fn opacity_num(&self) -> i64 {
        self.inner.opacity.num
    }

    #[getter]
    fn opacity_den(&self) -> i64 {
        self.inner.opacity.den
    }

    #[getter]
    fn transition_group(&self) -> i64 {
        self.inner.transition_group
    }

    #[getter]
    fn mix_weight_num(&self) -> i64 {
        self.inner.mix_weight.num
    }

    #[getter]
    fn mix_weight_den(&self) -> i64 {
        self.inner.mix_weight.den
    }

    #[getter]
    fn fade_color(&self) -> Option<(u8, u8, u8)> {
        self.inner.fade_color.map(|value| (value[0], value[1], value[2]))
    }
}

/// One resolved video demand derived from the Program execution window.
///
/// This is the pure-value cross-language port value: video identity, exact
/// sample time, strict binding and media observation revision.  It is never a
/// Program model or a second interpreter.
/// One exact ordered video layer demand for one Program frame.
#[pyclass(module = "movix._native", frozen)]
struct NativeVideoLayerDemand {
    inner: VideoLayerDemand,
}

#[pymethods]
impl NativeVideoLayerDemand {
    #[new]
    #[pyo3(signature = (
        video,
        source_num,
        source_den,
        sample_num,
        sample_den,
        source_pixel_aspect_num,
        source_pixel_aspect_den,
        source_frame=None,
    ))]
    #[allow(clippy::too_many_arguments)]
    fn new(
        video: &NativeExecutionWindowVideo,
        source_num: i64,
        source_den: i64,
        sample_num: i64,
        sample_den: i64,
        source_pixel_aspect_num: i64,
        source_pixel_aspect_den: i64,
        source_frame: Option<i64>,
    ) -> PyResult<Self> {
        if source_den == 0 || sample_den == 0 {
            return Err(pyo3::exceptions::PyValueError::new_err(
                "rational denominator must be non-zero",
            ));
        }
        if source_pixel_aspect_num <= 0 || source_pixel_aspect_den <= 0 {
            return Err(pyo3::exceptions::PyValueError::new_err(
                "source pixel aspect ratio must be positive",
            ));
        }
        Ok(NativeVideoLayerDemand {
            inner: VideoLayerDemand {
                contribution: Arc::clone(&video.inner),
                source_time: Rational::new(source_num, source_den),
                sample_time: Rational::new(sample_num, sample_den),
                source_frame,
                source_pixel_aspect: Rational::new(
                    source_pixel_aspect_num,
                    source_pixel_aspect_den,
                ),
            },
        })
    }

    #[getter]
    fn video(&self) -> NativeExecutionWindowVideo {
        NativeExecutionWindowVideo {
            inner: Arc::clone(&self.inner.contribution),
        }
    }

    #[getter]
    fn source_time_num(&self) -> i64 {
        self.inner.source_time.num
    }

    #[getter]
    fn source_time_den(&self) -> i64 {
        self.inner.source_time.den
    }

    #[getter]
    fn sample_time_num(&self) -> i64 {
        self.inner.sample_time.num
    }

    #[getter]
    fn sample_time_den(&self) -> i64 {
        self.inner.sample_time.den
    }

    #[getter]
    fn source_frame(&self) -> Option<i64> {
        self.inner.source_frame
    }

    #[getter]
    fn source_pixel_aspect_num(&self) -> i64 {
        self.inner.source_pixel_aspect.num
    }

    #[getter]
    fn source_pixel_aspect_den(&self) -> i64 {
        self.inner.source_pixel_aspect.den
    }
}

/// One authoritative frame demand: the complete ordered layer stack.
#[pyclass(module = "movix._native", frozen)]
struct NativeVideoDemand {
    inner: VideoDemand,
}

#[pymethods]
impl NativeVideoDemand {
    #[new]
    #[pyo3(signature = (
        layers,
        generation,
        timeline_id,
        program_num,
        program_den,
        preview_scale_num=1,
        preview_scale_den=1,
        approximate=false,
    ))]
    fn new(
        py: Python<'_>,
        layers: Vec<Py<NativeVideoLayerDemand>>,
        generation: i64,
        timeline_id: String,
        program_num: i64,
        program_den: i64,
        preview_scale_num: i64,
        preview_scale_den: i64,
        approximate: bool,
    ) -> PyResult<Self> {
        if program_den == 0 {
            return Err(pyo3::exceptions::PyValueError::new_err(
                "rational denominator must be non-zero",
            ));
        }
        if preview_scale_den == 0 {
            return Err(pyo3::exceptions::PyValueError::new_err(
                "preview raster scale denominator must be non-zero",
            ));
        }
        if preview_scale_num <= 0
            || preview_scale_num > preview_scale_den
        {
            return Err(pyo3::exceptions::PyValueError::new_err(
                "preview raster scale must be in (0, 1]",
            ));
        }
        if layers.is_empty() {
            return Err(pyo3::exceptions::PyValueError::new_err(
                "a video demand must carry at least one layer",
            ));
        }
        let mut materialized = Vec::with_capacity(layers.len());
        for layer in &layers {
            materialized.push(layer.borrow(py).inner.clone());
        }
        Ok(NativeVideoDemand {
            inner: VideoDemand {
                layers: materialized,
                generation,
                timeline_id,
                program_time: Rational::new(program_num, program_den),
                preview_scale: Rational::new(
                    preview_scale_num,
                    preview_scale_den,
                ),
                approximate,
            },
        })
    }

    #[getter]
    fn video(&self) -> NativeExecutionWindowVideo {
        NativeExecutionWindowVideo {
            inner: Arc::clone(self.inner.top_contribution()),
        }
    }

    #[getter]
    fn generation(&self) -> i64 {
        self.inner.generation
    }

    #[getter]
    fn timeline_id(&self) -> &str {
        &self.inner.timeline_id
    }

    #[getter]
    fn layer_count(&self) -> usize {
        self.inner.layers.len()
    }

    #[getter]
    fn preview_scale_num(&self) -> i64 {
        self.inner.preview_scale.num
    }

    #[getter]
    fn preview_scale_den(&self) -> i64 {
        self.inner.preview_scale.den
    }

    #[getter]
    fn layers(&self) -> Vec<NativeVideoLayerDemand> {
        self.inner
            .layers
            .iter()
            .cloned()
            .map(|inner| NativeVideoLayerDemand { inner })
            .collect()
    }

    #[getter]
    fn clip_id(&self) -> &str {
        self.inner.clip_id()
    }

    #[getter]
    fn asset_id(&self) -> &str {
        self.inner.asset_id()
    }

    #[getter]
    fn stream_id(&self) -> &str {
        self.inner.stream_id()
    }

    #[getter]
    fn media_path(&self) -> &str {
        self.inner.media_path()
    }

    #[getter]
    fn source_revision(&self) -> i64 {
        self.inner.source_revision()
    }

    #[getter]
    fn program_time_num(&self) -> i64 {
        self.inner.program_time.num
    }

    #[getter]
    fn program_time_den(&self) -> i64 {
        self.inner.program_time.den
    }
}


/// One completed delivery from the Rust video executor.
#[pyclass(module = "movix._native", frozen)]
struct NativeVideoDelivery {
    kind: String,
    serial: i64,
    promoted: bool,
    exact: bool,
    cancelled: bool,
    presentation_num: i64,
    presentation_den: i64,
    width: u32,
    height: u32,
    line_size: usize,
    payload: Vec<u8>,
    code: String,
    message: String,
}

impl From<Delivery> for NativeVideoDelivery {
    fn from(delivery: Delivery) -> Self {
        match delivery {
            Delivery::Frame {
                serial,
                promoted,
                exact,
                presentation,
                width,
                height,
                line_size,
                payload,
            } => NativeVideoDelivery {
                kind: "frame".to_string(),
                serial,
                promoted,
                exact,
                cancelled: false,
                presentation_num: presentation.num,
                presentation_den: presentation.den,
                width,
                height,
                line_size,
                payload,
                code: String::new(),
                message: String::new(),
            },
            Delivery::Error {
                serial,
                code,
                message,
            } => NativeVideoDelivery {
                kind: "error".to_string(),
                serial,
                promoted: false,
                exact: false,
                cancelled: false,
                presentation_num: 0,
                presentation_den: 1,
                width: 0,
                height: 0,
                line_size: 0,
                payload: Vec::new(),
                code,
                message,
            },
            Delivery::Finished { serial, cancelled } => NativeVideoDelivery {
                kind: "finished".to_string(),
                serial,
                promoted: false,
                exact: false,
                cancelled,
                presentation_num: 0,
                presentation_den: 1,
                width: 0,
                height: 0,
                line_size: 0,
                payload: Vec::new(),
                code: String::new(),
                message: String::new(),
            },
        }
    }
}

#[pymethods]
impl NativeVideoDelivery {
    #[getter]
    fn kind(&self) -> &str {
        &self.kind
    }

    #[getter]
    fn serial(&self) -> i64 {
        self.serial
    }

    #[getter]
    fn promoted(&self) -> bool {
        self.promoted
    }

    /// Whether every video layer is the exact Program sample of its demand.
    #[getter]
    fn exact(&self) -> bool {
        self.exact
    }

    #[getter]
    fn cancelled(&self) -> bool {
        self.cancelled
    }

    #[getter]
    fn presentation_num(&self) -> i64 {
        self.presentation_num
    }

    #[getter]
    fn presentation_den(&self) -> i64 {
        self.presentation_den
    }

    #[getter]
    fn width(&self) -> u32 {
        self.width
    }

    #[getter]
    fn height(&self) -> u32 {
        self.height
    }

    #[getter]
    fn line_size(&self) -> usize {
        self.line_size
    }

    #[getter]
    fn payload<'py>(&self, py: Python<'py>) -> Bound<'py, PyBytes> {
        PyBytes::new(py, &self.payload)
    }

    /// The same raster as a transferable ``bytearray``.
    ///
    /// The Qt bridge copies a delivered frame into its own image and displays
    /// it immediately; a ``bytearray`` lets it wrap the buffer without the
    /// second full-frame copy that ``bytes`` plus ``QImage.copy()`` costs.
    /// The buffer is owned by the delivery: the bridge keeps it alive for as
    /// long as the image can be read and never writes to it.
    #[getter]
    fn payload_array<'py>(&self, py: Python<'py>) -> Bound<'py, PyByteArray> {
        PyByteArray::new(py, self.payload.as_slice())
    }

    #[getter]
    fn code(&self) -> &str {
        &self.code
    }

    #[getter]
    fn message(&self) -> &str {
        &self.message
    }
}

/// Bounded Rust video executor for the Program Preview window demands.
#[pyclass(module = "movix._native")]
struct NativeVideoExecutor {
    inner: VideoExecutor,
}

#[pymethods]
impl NativeVideoExecutor {
    #[new]
    #[pyo3(signature = (forward_window_num=1, forward_window_den=1))]
    fn new(forward_window_num: i64, forward_window_den: i64) -> PyResult<Self> {
        if forward_window_den == 0 {
            return Err(pyo3::exceptions::PyValueError::new_err(
                "forward window denominator must be non-zero",
            ));
        }
        Ok(NativeVideoExecutor {
            inner: VideoExecutor::new(Rational::new(
                forward_window_num,
                forward_window_den,
            )),
        })
    }

    fn submit(
        &self,
        py: Python<'_>,
        demand: Py<NativeVideoDemand>,
        serial: i64,
    ) -> Option<NativeVideoDelivery> {
        let demand = demand.borrow(py).inner.clone();
        self.inner.submit(demand, serial).map(NativeVideoDelivery::from)
    }

    fn submit_prepared(
        &self,
        py: Python<'_>,
        demand: Py<NativeVideoDemand>,
        serial: i64,
    ) -> Option<NativeVideoDelivery> {
        let demand = demand.borrow(py).inner.clone();
        self.inner
            .submit_prepared(demand, serial)
            .map(NativeVideoDelivery::from)
    }

    /// Replace the bounded same-source lookahead window (nearest first).
    ///
    /// An empty list clears it. The executor bounds the count and the retained
    /// bytes; the Program decides which future demands are legal.
    fn prefetch(
        &self,
        py: Python<'_>,
        demands: Vec<Py<NativeVideoDemand>>,
        serial: i64,
    ) {
        let demands = demands
            .iter()
            .map(|demand| demand.borrow(py).inner.clone())
            .collect();
        self.inner.prefetch(demands, serial);
    }

    /// Set or clear the cross-source cut prewarm target.  Passing `None`
    /// clears the queued/in-flight prewarm without touching the authoritative
    /// demand or the same-source lookahead.
    #[pyo3(signature = (demand=None, following=None))]
    fn prewarm(
        &self,
        py: Python<'_>,
        demand: Option<Py<NativeVideoDemand>>,
        following: Option<Py<NativeVideoDemand>>,
    ) {
        let demand = demand.map(|value| value.borrow(py).inner.clone());
        let following = following.map(|value| value.borrow(py).inner.clone());
        self.inner.set_prewarm(demand, following);
    }

    fn cancel(&self, generation: i64) {
        self.inner.cancel(generation);
    }

    /// Signal `close` without blocking; the bridge bounds the join itself.
    fn signal_close(&self) {
        self.inner.signal_close();
    }

    /// Signal and join the worker, releasing the GIL while joining.
    fn close(&self, py: Python<'_>) {
        self.inner.signal_close();
        // Release the GIL before joining so a worker blocked on `attach`
        // cannot deadlock against the closing thread.
        py.detach(|| self.inner.join());
    }

    fn run_next(&self, py: Python<'_>) -> Option<NativeVideoDelivery> {
        self.inner.run_next(py).map(NativeVideoDelivery::from)
    }

    /// Block at most ``timeout_ms`` for the next delivery.
    ///
    /// ``None`` means "no delivery yet" or "closed"; the ``closed`` getter
    /// distinguishes them.  The wait uses the executor's own condition
    /// variable, so a delivery still wakes the reader immediately and only the
    /// fallback wakeup is bounded.
    #[pyo3(signature = (timeout_ms=50.0))]
    fn run_next_timeout(
        &self,
        py: Python<'_>,
        timeout_ms: f64,
    ) -> Option<NativeVideoDelivery> {
        let timeout = std::time::Duration::from_secs_f64(
            (if timeout_ms.is_finite() { timeout_ms.max(0.0) } else { 0.0 })
                / 1000.0,
        );
        self.inner
            .run_next_timeout(py, timeout)
            .map(NativeVideoDelivery::from)
    }

    /// Wake a waiting reader without changing any executor state.
    fn wake(&self) {
        self.inner.wake();
    }

    /// Drop the retained same-source lookahead slot, keep every other lane.
    fn drop_lookahead(&self) {
        self.inner.drop_lookahead();
    }

    #[getter]
    fn closed(&self) -> bool {
        self.inner.is_closed()
    }

    #[getter]
    fn retained_speculative_frames(&self) -> usize {
        self.inner.retained_speculative()
    }

    #[getter]
    fn promoted_prewarms(&self) -> u64 {
        self.inner.promoted_prewarms()
    }

    #[getter]
    fn yielded_speculatives(&self) -> usize {
        self.inner.yielded_speculatives()
    }

    #[getter]
    fn retained_sessions(&self) -> usize {
        self.inner.retained_sessions()
    }

    #[getter]
    fn sessions_opened(&self) -> usize {
        self.inner.sessions_opened()
    }

    /// Cumulative per-stage nanoseconds of the frames this executor composed.
    #[getter]
    fn stage_decode_nanos(&self) -> u64 {
        self.inner.stage_decode_nanos()
    }

    #[getter]
    fn stage_io_nanos(&self) -> u64 {
        self.inner.stage_io_nanos()
    }

    #[getter]
    fn stage_convert_nanos(&self) -> u64 {
        self.inner.stage_convert_nanos()
    }

    #[getter]
    fn stage_pack_nanos(&self) -> u64 {
        self.inner.stage_pack_nanos()
    }

    #[getter]
    fn stage_compose_nanos(&self) -> u64 {
        self.inner.stage_compose_nanos()
    }

    #[getter]
    fn frames_composed(&self) -> usize {
        self.inner.frames_composed()
    }

    /// GOP frame cache hits: exact decoded frames answered without a seek.
    #[getter]
    fn gop_cache_hits(&self) -> u64 {
        self.inner.cache_hits()
    }

    /// GOP frame cache misses: the exact frame had to be decoded.
    #[getter]
    fn gop_cache_misses(&self) -> u64 {
        self.inner.cache_misses()
    }

    /// Frames evicted by the per-source or global byte budget.
    #[getter]
    fn gop_cache_evictions(&self) -> u64 {
        self.inner.cache_evictions()
    }

    /// Frames refused because one frame alone exceeded the byte budget.
    #[getter]
    fn gop_cache_refused(&self) -> u64 {
        self.inner.cache_refused()
    }

    /// Bytes currently retained by the GOP frame cache.
    #[getter]
    fn gop_cache_bytes(&self) -> usize {
        self.inner.cache_bytes()
    }

    /// Frames currently retained by the GOP frame cache.
    #[getter]
    fn gop_cache_frames(&self) -> usize {
        self.inner.cache_frames()
    }

    /// Cumulative explicit seek/flush operations executed by this executor.
    #[getter]
    fn seek_count(&self) -> u64 {
        self.inner.seek_count()
    }
}

/// One ordered audio contribution compiled into a Program execution window.
#[pyclass(module = "movix._native", frozen)]
struct NativeAudioContribution {
    inner: WindowAudioContribution,
}

#[pymethods]
impl NativeAudioContribution {
    #[new]
    #[pyo3(signature = (
        clip_id,
        asset_id,
        stream_id,
        media_path,
        source_start_num,
        source_start_den,
        source_duration_num,
        source_duration_den,
        physical_first_presentation_time_num,
        physical_first_presentation_time_den,
        source_sample_rate,
        binding_kind,
        container_stream_index,
        format_stream_id=None,
        track_id=String::new(),
        level_db_num=0,
        level_db_den=1,
        channels=None,
        fade=None,
        speed=None,
        element_id=None,
        effects=None,
    ))]
    #[allow(clippy::too_many_arguments)]
    fn new(
        clip_id: String,
        asset_id: String,
        stream_id: String,
        media_path: String,
        source_start_num: i64,
        source_start_den: i64,
        source_duration_num: i64,
        source_duration_den: i64,
        physical_first_presentation_time_num: i64,
        physical_first_presentation_time_den: i64,
        source_sample_rate: i64,
        binding_kind: String,
        container_stream_index: i64,
        format_stream_id: Option<i64>,
        track_id: String,
        level_db_num: i64,
        level_db_den: i64,
        channels: Option<(i64, i64)>,
        fade: Option<(i64, i64, i64, i64, i64, i64, i64, i64)>,
        speed: Option<(i64, i64)>,
        element_id: Option<String>,
        effects: Option<String>,
    ) -> PyResult<Self> {
        if level_db_den == 0 || source_start_den == 0
            || source_duration_den == 0
            || physical_first_presentation_time_den == 0
        {
            return Err(pyo3::exceptions::PyValueError::new_err(
                "rational denominator must be non-zero",
            ));
        }
        let fade = match fade {
            Some((
                fade_in_num,
                fade_in_den,
                fade_out_num,
                fade_out_den,
                clip_start_num,
                clip_start_den,
                clip_duration_num,
                clip_duration_den,
            )) => {
                if fade_in_den == 0
                    || fade_out_den == 0
                    || clip_start_den == 0
                    || clip_duration_den == 0
                {
                    return Err(pyo3::exceptions::PyValueError::new_err(
                        "audio fade rational denominator must be non-zero",
                    ));
                }
                Some(audio_executor::WindowAudioFade {
                    fade_in: Rational::new(fade_in_num, fade_in_den),
                    fade_out: Rational::new(fade_out_num, fade_out_den),
                    clip_start: Rational::new(clip_start_num, clip_start_den),
                    clip_duration: Rational::new(clip_duration_num, clip_duration_den),
                })
            }
            None => None,
        };
        Ok(NativeAudioContribution {
            inner: WindowAudioContribution {
                track_id,
                level_db: Rational::new(level_db_num, level_db_den),
                channels,
                clip_id,
                asset_id,
                stream_id,
                media_path,
                source_start: Rational::new(source_start_num, source_start_den),
                source_duration: Rational::new(source_duration_num, source_duration_den),
                physical_first_presentation_time: Rational::new(
                    physical_first_presentation_time_num,
                    physical_first_presentation_time_den,
                ),
                source_sample_rate,
                binding_kind,
                container_stream_index,
                format_stream_id,
                fade,
                element_id: element_id.unwrap_or_default(),
                effects,
                speed: match speed {
                    None => Rational::new(1, 1),
                    Some((num, den)) => {
                        if den == 0 || num <= 0 {
                            return Err(pyo3::exceptions::PyValueError::new_err(
                                "audio contribution speed must be positive",
                            ));
                        }
                        Rational::new(num, den)
                    }
                },
            },
        })
    }

    #[getter]
    fn fade(&self) -> Option<(i64, i64, i64, i64, i64, i64, i64, i64)> {
        self.inner.fade.as_ref().map(|fade| (
            fade.fade_in.num,
            fade.fade_in.den,
            fade.fade_out.num,
            fade.fade_out.den,
            fade.clip_start.num,
            fade.clip_start.den,
            fade.clip_duration.num,
            fade.clip_duration.den,
        ))
    }

    #[getter]
    fn track_id(&self) -> &str { &self.inner.track_id }
    #[getter]
    fn level_db_num(&self) -> i64 { self.inner.level_db.num }
    #[getter]
    fn level_db_den(&self) -> i64 { self.inner.level_db.den }
    #[getter]
    fn channels(&self) -> Option<(i64, i64)> { self.inner.channels }

    #[getter]
    fn speed(&self) -> (i64, i64) {
        (self.inner.speed.num, self.inner.speed.den)
    }

    #[getter]
    fn clip_id(&self) -> &str {
        &self.inner.clip_id
    }

    #[getter]
    fn element_id(&self) -> &str {
        &self.inner.element_id
    }

    #[getter]
    fn effects(&self) -> Option<&str> {
        self.inner.effects.as_deref()
    }

    #[getter]
    fn asset_id(&self) -> &str {
        &self.inner.asset_id
    }

    #[getter]
    fn stream_id(&self) -> &str {
        &self.inner.stream_id
    }

    #[getter]
    fn media_path(&self) -> &str {
        &self.inner.media_path
    }

    #[getter]
    fn source_start_num(&self) -> i64 {
        self.inner.source_start.num
    }

    #[getter]
    fn source_start_den(&self) -> i64 {
        self.inner.source_start.den
    }

    #[getter]
    fn source_duration_num(&self) -> i64 {
        self.inner.source_duration.num
    }

    #[getter]
    fn source_duration_den(&self) -> i64 {
        self.inner.source_duration.den
    }

    #[getter]
    fn physical_first_presentation_time_num(&self) -> i64 {
        self.inner.physical_first_presentation_time.num
    }

    #[getter]
    fn physical_first_presentation_time_den(&self) -> i64 {
        self.inner.physical_first_presentation_time.den
    }

    #[getter]
    fn source_sample_rate(&self) -> i64 {
        self.inner.source_sample_rate
    }

    #[getter]
    fn binding_kind(&self) -> &str {
        &self.inner.binding_kind
    }

    #[getter]
    fn container_stream_index(&self) -> i64 {
        self.inner.container_stream_index
    }

    #[getter]
    fn format_stream_id(&self) -> Option<i64> {
        self.inner.format_stream_id
    }
}

/// One exact audio execution demand derived from the Program execution window.
///
/// This is the pure-value cross-language port value: consumer output spec, the
/// exact Timeline range and the independently ordered 0..N exact audio
/// contributions.  It is never a Program model or a second interpreter.
#[pyclass(module = "movix._native", frozen)]
struct NativeAudioDemand {
    inner: Arc<AudioDemand>,
}

#[pymethods]
impl NativeAudioDemand {
    #[new]
    #[pyo3(signature = (
        generation,
        device_epoch,
        request_id,
        timeline_id,
        timeline_start_num,
        timeline_start_den,
        timeline_duration_num,
        timeline_duration_den,
        output_sample_rate,
        output_channel_count,
        output_sample_format,
        block_target_num,
        block_target_den,
        contributions,
        limiter=None,
    ))]
    #[allow(clippy::too_many_arguments)]
    fn new(
        py: Python<'_>,
        generation: i64,
        device_epoch: i64,
        request_id: i64,
        timeline_id: String,
        timeline_start_num: i64,
        timeline_start_den: i64,
        timeline_duration_num: i64,
        timeline_duration_den: i64,
        output_sample_rate: i64,
        output_channel_count: i64,
        output_sample_format: String,
        block_target_num: i64,
        block_target_den: i64,
        contributions: Vec<Py<NativeAudioContribution>>,
        limiter: Option<String>,
    ) -> PyResult<Self> {
        if timeline_start_den == 0 || timeline_duration_den == 0 || block_target_den == 0 {
            return Err(pyo3::exceptions::PyValueError::new_err(
                "rational denominator must be non-zero",
            ));
        }
        let mut values = Vec::with_capacity(contributions.len());
        for contribution in contributions {
            values.push(contribution.bind(py).borrow().inner.clone());
        }
        Ok(NativeAudioDemand {
            inner: Arc::new(AudioDemand {
                generation,
                device_epoch,
                request_id,
                timeline_id,
                timeline_start: Rational::new(timeline_start_num, timeline_start_den),
                timeline_duration: Rational::new(timeline_duration_num, timeline_duration_den),
                output_sample_rate,
                output_channel_count,
                output_sample_format,
                block_target: Rational::new(block_target_num, block_target_den),
                contributions: values,
                limiter,
            }),
        })
    }

    #[getter]
    fn generation(&self) -> i64 {
        self.inner.generation
    }

    #[getter]
    fn device_epoch(&self) -> i64 {
        self.inner.device_epoch
    }

    #[getter]
    fn request_id(&self) -> i64 {
        self.inner.request_id
    }

    #[getter]
    fn timeline_id(&self) -> &str {
        &self.inner.timeline_id
    }

    #[getter]
    fn timeline_start_num(&self) -> i64 {
        self.inner.timeline_start.num
    }

    #[getter]
    fn timeline_start_den(&self) -> i64 {
        self.inner.timeline_start.den
    }

    #[getter]
    fn timeline_duration_num(&self) -> i64 {
        self.inner.timeline_duration.num
    }

    #[getter]
    fn timeline_duration_den(&self) -> i64 {
        self.inner.timeline_duration.den
    }

    #[getter]
    fn output_sample_rate(&self) -> i64 {
        self.inner.output_sample_rate
    }

    #[getter]
    fn output_channel_count(&self) -> i64 {
        self.inner.output_channel_count
    }

    #[getter]
    fn output_sample_format(&self) -> &str {
        &self.inner.output_sample_format
    }

    #[getter]
    fn block_target_num(&self) -> i64 {
        self.inner.block_target.num
    }

    #[getter]
    fn block_target_den(&self) -> i64 {
        self.inner.block_target.den
    }

    #[getter]
    fn limiter(&self) -> Option<&str> {
        self.inner.limiter.as_deref()
    }

    #[getter]
    fn contribution_count(&self) -> usize {
        self.inner.contributions.len()
    }

    #[getter]
    fn contributions(&self) -> Vec<NativeAudioContribution> {
        self.inner
            .contributions
            .iter()
            .cloned()
            .map(|inner| NativeAudioContribution { inner })
            .collect()
    }
}

/// One valid work item the executor selected for the shared DSP to execute.
#[pyclass(module = "movix._native", frozen)]
struct NativeAudioWork {
    serial: i64,
    demand: Arc<AudioDemand>,
}

#[pymethods]
impl NativeAudioWork {
    #[getter]
    fn serial(&self) -> i64 {
        self.serial
    }

    #[getter]
    fn demand(&self) -> NativeAudioDemand {
        NativeAudioDemand {
            inner: Arc::clone(&self.demand),
        }
    }
}

/// Bounded Rust scheduler for the Program Preview audio work queue.
#[pyclass(module = "movix._native")]
struct NativeAudioExecutor {
    inner: AudioExecutor,
}

#[pymethods]
impl NativeAudioExecutor {
    #[new]
    fn new() -> Self {
        NativeAudioExecutor {
            inner: AudioExecutor::new(),
        }
    }

    fn submit(&self, py: Python<'_>, demand: Py<NativeAudioDemand>, serial: i64) {
        let demand = demand.borrow(py).inner.as_ref().clone();
        self.inner.submit(demand, serial);
    }

    /// Block until the next valid work item, releasing the GIL while waiting.
    fn acquire_work(&self, py: Python<'_>) -> Option<NativeAudioWork> {
        let (serial, demand) = self.inner.acquire_work(py)?;
        Some(NativeAudioWork { serial, demand })
    }

    fn is_current(&self, serial: i64) -> bool {
        self.inner.is_current(serial)
    }

    /// Accept or reject one completed result; `true` may be forwarded.
    fn finish(&self, serial: i64) -> bool {
        self.inner.finish(serial)
    }

    fn cancel(&self, generation: i64) {
        self.inner.cancel(generation);
    }

    fn close(&self) {
        self.inner.close();
    }

    #[getter]
    fn closed(&self) -> bool {
        self.inner.is_closed()
    }

    #[getter]
    fn pending_work(&self) -> usize {
        self.inner.pending_work()
    }

    #[getter]
    fn in_flight(&self) -> bool {
        self.inner.in_flight()
    }

    #[getter]
    fn submissions(&self) -> u64 {
        self.inner.submissions()
    }

    #[getter]
    fn superseded(&self) -> u64 {
        self.inner.superseded()
    }
}

/// One half-open PCM block produced by the shared audio DSP.
#[pyclass(module = "movix._native", frozen)]
struct NativePcmBlock {
    output_start_frame: i64,
    output_end_frame: i64,
    payload: Vec<u8>,
}

impl From<audio::PcmBlock> for NativePcmBlock {
    fn from(block: audio::PcmBlock) -> Self {
        NativePcmBlock {
            output_start_frame: block.output_start_frame,
            output_end_frame: block.output_end_frame,
            payload: block.payload,
        }
    }
}

#[pymethods]
impl NativePcmBlock {
    #[getter]
    fn output_start_frame(&self) -> i64 {
        self.output_start_frame
    }

    #[getter]
    fn output_end_frame(&self) -> i64 {
        self.output_end_frame
    }

    #[getter]
    fn payload<'py>(&self, py: Python<'py>) -> Bound<'py, PyBytes> {
        PyBytes::new(py, &self.payload)
    }
}

/// One exact-Audio-Stream decode result from the shared Rust decoder.
#[pyclass(module = "movix._native", frozen)]
struct NativeAudioSegmentResult {
    output_start_frame: i64,
    output_end_frame: i64,
    phase_time_base_num: i64,
    phase_time_base_den: i64,
    first_rebased_input_time: Option<(i64, i64)>,
    blocks: Vec<NativePcmBlock>,
}

impl From<audio::DecodedSegment> for NativeAudioSegmentResult {
    fn from(segment: audio::DecodedSegment) -> Self {
        NativeAudioSegmentResult {
            output_start_frame: segment.output_start_frame,
            output_end_frame: segment.output_end_frame,
            phase_time_base_num: segment.phase_time_base.num,
            phase_time_base_den: segment.phase_time_base.den,
            first_rebased_input_time: segment
                .first_rebased_input_time
                .map(|value| (value.num, value.den)),
            blocks: segment.blocks.into_iter().map(NativePcmBlock::from).collect(),
        }
    }
}

#[pymethods]
impl NativeAudioSegmentResult {
    #[getter]
    fn output_start_frame(&self) -> i64 {
        self.output_start_frame
    }

    #[getter]
    fn output_end_frame(&self) -> i64 {
        self.output_end_frame
    }

    #[getter]
    fn phase_time_base_num(&self) -> i64 {
        self.phase_time_base_num
    }

    #[getter]
    fn phase_time_base_den(&self) -> i64 {
        self.phase_time_base_den
    }

    #[getter]
    fn first_rebased_input_time_num(&self) -> Option<i64> {
        self.first_rebased_input_time.map(|value| value.0)
    }

    #[getter]
    fn first_rebased_input_time_den(&self) -> Option<i64> {
        self.first_rebased_input_time.map(|value| value.1)
    }

    #[getter]
    fn blocks(&self) -> Vec<NativePcmBlock> {
        self.blocks
            .iter()
            .map(|block| NativePcmBlock {
                output_start_frame: block.output_start_frame,
                output_end_frame: block.output_end_frame,
                payload: block.payload.clone(),
            })
            .collect()
    }
}

/// Blocking FFmpeg I/O that releases the Python GIL around each call.
struct DetachedIo<'py> {
    py: Python<'py>,
}

impl BlockingIo for DetachedIo<'_> {
    fn read_frame(
        &self,
        context: *mut ffi::AVFormatContext,
        packet: *mut ffi::AVPacket,
    ) -> c_int {
        let context = context as usize;
        let packet = packet as usize;
        self.py.detach(move || unsafe {
            ffi::av_read_frame(context as *mut _, packet as *mut _)
        })
    }

    fn seek_frame(
        &self,
        context: *mut ffi::AVFormatContext,
        stream_index: c_int,
        timestamp: i64,
    ) -> c_int {
        let context = context as usize;
        self.py.detach(move || unsafe {
            ffi::av_seek_frame(
                context as *mut _,
                stream_index,
                timestamp,
                AVSEEK_FLAG_BACKWARD,
            )
        })
    }

    fn detached<R: Send>(&self, f: impl FnOnce() -> R + Send) -> R {
        self.py.detach(f)
    }
}

const AVSEEK_FLAG_BACKWARD: c_int = 1;

fn to_audio_pyerr(error: audio::AudioError) -> PyErr {
    if error.is_cancelled() {
        return NativeDecodeCancelled::new_err(());
    }
    NativeMediaError::new_err((
        error.code().to_string(),
        error.message(),
        error.container_stream_index(),
    ))
}

fn audio_spec(
    sample_rate: i64,
    channel_count: i64,
    sample_format: &str,
) -> PyResult<AudioSpec> {
    let sample_format = SampleFormat::from_code(sample_format).ok_or_else(|| {
        PyValueError::new_err(format!("unknown audio sample format: {sample_format}"))
    })?;
    if sample_rate <= 0 || (channel_count != 1 && channel_count != 2) {
        return Err(PyValueError::new_err("invalid audio output spec"));
    }
    Ok(AudioSpec {
        sample_rate,
        channel_count,
        sample_format,
    })
}

fn decode_request(
    demand: &AudioDemand,
    contribution: &WindowAudioContribution,
    output: AudioSpec,
) -> audio::DecodeRequest {
    audio::DecodeRequest {
        media_path: contribution.media_path.clone(),
        channels: contribution.channels,
        timeline_start: demand.timeline_start,
        timeline_duration: demand.timeline_duration,
        source_start: contribution.source_start,
        source_duration: contribution.source_duration,
        physical_first_presentation_time: contribution.physical_first_presentation_time,
        source_sample_rate: contribution.source_sample_rate,
        binding_kind: contribution.binding_kind.clone(),
        container_stream_index: contribution.container_stream_index,
        format_stream_id: contribution.format_stream_id,
        output,
        block_target: demand.block_target,
        speed: contribution.speed,
    }
}

/// The single shared local decode/resample/mix implementation.
///
/// Both Program Preview and Export consume this one owner; it holds only a
/// bounded cache of open decode sessions so consecutive segments of the same
/// source reuse one demuxer/decoder instead of re-opening the container on
/// every request.  It never interprets Program semantics.
#[pyclass(module = "movix._native")]
struct NativeAudioMixer {
    sessions: Mutex<audio::SessionCache>,
    /// Cross-window DSP state of the stateful insert chain and the Program
    /// limiter, keyed by contribution identity. One session owner therefore
    /// guarantees chunk-split equality for Preview and Export alike.
    effects: Mutex<EffectStateStore>,
}

#[pymethods]
impl NativeAudioMixer {
    #[new]
    fn new() -> Self {
        NativeAudioMixer {
            sessions: Mutex::new(audio::SessionCache::new(2)),
            effects: Mutex::new(EffectStateStore::default()),
        }
    }

    /// Decode exactly one contribution from a resolved audio demand.
    #[pyo3(signature = (demand, cancelled=None))]
    fn decode_segment(
        &self,
        py: Python<'_>,
        demand: Py<NativeAudioDemand>,
        cancelled: Option<Py<PyAny>>,
    ) -> PyResult<NativeAudioSegmentResult> {
        let (inner, output) = {
            let demand = demand.borrow(py);
            (
                Arc::clone(&demand.inner),
                audio_spec(
                    demand.inner.output_sample_rate,
                    demand.inner.output_channel_count,
                    &demand.inner.output_sample_format,
                )?,
            )
        };
        if inner.contributions.len() != 1 {
            return Err(PyValueError::new_err(
                "decode_segment requires exactly one contribution",
            ));
        }
        let request = decode_request(&inner, &inner.contributions[0], output);
        let io = DetachedIo { py };
        let mut cancel = make_cancel(py, &cancelled);
        let mut cache = self.sessions.lock().unwrap();
        audio::decode_segment(&request, &mut cache, &io, &mut cancel)
            .map(NativeAudioSegmentResult::from)
            .map_err(to_audio_pyerr)
    }

    /// The single shared sum/quantize kernel.
    fn mix_pcm_payloads(
        &self,
        py: Python<'_>,
        payloads: Vec<Vec<u8>>,
        frame_count: i64,
        output_sample_rate: i64,
        output_channel_count: i64,
        output_sample_format: String,
    ) -> PyResult<Py<PyBytes>> {
        let output = audio_spec(
            output_sample_rate,
            output_channel_count,
            &output_sample_format,
        )?;
        let mixed = audio::mix_pcm_payloads(&payloads, frame_count, &output)
            .map_err(to_audio_pyerr)?;
        Ok(PyBytes::new(py, &mixed).unbind())
    }

    /// The single shared controlled mix kernel of Preview and Export.
    #[pyo3(signature = (
        payloads, controls, limiter, window_start_frame, frame_count,
        output_sample_rate, output_channel_count, output_sample_format,
        block_frames,
    ))]
    #[allow(clippy::too_many_arguments)]
    fn mix_controlled_pcm(
        &self, py: Python<'_>, payloads: Vec<Vec<u8>>,
        controls: Vec<(
            String, String, f64, Option<(i64, i64, i64, i64)>,
            Option<(f64, f64, f64, f64, f64, f64, f64, f64, f64, bool)>,
            Option<(f64, f64, f64, f64, f64, f64, bool)>,
        )>,
        limiter: Option<(f64, f64)>,
        window_start_frame: i64,
        frame_count: i64, output_sample_rate: i64, output_channel_count: i64,
        output_sample_format: String, block_frames: usize,
    ) -> PyResult<(Py<PyBytes>, Vec<audio::MeterPeaks>)> {
        let output = audio_spec(output_sample_rate, output_channel_count, &output_sample_format)?;
        let controls: Vec<audio::ContributionControl> = controls
            .into_iter()
            .map(|(track_id, state_key, gain_db, envelope, equalizer, compressor)| {
                audio::ContributionControl {
                    track_id,
                    state_key,
                    gain_db,
                    envelope: envelope.map(
                        |(start, fade_in_end, fade_out_start, end)| audio::FadeEnvelope {
                            start, fade_in_end, fade_out_start, end,
                        },
                    ),
                    equalizer: equalizer
                        .filter(|value| value.9)
                        .map(|(
                            low_hz, low_gain, low_q, peak_hz, peak_gain, peak_q,
                            high_hz, high_gain, high_q, _enabled,
                        )| EqualizerSpec {
                            low_shelf: EqBandSpec {
                                frequency_hz: low_hz,
                                gain_db: low_gain,
                                q: low_q,
                            },
                            peaking: EqBandSpec {
                                frequency_hz: peak_hz,
                                gain_db: peak_gain,
                                q: peak_q,
                            },
                            high_shelf: EqBandSpec {
                                frequency_hz: high_hz,
                                gain_db: high_gain,
                                q: high_q,
                            },
                        }),
                    compressor: compressor
                        .filter(|value| value.6)
                        .map(|(
                            threshold_db, ratio, attack_ms, release_ms, knee_db,
                            makeup_db, _enabled,
                        )| CompressorSpec {
                            threshold_db,
                            ratio,
                            attack_ms,
                            release_ms,
                            knee_db,
                            makeup_db,
                        }),
                }
            })
            .collect();
        let limiter = limiter.map(|(ceiling_db, release_ms)| LimiterSpec {
            ceiling_db,
            release_ms,
        });
        let (pcm, meters) = py.detach(|| {
            let mut state = self.effects.lock().unwrap();
            audio::mix_controlled_pcm(
                &payloads, &controls, limiter.as_ref(), &mut state,
                window_start_frame, frame_count, &output, block_frames,
            )
        }).map_err(to_audio_pyerr)?;
        Ok((PyBytes::new(py, &pcm).unbind(), meters))
    }

    /// Release every cached open session (tab switch and close boundary).
    fn close(&self) {
        self.sessions.lock().unwrap().clear();
        self.effects.lock().unwrap().clear();
    }

    #[getter]
    fn retained_sessions(&self) -> usize {
        self.sessions.lock().unwrap().retained()
    }

    #[getter]
    fn sessions_opened(&self) -> u64 {
        self.sessions.lock().unwrap().opened()
    }

    /// Bounded demuxer-level counters of this DSP session owner.
    ///
    /// Returns ``(consumed_packets, consumed_payload_bytes,
    /// foreign_packets, foreign_payload_bytes)`` for packets the demuxer
    /// actually handed back through ``av_read_frame`` since the last
    /// ``reset_demux_stats()``.  ``consumed`` is the Audio Stream the request
    /// bound; ``foreign`` is every other stream of the same container.  These
    /// are demux counters, not physical disk I/O, and they are never logged by
    /// the GUI: they exist so audio seek/refill cost can be attributed in
    /// tests and offline measurement against the production path.
    #[getter]
    fn demux_stats(&self) -> (u64, u64, u64, u64) {
        let stats = self.sessions.lock().unwrap().demux_stats();
        (
            stats.consumed_packets,
            stats.consumed_payload_bytes,
            stats.foreign_packets,
            stats.foreign_payload_bytes,
        )
    }

    /// Reset the bounded demux counters of this session owner.
    fn reset_demux_stats(&self) {
        self.sessions.lock().unwrap().reset_demux_stats();
    }
}

/// Incremental BS.1770 loudness / true-peak meter of the shared DSP.
///
/// The caller feeds exactly the PCM the shared Preview/Export mixer produced for
/// one Audio Element window. Nothing here reads the Project, the Timeline or the
/// media, so the measurement cannot drift from what the user hears.
#[pyclass(module = "movix._native")]
struct NativeLoudnessMeter {
    meter: Mutex<LoudnessMeter>,
}

#[pymethods]
impl NativeLoudnessMeter {
    #[new]
    fn new(sample_rate: i64, channel_count: i64) -> PyResult<Self> {
        LoudnessMeter::new(sample_rate, channel_count)
            .map(|meter| NativeLoudnessMeter {
                meter: Mutex::new(meter),
            })
            .map_err(pyo3::exceptions::PyValueError::new_err)
    }

    /// Feed interleaved normalized ``float32`` PCM of one contiguous window.
    fn feed(&self, py: Python<'_>, payload: Vec<u8>) -> PyResult<()> {
        if payload.len() % 4 != 0 {
            return Err(pyo3::exceptions::PyValueError::new_err(
                "loudness payload must be interleaved float32 PCM",
            ));
        }
        let samples: Vec<f32> = payload
            .chunks_exact(4)
            .map(|bytes| f32::from_le_bytes(bytes.try_into().unwrap()))
            .collect();
        py.detach(|| {
            let mut meter = self.meter.lock().unwrap();
            meter.feed(&samples)
        })
        .map_err(pyo3::exceptions::PyValueError::new_err)
    }

    /// Return ``(integrated_lufs, sample_peak_db, true_peak_db, blocks, gated)``.
    fn finish(&self) -> (Option<f64>, f64, f64, i64, i64) {
        let meter = self.meter.lock().unwrap();
        meter.finish().into_tuple()
    }
}

/// One static rectangle/ellipse mask value of one effect entry.
#[pyclass(module = "movix._native", frozen)]
struct NativeEffectMask {
    spec: MaskSpec,
}

#[pymethods]
impl NativeEffectMask {
    #[new]
    #[pyo3(signature = (
        shape,
        center_x_num,
        center_x_den,
        center_y_num,
        center_y_den,
        width_num,
        width_den,
        height_num,
        height_den,
        feather_num,
        feather_den,
        invert,
    ))]
    #[allow(clippy::too_many_arguments)]
    fn new(
        shape: u8,
        center_x_num: i64,
        center_x_den: i64,
        center_y_num: i64,
        center_y_den: i64,
        width_num: i64,
        width_den: i64,
        height_num: i64,
        height_den: i64,
        feather_num: i64,
        feather_den: i64,
        invert: bool,
    ) -> PyResult<Self> {
        if !matches!(shape, MASK_RECTANGLE | MASK_ELLIPSE) {
            return Err(PyValueError::new_err(
                "mask shape must be rectangle or ellipse",
            ));
        }
        Ok(NativeEffectMask {
            spec: MaskSpec {
                shape,
                center_x: exact_rational(center_x_num, center_x_den, "mask center_x")?,
                center_y: exact_rational(center_y_num, center_y_den, "mask center_y")?,
                width: exact_rational(width_num, width_den, "mask width")?,
                height: exact_rational(height_num, height_den, "mask height")?,
                feather: exact_rational(feather_num, feather_den, "mask feather")?,
                invert,
            },
        })
    }
}

/// One enabled Clip effect entry of the ordered shared-compositor stack.
#[pyclass(module = "movix._native", frozen)]
struct NativeEffect {
    spec: EffectSpec,
}

#[pymethods]
impl NativeEffect {
    #[new]
    #[pyo3(signature = (
        kind,
        crop_left_num=0,
        crop_left_den=1,
        crop_top_num=0,
        crop_top_den=1,
        crop_right_num=0,
        crop_right_den=1,
        crop_bottom_num=0,
        crop_bottom_den=1,
        blur_radius_num=0,
        blur_radius_den=1,
        sharpen_amount_num=0,
        sharpen_amount_den=1,
        mask=None,
        key_red_num=0,
        key_red_den=1,
        key_green_num=0,
        key_green_den=1,
        key_blue_num=0,
        key_blue_den=1,
        key_similarity_num=0,
        key_similarity_den=1,
        key_feather_num=0,
        key_feather_den=1,
    ))]
    #[allow(clippy::too_many_arguments)]
    fn new(
        py: Python<'_>,
        kind: u8,
        crop_left_num: i64,
        crop_left_den: i64,
        crop_top_num: i64,
        crop_top_den: i64,
        crop_right_num: i64,
        crop_right_den: i64,
        crop_bottom_num: i64,
        crop_bottom_den: i64,
        blur_radius_num: i64,
        blur_radius_den: i64,
        sharpen_amount_num: i64,
        sharpen_amount_den: i64,
        mask: Option<Py<NativeEffectMask>>,
        key_red_num: i64,
        key_red_den: i64,
        key_green_num: i64,
        key_green_den: i64,
        key_blue_num: i64,
        key_blue_den: i64,
        key_similarity_num: i64,
        key_similarity_den: i64,
        key_feather_num: i64,
        key_feather_den: i64,
    ) -> PyResult<Self> {
        if !matches!(
            kind,
            EFFECT_CROP | EFFECT_BLUR | EFFECT_SHARPEN | EFFECT_CHROMA_KEY
        ) {
            return Err(PyValueError::new_err(
                "effect kind must be crop, blur, sharpen or chroma_key",
            ));
        }
        let mask_spec = match mask {
            None => None,
            Some(value) => Some(value.borrow(py).spec.clone()),
        };
        Ok(NativeEffect {
            spec: EffectSpec {
                kind,
                crop_left: exact_rational(crop_left_num, crop_left_den, "crop left")?,
                crop_top: exact_rational(crop_top_num, crop_top_den, "crop top")?,
                crop_right: exact_rational(crop_right_num, crop_right_den, "crop right")?,
                crop_bottom: exact_rational(crop_bottom_num, crop_bottom_den, "crop bottom")?,
                blur_radius: exact_rational(blur_radius_num, blur_radius_den, "blur radius")?,
                sharpen_amount: exact_rational(
                    sharpen_amount_num,
                    sharpen_amount_den,
                    "sharpen amount",
                )?,
                key_red: exact_rational(key_red_num, key_red_den, "key color red")?,
                key_green: exact_rational(
                    key_green_num,
                    key_green_den,
                    "key color green",
                )?,
                key_blue: exact_rational(key_blue_num, key_blue_den, "key color blue")?,
                key_similarity: exact_rational(
                    key_similarity_num,
                    key_similarity_den,
                    "key similarity",
                )?,
                key_feather: exact_rational(
                    key_feather_num,
                    key_feather_den,
                    "key feather",
                )?,
                mask: mask_spec,
            },
        })
    }
}

fn effect_specs(
    py: Python<'_>,
    effects: Option<Vec<Py<NativeEffect>>>,
) -> Vec<EffectSpec> {
    match effects {
        None => Vec::new(),
        Some(items) => items
            .iter()
            .map(|effect| effect.borrow(py).spec.clone())
            .collect(),
    }
}

/// Map one closed Core blend-mode token to the compositor's integer token.
///
/// A missing value is the Core default ``normal``; every other name must be
/// one of the four delivered modes, so an unknown/future token is a typed
/// binding error rather than a silent Normal fallback.
fn blend_mode_token(value: Option<String>) -> PyResult<u8> {
    match value.as_deref() {
        None | Some("normal") => Ok(compositor::BLEND_NORMAL),
        Some("multiply") => Ok(compositor::BLEND_MULTIPLY),
        Some("screen") => Ok(compositor::BLEND_SCREEN),
        Some("overlay") => Ok(compositor::BLEND_OVERLAY),
        Some(other) => Err(PyValueError::new_err(format!(
            "unsupported blend mode token: {other}"
        ))),
    }
}

/// One measured Program scope frame (three grids plus the exact luma
/// histogram). The grids are auto-gained for display; numeric assertions use
/// the histogram and the grid bin positions, never the display intensity.
#[pyclass(module = "movix._native", frozen)]
struct NativeScopeMeasurement {
    width: u32,
    height: u32,
    luma_histogram: Vec<u32>,
    waveform: Vec<u8>,
    parade: Vec<u8>,
    vectorscope: Vec<u8>,
}

#[pymethods]
impl NativeScopeMeasurement {
    #[getter]
    fn width(&self) -> u32 {
        self.width
    }

    #[getter]
    fn height(&self) -> u32 {
        self.height
    }

    #[getter]
    fn luma_histogram(&self) -> Vec<u32> {
        self.luma_histogram.clone()
    }

    #[getter]
    fn waveform(&self, py: Python<'_>) -> Py<PyBytes> {
        PyBytes::new(py, &self.waveform).unbind()
    }

    #[getter]
    fn parade(&self, py: Python<'_>) -> Py<PyBytes> {
        PyBytes::new(py, &self.parade).unbind()
    }

    #[getter]
    fn vectorscope(&self, py: Python<'_>) -> Py<PyBytes> {
        PyBytes::new(py, &self.vectorscope).unbind()
    }
}

/// Measure the three first-generation scopes from one Program canvas RGB24.
#[pyfunction]
fn measure_program_scopes(
    raster: Vec<u8>,
    width: u32,
    height: u32,
) -> PyResult<NativeScopeMeasurement> {
    let measurement =
        scopes::measure_program_scopes(&raster, width, height).map_err(PyValueError::new_err)?;
    Ok(NativeScopeMeasurement {
        width: measurement.width,
        height: measurement.height,
        luma_histogram: measurement.luma_histogram,
        waveform: measurement.waveform,
        parade: measurement.parade,
        vectorscope: measurement.vectorscope,
    })
}

/// One Clip-owned basic grade resolved by the single movix.media encoder.
///
/// The values are the already-resolved kernel: white-balance channel gains,
/// exposure gain, contrast exponent and saturation. They are floats because the
/// physical stage is a deterministic IEEE-754 kernel, exactly like arbitrary
/// angle rotation; the persistent Core values stay exact Fractions.
#[pyclass(module = "movix._native", frozen)]
struct NativeColorGrade {
    exposure_gain: f64,
    contrast: f64,
    saturation: f64,
    red_gain: f64,
    green_gain: f64,
    blue_gain: f64,
}

#[pymethods]
impl NativeColorGrade {
    #[new]
    #[pyo3(signature = (
        exposure_gain,
        contrast,
        saturation,
        red_gain,
        green_gain,
        blue_gain,
    ))]
    fn new(
        exposure_gain: f64,
        contrast: f64,
        saturation: f64,
        red_gain: f64,
        green_gain: f64,
        blue_gain: f64,
    ) -> PyResult<Self> {
        let spec = ColorGradeSpec {
            exposure_gain,
            contrast,
            saturation,
            red_gain,
            green_gain,
            blue_gain,
        };
        if !spec.is_valid() {
            return Err(PyValueError::new_err(
                "color grade kernel is not finite or in range",
            ));
        }
        Ok(NativeColorGrade {
            exposure_gain,
            contrast,
            saturation,
            red_gain,
            green_gain,
            blue_gain,
        })
    }
}

/// One Clip-owned creative 3D LUT resolved by the single movix.media encoder.
///
/// ``size`` is the grid edge, ``intensity_num``/``intensity_den`` the exact
/// blend amount and ``grid`` the packed little-endian ``f32`` RGB grid in
/// ``.cube`` order. The grid is validated once here so the per-frame pixel
/// stage never has to re-check the whole table.
#[pyclass(module = "movix._native", frozen)]
struct NativeLut {
    size: u32,
    intensity_num: i64,
    intensity_den: i64,
    grid: std::sync::Arc<Vec<f32>>,
}

#[pymethods]
impl NativeLut {
    #[new]
    fn new(
        size: u32,
        intensity_num: i64,
        intensity_den: i64,
        grid: &Bound<'_, PyBytes>,
    ) -> PyResult<Self> {
        if !(2..=65).contains(&size) {
            return Err(PyValueError::new_err(
                "creative LUT grid size must be within 2..=65",
            ));
        }
        if intensity_den <= 0 || intensity_num < 0 || intensity_num > intensity_den {
            return Err(PyValueError::new_err(
                "creative LUT intensity must be within [0, 1]",
            ));
        }
        let raw = grid.as_bytes();
        let expected = size as usize * size as usize * size as usize * 3;
        if raw.len() != expected * 4 {
            return Err(PyValueError::new_err(
                "creative LUT grid payload does not match its size",
            ));
        }
        let mut values = Vec::with_capacity(expected);
        for chunk in raw.chunks_exact(4) {
            let value = f32::from_le_bytes([chunk[0], chunk[1], chunk[2], chunk[3]]);
            if !value.is_finite() || !(0.0..=1.0).contains(&value) {
                return Err(PyValueError::new_err(
                    "creative LUT grid values must be finite and within [0, 1]",
                ));
            }
            values.push(value);
        }
        Ok(NativeLut {
            size,
            intensity_num,
            intensity_den,
            grid: std::sync::Arc::new(values),
        })
    }
}

fn lut_spec(value: Option<&Bound<'_, NativeLut>>) -> Option<LutSpec> {
    value.map(|lut| {
        let borrowed = lut.borrow();
        LutSpec {
            size: borrowed.size,
            intensity: borrowed.intensity_num as f64 / borrowed.intensity_den as f64,
            grid: borrowed.grid.clone(),
        }
    })
}

fn caption_pyerr(error: caption::CaptionError) -> PyErr {
    NativeMediaError::new_err((error.code, error.message, None::<i64>))
}

fn caption_rational(num: i64, den: i64, field: &str) -> PyResult<Rational> {
    Rational::checked_from_i128(num as i128, den as i128).ok_or_else(|| {
        NativeMediaError::new_err((
            caption::CAPTION_INVALID_STYLE,
            format!("{field} is not a representable rational"),
            None::<i64>,
        ))
    })
}

fn caption_alignment(value: &str) -> PyResult<CaptionAlignment> {
    CaptionAlignment::parse(value).ok_or_else(|| {
        NativeMediaError::new_err((
            caption::CAPTION_INVALID_STYLE,
            format!("Caption alignment '{value}' is not left, center or right"),
            None::<i64>,
        ))
    })
}

/// One resolved caption layer for the shared compositor binding.
///
/// Every fraction is passed as an exact numerator/denominator pair; alpha
/// colors use the documented `(r<<24)|(g<<16)|(b<<8)|a` packing.
#[pyclass(module = "movix._native", frozen)]
struct NativeCaptionLayer {
    request: CaptionRenderRequest,
    allow_fallback: bool,
}

impl NativeCaptionLayer {
    fn request(&self) -> CaptionRenderRequest {
        self.request.clone()
    }

    fn allow_fallback(&self) -> bool {
        self.allow_fallback
    }
}

#[pymethods]
impl NativeCaptionLayer {
    #[new]
    #[pyo3(signature = (
        text,
        font_family,
        weight,
        italic,
        size_num,
        size_den,
        color_rgba_u32,
        alignment_str,
        outline_enabled,
        outline_width_num,
        outline_width_den,
        outline_rgba_u32,
        shadow_enabled,
        shadow_dx_num,
        shadow_dx_den,
        shadow_dy_num,
        shadow_dy_den,
        shadow_rgba_u32,
        background_enabled,
        background_rgba_u32,
        background_padding_num,
        background_padding_den,
        position_x_num,
        position_x_den,
        position_y_num,
        position_y_den,
        max_width_num,
        max_width_den,
        allow_fallback=false,
    ))]
    #[allow(clippy::too_many_arguments)]
    fn new(
        text: String,
        font_family: String,
        weight: u16,
        italic: bool,
        size_num: i64,
        size_den: i64,
        color_rgba_u32: u32,
        alignment_str: String,
        outline_enabled: bool,
        outline_width_num: i64,
        outline_width_den: i64,
        outline_rgba_u32: u32,
        shadow_enabled: bool,
        shadow_dx_num: i64,
        shadow_dx_den: i64,
        shadow_dy_num: i64,
        shadow_dy_den: i64,
        shadow_rgba_u32: u32,
        background_enabled: bool,
        background_rgba_u32: u32,
        background_padding_num: i64,
        background_padding_den: i64,
        position_x_num: i64,
        position_x_den: i64,
        position_y_num: i64,
        position_y_den: i64,
        max_width_num: i64,
        max_width_den: i64,
        allow_fallback: bool,
    ) -> PyResult<Self> {
        let style = CaptionStyleSpec {
            font: CaptionFontSpec {
                family: font_family,
                weight,
                italic,
            },
            size_fraction: caption_rational(size_num, size_den, "size_fraction")?,
            color: CaptionColor::from_rgba_u32(color_rgba_u32),
            alignment: caption_alignment(&alignment_str)?,
            outline: CaptionOutlineSpec {
                enabled: outline_enabled,
                width_fraction: caption_rational(
                    outline_width_num,
                    outline_width_den,
                    "outline_width_fraction",
                )?,
                color: CaptionColor::from_rgba_u32(outline_rgba_u32),
            },
            shadow: CaptionShadowSpec {
                enabled: shadow_enabled,
                offset_x_fraction: caption_rational(
                    shadow_dx_num,
                    shadow_dx_den,
                    "shadow_offset_x_fraction",
                )?,
                offset_y_fraction: caption_rational(
                    shadow_dy_num,
                    shadow_dy_den,
                    "shadow_offset_y_fraction",
                )?,
                color: CaptionColor::from_rgba_u32(shadow_rgba_u32),
            },
            background: CaptionBackgroundSpec {
                enabled: background_enabled,
                color: CaptionColor::from_rgba_u32(background_rgba_u32),
                padding_fraction: caption_rational(
                    background_padding_num,
                    background_padding_den,
                    "background_padding_fraction",
                )?,
            },
            position_x_fraction: caption_rational(
                position_x_num,
                position_x_den,
                "position_x_fraction",
            )?,
            position_y_fraction: caption_rational(
                position_y_num,
                position_y_den,
                "position_y_fraction",
            )?,
            max_width_fraction: caption_rational(
                max_width_num,
                max_width_den,
                "max_width_fraction",
            )?,
        };
        Ok(NativeCaptionLayer {
            request: CaptionRenderRequest { text, style },
            allow_fallback,
        })
    }
}

/// One static shape of a Title / Lower Third background or of a Graphic.
#[pyclass(module = "movix._native", frozen)]
struct NativeGraphicsShape {
    spec: crate::graphics::GraphicsShapeSpec,
}

#[pymethods]
impl NativeGraphicsShape {
    #[new]
    #[pyo3(signature = (
        shape_kind,
        x_num,
        x_den,
        y_num,
        y_den,
        width_num,
        width_den,
        height_num,
        height_den,
        rgba_u32,
        opacity_num,
        opacity_den,
    ))]
    #[allow(clippy::too_many_arguments)]
    fn new(
        shape_kind: String,
        x_num: i64,
        x_den: i64,
        y_num: i64,
        y_den: i64,
        width_num: i64,
        width_den: i64,
        height_num: i64,
        height_den: i64,
        rgba_u32: u32,
        opacity_num: i64,
        opacity_den: i64,
    ) -> PyResult<Self> {
        let kind = crate::graphics::GraphicsShapeKind::parse(&shape_kind)
            .ok_or_else(|| {
                NativeMediaError::new_err((
                    caption::CAPTION_INVALID_STYLE,
                    format!(
                        "Graphics shape kind '{shape_kind}' is not rectangle, \
                         ellipse or solid"
                    ),
                    None::<i64>,
                ))
            })?;
        Ok(NativeGraphicsShape {
            spec: crate::graphics::GraphicsShapeSpec {
                kind,
                x_fraction: caption_rational(x_num, x_den, "x_fraction")?,
                y_fraction: caption_rational(y_num, y_den, "y_fraction")?,
                width_fraction: caption_rational(
                    width_num,
                    width_den,
                    "width_fraction",
                )?,
                height_fraction: caption_rational(
                    height_num,
                    height_den,
                    "height_fraction",
                )?,
                color: CaptionColor::from_rgba_u32(rgba_u32),
                opacity: caption_rational(opacity_num, opacity_den, "opacity")?,
            },
        })
    }
}

/// One pre-rasterized straight-alpha RGBA animation sticker frame.
#[pyclass(module = "movix._native", frozen)]
struct NativeGraphicsRaster {
    spec: crate::graphics::GraphicsRasterSpec,
}

#[pymethods]
impl NativeGraphicsRaster {
    #[new]
    #[pyo3(signature = (
        x_num,
        x_den,
        y_num,
        y_den,
        width_num,
        width_den,
        height_num,
        height_den,
        raster_width,
        raster_height,
        rgba,
    ))]
    #[allow(clippy::too_many_arguments)]
    fn new(
        x_num: i64,
        x_den: i64,
        y_num: i64,
        y_den: i64,
        width_num: i64,
        width_den: i64,
        height_num: i64,
        height_den: i64,
        raster_width: u32,
        raster_height: u32,
        rgba: Vec<u8>,
    ) -> PyResult<Self> {
        Ok(NativeGraphicsRaster {
            spec: crate::graphics::GraphicsRasterSpec {
                x_fraction: caption_rational(x_num, x_den, "x_fraction")?,
                y_fraction: caption_rational(y_num, y_den, "y_fraction")?,
                width_fraction: caption_rational(
                    width_num,
                    width_den,
                    "width_fraction",
                )?,
                height_fraction: caption_rational(
                    height_num,
                    height_den,
                    "height_fraction",
                )?,
                raster_width,
                raster_height,
                rgba,
            },
        })
    }
}

/// One graphics object: Fade alpha, static shapes and text blocks.
///
/// Text blocks reuse `NativeCaptionLayer` for the already-validated text and
/// style, and add the two rendering-only spacing multipliers.
#[pyclass(module = "movix._native", frozen)]
struct NativeGraphicsObject {
    opacity: Rational,
    shapes: Vec<crate::graphics::GraphicsShapeSpec>,
    texts: Vec<caption::TextBlockSpec>,
    rasters: Vec<crate::graphics::GraphicsRasterSpec>,
}

#[pymethods]
impl NativeGraphicsObject {
    #[new]
    #[pyo3(signature = (opacity_num, opacity_den, shapes, texts, rasters=None))]
    fn new(
        opacity_num: i64,
        opacity_den: i64,
        shapes: Vec<PyRef<'_, NativeGraphicsShape>>,
        texts: Vec<(
            PyRef<'_, NativeCaptionLayer>,
            i64,
            i64,
            i64,
            i64,
            Option<(String, i64, i64, i64, i64, String)>,
        )>,
        rasters: Option<Vec<PyRef<'_, NativeGraphicsRaster>>>,
    ) -> PyResult<Self> {
        let mut resolved_texts = Vec::with_capacity(texts.len());
        for (layer, line_num, line_den, letter_num, letter_den, reveal) in texts {
            let line_spacing = caption_rational(line_num, line_den, "line_spacing")?;
            let letter_spacing =
                caption_rational(letter_num, letter_den, "letter_spacing")?;
            let mut style = layer.request.style.clone();
            // The graphics object owns its explicit background shapes, so the
            // per-text-block caption background stays disabled here.
            style.background.enabled = false;
            let reveal = match reveal {
                None => None,
                Some((preset, elapsed_num, elapsed_den, duration_num, duration_den, easing)) => {
                    let preset = caption::TextRevealPreset::parse(&preset).ok_or_else(|| {
                        caption::CaptionError::new(
                            caption::CAPTION_INVALID_STYLE,
                            format!("unknown text reveal preset '{preset}'"),
                        )
                    })
                    .map_err(caption_pyerr)?;
                    let easing = caption::TextRevealEasing::parse(&easing).ok_or_else(|| {
                        caption::CaptionError::new(
                            caption::CAPTION_INVALID_STYLE,
                            format!("unknown text reveal easing '{easing}'"),
                        )
                    })
                    .map_err(caption_pyerr)?;
                    Some(caption::TextRevealSpec {
                        preset,
                        easing,
                        elapsed: caption_rational(elapsed_num, elapsed_den, "reveal_elapsed")?,
                        duration: caption_rational(duration_num, duration_den, "reveal_duration")?,
                    })
                }
            };
            resolved_texts.push(caption::TextBlockSpec {
                text: layer.request.text.clone(),
                style,
                line_spacing: line_spacing.num as f64 / line_spacing.den as f64,
                letter_spacing: letter_spacing.num as f64
                    / letter_spacing.den as f64,
                reveal,
            });
        }
        Ok(NativeGraphicsObject {
            opacity: caption_rational(opacity_num, opacity_den, "opacity")?,
            shapes: shapes.iter().map(|shape| shape.spec).collect(),
            texts: resolved_texts,
            rasters: rasters
                .unwrap_or_default()
                .iter()
                .map(|raster| raster.spec.clone())
                .collect(),
        })
    }
}

/// One resolved graphics layer for the shared compositor binding.
#[pyclass(module = "movix._native", frozen)]
struct NativeGraphicsLayer {
    request: crate::graphics::GraphicsRenderRequest,
    allow_fallback: bool,
}

impl NativeGraphicsLayer {
    fn request(&self) -> crate::graphics::GraphicsRenderRequest {
        self.request.clone()
    }

    fn allow_fallback(&self) -> bool {
        self.allow_fallback
    }
}

#[pymethods]
impl NativeGraphicsLayer {
    #[new]
    #[pyo3(signature = (objects, allow_fallback=false))]
    fn new(
        objects: Vec<PyRef<'_, NativeGraphicsObject>>,
        allow_fallback: bool,
    ) -> Self {
        NativeGraphicsLayer {
            request: crate::graphics::GraphicsRenderRequest {
                objects: objects
                    .iter()
                    .map(|object| crate::graphics::GraphicsObjectSpec {
                        opacity: object.opacity,
                        shapes: object.shapes.clone(),
                        texts: object.texts.clone(),
                        rasters: object.rasters.clone(),
                    })
                    .collect(),
            },
            allow_fallback,
        }
    }
}

/// The report returned by one native graphics paint.
#[pyclass(module = "movix._native", frozen)]
struct NativeGraphicsPaintReport {
    painted_objects: u32,
    used_fallback: bool,
    missing_glyphs: Vec<u32>,
}

impl From<crate::graphics::GraphicsRenderReport> for NativeGraphicsPaintReport {
    fn from(report: crate::graphics::GraphicsRenderReport) -> Self {
        NativeGraphicsPaintReport {
            painted_objects: report.painted_objects,
            used_fallback: report.used_fallback,
            missing_glyphs: report.missing_glyphs,
        }
    }
}

#[pymethods]
impl NativeGraphicsPaintReport {
    #[getter]
    fn painted_objects(&self) -> u32 {
        self.painted_objects
    }

    #[getter]
    fn used_fallback(&self) -> bool {
        self.used_fallback
    }

    #[getter]
    fn missing_glyphs(&self) -> Vec<u32> {
        self.missing_glyphs.clone()
    }
}

/// The report returned by one native caption paint.
#[pyclass(module = "movix._native", frozen)]
struct NativeCaptionPaintReport {
    used_fallback: bool,
    missing_glyphs: Vec<u32>,
    resolved_family: String,
    layout_width: u32,
    layout_height: u32,
}

impl From<caption::CaptionRenderReport> for NativeCaptionPaintReport {
    fn from(report: caption::CaptionRenderReport) -> Self {
        NativeCaptionPaintReport {
            used_fallback: report.used_fallback,
            missing_glyphs: report.missing_glyphs,
            resolved_family: report.resolved_family,
            layout_width: report.layout_width,
            layout_height: report.layout_height,
        }
    }
}

#[pymethods]
impl NativeCaptionPaintReport {
    #[getter]
    fn used_fallback(&self) -> bool {
        self.used_fallback
    }

    #[getter]
    fn missing_glyphs(&self) -> Vec<u32> {
        self.missing_glyphs.clone()
    }

    #[getter]
    fn resolved_family(&self) -> String {
        self.resolved_family.clone()
    }

    #[getter]
    fn layout_width(&self) -> u32 {
        self.layout_width
    }

    #[getter]
    fn layout_height(&self) -> u32 {
        self.layout_height
    }
}

/// One normalized RGB24 layer for the shared compositor binding.
///
/// The Python `movix.media` entry constructs these from pure values; every
/// exact rational is passed as an explicit numerator/denominator pair so the
/// boundary never uses `float` for persistent program values.
#[pyclass(module = "movix._native", frozen)]
struct NativeCompositorLayer {
    raster: Vec<u8>,
    width: u32,
    height: u32,
    /// Admitted logical source raster of the layer (see `CompositorLayer`).
    logical_width: Option<u32>,
    logical_height: Option<u32>,
    mirrored_horizontally: bool,
    display_rotation_degrees_cw: i64,
    source_pixel_aspect_num: i64,
    source_pixel_aspect_den: i64,
    position_x_num: i64,
    position_x_den: i64,
    position_y_num: i64,
    position_y_den: i64,
    scale_num: i64,
    scale_den: i64,
    rotation_num: i64,
    rotation_den: i64,
    clip_mirrored_horizontally: bool,
    opacity_num: i64,
    opacity_den: i64,
    blend_mode: u8,
    transition_group: i64,
    mix_weight_num: i64,
    mix_weight_den: i64,
    fade_red: Option<u8>,
    fade_green: Option<u8>,
    fade_blue: Option<u8>,
    effects: Vec<EffectSpec>,
    grade: Option<ColorGradeSpec>,
    lut: Option<LutSpec>,
}

impl NativeCompositorLayer {
    fn resolved_grade(&self) -> Option<ColorGradeSpec> {
        self.grade
    }

    fn resolved_lut(&self) -> Option<LutSpec> {
        self.lut.clone()
    }
}

#[pymethods]
impl NativeCompositorLayer {
    #[new]
    #[pyo3(signature = (
        raster,
        width,
        height,
        mirrored_horizontally,
        display_rotation_degrees_cw,
        source_pixel_aspect_num,
        source_pixel_aspect_den,
        position_x_num,
        position_x_den,
        position_y_num,
        position_y_den,
        scale_num,
        scale_den,
        rotation_num,
        rotation_den,
        opacity_num,
        opacity_den,
        transition_group=-1,
        mix_weight_num=1,
        mix_weight_den=1,
        fade_red=None,
        fade_green=None,
        fade_blue=None,
        blend_mode=None,
        effects=None,
        color_grade=None,
        clip_mirrored_horizontally=false,
        creative_lut=None,
        logical_width=None,
        logical_height=None,
    ))]
    #[allow(clippy::too_many_arguments)]
    fn new(
        py: Python<'_>,
        raster: Vec<u8>,
        width: u32,
        height: u32,
        mirrored_horizontally: bool,
        display_rotation_degrees_cw: i64,
        source_pixel_aspect_num: i64,
        source_pixel_aspect_den: i64,
        position_x_num: i64,
        position_x_den: i64,
        position_y_num: i64,
        position_y_den: i64,
        scale_num: i64,
        scale_den: i64,
        rotation_num: i64,
        rotation_den: i64,
        opacity_num: i64,
        opacity_den: i64,
        transition_group: i64,
        mix_weight_num: i64,
        mix_weight_den: i64,
        fade_red: Option<u8>,
        fade_green: Option<u8>,
        fade_blue: Option<u8>,
        blend_mode: Option<String>,
        effects: Option<Vec<Py<NativeEffect>>>,
        color_grade: Option<&Bound<'_, NativeColorGrade>>,
        clip_mirrored_horizontally: bool,
        creative_lut: Option<&Bound<'_, NativeLut>>,
        logical_width: Option<u32>,
        logical_height: Option<u32>,
    ) -> PyResult<Self> {
        Ok(NativeCompositorLayer {
            raster,
            width,
            height,
            logical_width,
            logical_height,
            mirrored_horizontally,
            display_rotation_degrees_cw,
            source_pixel_aspect_num,
            source_pixel_aspect_den,
            position_x_num,
            position_x_den,
            position_y_num,
            position_y_den,
            scale_num,
            scale_den,
            rotation_num,
            rotation_den,
            clip_mirrored_horizontally,
            opacity_num,
            opacity_den,
            blend_mode: blend_mode_token(blend_mode)?,
            transition_group,
            mix_weight_num,
            mix_weight_den,
            fade_red,
            fade_green,
            fade_blue,
            effects: effect_specs(py, effects),
            grade: color_grade.map(|value| {
                let borrowed = value.borrow();
                ColorGradeSpec {
                    exposure_gain: borrowed.exposure_gain,
                    contrast: borrowed.contrast,
                    saturation: borrowed.saturation,
                    red_gain: borrowed.red_gain,
                    green_gain: borrowed.green_gain,
                    blue_gain: borrowed.blue_gain,
                }
            }),
            lut: lut_spec(creative_lut),
        })
    }
}

fn exact_rational(num: i64, den: i64, field: &str) -> PyResult<Rational> {
    Rational::checked_from_i128(num as i128, den as i128)
        .ok_or_else(|| PyValueError::new_err(format!("{field} is not a representable rational")))
}

/// Compose ordered normalized RGB24 layers onto the Program canvas.
///
/// This is the PyO3 binding of the single shared physical compositor; the
/// pure-value ``movix.media.compose_program_canvas_layers`` entry calls it.
#[pyfunction]
#[pyo3(signature = (
    canvas_width_pixels,
    canvas_height_pixels,
    canvas_pixel_aspect_num,
    canvas_pixel_aspect_den,
    layers,
    cancelled=None,
    caption=None,
    graphics=None,
    preview_scale_num=1,
    preview_scale_den=1,
))]
#[allow(clippy::too_many_arguments)]
fn compose_canvas_layers(
    py: Python<'_>,
    canvas_width_pixels: i64,
    canvas_height_pixels: i64,
    canvas_pixel_aspect_num: i64,
    canvas_pixel_aspect_den: i64,
    layers: &Bound<'_, PyList>,
    cancelled: Option<Py<PyAny>>,
    caption: Option<&Bound<'_, NativeCaptionLayer>>,
    graphics: Option<&Bound<'_, NativeGraphicsLayer>>,
    preview_scale_num: i64,
    preview_scale_den: i64,
) -> PyResult<Py<PyBytes>> {
    let canvas_pixel_aspect = exact_rational(
        canvas_pixel_aspect_num,
        canvas_pixel_aspect_den,
        "canvas_pixel_aspect",
    )?;
    let preview_scale = exact_rational(
        preview_scale_num,
        preview_scale_den,
        "preview_scale",
    )?;
    if !preview_scale.is_positive()
        || preview_scale.cmp_to(&Rational::from_i64(1)) == std::cmp::Ordering::Greater
    {
        return Err(PyValueError::new_err(
            "preview_scale must be in (0, 1]",
        ));
    }
    let mut parsed: Vec<CompositorLayer> = Vec::with_capacity(layers.len());
    for item in layers.iter() {
        let layer: PyRef<'_, NativeCompositorLayer> = item.extract()?;
        parsed.push(CompositorLayer {
            raster: layer.raster.clone(),
            width: layer.width,
            height: layer.height,
            logical_width: layer.logical_width,
            logical_height: layer.logical_height,
            mirrored_horizontally: layer.mirrored_horizontally,
            display_rotation_degrees_cw: layer.display_rotation_degrees_cw,
            source_pixel_aspect: exact_rational(
                layer.source_pixel_aspect_num,
                layer.source_pixel_aspect_den,
                "source_pixel_aspect",
            )?,
            position_x: exact_rational(layer.position_x_num, layer.position_x_den, "position_x")?,
            position_y: exact_rational(layer.position_y_num, layer.position_y_den, "position_y")?,
            scale: exact_rational(layer.scale_num, layer.scale_den, "scale")?,
            rotation_degrees_cw: exact_rational(
                layer.rotation_num,
                layer.rotation_den,
                "rotation_degrees_cw",
            )?,
            clip_mirrored_horizontally: layer.clip_mirrored_horizontally,
            opacity: exact_rational(layer.opacity_num, layer.opacity_den, "opacity")?,
            blend_mode: layer.blend_mode,
            group: if layer.transition_group < 0 {
                NO_GROUP
            } else {
                u32::try_from(layer.transition_group).map_err(|_| {
                    PyValueError::new_err("transition group is not representable")
                })?
            },
            mix_weight: exact_rational(
                layer.mix_weight_num,
                layer.mix_weight_den,
                "mix_weight",
            )?,
            fade_color: match (layer.fade_red, layer.fade_green, layer.fade_blue) {
                (None, None, None) => None,
                (Some(red), Some(green), Some(blue)) => Some([red, green, blue]),
                _ => {
                    return Err(PyValueError::new_err(
                        "fade color requires red, green and blue",
                    ))
                }
            },
            effects: layer.effects.clone(),
            grade: layer.resolved_grade(),
            lut: layer.resolved_lut(),
        });
    }
    let caption_paint = match caption {
        Some(value) => {
            let borrowed = value.borrow();
            Some((borrowed.request(), borrowed.allow_fallback()))
        }
        None => None,
    };
    let graphics_paint = match graphics {
        Some(value) => {
            let borrowed = value.borrow();
            Some((borrowed.request(), borrowed.allow_fallback()))
        }
        None => None,
    };
    let graphics_extent = if graphics_paint.is_some() || caption_paint.is_some() {
        Some(
            compositor::canvas_raster_size_scaled(
                canvas_width_pixels,
                canvas_height_pixels,
                canvas_pixel_aspect,
                preview_scale,
            )
            .map_err(to_pyerr)?,
        )
    } else {
        None
    };
    let caption_size = if caption_paint.is_some() {
        Some(
            compositor::canvas_raster_size_scaled(
                canvas_width_pixels,
                canvas_height_pixels,
                canvas_pixel_aspect,
                preview_scale,
            )
            .map_err(to_pyerr)?,
        )
    } else {
        None
    };
    let cancel = cancel_predicate(py, &cancelled);
    let mut output = compositor::compose_canvas_layers_scaled_with_scratch(
        canvas_width_pixels,
        canvas_height_pixels,
        canvas_pixel_aspect,
        preview_scale,
        &parsed,
        &cancel,
        &mut Vec::new(),
    )
    .map_err(to_pyerr)?;
    if let (Some((request, allow_fallback)), Some((graphics_width, graphics_height))) =
        (graphics_paint, graphics_extent)
    {
        py.detach(|| {
            crate::graphics::paint_rgb24(
                &mut output,
                graphics_width,
                graphics_height,
                &request,
                allow_fallback,
            )
        })
        .map_err(caption_pyerr)?;
    }
    if let (Some((request, allow_fallback)), Some((caption_width, caption_height))) =
        (caption_paint, caption_size)
    {
        py.detach(|| {
            caption::paint_rgb24(
                &mut output,
                caption_width,
                caption_height,
                &request,
                allow_fallback,
            )
        })
        .map_err(caption_pyerr)?;
    }
    Ok(PyBytes::new(py, &output).unbind())
}

/// Validate one controlled Lottie document and return its exact metadata.
///
/// The returned tuple is `(width, height, frame_count, fr_numerator,
/// fr_denominator)`. Unsupported features are reported as a typed
/// `NativeLottieError` carrying `(code, message, feature)`.
#[pyfunction]
fn lottie_inspect(
    py: Python<'_>,
    document: Vec<u8>,
) -> PyResult<(u32, u32, u32, i64, i64)> {
    let info = py
        .detach(|| lottie::inspect(&document))
        .map_err(lottie_pyerr)?;
    Ok((
        info.width,
        info.height,
        info.frame_count,
        info.frame_rate.num,
        info.frame_rate.den,
    ))
}

/// Render one absolute animation-local frame as straight-alpha RGBA bytes.
///
/// The caller owns all time mapping, looping and speed policy; this function
/// only rasterises exactly the requested frame at the requested output size.
#[pyfunction]
fn lottie_render_frame(
    py: Python<'_>,
    document: Vec<u8>,
    out_width: u32,
    out_height: u32,
    frame: u32,
) -> PyResult<Py<PyBytes>> {
    let rgba = py
        .detach(|| lottie::render_frame(&document, out_width, out_height, frame))
        .map_err(lottie_pyerr)?;
    Ok(PyBytes::new(py, &rgba).unbind())
}

/// Paint one caption over one tightly packed RGB24 display canvas.
#[pyfunction]
fn paint_caption_rgb24(
    py: Python<'_>,
    width: u32,
    height: u32,
    mut payload: Vec<u8>,
    caption: &Bound<'_, NativeCaptionLayer>,
) -> PyResult<(Py<PyBytes>, NativeCaptionPaintReport)> {
    let (request, allow_fallback) = {
        let borrowed = caption.borrow();
        (borrowed.request(), borrowed.allow_fallback())
    };
    let report = py
        .detach(|| caption::paint_rgb24(&mut payload, width, height, &request, allow_fallback))
        .map_err(caption_pyerr)?;
    Ok((
        PyBytes::new(py, &payload).unbind(),
        NativeCaptionPaintReport::from(report),
    ))
}

/// Paint every Title / Lower Third / Graphic object over one Program canvas.
#[pyfunction]
fn paint_graphics_rgb24(
    py: Python<'_>,
    width: u32,
    height: u32,
    mut payload: Vec<u8>,
    graphics: &Bound<'_, NativeGraphicsLayer>,
) -> PyResult<(Py<PyBytes>, NativeGraphicsPaintReport)> {
    let (request, allow_fallback) = {
        let borrowed = graphics.borrow();
        (borrowed.request(), borrowed.allow_fallback())
    };
    let report = py
        .detach(|| {
            crate::graphics::paint_rgb24(
                &mut payload,
                width,
                height,
                &request,
                allow_fallback,
            )
        })
        .map_err(caption_pyerr)?;
    Ok((
        PyBytes::new(py, &payload).unbind(),
        NativeGraphicsPaintReport::from(report),
    ))
}

/// Return the installed font families, sorted and deduplicated.
#[pyfunction]
fn caption_font_families(py: Python<'_>) -> Vec<String> {
    py.detach(caption::font_families)
}

/// Observe one caption font identity and its closest installed face.
#[pyfunction]
fn caption_observe_font(
    py: Python<'_>,
    family: String,
    weight: u16,
    italic: bool,
) -> (bool, Option<String>, u16, bool) {
    let spec = CaptionFontSpec {
        family,
        weight,
        italic,
    };
    let observation = py.detach(move || caption::observe_font(&spec));
    (
        observation.available,
        observation.resolved_family,
        observation.matched_weight,
        observation.matched_italic,
    )
}

/// Return the code points missing from the selected face (no fallback).
#[pyfunction]
fn caption_missing_glyphs(
    py: Python<'_>,
    family: String,
    weight: u16,
    italic: bool,
    texts: Vec<String>,
) -> PyResult<Vec<u32>> {
    let spec = CaptionFontSpec {
        family,
        weight,
        italic,
    };
    let missing = py
        .detach(move || {
            if !caption::observe_font(&spec).available {
                return Err(caption::CaptionError::new(
                    caption::CAPTION_FONT_MISSING,
                    format!("Caption font family '{}' is not installed", spec.family),
                ));
            }
            Ok(caption::missing_glyphs(&spec, &texts))
        })
        .map_err(caption_pyerr)?;
    Ok(missing)
}

fn cancel_predicate<'a>(
    py: Python<'a>,
    cancelled: &'a Option<Py<PyAny>>,
) -> impl Fn() -> bool + 'a {
    move || match cancelled {
        Some(callback) => match callback.bind(py).call0() {
            Ok(value) => value.is_truthy().unwrap_or(true),
            Err(_) => true,
        },
        None => false,
    }
}

fn make_cancel<'a>(
    py: Python<'a>,
    cancelled: &'a Option<Py<PyAny>>,
) -> impl FnMut() -> bool + 'a {
    move || match cancelled {
        Some(callback) => match callback.bind(py).call0() {
            Ok(value) => value.is_truthy().unwrap_or(true),
            Err(_) => true,
        },
        None => false,
    }
}

#[pymodule]
fn _native(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_class::<NativeVideoSourceSession>()?;
    module.add_class::<NativeDecodedFrame>()?;
    module.add_class::<NativeCancelToken>()?;
    module.add_class::<NativeExecutionWindowVideo>()?;
    module.add_class::<NativeColorGrade>()?;
    module.add_class::<NativeLut>()?;
    module.add_class::<NativeScopeMeasurement>()?;
    module.add_function(wrap_pyfunction!(measure_program_scopes, module)?)?;
    module.add_class::<NativeVideoLayerDemand>()?;
    module.add_class::<NativeVideoDemand>()?;
    module.add_class::<NativeVideoDelivery>()?;
    module.add_class::<NativeVideoExecutor>()?;
    module.add_class::<NativeAudioContribution>()?;
    module.add_class::<NativeAudioDemand>()?;
    module.add_class::<NativeAudioWork>()?;
    module.add_class::<NativeAudioExecutor>()?;
    module.add_class::<NativePcmBlock>()?;
    module.add_class::<NativeAudioSegmentResult>()?;
    module.add_class::<NativeAudioMixer>()?;
    module.add_class::<NativeLoudnessMeter>()?;
    module.add_class::<NativeEffectMask>()?;
    module.add_class::<NativeEffect>()?;
    module.add_class::<NativeCaptionLayer>()?;
    module.add_class::<NativeGraphicsShape>()?;
    module.add_class::<NativeGraphicsRaster>()?;
    module.add_class::<NativeGraphicsObject>()?;
    module.add_class::<NativeGraphicsLayer>()?;
    module.add_class::<NativeGraphicsPaintReport>()?;
    module.add_class::<NativeCaptionPaintReport>()?;
    module.add_function(wrap_pyfunction!(paint_caption_rgb24, module)?)?;
    module.add_function(wrap_pyfunction!(paint_graphics_rgb24, module)?)?;
    module.add_function(wrap_pyfunction!(caption_font_families, module)?)?;
    module.add_function(wrap_pyfunction!(caption_observe_font, module)?)?;
    module.add_function(wrap_pyfunction!(caption_missing_glyphs, module)?)?;
    module.add_function(wrap_pyfunction!(lottie_inspect, module)?)?;
    module.add_function(wrap_pyfunction!(lottie_render_frame, module)?)?;
    module.add_class::<NativeCompositorLayer>()?;
    module.add_function(wrap_pyfunction!(compose_canvas_layers, module)?)?;
    module.add(
        "NativeMediaError",
        module.py().get_type::<NativeMediaError>(),
    )?;
    module.add(
        "NativeDecodeCancelled",
        module.py().get_type::<NativeDecodeCancelled>(),
    )?;
    module.add(
        "NativeLottieError",
        module.py().get_type::<NativeLottieError>(),
    )?;
    Ok(())
}
