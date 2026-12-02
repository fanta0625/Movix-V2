"""SRT import candidate owner (Titles / Graphics / Captions R1i).

Owner: movix.app. This module owns the isolated SRT import candidate: parsing,
encoding policy, diagnostics, user corrections and the exact commit request. It
never writes the Project, history, dirty or revision: only a complete, valid and
fresh candidate can be turned into one ProjectEditRequest, which the caller
submits through the unified ProjectEditSession.

The SRT millisecond to program frame policy is owned once by movix.core
(_caption.caption_frame_for_milliseconds); this module always shows both the
original millisecond timestamp and the canonical frame time so the conversion
is visible, never silent.
"""

from __future__ import annotations

import re
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from enum import Enum
from pathlib import Path
from uuid import uuid4

from movix.core import (
    CaptionCue,
    CaptionLanguage,
    CaptionStyle,
    CoreError,
    EntityId,
    FrameRate,
    Time,
    TimeRange,
    caption_frame_for_milliseconds,
    caption_time_for_frame,
)
from movix.editing import (
    AddCaptionTrackEdit,
    InsertCaptionCuesEdit,
    ProjectEditOperation,
    ProjectEditRequest,
    ProjectEditVersion,
    SetMainCaptionTrackEdit,
)

__all__ = (
    "CaptionImportCandidate",
    "CaptionImportCue",
    "CaptionImportDiagnostic",
    "CaptionImportDiagnosticCode",
    "CaptionImportOwner",
    "CaptionImportRequest",
    "CaptionImportTarget",
    "build_caption_import_request",
    "decode_srt_bytes",
    "parse_srt_text",
)

_SRT_FILE_LIMIT_BYTES = 2 * 1024 * 1024
_SRT_TIME_PATTERN = re.compile(
    r"^(\d{1,3}):([0-5]\d):([0-5]\d)[,.](\d{1,3})$"
)


class CaptionImportDiagnosticCode(str, Enum):
    """Closed diagnostic vocabulary of an SRT import candidate."""

    FILE_UNREADABLE = "srt_file_unreadable"
    FILE_TOO_LARGE = "srt_file_too_large"
    ENCODING_UNSUPPORTED = "srt_encoding_unsupported"
    MALFORMED_BLOCK = "srt_malformed_block"
    MISSING_TIMECODE = "srt_missing_timecode"
    INVALID_TIMECODE = "srt_invalid_timecode"
    REVERSED_TIME = "srt_reversed_time"
    ZERO_DURATION = "srt_zero_duration"
    EMPTY_TEXT = "srt_empty_text"
    TEXT_TOO_LONG = "srt_text_too_long"
    INDEX_OUT_OF_ORDER = "srt_index_out_of_order"
    FRAME_CONVERSION = "srt_frame_conversion"
    OVERLAP_CANDIDATE = "srt_overlap_candidate"
    OVERLAP_EXISTING = "srt_overlap_existing"


@dataclass(frozen=True, slots=True)
class CaptionImportDiagnostic:
    code: CaptionImportDiagnosticCode
    message: str
    cue_index: int | None = None
    related_cue_index: int | None = None
    original_ms: int | None = None
    canonical: Time | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.code, CaptionImportDiagnosticCode):
            raise TypeError("code must be a CaptionImportDiagnosticCode")
        if not isinstance(self.message, str) or not self.message:
            raise ValueError("message must be a non-empty string")


@dataclass(frozen=True, slots=True)
class CaptionImportCue:
    """One reviewable SRT cue, with original and canonical time.

    An invalid cue keeps its source text and original milliseconds but has no
    canonical range; it can only be fixed or removed before commit.
    """

    index: int
    text: str
    original_start_ms: int | None
    original_end_ms: int | None
    start: Time | None
    duration: Time | None
    diagnostics: tuple[CaptionImportDiagnostic, ...] = ()
    cue_id: EntityId = ""

    def __post_init__(self) -> None:
        if isinstance(self.index, bool) or not isinstance(self.index, int):
            raise TypeError("index must be an int")
        if not isinstance(self.text, str):
            raise TypeError("text must be a string")
        if (self.start is None) != (self.duration is None):
            raise ValueError("start and duration must be provided together")
        if self.start is not None and not isinstance(self.start, Time):
            raise TypeError("start must be a Time or None")
        if self.duration is not None and not isinstance(self.duration, Time):
            raise TypeError("duration must be a Time or None")

    @property
    def is_valid(self) -> bool:
        return self.start is not None and self.duration is not None and not any(
            diagnostic.code
            in (
                CaptionImportDiagnosticCode.REVERSED_TIME,
                CaptionImportDiagnosticCode.ZERO_DURATION,
                CaptionImportDiagnosticCode.EMPTY_TEXT,
                CaptionImportDiagnosticCode.TEXT_TOO_LONG,
                CaptionImportDiagnosticCode.INVALID_TIMECODE,
                CaptionImportDiagnosticCode.MISSING_TIMECODE,
                CaptionImportDiagnosticCode.OVERLAP_CANDIDATE,
                CaptionImportDiagnosticCode.OVERLAP_EXISTING,
            )
            for diagnostic in self.diagnostics
        )

    @property
    def timeline_range(self) -> TimeRange | None:
        if self.start is None or self.duration is None:
            return None
        return TimeRange(self.start, self.duration)


@dataclass(frozen=True, slots=True)
class CaptionImportTarget:
    """Where a candidate will be committed.

    Either an existing Caption Track, or one new track with its explicit
    language and unified style. The new track id is supplied by the caller so
    the candidate and the eventual commit use the same identity.
    """

    track_id: EntityId | None = None
    new_track_id: EntityId | None = None
    new_track_name: str | None = None
    language: CaptionLanguage | None = None
    style: CaptionStyle | None = None
    set_as_main: bool = False

    def __post_init__(self) -> None:
        if (self.track_id is None) == (self.new_track_id is None):
            raise ValueError(
                "a caption import target is either one existing track or one "
                "new track"
            )
        if not isinstance(self.set_as_main, bool):
            raise TypeError("set_as_main must be a boolean")
        if self.new_track_id is not None:
            if not isinstance(self.new_track_id, str) or not self.new_track_id:
                raise ValueError("new_track_id must be a non-empty EntityId")
            if not isinstance(self.language, CaptionLanguage):
                raise TypeError("a new track requires a CaptionLanguage")
            if not isinstance(self.style, CaptionStyle):
                raise TypeError("a new track requires a CaptionStyle")
            if not isinstance(self.new_track_name, str) or not self.new_track_name.strip():
                raise ValueError("a new track requires a name")


@dataclass(frozen=True, slots=True)
class CaptionImportRequest:
    """The frozen identity/revision binding of one SRT import."""

    request_id: EntityId
    tab_id: EntityId
    runtime_id: EntityId
    runtime_generation: int
    version: ProjectEditVersion
    edit_rate: FrameRate
    target: CaptionImportTarget
    source_path: str
    existing_cues: tuple[CaptionCue, ...] = ()

    def __post_init__(self) -> None:
        for field_name in ("request_id", "tab_id", "runtime_id"):
            value = getattr(self, field_name)
            if not isinstance(value, str) or not value:
                raise ValueError(f"{field_name} must be a non-empty EntityId")
        if (
            isinstance(self.runtime_generation, bool)
            or not isinstance(self.runtime_generation, int)
            or self.runtime_generation < 0
        ):
            raise ValueError("runtime_generation must be a non-negative int")
        if not isinstance(self.version, ProjectEditVersion):
            raise TypeError("version must be a ProjectEditVersion")
        if not isinstance(self.edit_rate, FrameRate):
            raise TypeError("edit_rate must be a FrameRate")
        if not isinstance(self.target, CaptionImportTarget):
            raise TypeError("target must be a CaptionImportTarget")
        if not isinstance(self.source_path, str) or not self.source_path:
            raise ValueError("source_path must be a non-empty string")


@dataclass(frozen=True, slots=True)
class CaptionImportCandidate:
    request: CaptionImportRequest
    encoding: str | None
    cues: tuple[CaptionImportCue, ...]
    diagnostics: tuple[CaptionImportDiagnostic, ...] = ()

    @property
    def ready(self) -> bool:
        return (
            bool(self.cues)
            and all(cue.is_valid for cue in self.cues)
            and not self.diagnostics
        )

    @property
    def commit_cues(self) -> tuple[CaptionCue, ...]:
        cues: list[CaptionCue] = []
        for cue in self.cues:
            range_value = cue.timeline_range
            if range_value is None or not cue.cue_id:
                raise ValueError("candidate contains a cue without identity")
            cues.append(CaptionCue(cue.cue_id, cue.text, range_value))
        return tuple(cues)

    def with_cue(
        self,
        index: int,
        *,
        text: str | None = None,
        start: Time | None = None,
        duration: Time | None = None,
    ) -> "CaptionImportCandidate":
        """Return a corrected candidate with overlaps re-evaluated."""

        cues: list[CaptionImportCue] = []
        for cue in self.cues:
            if cue.index != index:
                cues.append(cue)
                continue
            resolved_text = cue.text if text is None else text
            resolved_start = cue.start if start is None else start
            resolved_duration = cue.duration if duration is None else duration
            diagnostics = tuple(
                diagnostic
                for diagnostic in cue.diagnostics
                if diagnostic.code
                not in (
                    CaptionImportDiagnosticCode.OVERLAP_CANDIDATE,
                    CaptionImportDiagnosticCode.OVERLAP_EXISTING,
                )
            )
            if not resolved_text.strip():
                diagnostics = (
                    *diagnostics,
                    CaptionImportDiagnostic(
                        CaptionImportDiagnosticCode.EMPTY_TEXT,
                        "The SRT cue has no text",
                        cue_index=index,
                    ),
                )
            else:
                diagnostics = tuple(
                    diagnostic
                    for diagnostic in diagnostics
                    if diagnostic.code
                    is not CaptionImportDiagnosticCode.EMPTY_TEXT
                )
            if resolved_start is None or resolved_duration is None:
                diagnostics = (
                    *diagnostics,
                    CaptionImportDiagnostic(
                        CaptionImportDiagnosticCode.ZERO_DURATION,
                        "The corrected cue has no positive duration",
                        cue_index=index,
                    ),
                )
            else:
                diagnostics = tuple(
                    diagnostic
                    for diagnostic in diagnostics
                    if diagnostic.code
                    not in (
                        CaptionImportDiagnosticCode.ZERO_DURATION,
                        CaptionImportDiagnosticCode.REVERSED_TIME,
                    )
                )
            cues.append(
                replace(
                    cue,
                    text=resolved_text,
                    start=resolved_start,
                    duration=resolved_duration,
                    diagnostics=diagnostics,
                )
            )
        return _finalize_candidate(
            replace(self, cues=tuple(cues)),
            existing_cues=self.request.existing_cues,
            edit_rate=self.request.edit_rate,
        )

    def without_cue(self, index: int) -> "CaptionImportCandidate":
        return _finalize_candidate(
            replace(
                self,
                cues=tuple(cue for cue in self.cues if cue.index != index),
            ),
            existing_cues=self.request.existing_cues,
            edit_rate=self.request.edit_rate,
        )


def decode_srt_bytes(data: bytes) -> tuple[str, str]:
    """Decode SRT bytes using one explicit, ordered policy.

    BOM-marked UTF-8/UTF-16 wins; otherwise strict UTF-8; otherwise strict
    GB18030 (a superset of GBK). A file that decodes under none of them is
    rejected instead of being silently replaced with U+FFFD.
    """

    if not isinstance(data, (bytes, bytearray)):
        raise TypeError("data must be bytes")
    raw = bytes(data)
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw[3:].decode("utf-8"), "utf-8-sig"
    if raw.startswith(b"\xff\xfe"):
        return raw[2:].decode("utf-16-le"), "utf-16-le"
    if raw.startswith(b"\xfe\xff"):
        return raw[2:].decode("utf-16-be"), "utf-16-be"
    try:
        return raw.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        pass
    try:
        return raw.decode("gb18030"), "gb18030"
    except UnicodeDecodeError as error:
        raise ValueError("unsupported SRT encoding") from error


def _parse_timecode(text: str) -> int | None:
    match = _SRT_TIME_PATTERN.match(text.strip())
    if match is None:
        return None
    hours, minutes, seconds, fraction = match.groups()
    fraction_ms = int(fraction.ljust(3, "0"))
    return (
        int(hours) * 3_600_000
        + int(minutes) * 60_000
        + int(seconds) * 1_000
        + fraction_ms
    )


def parse_srt_text(
    text: str,
    request: CaptionImportRequest,
) -> CaptionImportCandidate:
    """Parse SRT text into an isolated candidate bound to one request.

    The parser is total: malformed blocks become indexed diagnostics instead of
    raising, so the user can review, fix or remove them. Only a candidate whose
    every cue is valid and whose canonical ranges neither overlap each other
    nor the already existing cues of the target track is commit-ready.
    """

    if not isinstance(text, str):
        raise TypeError("text must be a string")
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    blocks = _split_blocks(normalized)
    cues: list[CaptionImportCue] = []
    file_diagnostics: list[CaptionImportDiagnostic] = []
    for block_index, block in enumerate(blocks, start=1):
        cues.append(_parse_block(block, block_index, request))
    if not cues:
        file_diagnostics.append(
            CaptionImportDiagnostic(
                CaptionImportDiagnosticCode.MALFORMED_BLOCK,
                "The file contains no SRT cue block",
            )
        )
    candidate = CaptionImportCandidate(
        request=request,
        encoding=None,
        cues=tuple(cues),
        diagnostics=tuple(file_diagnostics),
    )
    return _finalize_candidate(
        candidate,
        existing_cues=request.existing_cues,
        edit_rate=request.edit_rate,
    )


def _split_blocks(text: str) -> tuple[tuple[str, ...], ...]:
    blocks: list[tuple[str, ...]] = []
    current: list[str] = []
    for line in text.split("\n"):
        if line.strip() == "":
            if current:
                blocks.append(tuple(current))
                current = []
            continue
        current.append(line)
    if current:
        blocks.append(tuple(current))
    return tuple(blocks)


@dataclass(frozen=True, slots=True)
class _SrtCueTimecode:
    """One SRT block reduced to its text and millisecond timecode.

    This is the structure-level reading of an SRT file that both owners need:
    the Caption import converts it to program frames, and the Assistant's
    voice-over evidence uses the millisecond times as source presentation time.
    Keeping it here means there is exactly one SRT parser in the repository.
    """

    index: int
    start_ms: int | None
    end_ms: int | None
    text: str
    diagnostics: tuple[CaptionImportDiagnostic, ...] = ()


def _read_srt_cue_timecodes(text: str) -> tuple[_SrtCueTimecode, ...]:
    """Read every SRT block of one document, without any frame conversion.

    The function is total in the same sense as :func:`parse_srt_text`: a
    malformed block becomes a value with diagnostics instead of raising, so a
    caller can report every problem of the file at once.
    """

    if not isinstance(text, str):
        raise TypeError("text must be a string")
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    return tuple(
        _read_block(block, index, None, with_index=True)
        for index, block in enumerate(_split_blocks(normalized), start=1)
    )


def _read_block(
    block: tuple[str, ...],
    block_index: int,
    declared_index: int | None,
    *,
    with_index: bool,
) -> _SrtCueTimecode:
    """Parse one block's optional index, timecode line and body text."""

    diagnostics: list[CaptionImportDiagnostic] = []
    text_lines = list(block)
    if with_index and text_lines and text_lines[0].strip().isdigit():
        declared_index = int(text_lines[0].strip())
        text_lines = text_lines[1:]
    if declared_index is not None and declared_index != block_index:
        diagnostics.append(
            CaptionImportDiagnostic(
                CaptionImportDiagnosticCode.INDEX_OUT_OF_ORDER,
                "The SRT sequence number does not match the block order",
                cue_index=block_index,
            )
        )
    if not text_lines or "-->" not in text_lines[0]:
        diagnostics.append(
            CaptionImportDiagnostic(
                CaptionImportDiagnosticCode.MISSING_TIMECODE,
                "The SRT block has no timecode line",
                cue_index=block_index,
            )
        )
        return _SrtCueTimecode(
            index=block_index,
            start_ms=None,
            end_ms=None,
            text="\n".join(text_lines).strip(),
            diagnostics=tuple(diagnostics),
        )
    timecode_line = text_lines[0]
    body = "\n".join(text_lines[1:]).strip("\n")
    raw_start, separator, raw_end = timecode_line.partition("-->")
    if not separator:
        diagnostics.append(
            CaptionImportDiagnostic(
                CaptionImportDiagnosticCode.INVALID_TIMECODE,
                "The SRT timecode line is not a range",
                cue_index=block_index,
            )
        )
    start_ms = _parse_timecode(raw_start)
    end_token = raw_end.strip().split(" ")[0] if raw_end.strip() else ""
    end_ms = _parse_timecode(end_token)
    if start_ms is None or end_ms is None:
        diagnostics.append(
            CaptionImportDiagnostic(
                CaptionImportDiagnosticCode.INVALID_TIMECODE,
                "The SRT timecode cannot be interpreted",
                cue_index=block_index,
            )
        )
    if not body.strip():
        diagnostics.append(
            CaptionImportDiagnostic(
                CaptionImportDiagnosticCode.EMPTY_TEXT,
                "The SRT cue has no text",
                cue_index=block_index,
            )
        )
    if len(body) > 2048:
        diagnostics.append(
            CaptionImportDiagnostic(
                CaptionImportDiagnosticCode.TEXT_TOO_LONG,
                "The SRT cue text exceeds the supported length",
                cue_index=block_index,
            )
        )
    return _SrtCueTimecode(
        index=block_index,
        start_ms=start_ms,
        end_ms=end_ms,
        text=body,
        diagnostics=tuple(diagnostics),
    )


def _parse_block(
    block: tuple[str, ...],
    block_index: int,
    request: CaptionImportRequest,
) -> CaptionImportCue:
    reading = _read_block(block, block_index, None, with_index=True)
    diagnostics = list(reading.diagnostics)
    body = reading.text
    start_ms = reading.start_ms
    end_ms = reading.end_ms
    start: Time | None = None
    duration: Time | None = None
    if start_ms is not None and end_ms is not None:
        if end_ms <= start_ms:
            diagnostics.append(
                CaptionImportDiagnostic(
                    CaptionImportDiagnosticCode.ZERO_DURATION
                    if end_ms == start_ms
                    else CaptionImportDiagnosticCode.REVERSED_TIME,
                    "The SRT cue range is empty or reversed",
                    cue_index=block_index,
                    original_ms=start_ms,
                )
            )
        else:
            start_frame = caption_frame_for_milliseconds(
                start_ms,
                request.edit_rate,
            )
            end_frame = caption_frame_for_milliseconds(
                end_ms,
                request.edit_rate,
            )
            if end_frame <= start_frame:
                diagnostics.append(
                    CaptionImportDiagnostic(
                        CaptionImportDiagnosticCode.ZERO_DURATION,
                        "The SRT range collapses to a single program frame",
                        cue_index=block_index,
                        original_ms=start_ms,
                        canonical=caption_time_for_frame(
                            start_frame,
                            request.edit_rate,
                        ),
                    )
                )
            else:
                start = caption_time_for_frame(start_frame, request.edit_rate)
                duration = caption_time_for_frame(
                    end_frame,
                    request.edit_rate,
                ) - start
                diagnostics.append(
                    CaptionImportDiagnostic(
                        CaptionImportDiagnosticCode.FRAME_CONVERSION,
                        "The SRT millisecond range was converted to program "
                        "frames",
                        cue_index=block_index,
                        original_ms=start_ms,
                        canonical=start,
                    )
                )
    cue = CaptionImportCue(
        index=block_index,
        text=body,
        original_start_ms=start_ms,
        original_end_ms=end_ms,
        start=start,
        duration=duration,
        diagnostics=tuple(diagnostics),
        cue_id=f"caption-cue-{uuid4().hex}",
    )
    return cue


def _link_overlaps(
    cues: tuple[CaptionImportCue, ...],
) -> tuple[CaptionImportCue, ...]:
    valid = [
        cue
        for cue in cues
        if cue.start is not None
        and cue.duration is not None
    ]
    ordered = sorted(valid, key=lambda cue: (cue.start, cue.index))
    marked: dict[int, CaptionImportDiagnostic] = {}
    for previous, current in zip(ordered, ordered[1:]):
        previous_range = previous.timeline_range
        current_range = current.timeline_range
        if previous_range is None or current_range is None:
            continue
        if previous_range.overlaps(current_range):
            marked[current.index] = CaptionImportDiagnostic(
                CaptionImportDiagnosticCode.OVERLAP_CANDIDATE,
                "The SRT cue overlaps another candidate cue",
                cue_index=current.index,
                related_cue_index=previous.index,
                canonical=current.start,
            )
    if not marked:
        return cues
    return tuple(
        replace(
            cue,
            diagnostics=(*cue.diagnostics, marked[cue.index]),
        )
        if cue.index in marked
        else cue
        for cue in cues
    )


def _finalize_candidate(
    candidate: CaptionImportCandidate,
    *,
    existing_cues: tuple[CaptionCue, ...],
    edit_rate: FrameRate,
) -> CaptionImportCandidate:
    """Re-evaluate existing-cue and candidate overlaps on one candidate state."""

    cleaned: list[CaptionImportCue] = []
    for cue in candidate.cues:
        diagnostics = tuple(
            diagnostic
            for diagnostic in cue.diagnostics
            if diagnostic.code
            not in (
                CaptionImportDiagnosticCode.OVERLAP_CANDIDATE,
                CaptionImportDiagnosticCode.OVERLAP_EXISTING,
            )
        )
        if cue.start is not None and cue.duration is not None:
            range_value = TimeRange(cue.start, cue.duration)
            for existing in existing_cues:
                if existing.timeline_range.overlaps(range_value):
                    diagnostics = (
                        *diagnostics,
                        CaptionImportDiagnostic(
                            CaptionImportDiagnosticCode.OVERLAP_EXISTING,
                            "The SRT cue overlaps an existing cue in the target "
                            "Caption Track",
                            cue_index=cue.index,
                            canonical=cue.start,
                        ),
                    )
                    break
        cleaned.append(replace(cue, diagnostics=diagnostics))
    linked = _link_overlaps(tuple(cleaned))
    return replace(candidate, cues=linked)


def build_caption_import_request(
    candidate: CaptionImportCandidate,
    *,
    name: str | None = None,
) -> ProjectEditRequest | str:
    """Turn one complete, valid candidate into exactly one edit request.

    The returned string is a stable rejection reason (not an English message) so
    the caller can present a localized, typed explanation without parsing text.
    """

    if not isinstance(candidate, CaptionImportCandidate):
        raise TypeError("candidate must be a CaptionImportCandidate")
    if not candidate.cues:
        return "caption_import_empty_candidate"
    if not candidate.ready:
        return "caption_import_candidate_invalid"
    try:
        cues = candidate.commit_cues
    except (CoreError, ValueError):
        return "caption_import_candidate_invalid"
    target = candidate.request.target
    operations: list[ProjectEditOperation] = []
    if target.track_id is not None:
        operations.append(InsertCaptionCuesEdit(target.track_id, cues))
    else:
        if (
            target.new_track_id is None
            or target.language is None
            or target.style is None
            or target.new_track_name is None
        ):
            return "caption_import_target_invalid"
        operations.append(
            AddCaptionTrackEdit(
                track_id=target.new_track_id,
                name=target.new_track_name,
                language=target.language,
                style=target.style,
                cues=cues,
            )
        )
        if target.set_as_main:
            operations.append(SetMainCaptionTrackEdit(target.new_track_id))
    return ProjectEditRequest(
        expected=candidate.request.version,
        operations=tuple(operations),
        name=name or "Import SRT captions",
        impact_summary=tuple(cue.cue_id or cue.index for cue in candidate.cues),
    )


class CaptionImportOwner:
    """Per-tab, thread-backed SRT candidate owner.

    A submitted read/parse is bound to the exact request id; taking a result
    with another request id is impossible, and the caller must additionally
    check the tab/session/revision binding before opening a commit. A late
    result for a superseded request is discarded.
    """

    def __init__(self, *, document_root: Path | None = None) -> None:
        self._lock = threading.Lock()
        self._executor = ThreadPoolExecutor(
            max_workers=1,
            thread_name_prefix="movix-caption-import",
        )
        self._current_request_id: EntityId | None = None
        self._completed: CaptionImportCandidate | None = None
        self._closed = False
        self._document_root = document_root

    def submit(self, path: Path, request: CaptionImportRequest) -> EntityId:
        if self._closed:
            raise RuntimeError("caption import owner is closed")
        if not isinstance(request, CaptionImportRequest):
            raise TypeError("request must be a CaptionImportRequest")
        with self._lock:
            self._current_request_id = request.request_id
            self._completed = None
        self._executor.submit(self._load, Path(path), request)
        return request.request_id

    def _load(self, path: Path, request: CaptionImportRequest) -> None:
        candidate: CaptionImportCandidate
        try:
            if path.stat().st_size > _SRT_FILE_LIMIT_BYTES:
                candidate = CaptionImportCandidate(
                    request=request,
                    encoding=None,
                    cues=(),
                    diagnostics=(
                        CaptionImportDiagnostic(
                            CaptionImportDiagnosticCode.FILE_TOO_LARGE,
                            "The SRT file exceeds the supported size",
                        ),
                    ),
                )
            else:
                data = path.read_bytes()
                text, encoding = decode_srt_bytes(data)
                parsed = parse_srt_text(text, request)
                candidate = replace(parsed, encoding=encoding)
        except (OSError, ValueError) as error:
            code = (
                CaptionImportDiagnosticCode.ENCODING_UNSUPPORTED
                if isinstance(error, ValueError)
                else CaptionImportDiagnosticCode.FILE_UNREADABLE
            )
            candidate = CaptionImportCandidate(
                request=request,
                encoding=None,
                cues=(),
                diagnostics=(
                    CaptionImportDiagnostic(
                        code,
                        "The SRT file could not be read or decoded",
                    ),
                ),
            )
        with self._lock:
            if (
                not self._closed
                and self._current_request_id == request.request_id
            ):
                self._completed = candidate

    def take_completed(self) -> CaptionImportCandidate | None:
        with self._lock:
            candidate = self._completed
            if candidate is None:
                return None
            self._completed = None
            return candidate

    def cancel(self) -> None:
        with self._lock:
            self._current_request_id = None
            self._completed = None

    def close(self) -> None:
        with self._lock:
            self._closed = True
            self._current_request_id = None
            self._completed = None
        self._executor.shutdown(wait=False, cancel_futures=True)
