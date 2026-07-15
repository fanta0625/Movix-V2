from __future__ import annotations

from dataclasses import replace
from fractions import Fraction

from movix.core import (
    CoreError,
    EntityId,
    FrameRate,
    Project,
    ResolvedVideoContent,
    ResolvedVideoGap,
    ResolvedVideoOutsideTimeline,
    Time,
    VideoStream,
    resolve_video_at,
)
from movix.ui import (
    PreviewError,
    PreviewErrorKind,
    PreviewFrame,
    PreviewRequest,
    PreviewState,
    PreviewStatus,
)


class PreviewCoordinator:
    """Coordinate exact Timeline preview state without performing media I/O."""

    def __init__(self, *, project: Project, timeline_id: EntityId) -> None:
        if not isinstance(project, Project):
            raise TypeError("project must be a Project")
        timeline = project.get_timeline(timeline_id)
        self._project = project
        self._timeline_id = timeline.id
        self._generation = 0
        self._closed = False
        self._state = self._resolve(Time.zero(), is_playing=False)

    @property
    def project(self) -> Project:
        return self._project

    @property
    def timeline_id(self) -> EntityId:
        return self._timeline_id

    @property
    def state(self) -> PreviewState:
        return self._state

    @property
    def edit_rate(self) -> FrameRate:
        return self._project.get_timeline(self._timeline_id).edit_rate

    def refresh(self) -> PreviewState:
        """Re-resolve the current playhead from the current Project."""
        self._ensure_open()
        self._state = self._resolve(
            self._state.playhead,
            is_playing=self._state.is_playing,
        )
        return self._state

    def seek(self, at: Time) -> PreviewState:
        """Seek to the nearest Timeline edit-rate frame and resolve it."""
        self._ensure_open()
        if not isinstance(at, Time):
            raise TypeError("at must be a Time")
        aligned = _align_to_edit_rate(at, self.edit_rate)
        self._state = self._resolve(
            aligned,
            is_playing=self._state.is_playing,
        )
        return self._state

    def play(self) -> PreviewState:
        self._ensure_open()
        if self._state.status == PreviewStatus.OUTSIDE:
            self._state = self._resolve(Time.zero(), is_playing=True)
            return self._state
        self._state = replace(self._state, is_playing=True)
        return self._state

    def pause(self) -> PreviewState:
        self._ensure_open()
        self._state = replace(self._state, is_playing=False)
        return self._state

    def advance(self) -> PreviewState:
        """Advance one exact Timeline frame while playing."""
        self._ensure_open()
        if not self._state.is_playing:
            return self._state
        self._state = self._resolve(
            self._state.playhead + self.edit_rate.frame_duration,
            is_playing=True,
        )
        return self._state

    def accept_frame(self, frame: PreviewFrame) -> PreviewState:
        if not isinstance(frame, PreviewFrame):
            raise TypeError("frame must be a PreviewFrame")
        if not self._accepts_generation(frame.generation):
            return self._state
        request = self._state.request
        if request is None or frame.clip_id != request.clip_id:
            return self._state
        self._state = replace(
            self._state,
            status=PreviewStatus.FRAME,
            frame=frame,
            error=None,
        )
        return self._state

    def accept_error(self, error: PreviewError) -> PreviewState:
        if not isinstance(error, PreviewError):
            raise TypeError("error must be a PreviewError")
        if not self._accepts_generation(error.generation):
            return self._state
        self._state = replace(
            self._state,
            is_playing=False,
            status=PreviewStatus.ERROR,
            frame=None,
            error=error,
        )
        return self._state

    def close(self) -> PreviewState:
        if self._closed:
            return self._state
        self._closed = True
        self._generation += 1
        self._state = PreviewState(
            generation=self._generation,
            playhead=self._state.playhead,
            is_playing=False,
            status=PreviewStatus.CLOSED,
            resolution=None,
            request=None,
            frame=None,
            error=None,
        )
        return self._state

    def _resolve(self, at: Time, *, is_playing: bool) -> PreviewState:
        self._generation += 1
        generation = self._generation
        try:
            resolution = resolve_video_at(self._project, self._timeline_id, at)
        except CoreError as error:
            return PreviewState(
                generation=generation,
                playhead=at,
                is_playing=False,
                status=PreviewStatus.ERROR,
                resolution=None,
                request=None,
                frame=None,
                error=PreviewError(
                    generation=generation,
                    kind=PreviewErrorKind.CORE,
                    code=error.code.value,
                    message=error.message,
                ),
            )

        if isinstance(resolution, ResolvedVideoContent):
            request = _build_preview_request(
                self._project,
                resolution,
                generation=generation,
            )
            return PreviewState(
                generation=generation,
                playhead=at,
                is_playing=is_playing,
                status=PreviewStatus.LOADING,
                resolution=resolution,
                request=request,
                frame=None,
                error=None,
            )

        if isinstance(resolution, ResolvedVideoGap):
            return PreviewState(
                generation=generation,
                playhead=at,
                is_playing=is_playing,
                status=PreviewStatus.GAP,
                resolution=resolution,
                request=None,
                frame=None,
                error=None,
            )

        if not isinstance(resolution, ResolvedVideoOutsideTimeline):
            raise TypeError("unsupported video time resolution")
        return PreviewState(
            generation=generation,
            playhead=at,
            is_playing=False,
            status=PreviewStatus.OUTSIDE,
            resolution=resolution,
            request=None,
            frame=None,
            error=None,
        )

    def _accepts_generation(self, generation: int) -> bool:
        return (
            not self._closed
            and self._state.status == PreviewStatus.LOADING
            and self._state.request is not None
            and generation == self._state.generation
        )

    def _ensure_open(self) -> None:
        if self._closed:
            raise RuntimeError("preview coordinator is closed")


def _align_to_edit_rate(at: Time, edit_rate: FrameRate) -> Time:
    frame_position = at.to_fraction() * Fraction(
        edit_rate.numerator,
        edit_rate.denominator,
    )
    frame_count = _nearest_frame_count(frame_position)
    return Time.frames(frame_count, edit_rate)


def _nearest_frame_count(frame_position: Fraction) -> int:
    rounded = frame_position + Fraction(1, 2)
    return rounded.numerator // rounded.denominator


def _build_preview_request(
    project: Project,
    resolution: ResolvedVideoContent,
    *,
    generation: int,
) -> PreviewRequest:
    visible = resolution.visible
    asset = project.get_asset(visible.asset_id)
    stream = asset.get_stream(visible.stream_id)
    if not isinstance(stream, VideoStream):
        raise AssertionError("Resolved video content must reference a VideoStream")
    return PreviewRequest(
        generation=generation,
        timeline_id=resolution.timeline_id,
        timeline_time=resolution.timeline_time,
        track_id=visible.track_id,
        clip_id=visible.clip_id,
        asset_id=visible.asset_id,
        stream_id=visible.stream_id,
        uri=asset.uri,
        source_time=visible.source_time,
        sample_time=visible.sample_time,
        source_frame=visible.source_frame,
        binding=stream.binding,
        display_transform=stream.display_transform,
    )


__all__ = ["PreviewCoordinator"]
