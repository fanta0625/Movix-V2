"""Per-tab source patch and Timeline track target session state.

Owner: ``movix.app`` per-tab Workspace session state. It owns the current tab's
track target set and source patch mapping and their structured blockers. It does
not own Project truth, media observation truth, editing history, dirty, or the
Project revision: every mutation here is session-only and never enters Project
JSON, history, dirty, or revision.

Product direct anchors:
- ``TE-REQ-016``: each class may have multiple simultaneous track targets; every
  enabled source video/audio component owns a visible source patch.
- ``TE-REQ-019``: target, patch, lock, sync lock, visible, mute and solo keep
  distinct names and feedback.
- ``TE-REQ-021A``: exactly one usable video/audio component pair with a unique
  common presentation range defaults both patches on and maps them to a current
  compatible target; multi-stream or no-common-range media never guesses.
- ``TE-REQ-046`` - ``TE-REQ-055``: placement consumes explicit patches and target
  tracks and blocks with recoverable, structured feedback.

Final production consumer: ``movix.ui.qt`` Source Monitor patch controls and the
Timeline track head target projection, plus the future Append/Insert/Overwrite
placement transactions.
Next wiring gate: Append/Insert/Overwrite transactions consuming
``TargetPatchSession.evaluate``.
Deletion condition: only deleted or replaced if the source patch / track target
owner is superseded by an accepted ADR/Contract.

Q1-A (``OPEN-087``): this session is also the **single owner** of the per-tab
ordered audio multi-selection. ``audio_selected_stream_ids`` is the ordered set
that participates in a placement and ``viewed_audio_stream_id`` is the stream
whose In/Out the Source Monitor edits; the two are independent and switching the
viewed stream never drops the selection. The AUDIO ``SourcePatch.stream_id``
scalar stays for the existing single-stream payloads; ``movix.app``'s
``composite_placement`` reads the multi-selection through
``placement_audio_selection`` and validates the whole request at placement time.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING, Iterable
from uuid import uuid4

from movix.core import (
    Asset,
    AudioStream,
    CoreError,
    FrameRate,
    Project,
    Time,
    TimeRange,
    Timeline,
    TrackKind,
    VideoStream,
)

from ._frame_time import align_window_to_edit_rate, floor_time_to_frame

if TYPE_CHECKING:
    from .placement import PlacementRequest


def _opaque_id(value: object, name: str) -> str:
    if not isinstance(value, str) or not value:
        raise TypeError(f"{name} must be a non-empty string")
    return value


def _track_ids(values: Iterable[str], name: str) -> tuple[str, ...]:
    result = tuple(values)
    for track_id in result:
        _opaque_id(track_id, f"{name} item")
    if len(set(result)) != len(result):
        raise ValueError(f"{name} must not contain duplicates")
    return result


class PatchComponent(str, Enum):
    """The source video/audio component a patch maps to a target track."""

    VIDEO = "video"
    AUDIO = "audio"


def _track_accepts(track: TargetTrackView) -> bool:
    """Whether a target Track can host a source component.

    The only non-Subtitle Track kind is ``MEDIA``; a ``SUBTITLE`` Track never
    hosts a video or audio patch.
    """

    return track.kind is TrackKind.MEDIA


@dataclass(frozen=True, slots=True)
class TrackTargetState:
    """Immutable set of Timeline-local command target Media Track IDs."""

    media_track_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _track_ids(self.media_track_ids, "media_track_ids")

    def track_ids_for(self, kind: TrackKind) -> tuple[str, ...]:
        if not isinstance(kind, TrackKind):
            raise TypeError("kind must be a TrackKind")
        if kind is TrackKind.MEDIA:
            return self.media_track_ids
        raise ValueError("track target kind must be MEDIA")

    def is_target(self, track_id: str) -> bool:
        _opaque_id(track_id, "track_id")
        return track_id in self.media_track_ids

    def is_empty(self) -> bool:
        return not self.media_track_ids

    def with_toggled(self, kind: TrackKind, track_id: str) -> "TrackTargetState":
        _opaque_id(track_id, "track_id")
        current = list(self.track_ids_for(kind))
        if track_id in current:
            current.remove(track_id)
        else:
            current.append(track_id)
        return self.with_track_ids(kind, current)

    def with_track_ids(
        self, kind: TrackKind, track_ids: Iterable[str]
    ) -> "TrackTargetState":
        resolved = _track_ids(track_ids, "track_ids")
        if kind is TrackKind.MEDIA:
            return TrackTargetState(media_track_ids=resolved)
        raise ValueError("track target kind must be MEDIA")

    def with_cleared(self, kind: TrackKind | None = None) -> "TrackTargetState":
        if kind is None or kind is TrackKind.MEDIA:
            return TrackTargetState()
        raise ValueError("track target kind must be MEDIA")


@dataclass(frozen=True, slots=True)
class SourcePatch:
    """Immutable mapping of one source component onto an explicit target track."""

    asset_id: str
    component: PatchComponent
    enabled: bool
    target_track_id: str | None = None
    stream_id: str | None = None

    def __post_init__(self) -> None:
        _opaque_id(self.asset_id, "asset_id")
        if not isinstance(self.component, PatchComponent):
            raise TypeError("component must be a PatchComponent")
        if not isinstance(self.enabled, bool):
            raise TypeError("enabled must be a bool")
        if self.target_track_id is not None:
            _opaque_id(self.target_track_id, "target_track_id")
        if self.stream_id is not None:
            _opaque_id(self.stream_id, "stream_id")

    @property
    def is_complete(self) -> bool:
        """True when the patch is enabled and mapped to an explicit target."""
        return self.enabled and self.target_track_id is not None


@dataclass(frozen=True, slots=True)
class TargetTrackView:
    """Immutable Timeline-local view of one selectable target track."""

    track_id: str
    kind: TrackKind
    ordinal: int
    locked: bool
    name: str = ""
    is_main: bool = False

    def __post_init__(self) -> None:
        _opaque_id(self.track_id, "track_id")
        if not isinstance(self.kind, TrackKind):
            raise TypeError("kind must be a TrackKind")
        if isinstance(self.ordinal, bool) or not isinstance(self.ordinal, int):
            raise TypeError("ordinal must be an int")
        if self.ordinal < 0:
            raise ValueError("ordinal must be non-negative")
        if not isinstance(self.locked, bool):
            raise TypeError("locked must be a bool")
        if not isinstance(self.name, str):
            raise TypeError("name must be a string")
        if not isinstance(self.is_main, bool):
            raise TypeError("is_main must be a bool")


def target_track_views(project: Project) -> tuple[TargetTrackView, ...]:
    """Project the live Timeline into immutable target Track views.

    Every Track is projected once; the main-Media-Track identity is carried so
    the track head can mark it without re-reading the Sequence. Qt and the
    placement ghost consume this projection instead of scanning Clips.
    """

    if not isinstance(project, Project):
        raise TypeError("project must be a Project")
    timeline = project.timeline
    main_track_id = project.sequence.main_media_track_id
    views = []
    for ordinal, track in enumerate(timeline.tracks):
        views.append(
            TargetTrackView(
                track_id=track.id,
                kind=track.kind,
                ordinal=ordinal,
                locked=track.locked,
                name=track.name,
                is_main=(track.id == main_track_id),
            )
        )
    return tuple(views)


@dataclass(frozen=True, slots=True)
class SourceComponent:
    """Immutable availability of one source component for patching."""

    component: PatchComponent
    stream_ids: tuple[str, ...]
    selected_stream_id: str | None
    ready: bool

    def __post_init__(self) -> None:
        if not isinstance(self.component, PatchComponent):
            raise TypeError("component must be a PatchComponent")
        _track_ids(self.stream_ids, "stream_ids")
        if self.selected_stream_id is not None:
            _opaque_id(self.selected_stream_id, "selected_stream_id")
            if self.selected_stream_id not in self.stream_ids:
                raise ValueError("selected_stream_id must be one of stream_ids")
        if not isinstance(self.ready, bool):
            raise TypeError("ready must be a bool")

    @property
    def is_ambiguous(self) -> bool:
        """True when several candidate streams exist without an explicit pick."""
        return self.selected_stream_id is None and len(self.stream_ids) > 1

    @property
    def resolved_stream_id(self) -> str | None:
        """The single explicit or unambiguous stream for this component."""
        if self.selected_stream_id is not None:
            return self.selected_stream_id
        if len(self.stream_ids) == 1:
            return self.stream_ids[0]
        return None

    @property
    def is_available(self) -> bool:
        return self.resolved_stream_id is not None and not self.is_ambiguous


@dataclass(frozen=True, slots=True)
class SourceAvailability:
    """Immutable source-side view consumed by target/patch evaluation.

    ``common_range`` is the unique common presentation range across the usable
    components, or ``None`` when no single common range exists. ``source_range``
    is an explicit Source Monitor range that strictly overrides it per
    ``TE-REQ-047``. ``stream_ranges`` supplies the presentation range for every
    known source stream so target/patch evaluation can re-evaluate range validity
    dynamically across stream changes and patch toggles.

    ``edit_rate`` is the owning Project's ProgramSettings edit rate. It is the
    only project-side fact this view carries: the *derived* common range is
    resolved onto that grid when a video component participates
    (:func:`movix.app.placement.resolved_placement_window`), because a video
    Element's program boundaries must land on the grid (``Sequence / Program
    Model §15.5``). ``None`` means the caller did not bind a Project rate, so the
    exact source range is used unchanged. An explicit ``source_range`` is the
    user's exact intent and is never re-quantized.
    """

    asset_id: str
    components: tuple[SourceComponent, ...]
    common_range: TimeRange | None = None
    source_range: TimeRange | None = None
    stream_ranges: tuple[tuple[str, TimeRange], ...] = ()
    edit_rate: FrameRate | None = None

    def __post_init__(self) -> None:
        _opaque_id(self.asset_id, "asset_id")
        if not isinstance(self.components, tuple):
            raise TypeError("components must be a tuple")
        if any(not isinstance(item, SourceComponent) for item in self.components):
            raise TypeError("components must contain SourceComponent values")
        component_kinds = tuple(item.component for item in self.components)
        if len(set(component_kinds)) != len(component_kinds):
            raise ValueError("components must not repeat the same component kind")
        for name in ("common_range", "source_range"):
            value = getattr(self, name)
            if value is not None and not isinstance(value, TimeRange):
                raise TypeError(f"{name} must be a TimeRange or None")
        if not isinstance(self.stream_ranges, tuple):
            raise TypeError("stream_ranges must be a tuple")
        for item in self.stream_ranges:
            if not isinstance(item, tuple) or len(item) != 2:
                raise TypeError(
                    "stream_ranges items must be (stream_id, TimeRange) pairs"
                )
            _opaque_id(item[0], "stream_ranges stream_id")
            if not isinstance(item[1], TimeRange):
                raise TypeError("stream_ranges range must be a TimeRange")
        if self.edit_rate is not None and not isinstance(self.edit_rate, FrameRate):
            raise TypeError("edit_rate must be a FrameRate or None")

    def component_for(self, component: PatchComponent) -> SourceComponent | None:
        for item in self.components:
            if item.component is component:
                return item
        return None

    def stream_range_for(self, stream_id: str) -> TimeRange | None:
        """Return presentation range for a specific stream if known."""
        for sid, tr in self.stream_ranges:
            if sid == stream_id:
                return tr
        return None

    @property
    def effective_range(self) -> TimeRange | None:
        """Explicit Source Monitor range, otherwise the unique common range."""
        return self.source_range if self.source_range is not None else self.common_range

    def with_source_range(
        self, source_range: TimeRange | None
    ) -> SourceAvailability:
        """Return a copy with an updated explicit Source Monitor range."""
        return SourceAvailability(
            asset_id=self.asset_id,
            components=self.components,
            common_range=self.common_range,
            source_range=source_range,
            stream_ranges=self.stream_ranges,
            edit_rate=self.edit_rate,
        )

    def with_common_range(
        self, common_range: TimeRange | None
    ) -> SourceAvailability:
        """Return a copy with an updated common presentation range."""
        return SourceAvailability(
            asset_id=self.asset_id,
            components=self.components,
            common_range=common_range,
            source_range=self.source_range,
            stream_ranges=self.stream_ranges,
            edit_rate=self.edit_rate,
        )

    def with_selected_stream(
        self, component: PatchComponent, stream_id: str | None
    ) -> SourceAvailability:
        """Return a copy with one component's selected_stream_id updated."""
        updated: list[SourceComponent] = []
        for comp in self.components:
            if comp.component is component:
                updated.append(
                    SourceComponent(
                        component=comp.component,
                        stream_ids=comp.stream_ids,
                        selected_stream_id=stream_id,
                        ready=comp.ready,
                    )
                )
            else:
                updated.append(comp)
        return SourceAvailability(
            asset_id=self.asset_id,
            components=tuple(updated),
            common_range=self.common_range,
            source_range=self.source_range,
            stream_ranges=self.stream_ranges,
            edit_rate=self.edit_rate,
        )


class TargetPatchBlockerCode(str, Enum):
    """Structured, recoverable target/patch blockers (``TE-SC-002``, ``TE-SC-022``)."""

    STALE_REVISION = "stale_revision"
    SOURCE_NOT_READY = "source_not_ready"
    COMPONENT_UNAVAILABLE = "component_unavailable"
    STREAM_AMBIGUOUS = "stream_ambiguous"
    SOURCE_RANGE_UNAVAILABLE = "source_range_unavailable"
    PATCH_DISABLED = "patch_disabled"
    PATCH_TARGET_MISSING = "patch_target_missing"
    NO_COMPATIBLE_TARGET = "no_compatible_target"
    TARGET_NOT_FOUND = "target_not_found"
    TARGET_LOCKED = "target_locked"
    TARGET_COLLISION = "target_collision"
    DROP_TARGET_INCOMPATIBLE = "drop_target_incompatible"


_BLOCKER_MESSAGES: dict[TargetPatchBlockerCode, tuple[str, str]] = {
    TargetPatchBlockerCode.STALE_REVISION: (
        "The project changed since this target/patch action started",
        "Re-read the current project and try again",
    ),
    TargetPatchBlockerCode.SOURCE_NOT_READY: (
        "The source component is not ready for placement",
        "Resolve the media observation or relink the asset first",
    ),
    TargetPatchBlockerCode.COMPONENT_UNAVAILABLE: (
        "The source has no confirmed component of this kind",
        "Confirm or reselect the asset streams first",
    ),
    TargetPatchBlockerCode.STREAM_AMBIGUOUS: (
        "Several source streams match this component",
        "Choose the stream explicitly in the Source Monitor",
    ),
    TargetPatchBlockerCode.SOURCE_RANGE_UNAVAILABLE: (
        "No unique common source range for the patched components",
        "Set an explicit range in the Source Monitor first",
    ),
    TargetPatchBlockerCode.PATCH_DISABLED: (
        "No source component is patched for placement",
        "Enable the video or audio source patch",
    ),
    TargetPatchBlockerCode.PATCH_TARGET_MISSING: (
        "The enabled patch has no target track",
        "Choose a compatible target track for the patch",
    ),
    TargetPatchBlockerCode.NO_COMPATIBLE_TARGET: (
        "There is no compatible target track",
        "Create or select a compatible video/audio track",
    ),
    TargetPatchBlockerCode.TARGET_NOT_FOUND: (
        "The patched target track no longer exists",
        "Choose an existing compatible target track",
    ),
    TargetPatchBlockerCode.TARGET_LOCKED: (
        "The patched target track is locked",
        "Unlock the target track or choose another target",
    ),
    TargetPatchBlockerCode.TARGET_COLLISION: (
        "The placement would overlap existing content",
        "Drop the asset on a blank part of the track",
    ),
    TargetPatchBlockerCode.DROP_TARGET_INCOMPATIBLE: (
        "The dropped asset has no component for this track type",
        "Drop the asset on a compatible video or audio track",
    ),
}


@dataclass(frozen=True, slots=True)
class TargetPatchBlocker:
    """One structured, recoverable target/patch blocker."""

    code: TargetPatchBlockerCode
    component: PatchComponent | None = None
    track_id: str | None = None
    message: str = ""
    recovery: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.code, TargetPatchBlockerCode):
            raise TypeError("code must be a TargetPatchBlockerCode")
        if self.component is not None and not isinstance(
            self.component, PatchComponent
        ):
            raise TypeError("component must be a PatchComponent or None")
        if self.track_id is not None:
            _opaque_id(self.track_id, "track_id")

    @classmethod
    def build(
        cls,
        code: TargetPatchBlockerCode,
        *,
        component: PatchComponent | None = None,
        track_id: str | None = None,
    ) -> TargetPatchBlocker:
        message, recovery = _BLOCKER_MESSAGES[code]
        return cls(
            code=code,
            component=component,
            track_id=track_id,
            message=message,
            recovery=recovery,
        )


@dataclass(frozen=True, slots=True)
class TargetPatchEvaluation:
    """Immutable result of evaluating the session against fresh inputs."""

    asset_id: str
    project_revision: int
    expected_revision: int
    targets: TrackTargetState
    patches: tuple[SourcePatch, ...]
    blockers: tuple[TargetPatchBlocker, ...]
    effective_range: TimeRange | None
    is_ready: bool

    def __post_init__(self) -> None:
        _opaque_id(self.asset_id, "asset_id")
        for name in ("project_revision", "expected_revision"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int):
                raise TypeError(f"{name} must be an int")
            if value < 0:
                raise ValueError(f"{name} must be non-negative")
        if not isinstance(self.blockers, tuple):
            raise TypeError("blockers must be a tuple")
        if not isinstance(self.is_ready, bool):
            raise TypeError("is_ready must be a bool")

    def blockers_for(self, component: PatchComponent) -> tuple[TargetPatchBlocker, ...]:
        return tuple(item for item in self.blockers if item.component is component)

    def has_blocker(self, code: TargetPatchBlockerCode) -> bool:
        return any(item.code is code for item in self.blockers)


class TargetPatchSession:
    """Mutable per-tab session state for track targets and source patches.

    The session is created once per Workspace tab and lives for that tab only.
    Switching tabs preserves each tab's own session state; closing or reopening a
    tab discards it because a fresh session is created. The session never mutates
    Project, history, dirty, or the Project revision.
    """

    def __init__(self) -> None:
        self._targets = TrackTargetState()
        self._patches: dict[tuple[str, PatchComponent], SourcePatch] = {}
        # A patch target the user declared through the patch UI (as opposed to
        # one the session resolved by default). The new-Track companion rule
        # reuses only declared targets (``TE-REQ-118``).
        self._explicit_targets: set[tuple[str, PatchComponent]] = set()
        # Q1-A ordered audio multi-selection, kept separate from the AUDIO
        # ``SourcePatch.stream_id`` scalar that the existing placement payloads
        # still consume. ``_audio_selections`` is present only when the user set
        # the selection explicitly; its absence means "default single stream".
        self._audio_selections: dict[str, tuple[str, ...]] = {}
        self._viewed_audio_streams: dict[str, str | None] = {}
        self._revision = 0

    @property
    def revision(self) -> int:
        """Monotonic session revision; bumps only on an actual change."""
        return self._revision

    @property
    def targets(self) -> TrackTargetState:
        return self._targets

    def __bool__(self) -> bool:  # pragma: no cover - avoids accidental truthiness
        return True

    def track_target_ids(self, kind: TrackKind) -> tuple[str, ...]:
        return self._targets.track_ids_for(kind)

    def toggle_track_target(
        self, kind: TrackKind, track_id: str
    ) -> TrackTargetState:
        return self._commit_targets(self._targets.with_toggled(kind, track_id))

    def set_track_target_ids(
        self, kind: TrackKind, track_ids: Iterable[str]
    ) -> TrackTargetState:
        return self._commit_targets(self._targets.with_track_ids(kind, track_ids))

    def clear_track_targets(self, kind: TrackKind | None = None) -> TrackTargetState:
        return self._commit_targets(self._targets.with_cleared(kind))

    def patches_for(self, asset_id: str) -> tuple[SourcePatch, ...]:
        _opaque_id(asset_id, "asset_id")
        return tuple(
            patch
            for (patch_asset_id, _), patch in self._patches.items()
            if patch_asset_id == asset_id
        )

    def patch(
        self, asset_id: str, component: PatchComponent
    ) -> SourcePatch | None:
        _opaque_id(asset_id, "asset_id")
        if not isinstance(component, PatchComponent):
            raise TypeError("component must be a PatchComponent")
        return self._patches.get((asset_id, component))

    def set_patch(
        self,
        asset_id: str,
        component: PatchComponent,
        *,
        enabled: bool,
        target_track_id: str | None = None,
        stream_id: str | None = None,
    ) -> SourcePatch:
        """Set one source patch; a declared target is the user's choice."""

        return self._set_patch(
            asset_id,
            component,
            enabled=enabled,
            target_track_id=target_track_id,
            stream_id=stream_id,
            explicit_target=enabled and target_track_id is not None,
        )

    def _set_patch(
        self,
        asset_id: str,
        component: PatchComponent,
        *,
        enabled: bool,
        target_track_id: str | None = None,
        stream_id: str | None = None,
        explicit_target: bool | None = None,
    ) -> SourcePatch:
        _opaque_id(asset_id, "asset_id")
        if not isinstance(component, PatchComponent):
            raise TypeError("component must be a PatchComponent")
        patch = SourcePatch(
            asset_id=asset_id,
            component=component,
            enabled=enabled,
            target_track_id=target_track_id if enabled else None,
            stream_id=stream_id if enabled else None,
        )
        key = (asset_id, component)
        changed = self._patches.get(key) != patch
        if changed:
            self._patches[key] = patch
        if not enabled or target_track_id is None:
            # A disabled or target-less patch can never be an explicit target.
            if key in self._explicit_targets:
                self._explicit_targets.discard(key)
                changed = True
        elif explicit_target is True and key not in self._explicit_targets:
            self._explicit_targets.add(key)
            changed = True
        if changed:
            self._revision += 1
        return patch

    def patch_target_is_explicit(
        self, asset_id: str, component: PatchComponent
    ) -> bool:
        """Whether the user declared this patch's target through the patch UI.

        The automatic default patch resolution also fills a target, but the
        new-Track companion rule only reuses a target the user actually picked
        (``TE-REQ-118``), so a default resolution never silently steers a new
        linked pair onto an existing Audio Track.
        """

        _opaque_id(asset_id, "asset_id")
        if not isinstance(component, PatchComponent):
            raise TypeError("component must be a PatchComponent")
        return (asset_id, component) in self._explicit_targets

    def set_patch_stream(
        self,
        asset_id: str,
        component: PatchComponent,
        stream_id: str | None,
    ) -> SourcePatch:
        """Set or change the explicitly selected stream for this component patch."""
        current = self.patch(asset_id, component)
        enabled = current.enabled if current is not None else True
        target = current.target_track_id if current is not None else None
        return self._set_patch(
            asset_id,
            component,
            enabled=enabled,
            target_track_id=target,
            stream_id=stream_id,
            # Choosing a stream never changes who chose the target.
            explicit_target=None,
        )

    def set_patch_target(
        self,
        asset_id: str,
        component: PatchComponent,
        target_track_id: str | None,
    ) -> SourcePatch:
        """Set or change the target track for this component patch."""
        current = self.patch(asset_id, component)
        enabled = current.enabled if current is not None else True
        stream = current.stream_id if current is not None else None
        return self._set_patch(
            asset_id,
            component,
            enabled=enabled,
            target_track_id=target_track_id,
            stream_id=stream,
            explicit_target=target_track_id is not None,
        )

    def enable_patch(
        self,
        asset_id: str,
        component: PatchComponent,
        target_track_id: str | None = None,
        stream_id: str | None = None,
    ) -> SourcePatch:
        current = self.patch(asset_id, component)
        target = (
            target_track_id
            if target_track_id is not None
            else (current.target_track_id if current is not None else None)
        )
        stream = (
            stream_id
            if stream_id is not None
            else (current.stream_id if current is not None else None)
        )
        return self._set_patch(
            asset_id,
            component,
            enabled=True,
            target_track_id=target,
            stream_id=stream,
            explicit_target=target_track_id is not None,
        )

    def disable_patch(
        self, asset_id: str, component: PatchComponent
    ) -> SourcePatch:
        return self.set_patch(asset_id, component, enabled=False)

    # -- Q1-A ordered audio multi-selection -------------------------------
    def has_explicit_audio_selection(self, asset_id: str) -> bool:
        """Whether the user set the ordered audio multi-selection explicitly.

        ``False`` means "not touched": placement then keeps today's default
        single-stream behaviour instead of reading an empty selection.
        """

        _opaque_id(asset_id, "asset_id")
        return asset_id in self._audio_selections

    def audio_selected_stream_ids(self, asset_id: str) -> tuple[str, ...]:
        """The ordered audio streams that participate in a placement.

        This is raw session state: it is neither filtered against the Asset's
        confirmed streams nor validated. ``movix.app.placement``
        validates the whole request at placement time, so one invalid entry
        rejects the placement instead of being silently dropped here.
        """

        _opaque_id(asset_id, "asset_id")
        return self._audio_selections.get(asset_id, ())

    def set_audio_selection(
        self, asset_id: str, stream_ids: Iterable[str]
    ) -> tuple[str, ...]:
        """Replace the ordered audio selection (session-only)."""

        _opaque_id(asset_id, "asset_id")
        resolved = tuple(stream_ids)
        for stream_id in resolved:
            _opaque_id(stream_id, "stream_ids item")
        previous = self._audio_selections.get(asset_id)
        self._audio_selections[asset_id] = resolved
        if previous != resolved:
            self._revision += 1
        return resolved

    def toggle_audio_selection(
        self,
        asset_id: str,
        stream_id: str,
        *,
        default: Iterable[str] = (),
    ) -> tuple[str, ...]:
        """Toggle one audio stream; the first toggle materialises ``default``.

        ``default`` is the current effective selection (the default single
        stream) supplied by the caller, so the first toggle extends today's
        behaviour instead of starting from an empty set.
        """

        _opaque_id(asset_id, "asset_id")
        _opaque_id(stream_id, "stream_id")
        current = self._audio_selections.get(asset_id)
        if current is None:
            current = tuple(default)
        updated = list(current)
        if stream_id in updated:
            updated.remove(stream_id)
        else:
            updated.append(stream_id)
        return self.set_audio_selection(asset_id, updated)

    def clear_audio_selection(self, asset_id: str) -> bool:
        """Drop one Asset's explicit audio selection; returns whether any."""

        _opaque_id(asset_id, "asset_id")
        removed = self._audio_selections.pop(asset_id, None) is not None
        if removed:
            self._revision += 1
        return removed

    def viewed_audio_stream_id(self, asset_id: str) -> str | None:
        """The audio stream whose In/Out the Source Monitor edits (Q1-A).

        This is deliberately independent of the placement selection: switching
        the viewed stream never changes ``audio_selected_stream_ids``.
        """

        _opaque_id(asset_id, "asset_id")
        return self._viewed_audio_streams.get(asset_id)

    def set_viewed_audio_stream(
        self, asset_id: str, stream_id: str | None
    ) -> str | None:
        """Set the viewed/edited audio stream without touching the selection."""

        _opaque_id(asset_id, "asset_id")
        if stream_id is not None:
            _opaque_id(stream_id, "stream_id")
        previous = self._viewed_audio_streams.get(asset_id)
        self._viewed_audio_streams[asset_id] = stream_id
        if previous != stream_id:
            self._revision += 1
        return stream_id

    def clear_asset(self, asset_id: str) -> int:
        """Drop every patch for one asset; returns the number removed."""
        _opaque_id(asset_id, "asset_id")
        keys = [key for key in self._patches if key[0] == asset_id]
        for key in keys:
            del self._patches[key]
        for key in tuple(self._explicit_targets):
            if key[0] == asset_id:
                self._explicit_targets.discard(key)
        selection_removed = self._audio_selections.pop(asset_id, None) is not None
        viewed_removed = self._viewed_audio_streams.pop(asset_id, None) is not None
        if keys or selection_removed or viewed_removed:
            self._revision += 1
        return len(keys)

    def invalidate_for_asset(self, asset_id: str, *, reason: str = "") -> int:
        """Clear patches after a media mutation that invalidates source identity."""
        del reason
        return self.clear_asset(asset_id)

    def clear_all(self) -> None:
        """Reset the whole session (tab close / reopen)."""
        if (
            self._patches
            or not self._targets.is_empty()
            or self._audio_selections
            or self._viewed_audio_streams
        ):
            self._patches.clear()
            self._explicit_targets.clear()
            self._audio_selections.clear()
            self._viewed_audio_streams.clear()
            self._targets = TrackTargetState()
            self._revision += 1

    def _commit_targets(self, targets: TrackTargetState) -> TrackTargetState:
        if targets != self._targets:
            self._targets = targets
            self._revision += 1
        return self._targets

    # ------------------------------------------------------------------
    # Default derivation and evaluation
    # ------------------------------------------------------------------
    def apply_default_patches(
        self,
        availability: SourceAvailability,
        *,
        tracks: Iterable[TargetTrackView],
        overwrite: bool = False,
    ) -> tuple[SourcePatch, ...]:
        """Apply ``TE-REQ-021A`` default patches when the source is unambiguous.

        Defaults apply only when every usable component resolves to exactly one
        stream, is ready, and a unique common range exists. Multi-stream or
        no-common-range media never guesses; the caller must patch explicitly.
        Existing explicit patches are preserved unless ``overwrite`` is set.
        """
        if not isinstance(availability, SourceAvailability):
            raise TypeError("availability must be a SourceAvailability")
        track_views = tuple(tracks)
        resolved = tuple(
            item
            for item in availability.components
            if item.resolved_stream_id is not None
        )
        if not resolved:
            return ()
        if any(not item.ready for item in resolved):
            return ()
        if availability.common_range is None:
            return ()
        if any(item.is_ambiguous for item in availability.components):
            return ()

        applied: list[SourcePatch] = []
        for item in resolved:
            key = (availability.asset_id, item.component)
            if not overwrite and key in self._patches:
                continue
            target = self.default_target_for(item.component, track_views)
            patch = self._set_patch(
                availability.asset_id,
                item.component,
                enabled=True,
                target_track_id=target,
                stream_id=item.resolved_stream_id,
                # A resolved default is not a user-declared target.
                explicit_target=False,
            )
            applied.append(patch)
        return tuple(applied)

    def evaluate(
        self,
        availability: SourceAvailability,
        *,
        tracks: Iterable[TargetTrackView],
        project_revision: int,
        expected_revision: int,
    ) -> TargetPatchEvaluation:
        """Evaluate the session against fresh source/track/project inputs."""
        if not isinstance(availability, SourceAvailability):
            raise TypeError("availability must be a SourceAvailability")
        for name, value in (
            ("project_revision", project_revision),
            ("expected_revision", expected_revision),
        ):
            if isinstance(value, bool) or not isinstance(value, int):
                raise TypeError(f"{name} must be an int")
            if value < 0:
                raise ValueError(f"{name} must be non-negative")

        track_views = tuple(tracks)
        track_by_id = {item.track_id: item for item in track_views}
        patches = self.patches_for(availability.asset_id)
        enabled_patches = tuple(item for item in patches if item.enabled)

        blockers: list[TargetPatchBlocker] = []
        stale = project_revision != expected_revision
        if stale:
            blockers.append(TargetPatchBlocker.build(TargetPatchBlockerCode.STALE_REVISION))

        for patch in enabled_patches:
            blockers.extend(
                self._patch_blockers(patch, availability, track_by_id, track_views)
            )

        if not enabled_patches:
            blockers.append(
                TargetPatchBlocker.build(TargetPatchBlockerCode.PATCH_DISABLED)
            )

        def _add_blocker(code: TargetPatchBlockerCode) -> None:
            if not any(b.code is code for b in blockers):
                blockers.append(TargetPatchBlocker.build(code))

        # Dynamically evaluate presentation range based on current enabled patches
        # and their actual selected stream (TE-REQ-021A, TE-REQ-047).
        effective_range: TimeRange | None = None
        if enabled_patches:
            has_range_blocker = False
            enabled_ranges: list[TimeRange] = []

            for patch in enabled_patches:
                source = availability.component_for(patch.component)
                if source is None:
                    has_range_blocker = True
                    break

                # Resolve the effective stream ID for this component
                stream_id = patch.stream_id
                if stream_id is None:
                    if source.is_ambiguous:
                        has_range_blocker = True
                        break
                    stream_id = source.resolved_stream_id

                if stream_id is None:
                    has_range_blocker = True
                    break

                sr = availability.stream_range_for(stream_id)
                if sr is None:
                    has_range_blocker = True
                    break
                enabled_ranges.append(sr)

            if not has_range_blocker and len(enabled_ranges) == len(enabled_patches):
                cur_start = max(r.start for r in enabled_ranges)
                cur_end = min(r.end for r in enabled_ranges)
                computed_common: TimeRange | None = (
                    TimeRange.from_start_end(cur_start, cur_end)
                    if cur_end > cur_start
                    else None
                )
                # A placement that includes video must land its program
                # boundaries on the edit grid. The derived common window is
                # resolved there; the explicit Source Monitor range below stays
                # exact and is validated against the unaligned stream windows.
                if (
                    computed_common is not None
                    and availability.edit_rate is not None
                    and any(
                        patch.component is PatchComponent.VIDEO
                        for patch in enabled_patches
                    )
                ):
                    computed_common = align_window_to_edit_rate(
                        computed_common,
                        edit_rate=availability.edit_rate,
                    )
                if availability.source_range is not None:
                    exp = availability.source_range
                    # Explicit range must be strictly valid for ALL enabled components
                    if all(
                        r.start <= exp.start and exp.end <= r.end
                        for r in enabled_ranges
                    ):
                        effective_range = exp
                    else:
                        effective_range = None
                        _add_blocker(
                            TargetPatchBlockerCode.SOURCE_RANGE_UNAVAILABLE
                        )
                else:
                    if computed_common is not None:
                        effective_range = computed_common
                    else:
                        effective_range = None
                        _add_blocker(
                            TargetPatchBlockerCode.SOURCE_RANGE_UNAVAILABLE
                        )
            else:
                effective_range = None
                _add_blocker(
                    TargetPatchBlockerCode.SOURCE_RANGE_UNAVAILABLE
                )

        is_ready = (
            not stale
            and bool(enabled_patches)
            and all(item.is_complete for item in enabled_patches)
            and not blockers
        )
        return TargetPatchEvaluation(
            asset_id=availability.asset_id,
            project_revision=project_revision,
            expected_revision=expected_revision,
            targets=self._targets,
            patches=patches,
            blockers=tuple(blockers),
            effective_range=effective_range,
            is_ready=is_ready,
        )

    def default_target_for(
        self,
        component: PatchComponent,
        tracks: Iterable[TargetTrackView],
    ) -> str | None:
        """Resolve the single compatible target track per the agreed rule.

        Rule (documented in WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1 §28.4):
        1. If exactly one target Media Track is currently selected in the
           session target set and is unlocked, use it.
        2. Otherwise, if exactly one unlocked Media Track exists in the
           project, use it.
        3. Otherwise, when no explicit session target disambiguates, the
           persistent main Media Track is the documented default; only a
           project without a usable main Track stays ambiguous and reports
           ``patch_target_missing``. Several Media Tracks are legal and never
           resolve by picking the first.
        """
        del component  # Both components target the same Media Track kind.
        compatible = tuple(item for item in tracks if _track_accepts(item))
        explicit_targets = [
            item.track_id
            for item in compatible
            if self._targets.is_target(item.track_id) and not item.locked
        ]
        if len(explicit_targets) == 1:
            return explicit_targets[0]

        unlocked = [item.track_id for item in compatible if not item.locked]
        if len(unlocked) == 1:
            return unlocked[0]

        # A project without a usable main Track stays ambiguous.
        main_targets = [
            item.track_id
            for item in compatible
            if item.is_main and not item.locked
        ]
        if len(main_targets) == 1:
            return main_targets[0]

        return None

    def _patch_blockers(
        self,
        patch: SourcePatch,
        availability: SourceAvailability,
        track_by_id: dict[str, TargetTrackView],
        track_views: tuple[TargetTrackView, ...],
    ) -> list[TargetPatchBlocker]:
        blockers: list[TargetPatchBlocker] = []
        source = availability.component_for(patch.component)
        if source is None or not source.stream_ids:
            blockers.append(
                TargetPatchBlocker.build(
                    TargetPatchBlockerCode.COMPONENT_UNAVAILABLE,
                    component=patch.component,
                )
            )
            return blockers

        # Effective stream resolution
        effective_stream = patch.stream_id
        if effective_stream is None:
            if source.is_ambiguous:
                blockers.append(
                    TargetPatchBlocker.build(
                        TargetPatchBlockerCode.STREAM_AMBIGUOUS,
                        component=patch.component,
                    )
                )
            else:
                effective_stream = source.resolved_stream_id

        if effective_stream is not None:
            if effective_stream not in source.stream_ids:
                blockers.append(
                    TargetPatchBlocker.build(
                        TargetPatchBlockerCode.COMPONENT_UNAVAILABLE,
                        component=patch.component,
                    )
                )
            elif not source.ready:
                blockers.append(
                    TargetPatchBlocker.build(
                        TargetPatchBlockerCode.SOURCE_NOT_READY,
                        component=patch.component,
                    )
                )

        if patch.target_track_id is None:
            # ADR-0008: a v0.5 ``MEDIA`` Track accepts both components, so the
            # "is there any compatible target" test must reuse the same
            # acceptance rule as resolution; an exact kind match would report
            # ``no_compatible_target`` even though Media Tracks are available.
            has_kind = any(_track_accepts(item) for item in track_views)
            blockers.append(
                TargetPatchBlocker.build(
                    TargetPatchBlockerCode.PATCH_TARGET_MISSING
                    if has_kind
                    else TargetPatchBlockerCode.NO_COMPATIBLE_TARGET,
                    component=patch.component,
                )
            )
            return blockers

        target = track_by_id.get(patch.target_track_id)
        if target is None or not _track_accepts(target):
            blockers.append(
                TargetPatchBlocker.build(
                    TargetPatchBlockerCode.TARGET_NOT_FOUND,
                    component=patch.component,
                    track_id=patch.target_track_id,
                )
            )
            return blockers
        if target.locked:
            blockers.append(
                TargetPatchBlocker.build(
                    TargetPatchBlockerCode.TARGET_LOCKED,
                    component=patch.component,
                    track_id=target.track_id,
                )
            )
        return blockers

    def _default_target(
        self, component: PatchComponent, track_views: tuple[TargetTrackView, ...]
    ) -> str | None:
        return self.default_target_for(component, track_views)


@dataclass(frozen=True, slots=True)
class MediaDropNewTrack:
    """One Track a drop plan will create in the same transaction.

    ``TE-REQ-052A`` empty-Timeline exception and ``TE-REQ-115``/``TE-REQ-118``
    new-Track canvas: a direct-manipulation Add creates the Tracks the
    participating components need together with the Clips. The plan carries the
    app-allocated identity so the editor can compose ``AddTrackEdit`` and
    ``PlaceClipsEdit`` atomically; an empty ``name`` leaves the existing Track
    Add default naming rule to the editor, which is the only owner that sees
    the live Timeline.
    """

    track_id: str
    kind: TrackKind
    # An empty name defers to the existing Track Add default naming rule once
    # the editor knows the live Timeline; a non-empty value is only used when a
    # caller already owns that name.
    name: str = ""
    # ``TE-REQ-157``: the drop landed on the reserved band above the video band,
    # so the created Media Track is inserted in front of the existing video
    # band instead of being appended after the whole stack. The band drop is a
    # real Track order (one Core reorder in the same transaction), never a
    # presentation-only reversal, so identity, layering input and Save/Reopen
    # all read the same order.
    video_band_top: bool = False

    def __post_init__(self) -> None:
        _opaque_id(self.track_id, "track_id")
        if not isinstance(self.kind, TrackKind):
            raise TypeError("kind must be a TrackKind")
        if self.kind is not TrackKind.MEDIA:
            raise ValueError("a created Media drop Track must be MEDIA")
        if not isinstance(self.name, str):
            raise TypeError("name must be a string")
        if not isinstance(self.video_band_top, bool):
            raise TypeError("video_band_top must be a bool")


@dataclass(frozen=True, slots=True)
class MediaDropPlan:
    """Resolved direct-manipulation placement for one dragged Asset.

    A Media Panel drop resolves one target Media Track and one frozen
    composite ``PlacementRequest`` holding the video and every selected audio
    Element. There is no second Track, no scalar stream id and no companion
    inference; the ghost, command payload and commit all reuse this one plan.
    """

    asset_id: str
    source_range: TimeRange
    at: Time
    track_id: str
    request: PlacementRequest
    new_tracks: tuple[MediaDropNewTrack, ...] = ()

    def __post_init__(self) -> None:
        from .placement import PlacementRequest

        _opaque_id(self.asset_id, "asset_id")
        _opaque_id(self.track_id, "track_id")
        if not isinstance(self.source_range, TimeRange):
            raise TypeError("source_range must be a TimeRange")
        if not isinstance(self.at, Time):
            raise TypeError("at must be a Time")
        if self.at < Time.zero():
            raise ValueError("at must be non-negative")
        if not isinstance(self.request, PlacementRequest):
            raise TypeError("request must be a PlacementRequest")
        if self.request.track_id != self.track_id:
            raise ValueError("the request target Track must be the drop Track")
        if not isinstance(self.new_tracks, tuple):
            raise TypeError("new_tracks must be a tuple")
        new_ids: set[str] = set()
        for track in self.new_tracks:
            if not isinstance(track, MediaDropNewTrack):
                raise TypeError("new_tracks must contain MediaDropNewTrack values")
            if track.track_id in new_ids:
                raise ValueError("new_tracks must not repeat a Track id")
            new_ids.add(track.track_id)
            if track.track_id != self.track_id:
                raise ValueError(
                    "a created Track must be the placement target Track"
                )


@dataclass(frozen=True, slots=True)
class MediaDropEvaluation:
    """Immutable result of resolving one Media Panel drop against the session."""

    asset_id: str
    plan: MediaDropPlan | None
    blockers: tuple[TargetPatchBlocker, ...]

    def __post_init__(self) -> None:
        _opaque_id(self.asset_id, "asset_id")
        if self.plan is not None and not isinstance(self.plan, MediaDropPlan):
            raise TypeError("plan must be a MediaDropPlan or None")
        if not isinstance(self.blockers, tuple):
            raise TypeError("blockers must be a tuple")
        if self.plan is not None and self.blockers:
            raise ValueError("a ready drop plan must not carry blockers")

    @property
    def is_ready(self) -> bool:
        return self.plan is not None

    def has_blocker(self, code: TargetPatchBlockerCode) -> bool:
        return any(item.code is code for item in self.blockers)


def _resolve_drop_participants(
    *,
    availability: SourceAvailability,
    session: TargetPatchSession,
) -> tuple[tuple[SourceComponent, ...], tuple[TargetPatchBlocker, ...]]:
    """Single participation rule for Media Panel drops and their ghost.

    ``TE-REQ-021A``/``TE-REQ-047``: an explicit patch set narrows participation
    to its enabled components; with no explicit patch a unique unambiguous
    component pair participates. Ambiguous, unavailable or unready components
    become structured blockers. The empty-Timeline ghost and the committed
    placement both consume this projection so the preview can never promise a
    different component than the one that lands.
    """

    blockers: list[TargetPatchBlocker] = []

    def add(code: TargetPatchBlockerCode, component=None) -> None:
        if any(item.code is code and item.component is component for item in blockers):
            return
        blockers.append(
            TargetPatchBlocker.build(code, component=component)
        )

    participants: list[SourceComponent] = []
    asset_id = availability.asset_id
    explicit_audio_selection = session.has_explicit_audio_selection(asset_id)
    explicit_patches = any(
        session.patch(asset_id, component.component) is not None
        for component in availability.components
    )
    for component in availability.components:
        patch = session.patch(asset_id, component.component)
        if explicit_patches and (patch is None or not patch.enabled):
            continue
        # Q1-A: an explicit ordered audio selection resolves the audio
        # ambiguity; the full ordered set is read by the composite plan.
        resolved_by_selection = (
            component.component is PatchComponent.AUDIO
            and explicit_audio_selection
        )
        if component.is_ambiguous and not resolved_by_selection:
            add(TargetPatchBlockerCode.STREAM_AMBIGUOUS, component.component)
            continue
        if component.resolved_stream_id is None and not resolved_by_selection:
            add(TargetPatchBlockerCode.COMPONENT_UNAVAILABLE, component.component)
            continue
        if not component.ready:
            add(TargetPatchBlockerCode.SOURCE_NOT_READY, component.component)
            continue
        participants.append(component)
    return tuple(participants), tuple(blockers)


def resolve_media_drop_plan(
    *,
    availability: SourceAvailability,
    session: TargetPatchSession,
    tracks: Iterable[TargetTrackView],
    target_track_id: str | None,
    at: Time,
    asset: object | None = None,
    canvas: object | None = None,
    observation: object | None = None,
    video_band_top: bool = False,
) -> MediaDropEvaluation:
    """Resolve one direct-manipulation Media Panel drop into a placement plan.

    ``TE-REQ-021A``/``TE-REQ-046``-``TE-REQ-052A`` and ``MA-SC-026``: the source
    side still owns which confirmed components participate and the single
    explainable source range; this resolver only decides the target tracks and
    reports structured, recoverable blockers. A drop that leaves no usable
    component for the lane, collides, targets a locked or missing track, cannot
    resolve a unique companion target, or has no provable range is rejected as a
    whole; nothing is placed, moved, or overwritten.

    ``target_track_id=None`` means there is no existing lane to place on, so
    the plan creates the Tracks the participating components need
    (``TE-REQ-052A``/``TE-REQ-115``). The complete Track list decides the two
    sub-cases: with no Tracks at all this is the empty-Timeline first drop
    (``TE-REQ-113``); with any existing Track it is the explicit new-Track
    canvas outside every real lane and the plan takes the exact pointer time
    (``TE-REQ-117``).

    ``video_band_top`` marks the reserved band above the video band
    (``TE-REQ-156``/``TE-REQ-157``): the created Media Track is inserted in
    front of the existing video band in the same transaction instead of being
    appended. Without an existing lane it still creates the Tracks the drop
    needs, so the flag never invents a second placement rule.

    ``asset``, ``canvas`` and ``observation`` are the facts the placement-time
    frame-size default needs: the Asset whose video source participates, the
    Sequence canvas and (when the drop flow has one) the fresh media
    observation. The default is resolved once, here, through
    :func:`movix.app.placement.placement_video_transform` and frozen into the
    plan's video component, so the ghost, command and commit share one
    composition and one history entry. Omitting them means no frame-size
    default was requested and the identity Transform is used.
    """
    if not isinstance(availability, SourceAvailability):
        raise TypeError("availability must be a SourceAvailability")
    if not isinstance(session, TargetPatchSession):
        raise TypeError("session must be a TargetPatchSession")
    create_tracks = target_track_id is None
    if not create_tracks:
        _opaque_id(target_track_id, "target_track_id")
    if not isinstance(at, Time):
        raise TypeError("at must be a Time")
    if at < Time.zero():
        raise ValueError("at must be non-negative")

    track_views = tuple(tracks)
    track_by_id = {item.track_id: item for item in track_views}
    asset_id = availability.asset_id
    participants, participant_blockers = _resolve_drop_participants(
        availability=availability,
        session=session,
    )
    blockers: list[TargetPatchBlocker] = list(participant_blockers)

    def add(code: TargetPatchBlockerCode, component=None, track_id=None) -> None:
        if any(item.code is code and item.component is component for item in blockers):
            return
        blockers.append(
            TargetPatchBlocker.build(code, component=component, track_id=track_id)
        )

    if create_tracks:
        # ``TE-REQ-052A``/``TE-REQ-115``: there is no existing lane, so the plan
        # creates the single Media Track the composite placement needs. The
        # complete Track list decides the two sub-cases: zero Tracks is the
        # first-drop exception, any existing Track means the user dropped on
        # the blank new-Track canvas outside every real lane.
        return _resolve_composite_drop(
            availability=availability,
            session=session,
            drop_track=None,
            new_track_id=str(uuid4()),
            at=at,
            participants=participants,
            blockers=blockers,
            asset=asset,
            canvas=canvas,
            observation=observation,
            video_band_top=video_band_top,
        )

    drop_track = track_by_id.get(target_track_id)
    if drop_track is None:
        add(TargetPatchBlockerCode.TARGET_NOT_FOUND, track_id=target_track_id)
        return MediaDropEvaluation(
            asset_id=asset_id,
            plan=None,
            blockers=tuple(blockers),
        )
    if drop_track.kind is not TrackKind.MEDIA:
        add(TargetPatchBlockerCode.NO_COMPATIBLE_TARGET)
        return MediaDropEvaluation(
            asset_id=asset_id,
            plan=None,
            blockers=tuple(blockers),
        )
    # ADR-0008: a ``MEDIA`` lane hosts one composite Clip with the video and
    # every selected audio stream. There is no companion inference and no
    # second Track; the same frozen plan the ghost projects is committed.
    return _resolve_composite_drop(
        availability=availability,
        session=session,
        drop_track=drop_track,
        new_track_id=None,
        at=at,
        participants=participants,
        blockers=blockers,
        asset=asset,
        canvas=canvas,
        observation=observation,
        video_band_top=False,
    )


def _resolve_composite_drop(
    *,
    availability: SourceAvailability,
    session: TargetPatchSession,
    drop_track: TargetTrackView | None,
    new_track_id: str | None,
    at: Time,
    participants: tuple[SourceComponent, ...],
    blockers: list[TargetPatchBlocker],
    asset: object | None = None,
    canvas: object | None = None,
    observation: object | None = None,
    video_band_top: bool = False,
) -> MediaDropEvaluation:
    """One composite drop on one ``MEDIA`` lane (ADR-0008).

    ``drop_track`` is the hovered existing Media lane, or ``None`` for the
    empty/new-Track canvas (``new_track_id`` then names the single Media Track
    the placement creates). The ordered components are ``[video?] + [selected
    audio in stable candidate order]``; every component uses
    ``SourceAvailability.effective_range``, the single provable source window
    for the drop. No companion Track is inferred and no ordinal/name guess is
    made. The frozen ``PlacementRequest`` carries the app-allocated
    identity so the ghost, command and commit all reuse it.
    """

    from uuid import uuid4 as _uuid4

    from movix.core._placement import PlacementComponent
    from movix.core.enums import ElementKind

    from .placement import (
        PlacementRequest,
        placement_audio_selection,
        resolved_placement_window,
    )

    asset_id = availability.asset_id
    track_id = drop_track.track_id if drop_track is not None else new_track_id
    assert track_id is not None

    def add(code: TargetPatchBlockerCode, component=None) -> None:
        if any(item.code is code and item.component is component for item in blockers):
            return
        blockers.append(TargetPatchBlocker.build(code, component=component))

    from .placement import placement_video_transform

    video_transform = None
    video_participant = next(
        (
            item
            for item in participants
            if item.component is PatchComponent.VIDEO
        ),
        None,
    )
    if (
        video_participant is not None
        and video_participant.resolved_stream_id is not None
        and asset is not None
        and canvas is not None
    ):
        try:
            from movix.core import VideoStream

            video_stream = asset.get_stream(  # type: ignore[attr-defined]
                video_participant.resolved_stream_id
            )
            assert isinstance(video_stream, VideoStream)
            video_transform = placement_video_transform(
                canvas=canvas,  # type: ignore[arg-type]
                asset=asset,  # type: ignore[arg-type]
                stream=video_stream,
                observation=observation,
            )
        except CoreError as error:
            # The drop cannot promise a composition for a source whose display
            # size is not admitted; report it through the existing blocker
            # mechanism instead of placing an un-fitted picture.
            add(
                TargetPatchBlockerCode.SOURCE_NOT_READY,
                PatchComponent.VIDEO,
            )
            return MediaDropEvaluation(
                asset_id=asset_id,
                plan=None,
                blockers=tuple(blockers),
            )

    if drop_track is not None and drop_track.locked:
        add(TargetPatchBlockerCode.TARGET_LOCKED)
    if not participants:
        add(TargetPatchBlockerCode.PATCH_DISABLED)

    video_component = next(
        (item for item in participants if item.component is PatchComponent.VIDEO),
        None,
    )
    audio_component = next(
        (item for item in participants if item.component is PatchComponent.AUDIO),
        None,
    )
    # The derived default window is resolved onto the edit grid when video
    # participates; an explicit Source In/Out is kept exact and validated by
    # Core. The same resolved window drives the ghost and this frozen plan.
    source_range = resolved_placement_window(
        availability,
        has_video=video_component is not None,
    )
    if source_range is None:
        add(TargetPatchBlockerCode.SOURCE_RANGE_UNAVAILABLE)

    selected_audio: tuple[str, ...] = ()
    if audio_component is not None:
        selection = placement_audio_selection(session, asset_id, availability)
        candidates = audio_component.stream_ids
        if session.has_explicit_audio_selection(asset_id):
            explicit = set(session.audio_selected_stream_ids(asset_id))
            if not explicit.issubset(set(candidates)):
                # A valid participant must never hide an invalid selection.
                add(
                    TargetPatchBlockerCode.COMPONENT_UNAVAILABLE,
                    audio_component.component,
                )
            selected_audio = tuple(
                stream_id for stream_id in candidates if stream_id in explicit
            )
        elif selection.selected_stream_ids:
            explicit = set(selection.selected_stream_ids)
            selected_audio = tuple(
                stream_id for stream_id in candidates if stream_id in explicit
            )
        elif audio_component.resolved_stream_id is not None:
            selected_audio = (audio_component.resolved_stream_id,)

    if blockers:
        return MediaDropEvaluation(
            asset_id=asset_id, plan=None, blockers=tuple(blockers)
        )

    def _component(element_id: str, stream_id: str, kind: ElementKind):
        window = availability.stream_range_for(stream_id)
        assert window is not None
        return PlacementComponent(
            element_id,
            asset_id,
            stream_id,
            kind,
            source_range,
            presentation_offset=window.start,
            stream_duration=window.end - window.start,
            video_transform=(
                video_transform if kind is ElementKind.VIDEO else None
            ),
        )

    components: list[PlacementComponent] = []
    if video_component is not None:
        assert video_component.resolved_stream_id is not None
        components.append(
            _component(
                str(_uuid4()),
                video_component.resolved_stream_id,
                ElementKind.VIDEO,
            )
        )
    for stream_id in selected_audio:
        components.append(
            _component(str(_uuid4()), stream_id, ElementKind.AUDIO)
        )
    if not components:
        return MediaDropEvaluation(
            asset_id=asset_id,
            plan=None,
            blockers=(TargetPatchBlocker.build(TargetPatchBlockerCode.PATCH_DISABLED),),
        )

    request = PlacementRequest(
        clip_id=str(_uuid4()),
        name="",
        track_id=track_id,
        components=tuple(components),
        primary_element_id=components[0].element_id,
    )
    new_tracks: tuple[MediaDropNewTrack, ...] = (
        ()
        if drop_track is not None
        else (
            MediaDropNewTrack(
                track_id=track_id,
                kind=TrackKind.MEDIA,
                video_band_top=video_band_top,
            ),
        )
    )
    plan = MediaDropPlan(
        asset_id=asset_id,
        source_range=source_range,
        at=at,
        track_id=track_id,
        request=request,
        new_tracks=new_tracks,
    )
    return MediaDropEvaluation(asset_id=asset_id, plan=plan, blockers=())


@dataclass(frozen=True, slots=True)
class MediaDragIdentity:
    """App-owned identity of one Asset being dragged from the Media Panel.

    It carries only the facts the Timeline needs to draw an honest ghost (which
    confirmed component kinds exist, whether the current tab's source patch
    still lets each participate, and how long the provable source range is);
    it never decides placement, target track, source range, or A/V pairing.
    """

    tab_id: str
    asset_id: str
    label: str
    has_video: bool
    has_audio: bool
    duration: Time | None
    # Whether the current tab's explicit source patch still lets this component
    # participate; the ghost uses it so it never promises a component the user
    # explicitly turned off (``TE-REQ-021A``).
    video_enabled: bool = True
    audio_enabled: bool = True
    # App-owned effective range and blocker shared by the ghost and the commit.
    # ``effective_range`` is the explicit Source In/Out or the unique common
    # range; ``drop_blocker`` reports why no honest placement can be shown on a
    # Media lane or the new-Track canvas (participation, ambiguity or range).
    effective_range: TimeRange | None = None
    drop_blocker: TargetPatchBlockerCode | None = None
    # Whether the complete ``project.timeline.tracks`` is empty; the empty-canvas
    # ghost only accepts a drop when the app proves this, never from a filtered
    # visible track set.
    timeline_empty: bool = False

    def __post_init__(self) -> None:
        for name in ("tab_id", "asset_id", "label"):
            _opaque_id(getattr(self, name), name)
        if self.duration is not None and not isinstance(self.duration, Time):
            raise TypeError("duration must be a Time or None")
        if self.effective_range is not None and not isinstance(
            self.effective_range, TimeRange
        ):
            raise TypeError("effective_range must be a TimeRange or None")
        if self.drop_blocker is not None and not isinstance(
            self.drop_blocker, TargetPatchBlockerCode
        ):
            raise TypeError("drop_blocker must be a TargetPatchBlockerCode or None")
        if not isinstance(self.timeline_empty, bool):
            raise TypeError("timeline_empty must be a bool")
        if not self.has_video and not self.has_audio:
            raise ValueError(
                "a Media drag identity needs at least one confirmed component"
            )
        object.__setattr__(self, "video_enabled", self.has_video and self.video_enabled)
        object.__setattr__(self, "audio_enabled", self.has_audio and self.audio_enabled)


def _patch_component_enabled(
    patch: TargetPatchSession | None,
    asset_id: str,
    component: PatchComponent,
) -> bool:
    """Mirror the resolver's participation rule for the drag ghost.

    With no explicit patch for this Asset every confirmed component
    participates; once the user patched anything, only explicitly enabled
    components participate, so an explicitly disabled audio patch never
    creates an Audio Track.
    """

    if patch is None:
        return True
    if not patch.patches_for(asset_id):
        return True
    current = patch.patch(asset_id, component)
    return current is not None and current.enabled


def media_drag_identity(
    project: Project,
    asset_id: str,
    *,
    tab_id: str,
    patch: TargetPatchSession | None = None,
    availability: SourceAvailability | None = None,
) -> MediaDragIdentity | None:
    """Build the drag identity for one committed Asset, or ``None``.

    ``None`` means the Asset does not exist in this Project or has no confirmed
    component to place; the caller must then not start a drag. When
    ``availability`` is supplied it is the single app-owned projection of
    participation and effective range, so the ghost width, the promised
    components and the committed placement all come from one rule.
    """

    if not isinstance(project, Project):
        raise TypeError("project must be a Project")
    if patch is not None and not isinstance(patch, TargetPatchSession):
        raise TypeError("patch must be a TargetPatchSession or None")
    if availability is not None and not isinstance(availability, SourceAvailability):
        raise TypeError("availability must be a SourceAvailability or None")
    _opaque_id(asset_id, "asset_id")
    _opaque_id(tab_id, "tab_id")
    try:
        asset = project.get_asset(asset_id)
    except (KeyError, ValueError, CoreError):
        return None
    if not isinstance(asset, Asset):
        return None
    confirmed = tuple(
        stream
        for stream in asset.streams
        if stream.id in asset.confirmed_stream_ids
    )
    has_video = any(isinstance(stream, VideoStream) for stream in confirmed)
    has_audio = any(isinstance(stream, AudioStream) for stream in confirmed)
    if not has_video and not has_audio:
        return None

    if availability is not None:
        from .placement import resolved_placement_window

        session = patch if patch is not None else TargetPatchSession()
        participants, participant_blockers = _resolve_drop_participants(
            availability=availability,
            session=session,
        )
        video_enabled = any(
            item.component is PatchComponent.VIDEO for item in participants
        )
        # The ghost width and the committed placement must come from the same
        # resolved window, so the derived default is resolved onto the edit grid
        # here exactly as the plan does.
        effective_range = resolved_placement_window(
            availability,
            has_video=video_enabled,
        )
        drop_blocker = (
            participant_blockers[0].code
            if participant_blockers
            else (
                TargetPatchBlockerCode.SOURCE_RANGE_UNAVAILABLE
                if effective_range is None
                else None
            )
        )
        return MediaDragIdentity(
            tab_id=tab_id,
            asset_id=asset.id,
            label=asset.name,
            has_video=has_video,
            has_audio=has_audio,
            duration=None if effective_range is None else effective_range.duration,
            video_enabled=video_enabled,
            audio_enabled=any(
                item.component is PatchComponent.AUDIO for item in participants
            ),
            effective_range=effective_range,
            drop_blocker=drop_blocker,
            timeline_empty=not project.timeline.tracks,
        )

    video_enabled = _patch_component_enabled(
        patch, asset.id, PatchComponent.VIDEO
    )
    duration = _confirmed_common_duration(confirmed)
    if duration is not None and has_video and video_enabled:
        duration = floor_time_to_frame(
            duration,
            project.sequence.program_settings.edit_rate,
        )
        if duration <= Time.zero():
            duration = None
    return MediaDragIdentity(
        tab_id=tab_id,
        asset_id=asset.id,
        label=asset.name,
        has_video=has_video,
        has_audio=has_audio,
        duration=duration,
        video_enabled=video_enabled,
        audio_enabled=_patch_component_enabled(
            patch, asset.id, PatchComponent.AUDIO
        ),
        timeline_empty=not project.timeline.tracks,
    )


def _confirmed_common_duration(
    streams: tuple[object, ...],
) -> Time | None:
    """Return the provable common presentation duration, if any.

    Mirrors ``TE-REQ-047``: only the single common range of the confirmed
    components is usable; disjoint or unknown ranges never guess a duration.
    """

    ranges: list[TimeRange] = []
    for stream in streams:
        duration = getattr(stream, "duration", None)
        offset = getattr(stream, "presentation_offset", None)
        if not isinstance(duration, Time) or not isinstance(offset, Time):
            continue
        ranges.append(TimeRange.from_start_end(offset, offset + duration))
    if not ranges:
        return None
    start = max(item.start for item in ranges)
    end = min(item.end for item in ranges)
    if end <= start:
        return None
    return end - start


__all__ = [
    "MediaDragIdentity",
    "MediaDropEvaluation",
    "MediaDropNewTrack",
    "MediaDropPlan",
    "PatchComponent",
    "SourceAvailability",
    "SourceComponent",
    "SourcePatch",
    "TargetPatchBlocker",
    "TargetPatchBlockerCode",
    "TargetPatchEvaluation",
    "TargetPatchSession",
    "TargetTrackView",
    "TrackTargetState",
    "media_drag_identity",
    "resolve_media_drop_plan",
    "target_track_views",
]
