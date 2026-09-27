//! PyO3 binding for the Movix native Program Preview video decode session.
//!
//! The module is imported as `movix._native`.  It exposes one strictly bound,
//! persistent video decode session and the two typed exceptions the Python
//! media boundary maps onto `movix.media.MediaError` and
//! `movix.media.PreviewVideoDecodeCancelled`.

mod audio_executor;
mod executor;
mod ffmpeg_log;
mod rational;
mod session;

use pyo3::exceptions::PyException;
use pyo3::prelude::*;
use pyo3::types::PyBytes;

use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Arc;

use audio_executor::{AudioDemand, AudioExecutor, WindowAudioContribution};
use executor::{Delivery, VideoDemand, VideoExecutor, WindowVideoContribution};
use rational::Rational;
use session::{DecodeError, DecodedFrame, VideoSourceSession};

pyo3::create_exception!(_native, NativeMediaError, PyException);
pyo3::create_exception!(_native, NativeDecodeCancelled, PyException);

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
        timeline_start_num,
        timeline_start_den,
        timeline_duration_num,
        timeline_duration_den,
        media_path,
        container_stream_index,
        binding_kind,
        media_revision,
        format_stream_id=None,
    ))]
    #[allow(clippy::too_many_arguments)]
    fn new(
        clip_id: String,
        asset_id: String,
        stream_id: String,
        timeline_start_num: i64,
        timeline_start_den: i64,
        timeline_duration_num: i64,
        timeline_duration_den: i64,
        media_path: String,
        container_stream_index: i64,
        binding_kind: String,
        media_revision: i64,
        format_stream_id: Option<i64>,
    ) -> PyResult<Self> {
        if timeline_start_den == 0 || timeline_duration_den == 0 {
            return Err(pyo3::exceptions::PyValueError::new_err(
                "rational denominator must be non-zero",
            ));
        }
        Ok(NativeExecutionWindowVideo {
            inner: Arc::new(WindowVideoContribution {
                clip_id,
                asset_id,
                stream_id,
                timeline_start: Rational::new(timeline_start_num, timeline_start_den),
                timeline_duration: Rational::new(timeline_duration_num, timeline_duration_den),
                media_path,
                container_stream_index,
                format_stream_id,
                binding_kind,
                media_revision,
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

    fn contains_program_time(&self, num: i64, den: i64) -> PyResult<bool> {
        if den == 0 {
            return Err(pyo3::exceptions::PyValueError::new_err(
                "rational denominator must be non-zero",
            ));
        }
        Ok(self.inner.contains_program_time(Rational::new(num, den)))
    }
}

/// One resolved video demand derived from the Program execution window.
///
/// This is the pure-value cross-language port value: video identity, exact
/// sample time, strict binding and media observation revision.  It is never a
/// Program model or a second interpreter.
#[pyclass(module = "movix._native", frozen)]
struct NativeVideoDemand {
    inner: VideoDemand,
}

#[pymethods]
impl NativeVideoDemand {
    #[new]
    #[pyo3(signature = (
        video,
        generation,
        timeline_id,
        program_num,
        program_den,
        source_num,
        source_den,
        sample_num,
        sample_den,
        source_frame=None,
    ))]
    #[allow(clippy::too_many_arguments)]
    fn new(
        video: &NativeExecutionWindowVideo,
        generation: i64,
        timeline_id: String,
        program_num: i64,
        program_den: i64,
        source_num: i64,
        source_den: i64,
        sample_num: i64,
        sample_den: i64,
        source_frame: Option<i64>,
    ) -> PyResult<Self> {
        if program_den == 0 || source_den == 0 || sample_den == 0 {
            return Err(pyo3::exceptions::PyValueError::new_err(
                "rational denominator must be non-zero",
            ));
        }
        Ok(NativeVideoDemand {
            inner: VideoDemand {
                contribution: Arc::clone(&video.inner),
                generation,
                timeline_id,
                program_time: Rational::new(program_num, program_den),
                source_time: Rational::new(source_num, source_den),
                sample_time: Rational::new(sample_num, sample_den),
                source_frame,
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
    fn generation(&self) -> i64 {
        self.inner.generation
    }

    #[getter]
    fn timeline_id(&self) -> &str {
        &self.inner.timeline_id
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
}


/// One completed delivery from the Rust video executor.
#[pyclass(module = "movix._native", frozen)]
struct NativeVideoDelivery {
    kind: String,
    serial: i64,
    promoted: bool,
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
                presentation,
                width,
                height,
                line_size,
                payload,
            } => NativeVideoDelivery {
                kind: "frame".to_string(),
                serial,
                promoted,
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
    ) {
        let demand = demand.borrow(py).inner.clone();
        self.inner.submit(demand, serial);
    }

    fn prefetch(
        &self,
        py: Python<'_>,
        demand: Py<NativeVideoDemand>,
        serial: i64,
    ) {
        let demand = demand.borrow(py).inner.clone();
        self.inner.prefetch(demand, serial);
    }

    /// Set or clear the cross-source cut prewarm target.  Passing `None`
    /// clears the queued/in-flight prewarm without touching the authoritative
    /// demand or the same-source lookahead.
    #[pyo3(signature = (demand=None))]
    fn prewarm(&self, py: Python<'_>, demand: Option<Py<NativeVideoDemand>>) {
        let demand = demand.map(|value| value.borrow(py).inner.clone());
        self.inner.set_prewarm(demand);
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
    ) -> PyResult<Self> {
        if source_start_den == 0
            || source_duration_den == 0
            || physical_first_presentation_time_den == 0
        {
            return Err(pyo3::exceptions::PyValueError::new_err(
                "rational denominator must be non-zero",
            ));
        }
        Ok(NativeAudioContribution {
            inner: WindowAudioContribution {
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
            },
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

#[pymodule]
fn _native(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_class::<NativeVideoSourceSession>()?;
    module.add_class::<NativeDecodedFrame>()?;
    module.add_class::<NativeCancelToken>()?;
    module.add_class::<NativeExecutionWindowVideo>()?;
    module.add_class::<NativeVideoDemand>()?;
    module.add_class::<NativeVideoDelivery>()?;
    module.add_class::<NativeVideoExecutor>()?;
    module.add_class::<NativeAudioContribution>()?;
    module.add_class::<NativeAudioDemand>()?;
    module.add_class::<NativeAudioWork>()?;
    module.add_class::<NativeAudioExecutor>()?;
    module.add(
        "NativeMediaError",
        module.py().get_type::<NativeMediaError>(),
    )?;
    module.add(
        "NativeDecodeCancelled",
        module.py().get_type::<NativeDecodeCancelled>(),
    )?;
    Ok(())
}
