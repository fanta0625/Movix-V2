from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from typing import Final

from movix.core import EntityId, FrameRate, Time

from .time_mapping import pixel_x_to_time
from .timeline import ClipKind, TimelineViewModel


TIMELINE_GUTTER_WIDTH: Final[int] = 128
_GRID_Z_ORDER: Final[int] = 0
_CLIP_Z_ORDER: Final[int] = 10
_LABEL_LIMIT: Final[int] = 80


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
class _TimelineRenderSnapshot:
    content_width: Fraction
    content_height: Fraction
    ruler: _TimelineRenderRuler
    tracks: tuple[_TimelineRenderTrack, ...]
    ticks: tuple[_TimelineRenderTick, ...]
    clips: tuple[_TimelineRenderClip, ...]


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
    snapshot: _TimelineRenderSnapshot
    selected_visual_keys: tuple[str, ...]
    primary_visual_key: str | None
    selected_linked_pair_keys: tuple[str, ...]


class _TimelineRenderProjection:
    """Own the private visual projection and its Qt-adapter resolver."""

    __slots__ = (
        "_clip_ids_by_visual_key",
        "_edit_rate",
        "_pixels_per_second",
        "_snapshot",
        "_visual_keys_by_clip_id",
    )

    def __init__(self, view_model: TimelineViewModel) -> None:
        if not isinstance(view_model, TimelineViewModel):
            raise TypeError("view_model must be a TimelineViewModel")
        self._pixels_per_second = view_model.pixels_per_second
        self._edit_rate = view_model.edit_rate
        self._clip_ids_by_visual_key: dict[str, EntityId] = {}
        self._visual_keys_by_clip_id: dict[EntityId, str] = {}
        self._snapshot = self._build_snapshot(view_model)

    @property
    def snapshot(self) -> _TimelineRenderSnapshot:
        return self._snapshot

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
            clips.append(
                _TimelineRenderClip(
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
            )

        return _TimelineRenderSnapshot(
            content_width=content_width,
            content_height=content_height,
            ruler=ruler,
            tracks=tracks,
            ticks=ticks,
            clips=tuple(clips),
        )


class _TimelineRenderProjectionOwner:
    """Own one private Timeline projection and its acceptance envelope."""

    __slots__ = (
        "_active",
        "_envelope",
        "_projection",
        "_render_generation",
        "_renderer_epoch",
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

    def publish_view_model(
        self,
        view_model: TimelineViewModel,
        *,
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
        projection = _TimelineRenderProjection(view_model)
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

    def publish_selection(
        self,
        *,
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

    def revoke(self) -> None:
        if not self._active:
            return
        self._active = False
        self._renderer_epoch += 1
        self._render_generation += 1
        self._projection = None
        self._envelope = None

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
        projection: _TimelineRenderProjection,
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

        selection = _selection_payload(
            projection,
            selected_clip_ids=selected_clip_ids,
            primary_clip_id=primary_clip_id,
        )
        if selection is None:
            return None
        selected_visual_keys, primary_visual_key, linked_pair_keys = selection

        current = self._envelope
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
                    selected_visual_keys != current.selected_visual_keys
                    or primary_visual_key != current.primary_visual_key
                    or linked_pair_keys != current.selected_linked_pair_keys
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
            snapshot=projection.snapshot,
            selected_visual_keys=selected_visual_keys,
            primary_visual_key=primary_visual_key,
            selected_linked_pair_keys=linked_pair_keys,
        )
        self._projection = projection
        self._envelope = envelope
        self._render_generation = envelope.render_generation
        return envelope


def _selection_payload(
    projection: _TimelineRenderProjection,
    *,
    selected_clip_ids: tuple[str, ...],
    primary_clip_id: str | None,
) -> tuple[tuple[str, ...], str | None, tuple[str, ...]] | None:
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
    selected_visual_keys: list[str] = []
    linked_pair_keys: list[str] = []
    for clip_id in selected_clip_ids:
        try:
            visual_key = projection._resolve_visual_key(clip_id)
        except KeyError:
            return None
        selected_visual_keys.append(visual_key)
        linked_pair_key = clips_by_visual_key[visual_key].linked_pair_key
        if linked_pair_key is not None and linked_pair_key not in linked_pair_keys:
            linked_pair_keys.append(linked_pair_key)

    primary_visual_key = (
        None
        if primary_clip_id is None
        else projection._resolve_visual_key(primary_clip_id)
    )
    return (
        tuple(selected_visual_keys),
        primary_visual_key,
        tuple(linked_pair_keys),
    )


def _identity(value: str, name: str) -> None:
    if not isinstance(value, str):
        raise TypeError(f"{name} must be a string")
    if not value:
        raise ValueError(f"{name} must not be empty")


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
