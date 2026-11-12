"""Source Monitor Qt runtime adapter and observable projection model.

Final production consumer: movix.ui.qt.SourceMonitorPanel and Workspace Upper Splitter.
Next wiring gate: WorkspaceWindow tab transport composition and upper splitter layout.
Deletion condition: Only deleted or replaced if the Source Monitor architecture
and playback coordinator is superseded by an accepted ADR/Contract.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

try:
    from PySide6.QtCore import QObject, QTimer, Signal
except ModuleNotFoundError as error:
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6. Install PySide6 to use the Qt viewer."
        ) from error
    raise

from movix.app.placement import placement_audio_selection
from movix.app.playback import (
    PlaybackError,
    PlaybackStatus,
)
from movix.app.source_playback import (
    SourcePlaybackCoordinator,
    SourcePlaybackState,
)
from movix.app.source_range import (
    SourceRange,
    SourceRangeSession,
)
from movix.app.target_patch import (
    PatchComponent,
    SourceAvailability,
    TargetPatchBlocker,
    TargetPatchEvaluation,
    TargetPatchSession,
    TargetTrackView,
    TrackTargetState,
)
from movix.core import Time, TimeRange, TrackKind


class SourceMediaStatus:
    """Canonical media status tokens for Source Monitor projection."""

    MATCH = "match"
    UNVERIFIED = "unverified"
    OFFLINE = "offline"
    CHANGED = "changed"
    UNBOUND = "unbound"
    UNSUPPORTED = "unsupported"
    BINDING_MISMATCH = "binding_mismatch"
    DECODE_FAILURE = "decode_failure"
    EMPTY = "empty"


BLOCKED_MEDIA_STATUSES = frozenset(
    {
        SourceMediaStatus.OFFLINE,
        SourceMediaStatus.CHANGED,
        SourceMediaStatus.UNBOUND,
        SourceMediaStatus.UNSUPPORTED,
        SourceMediaStatus.BINDING_MISMATCH,
        SourceMediaStatus.DECODE_FAILURE,
        SourceMediaStatus.EMPTY,
    }
)


@dataclass(frozen=True, slots=True)
class SourceTransportFailure:
    """Stable identity of the failure that stopped the current Source run.

    The kind selects the localized user copy; the code is diagnostic only
    and is never translated. Both come from the coordinator's typed
    ``PlaybackError`` so the panel never parses a message.
    """

    kind: str
    code: str

    def __post_init__(self) -> None:
        if not isinstance(self.kind, str) or not self.kind:
            raise ValueError("kind must be a non-empty string")
        if not isinstance(self.code, str) or not self.code:
            raise ValueError("code must be a non-empty string")


@dataclass(frozen=True, slots=True)
class SourceMonitorProjection:
    """Immutable observable projection of Source Monitor state for Qt presentation."""

    is_empty: bool
    asset_id: str | None
    stream_id: str | None
    media_status: str
    media_status_text: str
    position: Time
    duration: Time
    source_start: Time
    is_playing: bool
    is_scrubbing: bool
    is_source_end: bool
    can_step: bool
    is_audio_only: bool
    source_range: SourceRange | None
    status_hint: str | None = None
    diagnostics: tuple[str, ...] = ()
    target_patch: "SourcePatchProjection | None" = None
    color_warning: str | None = None
    asset_name: str | None = None
    transport_failure: "SourceTransportFailure | None" = None

    def __post_init__(self) -> None:
        if not isinstance(self.is_empty, bool):
            raise TypeError("is_empty must be a bool")
        if not isinstance(self.media_status, str):
            raise TypeError("media_status must be a str")
        if not isinstance(self.media_status_text, str):
            raise TypeError("media_status_text must be a str")
        if not isinstance(self.position, Time):
            raise TypeError("position must be a Time instance")
        if not isinstance(self.duration, Time):
            raise TypeError("duration must be a Time instance")
        if not isinstance(self.source_start, Time):
            raise TypeError("source_start must be a Time instance")
        if not isinstance(self.is_playing, bool):
            raise TypeError("is_playing must be a bool")
        if not isinstance(self.is_scrubbing, bool):
            raise TypeError("is_scrubbing must be a bool")
        if not isinstance(self.is_source_end, bool):
            raise TypeError("is_source_end must be a bool")
        if not isinstance(self.can_step, bool):
            raise TypeError("can_step must be a bool")
        if not isinstance(self.is_audio_only, bool):
            raise TypeError("is_audio_only must be a bool")
        if self.target_patch is not None and not isinstance(
            self.target_patch, SourcePatchProjection
        ):
            raise TypeError("target_patch must be a SourcePatchProjection or None")
        if self.asset_name is not None and not isinstance(self.asset_name, str):
            raise TypeError("asset_name must be a str or None")
        if self.transport_failure is not None and not isinstance(
            self.transport_failure, SourceTransportFailure
        ):
            raise TypeError(
                "transport_failure must be a SourceTransportFailure or None"
            )


@dataclass(frozen=True, slots=True)
class PatchStreamOption:
    """Immutable source stream option available for component patch routing."""

    stream_id: str
    name: str
    kind: str

    def __post_init__(self) -> None:
        if not isinstance(self.stream_id, str) or not self.stream_id:
            raise TypeError("stream_id must be a non-empty string")
        if not isinstance(self.name, str):
            raise TypeError("name must be a string")
        if self.kind not in ("video", "audio"):
            raise ValueError("kind must be video or audio")


@dataclass(frozen=True, slots=True)
class PatchTrackOption:
    """Immutable Timeline track option offered to the Source Monitor patch UI."""

    track_id: str
    name: str
    kind: str
    locked: bool
    ordinal: int
    is_target: bool

    def __post_init__(self) -> None:
        if not isinstance(self.track_id, str) or not self.track_id:
            raise TypeError("track_id must be a non-empty string")
        if not isinstance(self.name, str):
            raise TypeError("name must be a string")
        if self.kind != TrackKind.MEDIA.value:
            raise ValueError("kind must be 'media'")
        if not isinstance(self.locked, bool):
            raise TypeError("locked must be a bool")
        if isinstance(self.ordinal, bool) or not isinstance(self.ordinal, int):
            raise TypeError("ordinal must be an int")
        if not isinstance(self.is_target, bool):
            raise TypeError("is_target must be a bool")


@dataclass(frozen=True, slots=True)
class PatchBlockerView:
    """Immutable, localizable view of one structured target/patch blocker."""

    code: str
    component: str | None
    track_id: str | None
    message: str
    recovery: str

    def __post_init__(self) -> None:
        for name in ("code", "message", "recovery"):
            value = getattr(self, name)
            if not isinstance(value, str):
                raise TypeError(f"{name} must be a string")
        if self.component is not None and self.component not in ("video", "audio"):
            raise ValueError("component must be video, audio or None")
        if self.track_id is not None and not isinstance(self.track_id, str):
            raise TypeError("track_id must be a str or None")


@dataclass(frozen=True, slots=True)
class SourcePatchProjection:
    """Immutable projection of the per-tab source patch and track target state."""

    asset_id: str | None
    video_patch_enabled: bool
    video_target_track_id: str | None
    audio_patch_enabled: bool
    audio_target_track_id: str | None
    track_options: tuple[PatchTrackOption, ...]
    is_ready: bool
    blockers: tuple[PatchBlockerView, ...]
    effective_range: TimeRange | None
    expected_revision: int
    video_stream_id: str | None = None
    audio_stream_id: str | None = None
    video_stream_options: tuple[PatchStreamOption, ...] = ()
    audio_stream_options: tuple[PatchStreamOption, ...] = ()
    audio_selected_stream_ids: tuple[str, ...] = ()
    audio_viewed_stream_id: str | None = None

    def __post_init__(self) -> None:
        if self.asset_id is not None and not isinstance(self.asset_id, str):
            raise TypeError("asset_id must be a str or None")
        for name in ("video_patch_enabled", "audio_patch_enabled", "is_ready"):
            if not isinstance(getattr(self, name), bool):
                raise TypeError(f"{name} must be a bool")
        for name in (
            "video_target_track_id",
            "audio_target_track_id",
            "video_stream_id",
            "audio_stream_id",
            "audio_viewed_stream_id",
        ):
            value = getattr(self, name)
            if value is not None and not isinstance(value, str):
                raise TypeError(f"{name} must be a str or None")
        if not isinstance(self.audio_selected_stream_ids, tuple):
            raise TypeError("audio_selected_stream_ids must be a tuple")
        for stream_id in self.audio_selected_stream_ids:
            if not isinstance(stream_id, str) or not stream_id:
                raise TypeError(
                    "audio_selected_stream_ids must contain non-empty strings"
                )
        if len(set(self.audio_selected_stream_ids)) != len(
            self.audio_selected_stream_ids
        ):
            raise ValueError("audio_selected_stream_ids must not repeat a stream")
        if not isinstance(self.track_options, tuple):
            raise TypeError("track_options must be a tuple")
        if any(not isinstance(item, PatchTrackOption) for item in self.track_options):
            raise TypeError("track_options must contain PatchTrackOption values")
        if not isinstance(self.video_stream_options, tuple) or not isinstance(
            self.audio_stream_options, tuple
        ):
            raise TypeError("stream_options must be tuples")
        if any(
            not isinstance(item, PatchStreamOption)
            for item in self.video_stream_options + self.audio_stream_options
        ):
            raise TypeError("stream_options must contain PatchStreamOption values")
        if not isinstance(self.blockers, tuple):
            raise TypeError("blockers must be a tuple")
        if any(not isinstance(item, PatchBlockerView) for item in self.blockers):
            raise TypeError("blockers must contain PatchBlockerView values")
        if isinstance(self.expected_revision, bool) or not isinstance(
            self.expected_revision, int
        ):
            raise TypeError("expected_revision must be an int")
        if self.expected_revision < 0:
            raise ValueError("expected_revision must be non-negative")

    def target_track_for(self, component: str) -> str | None:
        if component == "video":
            return self.video_target_track_id
        if component == "audio":
            return self.audio_target_track_id
        raise ValueError("component must be video or audio")

    def stream_id_for(self, component: str) -> str | None:
        if component == "video":
            return self.video_stream_id
        if component == "audio":
            return self.audio_stream_id
        raise ValueError("component must be video or audio")

    def stream_options_for(self, component: str) -> tuple[PatchStreamOption, ...]:
        if component == "video":
            return self.video_stream_options
        if component == "audio":
            return self.audio_stream_options
        raise ValueError("component must be video or audio")

    def selected_stream_ids_for(self, component: str) -> tuple[str, ...]:
        """The ordered streams that participate in a placement (Q1-A).

        Video stays single; Audio is the ordered multi-selection projected in
        the Asset's stable candidate order, never in click order.
        """

        if component == "video":
            return () if self.video_stream_id is None else (self.video_stream_id,)
        if component == "audio":
            return self.audio_selected_stream_ids
        raise ValueError("component must be video or audio")

    def enabled_for(self, component: str) -> bool:
        if component == "video":
            return self.video_patch_enabled
        if component == "audio":
            return self.audio_patch_enabled
        raise ValueError("component must be video or audio")


class SourceMonitorAdapter(QObject):
    """Qt adapter projecting SourcePlaybackCoordinator and SourceRange into Qt signals.

    Enforces OPEN-005, OPEN-006, OPEN-031, OPEN-057, OPEN-058:
    - Projects coordinator state into an immutable SourceMonitorProjection.
    - Exposes playback, seek, scrub, frame-step, and range intent entry points.
    - All intents only mutate Source runtime state; never touches Project, history,
      dirty, or project revision.
    - Retains coordinator generation, device_epoch, and source_epoch; discards stale
      video decodes and cross-source late deliveries.
    - Blocks playback intent on offline, changed, unbound, unsupported, mismatch,
      or decode failure media.
    - Respects tab lifecycle: pauses and drops audio on tab switch away.
    - Does not read Sequence Program evaluation.
    - Operates purely at the decoder port boundary without PyAV coupling.
    """

    projection_changed = Signal(object)
    frame_ready = Signal(object)
    error_occurred = Signal(object)
    viewed_stream_changed = Signal(str)

    def __init__(
        self,
        *,
        coordinator: SourcePlaybackCoordinator | None = None,
        range_session: SourceRangeSession | None = None,
        target_patch_session: TargetPatchSession | None = None,
        media_status: str = SourceMediaStatus.MATCH,
        parent: QObject | None = None,
        pump_interval_ms: int = 15,
    ) -> None:
        super().__init__(parent)
        if coordinator is not None and not isinstance(
            coordinator, SourcePlaybackCoordinator
        ):
            raise TypeError("coordinator must be a SourcePlaybackCoordinator or None")
        if range_session is not None and not isinstance(
            range_session, SourceRangeSession
        ):
            raise TypeError("range_session must be a SourceRangeSession or None")
        if target_patch_session is not None and not isinstance(
            target_patch_session, TargetPatchSession
        ):
            raise TypeError(
                "target_patch_session must be a TargetPatchSession or None"
            )
        if not isinstance(pump_interval_ms, int) or pump_interval_ms <= 0:
            raise ValueError("pump_interval_ms must be a positive integer")

        self._coordinator = coordinator
        self._range_session = range_session
        self._target_patch_session = (
            target_patch_session
            if target_patch_session is not None
            else TargetPatchSession()
        )
        self._patch_context: tuple[
            SourceAvailability, tuple[TargetTrackView, ...]
        ] | None = None
        self._patch_revision = 0
        self._media_status = media_status
        self._source_epoch = 1
        self._current_range: SourceRange | None = None
        self._current_frame: Any | None = None
        self._status_hint: str | None = None
        self._color_warning: str | None = None
        self._asset_name: str | None = None
        self._is_closed = False

        self._timer = QTimer(self)
        self._timer.setInterval(pump_interval_ms)
        self._timer.timeout.connect(self.pump)

        if coordinator is not None:
            self._init_range_from_coordinator(coordinator)
        self._projection: SourceMonitorProjection = self._compute_projection()

    @property
    def coordinator(self) -> SourcePlaybackCoordinator | None:
        return self._coordinator

    @property
    def range_session(self) -> SourceRangeSession | None:
        return self._range_session

    @property
    def target_patch_session(self) -> TargetPatchSession:
        return self._target_patch_session

    @property
    def target_patch_projection(self) -> SourcePatchProjection | None:
        return self._compute_patch_projection()

    @property
    def projection(self) -> SourceMonitorProjection:
        return self._projection

    @property
    def media_status(self) -> str:
        return self._media_status

    @property
    def source_epoch(self) -> int:
        return self._source_epoch

    @property
    def is_closed(self) -> bool:
        return self._is_closed

    @property
    def current_frame(self) -> Any | None:
        return self._current_frame

    def _init_range_from_coordinator(
        self, coordinator: SourcePlaybackCoordinator
    ) -> None:
        nav = coordinator._navigator
        if self._range_session is not None:
            stored = self._range_session.get_range(
                coordinator.asset_id, coordinator.stream_id
            )
            if stored is not None:
                self._current_range = stored
                return
        self._current_range = SourceRange.unset(
            source_start=nav.source_start,
            source_end=nav.source_end,
            presentation_offset=nav.presentation_offset,
        )

    def load_source(
        self,
        coordinator: SourcePlaybackCoordinator,
        *,
        media_status: str = SourceMediaStatus.MATCH,
        source_range: SourceRange | None = None,
        asset_name: str | None = None,
    ) -> SourceMonitorProjection:
        """Load a new source coordinator and update the observable projection."""
        if self._is_closed:
            raise RuntimeError("Cannot load source into a closed SourceMonitorAdapter")
        if not isinstance(coordinator, SourcePlaybackCoordinator):
            raise TypeError("coordinator must be a SourcePlaybackCoordinator")
        if asset_name is not None and not isinstance(asset_name, str):
            raise TypeError("asset_name must be a str or None")

        if self._coordinator is not None and self._coordinator.state.is_playing:
            self._coordinator.pause()
        self._timer.stop()

        self._source_epoch += 1
        self._coordinator = coordinator
        self._media_status = media_status
        self._asset_name = asset_name
        self._current_frame = None
        self.frame_ready.emit(None)
        self._status_hint = None

        if source_range is not None:
            self._current_range = source_range
            if self._range_session is not None:
                self._range_session.set_range(
                    coordinator.asset_id, coordinator.stream_id, source_range
                )
        else:
            self._init_range_from_coordinator(coordinator)

        return self._publish_projection()

    def unload_source(self) -> SourceMonitorProjection:
        """Unload current source and transition to empty state."""
        if self._coordinator is not None and self._coordinator.state.is_playing:
            try:
                self._coordinator.pause()
            except Exception:
                pass
        self._timer.stop()

        self._source_epoch += 1
        self._coordinator = None
        self._media_status = SourceMediaStatus.EMPTY
        self._current_range = None
        self._current_frame = None
        self._asset_name = None
        self.frame_ready.emit(None)
        self._status_hint = None

        return self._publish_projection()

    def set_media_status(
        self,
        status: str,
        *,
        hint_detail: str | None = None,
    ) -> SourceMonitorProjection:
        """Update media observation status and republish projection."""
        if not isinstance(status, str):
            raise TypeError("status must be a str")
        if hint_detail is not None and not isinstance(hint_detail, str):
            raise TypeError("hint_detail must be a str")
        self._media_status = status

        if status in BLOCKED_MEDIA_STATUSES and self._coordinator is not None:
            if self._coordinator.state.is_playing:
                self.pause()
            hint = self._blocked_status_hint(status)
            if hint_detail:
                # The base hint stays translatable; the dynamic reason after
                # the colon is diagnostic content and is never translated.
                hint = f"{hint}: {hint_detail}"
            self._status_hint = hint
        elif self._status_hint and self._is_blocked_hint(self._status_hint):
            # Clear previous blocked hint upon recovery to match/unverified
            self._status_hint = None

        return self._publish_projection()

    def play(self) -> SourceMonitorProjection:
        """Request playback start on the active Source coordinator."""
        if self._is_closed or self._coordinator is None:
            return self._projection

        if self._media_status in BLOCKED_MEDIA_STATUSES:
            self._status_hint = self._blocked_status_hint(self._media_status)
            return self._publish_projection()

        self._status_hint = None
        self._coordinator.play()
        if self._coordinator.state.is_playing and not self._timer.isActive():
            self._timer.start()

        return self._publish_projection()

    def pause(self) -> SourceMonitorProjection:
        """Request playback pause on the active Source coordinator."""
        if self._is_closed or self._coordinator is None:
            return self._projection

        self._timer.stop()
        self._coordinator.pause()
        return self._publish_projection()

    def toggle(self) -> SourceMonitorProjection:
        """Toggle between play and pause on the active Source coordinator."""
        if self._is_closed or self._coordinator is None:
            return self._projection

        if not self._coordinator.state.is_playing and self._media_status in BLOCKED_MEDIA_STATUSES:
            self._status_hint = self._blocked_status_hint(self._media_status)
            return self._publish_projection()

        self._coordinator.toggle()
        if self._coordinator.state.is_playing:
            if not self._timer.isActive():
                self._timer.start()
        else:
            self._timer.stop()

        return self._publish_projection()

    def stop(self) -> SourceMonitorProjection:
        """Stop playback and return to the source start; strictly PAUSED."""
        if self._is_closed or self._coordinator is None:
            return self._projection

        self._timer.stop()
        self._coordinator.stop()
        return self._publish_projection()

    def seek(self, target: Time) -> SourceMonitorProjection:
        """Perform discrete seek to target presentation time; remains PAUSED per OPEN-005."""
        if self._is_closed or self._coordinator is None:
            return self._projection
        if not isinstance(target, Time):
            raise TypeError("target must be a Time instance")

        self._timer.stop()
        self._coordinator.seek(target)
        return self._publish_projection()

    def start_scrub(self) -> SourceMonitorProjection:
        """Enter continuous silent scrub mode; pauses playback per OPEN-005."""
        if self._is_closed or self._coordinator is None:
            return self._projection

        self._timer.stop()
        self._coordinator.start_scrub()
        return self._publish_projection()

    def update_scrub(self, target: Time) -> SourceMonitorProjection:
        """Update scrub position using latest-wins; increments generation."""
        if self._is_closed or self._coordinator is None:
            return self._projection
        if not isinstance(target, Time):
            raise TypeError("target must be a Time instance")

        self._coordinator.update_scrub(target)
        return self._publish_projection()

    def release_scrub(self) -> SourceMonitorProjection:
        """Release scrub mode; strictly remains PAUSED per OPEN-005."""
        if self._is_closed or self._coordinator is None:
            return self._projection

        self._coordinator.release_scrub()
        self._timer.stop()
        return self._publish_projection()

    def step_next(self) -> SourceMonitorProjection:
        """Step to next discrete video frame; rejects if audio-only."""
        if self._is_closed or self._coordinator is None:
            return self._projection

        nav = self._coordinator._navigator
        if nav.is_audio_only or not nav.can_step:
            self._status_hint = "Frame stepping unavailable for audio-only media"
            return self._publish_projection()

        self._timer.stop()
        self._coordinator.step_next()
        return self._publish_projection()

    def step_previous(self) -> SourceMonitorProjection:
        """Step to previous discrete video frame; rejects if audio-only."""
        if self._is_closed or self._coordinator is None:
            return self._projection

        nav = self._coordinator._navigator
        if nav.is_audio_only or not nav.can_step:
            self._status_hint = "Frame stepping unavailable for audio-only media"
            return self._publish_projection()

        self._timer.stop()
        self._coordinator.step_previous()
        return self._publish_projection()

    def mark_in(self) -> SourceMonitorProjection:
        """Set In mark at current presentation time; rejects invalid bounds per PM-REQ-044/045."""
        if self._is_closed or self._coordinator is None:
            return self._projection

        pos = self._coordinator.state.position
        if self._current_range is None:
            nav = self._coordinator._navigator
            self._current_range = SourceRange.unset(
                source_start=nav.source_start,
                source_end=nav.source_end,
                presentation_offset=nav.presentation_offset,
            )

        try:
            new_range = self._current_range.with_in_time(pos)
            self._current_range = new_range
            self._status_hint = None
            if self._range_session is not None:
                self._range_session.set_range(
                    self._coordinator.asset_id,
                    self._coordinator.stream_id,
                    new_range,
                )
        except ValueError:
            # Rejection preserves existing range per PM-REQ-044/045
            self._status_hint = "In point must be before out point"

        return self._publish_projection()

    def mark_out(self) -> SourceMonitorProjection:
        """Set Out mark at current presentation time; rejects invalid bounds per PM-REQ-044/045."""
        if self._is_closed or self._coordinator is None:
            return self._projection

        pos = self._coordinator.state.position
        if self._current_range is None:
            nav = self._coordinator._navigator
            self._current_range = SourceRange.unset(
                source_start=nav.source_start,
                source_end=nav.source_end,
                presentation_offset=nav.presentation_offset,
            )

        try:
            new_range = self._current_range.with_out_time(pos)
            self._current_range = new_range
            self._status_hint = None
            if self._range_session is not None:
                self._range_session.set_range(
                    self._coordinator.asset_id,
                    self._coordinator.stream_id,
                    new_range,
                )
        except ValueError:
            # Rejection preserves existing range per PM-REQ-044/045
            self._status_hint = "Out point must be after in point"

        return self._publish_projection()

    def clear_range(self) -> SourceMonitorProjection:
        """Clear In and Out range marks to unset state."""
        if self._is_closed or self._coordinator is None:
            return self._projection

        if self._current_range is not None:
            self._current_range = self._current_range.clear()
        if self._range_session is not None:
            self._range_session.clear_range(
                self._coordinator.asset_id, self._coordinator.stream_id
            )
        self._status_hint = None
        return self._publish_projection()

    def clear_in(self) -> SourceMonitorProjection:
        """Reset only the In mark to the source presentation start.

        The Out mark and the current Source position are untouched
        (PM-REQ-042/PM-REQ-046).
        """
        if self._is_closed or self._coordinator is None:
            return self._projection

        if self._current_range is not None and self._current_range.is_set:
            self._current_range = self._current_range.cleared_in()
            if self._range_session is not None:
                self._range_session.set_range(
                    self._coordinator.asset_id,
                    self._coordinator.stream_id,
                    self._current_range,
                )
        self._status_hint = None
        return self._publish_projection()

    def clear_out(self) -> SourceMonitorProjection:
        """Reset only the Out mark to the source presentation end.

        The In mark and the current Source position are untouched
        (PM-REQ-042/PM-REQ-046).
        """
        if self._is_closed or self._coordinator is None:
            return self._projection

        if self._current_range is not None and self._current_range.is_set:
            try:
                self._current_range = self._current_range.cleared_out()
            except ValueError:
                # No provable source end: the existing Out is kept rather than
                # inventing a boundary (PM-REQ-045).
                return self._publish_projection()
            if self._range_session is not None:
                self._range_session.set_range(
                    self._coordinator.asset_id,
                    self._coordinator.stream_id,
                    self._current_range,
                )
        self._status_hint = None
        return self._publish_projection()

    # ------------------------------------------------------------------
    # Source patch / track target session state (session-only, no Project change)
    # ------------------------------------------------------------------
    def set_target_patch_context(
        self,
        availability: SourceAvailability | None,
        tracks: tuple[TargetTrackView, ...] | list[TargetTrackView] | None = None,
    ) -> SourceMonitorProjection:
        """Push fresh source availability and Timeline track options.

        Recomputing the context bumps the session-scoped context revision so a
        later intent captured against an older context can be rejected as stale.
        """
        if availability is None:
            self._patch_context = None
        elif not isinstance(availability, SourceAvailability):
            raise TypeError("availability must be a SourceAvailability or None")
        else:
            if tracks is None:
                raise TypeError("tracks must be provided with availability")
            resolved_tracks = tuple(tracks)
            if any(not isinstance(item, TargetTrackView) for item in resolved_tracks):
                raise TypeError("tracks must contain TargetTrackView values")
            self._patch_context = (availability, resolved_tracks)
        self._patch_revision += 1
        return self._publish_projection()

    def apply_default_source_patches(self) -> SourceMonitorProjection:
        """Apply ``TE-REQ-021A`` defaults against the current patch context."""
        if self._patch_context is not None:
            availability, tracks = self._patch_context
            self._target_patch_session.apply_default_patches(
                availability, tracks=tracks
            )
        return self._publish_projection()

    def set_source_patch(
        self,
        component: str,
        enabled: bool,
        target_track_id: str | None = None,
        stream_id: str | None = None,
    ) -> SourceMonitorProjection:
        """Enable/disable one source component patch and map it to a target."""
        resolved = _patch_component(component)
        if not isinstance(enabled, bool):
            raise TypeError("enabled must be a bool")
        if self._patch_context is None or self._patch_context[0].asset_id is None:
            return self._publish_projection()
        availability, tracks = self._patch_context
        if enabled and target_track_id is None:
            target_track_id = self._target_patch_session.default_target_for(
                resolved, tracks
            )
        if enabled and stream_id is None:
            source = availability.component_for(resolved)
            if source is not None and not source.is_ambiguous:
                stream_id = source.resolved_stream_id
        self._target_patch_session.set_patch(
            availability.asset_id,
            resolved,
            enabled=enabled,
            target_track_id=target_track_id,
            stream_id=stream_id,
        )
        if stream_id is not None:
            availability = availability.with_selected_stream(resolved, stream_id)
            self._patch_context = (availability, tracks)
        return self._publish_projection()

    def set_patch_stream(
        self, component: str, stream_id: str | None
    ) -> SourceMonitorProjection:
        """Set the explicit source stream for a component patch."""
        resolved = _patch_component(component)
        if self._patch_context is None or self._patch_context[0].asset_id is None:
            return self._publish_projection()
        availability, tracks = self._patch_context
        self._target_patch_session.set_patch_stream(
            availability.asset_id,
            resolved,
            stream_id,
        )
        if resolved is PatchComponent.AUDIO and stream_id is not None:
            # Q1-A: the selector's current stream is the viewed/edited stream;
            # the ordered placement selection stays untouched.
            self._target_patch_session.set_viewed_audio_stream(
                availability.asset_id, stream_id
            )
        # Re-synchronize the availability context so range evaluations and views reflect
        # the newly selected stream immediately (TE-REQ-021A, TE-REQ-047).
        availability = availability.with_selected_stream(resolved, stream_id)
        self._patch_context = (availability, tracks)
        return self._publish_projection()

    def set_viewed_audio_stream(
        self, stream_id: str
    ) -> SourceMonitorProjection:
        """Change only the viewed/edited audio stream (Q1-A).

        Distinct from :meth:`set_audio_stream_selected` (placement selection) and
        from :meth:`set_patch_stream` (the legacy single-select patch stream):
        a view action never changes the default stream the placement selection
        depends on, and never changes the ordered selection.
        """

        if not isinstance(stream_id, str) or not stream_id:
            raise TypeError("stream_id must be a non-empty string")
        if self._patch_context is None or self._patch_context[0].asset_id is None:
            return self._publish_projection()
        availability, _ = self._patch_context
        self._target_patch_session.set_viewed_audio_stream(
            availability.asset_id, stream_id
        )
        result = self._publish_projection()
        # Let the runtime retarget the existing coordinator/range owner so the
        # viewed stream is the actual Source edit target (playback/positioning
        # and In/Out). The placement selection is untouched.
        self.viewed_stream_changed.emit(stream_id)
        return result

    def set_audio_stream_selected(
        self, stream_id: str, selected: bool
    ) -> SourceMonitorProjection:
        """Add/remove one audio stream in the Q1-A ordered placement selection.

        The selection lives in the single ``TargetPatchSession`` owner; this only
        forwards the user's check state. The viewed/edited stream is a separate
        state and is never touched here.
        """

        if not isinstance(selected, bool):
            raise TypeError("selected must be a bool")
        if not isinstance(stream_id, str) or not stream_id:
            raise TypeError("stream_id must be a non-empty string")
        if self._patch_context is None or self._patch_context[0].asset_id is None:
            return self._publish_projection()
        availability, _ = self._patch_context
        current = placement_audio_selection(
            self._target_patch_session, availability.asset_id, availability
        )
        updated = list(current.selected_stream_ids)
        if selected:
            if stream_id not in updated:
                updated.append(stream_id)
        elif stream_id in updated:
            updated.remove(stream_id)
        self._target_patch_session.set_audio_selection(
            availability.asset_id, updated
        )
        return self._publish_projection()

    def set_patch_target(
        self, component: str, target_track_id: str | None
    ) -> SourceMonitorProjection:
        """Map an already-enabled component patch to a specific target track."""
        resolved = _patch_component(component)
        if self._patch_context is None or self._patch_context[0].asset_id is None:
            return self._publish_projection()
        availability, _ = self._patch_context
        self._target_patch_session.set_patch_target(
            availability.asset_id,
            resolved,
            target_track_id=target_track_id,
        )
        return self._publish_projection()

    def toggle_track_target(self, kind: str, track_id: str) -> SourceMonitorProjection:
        """Toggle one Timeline track in/out of the per-tab target set."""
        resolved_kind = _track_kind(kind)
        self._target_patch_session.toggle_track_target(resolved_kind, track_id)
        return self._publish_projection()

    def clear_target_patches(self) -> SourceMonitorProjection:
        """Clear all session target/patch state for this tab."""
        self._target_patch_session.clear_all()
        self._patch_context = None
        self._patch_revision += 1
        return self._publish_projection()

    def _compute_patch_projection(self) -> SourcePatchProjection | None:
        if self._patch_context is None:
            return None
        availability, tracks = self._patch_context
        # Keep explicit source range synchronized with Source Monitor range marks
        active_source_range = (
            self._current_range.time_range
            if (self._current_range is not None and self._current_range.is_set)
            else None
        )
        if availability.source_range != active_source_range:
            availability = availability.with_source_range(active_source_range)
            self._patch_context = (availability, tracks)

        # Q1-A: the ordered placement selection is the authority for the audio
        # component's resolved stream. Reflect its first (stable-order) stream
        # into the evaluation context so ambiguity is resolved by the user's
        # explicit choice, not only by the legacy scalar patch stream.
        audio_selected_stream_ids, audio_viewed_stream_id = (
            _projected_audio_selection(self._target_patch_session, availability)
        )
        if audio_selected_stream_ids:
            audio_component = availability.component_for(PatchComponent.AUDIO)
            if (
                audio_component is not None
                and audio_component.selected_stream_id
                != audio_selected_stream_ids[0]
            ):
                availability = availability.with_selected_stream(
                    PatchComponent.AUDIO, audio_selected_stream_ids[0]
                )
                self._patch_context = (availability, tracks)

        evaluation = self._target_patch_session.evaluate(
            availability,
            tracks=tracks,
            project_revision=self._patch_revision,
            expected_revision=self._patch_revision,
        )
        return _patch_projection_from_evaluation(
            evaluation,
            availability=availability,
            tracks=tracks,
            targets=self._target_patch_session.targets,
            audio_selected_stream_ids=audio_selected_stream_ids,
            audio_viewed_stream_id=audio_viewed_stream_id,
        )

    def pump(self) -> SourceMonitorProjection:
        """Advance playback time by one clock tick."""
        if self._is_closed or self._coordinator is None:
            self._timer.stop()
            return self._projection

        state = self._coordinator.pump()
        if not state.is_playing:
            self._timer.stop()

        return self._publish_projection()

    def retry(self) -> SourceMonitorProjection:
        """Retry playback after an error."""
        if self._is_closed or self._coordinator is None:
            return self._projection

        self._coordinator.retry()
        return self._publish_projection()

    def handle_tab_switch_away(self) -> SourceMonitorProjection:
        """Handle user switching to another tab: pauses immediately and stops audio."""
        if self._is_closed or self._coordinator is None:
            return self._projection

        self._timer.stop()
        self._coordinator.handle_tab_switch_away()
        return self._publish_projection()

    def handle_tab_switch_back(self) -> SourceMonitorProjection:
        """Handle returning to this tab: remains strictly PAUSED per PM-REQ-085."""
        if self._is_closed or self._coordinator is None:
            return self._projection

        return self._publish_projection()

    def invalidate_media(self) -> SourceMonitorProjection:
        """Invalidate coordinator buffer and current frame after media change."""
        if self._is_closed or self._coordinator is None:
            return self._projection

        self._timer.stop()
        self._coordinator.invalidate_media()
        self._current_frame = None
        self.frame_ready.emit(None)
        return self._publish_projection()

    def close(self) -> SourceMonitorProjection:
        """Close adapter and teardown coordinator and timer."""
        if self._is_closed:
            return self._projection

        self._timer.stop()
        self._is_closed = True
        if self._coordinator is not None:
            try:
                self._coordinator.close()
            except Exception:
                pass
        self._current_frame = None
        self.frame_ready.emit(None)
        return self._publish_projection()

    def accept_video_frame(
        self,
        generation: int,
        frame: Any,
        *,
        asset_id: str,
        stream_id: str,
        source_epoch: int,
    ) -> bool:
        """Accept a decoded video frame from the video decoder port.

        Enforces stale delivery rejection and strict cross-source isolation:
        - generation, asset_id, stream_id, and source_epoch are all MANDATORY.
        - If any identifier is omitted, empty, or mismatched, delivery is dropped.
        - If generation != coordinator.generation, the delivery is stale and dropped.
        - If closed or empty, the delivery is dropped.
        - Returns True if accepted, False if discarded.
        """
        if self._is_closed or self._coordinator is None:
            return False

        if not isinstance(asset_id, str) or not asset_id:
            return False
        if not isinstance(stream_id, str) or not stream_id:
            return False
        if not isinstance(source_epoch, int):
            return False

        if asset_id != self._coordinator.asset_id:
            return False

        if stream_id != self._coordinator.stream_id:
            return False

        if source_epoch != self._source_epoch:
            return False

        if self._coordinator.is_stale_generation(generation):
            return False

        self._current_frame = frame
        self.frame_ready.emit(frame)
        return True

    @staticmethod
    def _blocked_status_hint(status: str) -> str:
        hints = {
            SourceMediaStatus.OFFLINE: "Playback blocked for offline media",
            SourceMediaStatus.CHANGED: "Playback blocked for changed media",
            SourceMediaStatus.UNBOUND: "Playback blocked for unbound stream",
            SourceMediaStatus.UNSUPPORTED: "Playback blocked for unsupported media",
            SourceMediaStatus.BINDING_MISMATCH: "Playback blocked for binding mismatch",
            SourceMediaStatus.DECODE_FAILURE: "Playback blocked for decode failure",
            SourceMediaStatus.EMPTY: "Playback blocked: no media loaded",
        }
        return hints.get(status, "Playback blocked for current media status")

    @staticmethod
    def _is_blocked_hint(hint: str) -> bool:
        return hint.startswith("Playback blocked")

    def _compute_projection(self) -> SourceMonitorProjection:
        if self._coordinator is None:
            return SourceMonitorProjection(
                is_empty=True,
                asset_id=None,
                stream_id=None,
                media_status=SourceMediaStatus.EMPTY,
                media_status_text=self._format_status_text(SourceMediaStatus.EMPTY),
                position=Time.zero(),
                duration=Time.zero(),
                source_start=Time.zero(),
                is_playing=False,
                is_scrubbing=False,
                is_source_end=False,
                can_step=False,
                is_audio_only=False,
                source_range=None,
                status_hint=self._status_hint,
                diagnostics=(),
                color_warning=self._color_warning,
                asset_name=None,
                transport_failure=None,
            )

        c_state = self._coordinator.state
        nav = self._coordinator._navigator
        status_text = self._format_status_text(self._media_status)

        return SourceMonitorProjection(
            is_empty=False,
            asset_id=self._coordinator.asset_id,
            stream_id=self._coordinator.stream_id,
            media_status=self._media_status,
            media_status_text=status_text,
            position=c_state.position,
            duration=nav.duration,
            source_start=nav.source_start,
            is_playing=c_state.is_playing,
            is_scrubbing=c_state.is_scrubbing,
            is_source_end=c_state.is_source_end,
            can_step=nav.can_step,
            is_audio_only=nav.is_audio_only,
            source_range=self._current_range,
            status_hint=self._status_hint,
            diagnostics=c_state.diagnostics,
            target_patch=self._compute_patch_projection(),
            color_warning=self._color_warning,
            asset_name=self._asset_name,
            transport_failure=self._transport_failure(c_state),
        )

    @staticmethod
    def _transport_failure(
        state: SourcePlaybackState,
    ) -> SourceTransportFailure | None:
        error = state.error
        if error is None:
            return None
        return SourceTransportFailure(error.kind.value, error.code)

    def set_asset_name(self, name: str | None) -> None:
        """Publish the presented media name for the loaded source."""

        if name is not None and not isinstance(name, str):
            raise TypeError("name must be a str or None")
        if self._asset_name == name:
            return
        self._asset_name = name
        self._publish_projection()

    def set_color_warning(self, code: str | None) -> None:
        """Publish the persistent restricted-source color warning code.

        The Source Monitor is never a reliable Program color output. The code is
        `None` for no media/audio-only, otherwise a stable readiness code the
        panel localizes. It never changes playback admission.
        """

        if code is not None and (not isinstance(code, str) or not code):
            raise TypeError("color warning must be a non-empty str or None")
        if self._color_warning == code:
            return
        self._color_warning = code
        self._publish_projection()

    def _publish_projection(self) -> SourceMonitorProjection:
        self._projection = self._compute_projection()
        self.projection_changed.emit(self._projection)
        return self._projection

    @staticmethod
    def _format_status_text(status: str) -> str:
        labels = {
            SourceMediaStatus.MATCH: "Match",
            SourceMediaStatus.UNVERIFIED: "Unverified",
            SourceMediaStatus.OFFLINE: "Offline",
            SourceMediaStatus.CHANGED: "Changed",
            SourceMediaStatus.UNBOUND: "Unbound",
            SourceMediaStatus.UNSUPPORTED: "Unsupported",
            SourceMediaStatus.BINDING_MISMATCH: "Binding Mismatch",
            SourceMediaStatus.DECODE_FAILURE: "Decode Failure",
            SourceMediaStatus.EMPTY: "No Media",
        }
        return labels.get(status, status.replace("_", " ").title())


def _patch_component(component: str) -> PatchComponent:
    if component == "video":
        return PatchComponent.VIDEO
    if component == "audio":
        return PatchComponent.AUDIO
    raise ValueError("component must be 'video' or 'audio'")


def _track_kind(kind: str) -> TrackKind:
    if kind == TrackKind.MEDIA.value:
        return TrackKind.MEDIA
    raise ValueError("kind must be 'media'")


def _projected_audio_selection(
    session: TargetPatchSession,
    availability: SourceAvailability,
) -> tuple[tuple[str, ...], str | None]:
    """Project the Q1-A audio selection in stable candidate order (Q1-A).

    Read-only: the session owns the state. Projection only filters, so the
    control can render the selection; placement still validates the whole
    request through ``validate_audio_request``.
    """

    selection = placement_audio_selection(
        session, availability.asset_id, availability
    )
    if not selection.audio_patch_enabled:
        return (), selection.viewed_stream_id
    component = availability.component_for(PatchComponent.AUDIO)
    candidates = component.stream_ids if component is not None else ()
    selected = set(selection.selected_stream_ids)
    return (
        tuple(stream_id for stream_id in candidates if stream_id in selected),
        selection.viewed_stream_id,
    )


def _patch_projection_from_evaluation(
    evaluation: TargetPatchEvaluation,
    *,
    availability: SourceAvailability,
    tracks: tuple[TargetTrackView, ...],
    targets: TrackTargetState,
    audio_selected_stream_ids: tuple[str, ...] = (),
    audio_viewed_stream_id: str | None = None,
) -> SourcePatchProjection:
    # Only a MEDIA Track can host a source video/audio patch; a Caption or
    # Graphics Track has no source component to route, so it is never offered
    # as a patch target (``TargetTrackState`` is MEDIA-scoped for the same
    # reason).
    options = tuple(
        PatchTrackOption(
            track_id=item.track_id,
            name=item.name or item.track_id,
            kind=item.kind.value,
            locked=item.locked,
            ordinal=item.ordinal,
            is_target=targets.is_target(item.track_id),
        )
        for item in tracks
        if item.kind is TrackKind.MEDIA
    )
    video_patch = next(
        (item for item in evaluation.patches if item.component is PatchComponent.VIDEO),
        None,
    )
    audio_patch = next(
        (item for item in evaluation.patches if item.component is PatchComponent.AUDIO),
        None,
    )
    video_comp = availability.component_for(PatchComponent.VIDEO)
    audio_comp = availability.component_for(PatchComponent.AUDIO)
    video_stream_options = tuple(
        PatchStreamOption(stream_id=sid, name=sid, kind="video")
        for sid in (video_comp.stream_ids if video_comp else ())
    )
    audio_stream_options = tuple(
        PatchStreamOption(stream_id=sid, name=sid, kind="audio")
        for sid in (audio_comp.stream_ids if audio_comp else ())
    )
    video_stream_id = (
        video_patch.stream_id
        if video_patch is not None and video_patch.stream_id is not None
        else (video_comp.resolved_stream_id if video_comp else None)
    )
    audio_stream_id = (
        audio_patch.stream_id
        if audio_patch is not None and audio_patch.stream_id is not None
        else (audio_comp.resolved_stream_id if audio_comp else None)
    )
    blockers = tuple(_patch_blocker_view(item) for item in evaluation.blockers)
    return SourcePatchProjection(
        asset_id=evaluation.asset_id,
        video_patch_enabled=video_patch.enabled if video_patch is not None else False,
        video_target_track_id=(
            video_patch.target_track_id if video_patch is not None else None
        ),
        audio_patch_enabled=audio_patch.enabled if audio_patch is not None else False,
        audio_target_track_id=(
            audio_patch.target_track_id if audio_patch is not None else None
        ),
        track_options=options,
        is_ready=evaluation.is_ready,
        blockers=blockers,
        effective_range=evaluation.effective_range,
        expected_revision=evaluation.expected_revision,
        video_stream_id=video_stream_id,
        audio_stream_id=audio_stream_id,
        video_stream_options=video_stream_options,
        audio_stream_options=audio_stream_options,
        audio_selected_stream_ids=audio_selected_stream_ids,
        audio_viewed_stream_id=audio_viewed_stream_id,
    )


def _patch_blocker_view(blocker: TargetPatchBlocker) -> PatchBlockerView:
    return PatchBlockerView(
        code=blocker.code.value,
        component=(
            None if blocker.component is None else blocker.component.value
        ),
        track_id=blocker.track_id,
        message=blocker.message,
        recovery=blocker.recovery,
    )
