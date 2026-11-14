"""Immutable Timeline projection consumed by the Qt renderer.

Owner: ``movix.ui.viewmodel`` (pure Python, no PySide6). This module projects
the Core Project graph into an immutable envelope the QML renderer and the
pure render projection consume: ``Timeline`` -> ``Track`` -> ``Clip`` ->
``Element``. There is no second model.

For a composite Timeline every ``Clip`` projects to exactly one ``ClipView``
and therefore to one visible card, regardless of how many Video/Audio/Subtitle
elements it owns. The projected element identities are carried on the view so
element-level intents (media sampling, detach) never re-derive them from track
order, stream identity or clip id.

Project timing stays exact ``Time``/``TimeRange``; no float is introduced.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from fractions import Fraction

from movix.core import (
    CaptionCue,
    EntityId,
    FrameRate,
    Time,
    Timeline,
    TrackKind,
    transition_required_handles,
)
from movix.core._clip import (
    AudioElement,
    Clip,
    VideoElement,
)
from movix.core.enums import ElementKind


class ClipKind(str, Enum):
    """Closed Clip card classification (captions are Track-held cues)."""

    MEDIA = "media"


# Stable Timeline visual hierarchy, expressed as offsets from the caller's
# standard Track height so a non-default render baseline keeps its geometry
# meaningful. At the product standard of 64 logical px this yields the
# agreed 80/64/56/48 px lanes: main Media, secondary Media with a Video
# Element, audio-only or empty secondary Media, and Subtitle.
_TRACK_HEIGHT_MAIN_MEDIA_OFFSET = 16
_TRACK_HEIGHT_AUDIO_MEDIA_OFFSET = -8
_TRACK_HEIGHT_CAPTION_OFFSET = -16

# Closed presentation lane classification. It is derived from the Track kind and
# its Element content by this module only; QML and Qt consume the projected
# ``TrackView.lane_group`` and never re-derive it from pixels or Core objects.
_LANE_GROUP_VIDEO = "video"
_LANE_GROUP_AUDIO = "audio"
_LANE_GROUP_GRAPHICS = "graphics"
_LANE_GROUP_CAPTION = "caption"

# One cue rectangle is inset inside its own lane so adjacent Caption Tracks keep
# a visible gap; the same inset is reused by hit testing, so the leaf and the
# adapter always agree on the cue's vertical extent.
_CAPTION_CUE_VERTICAL_INSET = 6

# A Clip card always keeps its own name readable at the top. Clip-owned effect
# bars and Timeline transitions are overlay rectangles inside the card, so they
# start below this band instead of painting over the label.
_CLIP_NAME_BAND_HEIGHT = 20
# The bottom strip stays the Clip's own gesture area, so a Clip edge can still
# be trimmed while a transition block covers the body.
_CLIP_OVERLAY_BOTTOM_INSET = 12
# Filmstrip band of a Clip that also owns Audio Elements. This mirrors the Qt
# leaf's 65/35 split so an overlay never covers the waveform/volume region that
# stays interactive for the same card.
_CLIP_FILMSTRIP_FRACTION_PERCENT = 65
# Overlay bars must keep a usable press target even on the shortest card.
_MIN_OVERLAY_HEIGHT = 8


# Reserved presentation band above the video band that accepts a Media Panel
# drop creating a new topmost video Track. It owns real vertical space so the
# entry never depends on accidentally remaining canvas, and it scrolls with the
# Track stack like every other lane instead of floating over real content.
NEW_TRACK_BAND_HEIGHT = 28


@dataclass(frozen=True, slots=True)
class NewTrackBandView:
    """Presentation-only drop band above the video band.

    ``y``/``height`` are the band's scene rectangle; the ViewModel shifts every
    lane down by ``height`` so the band owns real space. The band is not a
    Track: it has no ``track_id``, never enters Project/schema/history and is
    only a presentation target for one Media Panel gesture.
    """

    y: Fraction
    height: int
    lane_group: str = "video"


def _new_track_band(
    *,
    has_tracks: bool,
    ruler_height: int,
) -> NewTrackBandView | None:
    """Return the reserved band above the video band, if the Timeline has lanes.

    ``TE-REQ-156``: an empty Timeline keeps its existing first-drop rule and
    reserves no band, so the ghost and the commit of the zero-Track exception
    are untouched.
    """

    if not has_tracks:
        return None
    return NewTrackBandView(
        y=Fraction(ruler_height, 1),
        height=NEW_TRACK_BAND_HEIGHT,
    )


@dataclass(frozen=True, slots=True)
class TrackView:
    """One Track's immutable presentation projection.

    ``index`` is the *display* position inside ``TimelineViewModel.tracks`` and
    is the only value card/geometry indices refer to. ``persistent_index`` is
    the Core ``timeline.tracks`` position and ``lane_group`` is the derived
    presentation classification (``video``/``audio``/``graphics``/``caption``);
    both exist so a presentation-only lane order never becomes a Project order,
    a Track identity or a reorder target. A directly constructed view that does
    not derive them keeps the neutral ``media`` group.
    """

    id: EntityId
    name: str
    kind: TrackKind
    index: int
    y: Fraction
    height: int
    locked: bool
    sync_locked: bool
    muted: bool = False
    soloed: bool = False
    persistent_index: int = 0
    lane_group: str = "media"


@dataclass(frozen=True, slots=True)
class ClipElementView:
    """One Clip element identity carried by a projected card.

    This is a private viewmodel envelope, not a second Project owner: it copies
    the exact element identity and mapping the projection needs for media
    sampling, hit resolution and element-level intents such as Detach.
    """

    id: EntityId
    kind: ElementKind
    asset_id: EntityId | None
    stream_id: EntityId | None
    source_start: Time | None
    source_duration: Time | None
    local_start: Time
    local_duration: Time
    muted: bool = False
    # Exact persisted level of one Audio Element. ``None`` for a Video Element:
    # a level exists only where Core owns an ``AudioElementMix``.
    level_db: Fraction | None = None


@dataclass(frozen=True, slots=True)
class ClipView:
    id: EntityId
    track_id: EntityId
    track_index: int
    track_kind: TrackKind
    kind: ClipKind
    label: str
    start: Time
    duration: Time
    x: Fraction
    y: Fraction
    width: Fraction
    height: int
    color: str
    muted: bool = False
    # Exact source mapping copied from the Core Clip element so pure projection
    # code can align derived resources without re-reading Core objects. None
    # for text clips.
    asset_id: EntityId | None = None
    stream_id: EntityId | None = None
    source_start: Time | None = None
    source_duration: Time | None = None
    # Composite element projection. Empty only for a subtitle-only Clip.
    elements: tuple[ClipElementView, ...] = ()
    primary_element_id: EntityId | None = None
    has_video: bool = False
    has_audio: bool = False
    audio_asset_id: EntityId | None = None
    audio_stream_id: EntityId | None = None
    audio_source_start: Time | None = None
    audio_source_duration: Time | None = None

    @property
    def element_ids(self) -> tuple[EntityId, ...]:
        return tuple(element.id for element in self.elements)


@dataclass(frozen=True, slots=True)
class CaptionCueView:
    """One Caption Track cue projected into its lane's pixel geometry.

    Caption cues are Track-held values, not Clips: a ``CAPTION`` Track owns a
    ``CaptionTrack`` with a non-overlapping cue tuple, so this view is the one
    place a cue becomes Timeline geometry. ``x``/``width`` follow the same
    exact ``Fraction`` time-to-pixel convention as ``ClipView`` and ``y``/
    ``height`` stay inside the owning lane so the leaf never computes time.
    """

    id: EntityId
    track_id: EntityId
    track_index: int
    label: str
    start: Time
    duration: Time
    x: Fraction
    y: Fraction
    width: Fraction
    height: int
    locked: bool = False


@dataclass(frozen=True, slots=True)
class GraphicsObjectView:
    """One Title/Graphics object projected into its lane's pixel geometry.

    Graphics objects are Track-held values exactly like caption cues: a
    ``GRAPHICS`` Track owns a ``GraphicsTrack`` with a non-overlapping object
    tuple, so this view is the one place an object becomes Timeline geometry.
    The ``x``/``width`` fractions follow the same exact time-to-pixel
    convention as ``ClipView`` and ``CaptionCueView``, and ``y``/``height``
    stay inside the owning lane so the leaf never computes time.
    """

    id: EntityId
    track_id: EntityId
    track_index: int
    kind: str
    label: str
    start: Time
    duration: Time
    x: Fraction
    y: Fraction
    width: Fraction
    height: int
    locked: bool = False


def _effect_overlay_identity(clip_id: EntityId, effect_id: EntityId) -> str:
    """Qualify a Clip-local effect identity for the timeline rectangle channel."""
    return f"effect:{len(clip_id)}:{clip_id}:{effect_id}"


@dataclass(frozen=True, slots=True)
class _ClipOverlayView(GraphicsObjectView):
    """Clip-owned effect or seam-owned transition presentation geometry."""


@dataclass(frozen=True, slots=True)
class TimeTick:
    time: Time
    x: Fraction
    label: str
    is_major: bool = True


@dataclass(frozen=True, slots=True)
class TimelineViewModel:
    timeline_id: EntityId
    timeline_name: str
    edit_rate: FrameRate
    duration: Time
    tracks: tuple[TrackView, ...]
    clips: tuple[ClipView, ...]
    ticks: tuple[TimeTick, ...]
    pixels_per_second: int
    track_height: int
    track_gap: int
    ruler_height: int
    content_width: Fraction
    content_height: Fraction
    main_media_track_id: EntityId | None = None
    main_caption_track_id: EntityId | None = None
    caption_cues: tuple[CaptionCueView, ...] = ()
    graphics_objects: tuple[GraphicsObjectView, ...] = ()
    overlay_objects: tuple[_ClipOverlayView, ...] = ()
    new_track_band: NewTrackBandView | None = None

    @classmethod
    def from_timeline(
        cls,
        timeline: Timeline,
        *,
        edit_rate: FrameRate,
        pixels_per_second: int = 100,
        track_height: int = 64,
        track_gap: int = 4,
        ruler_height: int = 32,
        tick_interval: Time = Time.seconds(1),
        main_media_track_id: EntityId | None = None,
        main_caption_track_id: EntityId | None = None,
    ) -> TimelineViewModel:
        """Project one composite Clip to exactly one card.

        ``main_media_track_id`` is the Sequence's main Media Track identity.
        """

        if not isinstance(timeline, Timeline):
            raise TypeError("timeline must be a Timeline")
        if not isinstance(edit_rate, FrameRate):
            raise TypeError("edit_rate must be a FrameRate")
        resolved = _ProjectionParameters.resolve(
            pixels_per_second=pixels_per_second,
            track_height=track_height,
            track_gap=track_gap,
            ruler_height=ruler_height,
            tick_interval=tick_interval,
        )

        track_heights = _track_heights(
            timeline,
            main_media_track_id=main_media_track_id,
            baseline=resolved.track_height,
        )
        display_order = _display_order(
            timeline,
            main_media_track_id=main_media_track_id,
        )
        new_track_band = _new_track_band(
            has_tracks=bool(timeline.tracks),
            ruler_height=resolved.ruler_height,
        )
        tracks: list[TrackView] = []
        clips: list[ClipView] = []
        caption_cues: list[CaptionCueView] = []
        graphics_objects: list[GraphicsObjectView] = []
        track_y = (
            resolved.ruler_height
            + (0 if new_track_band is None else new_track_band.height)
        )
        for track_index, persistent_index in enumerate(display_order):
            track = timeline.tracks[persistent_index]
            track_height = track_heights[persistent_index]
            tracks.append(
                TrackView(
                    id=track.id,
                    name=track.name,
                    kind=track.kind,
                    index=track_index,
                    y=Fraction(track_y, 1),
                    height=track_height,
                    locked=track.locked,
                    sync_locked=track.sync_locked,
                    muted=track.muted,
                    soloed=track.soloed,
                    persistent_index=persistent_index,
                    lane_group=_lane_group(
                        track,
                        main_media_track_id=main_media_track_id,
                    ),
                )
            )
            for clip in track.items:
                clips.append(
                    _clip_view(
                        clip,
                        track_id=track.id,
                        track_index=track_index,
                        track_kind=track.kind,
                        track_y=Fraction(track_y, 1),
                        track_height=track_height,
                        parameters=resolved,
                    )
                )
            for cue in track.caption_cues:
                caption_cues.append(
                    _caption_cue_view(
                        cue,
                        track_id=track.id,
                        track_index=track_index,
                        track_y=Fraction(track_y, 1),
                        track_height=track_height,
                        locked=track.locked,
                        parameters=resolved,
                    )
                )
            for graphic in track.graphics_objects:
                graphics_objects.append(
                    _graphics_object_view(
                        graphic,
                        track_id=track.id,
                        track_index=track_index,
                        track_y=Fraction(track_y, 1),
                        track_height=track_height,
                        locked=track.locked,
                        parameters=resolved,
                    )
                )
            track_y += track_height + resolved.track_gap

        overlays: list[_ClipOverlayView] = []
        for card in clips:
            clip = timeline.get_clip(card.id)
            lane = tracks[card.track_index]
            body_top, body_bottom = _card_overlay_band(
                card.y,
                card.height,
                has_video=card.has_video,
                has_audio=card.has_audio,
            )
            row_height = min(
                18,
                max(
                    3,
                    int(body_bottom - body_top)
                    // max(1, len(clip.effects)),
                ),
            )
            for index, effect in enumerate(clip.effects):
                local = effect.active_range
                start = card.start
                end = card.start + card.duration
                if local is not None:
                    start = max(start, card.start + local.start)
                    end = min(end, card.start + local.end)
                if end <= start:
                    continue
                overlays.append(_ClipOverlayView(
                    _effect_overlay_identity(clip.id, effect.id),
                    card.track_id, card.track_index, "clip_effect",
                    effect.kind.value, start, end - start,
                    _time_to_pixels(start, resolved.pixels_per_second),
                    body_top + index * row_height,
                    _time_to_pixels(end - start, resolved.pixels_per_second),
                    row_height, lane.locked,
                ))
        for transition in timeline.transitions:
            card = next(
                (item for item in clips if item.id == transition.left_clip_id),
                None,
            )
            if card is None:
                continue
            if transition.is_two_clip:
                _, pre = transition_required_handles(transition)
                start = card.start + card.duration - Time.frames(pre, edit_rate)
            elif transition.fade_edge_start:
                start = card.start
            else:
                start = card.start + card.duration - Time.frames(
                    transition.duration_frames, edit_rate
                )
            duration = Time.frames(transition.duration_frames, edit_rate)
            # A placed transition takes over the Clip body so its coverage is
            # readable at a glance, exactly like FilmCraft's hatch block. The
            # name band stays clear and, on a composite Clip, the waveform /
            # volume band stays interactive instead of being hidden.
            overlay_top, overlay_bottom = _card_overlay_band(
                card.y,
                card.height,
                has_video=card.has_video,
                has_audio=card.has_audio,
            )
            overlays.append(_ClipOverlayView(
                transition.id, card.track_id, card.track_index, "transition",
                transition.kind.value, start, duration,
                _time_to_pixels(start, resolved.pixels_per_second),
                overlay_top,
                _time_to_pixels(duration, resolved.pixels_per_second),
                max(_MIN_OVERLAY_HEIGHT, int(overlay_bottom - overlay_top)),
                tracks[card.track_index].locked,
            ))
        return cls._assemble(
            timeline_id=timeline.id,
            timeline_name=timeline.name,
            edit_rate=edit_rate,
            duration=timeline.duration,
            tracks=tracks,
            clips=clips,
            caption_cues=caption_cues,
            graphics_objects=graphics_objects,
            overlay_objects=overlays,
            parameters=resolved,
            main_media_track_id=main_media_track_id,
            main_caption_track_id=main_caption_track_id,
            new_track_band=new_track_band,
        )

    @classmethod
    def _assemble(
        cls,
        *,
        timeline_id: EntityId,
        timeline_name: str,
        edit_rate: FrameRate,
        duration: Time,
        tracks: list[TrackView],
        clips: list[ClipView],
        parameters: _ProjectionParameters,
        main_media_track_id: EntityId | None,
        main_caption_track_id: EntityId | None = None,
        caption_cues: list[CaptionCueView] | None = None,
        graphics_objects: list[GraphicsObjectView] | None = None,
        overlay_objects: list[_ClipOverlayView] | None = None,
        new_track_band: NewTrackBandView | None = None,
    ) -> TimelineViewModel:
        return cls(
            timeline_id=timeline_id,
            timeline_name=timeline_name,
            edit_rate=edit_rate,
            duration=duration,
            tracks=tuple(tracks),
            clips=tuple(clips),
            ticks=_build_ticks(
                duration=duration,
                tick_interval=parameters.tick_interval,
                pixels_per_second=parameters.pixels_per_second,
            ),
            pixels_per_second=parameters.pixels_per_second,
            track_height=parameters.track_height,
            track_gap=parameters.track_gap,
            ruler_height=parameters.ruler_height,
            content_width=_time_to_pixels(
                duration, parameters.pixels_per_second
            ),
            content_height=_assembled_content_height(
                tracks=tracks,
                ruler_height=parameters.ruler_height,
                new_track_band=new_track_band,
            ),
            main_media_track_id=main_media_track_id,
            main_caption_track_id=main_caption_track_id,
            caption_cues=tuple(caption_cues or ()),
            graphics_objects=tuple(graphics_objects or ()),
            overlay_objects=tuple(overlay_objects or ()),
            new_track_band=new_track_band,
        )


@dataclass(frozen=True, slots=True)
class _ProjectionParameters:
    pixels_per_second: int
    track_height: int
    track_gap: int
    ruler_height: int
    tick_interval: Time

    @classmethod
    def resolve(
        cls,
        *,
        pixels_per_second: int,
        track_height: int,
        track_gap: int,
        ruler_height: int,
        tick_interval: Time,
    ) -> "_ProjectionParameters":
        return cls(
            pixels_per_second=_positive_int(
                pixels_per_second, "pixels_per_second"
            ),
            track_height=_positive_int(track_height, "track_height"),
            track_gap=_non_negative_int(track_gap, "track_gap"),
            ruler_height=_non_negative_int(ruler_height, "ruler_height"),
            tick_interval=_positive_time(tick_interval, "tick_interval"),
        )


def _clip_filmstrip_region_height(card_height: int) -> int:
    """Return the exact filmstrip band of a composite Clip card.

    The Qt leaf and the overlay geometry must agree on this single band, so the
    value is rounded once here (half up, like ``Math.round`` in the leaf) and
    never recomputed by a consumer.
    """

    clipped = max(0, card_height)
    return (clipped * _CLIP_FILMSTRIP_FRACTION_PERCENT + 50) // 100


def _card_overlay_band(
    card_y: Fraction,
    card_height: int,
    *,
    has_video: bool,
    has_audio: bool,
) -> tuple[Fraction, Fraction]:
    """Return the ``(top, bottom)`` overlay band inside one Clip card.

    One rule owns the name band, the Clip's own bottom gesture strip and the
    composite 65/35 audio band, so a placed overlay and an in-flight library
    candidate can never disagree about the area they cover.
    """

    top = card_y + _CLIP_NAME_BAND_HEIGHT
    bottom = card_y + max(1, card_height - _CLIP_OVERLAY_BOTTOM_INSET)
    if has_video and has_audio:
        bottom = min(
            bottom, card_y + _clip_filmstrip_region_height(card_height)
        )
    return top, max(top + _MIN_OVERLAY_HEIGHT, bottom)


def _clip_view(
    clip: Clip,
    *,
    track_id: EntityId,
    track_index: int,
    track_kind: TrackKind,
    track_y: Fraction,
    track_height: int,
    parameters: _ProjectionParameters,
) -> ClipView:
    elements = tuple(_element_view(element) for element in clip.elements)
    video_element = next(
        (element for element in clip.elements if isinstance(element, VideoElement)),
        None,
    )
    audio_element = next(
        (element for element in clip.elements if isinstance(element, AudioElement)),
        None,
    )
    # The per-card media source mapping remains the video element for visual
    # sampling and falls back to the first media element for audio-only cards.
    representative = video_element or audio_element
    has_audio = audio_element is not None
    return ClipView(
        id=clip.id,
        track_id=track_id,
        track_index=track_index,
        track_kind=track_kind,
        kind=ClipKind.MEDIA,
        label=_clip_label(clip),
        start=clip.timeline_range.start,
        duration=clip.timeline_range.duration,
        x=_time_to_pixels(clip.timeline_range.start, parameters.pixels_per_second),
        y=track_y,
        width=_time_to_pixels(
            clip.timeline_range.duration, parameters.pixels_per_second
        ),
        height=track_height,
        color=_clip_color(clip),
        muted=has_audio and audio_element.muted,
        asset_id=None if representative is None else representative.asset_id,
        stream_id=None if representative is None else representative.stream_id,
        source_start=(
            None if representative is None else representative.source_range.start
        ),
        source_duration=(
            None
            if representative is None
            else representative.source_range.duration
        ),
        elements=elements,
        primary_element_id=clip.primary_element_id,
        has_video=video_element is not None,
        has_audio=has_audio,
        audio_asset_id=(
            None if audio_element is None else audio_element.asset_id
        ),
        audio_stream_id=(
            None if audio_element is None else audio_element.stream_id
        ),
        audio_source_start=(
            None if audio_element is None else audio_element.source_range.start
        ),
        audio_source_duration=(
            None if audio_element is None else audio_element.source_range.duration
        ),
    )


def _caption_cue_view(
    cue: CaptionCue,
    *,
    track_id: EntityId,
    track_index: int,
    track_y: Fraction,
    track_height: int,
    locked: bool,
    parameters: _ProjectionParameters,
) -> CaptionCueView:
    inset = min(_CAPTION_CUE_VERTICAL_INSET, max(0, (track_height - 1) // 2))
    return CaptionCueView(
        id=cue.id,
        track_id=track_id,
        track_index=track_index,
        label=cue.text,
        start=cue.start,
        duration=cue.duration,
        x=_time_to_pixels(cue.start, parameters.pixels_per_second),
        y=track_y + Fraction(inset),
        width=_time_to_pixels(cue.duration, parameters.pixels_per_second),
        height=max(1, track_height - 2 * inset),
        locked=locked,
    )


def _graphics_object_view(
    graphic: object,
    *,
    track_id: EntityId,
    track_index: int,
    track_y: Fraction,
    track_height: int,
    locked: bool,
    parameters: _ProjectionParameters,
) -> GraphicsObjectView:
    """Project one Title/Graphics object into its lane's pixel geometry."""

    inset = min(_CAPTION_CUE_VERTICAL_INSET, max(0, (track_height - 1) // 2))
    timeline_range = graphic.timeline_range
    text = ""
    blocks = graphic.text_blocks
    if blocks:
        text = blocks[0][1].text.splitlines()[0][:32]
    label = f"{graphic.kind.value} {text}".strip()
    return GraphicsObjectView(
        id=graphic.id,
        track_id=track_id,
        track_index=track_index,
        kind=graphic.kind.value,
        label=label,
        start=timeline_range.start,
        duration=timeline_range.duration,
        x=_time_to_pixels(timeline_range.start, parameters.pixels_per_second),
        y=track_y + Fraction(inset),
        width=_time_to_pixels(timeline_range.duration, parameters.pixels_per_second),
        height=max(1, track_height - 2 * inset),
        locked=locked,
    )


def _element_view(element) -> ClipElementView:
    return ClipElementView(
        id=element.id,
        kind=(
            ElementKind.VIDEO
            if isinstance(element, VideoElement)
            else ElementKind.AUDIO
        ),
        asset_id=element.asset_id,
        stream_id=element.stream_id,
        source_start=element.source_range.start,
        source_duration=element.source_range.duration,
        local_start=element.clip_range.start,
        local_duration=element.clip_range.duration,
        muted=isinstance(element, AudioElement) and element.muted,
        level_db=(
            element.mix.level_db
            if isinstance(element, AudioElement)
            else None
        ),
    )


def _positive_int(value: int, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{name} must be a positive integer")
    return value


def _non_negative_int(value: int, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{name} must be a non-negative integer")
    return value


def _positive_time(value: Time, name: str) -> Time:
    if not isinstance(value, Time) or value.to_fraction() <= 0:
        raise ValueError(f"{name} must be a positive Time")
    return value


def _lane_group(
    track, *, main_media_track_id: EntityId | None
) -> str:
    """Derive one Track's presentation lane classification.

    The classification is the same pure derivation the lane heights already
    use, so no second Track-type owner appears: a Media Track owning any Video
    Element is a video lane, an audio-only or empty Media Track is an audio
    lane, and Caption/Graphics Tracks keep their own dedicated lane. The main
    Media Track always keeps the video band boundary regardless of its content,
    because its display position comes from the main identity, not from order.
    """

    if track.kind is TrackKind.CAPTION:
        return _LANE_GROUP_CAPTION
    if track.kind is TrackKind.GRAPHICS:
        return _LANE_GROUP_GRAPHICS
    if track.id == main_media_track_id or _track_has_video_element(track):
        return _LANE_GROUP_VIDEO
    return _LANE_GROUP_AUDIO


def _display_order(
    timeline: Timeline,
    *,
    main_media_track_id: EntityId | None,
) -> tuple[int, ...]:
    """Return the persistent indices in presentation order (top to bottom).

    ``TE-REQ-014``/``TE-REQ-014A``/``TE-REQ-015`` require the visible lane order
    to be explainable while the main Media identity stays the only persistent
    main Track: secondary video lanes sit above the main video lane, audio
    lanes sit below it, and dedicated Caption/Graphics lanes stay out of the
    video/audio bands with the Caption lanes at the very bottom. The order is a
    presentation-only permutation of ``timeline.tracks``.

    Inside the video band the projection is the reverse of the canonical
    bottom-to-top layer order (``timeline.tracks`` index ascending composites
    later), so the lane the user sees on top is exactly the layer that covers
    the others: a new topmost Track and a new top layer stay the same fact.
    The main Media lane keeps the band boundary by identity, and the audio,
    graphics and caption lanes keep the persistent order because they carry no
    video layer order of their own. Track reorder, graphics stacking and
    Save/Reopen therefore keep one truth.
    """

    video: list[int] = []
    main: list[int] = []
    audio: list[int] = []
    graphics: list[int] = []
    caption: list[int] = []
    for index, track in enumerate(timeline.tracks):
        if track.kind is TrackKind.CAPTION:
            caption.append(index)
        elif track.kind is TrackKind.GRAPHICS:
            graphics.append(index)
        elif track.id == main_media_track_id:
            main.append(index)
        elif _track_has_video_element(track):
            video.append(index)
        else:
            audio.append(index)
    return (*reversed(video), *main, *audio, *graphics, *caption)


def _track_heights(
    timeline: Timeline,
    *,
    main_media_track_id: EntityId | None,
    baseline: int,
) -> tuple[int, ...]:
    """Derive the stable per-Track visual height for one Timeline.

    The hierarchy is a pure derivation of the projected Track's kind and
    content, so QML never reads Core or rescans Elements: main Media is the
    tallest lane, a secondary Media Track that owns any Video Element keeps the
    baseline, an audio-only or empty secondary Media Track is shorter, and a
    Subtitle Track is the shortest.
    """

    heights: list[int] = []
    for track in timeline.tracks:
        if track.kind is TrackKind.CAPTION:
            height = baseline + _TRACK_HEIGHT_CAPTION_OFFSET
        elif track.id == main_media_track_id:
            height = baseline + _TRACK_HEIGHT_MAIN_MEDIA_OFFSET
        elif _track_has_video_element(track):
            height = baseline
        else:
            height = baseline + _TRACK_HEIGHT_AUDIO_MEDIA_OFFSET
        heights.append(max(1, height))
    return tuple(heights)


def _track_has_video_element(track) -> bool:
    for clip in track.items:
        for element in clip.elements:
            if isinstance(element, VideoElement):
                return True
    return False


def _assembled_content_height(
    *,
    tracks: list[TrackView],
    ruler_height: int,
    new_track_band: NewTrackBandView | None = None,
) -> Fraction:
    if not tracks:
        return Fraction(ruler_height, 1)
    last = tracks[-1]
    return last.y + Fraction(last.height)


def _time_to_pixels(time: Time, pixels_per_second: int) -> Fraction:
    return time.to_fraction() * pixels_per_second


def _clip_label(clip: Clip) -> str:
    return clip.name if clip.name.strip() else clip.id


def _clip_color(clip: Clip) -> str:
    if not any(isinstance(element, VideoElement) for element in clip.elements):
        return "#10b981"
    return "#3b82f6"


def _build_ticks(
    *,
    duration: Time,
    tick_interval: Time,
    pixels_per_second: int,
) -> tuple[TimeTick, ...]:
    ticks: list[TimeTick] = []
    current = Time.zero()
    while current <= duration:
        ticks.append(
            TimeTick(
                time=current,
                x=_time_to_pixels(current, pixels_per_second),
                label=_format_time_label(current),
            )
        )
        current = current + tick_interval
    return tuple(ticks)


def _format_time_label(time: Time) -> str:
    seconds = time.to_fraction()
    if seconds.denominator == 1:
        return f"{seconds.numerator}s"
    return f"{seconds.numerator}/{seconds.denominator}s"


def _format_decimal_seconds_label(time: Time) -> str:
    """Render one exact duration as the shortest exact decimal seconds text.

    A Timeline overlay chip and the Inspector must show the same text for the
    same exact ``Time``, so both call this single formatter. Only values whose
    exact fraction is a finite three-decimal number are rendered as a decimal
    (``15/30`` frames -> ``0.5s``); anything else falls back to the exact
    fraction form so a label never rounds a duration away from its frames.
    """

    seconds = time.to_fraction()
    scaled = seconds * 1000
    if scaled.denominator != 1:
        return _format_time_label(time)
    text = f"{int(seconds * 1000) / 1000:.3f}".rstrip("0").rstrip(".")
    return f"{text or '0'}s"


__all__ = [
    "CaptionCueView",
    "ClipElementView",
    "ClipKind",
    "ClipView",
    "TimeTick",
    "TimelineViewModel",
    "TrackView",
]
