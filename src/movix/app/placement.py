"""Multi-audio composite placement plan (``OPEN-087``, Q1-A).

Owner: ``movix.app``. This module owns the placement-plan side of Q1-A: which
confirmed audio streams participate in one placement, in which stable order,
with which per-stream Source In/Out, and the frozen Clip/Element identity the
later transaction must reuse.

State separation (Q1-A): ``selected_stream_ids`` is the set that participates in
the placement and ``viewed_stream_id`` is the stream whose In/Out the Source
Monitor is currently editing. They are independent: changing the viewed stream
must never change the selection, and the selection is never collapsed to the
viewed stream.

Stable order: participants are always produced in the Asset's own Stream order,
never in click order, and only from the Asset's confirmed audio streams. An
unknown or unconfirmed id in the selection is ignored rather than guessed.

Coordinates: ``SourceRangeLibrary`` (``movix.app.source_range``) stores per
``(asset_id, stream_id)`` Source In/Out in **Asset presentation time**, which is
exactly what ``PlacementComponent.asset_range`` expects; the Core placement
primitive converts to the stream-local ``Element.source_range``
(``movix.core._source_mapping``). This module therefore never converts and never
adds ``presentation_offset`` itself.

Status: **production owner.** The ordered selection is owned by
``TargetPatchSession`` (``movix.app.target_patch``); ``resolve_placement_plan``
reads it through ``placement_audio_selection`` and freezes one plan. The four
placement command payloads (``Append``/``Insert``/``Overwrite``/``Place``)
carry exactly this frozen ``PlacementRequest`` and the four editing paths
consume it; the Qt selector projects the ordered selection. There is no
compatibility adapter and no second session.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from uuid import uuid4

from movix.core import (
    CLIP_TRANSFORM_SCALE_MAX,
    CLIP_TRANSFORM_SCALE_MIN,
    ClipTransform,
    CoreError,
    ErrorCode,
    ProgramCanvas,
    Time,
    TimeRange,
    frame_fit_scale,
    physical_video_display_extent,
    video_source_display_extent,
)
from movix.core._validation import validate_entity_id
from movix.core._clip import ElementKind
from movix.core._placement import PlacementComponent
from movix.core.models import Asset, AudioStream, VideoStream

from ._frame_time import align_window_to_edit_rate
from .source_range import SourceRangeSession
from .target_patch import (
    PatchComponent,
    SourceAvailability,
    SourcePatch,
    TargetPatchSession,
)

__all__ = (
    "AudioSelectionState",
    "PlacementPlan",
    "PlacementRequest",
    "PLACEMENT_SOURCE_DISPLAY_SIZE_UNKNOWN",
    "PLACEMENT_FRAME_SIZE_OUT_OF_RANGE",
    "build_placement_plan",
    "observed_video_display_extent",
    "placement_audio_selection",
    "placement_video_display_extent",
    "placement_video_transform",
    "plan_source_placement",
    "plan_source_placement_request",
    "presentation_ranges_for_asset",
    "resolve_placement_plan",
    "resolved_placement_window",
    "single_placement_target",
    "stable_audio_candidates",
    "validate_audio_request",
    "validate_video_request",
)

_ZERO = Time.zero()

#: Stable reason: the video source's display size cannot be proven from the
#: fresh media observation or the persisted admitted baseline.
PLACEMENT_SOURCE_DISPLAY_SIZE_UNKNOWN = "placement_source_display_size_unknown"
#: Stable reason: the resolved frame-size scale leaves the Core Transform range.
PLACEMENT_FRAME_SIZE_OUT_OF_RANGE = "placement_frame_size_out_of_range"


def observed_video_display_extent(
    observation: object,
    stream: VideoStream,
) -> tuple[Fraction, Fraction] | None:
    """Return the display extent one fresh media observation proves, or ``None``.

    ``observation`` is the app/media observation value carrying the observed
    ``revision_signature`` (the same ``ExpectedMediaBaseline`` shape the project
    persists). It is read only; a missing observation, a stream without a
    container binding or a physical stream without a readable coded raster all
    yield ``None`` instead of a guess.
    """

    if not isinstance(stream, VideoStream):
        raise TypeError("stream must be a VideoStream")
    signature = getattr(observation, "revision_signature", None)
    binding = stream.binding
    if signature is None or binding is None:
        return None
    physical = next(
        (
            candidate
            for candidate in signature.physical_streams
            if candidate.container_stream_index
            == binding.container_stream_index
        ),
        None,
    )
    if physical is None:
        return None
    return physical_video_display_extent(physical, stream)


def placement_video_display_extent(
    asset: Asset,
    stream: VideoStream,
    *,
    observation: object | None = None,
) -> tuple[Fraction, Fraction] | None:
    """Display extent for a new placement: fresh observation, else baseline.

    The placement default must agree with the picture Preview/Export would draw,
    so a fresh media observation wins when the placement flow has one; the
    project's persisted admitted baseline is the fallback for a Project whose
    Assets were imported earlier. Neither source is ever approximated.
    """

    if not isinstance(asset, Asset):
        raise TypeError("asset must be an Asset")
    if not isinstance(stream, VideoStream):
        raise TypeError("stream must be a VideoStream")
    if observation is not None:
        extent = observed_video_display_extent(observation, stream)
        if extent is not None:
            return extent
    return video_source_display_extent(asset, stream)


def placement_video_transform(
    *,
    canvas: ProgramCanvas,
    asset: Asset,
    stream: VideoStream,
    observation: object | None = None,
) -> ClipTransform:
    """Resolve the frame-size default of one newly placed video Clip.

    This is the single placement-time "set to frame size" owner ([Effects
    Contract §3.4]): the uniform scale that shows the whole admitted source
    picture inside the Sequence canvas, centered by the existing Transform
    anchor (``position = 0``). The result is frozen into the placement request,
    so the insertion, its retry and Undo/Redo replay share one composition and
    one history entry.

    A source whose display size cannot be proven is a structured rejection with
    ``placement_source_display_size_unknown`` instead of a silent
    ``scale = 1``; a scale outside the Core Transform range is refused with
    ``placement_frame_size_out_of_range`` and never clamped.
    """

    if not isinstance(canvas, ProgramCanvas):
        raise TypeError("canvas must be a ProgramCanvas")
    if not isinstance(asset, Asset):
        raise TypeError("asset must be an Asset")
    if not isinstance(stream, VideoStream):
        raise TypeError("stream must be a VideoStream")
    extent = placement_video_display_extent(
        asset, stream, observation=observation
    )
    if extent is None:
        raise CoreError(
            ErrorCode.INVALID_ASSET,
            "Placement video source display size cannot be confirmed",
            entity_id=asset.id,
            path=f"assets.{asset.id}.expected_media_baseline",
            details={
                "reason": PLACEMENT_SOURCE_DISPLAY_SIZE_UNKNOWN,
                "stream_id": stream.id,
            },
        )
    scale = frame_fit_scale(canvas, extent)
    if scale < CLIP_TRANSFORM_SCALE_MIN or scale > CLIP_TRANSFORM_SCALE_MAX:
        raise CoreError(
            ErrorCode.INVALID_CLIP,
            "Placement frame-size scale is outside the supported Transform range",
            entity_id=asset.id,
            path=f"assets.{asset.id}",
            details={
                "reason": PLACEMENT_FRAME_SIZE_OUT_OF_RANGE,
                "stream_id": stream.id,
                "scale": f"{scale.numerator}/{scale.denominator}",
            },
        )
    return ClipTransform(scale=scale)


def stable_audio_candidates(asset: Asset) -> tuple[str, ...]:
    """Confirmed audio Stream IDs in the Asset's own Stream order."""

    if not isinstance(asset, Asset):
        raise CoreError(
            ErrorCode.INVALID_ASSET,
            "stable_audio_candidates requires an Asset",
            details={"asset_type": type(asset).__name__},
        )
    confirmed = set(asset.confirmed_stream_ids)
    return tuple(
        stream.id
        for stream in asset.streams
        if isinstance(stream, AudioStream) and stream.id in confirmed
    )


def validate_audio_request(
    asset: Asset,
    selected_stream_ids: Sequence[str],
) -> None:
    """Reject an invalid audio placement request instead of shrinking it.

    Every selected id must be a **confirmed AudioStream** of this Asset, and the
    selection must not repeat an id. Unknown, wrong-type, unconfirmed and
    duplicated ids are structured rejections, so a valid audio Element next to an
    invalid selection rejects the whole placement rather than placing a subset.
    """

    if not isinstance(asset, Asset):
        raise CoreError(
            ErrorCode.INVALID_ASSET,
            "validate_audio_request requires an Asset",
        )
    try:
        requested = tuple(selected_stream_ids)
    except TypeError as error:
        raise CoreError(
            ErrorCode.INVALID_OPERATION,
            "Audio selection must be a sequence of Stream IDs",
        ) from error
    confirmed = set(asset.confirmed_stream_ids)
    seen: set[str] = set()
    for stream_id in requested:
        resolved = validate_entity_id(stream_id)
        if resolved in seen:
            raise CoreError(
                ErrorCode.DUPLICATE_ID,
                "Audio selection must not repeat a Stream ID",
                entity_id=resolved,
                path="selection.audio_stream_ids",
            )
        seen.add(resolved)
        stream = asset.get_stream(resolved)
        if not isinstance(stream, AudioStream):
            raise CoreError(
                ErrorCode.TRACK_TYPE_MISMATCH,
                "Selected audio stream is not an AudioStream",
                entity_id=resolved,
                path="selection.audio_stream_ids",
                details={"stream_kind": stream.kind.value},
            )
        if resolved not in confirmed:
            raise CoreError(
                ErrorCode.INVALID_OPERATION,
                "Selected audio stream is not a confirmed stream of this Asset",
                entity_id=resolved,
                path="selection.audio_stream_ids",
                details={"reason": "stream_unconfirmed"},
            )


def validate_video_request(asset: Asset, video_stream_id: str) -> None:
    """Require a genuinely confirmed ``VideoStream`` for the video component."""

    if not isinstance(asset, Asset):
        raise CoreError(
            ErrorCode.INVALID_ASSET,
            "validate_video_request requires an Asset",
        )
    resolved = validate_entity_id(video_stream_id)
    stream = asset.get_stream(resolved)
    if not isinstance(stream, VideoStream):
        raise CoreError(
            ErrorCode.TRACK_TYPE_MISMATCH,
            "Video component must reference a VideoStream",
            entity_id=resolved,
            path="selection.video_stream_id",
            details={"stream_kind": stream.kind.value},
        )
    if resolved not in set(asset.confirmed_stream_ids):
        raise CoreError(
            ErrorCode.INVALID_OPERATION,
            "Video component stream is not a confirmed stream of this Asset",
            entity_id=resolved,
            path="selection.video_stream_id",
            details={"reason": "stream_unconfirmed"},
        )


@dataclass(frozen=True, slots=True)
class AudioSelectionState:
    """The two independent Q1-A selection states for one tab.

    ``selected_stream_ids`` participates in the placement;
    ``viewed_stream_id`` is only the stream whose In/Out the Source Monitor is
    editing. Both are session state: they never enter the Project, history or
    the revision.
    """

    selected_stream_ids: tuple[str, ...] = ()
    viewed_stream_id: str | None = None
    audio_patch_enabled: bool = True

    def with_selection(
        self, stream_ids: Sequence[str]
    ) -> "AudioSelectionState":
        return AudioSelectionState(
            selected_stream_ids=tuple(stream_ids),
            viewed_stream_id=self.viewed_stream_id,
            audio_patch_enabled=self.audio_patch_enabled,
        )

    def with_viewed_stream(self, stream_id: str | None) -> "AudioSelectionState":
        """Change the viewed stream without touching the selection (Q1-A)."""

        return AudioSelectionState(
            selected_stream_ids=self.selected_stream_ids,
            viewed_stream_id=stream_id,
            audio_patch_enabled=self.audio_patch_enabled,
        )

    def with_audio_patch_enabled(self, enabled: bool) -> "AudioSelectionState":
        return AudioSelectionState(
            selected_stream_ids=self.selected_stream_ids,
            viewed_stream_id=self.viewed_stream_id,
            audio_patch_enabled=enabled,
        )

    def projected_stream_ids(self, asset: Asset) -> tuple[str, ...]:
        """Selection ∩ candidates, in candidate order. **Projection only.**

        This filters without validating: it is for UI projection. A placement
        request must go through :func:`validate_audio_request`, which rejects an
        unknown, unconfirmed, wrong-type or duplicated selection instead of
        silently shrinking it. Patch disabled yields an empty tuple.
        """

        if not self.audio_patch_enabled:
            return ()
        selected = set(self.selected_stream_ids)
        return tuple(
            stream_id
            for stream_id in stable_audio_candidates(asset)
            if stream_id in selected
        )

    def resolve_participating_streams(self, asset: Asset) -> tuple[str, ...]:
        """Validated participating streams in stable candidate order."""

        if not self.audio_patch_enabled:
            return ()
        validate_audio_request(asset, self.selected_stream_ids)
        return self.projected_stream_ids(asset)

    def stream_range(
        self,
        asset: Asset,
        stream_id: str,
        *,
        per_stream_ranges: Mapping[tuple[str, str], TimeRange],
        default_range: TimeRange | None,
    ) -> TimeRange | None:
        """This stream's own Source In/Out, else the placement default range.

        ``per_stream_ranges`` mirrors ``SourceRangeLibrary``: keyed by
        ``(asset_id, stream_id)`` and expressed in Asset presentation time. An
        explicit per-stream range always wins and is never silently replaced by
        the default; if it is out of bounds, Core rejects the placement instead.
        ``None`` means the stream has no range at all (no own range and no
        default was needed because every participant had its own).
        """

        own = per_stream_ranges.get((asset.id, stream_id))
        if own is not None:
            return own
        return default_range


@dataclass(frozen=True, slots=True)
class PlacementPlan:
    """A frozen placement: real Clip/Element identity, resolved components.

    The plan is created once (press-time) and reused by transactions, retries
    and Undo/Redo replay, so Clip and Element IDs stay stable and are never
    derived from ``stream_id``.
    """

    clip_id: str
    name: str
    at: Time
    track_id: str
    components: tuple[PlacementComponent, ...]
    primary_element_id: str

    @property
    def audio_element_ids(self) -> tuple[str, ...]:
        return tuple(
            item.element_id
            for item in self.components
            if item.kind is ElementKind.AUDIO
        )

    @property
    def video_element_ids(self) -> tuple[str, ...]:
        return tuple(
            item.element_id
            for item in self.components
            if item.kind is ElementKind.VIDEO
        )


def build_placement_plan(
    *,
    asset: Asset,
    at: Time,
    track_id: str,
    clip_id: str,
    video_element_id: str | None,
    audio_element_ids: Mapping[str, str],
    video_stream_id: str | None,
    selection: AudioSelectionState,
    default_range: TimeRange | None = None,
    per_stream_ranges: Mapping[tuple[str, str], TimeRange] | None = None,
    name: str = "",
    video_transform: ClipTransform | None = None,
) -> PlacementPlan:
    """Resolve one placement into ordered frozen components.

    Component order is ``[video?] + [selected audio in stable candidate order]``.
    Every participant keeps its own Source In/Out; only a stream without one
    consumes ``default_range`` — the shared range is never copied over a stream
    that has its own In/Out, and an out-of-bounds own range is rejected by Core
    rather than replaced by the default. ``audio_element_ids`` must supply one
    *distinct* Element ID per participating stream; IDs come from the app's
    identity owner and are never derived from ``stream_id``.

    ``video_transform`` is the frozen frame-size default the caller resolved
    through :func:`placement_video_transform`; it is attached to the video
    component so the transaction, retries and Undo/Redo replay reuse exactly
    that composition. ``None`` keeps the identity Transform.
    """

    if not isinstance(asset, Asset):
        raise CoreError(
            ErrorCode.INVALID_ASSET,
            "Placement plan requires an Asset",
        )
    if not isinstance(selection, AudioSelectionState):
        raise CoreError(
            ErrorCode.INVALID_CLIP,
            "selection must be an AudioSelectionState",
        )
    if not isinstance(at, Time) or at < _ZERO:
        raise CoreError(
            ErrorCode.INVALID_TIME,
            "Placement time must be a non-negative Time",
            details={"at": repr(at)},
        )
    if default_range is not None and not isinstance(default_range, TimeRange):
        raise CoreError(
            ErrorCode.INVALID_TIME_RANGE,
            "default_range must be a TimeRange or None",
        )
    ranges = per_stream_ranges if per_stream_ranges is not None else {}

    def _component_range(stream_id: str) -> TimeRange:
        resolved = selection.stream_range(
            asset,
            stream_id,
            per_stream_ranges=ranges,
            default_range=default_range,
        )
        if resolved is None:
            raise CoreError(
                ErrorCode.INVALID_TIME_RANGE,
                "Participating stream has no source range and no placement default",
                entity_id=stream_id,
                details={"reason": "source_range_unavailable"},
            )
        return resolved

    components: list[PlacementComponent] = []
    if video_stream_id is not None:
        validate_video_request(asset, video_stream_id)
        stream = asset.get_stream(video_stream_id)
        assert isinstance(stream, VideoStream)
        if video_element_id is None:
            raise CoreError(
                ErrorCode.INVALID_CLIP,
                "A video component requires its own Element ID",
                entity_id=video_stream_id,
            )
        components.append(
            PlacementComponent(
                video_element_id,
                asset.id,
                stream.id,
                ElementKind.VIDEO,
                _component_range(stream.id),
                presentation_offset=stream.presentation_offset,
                stream_duration=stream.duration,
                video_transform=video_transform,
            )
        )

    for stream_id in selection.resolve_participating_streams(asset):
        element_id = audio_element_ids.get(stream_id)
        if element_id is None:
            raise CoreError(
                ErrorCode.INVALID_CLIP,
                "Each participating audio stream requires its own Element ID",
                entity_id=stream_id,
                details={"stream_id": stream_id},
            )
        stream = asset.get_stream(stream_id)
        assert isinstance(stream, AudioStream)
        components.append(
            PlacementComponent(
                element_id,
                asset.id,
                stream.id,
                ElementKind.AUDIO,
                _component_range(stream.id),
                presentation_offset=stream.presentation_offset,
                stream_duration=stream.duration,
            )
        )

    if not components:
        raise CoreError(
            ErrorCode.INVALID_CLIP,
            "Placement requires at least one video or audio component",
            entity_id=asset.id,
        )
    element_ids = [item.element_id for item in components]
    if len(set(element_ids)) != len(element_ids):
        raise CoreError(
            ErrorCode.DUPLICATE_ID,
            "Placement Element IDs must be distinct",
            details={"element_ids": sorted(element_ids)},
        )
    return PlacementPlan(
        clip_id=clip_id,
        name=name,
        at=at,
        track_id=track_id,
        components=tuple(components),
        primary_element_id=components[0].element_id,
    )


# ---------------------------------------------------------------------------
# Session-driven placement resolution (Q1-A)
# ---------------------------------------------------------------------------


def placement_audio_selection(
    session: TargetPatchSession,
    asset_id: str,
    availability: SourceAvailability,
) -> AudioSelectionState:
    """Read the Q1-A audio selection out of the single Source patch owner.

    ``TargetPatchSession`` owns the per-tab selection state; this is a read-only
    snapshot for the placement plan. When the user has not touched the
    multi-selection, the plan keeps today's default single-stream behaviour
    (the AUDIO patch's stream, else the unambiguous confirmed stream). Switching
    the viewed stream never changes the selection.
    """

    if not isinstance(session, TargetPatchSession):
        raise CoreError(
            ErrorCode.INVALID_OPERATION,
            "placement selection requires a TargetPatchSession",
        )
    if not isinstance(asset_id, str) or not asset_id:
        raise CoreError(
            ErrorCode.INVALID_ASSET,
            "placement selection requires a non-empty Asset ID",
        )
    if not isinstance(availability, SourceAvailability):
        raise CoreError(
            ErrorCode.INVALID_OPERATION,
            "placement selection requires a SourceAvailability",
        )
    patch = session.patch(asset_id, PatchComponent.AUDIO)
    if session.has_explicit_audio_selection(asset_id):
        selected = session.audio_selected_stream_ids(asset_id)
    else:
        selected = _default_single_audio_stream(patch, availability)
    return AudioSelectionState(
        selected_stream_ids=tuple(selected),
        viewed_stream_id=session.viewed_audio_stream_id(asset_id),
        audio_patch_enabled=patch.enabled if patch is not None else False,
    )


def _default_single_audio_stream(
    patch: SourcePatch | None,
    availability: SourceAvailability,
) -> tuple[str, ...]:
    """Today's single-stream default: the patch stream, else the only one."""

    if patch is not None and patch.stream_id is not None:
        return (patch.stream_id,)
    component = availability.component_for(PatchComponent.AUDIO)
    if component is None:
        return ()
    resolved = component.resolved_stream_id
    return () if resolved is None else (resolved,)


def presentation_ranges_for_asset(
    range_session: SourceRangeSession,
    asset_id: str,
) -> dict[tuple[str, str], TimeRange]:
    """Per-stream Source In/Out in Asset presentation time (Q1-A).

    Mirrors ``SourceRangeLibrary``: keyed by ``(asset_id, stream_id)`` and
    expressed in presentation time, exactly what ``PlacementComponent``
    expects. Streams without their own In/Out are simply absent and fall back
    to the placement's common range.
    """

    if not isinstance(range_session, SourceRangeSession):
        raise CoreError(
            ErrorCode.INVALID_OPERATION,
            "presentation ranges require a SourceRangeSession",
        )
    if not isinstance(asset_id, str) or not asset_id:
        raise CoreError(
            ErrorCode.INVALID_ASSET,
            "presentation ranges require a non-empty Asset ID",
        )
    result: dict[tuple[str, str], TimeRange] = {}
    for key, source_range in range_session.all_ranges().items():
        stored_asset_id, _ = key
        if stored_asset_id != asset_id:
            continue
        resolved = source_range.time_range
        if resolved is not None:
            result[key] = resolved
    return result


def resolved_placement_window(
    availability: SourceAvailability,
    *,
    has_video: bool,
) -> TimeRange | None:
    """The placement's default source window, resolved onto the edit grid.

    ``SourceAvailability.effective_range`` is the placement default
    (``TE-REQ-047``): an explicit Source Monitor In/Out when the user set one,
    otherwise the unique common presentation range. The two must be treated
    differently:

    * An explicit ``source_range`` is the user's exact intent and is returned
      unchanged; if it cannot produce edit-grid program boundaries Core rejects
      the placement (``Sequence / Program Model §15.5``, Workspace Lifecycle
      §29.8) instead of silently snapping it.
    * The *derived* common window has no user Out to preserve. A placement that
      includes a video component must land its Clip/video Element boundaries on
      the Project edit grid, so the window's duration is floored to the last
      whole edit frame (``movix.app._frame_time``). The window start is kept
      exactly, so the placed Clip never needs media past the requested window
      and never creates a program frame with no representable source sample. An
      audio-only placement keeps continuous exact audio time and is not
      quantized.

    ``None`` means no usable default window exists (no common range, or less
    than one whole edit frame).
    """

    if availability.source_range is not None:
        return availability.source_range
    common = availability.common_range
    if common is None or not has_video or availability.edit_rate is None:
        return common
    return align_window_to_edit_rate(common, edit_rate=availability.edit_rate)


def _placement_video_stream_id(
    session: TargetPatchSession,
    asset_id: str,
    availability: SourceAvailability,
) -> str | None:
    """The video stream for this placement, or ``None`` when it does not participate.

    Mirrors the AUDIO side: the component participates only when its patch exists
    and is enabled, so a disabled patch never places a component by accident.
    """

    patch = session.patch(asset_id, PatchComponent.VIDEO)
    if patch is None or not patch.enabled:
        return None
    if patch.stream_id is not None:
        return patch.stream_id
    component = availability.component_for(PatchComponent.VIDEO)
    return None if component is None else component.resolved_stream_id


def resolve_placement_plan(
    *,
    session: TargetPatchSession,
    asset: Asset,
    availability: SourceAvailability,
    range_session: SourceRangeSession,
    at: Time,
    track_id: str,
    clip_id: str,
    video_element_id: str | None,
    audio_element_ids: Mapping[str, str],
    name: str = "",
    canvas: ProgramCanvas | None = None,
    observation: object | None = None,
) -> PlacementPlan:
    """Resolve one session-driven composite placement, or reject it whole.

    The plan is frozen once (press time): ``clip_id``, ``video_element_id`` and
    ``audio_element_ids`` come from the app's identity owner and are reused by
    the transaction, retries and Undo/Redo replay. ``range_session`` supplies
    each stream's own presentation In/Out; only streams that lack one consume
    the placement default range, so a placement whose every participant has its
    own legal range never needs a common intersection. The default itself is the
    existing owner's ``SourceAvailability.effective_range`` (``TE-REQ-047``),
    never a second intersection policy. An invalid audio selection rejects the
    whole placement through ``validate_audio_request`` (a valid participant
    never hides an invalid selection entry), never a silently shrunk subset.
    """

    if not isinstance(asset, Asset):
        raise CoreError(ErrorCode.INVALID_ASSET, "Placement plan requires an Asset")
    selection = placement_audio_selection(session, asset.id, availability)
    video_stream_id = _placement_video_stream_id(session, asset.id, availability)
    video_transform: ClipTransform | None = None
    if canvas is not None and video_stream_id is not None:
        # The frame-size default is resolved here, once, from the same admitted
        # facts the picture uses: the caller's fresh observation when the
        # placement flow has one, else the project's persisted baseline.
        video_stream = asset.get_stream(video_stream_id)
        assert isinstance(video_stream, VideoStream)
        video_transform = placement_video_transform(
            canvas=canvas,
            asset=asset,
            stream=video_stream,
            observation=observation,
        )
    participants: list[str] = []
    if video_stream_id is not None:
        participants.append(video_stream_id)
    # ``resolve_participating_streams`` validates the whole request before any
    # component is built, so an invalid selection cannot place a subset.
    participants.extend(selection.resolve_participating_streams(asset))
    if not participants:
        raise CoreError(
            ErrorCode.INVALID_CLIP,
            "Placement requires at least one video or audio component",
            entity_id=asset.id,
        )
    per_stream_ranges = presentation_ranges_for_asset(range_session, asset.id)
    needs_default = any(
        (asset.id, stream_id) not in per_stream_ranges
        for stream_id in participants
    )
    default_range = (
        resolved_placement_window(
            availability,
            has_video=video_stream_id is not None,
        )
        if needs_default
        else None
    )
    if needs_default and default_range is None:
        raise CoreError(
            ErrorCode.INVALID_TIME_RANGE,
            "Placement has no usable default source range",
            entity_id=asset.id,
            details={"reason": "source_range_unavailable"},
        )
    return build_placement_plan(
        asset=asset,
        at=at,
        track_id=track_id,
        clip_id=clip_id,
        video_element_id=video_element_id,
        audio_element_ids=audio_element_ids,
        video_stream_id=video_stream_id,
        selection=selection,
        default_range=default_range,
        per_stream_ranges=per_stream_ranges,
        name=name,
        video_transform=video_transform,
    )


# ---------------------------------------------------------------------------
# Source-driven placement request (single target Track, frozen identity)
# ---------------------------------------------------------------------------


def single_placement_target(
    session: TargetPatchSession,
    asset_id: str,
) -> tuple[str | None, str | None]:
    """Resolve the one Media Track a composite placement lands on.

    Returns ``(track_id, blocker_reason)``. The single target is the enabled
    Video patch target when the video component participates, otherwise the
    enabled Audio patch target; an enabled Video and Audio patch that map to
    **different** tracks is a structured ``component_track_mismatch`` rather than
    an implicit split across two tracks ([Workspace Lifecycle §29.1]).
    """

    if not isinstance(session, TargetPatchSession):
        raise CoreError(
            ErrorCode.INVALID_OPERATION,
            "single_placement_target requires a TargetPatchSession",
        )
    if not isinstance(asset_id, str) or not asset_id:
        raise CoreError(
            ErrorCode.INVALID_ASSET,
            "single_placement_target requires a non-empty Asset ID",
        )
    video = session.patch(asset_id, PatchComponent.VIDEO)
    audio = session.patch(asset_id, PatchComponent.AUDIO)
    video_target = (
        video.target_track_id if video is not None and video.enabled else None
    )
    audio_target = (
        audio.target_track_id if audio is not None and audio.enabled else None
    )
    if (
        video_target is not None
        and audio_target is not None
        and video_target != audio_target
    ):
        return None, "component_track_mismatch"
    return (video_target if video_target is not None else audio_target), None


@dataclass(frozen=True, slots=True)
class PlacementRequest:
    """Frozen app plan for one Source-driven composite placement.

    Carries the resolved ordered components, the single Media target Track and
    the app-allocated Clip/Element identity so the command payload, its
    transaction, retries and Undo/Redo replay all reuse exactly these values.
    Identity is generated once by the app identity owner (:func:`plan_source_placement`)
    and is never derived from ``stream_id``; Core ``assemble_clip`` only validates
    it.
    """

    clip_id: str
    name: str
    track_id: str
    components: tuple[PlacementComponent, ...]
    primary_element_id: str

    def __post_init__(self) -> None:
        validate_entity_id(self.clip_id)
        validate_entity_id(self.track_id)
        validate_entity_id(self.primary_element_id)
        if not isinstance(self.name, str):
            raise CoreError(
                ErrorCode.INVALID_CLIP,
                "Placement request name must be a string",
            )
        components = tuple(self.components)
        if not components:
            raise CoreError(
                ErrorCode.INVALID_CLIP,
                "Placement request requires at least one component",
            )
        if any(not isinstance(item, PlacementComponent) for item in components):
            raise CoreError(
                ErrorCode.INVALID_CLIP,
                "Placement request components must be PlacementComponent values",
            )
        element_ids = [item.element_id for item in components]
        if len(set(element_ids)) != len(element_ids):
            raise CoreError(
                ErrorCode.DUPLICATE_ID,
                "Placement request components must not repeat an Element ID",
                details={"element_ids": sorted(element_ids)},
            )
        if self.primary_element_id not in set(element_ids):
            raise CoreError(
                ErrorCode.INVALID_CLIP,
                "primary_element_id must name one request component",
                entity_id=self.primary_element_id,
            )
        object.__setattr__(self, "components", components)

    @classmethod
    def from_plan(
        cls, plan: PlacementPlan
    ) -> "PlacementRequest":
        return cls(
            clip_id=plan.clip_id,
            name=plan.name,
            track_id=plan.track_id,
            components=plan.components,
            primary_element_id=plan.primary_element_id,
        )


# ---------------------------------------------------------------------------
# Session-driven placement resolution (Q1-A)
# ---------------------------------------------------------------------------


def plan_source_placement(
    *,
    session: TargetPatchSession,
    asset: Asset,
    availability: SourceAvailability,
    range_session: SourceRangeSession,
    at: Time,
    name: str = "",
    canvas: ProgramCanvas | None = None,
    observation: object | None = None,
) -> PlacementPlan:
    """Resolve one Source-driven placement and freeze its identity.

    This is the single app entry point for the four Source → Timeline commands:
    it reads the Q1-A ordered selection out of the one ``TargetPatchSession``
    owner, resolves the one Media target Track, allocates the Clip/Element
    identity once and returns a frozen plan. The four command payloads carry the
    resulting components so the commit, its retries and Undo/Redo replay cannot
    invent a new identity.
    """

    if not isinstance(asset, Asset):
        raise CoreError(
            ErrorCode.INVALID_ASSET,
            "Placement plan requires an Asset",
        )
    track_id, blocker = single_placement_target(session, asset.id)
    if blocker is not None:
        raise CoreError(
            ErrorCode.INVALID_OPERATION,
            "Video and audio patches must share one target Track",
            entity_id=asset.id,
            details={"reason": blocker},
        )
    if track_id is None:
        raise CoreError(
            ErrorCode.INVALID_OPERATION,
            "Placement has no resolved target Track",
            entity_id=asset.id,
            details={"reason": "patch_target_missing"},
        )
    return resolve_placement_plan(
        session=session,
        asset=asset,
        availability=availability,
        range_session=range_session,
        at=at,
        track_id=track_id,
        clip_id=str(uuid4()),
        video_element_id=str(uuid4()),
        audio_element_ids={
            stream_id: str(uuid4())
            for stream_id in stable_audio_candidates(asset)
        },
        name=name,
        canvas=canvas,
        observation=observation,
    )


def plan_source_placement_request(
    *,
    session: TargetPatchSession,
    asset: Asset,
    availability: SourceAvailability,
    range_session: SourceRangeSession,
    at: Time,
    name: str = "",
    canvas: ProgramCanvas | None = None,
    observation: object | None = None,
) -> PlacementRequest:
    """Frozen payload form of :func:`plan_source_placement`.

    ``canvas`` and ``observation`` are the two facts the frame-size default
    needs; the formal Source Monitor entry passes the Sequence canvas and its
    fresh media observation so a new video Clip is composed in the same
    transaction as its placement.
    """

    return PlacementRequest.from_plan(
        plan_source_placement(
            session=session,
            asset=asset,
            availability=availability,
            range_session=range_session,
            at=at,
            name=name,
            canvas=canvas,
            observation=observation,
        )
    )
