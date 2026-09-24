//! PyO3 binding for the Movix native Program Preview video decode session.
//!
//! The module is imported as `movix._native`.  It exposes one strictly bound,
//! persistent video decode session and the two typed exceptions the Python
//! media boundary maps onto `movix.media.MediaError` and
//! `movix.media.PreviewVideoDecodeCancelled`.

mod rational;
mod session;

use pyo3::exceptions::PyException;
use pyo3::prelude::*;
use pyo3::types::PyBytes;

use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Arc;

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

#[pymodule]
fn _native(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_class::<NativeVideoSourceSession>()?;
    module.add_class::<NativeDecodedFrame>()?;
    module.add_class::<NativeCancelToken>()?;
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
