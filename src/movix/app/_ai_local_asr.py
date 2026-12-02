"""Local (on-device) speech transcription for the Assistant's fine cut.

Owner: ``movix.app``. This module is the product boundary between a user asking
Movix to transcribe one confirmed take and the two backends that do the work:

* :mod:`movix.media._speech_models` — the closed, pinned model catalogue and the
  verified on-disk store;
* :mod:`movix.media._speech_recognizer` — decode reuse, clamping and the
  optional ``faster-whisper`` inference.

It owns only what the user can observe: which model the review would run, how
large the download is, whether it is installed, the downloaded fraction while a
download runs, and the two background jobs (install, transcribe). It mints no
candidate, sends nothing and writes no Project. The transcript it produces goes
through the *existing* voice-over evidence assembly
(:func:`movix.app._ai_voiceover.build_speech_evidence`), so pause measurement,
cut-window validation and the evidence budget stay in one owner.

Two different failure families are deliberately kept apart:

* **install failures** (missing optional dependency, missing model, download or
  checksum failure) are typed and not retryable until the user acts again;
* **transcription failures** (undecodable audio, no recognized speech, a run
  that failed) are typed and retryable on the same frozen selection.

Nothing here uploads anything: the audio, the model and the transcript stay on
the device until the user confirms the Assistant request, whose existing review
already discloses that only transcript text, source ranges and pause evidence
are sent.
"""

from __future__ import annotations

import importlib.util
import threading
from hashlib import sha256
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from movix.core import FrameRate, TimeRange
from movix.media import MediaError
from movix.media._speech_models import (
    DEFAULT_SPEECH_MODEL_ID,
    SPEECH_MODELS,
    SpeechModel,
    SpeechModelDownloadCancelled,
    SpeechModelDownloadProgress,
    SpeechModelErrorCode,
    SpeechModelState,
    SpeechModelStatus,
    default_speech_model_root,
    inspect_speech_model,
    install_speech_model,
    speech_model,
)
from movix.media._speech_recognizer import (
    SpeechRecognizerPort,
    SpeechTranscription,
    SpeechTranscriptionErrorCode,
    SpeechTranscriptionStage,
    transcribe_speech,
)
from movix.media.playback_audio import AudioDecodeCancelled

from ._ai_voiceover import (
    AiSpeechEvidence,
    AiSpeechEvidenceFailure,
    AiTranscriptInput,
    AiTranscriptSource,
    AiTranscriptSelection,
    AiVoiceoverAsset,
    AiVoiceoverError,
    build_speech_evidence,
)

__all__ = ()

#: Identity of the review/decision rules of local transcription. A different
#: default model or disclosure changes this token.
LOCAL_ASR_POLICY = "movix.ai.local-asr.v1"

#: Optional dependency that must be importable for on-device transcription.
SPEECH_DEPENDENCY = "faster_whisper"

#: Install failures never retry by themselves: the user must act (install,
#: re-download) because the same input would fail again.
_INSTALL_FAILURE_CODES = frozenset(
    {
        SpeechModelErrorCode.UNKNOWN_MODEL.value,
        SpeechModelErrorCode.STORE_UNAVAILABLE.value,
        SpeechModelErrorCode.DOWNLOAD_FAILED.value,
        SpeechModelErrorCode.VERIFY_FAILED.value,
        SpeechModelErrorCode.WRITE_FAILED.value,
        SpeechTranscriptionErrorCode.DEPENDENCY_MISSING.value,
        SpeechTranscriptionErrorCode.MODEL_MISSING.value,
        SpeechTranscriptionErrorCode.MODEL_UNREADABLE.value,
    }
)


def speech_dependency_available() -> bool:
    """Whether this build can run the optional on-device recogniser."""

    try:
        return importlib.util.find_spec(SPEECH_DEPENDENCY) is not None
    except (ImportError, ValueError):  # pragma: no cover - broken install
        return False


def dependency_failure_code() -> str:
    return SpeechTranscriptionErrorCode.DEPENDENCY_MISSING.value


def is_install_failure(code: str) -> bool:
    """Whether ``code`` needs a user action before another attempt."""

    if not isinstance(code, str) or not code:
        raise TypeError("code must be a non-empty string")
    return code in _INSTALL_FAILURE_CODES


@dataclass(frozen=True, slots=True)
class AiLocalAsrProjection:
    """Everything the review may show about local transcription, up front.

    The review states the model name, its pinned identity, the download size and
    the licence *before* the user triggers anything, and it never claims a model
    is installed because a directory happens to exist.
    """

    model: SpeechModel
    state: SpeechModelState
    dependency_available: bool
    installed_bytes: int = 0
    downloading: bool = False
    downloaded_fraction: float = 0.0
    failure_code: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.model, SpeechModel):
            raise TypeError("model must be a SpeechModel")
        if not isinstance(self.state, SpeechModelState):
            raise TypeError("state must be a SpeechModelState")
        if not isinstance(self.dependency_available, bool):
            raise TypeError("dependency_available must be a bool")
        if isinstance(self.downloaded_fraction, bool) or not isinstance(
            self.downloaded_fraction, (int, float)
        ):
            raise TypeError("downloaded_fraction must be a number")
        if self.failure_code is not None and (
            not isinstance(self.failure_code, str) or not self.failure_code
        ):
            raise TypeError("failure_code must be a non-empty string or None")

    @property
    def ready(self) -> bool:
        """Whether a confirmed task could actually transcribe right now."""

        return (
            self.dependency_available
            and self.state is SpeechModelState.READY
            and not self.downloading
        )

    @property
    def download_size_bytes(self) -> int:
        return self.model.download_size_bytes

    @property
    def needs_install(self) -> bool:
        return (
            self.dependency_available
            and self.state is not SpeechModelState.READY
            and not self.downloading
        )


def local_asr_projection(
    model_id: str = DEFAULT_SPEECH_MODEL_ID,
    *,
    root: Path | None = None,
    dependency_available: bool | None = None,
    catalogue: tuple[SpeechModel, ...] = SPEECH_MODELS,
) -> AiLocalAsrProjection:
    """Project one model's install state for the review."""

    model = speech_model(model_id, catalogue)
    resolved = default_speech_model_root() if root is None else root
    status = model_status(model, resolved)
    return AiLocalAsrProjection(
        model=model,
        state=status.state,
        dependency_available=(
            speech_dependency_available()
            if dependency_available is None
            else dependency_available
        ),
        installed_bytes=status.installed_bytes,
    )


def model_status(model: SpeechModel, root: Path | None) -> SpeechModelStatus:
    """Install state of one model; no data directory means "not installed"."""

    if not isinstance(model, SpeechModel):
        raise TypeError("model must be a SpeechModel")
    if root is None:
        return SpeechModelStatus(
            model=model,
            state=SpeechModelState.MISSING,
            directory=Path("."),
        )
    return inspect_speech_model(model, root)


@dataclass(frozen=True, slots=True)
class AiSpeechModelReady:
    """Terminal success of one install attempt."""

    status: SpeechModelStatus

    def __post_init__(self) -> None:
        if not isinstance(self.status, SpeechModelStatus):
            raise TypeError("status must be a SpeechModelStatus")


@dataclass(frozen=True, slots=True)
class AiSpeechModelFailure:
    """Terminal failure of one install attempt."""

    code: str
    details: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.code, str) or not self.code:
            raise TypeError("code must be a non-empty string")
        if not isinstance(self.details, str):
            raise TypeError("details must be a string")


@dataclass(frozen=True, slots=True)
class AiSpeechTranscriptionStage:
    """One progress report of the running transcription step."""

    stage: SpeechTranscriptionStage

    def __post_init__(self) -> None:
        if not isinstance(self.stage, SpeechTranscriptionStage):
            raise TypeError("stage must be a SpeechTranscriptionStage")


class AiSpeechModelDownloadJob:
    """One model install on a private thread, reported once.

    The job owns exactly one attempt. It downloads only because the user pressed
    the install action that created it, it never blocks the caller, and a
    cancel, a newer attempt or a closed owner drops the late result instead of
    publishing a second install.
    """

    def __init__(
        self,
        *,
        emit: Callable[[object], None],
        root: Callable[[], Path | None] | None = None,
    ) -> None:
        if not callable(emit):
            raise TypeError("emit must be callable")
        if root is not None and not callable(root):
            raise TypeError("root must be callable or None")
        self._emit = emit
        self._root = root if root is not None else default_speech_model_root
        self._lock = threading.RLock()
        self._job_id = 0
        self._thread: threading.Thread | None = None
        self._cancelled = False
        self._closed = False

    @property
    def running(self) -> bool:
        with self._lock:
            return self._thread is not None

    def start(self, model: SpeechModel) -> bool:
        """Begin one install; refuses while another one is still running."""

        if not isinstance(model, SpeechModel):
            raise TypeError("model must be a SpeechModel")
        with self._lock:
            if self._closed or self._thread is not None:
                return False
            self._job_id += 1
            job_id = self._job_id
            self._cancelled = False
            thread = threading.Thread(
                target=self._run,
                args=(job_id, model),
                name="movix-ai-speech-model",
                daemon=True,
            )
            self._thread = thread
        thread.start()
        return True

    def cancel(self) -> None:
        """Withdraw this attempt: no result of it is reported any more."""

        with self._lock:
            self._cancelled = True
            self._thread = None

    def close(self) -> None:
        self.cancel()
        with self._lock:
            self._closed = True

    def _is_cancelled(self, job_id: int) -> bool:
        with self._lock:
            return self._cancelled or self._closed or job_id != self._job_id

    def _report(self, job_id: int, progress: SpeechModelDownloadProgress) -> None:
        if self._is_cancelled(job_id):
            raise SpeechModelDownloadCancelled()
        self._emit(progress)

    def _run(self, job_id: int, model: SpeechModel) -> None:
        result: object
        try:
            directory = install_speech_model(
                model,
                self._root(),
                on_progress=lambda progress: self._report(job_id, progress),
                cancelled=lambda: self._is_cancelled(job_id),
            )
            result = AiSpeechModelReady(
                status=SpeechModelStatus(
                    model=model,
                    state=SpeechModelState.READY,
                    directory=directory,
                    installed_bytes=model.download_size_bytes,
                )
            )
        except SpeechModelDownloadCancelled:
            return
        except MediaError as error:
            result = AiSpeechModelFailure(error.code, error.message)
        except (OSError, ValueError, TypeError, MemoryError) as error:
            result = AiSpeechModelFailure(
                SpeechModelErrorCode.WRITE_FAILED.value,
                type(error).__name__,
            )
        with self._lock:
            if job_id != self._job_id:
                return
            self._thread = None
            cancelled = self._cancelled or self._closed
        if cancelled:
            return
        self._emit(result)


class AiSpeechTranscriptionJob:
    """One on-device transcription attempt of the confirmed take.

    Order is fixed: decode the confirmed Audio Stream through the shared media
    path, run the installed model, then assemble the same
    :class:`~movix.app._ai_voiceover.AiSpeechEvidence` the SRT source produces.
    The job reports its stage on the same channel, never sends anything, and
    drops a late result after a cancel, a newer attempt or a closed owner.
    """

    def __init__(
        self,
        *,
        emit: Callable[[object], None],
        root: Callable[[], Path | None] | None = None,
        recognizer: SpeechRecognizerPort | None = None,
        dependency_available: Callable[[], bool] | None = None,
        catalogue: tuple[SpeechModel, ...] = SPEECH_MODELS,
        default_model_id: str = DEFAULT_SPEECH_MODEL_ID,
    ) -> None:
        if not callable(emit):
            raise TypeError("emit must be callable")
        if root is not None and not callable(root):
            raise TypeError("root must be callable or None")
        if recognizer is not None and not callable(recognizer):
            raise TypeError("recognizer must be callable or None")
        if dependency_available is not None and not callable(dependency_available):
            raise TypeError("dependency_available must be callable or None")
        self._emit = emit
        self._root = root if root is not None else default_speech_model_root
        self._recognizer = recognizer
        self._dependency_available = (
            speech_dependency_available
            if dependency_available is None
            else dependency_available
        )
        self._catalogue = catalogue
        self._default_model_id = default_model_id
        self._lock = threading.RLock()
        self._job_id = 0
        self._thread: threading.Thread | None = None
        self._cancelled = False
        self._closed = False

    @property
    def running(self) -> bool:
        with self._lock:
            return self._thread is not None

    def start(
        self,
        *,
        asset: AiVoiceoverAsset,
        selection: AiTranscriptSelection,
        edit_rate: FrameRate,
    ) -> bool:
        """Begin one attempt; refuses while another one is still running."""

        if not isinstance(asset, AiVoiceoverAsset):
            raise TypeError("asset must be an AiVoiceoverAsset")
        if not isinstance(selection, AiTranscriptSelection):
            raise TypeError("selection must be an AiTranscriptSelection")
        if selection.source is not AiTranscriptSource.LOCAL_ASR:
            raise ValueError("this job transcribes; it does not read a file")
        if not isinstance(edit_rate, FrameRate):
            raise TypeError("edit_rate must be a FrameRate")
        with self._lock:
            if self._closed or self._thread is not None:
                return False
            self._job_id += 1
            job_id = self._job_id
            self._cancelled = False
            thread = threading.Thread(
                target=self._run,
                args=(job_id, asset, selection, edit_rate),
                name="movix-ai-speech-transcription",
                daemon=True,
            )
            self._thread = thread
        thread.start()
        return True

    def cancel(self) -> None:
        """Withdraw this attempt: no result of it is reported any more."""

        with self._lock:
            self._cancelled = True
            self._thread = None

    def close(self) -> None:
        self.cancel()
        with self._lock:
            self._closed = True

    def _is_cancelled(self, job_id: int) -> bool:
        with self._lock:
            return self._cancelled or self._closed or job_id != self._job_id

    def _report_stage(
        self,
        job_id: int,
        stage: SpeechTranscriptionStage,
    ) -> None:
        if self._is_cancelled(job_id):
            raise AudioDecodeCancelled()
        self._emit(AiSpeechTranscriptionStage(stage))

    def _run(
        self,
        job_id: int,
        asset: AiVoiceoverAsset,
        selection: AiTranscriptSelection,
        edit_rate: FrameRate,
    ) -> None:
        result: object | None = None
        try:
            result = self._transcribe(job_id, asset, selection, edit_rate)
        except AudioDecodeCancelled:
            return
        except AiVoiceoverError as error:
            result = AiSpeechEvidenceFailure(
                error.code.value,
                error.details or "",
                retryable=True,
            )
        except MediaError as error:
            result = AiSpeechEvidenceFailure(
                error.code,
                error.message,
                retryable=not is_install_failure(error.code),
            )
        except (OSError, ValueError, TypeError, MemoryError) as error:
            result = AiSpeechEvidenceFailure(
                SpeechModelErrorCode.WRITE_FAILED.value,
                type(error).__name__,
                retryable=True,
            )
        with self._lock:
            if job_id != self._job_id:
                return
            self._thread = None
            cancelled = self._cancelled or self._closed
        if cancelled or result is None:
            return
        self._emit(result)

    def _transcribe(
        self,
        job_id: int,
        asset: AiVoiceoverAsset,
        selection: AiTranscriptSelection,
        edit_rate: FrameRate,
    ) -> AiSpeechEvidence:
        if not self._dependency_available():
            raise MediaError(
                SpeechTranscriptionErrorCode.DEPENDENCY_MISSING.value,
                "Local transcription needs the optional speech dependency",
            )
        model = speech_model(
            selection.model_id or self._default_model_id,
            self._catalogue,
        )
        root = self._root()
        status = model_status(model, root)
        if not status.ready:
            raise MediaError(
                SpeechTranscriptionErrorCode.MODEL_MISSING.value,
                "The speech model is not installed on this machine",
            )
        try:
            transcription = transcribe_speech(
                asset.analysis_request,
                model_id=model.model_id,
                model_directory=status.directory,
                recognizer=self._recognizer,
                on_stage=lambda stage: self._report_stage(job_id, stage),
                cancelled=lambda: self._is_cancelled(job_id),
            )
        except AudioDecodeCancelled:
            raise
        except MediaError:
            raise
        except (OSError, ValueError, TypeError, RuntimeError) as error:
            raise MediaError(
                SpeechTranscriptionErrorCode.FAILED.value,
                "The speech recogniser failed on this take",
            ) from error
        if self._is_cancelled(job_id):
            raise AudioDecodeCancelled()
        return build_speech_evidence(
            asset,
            transcript=transcription_input(model, transcription),
            edit_rate=edit_rate,
            cancelled=lambda: self._is_cancelled(job_id),
        )


def transcription_input(
    model: SpeechModel,
    transcription: SpeechTranscription,
) -> AiTranscriptInput:
    """Turn one local transcription into the shared transcript input.

    The label is the model's catalogue name, never a file name or a path: local
    transcription has no file, and the review, the evidence payload and any
    saved review must not invent one.
    """

    if not isinstance(model, SpeechModel):
        raise TypeError("model must be a SpeechModel")
    if not isinstance(transcription, SpeechTranscription):
        raise TypeError("transcription must be a SpeechTranscription")
    digest_source = chr(10).join(
        f"{index}:{_seconds(source_range)}:{text}"
        for index, (source_range, text) in enumerate(
            transcription.cues,
            start=1,
        )
    )
    return AiTranscriptInput(
        source=AiTranscriptSource.LOCAL_ASR,
        label=model.display_name,
        cues=tuple(transcription.cues),
        digest=sha256(digest_source.encode("utf-8")).hexdigest(),
        language=transcription.language,
        language_probability=transcription.language_probability,
        model_id=model.model_id,
    )


def _seconds(source_range: TimeRange) -> str:
    return f"{source_range.start.to_fraction()}-{source_range.end.to_fraction()}"
