"""Voiceover recording lifecycle, candidates and admission (``AUD-UC-002``).

Owner: ``movix.app``. This module owns the **one** lifecycle for microphone
recording, from the moment the user explicitly starts a capture until the
recorded file is either discarded or admitted as Project media:

* the recording device list is read through a Qt-free capture port
  (:class:`VoiceoverCapturePort`); the real device adapter lives in
  ``movix.ui.qt`` and only opens/closes the device and pushes PCM bytes, so
  nothing here depends on Qt, PyAV or a widget;
* the candidate file is written here, in the caller-provided recordings
  directory, as plain PCM WAV (standard ``wave`` writer). A capture that is
  still running is ``*.wav`` with an incomplete header inside that private
  directory; only :meth:`VoiceoverRecorder.stop` publishes a readable
  candidate;
* a finished candidate is **session state**, not Project state: it never enters
  the Project, history, dirty, revision, recovery or the Export plan. Only the
  explicit "add" intent probes it and submits one content transaction through
  the Workspace Router (Asset admission + Timeline placement together);
* a confirmed recording becomes an ordinary media file owned by the user's file
  system, exactly like an imported file. Movix never deletes it afterwards:
  cancelling only deletes this owner's own unconfirmed candidate, and Undo of
  the add transaction removes the Asset/Clip from the Project without touching
  the file (the file stays redoable and re-importable).

Identity and cleanup
--------------------
Candidates are keyed by :class:`VoiceoverOwner` (the tab and session that
recorded them), so several open tabs never see each other's candidate. Only one
capture can run application-wide because a microphone is an exclusive device;
the active capture remembers its owner. Leaving a tab keeps that tab's candidate
so the user can return, audition, re-record or discard it. Closing the tab or
closing the application deletes every still-unconfirmed candidate file, and the
admission success path calls :meth:`VoiceoverRecorder.consume`, which forgets
the candidate **without** deleting the now-referenced media file.

Reported failures are typed string codes on :class:`VoiceoverRecordingError`;
the UI maps them to messages, so no caller parses English text.
"""

from __future__ import annotations

import os
import uuid
import wave
from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Protocol

from movix.core import (
    Asset,
    Project,
    Time,
    TimeRange,
)
from movix.media import (
    CadenceProbeMode,
    MediaError,
    MediaProbe,
    ProbedAudioStream,
    ProbedVideoStream,
    adapt_probe_to_expected_media_baseline,
    import_probed_asset,
    local_media_target,
    probe_local_media,
)

from ._frame_time import align_window_to_edit_rate, floor_time_to_frame
from .placement import (
    AudioSelectionState,
    PlacementRequest,
    build_placement_plan,
    stable_audio_candidates,
)

__all__ = (
    "VOICEOVER_WAV_SAMPLE_WIDTH",
    "VoiceoverAdmission",
    "VoiceoverAudioReader",
    "VoiceoverCandidate",
    "VoiceoverCapturePort",
    "VoiceoverCommitRequest",
    "VoiceoverDevice",
    "VoiceoverFormat",
    "VoiceoverObservation",
    "VoiceoverOwner",
    "VoiceoverPhase",
    "VoiceoverPlacement",
    "VoiceoverRecorder",
    "VoiceoverRecordingError",
    "admit_voiceover_audio",
    "plan_voiceover_placement",
)

#: PCM sample width (bytes) written into every candidate WAV. 16-bit PCM is
#: requested from the device so the candidate needs no conversion layer and any
#: ordinary WAV reader (PyAV included) decodes it without extra policy.
VOICEOVER_WAV_SAMPLE_WIDTH = 2

_ERROR_CAPTURE_UNAVAILABLE = "voiceover_capture_unavailable"
_ERROR_DEVICE_MISSING = "voiceover_device_missing"
_ERROR_ALREADY_RECORDING = "voiceover_already_recording"
_ERROR_NOT_RECORDING = "voiceover_not_recording"
_ERROR_EMPTY_RECORDING = "voiceover_empty_recording"
_ERROR_WRITE_FAILED = "voiceover_write_failed"
_ERROR_RECORDING_TOO_SHORT = "voiceover_recording_too_short"
_ERROR_CANDIDATE_MISSING = "voiceover_candidate_missing"
_ERROR_PROBE_FAILED = "voiceover_probe_failed"
_ERROR_NOT_AUDIO_ONLY = "voiceover_recording_not_audio_only"
_ERROR_STREAM_INVALID = "voiceover_recording_stream_invalid"
_ERROR_DURATION_UNAVAILABLE = "voiceover_duration_unavailable"
_ERROR_AUDIO_UNAVAILABLE = "voiceover_audio_unavailable"
_ERROR_ASSET_INVALID = "voiceover_asset_invalid"


class VoiceoverPhase(str, Enum):
    """Closed phase set of one owner's recording projection."""

    IDLE = "idle"
    RECORDING = "recording"
    READY = "ready"
    FAILED = "failed"


class VoiceoverRecordingError(Exception):
    """Typed recording failure; callers branch on ``code``, never on text."""

    def __init__(self, code: str, message: str) -> None:
        if not isinstance(code, str) or not code:
            raise TypeError("code must be a non-empty string")
        if not isinstance(message, str) or not message:
            raise TypeError("message must be a non-empty string")
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True, slots=True)
class VoiceoverOwner:
    """The tab/session that owns one candidate (session identity only)."""

    tab_id: str
    session_id: str

    def __post_init__(self) -> None:
        for name in ("tab_id", "session_id"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value:
                raise ValueError(f"{name} must be a non-empty string")


@dataclass(frozen=True, slots=True)
class VoiceoverDevice:
    """One selectable recording device as reported by the capture port."""

    key: str
    name: str

    def __post_init__(self) -> None:
        if not isinstance(self.key, str) or not self.key:
            raise ValueError("key must be a non-empty string")
        if not isinstance(self.name, str) or not self.name:
            raise ValueError("name must be a non-empty string")


@dataclass(frozen=True, slots=True)
class VoiceoverFormat:
    """Exact PCM format of one capture, as the device accepted it."""

    sample_rate: int
    channel_count: int
    sample_width: int = VOICEOVER_WAV_SAMPLE_WIDTH

    def __post_init__(self) -> None:
        if (
            isinstance(self.sample_rate, bool)
            or not isinstance(self.sample_rate, int)
            or self.sample_rate <= 0
        ):
            raise ValueError("sample_rate must be a positive integer")
        if (
            isinstance(self.channel_count, bool)
            or not isinstance(self.channel_count, int)
            or self.channel_count <= 0
        ):
            raise ValueError("channel_count must be a positive integer")
        if (
            isinstance(self.sample_width, bool)
            or not isinstance(self.sample_width, int)
            or self.sample_width <= 0
        ):
            raise ValueError("sample_width must be a positive integer")

    @property
    def bytes_per_frame(self) -> int:
        return self.sample_width * self.channel_count

    def duration_for(self, frame_bytes: int) -> Time:
        """Exact duration of ``frame_bytes`` complete PCM frames."""

        if isinstance(frame_bytes, bool) or not isinstance(frame_bytes, int):
            raise TypeError("frame_bytes must be an integer")
        if frame_bytes < 0:
            raise ValueError("frame_bytes must be non-negative")
        return Time(frame_bytes // self.bytes_per_frame, self.sample_rate)


@dataclass(frozen=True, slots=True)
class VoiceoverCandidate:
    """One finished, readable recording that is not yet Project media."""

    owner: VoiceoverOwner
    path: Path
    device: VoiceoverDevice
    format: VoiceoverFormat
    frame_bytes: int

    def __post_init__(self) -> None:
        if not isinstance(self.owner, VoiceoverOwner):
            raise TypeError("owner must be a VoiceoverOwner")
        if not isinstance(self.path, Path):
            raise TypeError("path must be a Path")
        if not isinstance(self.device, VoiceoverDevice):
            raise TypeError("device must be a VoiceoverDevice")
        if not isinstance(self.format, VoiceoverFormat):
            raise TypeError("format must be a VoiceoverFormat")
        if (
            isinstance(self.frame_bytes, bool)
            or not isinstance(self.frame_bytes, int)
            or self.frame_bytes < 0
        ):
            raise ValueError("frame_bytes must be a non-negative integer")

    @property
    def duration(self) -> Time:
        return self.format.duration_for(self.frame_bytes)

    @property
    def file_name(self) -> str:
        return self.path.name


@dataclass(frozen=True, slots=True)
class VoiceoverObservation:
    """One owner's recording projection; never Project state."""

    owner: VoiceoverOwner | None
    phase: VoiceoverPhase
    device: VoiceoverDevice | None
    format: VoiceoverFormat | None
    elapsed: Time
    candidate: VoiceoverCandidate | None
    error_code: str | None
    error_message: str
    truncated: bool
    #: Identity of the capture this projection belongs to; ``None`` outside
    #: ``RECORDING``. Adapters must echo it with every delivered chunk.
    capture_id: int | None = None

    @property
    def is_recording(self) -> bool:
        return self.phase is VoiceoverPhase.RECORDING

    @property
    def has_candidate(self) -> bool:
        return self.candidate is not None


class VoiceoverCapturePort(Protocol):
    """Qt-free device boundary used by :class:`VoiceoverRecorder`.

    ``open`` receives the capture identity the recorder minted for this take and
    must attach that same identity to **every** PCM chunk and failure report it
    delivers afterwards, so :meth:`VoiceoverRecorder.append_pcm` and
    :meth:`VoiceoverRecorder.report_failure` can reject a delivery that belongs
    to an earlier take instead of writing it into the current one. ``close``
    must stop delivery and must be idempotent: the recorder calls it whenever a
    capture finishes, is aborted or is discarded, and again on recorder close.
    """

    def devices(self) -> tuple[VoiceoverDevice, ...]: ...

    def open(self, device_key: str, capture_id: int) -> VoiceoverFormat: ...

    def close(self) -> None: ...


@dataclass(slots=True)
class _ActiveCapture:
    capture_id: int
    owner: VoiceoverOwner
    device: VoiceoverDevice
    format: VoiceoverFormat
    path: Path
    writer: wave.Wave_write
    frame_bytes: int = 0
    pending: bytes = b""


class VoiceoverAudioReader:
    """Sequential PCM reader for one candidate file owned by this module."""

    def __init__(self, candidate: VoiceoverCandidate) -> None:
        if not isinstance(candidate, VoiceoverCandidate):
            raise TypeError("candidate must be a VoiceoverCandidate")
        self._candidate = candidate
        try:
            self._reader = wave.open(str(candidate.path), "rb")
        except (OSError, EOFError, wave.Error) as error:
            raise VoiceoverRecordingError(
                _ERROR_AUDIO_UNAVAILABLE,
                f"Unable to read the recorded audio: {error}",
            ) from error

    @property
    def bytes_per_frame(self) -> int:
        return self._candidate.format.bytes_per_frame

    def frames_remaining(self) -> int:
        """Frames left to read; a closed reader reports none."""

        reader = self._reader
        if reader is None:
            return 0
        return max(0, reader.getnframes() - reader.tell())

    def read(self, max_bytes: int) -> bytes:
        """Return the next whole frames, at most ``max_bytes`` bytes.

        A closed reader keeps the bounded-resource contract by returning no
        data instead of raising out of an adapter teardown path.
        """

        if isinstance(max_bytes, bool) or not isinstance(max_bytes, int):
            raise TypeError("max_bytes must be an integer")
        if max_bytes < self.bytes_per_frame:
            raise ValueError("max_bytes must cover at least one frame")
        reader = self._reader
        if reader is None:
            return b""
        frames = max_bytes // self.bytes_per_frame
        return reader.readframes(frames)

    def close(self) -> None:
        reader = getattr(self, "_reader", None)
        if reader is not None:
            self._reader = None
            reader.close()


class VoiceoverRecorder:
    """Own the microphone lifecycle and the unconfirmed candidate files."""

    def __init__(
        self,
        directory: Path | str | None,
        port: VoiceoverCapturePort,
    ) -> None:
        if directory is not None and not isinstance(directory, (str, Path)):
            raise TypeError("directory must be a path-like value or None")
        self._directory = None if directory is None else Path(directory)
        self._port = port
        self._active: _ActiveCapture | None = None
        self._candidates: dict[VoiceoverOwner, VoiceoverCandidate] = {}
        self._errors: dict[VoiceoverOwner, tuple[str, str]] = {}
        self._truncated: dict[VoiceoverOwner, bool] = {}
        self._next_capture_id = 1
        self._closed = False

    # -- observation ------------------------------------------------------

    @property
    def directory(self) -> Path | None:
        return self._directory

    @property
    def closed(self) -> bool:
        return self._closed

    def devices(self) -> tuple[VoiceoverDevice, ...]:
        if self._closed:
            return ()
        return self._port.devices()

    def observe(self, owner: VoiceoverOwner) -> VoiceoverObservation:
        self._require_owner(owner)
        active = self._active
        if active is not None and active.owner == owner:
            return VoiceoverObservation(
                owner=owner,
                phase=VoiceoverPhase.RECORDING,
                device=active.device,
                format=active.format,
                elapsed=active.format.duration_for(active.frame_bytes),
                candidate=None,
                error_code=None,
                error_message="",
                truncated=False,
                capture_id=active.capture_id,
            )
        failure = self._errors.get(owner)
        candidate = self._candidates.get(owner)
        if candidate is not None:
            return VoiceoverObservation(
                owner=owner,
                phase=VoiceoverPhase.READY,
                device=candidate.device,
                format=candidate.format,
                elapsed=candidate.duration,
                candidate=candidate,
                error_code=None if failure is None else failure[0],
                error_message="" if failure is None else failure[1],
                truncated=self._truncated.get(owner, False),
            )
        if failure is not None:
            return VoiceoverObservation(
                owner=owner,
                phase=VoiceoverPhase.FAILED,
                device=None,
                format=None,
                elapsed=Time.zero(),
                candidate=None,
                error_code=failure[0],
                error_message=failure[1],
                truncated=self._truncated.get(owner, False),
            )
        return VoiceoverObservation(
            owner=owner,
            phase=VoiceoverPhase.IDLE,
            device=None,
            format=None,
            elapsed=Time.zero(),
            candidate=None,
            error_code=None,
            error_message="",
            truncated=False,
        )

    def candidate_for(
        self, owner: VoiceoverOwner,
    ) -> VoiceoverCandidate | None:
        self._require_owner(owner)
        return self._candidates.get(owner)

    def active_owner(self) -> VoiceoverOwner | None:
        return None if self._active is None else self._active.owner

    def active_capture_id(self) -> int | None:
        """Identity of the running capture, or ``None`` when idle.

        The recorder is the only minter of capture identities; this accessor
        exists so composition/diagnostics can name the current take without
        gaining a second lifecycle owner.
        """

        return None if self._active is None else self._active.capture_id

    # -- capture lifecycle ------------------------------------------------

    def begin(
        self, owner: VoiceoverOwner, device_key: str,
    ) -> VoiceoverObservation:
        """Start one capture for ``owner`` on an explicitly chosen device.

        The previously recorded candidate of the same owner (if any) is kept
        until this capture finishes, so a failed start or a failed write never
        destroys the earlier take.
        """

        self._require_owner(owner)
        self._ensure_open()
        if not isinstance(device_key, str) or not device_key:
            raise ValueError("device_key must be a non-empty string")
        if self._active is not None:
            raise VoiceoverRecordingError(
                _ERROR_ALREADY_RECORDING,
                "Another voiceover capture is already running",
            )
        if self._directory is None:
            raise VoiceoverRecordingError(
                _ERROR_CAPTURE_UNAVAILABLE,
                "The recordings directory is unavailable",
            )
        device = next(
            (item for item in self._port.devices() if item.key == device_key),
            None,
        )
        if device is None:
            self._errors[owner] = (
                _ERROR_DEVICE_MISSING,
                "The selected recording device is no longer available",
            )
            raise VoiceoverRecordingError(
                _ERROR_DEVICE_MISSING,
                f"Recording device {device_key!r} is not available",
            )
        self._errors.pop(owner, None)
        self._truncated.pop(owner, None)
        capture_id = self._next_capture_id
        self._next_capture_id += 1
        try:
            audio_format = self._port.open(device_key, capture_id)
        except VoiceoverRecordingError:
            raise
        except Exception as error:  # pragma: no cover - adapter specific
            raise VoiceoverRecordingError(
                _ERROR_CAPTURE_UNAVAILABLE,
                f"Unable to open the recording device: {error}",
            ) from error
        if not isinstance(audio_format, VoiceoverFormat):
            self._port.close()
            raise VoiceoverRecordingError(
                _ERROR_CAPTURE_UNAVAILABLE,
                "The capture port returned no usable PCM format",
            )
        path = self._new_candidate_path()
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            writer = wave.open(str(path), "wb")
            writer.setnchannels(audio_format.channel_count)
            writer.setsampwidth(audio_format.sample_width)
            writer.setframerate(audio_format.sample_rate)
        except (OSError, wave.Error) as error:
            self._port.close()
            self._discard_file(path)
            raise VoiceoverRecordingError(
                _ERROR_WRITE_FAILED,
                f"Unable to create the recording file: {error}",
            ) from error
        self._active = _ActiveCapture(
            capture_id=capture_id,
            owner=owner,
            device=device,
            format=audio_format,
            path=path,
            writer=writer,
        )
        return self.observe(owner)
    def append_pcm(self, capture_id: int, pcm: bytes) -> bool:
        """Append one PCM chunk that belongs to ``capture_id``.

        A chunk from any other take is dropped without touching the running
        capture, so stopping A, starting B and then receiving A's late chunk can
        never append A's audio to B or shorten B.
        """

        self._require_capture_id(capture_id)
        active = self._active
        if active is None or active.capture_id != capture_id:
            return False
        if not isinstance(pcm, (bytes, bytearray, memoryview)):
            raise TypeError("pcm must be bytes-like")
        data = bytes(pcm)
        if not data:
            return False
        frame_size = active.format.bytes_per_frame
        data = active.pending + data
        complete = len(data) - (len(data) % frame_size)
        active.pending = data[complete:]
        if complete == 0:
            return False
        try:
            active.writer.writeframesraw(data[:complete])
        except (OSError, wave.Error) as error:
            self._abort_active(active, _ERROR_WRITE_FAILED, str(error))
            raise VoiceoverRecordingError(
                _ERROR_WRITE_FAILED,
                f"Unable to write the recording: {error}",
            ) from error
        active.frame_bytes += complete
        return True

    def stop(self, owner: VoiceoverOwner) -> VoiceoverCandidate | None:
        """Finish the capture and publish its candidate (no Project write)."""

        self._require_owner(owner)
        active = self._active
        if active is None or active.owner != owner:
            raise VoiceoverRecordingError(
                _ERROR_NOT_RECORDING,
                "No voiceover capture is running for this tab",
            )
        return self._finish_active(active, truncated=False)

    def report_failure(
        self, capture_id: int, code: str, message: str,
    ) -> VoiceoverObservation | None:
        """Report a device-side failure for ``capture_id`` only.

        Whatever was already captured stays available as a truncated candidate
        so the user can audition, admit or discard it; nothing is written to the
        Project. A report for a finished, discarded or superseded capture is
        ignored (``None``) so A cannot terminate B or publish an empty-failure
        state for the tab that moved on.
        """

        self._require_capture_id(capture_id)
        if not isinstance(code, str) or not code:
            raise TypeError("code must be a non-empty string")
        if not isinstance(message, str):
            raise TypeError("message must be a string")
        active = self._active
        if active is None or active.capture_id != capture_id:
            return None
        self._finish_active(active, truncated=True, failure=(code, message))
        return self.observe(active.owner)

    def discard(self, owner: VoiceoverOwner) -> bool:
        """Cancel/重录: stop the capture and delete this owner's candidate."""

        self._require_owner(owner)
        changed = False
        active = self._active
        if active is not None and active.owner == owner:
            self._active = None
            self._close_writer(active)
            self._close_port()
            self._discard_file(active.path)
            changed = True
        candidate = self._candidates.pop(owner, None)
        if candidate is not None:
            self._discard_file(candidate.path)
            changed = True
        self._truncated.pop(owner, None)
        if self._errors.pop(owner, None) is not None:
            changed = True
        return changed

    def consume(self, owner: VoiceoverOwner) -> VoiceoverCandidate | None:
        """Forget one candidate after its add transaction was accepted.

        The recorded file is now ordinary Project media and is never deleted
        here; only the session-scoped reference is released.
        """

        self._require_owner(owner)
        self._truncated.pop(owner, None)
        self._errors.pop(owner, None)
        return self._candidates.pop(owner, None)

    def open_audio(
        self, candidate: VoiceoverCandidate,
    ) -> VoiceoverAudioReader:
        """Open one candidate for audition through the app-owned WAV reader."""

        if not isinstance(candidate, VoiceoverCandidate):
            raise TypeError("candidate must be a VoiceoverCandidate")
        return VoiceoverAudioReader(candidate)

    def close(self) -> None:
        """Exit: stop the capture and delete every unconfirmed candidate."""

        if self._closed:
            return
        self._closed = True
        active = self._active
        self._active = None
        if active is not None:
            self._close_writer(active)
            self._discard_file(active.path)
        for candidate in tuple(self._candidates.values()):
            self._discard_file(candidate.path)
        self._candidates.clear()
        self._errors.clear()
        self._truncated.clear()
        self._close_port()

    # -- internals --------------------------------------------------------

    def _finish_active(
        self,
        active: _ActiveCapture,
        *,
        truncated: bool,
        failure: tuple[str, str] | None = None,
    ) -> VoiceoverCandidate | None:
        self._active = None
        self._close_writer(active)
        self._close_port()
        if active.frame_bytes == 0:
            self._discard_file(active.path)
            code, message = failure or (
                _ERROR_EMPTY_RECORDING,
                "The recording is empty",
            )
            self._errors[active.owner] = (code, message)
            self._truncated.pop(active.owner, None)
            return None
        candidate = VoiceoverCandidate(
            owner=active.owner,
            path=active.path,
            device=active.device,
            format=active.format,
            frame_bytes=active.frame_bytes,
        )
        previous = self._candidates.get(active.owner)
        self._candidates[active.owner] = candidate
        if previous is not None and previous.path != candidate.path:
            self._discard_file(previous.path)
        if failure is None:
            self._errors.pop(active.owner, None)
            self._truncated.pop(active.owner, None)
        else:
            self._errors[active.owner] = failure
            self._truncated[active.owner] = truncated
        return candidate

    def _abort_active(
        self, active: _ActiveCapture, code: str, message: str,
    ) -> None:
        if self._active is not active:
            return
        self._active = None
        self._close_writer(active)
        self._close_port()
        self._discard_file(active.path)
        self._errors[active.owner] = (code, message)
        self._truncated[active.owner] = False

    @staticmethod
    def _close_writer(active: _ActiveCapture) -> None:
        try:
            active.writer.close()
        except (OSError, wave.Error):  # pragma: no cover - device/fs teardown
            pass

    def _new_candidate_path(self) -> Path:
        assert self._directory is not None
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        name = f"voiceover-{stamp}-{uuid.uuid4().hex[:8]}.wav"
        return (self._directory / name).resolve()

    @staticmethod
    def _discard_file(path: Path) -> None:
        try:
            path.unlink(missing_ok=True)
        except OSError:  # pragma: no cover - best-effort own-candidate cleanup
            pass

    def _ensure_open(self) -> None:
        if self._closed:
            raise VoiceoverRecordingError(
                _ERROR_CAPTURE_UNAVAILABLE,
                "The voiceover recorder is closed",
            )

    @staticmethod
    def _require_owner(owner: object) -> None:
        if not isinstance(owner, VoiceoverOwner):
            raise TypeError("owner must be a VoiceoverOwner")

    @staticmethod
    def _require_capture_id(capture_id: object) -> None:
        if (
            isinstance(capture_id, bool)
            or not isinstance(capture_id, int)
            or capture_id <= 0
        ):
            raise TypeError("capture_id must be a positive integer")

    def _close_port(self) -> None:
        """Stop adapter delivery; adapters must make ``close`` idempotent."""

        try:
            self._port.close()
        except Exception:  # pragma: no cover - adapter teardown is best effort
            pass


@dataclass(frozen=True, slots=True)
class VoiceoverCommitRequest:
    """The one explicit "add this recording" intent captured at click time.

    It freezes everything the later transaction must reuse: the candidate, the
    insertion point, the explicitly chosen Media Track (``None`` means "create a
    new Media Track in the same transaction"), the display names and the Project
    revision the user was looking at. The Workspace re-checks the revision and
    tab identity before dispatching, so a late admission can never write into a
    Project the user has already changed.
    """

    owner: VoiceoverOwner
    candidate: VoiceoverCandidate
    at: Time
    track_id: str | None
    asset_name: str
    clip_name: str
    project_revision: int

    def __post_init__(self) -> None:
        if not isinstance(self.owner, VoiceoverOwner):
            raise TypeError("owner must be a VoiceoverOwner")
        if not isinstance(self.candidate, VoiceoverCandidate):
            raise TypeError("candidate must be a VoiceoverCandidate")
        if not isinstance(self.at, Time):
            raise TypeError("at must be a Time")
        if self.at < Time.zero():
            raise ValueError("at must be non-negative")
        if self.track_id is not None and (
            not isinstance(self.track_id, str) or not self.track_id
        ):
            raise ValueError("track_id must be a non-empty string or None")
        for name in ("asset_name", "clip_name"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} must be a non-empty string")
        if (
            isinstance(self.project_revision, bool)
            or not isinstance(self.project_revision, int)
            or self.project_revision < 0
        ):
            raise ValueError("project_revision must be a non-negative integer")
        if self.candidate.owner != self.owner:
            raise ValueError("candidate must belong to the requesting owner")

    @property
    def creates_track(self) -> bool:
        return self.track_id is None


@dataclass(frozen=True, slots=True)
class VoiceoverAdmission:
    """One probed candidate plus its not-yet-imported Core ``Asset``."""

    candidate: VoiceoverCandidate
    asset: Asset
    probe: MediaProbe

    def __post_init__(self) -> None:
        if not isinstance(self.candidate, VoiceoverCandidate):
            raise TypeError("candidate must be a VoiceoverCandidate")
        if not isinstance(self.asset, Asset):
            raise TypeError("asset must be an Asset")
        if not isinstance(self.probe, MediaProbe):
            raise TypeError("probe must be a MediaProbe")


def admit_voiceover_audio(
    *,
    candidate: VoiceoverCandidate,
    project: Project,
    name: str,
    asset_id: str | None = None,
) -> VoiceoverAdmission:
    """Probe one finished recording and build its Core ``Asset``.

    This is the media-admission half of the add intent: it re-reads the exact
    candidate file (so a candidate replaced on disk is never admitted), derives
    the expected-media baseline from the same fresh probe and returns the Asset
    that the single content transaction will import. It never mutates
    ``project`` and never writes the Timeline.
    """

    if not isinstance(candidate, VoiceoverCandidate):
        raise TypeError("candidate must be a VoiceoverCandidate")
    if not isinstance(project, Project):
        raise TypeError("project must be a Project")
    if not isinstance(name, str) or not name.strip():
        raise ValueError("name must be a non-empty string")
    # The recorder always publishes an absolute path; resolving here keeps the
    # admitted Core target independent of a caller's relative working directory.
    path = candidate.path.resolve()
    if not path.is_file():
        raise VoiceoverRecordingError(
            _ERROR_CANDIDATE_MISSING,
            f"The recording candidate is missing: {path}",
        )
    try:
        before = path.stat()
        probe = probe_local_media(
            path, cadence_probe_mode=CadenceProbeMode.FULL_SCAN,
        )
        after = path.stat()
    except MediaError as error:
        raise VoiceoverRecordingError(
            _ERROR_PROBE_FAILED,
            f"{error.code}: {error.message}",
        ) from error
    except OSError as error:
        raise VoiceoverRecordingError(
            _ERROR_CANDIDATE_MISSING,
            f"Unable to read the recording candidate: {error}",
        ) from error
    if (
        before.st_size != after.st_size
        or before.st_mtime_ns != after.st_mtime_ns
        or _file_identity(before) != _file_identity(after)
    ):
        raise VoiceoverRecordingError(
            _ERROR_PROBE_FAILED,
            "The recording file changed while it was being checked",
        )
    if any(isinstance(stream, ProbedVideoStream) for stream in probe.streams):
        raise VoiceoverRecordingError(
            _ERROR_NOT_AUDIO_ONLY,
            "The recording must contain audio only",
        )
    audio_streams = tuple(
        stream
        for stream in probe.streams
        if isinstance(stream, ProbedAudioStream)
    )
    if len(audio_streams) != 1:
        raise VoiceoverRecordingError(
            _ERROR_STREAM_INVALID,
            "The recording must contain exactly one audio stream",
        )
    try:
        baseline = adapt_probe_to_expected_media_baseline(
            probe,
            file_identity=_file_identity(after),
            size_bytes=after.st_size,
            modified_time_ns=after.st_mtime_ns,
        )
    except MediaError as error:
        raise VoiceoverRecordingError(
            _ERROR_PROBE_FAILED,
            f"{error.code}: {error.message}",
        ) from error
    scratch = deepcopy(project)
    stream_id = f"audio-stream-{audio_streams[0].container_stream_index}"
    try:
        asset = import_probed_asset(
            scratch,
            probe,
            asset_id=str(uuid.uuid4()) if asset_id is None else asset_id,
            name=name.strip(),
            semantic_media_target=local_media_target(path),
            stream_ids={audio_streams[0].container_stream_index: stream_id},
            expected_media_baseline=baseline,
            confirmed_stream_ids=(stream_id,),
        )
    except MediaError as error:
        raise VoiceoverRecordingError(
            _ERROR_PROBE_FAILED,
            f"{error.code}: {error.message}",
        ) from error
    return VoiceoverAdmission(candidate=candidate, asset=asset, probe=probe)


@dataclass(frozen=True, slots=True)
class VoiceoverPlacement:
    """One frozen add-intent placement: insertion time plus components."""

    at: Time
    request: PlacementRequest

    def __post_init__(self) -> None:
        if not isinstance(self.at, Time):
            raise TypeError("at must be a Time")
        if not isinstance(self.request, PlacementRequest):
            raise TypeError("request must be a PlacementRequest")


def plan_voiceover_placement(
    *,
    project: Project,
    asset: Asset,
    at: Time,
    track_id: str,
    name: str = "",
) -> VoiceoverPlacement:
    """Resolve the one add-intent placement of a recorded Asset.

    Rules (owner: this module): the target Media Track is explicit and never
    chosen silently, the insertion point is the accepted Program playhead
    floored to the Project edit grid, and the source window is the whole
    recording floored to the same grid so a partial trailing frame is left in
    the source instead of inventing programme length. Overlap, locked Tracks and
    missing tracks stay Core/editing rejections of the whole transaction.
    """

    if not isinstance(project, Project):
        raise TypeError("project must be a Project")
    if not isinstance(asset, Asset):
        raise TypeError("asset must be an Asset")
    if not isinstance(at, Time):
        raise TypeError("at must be a Time")
    if at < Time.zero():
        raise ValueError("at must be non-negative")
    if not isinstance(track_id, str) or not track_id:
        raise ValueError("track_id must be a non-empty string")
    confirmed_audio = stable_audio_candidates(asset)
    if len(confirmed_audio) != 1:
        raise VoiceoverRecordingError(
            _ERROR_ASSET_INVALID,
            "A voiceover Asset must have exactly one confirmed audio stream",
        )
    stream_id = confirmed_audio[0]
    stream = asset.get_stream(stream_id)
    if stream.duration is None or stream.duration <= Time.zero():
        raise VoiceoverRecordingError(
            _ERROR_DURATION_UNAVAILABLE,
            "The recorded audio has no usable duration",
        )
    edit_rate = project.sequence.program_settings.edit_rate
    window = align_window_to_edit_rate(
        TimeRange(start=Time.zero(), duration=stream.duration),
        edit_rate=edit_rate,
    )
    if window is None:
        raise VoiceoverRecordingError(
            _ERROR_RECORDING_TOO_SHORT,
            "The recording is shorter than one edit frame",
        )
    insertion = floor_time_to_frame(at, edit_rate)
    plan = build_placement_plan(
        asset=asset,
        at=insertion,
        track_id=track_id,
        clip_id=str(uuid.uuid4()),
        video_element_id=None,
        audio_element_ids={stream_id: str(uuid.uuid4())},
        video_stream_id=None,
        selection=AudioSelectionState(selected_stream_ids=(stream_id,)),
        default_range=window,
        name=name.strip() or asset.name,
    )
    return VoiceoverPlacement(
        at=insertion,
        request=PlacementRequest.from_plan(plan),
    )


def _file_identity(stat_result: os.stat_result) -> str | None:
    device = getattr(stat_result, "st_dev", None)
    inode = getattr(stat_result, "st_ino", None)
    if (
        isinstance(device, bool)
        or not isinstance(device, int)
        or isinstance(inode, bool)
        or not isinstance(inode, int)
    ):
        return None
    return f"{device}:{inode}"
