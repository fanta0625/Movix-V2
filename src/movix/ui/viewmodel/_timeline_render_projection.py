from __future__ import annotations

from dataclasses import dataclass, replace
from fractions import Fraction
from typing import Final

from movix.core import EntityId, Time, TimeRange

from .time_mapping import pixel_x_to_time
from .timeline import ClipKind, ClipView, TimelineViewModel, _format_time_label


TIMELINE_GUTTER_WIDTH: Final[int] = 128
_GRID_Z_ORDER: Final[int] = 0
_CLIP_Z_ORDER: Final[int] = 10
_LABEL_LIMIT: Final[int] = 80
_LINKED_PAIR_COMBINED_CUE: Final[str] = "combined_frame"
_LINKED_PAIR_QUIET_CUE: Final[str] = "quiet_marker"
_TIMELINE_RESOURCE_TOKENS: Final[frozenset[str]] = frozenset(
    {
        "pending",
        "match",
        "unverified",
        "changed",
        "missing",
        "offline",
        "unsupported",
        "observation_failed",
        "unbound",
        "binding_mismatch",
    }
)
_TIMELINE_RESOURCE_PLACEHOLDER_STYLES: Final[frozenset[str]] = frozenset(
    {"none", "pending", "unverified", "warning"}
)
_PLAYHEAD_THEME_TOKEN: Final[str] = "playhead"
_PLAYHEAD_Z_ORDER: Final[int] = 30
_PLAYHEAD_TEMPORAL_TOKENS: Final[frozenset[str]] = frozenset(
    {"before_eos", "at_eos", "after_eos"}
)
_DRAG_OVERLAY_MODE_TOKENS: Final[frozenset[str]] = frozenset(
    {"move", "trim_start", "trim_end"}
)
_DRAG_OVERLAY_STATE_TOKENS: Final[frozenset[str]] = frozenset({"active"})
_DRAG_OVERLAY_Z_ORDER: Final[int] = _CLIP_Z_ORDER + 15
_SELECTION_VISUAL_TOKENS: Final[frozenset[str]] = frozenset(
    {"selected", "primary", "linked_companion", "pair_highlight"}
)


@dataclass(frozen=True, slots=True)
class _PixelGeometry:
    x: Fraction
    y: Fraction
    width: Fraction
    height: Fraction


@dataclass(frozen=True, slots=True)
class _TimelineRenderRuler:
    geometry: _PixelGeometry
    label: str
    visual_kind: str
    theme_token: str
    visual_key: str
    z_order: int


@dataclass(frozen=True, slots=True)
class _TimelineRenderTrack:
    geometry: _PixelGeometry
    label: str
    visual_kind: str
    theme_token: str
    visual_key: str
    z_order: int


@dataclass(frozen=True, slots=True)
class _TimelineRenderTick:
    geometry: _PixelGeometry
    label: str
    visual_kind: str
    theme_token: str
    visual_key: str
    z_order: int


@dataclass(frozen=True, slots=True)
class _TimelineRenderClip:
    geometry: _PixelGeometry
    label: str
    visual_kind: str
    theme_token: str
    visual_key: str
    linked_pair_key: str | None
    member_role: str
    z_order: int


@dataclass(frozen=True, slots=True)
class _TimelineResourceVisual:
    """Leaf-safe resource state keyed only by an opaque clip visual key."""

    visual_key: str
    token: str
    placeholder_style: str
    status_text: str

    def __post_init__(self) -> None:
        _identity(self.visual_key, "resource visual_key")
        if self.token not in _TIMELINE_RESOURCE_TOKENS:
            raise ValueError("resource token is not supported")
        if self.placeholder_style not in _TIMELINE_RESOURCE_PLACEHOLDER_STYLES:
            raise ValueError("resource placeholder_style is not supported")
        normalized = _short_label(
            self.status_text,
            fallback="Media status unavailable",
        )
        if not normalized:
            raise ValueError("resource status_text must be non-empty")
        object.__setattr__(self, "status_text", normalized)


@dataclass(frozen=True, slots=True)
class _TimelineRenderPair:
    """Pure visual projection for one linked video/audio pair."""

    geometry: _PixelGeometry
    video_geometry: _PixelGeometry
    audio_geometry: _PixelGeometry
    visual_key: str
    video_visual_key: str
    audio_visual_key: str
    is_adjacent: bool
    pairing_cue: str
    z_order: int


@dataclass(frozen=True, slots=True)
class _TimelineSelectionVisualClip:
    """Leaf-safe selection tokens for one opaque clip visual key."""

    visual_key: str
    tokens: frozenset[str]

    def __post_init__(self) -> None:
        _identity(self.visual_key, "visual_key")
        object.__setattr__(
            self,
            "tokens",
            _selection_clip_tokens(self.tokens),
        )


@dataclass(frozen=True, slots=True)
class _TimelineSelectionVisualPair:
    """Leaf-safe selection tokens for one opaque linked-pair visual key."""

    pair_visual_key: str
    tokens: frozenset[str]

    def __post_init__(self) -> None:
        _identity(self.pair_visual_key, "pair_visual_key")
        object.__setattr__(
            self,
            "tokens",
            _selection_pair_tokens(self.tokens),
        )


@dataclass(frozen=True, slots=True)
class _TimelineSelectionVisual:
    """Immutable visual-only selection state safe to pass to a render leaf."""

    clips: tuple[_TimelineSelectionVisualClip, ...]
    pairs: tuple[_TimelineSelectionVisualPair, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.clips, tuple):
            raise TypeError("clips must be a tuple")
        if not isinstance(self.pairs, tuple):
            raise TypeError("pairs must be a tuple")
        if any(not isinstance(item, _TimelineSelectionVisualClip) for item in self.clips):
            raise TypeError("clips must contain _TimelineSelectionVisualClip values")
        if any(not isinstance(item, _TimelineSelectionVisualPair) for item in self.pairs):
            raise TypeError("pairs must contain _TimelineSelectionVisualPair values")
        clip_keys = tuple(item.visual_key for item in self.clips)
        pair_keys = tuple(item.pair_visual_key for item in self.pairs)
        if len(set(clip_keys)) != len(clip_keys):
            raise ValueError("clips must not contain duplicate visual keys")
        if len(set(pair_keys)) != len(pair_keys):
            raise ValueError("pairs must not contain duplicate pair visual keys")
        if sum("primary" in item.tokens for item in self.clips) > 1:
            raise ValueError("selection visual must contain at most one primary")


@dataclass(frozen=True, slots=True)
class _TimelineDragOverlayVisual:
    """Immutable visual-only geometry for one active drag member."""

    visual_key: str
    geometry: _PixelGeometry
    mode: str
    state: str
    z_order: int

    def __post_init__(self) -> None:
        _identity(self.visual_key, "visual_key")
        object.__setattr__(
            self,
            "geometry",
            _drag_overlay_geometry(self.geometry),
        )
        if type(self.mode) is not str or self.mode not in _DRAG_OVERLAY_MODE_TOKENS:
            raise ValueError("drag overlay mode is not supported")
        if type(self.state) is not str or self.state not in _DRAG_OVERLAY_STATE_TOKENS:
            raise ValueError("drag overlay state is not supported")
        if type(self.z_order) is not int or self.z_order < 0:
            raise ValueError("drag overlay z_order must be a non-negative integer")


@dataclass(frozen=True, slots=True)
class _TimelineDragOverlay:
    """Immutable visual-only drag state safe to pass to the render leaf."""

    clips: tuple[_TimelineDragOverlayVisual, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.clips, tuple):
            raise TypeError("clips must be a tuple")
        if any(
            not isinstance(item, _TimelineDragOverlayVisual)
            for item in self.clips
        ):
            raise TypeError(
                "clips must contain _TimelineDragOverlayVisual values"
            )
        visual_keys = tuple(item.visual_key for item in self.clips)
        if len(set(visual_keys)) != len(visual_keys):
            raise ValueError("drag overlay clips must not duplicate visual keys")
        if self.clips:
            modes = {item.mode for item in self.clips}
            states = {item.state for item in self.clips}
            z_orders = {item.z_order for item in self.clips}
            if len(modes) != 1 or len(states) != 1 or len(z_orders) != 1:
                raise ValueError(
                    "drag overlay clips must share mode, state, and z_order"
                )


@dataclass(frozen=True, slots=True)
class _TimelineViewportVisual:
    """Immutable scalar viewport state safe to pass to a render leaf."""

    logical_viewport_size: tuple[Fraction, Fraction]
    pixel_scroll_offset: tuple[Fraction, Fraction]
    scale_x: Fraction
    dpr: Fraction
    visible_scene_geometry: _PixelGeometry

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "logical_viewport_size",
            _scalar_pair(
                self.logical_viewport_size,
                "logical_viewport_size",
                non_negative=False,
            ),
        )
        object.__setattr__(
            self,
            "pixel_scroll_offset",
            _scalar_pair(
                self.pixel_scroll_offset,
                "pixel_scroll_offset",
                non_negative=True,
            ),
        )
        object.__setattr__(self, "scale_x", _positive_scalar(self.scale_x, "scale_x"))
        object.__setattr__(self, "dpr", _positive_scalar(self.dpr, "dpr"))
        geometry = self.visible_scene_geometry
        if not isinstance(geometry, _PixelGeometry):
            raise TypeError("visible_scene_geometry must be a _PixelGeometry")
        normalized_geometry = _PixelGeometry(
            x=_fraction_scalar(geometry.x, "visible_scene_geometry.x"),
            y=_fraction_scalar(geometry.y, "visible_scene_geometry.y"),
            width=_fraction_scalar(
                geometry.width,
                "visible_scene_geometry.width",
            ),
            height=_fraction_scalar(
                geometry.height,
                "visible_scene_geometry.height",
            ),
        )
        if normalized_geometry.x < 0 or normalized_geometry.y < 0:
            raise ValueError("visible_scene_geometry origin must not be negative")
        if normalized_geometry.width <= 0 or normalized_geometry.height <= 0:
            raise ValueError("visible_scene_geometry size must be positive")
        object.__setattr__(self, "visible_scene_geometry", normalized_geometry)

    @property
    def logical_width(self) -> Fraction:
        return self.logical_viewport_size[0]

    @property
    def logical_height(self) -> Fraction:
        return self.logical_viewport_size[1]

    @property
    def pixel_scroll_x(self) -> Fraction:
        return self.pixel_scroll_offset[0]

    @property
    def pixel_scroll_y(self) -> Fraction:
        return self.pixel_scroll_offset[1]


@dataclass(frozen=True, slots=True)
class _TimelineRenderPlayhead:
    """Leaf-only playhead visual projected from one per-tab runtime Time."""

    line_geometry: _PixelGeometry
    handle_geometry: _PixelGeometry
    label: str
    theme_token: str
    temporal_token: str
    z_order: int

    def __post_init__(self) -> None:
        if self.temporal_token not in _PLAYHEAD_TEMPORAL_TOKENS:
            raise ValueError("playhead temporal_token is not supported")


@dataclass(frozen=True, slots=True)
class _TimelineRenderSnapshot:
    content_width: Fraction
    content_height: Fraction
    playhead: _TimelineRenderPlayhead
    ruler: _TimelineRenderRuler
    tracks: tuple[_TimelineRenderTrack, ...]
    ticks: tuple[_TimelineRenderTick, ...]
    clips: tuple[_TimelineRenderClip, ...]
    pairs: tuple[_TimelineRenderPair, ...]
    resource_visuals: tuple[_TimelineResourceVisual, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.resource_visuals, tuple):
            raise TypeError("resource_visuals must be a tuple")
        if any(
            not isinstance(value, _TimelineResourceVisual)
            for value in self.resource_visuals
        ):
            raise TypeError(
                "resource_visuals must contain _TimelineResourceVisual values"
            )
        clip_keys = {clip.visual_key for clip in self.clips}
        media_keys = {
            clip.visual_key
            for clip in self.clips
            if clip.visual_kind != "text_clip"
        }
        resource_keys = tuple(value.visual_key for value in self.resource_visuals)
        if len(resource_keys) != len(set(resource_keys)):
            raise ValueError("resource_visuals must not contain duplicate keys")
        if set(resource_keys) != media_keys:
            raise ValueError(
                "resource_visuals must cover each MediaClip exactly once"
            )
        if any(value.visual_key not in clip_keys for value in self.resource_visuals):
            raise ValueError("resource visual key must belong to a rendered Clip")


@dataclass(frozen=True, slots=True)
class _TimelineViewportPayload:
    """Private, Qt-independent scalar state for one Timeline viewport."""

    horizontal_scale: Fraction
    offset: tuple[Fraction, Fraction]
    logical_viewport_size: tuple[Fraction, Fraction]
    normalized_dpr: Fraction
    visible_time_range: TimeRange

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "horizontal_scale",
            _positive_scalar(self.horizontal_scale, "horizontal_scale"),
        )
        object.__setattr__(
            self,
            "offset",
            _scalar_pair(self.offset, "offset", non_negative=True),
        )
        object.__setattr__(
            self,
            "logical_viewport_size",
            _scalar_pair(
                self.logical_viewport_size,
                "logical_viewport_size",
                non_negative=False,
            ),
        )
        object.__setattr__(
            self,
            "normalized_dpr",
            _positive_scalar(self.normalized_dpr, "normalized_dpr"),
        )
        if not isinstance(self.visible_time_range, TimeRange):
            raise TypeError("visible_time_range must be a TimeRange")

    @property
    def offset_x(self) -> Fraction:
        return self.offset[0]

    @property
    def offset_y(self) -> Fraction:
        return self.offset[1]

    @property
    def logical_width(self) -> Fraction:
        return self.logical_viewport_size[0]

    @property
    def logical_height(self) -> Fraction:
        return self.logical_viewport_size[1]

    @property
    def dpr(self) -> Fraction:
        return self.normalized_dpr


@dataclass(frozen=True, slots=True)
class _TimelineViewportProposal:
    """Private immutable proposal emitted by the Qt scalar adapter."""

    payload: _TimelineViewportPayload
    tab_id: str
    session_id: str
    runtime_id: str
    runtime_generation: int
    base_viewport_revision: int
    renderer_epoch: int
    render_generation: int

    @property
    def viewport(self) -> _TimelineViewportPayload:
        return self.payload


@dataclass(frozen=True, slots=True)
class _TimelineRenderEnvelope:
    """Private immutable payload accepted by one Timeline render consumer."""

    tab_id: str
    session_id: str
    runtime_id: str
    runtime_generation: int
    tab_revision: int
    session_revision: int
    project_revision: int
    runtime_revision: int
    selection_correlation: str
    renderer_epoch: int
    render_generation: int
    viewport_revision: int
    viewport: _TimelineViewportPayload
    viewport_visual: _TimelineViewportVisual
    snapshot: _TimelineRenderSnapshot
    selection_visual: _TimelineSelectionVisual
    drag_overlay: _TimelineDragOverlay

    @property
    def viewport_payload(self) -> _TimelineViewportPayload:
        return self.viewport


class _TimelineRenderProjection:
    """Own the private visual projection and its Qt-adapter resolver."""

    __slots__ = (
        "_clip_ids_by_visual_key",
        "_duration",
        "_edit_rate",
        "_playhead",
        "_pixels_per_second",
        "_snapshot",
        "_visual_keys_by_clip_id",
    )

    def __init__(
        self,
        view_model: TimelineViewModel,
        *,
        playhead: Time | None = None,
    ) -> None:
        if not isinstance(view_model, TimelineViewModel):
            raise TypeError("view_model must be a TimelineViewModel")
        self._pixels_per_second = view_model.pixels_per_second
        self._edit_rate = view_model.edit_rate
        self._duration = view_model.duration
        self._playhead = _validate_playhead(
            Time.zero() if playhead is None else playhead
        )
        self._clip_ids_by_visual_key: dict[str, EntityId] = {}
        self._visual_keys_by_clip_id: dict[EntityId, str] = {}
        self._snapshot = self._build_snapshot(view_model)

    @property
    def snapshot(self) -> _TimelineRenderSnapshot:
        return self._snapshot

    def _with_playhead(self, playhead: Time) -> _TimelineRenderProjection:
        resolved_playhead = _validate_playhead(playhead)
        if resolved_playhead == self._playhead:
            return self

        projection = object.__new__(type(self))
        projection._pixels_per_second = self._pixels_per_second
        projection._edit_rate = self._edit_rate
        projection._duration = self._duration
        projection._playhead = resolved_playhead
        projection._clip_ids_by_visual_key = dict(self._clip_ids_by_visual_key)
        projection._visual_keys_by_clip_id = dict(self._visual_keys_by_clip_id)
        projection._snapshot = replace(
            self._snapshot,
            playhead=_build_playhead_visual(
                resolved_playhead,
                duration=self._duration,
                pixels_per_second=self._pixels_per_second,
                content_height=self._snapshot.content_height,
                ruler_height=self._snapshot.ruler.geometry.height,
            ),
        )
        return projection

    def _with_resource_visuals(
        self,
        resource_visuals: tuple[_TimelineResourceVisual, ...],
    ) -> _TimelineRenderProjection:
        if not isinstance(resource_visuals, tuple):
            raise TypeError("resource_visuals must be a tuple")
        expected_keys = tuple(
            visual.visual_key for visual in self._snapshot.resource_visuals
        )
        actual_keys = tuple(visual.visual_key for visual in resource_visuals)
        if actual_keys != expected_keys:
            raise ValueError(
                "resource_visuals must preserve the current MediaClip visual scope"
            )
        projection = object.__new__(type(self))
        projection._pixels_per_second = self._pixels_per_second
        projection._edit_rate = self._edit_rate
        projection._duration = self._duration
        projection._playhead = self._playhead
        projection._clip_ids_by_visual_key = dict(self._clip_ids_by_visual_key)
        projection._visual_keys_by_clip_id = dict(self._visual_keys_by_clip_id)
        projection._snapshot = replace(
            self._snapshot,
            resource_visuals=resource_visuals,
        )
        return projection

    def _resolve_clip_id(self, visual_key: str) -> EntityId:
        if not isinstance(visual_key, str):
            raise TypeError("visual_key must be a string")
        try:
            return self._clip_ids_by_visual_key[visual_key]
        except KeyError as error:
            raise KeyError(f"Unknown Timeline visual key: {visual_key}") from error

    def _resolve_visual_key(self, clip_id: EntityId) -> str:
        if not isinstance(clip_id, str):
            raise TypeError("clip_id must be a string")
        try:
            return self._visual_keys_by_clip_id[clip_id]
        except KeyError as error:
            raise KeyError(f"Unknown Timeline clip id: {clip_id}") from error

    def _time_for_content_x(self, x: Fraction) -> Time:
        return pixel_x_to_time(
            x,
            pixels_per_second=self._pixels_per_second,
            edit_rate=self._edit_rate,
        )

    def _build_snapshot(
        self,
        view_model: TimelineViewModel,
    ) -> _TimelineRenderSnapshot:
        content_width = Fraction(view_model.content_width)
        content_height = Fraction(view_model.content_height)
        full_width = content_width + TIMELINE_GUTTER_WIDTH

        ruler = _TimelineRenderRuler(
            geometry=_PixelGeometry(
                Fraction(0),
                Fraction(0),
                full_width,
                Fraction(view_model.ruler_height),
            ),
            label=_short_label(
                view_model.timeline_name,
                fallback="Timeline",
                forbidden=(view_model.timeline_id,),
            ),
            visual_kind="ruler",
            theme_token="timeline_ruler",
            visual_key="ruler-00000000",
            z_order=_GRID_Z_ORDER,
        )

        tracks = tuple(
            _TimelineRenderTrack(
                geometry=_PixelGeometry(
                    Fraction(0),
                    Fraction(track.y),
                    full_width,
                    Fraction(track.height),
                ),
                label=_short_label(
                    track.name,
                    fallback=f"{track.kind.value.title()} track {track.index + 1}",
                    forbidden=(track.id,),
                ),
                visual_kind=f"{track.kind.value}_track",
                theme_token=(
                    "surface" if track.index % 2 == 0 else "elevated_surface"
                ),
                visual_key=f"track-{track.index:08d}",
                z_order=_GRID_Z_ORDER,
            )
            for track in view_model.tracks
        )

        ticks = tuple(
            _TimelineRenderTick(
                geometry=_PixelGeometry(
                    Fraction(tick.x),
                    Fraction(0),
                    Fraction(0),
                    content_height,
                ),
                label=_short_label(tick.label, fallback=""),
                visual_kind="tick",
                theme_token="timeline_grid",
                visual_key=f"tick-{index:08d}",
                z_order=_GRID_Z_ORDER,
            )
            for index, tick in enumerate(view_model.ticks)
        )

        pair_keys_by_link_id: dict[EntityId, str] = {}
        pair_members_by_key: dict[
            str, dict[str, tuple[ClipView, _TimelineRenderClip]]
        ] = {}
        clips: list[_TimelineRenderClip] = []
        for index, clip in enumerate(view_model.clips):
            visual_key = f"clip-{index:08d}"
            if clip.id in self._visual_keys_by_clip_id:
                raise ValueError(f"Timeline clip id is not unique: {clip.id}")
            self._clip_ids_by_visual_key[visual_key] = clip.id
            self._visual_keys_by_clip_id[clip.id] = visual_key

            linked_pair_key: str | None = None
            member_role = "none"
            if clip.is_linked and clip.av_link_id is not None:
                linked_pair_key = pair_keys_by_link_id.get(clip.av_link_id)
                if linked_pair_key is None:
                    linked_pair_key = f"pair-{index:08d}"
                    pair_keys_by_link_id[clip.av_link_id] = linked_pair_key
                member_role = _member_role(clip.track_kind.value)

            visual_kind = _clip_visual_kind(clip.kind, clip.track_kind.value)
            rendered_clip = _TimelineRenderClip(
                geometry=_PixelGeometry(
                    Fraction(clip.x),
                    Fraction(clip.y),
                    Fraction(clip.width),
                    Fraction(clip.height),
                ),
                label=_short_label(
                    clip.label,
                    fallback=f"{_clip_label_kind(visual_kind)} {index + 1}",
                    forbidden=(clip.id, clip.av_link_id or ""),
                ),
                visual_kind=visual_kind,
                theme_token=_clip_theme_token(visual_kind),
                visual_key=visual_key,
                linked_pair_key=linked_pair_key,
                member_role=member_role,
                z_order=_CLIP_Z_ORDER,
            )
            clips.append(rendered_clip)
            if linked_pair_key is not None:
                members = pair_members_by_key.setdefault(linked_pair_key, {})
                if member_role in members:
                    raise ValueError(
                        f"Timeline linked pair has duplicate {member_role} members"
                    )
                members[member_role] = (clip, rendered_clip)

        pairs: list[_TimelineRenderPair] = []
        for pair_key, members in sorted(pair_members_by_key.items()):
            pair = _build_render_pair(pair_key, members)
            if pair is not None:
                pairs.append(pair)

        resource_visuals = tuple(
            _make_timeline_resource_visual(
                clip.visual_key,
                token="pending",
                status_text="Checking media",
            )
            for clip in clips
            if clip.visual_kind != "text_clip"
        )

        return _TimelineRenderSnapshot(
            content_width=content_width,
            content_height=content_height,
            playhead=_build_playhead_visual(
                self._playhead,
                duration=view_model.duration,
                pixels_per_second=view_model.pixels_per_second,
                content_height=content_height,
                ruler_height=Fraction(view_model.ruler_height),
            ),
            ruler=ruler,
            tracks=tracks,
            ticks=ticks,
            clips=tuple(clips),
            pairs=tuple(pairs),
            resource_visuals=resource_visuals,
        )


def _build_render_pair(
    pair_key: str,
    members: dict[str, tuple[ClipView, _TimelineRenderClip]],
) -> _TimelineRenderPair | None:
    video_member = members.get("video")
    audio_member = members.get("audio")
    if video_member is None or audio_member is None:
        return None

    video_clip, video_render = video_member
    audio_clip, audio_render = audio_member
    if (
        video_clip.start != audio_clip.start
        or video_clip.duration != audio_clip.duration
    ):
        return None

    video_geometry = video_render.geometry
    audio_geometry = audio_render.geometry
    left = min(video_geometry.x, audio_geometry.x)
    top = min(video_geometry.y, audio_geometry.y)
    right = max(
        video_geometry.x + video_geometry.width,
        audio_geometry.x + audio_geometry.width,
    )
    bottom = max(
        video_geometry.y + video_geometry.height,
        audio_geometry.y + audio_geometry.height,
    )
    pair_geometry = _PixelGeometry(
        x=left,
        y=top,
        width=right - left,
        height=bottom - top,
    )
    is_adjacent = abs(video_clip.track_index - audio_clip.track_index) == 1
    return _TimelineRenderPair(
        geometry=pair_geometry,
        video_geometry=video_geometry,
        audio_geometry=audio_geometry,
        visual_key=pair_key,
        video_visual_key=video_render.visual_key,
        audio_visual_key=audio_render.visual_key,
        is_adjacent=is_adjacent,
        pairing_cue=(
            _LINKED_PAIR_COMBINED_CUE
            if is_adjacent
            else _LINKED_PAIR_QUIET_CUE
        ),
        z_order=_CLIP_Z_ORDER - 1,
    )


class _TimelineRenderProjectionOwner:
    """Own one private Timeline projection and its acceptance envelope."""

    __slots__ = (
        "_active",
        "_envelope",
        "_projection",
        "_render_generation",
        "_renderer_epoch",
        "_selection_identity",
        "_viewport_payload",
        "_viewport_revision",
        "_runtime_generation",
        "_runtime_id",
        "_session_id",
        "_tab_id",
    )

    def __init__(
        self,
        *,
        tab_id: str,
        session_id: str,
        runtime_id: str,
        runtime_generation: int,
    ) -> None:
        _identity(tab_id, "tab_id")
        _identity(session_id, "session_id")
        _identity(runtime_id, "runtime_id")
        _revision(runtime_generation, "runtime_generation")
        self._tab_id = tab_id
        self._session_id = session_id
        self._runtime_id = runtime_id
        self._runtime_generation = runtime_generation
        self._projection: _TimelineRenderProjection | None = None
        self._envelope: _TimelineRenderEnvelope | None = None
        self._renderer_epoch = 1
        self._render_generation = 0
        self._selection_identity: tuple[tuple[str, ...], str | None] | None = None
        self._viewport_payload = _default_viewport_payload()
        self._viewport_revision = 0
        self._active = True

    @property
    def projection(self) -> _TimelineRenderProjection | None:
        return self._projection

    @property
    def envelope(self) -> _TimelineRenderEnvelope | None:
        return self._envelope

    @property
    def renderer_epoch(self) -> int:
        return self._renderer_epoch

    @property
    def render_generation(self) -> int:
        return self._render_generation

    @property
    def viewport_payload(self) -> _TimelineViewportPayload:
        return self._viewport_payload

    @property
    def viewport_revision(self) -> int:
        return self._viewport_revision

    def publish_view_model(
        self,
        view_model: TimelineViewModel,
        *,
        playhead: Time | None = None,
        tab_id: str,
        session_id: str,
        runtime_id: str,
        runtime_generation: int,
        tab_revision: int,
        session_revision: int,
        project_revision: int,
        runtime_revision: int,
        selection_correlation: str,
        selected_clip_ids: tuple[str, ...],
        primary_clip_id: str | None,
        expected_renderer_epoch: int,
        expected_render_generation: int,
    ) -> _TimelineRenderEnvelope | None:
        if not isinstance(view_model, TimelineViewModel):
            raise TypeError("view_model must be a TimelineViewModel")
        try:
            resolved_playhead = _requested_playhead(playhead, self._projection)
        except ValueError:
            return None
        projection = _TimelineRenderProjection(
            view_model,
            playhead=resolved_playhead,
        )
        return self._publish(
            projection=projection,
            tab_id=tab_id,
            session_id=session_id,
            runtime_id=runtime_id,
            runtime_generation=runtime_generation,
            tab_revision=tab_revision,
            session_revision=session_revision,
            project_revision=project_revision,
            runtime_revision=runtime_revision,
            selection_correlation=selection_correlation,
            selected_clip_ids=selected_clip_ids,
            primary_clip_id=primary_clip_id,
            expected_renderer_epoch=expected_renderer_epoch,
            expected_render_generation=expected_render_generation,
        )

    def publish_viewport(
        self,
        payload: _TimelineViewportPayload,
        *,
        tab_id: str,
        session_id: str,
        runtime_id: str,
        runtime_generation: int,
        current_tab_id: str | None,
        base_viewport_revision: int,
        expected_renderer_epoch: int,
        expected_render_generation: int,
    ) -> _TimelineRenderEnvelope | None:
        if not isinstance(payload, _TimelineViewportPayload):
            raise TypeError("payload must be a _TimelineViewportPayload")
        if current_tab_id is not None and not isinstance(current_tab_id, str):
            raise TypeError("current_tab_id must be a string or None")
        for identity, name in (
            (tab_id, "tab_id"),
            (session_id, "session_id"),
            (runtime_id, "runtime_id"),
        ):
            _identity(identity, name)
        _revision(runtime_generation, "runtime_generation")
        _revision(base_viewport_revision, "base_viewport_revision")
        _revision(expected_renderer_epoch, "expected_renderer_epoch")
        _revision(expected_render_generation, "expected_render_generation")
        if (
            current_tab_id != self._tab_id
            or not self._acceptance_matches(
                tab_id=tab_id,
                session_id=session_id,
                runtime_id=runtime_id,
                runtime_generation=runtime_generation,
                expected_renderer_epoch=expected_renderer_epoch,
                expected_render_generation=expected_render_generation,
            )
            or base_viewport_revision != self._viewport_revision
            or self._envelope is None
        ):
            return None
        if payload == self._viewport_payload:
            return self._envelope

        current = self._envelope
        return self._publish(
            projection=self._projection,
            tab_id=current.tab_id,
            session_id=current.session_id,
            runtime_id=current.runtime_id,
            runtime_generation=current.runtime_generation,
            tab_revision=current.tab_revision,
            session_revision=current.session_revision,
            project_revision=current.project_revision,
            runtime_revision=current.runtime_revision,
            selection_correlation=current.selection_correlation,
            selected_clip_ids=(),
            primary_clip_id=None,
            opaque_selection=current.selection_visual,
            selection_identity=self._selection_identity,
            viewport_payload=payload,
            drag_overlay=current.drag_overlay,
            expected_renderer_epoch=expected_renderer_epoch,
            expected_render_generation=expected_render_generation,
        )

    def publish_drag_overlay(
        self,
        overlay: _TimelineDragOverlay,
        *,
        selection_visual: _TimelineSelectionVisual | None = None,
        selection_identity: tuple[tuple[str, ...], str | None] | None = None,
        expected_renderer_epoch: int,
        expected_render_generation: int,
    ) -> _TimelineRenderEnvelope | None:
        if not isinstance(overlay, _TimelineDragOverlay):
            raise TypeError("overlay must be a _TimelineDragOverlay")
        if selection_visual is not None and not isinstance(
            selection_visual, _TimelineSelectionVisual
        ):
            raise TypeError(
                "selection_visual must be a _TimelineSelectionVisual or None"
            )
        if selection_identity is not None:
            _selection_identity(selection_identity)
        _revision(expected_renderer_epoch, "expected_renderer_epoch")
        _revision(expected_render_generation, "expected_render_generation")
        current = self._envelope
        if (
            current is None
            or not self._acceptance_matches(
                tab_id=current.tab_id,
                session_id=current.session_id,
                runtime_id=current.runtime_id,
                runtime_generation=current.runtime_generation,
                expected_renderer_epoch=expected_renderer_epoch,
                expected_render_generation=expected_render_generation,
            )
        ):
            return None
        next_selection = (
            current.selection_visual
            if selection_visual is None
            else selection_visual
        )
        next_selection_identity = (
            self._selection_identity
            if selection_identity is None
            else selection_identity
        )
        if (
            overlay == current.drag_overlay
            and next_selection is current.selection_visual
            and next_selection_identity == self._selection_identity
        ):
            return current
        return self._publish(
            projection=self._projection,
            tab_id=current.tab_id,
            session_id=current.session_id,
            runtime_id=current.runtime_id,
            runtime_generation=current.runtime_generation,
            tab_revision=current.tab_revision,
            session_revision=current.session_revision,
            project_revision=current.project_revision,
            runtime_revision=current.runtime_revision,
            selection_correlation=current.selection_correlation,
            selected_clip_ids=(),
            primary_clip_id=None,
            opaque_selection=next_selection,
            selection_identity=next_selection_identity,
            viewport_payload=current.viewport,
            drag_overlay=overlay,
            allow_selection_identity_change=selection_identity is not None,
            expected_renderer_epoch=expected_renderer_epoch,
            expected_render_generation=expected_render_generation,
        )

    def publish_selection(
        self,
        *,
        playhead: Time | None = None,
        tab_id: str,
        session_id: str,
        runtime_id: str,
        runtime_generation: int,
        tab_revision: int,
        session_revision: int,
        project_revision: int,
        runtime_revision: int,
        selection_correlation: str,
        selected_clip_ids: tuple[str, ...],
        primary_clip_id: str | None,
        expected_renderer_epoch: int,
        expected_render_generation: int,
    ) -> _TimelineRenderEnvelope | None:
        projection = self._projection
        if projection is None:
            return None
        try:
            projection = projection._with_playhead(
                _requested_playhead(playhead, projection)
            )
        except ValueError:
            return None
        return self._publish(
            projection=projection,
            tab_id=tab_id,
            session_id=session_id,
            runtime_id=runtime_id,
            runtime_generation=runtime_generation,
            tab_revision=tab_revision,
            session_revision=session_revision,
            project_revision=project_revision,
            runtime_revision=runtime_revision,
            selection_correlation=selection_correlation,
            selected_clip_ids=selected_clip_ids,
            primary_clip_id=primary_clip_id,
            drag_overlay=(
                self._envelope.drag_overlay
                if self._envelope is not None
                else _TimelineDragOverlay(())
            ),
            expected_renderer_epoch=expected_renderer_epoch,
            expected_render_generation=expected_render_generation,
        )

    def publish_resource_visuals(
        self,
        resource_visuals: tuple[_TimelineResourceVisual, ...],
        *,
        expected_renderer_epoch: int,
        expected_render_generation: int,
    ) -> _TimelineRenderEnvelope | None:
        """Publish accepted Timeline resource visuals through the private gate."""

        if not isinstance(resource_visuals, tuple):
            raise TypeError("resource_visuals must be a tuple")
        current = self._envelope
        if current is None or not self._acceptance_matches(
            tab_id=current.tab_id,
            session_id=current.session_id,
            runtime_id=current.runtime_id,
            runtime_generation=current.runtime_generation,
            expected_renderer_epoch=expected_renderer_epoch,
            expected_render_generation=expected_render_generation,
        ):
            return None
        if self._projection is None:
            return None
        if resource_visuals == current.snapshot.resource_visuals:
            return current
        projection = self._projection._with_resource_visuals(resource_visuals)
        return self._publish(
            projection=projection,
            tab_id=current.tab_id,
            session_id=current.session_id,
            runtime_id=current.runtime_id,
            runtime_generation=current.runtime_generation,
            tab_revision=current.tab_revision,
            session_revision=current.session_revision,
            project_revision=current.project_revision,
            runtime_revision=current.runtime_revision,
            selection_correlation=current.selection_correlation,
            selected_clip_ids=(),
            primary_clip_id=None,
            opaque_selection=current.selection_visual,
            selection_identity=self._selection_identity,
            viewport_payload=current.viewport,
            drag_overlay=current.drag_overlay,
            expected_renderer_epoch=expected_renderer_epoch,
            expected_render_generation=expected_render_generation,
        )

    def revoke(self) -> None:
        if not self._active:
            return
        self._active = False
        self._renderer_epoch += 1
        self._render_generation += 1
        self._projection = None
        self._envelope = None
        self._selection_identity = None

    def accepts(self, envelope: _TimelineRenderEnvelope) -> bool:
        return (
            self._active
            and self._envelope is envelope
            and envelope.renderer_epoch == self._renderer_epoch
            and envelope.render_generation == self._render_generation
        )

    def _publish(
        self,
        *,
        projection: _TimelineRenderProjection | None,
        tab_id: str,
        session_id: str,
        runtime_id: str,
        runtime_generation: int,
        tab_revision: int,
        session_revision: int,
        project_revision: int,
        runtime_revision: int,
        selection_correlation: str,
        selected_clip_ids: tuple[str, ...],
        primary_clip_id: str | None,
        opaque_selection: _TimelineSelectionVisual | None = None,
        selection_identity: tuple[tuple[str, ...], str | None] | None = None,
        viewport_payload: _TimelineViewportPayload | None = None,
        drag_overlay: _TimelineDragOverlay | None = None,
        allow_selection_identity_change: bool = False,
        expected_renderer_epoch: int,
        expected_render_generation: int,
    ) -> _TimelineRenderEnvelope | None:
        for identity, name in (
            (tab_id, "tab_id"),
            (session_id, "session_id"),
            (runtime_id, "runtime_id"),
            (selection_correlation, "selection_correlation"),
        ):
            _identity(identity, name)
        for revision, name in (
            (runtime_generation, "runtime_generation"),
            (tab_revision, "tab_revision"),
            (session_revision, "session_revision"),
            (project_revision, "project_revision"),
            (runtime_revision, "runtime_revision"),
            (expected_renderer_epoch, "expected_renderer_epoch"),
            (expected_render_generation, "expected_render_generation"),
        ):
            _revision(revision, name)

        if (
            not self._active
            or (tab_id, session_id, runtime_id, runtime_generation)
            != (
                self._tab_id,
                self._session_id,
                self._runtime_id,
                self._runtime_generation,
            )
            or expected_renderer_epoch != self._renderer_epoch
            or expected_render_generation != self._render_generation
        ):
            return None

        if projection is None:
            return None
        if opaque_selection is None:
            selection = _selection_visual(
                projection,
                selected_clip_ids=selected_clip_ids,
                primary_clip_id=primary_clip_id,
            )
            if selection is not None:
                selection_identity = (selected_clip_ids, primary_clip_id)
        else:
            selection = opaque_selection
        if selection is None:
            return None
        if selection_identity is None:
            return None

        if drag_overlay is None:
            drag_overlay = _TimelineDragOverlay(())
        elif not isinstance(drag_overlay, _TimelineDragOverlay):
            raise TypeError("drag_overlay must be a _TimelineDragOverlay")
        render_visual_keys = {
            clip.visual_key for clip in projection.snapshot.clips
        }
        if any(
            item.visual_key not in render_visual_keys
            for item in drag_overlay.clips
        ):
            return None

        current = self._envelope
        next_viewport = (
            self._viewport_payload
            if viewport_payload is None
            else viewport_payload
        )
        if not isinstance(next_viewport, _TimelineViewportPayload):
            raise TypeError("viewport_payload must be a _TimelineViewportPayload")
        next_viewport_visual = (
            current.viewport_visual
            if current is not None and next_viewport == current.viewport
            else _build_viewport_visual(next_viewport)
        )
        next_viewport_revision = self._viewport_revision + int(
            next_viewport != self._viewport_payload
        )

        if current is not None:
            for value, previous in (
                (tab_revision, current.tab_revision),
                (session_revision, current.session_revision),
                (project_revision, current.project_revision),
                (runtime_revision, current.runtime_revision),
            ):
                if value < previous:
                    return None
            if selection_correlation == current.selection_correlation:
                if (
                    not allow_selection_identity_change
                    and selection_identity != self._selection_identity
                ):
                    return None
            elif runtime_revision == current.runtime_revision:
                return None

        envelope = _TimelineRenderEnvelope(
            tab_id=tab_id,
            session_id=session_id,
            runtime_id=runtime_id,
            runtime_generation=runtime_generation,
            tab_revision=tab_revision,
            session_revision=session_revision,
            project_revision=project_revision,
            runtime_revision=runtime_revision,
            selection_correlation=selection_correlation,
            renderer_epoch=self._renderer_epoch,
            render_generation=self._render_generation + 1,
            viewport_revision=next_viewport_revision,
            viewport=next_viewport,
            viewport_visual=next_viewport_visual,
            snapshot=projection.snapshot,
            selection_visual=selection,
            drag_overlay=drag_overlay,
        )
        self._projection = projection
        self._envelope = envelope
        self._render_generation = envelope.render_generation
        self._selection_identity = selection_identity
        self._viewport_payload = next_viewport
        self._viewport_revision = next_viewport_revision
        return envelope

    def _acceptance_matches(
        self,
        *,
        tab_id: str,
        session_id: str,
        runtime_id: str,
        runtime_generation: int,
        expected_renderer_epoch: int,
        expected_render_generation: int,
    ) -> bool:
        return (
            self._active
            and (tab_id, session_id, runtime_id, runtime_generation)
            == (
                self._tab_id,
                self._session_id,
                self._runtime_id,
                self._runtime_generation,
            )
            and expected_renderer_epoch == self._renderer_epoch
            and expected_render_generation == self._render_generation
        )


def _selection_visual(
    projection: _TimelineRenderProjection,
    *,
    selected_clip_ids: tuple[str, ...],
    primary_clip_id: str | None,
) -> _TimelineSelectionVisual | None:
    if not isinstance(selected_clip_ids, tuple):
        raise TypeError("selected_clip_ids must be a tuple")
    if any(not isinstance(clip_id, str) for clip_id in selected_clip_ids):
        raise TypeError("selected_clip_ids must contain strings")
    if len(set(selected_clip_ids)) != len(selected_clip_ids):
        raise ValueError("selected_clip_ids must not contain duplicates")
    if primary_clip_id is not None and not isinstance(primary_clip_id, str):
        raise TypeError("primary_clip_id must be a string or None")
    if primary_clip_id is not None and primary_clip_id not in selected_clip_ids:
        return None

    clips_by_visual_key = {
        clip.visual_key: clip for clip in projection.snapshot.clips
    }
    direct_clip_keys: set[str] = set()
    selected_pair_keys: set[str] = set()
    for clip_id in selected_clip_ids:
        try:
            visual_key = projection._resolve_visual_key(clip_id)
        except KeyError:
            return None
        direct_clip_keys.add(visual_key)
        linked_pair_key = clips_by_visual_key[visual_key].linked_pair_key
        if linked_pair_key is not None:
            selected_pair_keys.add(linked_pair_key)

    primary_clip_key = (
        None
        if primary_clip_id is None
        else projection._resolve_visual_key(primary_clip_id)
    )
    companion_visual_keys: set[str] = set()
    pair_members_by_key: dict[str, tuple[str, ...]] = {}
    for pair in projection.snapshot.pairs:
        pair_members_by_key[pair.visual_key] = (
            pair.video_visual_key,
            pair.audio_visual_key,
        )
    for rendered_clip in projection.snapshot.clips:
        pair_key = rendered_clip.linked_pair_key
        if pair_key is None or pair_key not in selected_pair_keys:
            continue
        pair_members = pair_members_by_key.get(pair_key)
        if pair_members is None:
            pair_members = tuple(
                item.visual_key
                for item in projection.snapshot.clips
                if item.linked_pair_key == pair_key
            )
        companion_visual_keys.update(
            member_key
            for member_key in pair_members
            if member_key not in direct_clip_keys
        )

    clip_visuals = tuple(
        _TimelineSelectionVisualClip(
            visual_key=rendered_clip.visual_key,
            tokens=frozenset(
                token
                for token, enabled in (
                    ("selected", rendered_clip.visual_key in direct_clip_keys),
                    ("primary", rendered_clip.visual_key == primary_clip_key),
                    (
                        "linked_companion",
                        rendered_clip.visual_key in companion_visual_keys,
                    ),
                )
                if enabled
            ),
        )
        for rendered_clip in projection.snapshot.clips
        if (
            rendered_clip.visual_key in direct_clip_keys
            or rendered_clip.visual_key in companion_visual_keys
        )
    )
    pair_visual_keys = {pair.visual_key for pair in projection.snapshot.pairs}
    pair_visuals = tuple(
        _TimelineSelectionVisualPair(
            pair_visual_key=pair.visual_key,
            tokens=frozenset({"pair_highlight"}),
        )
        for pair in projection.snapshot.pairs
        if pair.visual_key in (selected_pair_keys & pair_visual_keys)
    )
    return _TimelineSelectionVisual(
        clips=clip_visuals,
        pairs=pair_visuals,
    )


def _requested_playhead(
    playhead: Time | None,
    current_projection: _TimelineRenderProjection | None,
) -> Time:
    if playhead is None:
        return (
            Time.zero()
            if current_projection is None
            else current_projection._playhead
        )
    return _validate_playhead(playhead)


def _validate_playhead(playhead: Time) -> Time:
    if not isinstance(playhead, Time):
        raise TypeError("playhead must be a Time")
    if playhead < Time.zero():
        raise ValueError("playhead must not be negative")
    return playhead


def _build_playhead_visual(
    playhead: Time,
    *,
    duration: Time,
    pixels_per_second: int,
    content_height: Fraction,
    ruler_height: Fraction,
) -> _TimelineRenderPlayhead:
    temporal_token = (
        "before_eos"
        if playhead < duration
        else "at_eos"
        if playhead == duration
        else "after_eos"
    )
    x = playhead.to_fraction() * pixels_per_second
    return _TimelineRenderPlayhead(
        line_geometry=_PixelGeometry(
            x=x,
            y=Fraction(0),
            width=Fraction(2),
            height=content_height,
        ),
        handle_geometry=_PixelGeometry(
            x=x - Fraction(6),
            y=Fraction(0),
            width=Fraction(12),
            height=min(Fraction(12), max(Fraction(1), ruler_height)),
        ),
        label=_format_time_label(playhead),
        theme_token=_PLAYHEAD_THEME_TOKEN,
        temporal_token=temporal_token,
        z_order=_PLAYHEAD_Z_ORDER,
    )


def _selection_token_set(value: object, name: str) -> frozenset[str]:
    if not isinstance(value, frozenset):
        raise TypeError(f"{name} must be a frozenset")
    if any(type(token) is not str for token in value):
        raise TypeError(f"{name} must contain strings")
    if not value:
        raise ValueError(f"{name} must not be empty")
    unknown = value - _SELECTION_VISUAL_TOKENS
    if unknown:
        raise ValueError(f"{name} contains unsupported tokens: {sorted(unknown)}")
    return value


def _drag_overlay_geometry(value: object) -> _PixelGeometry:
    if not isinstance(value, _PixelGeometry):
        raise TypeError("drag overlay geometry must be a _PixelGeometry")
    geometry = _PixelGeometry(
        x=_fraction_scalar(value.x, "drag overlay geometry.x"),
        y=_fraction_scalar(value.y, "drag overlay geometry.y"),
        width=_fraction_scalar(value.width, "drag overlay geometry.width"),
        height=_fraction_scalar(value.height, "drag overlay geometry.height"),
    )
    if geometry.width <= 0 or geometry.height <= 0:
        raise ValueError("drag overlay geometry must have positive size")
    return geometry


def _selection_clip_tokens(value: object) -> frozenset[str]:
    tokens = _selection_token_set(value, "clip selection tokens")
    if "pair_highlight" in tokens:
        raise ValueError("pair_highlight is only valid for pair selection visuals")
    if "linked_companion" in tokens and len(tokens) != 1:
        raise ValueError("linked_companion cannot be combined with direct selection")
    if "primary" in tokens and "selected" not in tokens:
        raise ValueError("primary requires selected")
    return tokens


def _selection_pair_tokens(value: object) -> frozenset[str]:
    tokens = _selection_token_set(value, "pair selection tokens")
    if tokens != frozenset({"pair_highlight"}):
        raise ValueError("pair selection tokens must be pair_highlight only")
    return tokens


def _selection_identity(
    value: object,
) -> tuple[tuple[str, ...], str | None]:
    if not isinstance(value, tuple) or len(value) != 2:
        raise TypeError("selection_identity must be a two-value tuple")
    selected_clip_ids, primary_clip_id = value
    if not isinstance(selected_clip_ids, tuple):
        raise TypeError("selection_identity clip ids must be a tuple")
    if any(type(clip_id) is not str for clip_id in selected_clip_ids):
        raise TypeError("selection_identity clip ids must contain strings")
    if len(set(selected_clip_ids)) != len(selected_clip_ids):
        raise ValueError("selection_identity clip ids must not duplicate")
    if primary_clip_id is not None and type(primary_clip_id) is not str:
        raise TypeError("selection_identity primary must be a string or None")
    if primary_clip_id is not None and primary_clip_id not in selected_clip_ids:
        raise ValueError("selection_identity primary must be selected")
    return selected_clip_ids, primary_clip_id


def _identity(value: str, name: str) -> None:
    if not isinstance(value, str):
        raise TypeError(f"{name} must be a string")
    if not value:
        raise ValueError(f"{name} must not be empty")


def _positive_scalar(value: object, name: str) -> Fraction:
    scalar = _fraction_scalar(value, name)
    if scalar <= 0:
        raise ValueError(f"{name} must be greater than zero")
    return scalar


def _fraction_scalar(value: object, name: str) -> Fraction:
    if isinstance(value, bool) or not isinstance(value, (int, Fraction)):
        raise TypeError(f"{name} must be an integer or Fraction")
    return Fraction(value)


def _scalar_pair(
    value: object,
    name: str,
    *,
    non_negative: bool,
) -> tuple[Fraction, Fraction]:
    if not isinstance(value, tuple) or len(value) != 2:
        raise TypeError(f"{name} must be a two-value tuple")
    pair = (
        _fraction_scalar(value[0], f"{name}[0]"),
        _fraction_scalar(value[1], f"{name}[1]"),
    )
    if non_negative and any(item < 0 for item in pair):
        raise ValueError(f"{name} must not contain negative values")
    if not non_negative and any(item <= 0 for item in pair):
        raise ValueError(f"{name} must contain positive values")
    return pair


def _default_viewport_payload() -> _TimelineViewportPayload:
    return _TimelineViewportPayload(
        horizontal_scale=Fraction(1, 1),
        offset=(Fraction(0, 1), Fraction(0, 1)),
        logical_viewport_size=(Fraction(1, 1), Fraction(1, 1)),
        normalized_dpr=Fraction(1, 1),
        visible_time_range=TimeRange(Time.zero(), Time.seconds(1)),
    )


def _build_viewport_visual(
    payload: _TimelineViewportPayload,
) -> _TimelineViewportVisual:
    if not isinstance(payload, _TimelineViewportPayload):
        raise TypeError("payload must be a _TimelineViewportPayload")
    return _TimelineViewportVisual(
        logical_viewport_size=payload.logical_viewport_size,
        pixel_scroll_offset=(
            payload.offset_x * payload.horizontal_scale,
            payload.offset_y,
        ),
        scale_x=payload.horizontal_scale,
        dpr=payload.normalized_dpr,
        visible_scene_geometry=_PixelGeometry(
            x=payload.offset_x,
            y=payload.offset_y,
            width=payload.logical_width / payload.horizontal_scale,
            height=payload.logical_height,
        ),
    )


def _revision(value: int, name: str) -> None:
    if type(value) is not int:
        raise TypeError(f"{name} must be an integer")
    if value < 0:
        raise ValueError(f"{name} must not be negative")


def _clip_visual_kind(clip_kind: ClipKind, track_kind: str) -> str:
    if clip_kind is ClipKind.TEXT:
        return "text_clip"
    if track_kind == "audio":
        return "audio_clip"
    return "video_clip"


def _clip_theme_token(visual_kind: str) -> str:
    if visual_kind == "text_clip":
        return "accent"
    if visual_kind == "audio_clip":
        return "audio_clip"
    return "video_clip"


def _clip_label_kind(visual_kind: str) -> str:
    return visual_kind.removesuffix("_clip").title() + " clip"


def _member_role(track_kind: str) -> str:
    if track_kind in {"video", "audio"}:
        return track_kind
    return "member"


def _make_timeline_resource_visual(
    visual_key: str,
    *,
    token: str,
    status_text: str,
) -> _TimelineResourceVisual:
    return _TimelineResourceVisual(
        visual_key=visual_key,
        token=token,
        placeholder_style=_resource_placeholder_style(token),
        status_text=status_text,
    )


def _resource_placeholder_style(token: str) -> str:
    if token == "pending":
        return "pending"
    if token == "match":
        return "none"
    if token == "unverified":
        return "unverified"
    if token in _TIMELINE_RESOURCE_TOKENS:
        return "warning"
    raise ValueError("resource token is not supported")


def _short_label(
    value: str,
    *,
    fallback: str,
    forbidden: tuple[str, ...] = (),
) -> str:
    if not isinstance(value, str):
        return fallback
    normalized = " ".join(value.split())
    if (
        not normalized
        or normalized in forbidden
        or _looks_like_external_location(normalized)
    ):
        normalized = fallback
    if len(normalized) <= _LABEL_LIMIT:
        return normalized
    return normalized[: _LABEL_LIMIT - 3].rstrip() + "..."


def _looks_like_external_location(value: str) -> bool:
    return (
        "://" in value
        or value.startswith(("/", "\\"))
        or (len(value) >= 3 and value[1] == ":" and value[2] in "/\\")
    )


__all__: list[str] = []
