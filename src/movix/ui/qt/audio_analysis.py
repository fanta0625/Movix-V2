"""Qt adapter for the one loudness measurement port of a Workspace tab.

Owner: ``movix.ui.qt``. It owns threads and Qt delivery only; identity,
staleness, cancellation and the normalization proposal belong to
``movix.app``'s :class:`~movix.app.AudioAnalysisOwner`, and the actual
measurement belongs to ``movix.media``. Nothing here reads or writes the
Project, so this adapter can never become a second owner of the analysis.

The port runs one measurement at a time on a single worker thread. A superseded
request is cancelled cooperatively (the media measurement stops after at most
one bounded chunk), and its result is dropped even if it still arrives: the
owning ``AudioAnalysisOwner`` refuses deliveries whose request identity no
longer matches.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from PySide6.QtCore import QObject, Signal

from movix.media import (
    AudioLoudnessCancelled,
    AudioLoudnessJob,
    MediaError,
    measure_audio_loudness,
)


class QtAudioAnalysisPort(QObject):
    """Run one loudness measurement off the UI thread and deliver it by signal."""

    measured = Signal(int, object)
    failed = Signal(int, str, str)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._executor = ThreadPoolExecutor(
            max_workers=1,
            thread_name_prefix="movix-audio-analysis",
        )
        self._closed = False
        self._current_request_id = 0

    # -------------------------------------------------------------- lifecycle
    @property
    def is_closed(self) -> bool:
        return self._closed

    def cancelled(self, request_id: int) -> bool:
        """Cooperative cancellation probe handed to the media measurement."""

        return self._closed or request_id != self._current_request_id

    def submit(self, request_id: int, job: AudioLoudnessJob) -> None:
        """Start one measurement; any older request becomes stale at once."""

        if self._closed:
            raise RuntimeError("The audio analysis port is closed")
        if not isinstance(job, AudioLoudnessJob):
            raise TypeError("job must be an AudioLoudnessJob")
        self._current_request_id = request_id
        self._executor.submit(self._run, request_id, job)

    def cancel(self) -> None:
        self._current_request_id = 0

    def close(self) -> None:
        self._closed = True
        self._current_request_id = 0
        self._executor.shutdown(wait=False, cancel_futures=True)

    # ----------------------------------------------------------------- worker
    def _run(self, request_id: int, job: AudioLoudnessJob) -> None:
        try:
            measurement = measure_audio_loudness(
                job,
                cancelled=lambda: self.cancelled(request_id),
            )
        except AudioLoudnessCancelled:
            return
        except MediaError as error:
            self._deliver_failure(request_id, error.code, error.message)
            return
        except Exception as error:  # pragma: no cover - platform failure path
            self._deliver_failure(
                request_id,
                "audio_analysis_failed",
                str(error) or error.__class__.__name__,
            )
            return
        if self.cancelled(request_id):
            return
        self.measured.emit(request_id, measurement)

    def _deliver_failure(
        self, request_id: int, code: str, message: str
    ) -> None:
        if self.cancelled(request_id):
            return
        self.failed.emit(request_id, code, message)


__all__ = ["QtAudioAnalysisPort"]
