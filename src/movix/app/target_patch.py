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
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Iterable
from uuid import uuid4

from movix.core import (
    Asset,
    AudioStream,
    CoreError,
    Project,
    Time,
    TimeRange,
    Timeline,
    TrackKind,
    VideoStream,
)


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

    @property
    def track_kind(self) -> TrackKind:
        return TrackKind.VIDEO if self is PatchComponent.VIDEO else TrackKind.AUDIO


@dataclass(frozen=True, slots=True)
class TrackTargetState:
    """Immutable set of Timeline-local command target track IDs per class."""

    video_track_ids: tuple[str, ...] = ()
    audio_track_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _track_ids(self.video_track_ids, "video_track_ids")
        _track_ids(self.audio_track_ids, "audio_track_ids")

    def track_ids_for(self, kind: TrackKind) -> tuple[str, ...]:
        if not isinstance(kind, TrackKind):
            raise TypeError("kind must be a TrackKind")
        if kind is TrackKind.VIDEO:
            return self.video_track_ids
        if kind is TrackKind.AUDIO:
            return self.audio_track_ids
        raise ValueError("track target kind must be VIDEO or AUDIO")

    def is_target(self, track_id: str) -> bool:
        _opaque_id(track_id, "track_id")
        return track_id in self.video_track_ids or track_id in self.audio_track_ids

    def is_empty(self) -> bool:
        return not self.video_track_ids and not self.audio_track_ids

    def with_toggled(self, kind: TrackKind, track_id: str) -> TrackTargetState:
        _opaque_id(track_id, "track_id")
        current = list(self.track_ids_for(kind))
        if track_id in current:
            current.remove(track_id)
        else:
            current.append(track_id)
        return self.with_track_ids(kind, current)

    def with_track_ids(
        self, kind: TrackKind, track_ids: Iterable[str]
    ) -> TrackTargetState:
        resolved = _track_ids(track_ids, "track_ids")
        if kind is TrackKind.VIDEO:
            return TrackTargetState(
                video_track_ids=resolved, audio_track_ids=self.audio_track_ids
            )
        if kind is TrackKind.AUDIO:
            return TrackTargetState(
                video_track_ids=self.video_track_ids, audio_track_ids=resolved
            )
        raise ValueError("track target kind must be VIDEO or AUDIO")

    def with_cleared(self, kind: TrackKind | None = None) -> TrackTargetState:
        if kind is None:
            return TrackTargetState()
        if kind is TrackKind.VIDEO:
            return TrackTargetState(audio_track_ids=self.audio_track_ids)
        if kind is TrackKind.AUDIO:
            return TrackTargetState(video_track_ids=self.video_track_ids)
        raise ValueError("track target kind must be VIDEO or AUDIO")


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
    """Immutable Timeline-local view of one selectable target track.

    ``linked_audio_track_ids`` is only meaningful for a Video Track: it lists the
    distinct Audio Track ids that host the audio companions of the real linked
    Clips on that Video Track. It is a pure-value projection of the Core
    ``AVClipLink`` relation, computed once by ``target_track_views``; consumers
    never re-scan Clips or guess a pairing from track order or position.
    """

    track_id: str
    kind: TrackKind
    ordinal: int
    locked: bool
    name: str = ""
    linked_audio_track_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _opaque_id(self.track_id, "track_id")
        if not isinstance(self.kind, TrackKind):
            raise TypeError("kind must be a TrackKind")
        if self.kind not in (TrackKind.VIDEO, TrackKind.AUDIO):
            raise ValueError("target track kind must be VIDEO or AUDIO")
        if isinstance(self.ordinal, bool) or not isinstance(self.ordinal, int):
            raise TypeError("ordinal must be an int")
        if self.ordinal < 0:
            raise ValueError("ordinal must be non-negative")
        if not isinstance(self.locked, bool):
            raise TypeError("locked must be a bool")
        if not isinstance(self.name, str):
            raise TypeError("name must be a string")
        _track_ids(self.linked_audio_track_ids, "linked_audio_track_ids")
        if self.kind is not TrackKind.VIDEO and self.linked_audio_track_ids:
            raise ValueError(
                "only a Video Track carries linked audio companion track ids"
            )


def target_track_views(project: Project) -> tuple[TargetTrackView, ...]:
    """Project the live Timeline into immutable target Track views.

    This is the single owner of the Track projection and of the pure-value
    linked-companion projection it carries (``TE-REQ-125``): for every Video
    Track it records the distinct Audio Tracks that hold the audio companions of
    that Track's real ``AVClipLink`` members. Qt and the placement ghost consume
    this projection instead of scanning Clips, so no view layer decides an A/V
    pairing.
    """

    if not isinstance(project, Project):
        raise TypeError("project must be a Project")
    timeline = project.timeline
    companions = _linked_audio_companions_by_video_track(timeline)
    views: list[TargetTrackView] = []
    for ordinal, track in enumerate(timeline.tracks):
        if track.kind not in (TrackKind.VIDEO, TrackKind.AUDIO):
            continue
        linked = (
            companions.get(track.id, ())
            if track.kind is TrackKind.VIDEO
            else ()
        )
        views.append(
            TargetTrackView(
                track_id=track.id,
                kind=track.kind,
                ordinal=ordinal,
                locked=track.locked,
                name=track.name,
                linked_audio_track_ids=linked,
            )
        )
    return tuple(views)


def _linked_audio_companions_by_video_track(
    timeline: Timeline,
) -> dict[str, tuple[str, ...]]:
    """Map each Video Track to its real linked Audio companion Track ids.

    This is the single owner of the pure-value A/V Track pairing derived from
    the real ``AVClipLink`` relation. It never guesses a pairing from ordinal,
    name, adjacency or history, so both the placement projection and the
    magnetic cross-Track Move read the same pairing.
    """

    clip_track: dict[str, str] = {}
    for track in timeline.tracks:
        for item in track.items:
            clip_track[item.id] = track.id
    companions: dict[str, list[str]] = {}
    for link in timeline.av_clip_links:
        video_track_id = clip_track.get(link.video_clip_id)
        audio_track_id = clip_track.get(link.audio_clip_id)
        if video_track_id is None or audio_track_id is None:
            continue
        known = companions.setdefault(video_track_id, [])
        if audio_track_id not in known:
            known.append(audio_track_id)
    return {track_id: tuple(ids) for track_id, ids in companions.items()}


def linked_audio_companion_track_ids(
    timeline: Timeline,
    video_track_id: str,
) -> tuple[str, ...]:
    """Return the Audio Tracks paired with one Video Track by real links.

    ``TE-REQ-125``: the pairing comes from the live ``AVClipLink`` relation of
    the Video Track's own Clips. An empty or unlinked Video Track has no
    provable companion, and scattered companions are never collapsed into one.
    Consumers use the result length to decide reuse/reject instead of guessing.
    """

    if not isinstance(timeline, Timeline):
        raise TypeError("timeline must be a Timeline")
    _opaque_id(video_track_id, "video_track_id")
    return _linked_audio_companions_by_video_track(timeline).get(
        video_track_id, ()
    )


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
    """

    asset_id: str
    components: tuple[SourceComponent, ...]
    common_range: TimeRange | None = None
    source_range: TimeRange | None = None
    stream_ranges: tuple[tuple[str, TimeRange], ...] = ()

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
class VideoLaneCompanion:
    """Resolved Audio companion for one Video Track drop lane.

    ``TE-REQ-125``: one entry per Video Track. ``blocker`` is set when the lane cannot be
    placed under the frozen drag identity (an explicit Audio patch target that
    is missing or locked, or a unique linked audio companion that is locked);
    ``companion_track_id`` is the existing Audio Track the pair reuses; and
    ``creates_companion`` means the placement creates one new Audio companion
    Track in the same transaction. A companion is never guessed from track
    order, name, adjacency or history.
    """

    video_track_id: str
    blocker: TargetPatchBlockerCode | None = None
    companion_track_id: str | None = None
    creates_companion: bool = False

    def __post_init__(self) -> None:
        _opaque_id(self.video_track_id, "video_track_id")
        if self.blocker is not None and not isinstance(
            self.blocker, TargetPatchBlockerCode
        ):
            raise TypeError("blocker must be a TargetPatchBlockerCode or None")
        if self.companion_track_id is not None:
            _opaque_id(self.companion_track_id, "companion_track_id")
        if not isinstance(self.creates_companion, bool):
            raise TypeError("creates_companion must be a bool")
        if self.blocker is not None and (
            self.companion_track_id is not None or self.creates_companion
        ):
            raise ValueError("a blocked Video lane resolves no companion")
        if self.creates_companion and self.companion_track_id is not None:
            raise ValueError(
                "a created companion is not an existing companion Track"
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

    def clear_asset(self, asset_id: str) -> int:
        """Drop every patch for one asset; returns the number removed."""
        _opaque_id(asset_id, "asset_id")
        keys = [key for key in self._patches if key[0] == asset_id]
        for key in keys:
            del self._patches[key]
        for key in tuple(self._explicit_targets):
            if key[0] == asset_id:
                self._explicit_targets.discard(key)
        if keys:
            self._revision += 1
        return len(keys)

    def invalidate_for_asset(self, asset_id: str, *, reason: str = "") -> int:
        """Clear patches after a media mutation that invalidates source identity."""
        del reason
        return self.clear_asset(asset_id)

    def clear_all(self) -> None:
        """Reset the whole session (tab close / reopen)."""
        if self._patches or not self._targets.is_empty():
            self._patches.clear()
            self._explicit_targets.clear()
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
        1. If exactly one target track of this kind is currently selected in
           the session target set and is compatible and unlocked, use it.
        2. Otherwise, if exactly one unlocked compatible track exists in the
           project for this kind, use it.
        3. Otherwise return None (incomplete -> reports patch_target_missing).
           Multiple unlocked compatible tracks must never pick the first track.
        """
        kind = component.track_kind
        compatible = tuple(item for item in tracks if item.kind is kind)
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

        return None

    def video_lane_companion(
        self,
        *,
        asset_id: str,
        video_track: TargetTrackView,
        tracks: Iterable[TargetTrackView],
    ) -> VideoLaneCompanion:
        """Resolve the Audio companion for a drop on one existing Video Track.

        ``TE-REQ-125``: three-tier priority for a Media Panel drop whose
        directly placed component is Video:

        1. An enabled Audio source patch the user declared through the patch UI
           (``patch_target_is_explicit``) is respected exactly. A missing,
           wrong-kind or locked explicit target rejects the lane; it never
           changes to another Track and never creates one.
        2. Otherwise the real ``AVClipLink`` relation of the hovered Video Track
           decides: when every linked member's audio companion lives on exactly
           one Audio Track, that Track is reused. Unlinked or video-only Clips
           never invalidate a unique linked relation, and the pairing is never
           guessed from ordinal, name, adjacency or history. A locked unique
           companion rejects the lane instead of creating a new one.
        3. Otherwise no unique companion exists (no linked Clip, an empty Video
           Track, or companions scattered across several Audio Tracks), so the
           placement creates one new Audio companion Track in the same
           transaction.
        """

        _opaque_id(asset_id, "asset_id")
        if not isinstance(video_track, TargetTrackView):
            raise TypeError("video_track must be a TargetTrackView")
        track_views = tuple(tracks)
        patch = self.patch(asset_id, PatchComponent.AUDIO)
        if (
            patch is not None
            and patch.enabled
            and patch.target_track_id is not None
            and self.patch_target_is_explicit(asset_id, PatchComponent.AUDIO)
        ):
            target = next(
                (
                    item
                    for item in track_views
                    if item.track_id == patch.target_track_id
                ),
                None,
            )
            if target is None or target.kind is not TrackKind.AUDIO:
                return VideoLaneCompanion(
                    video_track_id=video_track.track_id,
                    blocker=TargetPatchBlockerCode.TARGET_NOT_FOUND,
                )
            if target.locked:
                return VideoLaneCompanion(
                    video_track_id=video_track.track_id,
                    blocker=TargetPatchBlockerCode.TARGET_LOCKED,
                )
            return VideoLaneCompanion(
                video_track_id=video_track.track_id,
                companion_track_id=target.track_id,
            )

        linked_ids = video_track.linked_audio_track_ids
        if len(linked_ids) == 1:
            companion = next(
                (
                    item
                    for item in track_views
                    if item.track_id == linked_ids[0]
                ),
                None,
            )
            if companion is None or companion.kind is not TrackKind.AUDIO:
                return VideoLaneCompanion(
                    video_track_id=video_track.track_id,
                    blocker=TargetPatchBlockerCode.TARGET_NOT_FOUND,
                )
            if companion.locked:
                return VideoLaneCompanion(
                    video_track_id=video_track.track_id,
                    blocker=TargetPatchBlockerCode.TARGET_LOCKED,
                )
            return VideoLaneCompanion(
                video_track_id=video_track.track_id,
                companion_track_id=companion.track_id,
            )

        return VideoLaneCompanion(
            video_track_id=video_track.track_id,
            creates_companion=True,
        )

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
            has_kind = any(
                item.kind is patch.component.track_kind for item in track_views
            )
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
        if target is None or target.kind is not patch.component.track_kind:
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

    def __post_init__(self) -> None:
        _opaque_id(self.track_id, "track_id")
        if not isinstance(self.kind, TrackKind):
            raise TypeError("kind must be a TrackKind")
        if self.kind not in (TrackKind.VIDEO, TrackKind.AUDIO):
            raise ValueError("kind must be VIDEO or AUDIO")
        if not isinstance(self.name, str):
            raise TypeError("name must be a string")


@dataclass(frozen=True, slots=True)
class MediaDropPlan:
    """Resolved direct-manipulation placement for one dragged Asset.

    The user's drop lane fixes the directly placed component's target track; the
    companion component (if any) is resolved through the single
    ``TargetPatchSession.default_target_for`` owner, never by ordinal or by
    guessing the first compatible track.
    """

    asset_id: str
    source_range: TimeRange
    at: Time
    video_track_id: str | None = None
    video_stream_id: str | None = None
    audio_track_id: str | None = None
    audio_stream_id: str | None = None
    new_tracks: tuple[MediaDropNewTrack, ...] = ()

    def __post_init__(self) -> None:
        _opaque_id(self.asset_id, "asset_id")
        if not isinstance(self.source_range, TimeRange):
            raise TypeError("source_range must be a TimeRange")
        if not isinstance(self.at, Time):
            raise TypeError("at must be a Time")
        if self.at < Time.zero():
            raise ValueError("at must be non-negative")
        for name in (
            "video_track_id",
            "video_stream_id",
            "audio_track_id",
            "audio_stream_id",
        ):
            value = getattr(self, name)
            if value is not None:
                _opaque_id(value, name)
        if self.video_track_id is None and self.audio_track_id is None:
            raise ValueError("MediaDropPlan requires a video or audio component")
        if not isinstance(self.new_tracks, tuple):
            raise TypeError("new_tracks must be a tuple")
        new_ids: set[str] = set()
        for track in self.new_tracks:
            if not isinstance(track, MediaDropNewTrack):
                raise TypeError("new_tracks must contain MediaDropNewTrack values")
            if track.track_id in new_ids:
                raise ValueError("new_tracks must not repeat a Track id")
            new_ids.add(track.track_id)
            target = (
                self.video_track_id
                if track.kind is TrackKind.VIDEO
                else self.audio_track_id
            )
            if target != track.track_id:
                raise ValueError(
                    "a created Track must be the plan's target for its component"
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


def _new_track_projection(
    *,
    participants: tuple[SourceComponent, ...],
    participant_blockers: tuple[TargetPatchBlocker, ...],
    effective_range: TimeRange | None,
    session: TargetPatchSession,
    asset_id: str,
    track_views: tuple[TargetTrackView, ...],
) -> tuple[TargetPatchBlockerCode | None, str | None]:
    """Project one new-Track drop region for the ghost and the resolver.

    ``TE-REQ-115``--``TE-REQ-118``: the blank editing canvas outside every real
    lane creates the Tracks the participating components need. The directly
    placed component is Video when it participates, otherwise Audio; a linked
    pair reuses an audio patch target the user declared and otherwise gets a
    new companion Track; a target the session resolved by default never steers
    the pair. This single projection is consumed by
    the placement ghost and by ``resolve_media_drop_plan``, so a preview can
    never promise a Track set the owner would reject.

    Returns ``(blocker, explicit_companion_track_id)``. A ``None`` blocker means
    the region is placeable under the frozen drag identity; a ``None``
    companion id means no existing Track is reused.
    """

    if participant_blockers:
        return participant_blockers[0].code, None
    if not participants:
        return TargetPatchBlockerCode.PATCH_DISABLED, None
    if effective_range is None:
        return TargetPatchBlockerCode.SOURCE_RANGE_UNAVAILABLE, None
    has_video = any(
        item.component is PatchComponent.VIDEO for item in participants
    )
    has_audio = any(
        item.component is PatchComponent.AUDIO for item in participants
    )
    if not has_video or not has_audio:
        # Video-only and Audio-only each create exactly the Track they need and
        # never reuse an existing Track of that kind.
        return None, None
    if not track_views:
        # A zero-Track canvas creates both members of the pair; there is no
        # existing Audio Track an explicit patch could have pointed at.
        return None, None
    patch = session.patch(asset_id, PatchComponent.AUDIO)
    if (
        patch is None
        or not patch.enabled
        or patch.target_track_id is None
        or not session.patch_target_is_explicit(asset_id, PatchComponent.AUDIO)
    ):
        return None, None
    target = next(
        (
            item
            for item in track_views
            if item.track_id == patch.target_track_id
        ),
        None,
    )
    if target is None or target.kind is not TrackKind.AUDIO:
        return TargetPatchBlockerCode.TARGET_NOT_FOUND, None
    if target.locked:
        return TargetPatchBlockerCode.TARGET_LOCKED, None
    return None, target.track_id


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
    explicit_patches = any(
        session.patch(asset_id, component.component) is not None
        for component in availability.components
    )
    for component in availability.components:
        patch = session.patch(asset_id, component.component)
        if explicit_patches and (patch is None or not patch.enabled):
            continue
        if component.is_ambiguous:
            add(TargetPatchBlockerCode.STREAM_AMBIGUOUS, component.component)
            continue
        if component.resolved_stream_id is None:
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

    asset_id = availability.asset_id

    video_component = next(
        (
            item
            for item in participants
            if item.component is PatchComponent.VIDEO
        ),
        None,
    )
    audio_component = next(
        (
            item
            for item in participants
            if item.component is PatchComponent.AUDIO
        ),
        None,
    )

    drop_track: TargetTrackView | None = None
    if create_tracks:
        # ``TE-REQ-052A``/``TE-REQ-115``: there is no existing lane, so the plan
        # creates the Tracks the participating components need. The complete
        # Track list decides the two sub-cases: zero Tracks is the first-drop
        # exception, any existing Track means the user dropped on the blank
        # new-Track canvas outside every real lane.
        if video_component is None and audio_component is None:
            add(TargetPatchBlockerCode.PATCH_DISABLED)
    else:
        drop_track = track_by_id.get(target_track_id)
        if drop_track is None:
            add(TargetPatchBlockerCode.TARGET_NOT_FOUND, track_id=target_track_id)
        elif drop_track.kind not in (TrackKind.VIDEO, TrackKind.AUDIO):
            add(TargetPatchBlockerCode.NO_COMPATIBLE_TARGET)

    primary: SourceComponent | None = None
    companion: SourceComponent | None = None
    if drop_track is not None and drop_track.kind in (
        TrackKind.VIDEO,
        TrackKind.AUDIO,
    ):
        primary_kind = (
            PatchComponent.VIDEO
            if drop_track.kind is TrackKind.VIDEO
            else PatchComponent.AUDIO
        )
        companion_kind = (
            PatchComponent.AUDIO
            if primary_kind is PatchComponent.VIDEO
            else PatchComponent.VIDEO
        )
        primary = next(
            (item for item in participants if item.component is primary_kind),
            None,
        )
        companion = next(
            (item for item in participants if item.component is companion_kind),
            None,
        )
        if primary is None:
            add(TargetPatchBlockerCode.DROP_TARGET_INCOMPATIBLE)
        elif drop_track.locked:
            add(
                TargetPatchBlockerCode.TARGET_LOCKED,
                primary_kind,
                track_id=drop_track.track_id,
            )

    companion_target_id: str | None = None
    companion_new_track: MediaDropNewTrack | None = None
    if companion is not None:
        if (
            primary is not None
            and primary.component is PatchComponent.VIDEO
            and drop_track is not None
            and drop_track.kind is TrackKind.VIDEO
        ):
            # The directly placed Video keeps the mouse-resolved existing Video
            # Track; its Audio companion follows the single three-tier rule
            # owned by ``TargetPatchSession.video_lane_companion`` (explicit
            # patch target, unique real link, otherwise a new companion Track).
            resolution = session.video_lane_companion(
                asset_id=asset_id,
                video_track=drop_track,
                tracks=track_views,
            )
            if resolution.blocker is not None:
                add(resolution.blocker, companion.component)
            elif resolution.creates_companion:
                companion_target_id = str(uuid4())
                companion_new_track = MediaDropNewTrack(
                    track_id=companion_target_id,
                    kind=TrackKind.AUDIO,
                )
            else:
                companion_target_id = resolution.companion_track_id
        else:
            # ``TE-REQ-114``: a linked Asset dropped directly on an existing
            # Audio Track keeps the previous companion contract and still
            # requires a unique compatible Video target.
            compatible = tuple(
                item
                for item in track_views
                if item.kind is companion.component.track_kind
            )
            if not compatible:
                add(TargetPatchBlockerCode.NO_COMPATIBLE_TARGET, companion.component)
            else:
                companion_target_id = session.default_target_for(
                    companion.component, compatible
                )
                if companion_target_id is None:
                    add(TargetPatchBlockerCode.PATCH_TARGET_MISSING, companion.component)
    elif create_tracks:
        # The new-Track canvas reuses an enabled Audio patch target when the
        # user declared one; otherwise the pair gets a new companion Track.
        new_track_blocker, companion_target_id = _new_track_projection(
            participants=participants,
            participant_blockers=participant_blockers,
            effective_range=availability.effective_range,
            session=session,
            asset_id=asset_id,
            track_views=track_views,
        )
        if new_track_blocker is not None and not any(
            item.code is new_track_blocker for item in blockers
        ):
            add(new_track_blocker)

    source_range = availability.effective_range
    if source_range is None:
        add(TargetPatchBlockerCode.SOURCE_RANGE_UNAVAILABLE)

    if blockers:
        return MediaDropEvaluation(
            asset_id=asset_id,
            plan=None,
            blockers=tuple(blockers),
        )

    if create_tracks:
        created: list[MediaDropNewTrack] = []
        video_track_id = None
        video_stream_id = None
        audio_track_id = None
        audio_stream_id = None
        if video_component is not None:
            video_track_id = str(uuid4())
            video_stream_id = video_component.resolved_stream_id
            created.append(
                MediaDropNewTrack(
                    track_id=video_track_id,
                    kind=TrackKind.VIDEO,
                )
            )
        if audio_component is not None:
            if video_component is not None and companion_target_id is not None:
                # The declared Audio patch target is reused exactly; only the
                # Video Track is created for this pair.
                audio_track_id = companion_target_id
            else:
                audio_track_id = str(uuid4())
                created.append(
                    MediaDropNewTrack(
                        track_id=audio_track_id,
                        kind=TrackKind.AUDIO,
                    )
                )
            audio_stream_id = audio_component.resolved_stream_id
        plan = MediaDropPlan(
            asset_id=asset_id,
            source_range=source_range,
            at=at,
            video_track_id=video_track_id,
            video_stream_id=video_stream_id,
            audio_track_id=audio_track_id,
            audio_stream_id=audio_stream_id,
            new_tracks=tuple(created),
        )
        return MediaDropEvaluation(asset_id=asset_id, plan=plan, blockers=())

    if primary is None:
        return MediaDropEvaluation(
            asset_id=asset_id,
            plan=None,
            blockers=tuple(blockers),
        )

    video_track_id = None
    video_stream_id = None
    audio_track_id = None
    audio_stream_id = None
    if drop_track is not None and primary.component is PatchComponent.VIDEO:
        video_track_id = drop_track.track_id
        video_stream_id = primary.resolved_stream_id
        if companion is not None:
            audio_track_id = companion_target_id
            audio_stream_id = companion.resolved_stream_id
    elif drop_track is not None:
        audio_track_id = drop_track.track_id
        audio_stream_id = primary.resolved_stream_id
        if companion is not None:
            video_track_id = companion_target_id
            video_stream_id = companion.resolved_stream_id

    plan = MediaDropPlan(
        asset_id=asset_id,
        source_range=source_range,
        at=at,
        video_track_id=video_track_id,
        video_stream_id=video_stream_id,
        audio_track_id=audio_track_id,
        audio_stream_id=audio_stream_id,
        new_tracks=(
            ()
            if companion_new_track is None
            else (companion_new_track,)
        ),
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
    # participate; the empty-Timeline ghost uses it so it never promises a
    # component the user explicitly turned off (``TE-REQ-021A``).
    video_enabled: bool = True
    audio_enabled: bool = True
    # App-owned effective range and blocker shared by the ghost and the commit.
    # ``effective_range`` is the explicit Source In/Out or the unique common
    # range; ``drop_blocker`` reports why no honest placement can be shown.
    effective_range: TimeRange | None = None
    drop_blocker: TargetPatchBlockerCode | None = None
    # Structured reason a drop on an existing lane of that kind could not be
    # placed, or ``None`` when that lane kind is placeable. ``video_lane_blocker``
    # covers only blockers shared by every Video Track (participation, range);
    # the per-Track companion resolution is in ``video_lane_companions``.
    # ``None`` for both means the app has not projected the current Track set
    # yet. The multi-Track ghost consumes these projections so switching the
    # vertical target can never preview a result the app would reject
    # (``TE-REQ-046``).
    video_lane_blocker: TargetPatchBlockerCode | None = None
    audio_lane_blocker: TargetPatchBlockerCode | None = None
    # The exact Audio companion the app resolves for each Video Track, or the
    # structured reason that Track's lane cannot be placed, or
    # ``creates_companion`` when the drop creates a new Audio companion Track.
    # The ghost consumes it per hovered Track without re-deriving the rule.
    video_lane_companions: tuple[VideoLaneCompanion, ...] = ()
    # The exact companion Track the app would resolve for the direct Audio lane,
    # or ``None`` when no companion participates on that lane.
    audio_lane_companion_track_id: str | None = None
    # Whether the complete ``project.timeline.tracks`` is empty; the empty-canvas
    # ghost only accepts a drop when the app proves this, never from a filtered
    # visible Video/Audio track set.
    timeline_empty: bool = False
    # The new-Track canvas projection (``TE-REQ-115``--``TE-REQ-118``): the
    # structured reason the blank area outside every real lane cannot place this
    # drag, or ``None`` when it can. ``new_track_companion_track_id`` is the
    # existing Audio Track an explicit patch reuses for a linked pair, so the
    # ghost can preview that Track's collision without re-deriving target rules.
    new_track_blocker: TargetPatchBlockerCode | None = None
    new_track_companion_track_id: str | None = None

    def __post_init__(self) -> None:
        for name in ("tab_id", "asset_id", "label"):
            _opaque_id(getattr(self, name), name)
        if self.duration is not None and not isinstance(self.duration, Time):
            raise TypeError("duration must be a Time or None")
        if self.effective_range is not None and not isinstance(
            self.effective_range, TimeRange
        ):
            raise TypeError("effective_range must be a TimeRange or None")
        for name in (
            "drop_blocker",
            "video_lane_blocker",
            "audio_lane_blocker",
            "new_track_blocker",
        ):
            value = getattr(self, name)
            if value is not None and not isinstance(value, TargetPatchBlockerCode):
                raise TypeError(f"{name} must be a TargetPatchBlockerCode or None")
        if not isinstance(self.video_lane_companions, tuple):
            raise TypeError("video_lane_companions must be a tuple")
        companion_lane_ids: set[str] = set()
        for lane in self.video_lane_companions:
            if not isinstance(lane, VideoLaneCompanion):
                raise TypeError(
                    "video_lane_companions must contain VideoLaneCompanion values"
                )
            if lane.video_track_id in companion_lane_ids:
                raise ValueError("video_lane_companions must not repeat a Track")
            companion_lane_ids.add(lane.video_track_id)
        for name in (
            "audio_lane_companion_track_id",
            "new_track_companion_track_id",
        ):
            value = getattr(self, name)
            if value is not None:
                _opaque_id(value, name)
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


def _drop_lane_projection(
    *,
    participants: tuple[SourceComponent, ...],
    participant_blockers: tuple[TargetPatchBlocker, ...],
    effective_range: TimeRange | None,
    session: TargetPatchSession,
    asset_id: str,
    track_views: tuple[TargetTrackView, ...],
) -> tuple[
    TargetPatchBlockerCode | None,
    tuple[VideoLaneCompanion, ...],
    TargetPatchBlockerCode | None,
    str | None,
]:
    """Lane blockers and companion targets shared by ghost and resolver.

    ``resolve_media_drop_plan`` rejects a drop for reasons that depend on the
    lane kind: which component is directly placed, how the companion target
    resolves, whether every participant is provable and whether the effective
    range exists. The multi-Track ghost consumes the same decision so a
    vertical target switch can never preview a placement the app would reject,
    and it also receives the exact companion Track (or the new-companion flag)
    so it can preview a companion collision. Locked and collision stay per-Track
    and are resolved by the caller against the hovered and companion Tracks.

    A Video lane's companion resolution depends on which Video Track the pointer
    hovers, so it is returned per Track through ``VideoLaneCompanion``. The
    Audio lane keeps the previous single-companion contract
    (``TE-REQ-114``): a linked Asset dropped directly on an Audio Track still
    needs one unique compatible Video target or the lane reports
    ``patch_target_missing``.

    Returns ``(video_lane_blocker, video_lane_companions, audio_lane_blocker,
    audio_companion_track_id)``. A ``None`` blocker means that lane kind is
    placeable under the projected participation and Track set.
    """

    if participant_blockers:
        shared = participant_blockers[0].code
        return shared, (), shared, None
    participating = {item.component for item in participants}
    video_participates = PatchComponent.VIDEO in participating
    audio_participates = PatchComponent.AUDIO in participating

    if not video_participates:
        video_lane_blocker: TargetPatchBlockerCode | None = (
            TargetPatchBlockerCode.DROP_TARGET_INCOMPATIBLE
        )
        video_lane_companions: tuple[VideoLaneCompanion, ...] = ()
    elif effective_range is None:
        video_lane_blocker = TargetPatchBlockerCode.SOURCE_RANGE_UNAVAILABLE
        video_lane_companions = ()
    else:
        video_lane_blocker = None
        video_lane_companions = (
            tuple(
                session.video_lane_companion(
                    asset_id=asset_id,
                    video_track=view,
                    tracks=track_views,
                )
                for view in track_views
                if view.kind is TrackKind.VIDEO
            )
            if audio_participates
            else ()
        )

    audio_lane_blocker: TargetPatchBlockerCode | None
    audio_companion_track_id: str | None = None
    if not audio_participates:
        audio_lane_blocker = TargetPatchBlockerCode.DROP_TARGET_INCOMPATIBLE
    elif effective_range is None:
        audio_lane_blocker = TargetPatchBlockerCode.SOURCE_RANGE_UNAVAILABLE
    elif not video_participates:
        # Audio-only: the directly placed Audio has no companion.
        audio_lane_blocker = None
    else:
        compatible = tuple(
            item for item in track_views if item.kind is TrackKind.VIDEO
        )
        if not compatible:
            audio_lane_blocker = TargetPatchBlockerCode.NO_COMPATIBLE_TARGET
        else:
            audio_companion_track_id = session.default_target_for(
                PatchComponent.VIDEO, compatible
            )
            audio_lane_blocker = (
                None
                if audio_companion_track_id is not None
                else TargetPatchBlockerCode.PATCH_TARGET_MISSING
            )
    return (
        video_lane_blocker,
        video_lane_companions,
        audio_lane_blocker,
        audio_companion_track_id,
    )


def media_drag_identity(
    project: Project,
    asset_id: str,
    *,
    tab_id: str,
    patch: TargetPatchSession | None = None,
    availability: SourceAvailability | None = None,
    tracks: Iterable[TargetTrackView] | None = None,
) -> MediaDragIdentity | None:
    """Build the drag identity for one committed Asset, or ``None``.

    ``None`` means the Asset does not exist in this Project or has no confirmed
    component to place; the caller must then not start a drag. When
    ``availability`` is supplied it is the single app-owned projection of
    participation and effective range, so the ghost width, the promised
    components and the committed placement all come from one rule. ``tracks``
    is the same Timeline-local target projection the drop resolver consumes; it
    lets the identity carry the per-lane blocker for the multi-Track ghost.
    """

    if not isinstance(project, Project):
        raise TypeError("project must be a Project")
    if patch is not None and not isinstance(patch, TargetPatchSession):
        raise TypeError("patch must be a TargetPatchSession or None")
    if availability is not None and not isinstance(availability, SourceAvailability):
        raise TypeError("availability must be a SourceAvailability or None")
    if tracks is not None and not isinstance(tracks, Iterable):
        raise TypeError("tracks must be an iterable of TargetTrackView or None")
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
        session = patch if patch is not None else TargetPatchSession()
        participants, participant_blockers = _resolve_drop_participants(
            availability=availability,
            session=session,
        )
        effective_range = availability.effective_range
        drop_blocker = (
            participant_blockers[0].code
            if participant_blockers
            else (
                TargetPatchBlockerCode.SOURCE_RANGE_UNAVAILABLE
                if effective_range is None
                else None
            )
        )
        track_views = None if tracks is None else tuple(tracks)
        if track_views is None:
            video_lane_blocker = None
            video_lane_companions: tuple[VideoLaneCompanion, ...] = ()
            audio_lane_blocker = None
            audio_companion_track_id = None
            new_track = (None, None)
        else:
            (
                video_lane_blocker,
                video_lane_companions,
                audio_lane_blocker,
                audio_companion_track_id,
            ) = _drop_lane_projection(
                participants=participants,
                participant_blockers=participant_blockers,
                effective_range=effective_range,
                session=session,
                asset_id=asset.id,
                track_views=track_views,
            )
            new_track = _new_track_projection(
                participants=participants,
                participant_blockers=participant_blockers,
                effective_range=effective_range,
                session=session,
                asset_id=asset.id,
                track_views=track_views,
            )
        new_track_blocker, new_track_companion_track_id = new_track
        return MediaDragIdentity(
            tab_id=tab_id,
            asset_id=asset.id,
            label=asset.name,
            has_video=has_video,
            has_audio=has_audio,
            duration=None if effective_range is None else effective_range.duration,
            video_enabled=any(
                item.component is PatchComponent.VIDEO for item in participants
            ),
            audio_enabled=any(
                item.component is PatchComponent.AUDIO for item in participants
            ),
            effective_range=effective_range,
            drop_blocker=drop_blocker,
            video_lane_blocker=video_lane_blocker,
            audio_lane_blocker=audio_lane_blocker,
            video_lane_companions=video_lane_companions,
            audio_lane_companion_track_id=audio_companion_track_id,
            timeline_empty=not project.timeline.tracks,
            new_track_blocker=new_track_blocker,
            new_track_companion_track_id=new_track_companion_track_id,
        )

    return MediaDragIdentity(
        tab_id=tab_id,
        asset_id=asset.id,
        label=asset.name,
        has_video=has_video,
        has_audio=has_audio,
        duration=_confirmed_common_duration(confirmed),
        video_enabled=_patch_component_enabled(
            patch, asset.id, PatchComponent.VIDEO
        ),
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
    "VideoLaneCompanion",
    "linked_audio_companion_track_ids",
    "media_drag_identity",
    "resolve_media_drop_plan",
    "target_track_views",
]
