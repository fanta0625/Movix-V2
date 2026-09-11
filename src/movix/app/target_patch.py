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

from movix.core import TimeRange, TrackKind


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
    """Immutable Timeline-local view of one selectable target track."""

    track_id: str
    kind: TrackKind
    ordinal: int
    locked: bool
    name: str = ""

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
        if self._patches.get(key) != patch:
            self._patches[key] = patch
            self._revision += 1
        return patch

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
        return self.set_patch(
            asset_id,
            component,
            enabled=enabled,
            target_track_id=target,
            stream_id=stream_id,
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
        return self.set_patch(
            asset_id,
            component,
            enabled=enabled,
            target_track_id=target_track_id,
            stream_id=stream,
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
        return self.set_patch(
            asset_id,
            component,
            enabled=True,
            target_track_id=target,
            stream_id=stream,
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
            patch = self.set_patch(
                availability.asset_id,
                item.component,
                enabled=True,
                target_track_id=target,
                stream_id=item.resolved_stream_id,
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


__all__ = [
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
]
