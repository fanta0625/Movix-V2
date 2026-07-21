from __future__ import annotations

from dataclasses import dataclass, replace
from os import PathLike
from pathlib import Path

from movix.core import (
    CoreError,
    EntityId,
    ErrorCode,
    FrameRate,
    MediaClip,
    Project,
    Time,
    Timeline,
    TimelineItem,
    Track,
)
from movix.editing import EditSessionResult, EditingError, TimelineEditSession
from movix.ui import (
    DeleteClipIntent,
    MoveClipIntent,
    PreviewState,
    SplitClipIntent,
    TrimClipEndIntent,
    TrimClipStartIntent,
)
from movix.ui.viewmodel import TimelineViewModel

from .av_preview import AVPreviewCoordinator
from .playback import AVPreviewState, PlaybackStatus
from .preview import PreviewCoordinator


@dataclass(frozen=True, slots=True)
class TimelineEditResult:
    accepted: bool
    view_model: TimelineViewModel
    preview_state: PreviewState
    error: CoreError | EditingError | None = None
    av_preview_state: AVPreviewState | None = None

    def __post_init__(self) -> None:
        if self.accepted and self.error is not None:
            raise ValueError("accepted TimelineEditResult cannot include an error")
        if not self.accepted and self.error is None:
            raise ValueError("rejected TimelineEditResult requires an error")


class TimelineEditCoordinator:
    """Apply UI edit intents to a Core Project and rebuild display data."""

    def __init__(
        self,
        *,
        project: Project,
        timeline_id: EntityId,
        pixels_per_second: int = 100,
        track_height: int = 64,
        track_gap: int = 4,
        ruler_height: int = 32,
        tick_interval: Time = Time.seconds(1),
        project_json_path: str | PathLike[str] | None = None,
        av_preview: AVPreviewCoordinator | None = None,
        editing_session: TimelineEditSession | None = None,
    ) -> None:
        if not isinstance(project, Project):
            raise TypeError("project must be a Project")
        timeline = project.get_timeline(timeline_id)
        self._project = project
        self._timeline_id = timeline.id
        self._pixels_per_second = pixels_per_second
        self._track_height = track_height
        self._track_gap = track_gap
        self._ruler_height = ruler_height
        self._tick_interval = tick_interval
        self._project_json_path = (
            None if project_json_path is None else Path(project_json_path)
        )
        if editing_session is None:
            editing_session = TimelineEditSession(
                project=project,
                timeline_id=self._timeline_id,
            )
        elif not isinstance(editing_session, TimelineEditSession):
            raise TypeError("editing_session must be a TimelineEditSession or None")
        elif editing_session.project is not project:
            raise ValueError("editing_session must use the coordinator Project")
        elif editing_session.timeline_id != self._timeline_id:
            raise ValueError("editing_session must use the coordinator Timeline")
        self._session = editing_session
        self._preview = PreviewCoordinator(
            project=project,
            timeline_id=self._timeline_id,
        )
        if av_preview is not None:
            if not isinstance(av_preview, AVPreviewCoordinator):
                raise TypeError("av_preview must be an AVPreviewCoordinator or None")
            self._validate_av_preview_identity(av_preview)
        self._av_preview = av_preview

    @property
    def project(self) -> Project:
        return self._project

    @property
    def timeline_id(self) -> EntityId:
        return self._timeline_id

    @property
    def project_json_path(self) -> Path | None:
        return self._project_json_path

    @property
    def can_save(self) -> bool:
        return self._project_json_path is not None

    @property
    def is_dirty(self) -> bool:
        return self._session.is_dirty

    @property
    def editing_session(self) -> TimelineEditSession:
        return self._session

    @property
    def preview(self) -> PreviewCoordinator:
        return self._preview

    @property
    def av_preview(self) -> AVPreviewCoordinator | None:
        return self._av_preview

    def _bind_av_preview(
        self,
        av_preview: AVPreviewCoordinator | None,
    ) -> AVPreviewCoordinator:
        """Bind the one composition-owned A/V preview for this coordinator.

        This is deliberately private: E1b only needs a one-way handoff after a
        staged composition has already validated the active document identity.
        It never starts, refreshes, or closes the preview.
        """

        if av_preview is None:
            raise ValueError("av_preview binding cannot be used to unbind")
        if not isinstance(av_preview, AVPreviewCoordinator):
            raise TypeError("av_preview binding requires an AVPreviewCoordinator")
        if self._av_preview is av_preview:
            return av_preview
        if self._av_preview is not None:
            raise ValueError("av_preview binding cannot replace the existing preview")
        self._validate_av_preview_identity(av_preview)
        self._av_preview = av_preview
        return av_preview

    def _validate_av_preview_identity(
        self,
        av_preview: AVPreviewCoordinator,
    ) -> None:
        if av_preview.project is not self._project:
            raise ValueError("av_preview must use the coordinator Project")
        if av_preview.timeline_id != self._timeline_id:
            raise ValueError("av_preview must use the coordinator Timeline")

    def build_view_model(self) -> TimelineViewModel:
        return TimelineViewModel.from_timeline(
            self._project.get_timeline(self._timeline_id),
            pixels_per_second=self._pixels_per_second,
            track_height=self._track_height,
            track_gap=self._track_gap,
            ruler_height=self._ruler_height,
            tick_interval=self._tick_interval,
        )

    def apply_move_intent(self, intent: MoveClipIntent) -> TimelineEditResult:
        if not isinstance(intent, MoveClipIntent):
            raise TypeError("intent must be a MoveClipIntent")
        return self._to_result(self._session.move(intent.clip_id, new_start=intent.new_start, target_track_id=intent.target_track_id))

    def apply_trim_start_intent(self, intent: TrimClipStartIntent) -> TimelineEditResult:
        if not isinstance(intent, TrimClipStartIntent):
            raise TypeError("intent must be a TrimClipStartIntent")
        target, current_start = self._clamp_trim_start_intent(intent)
        result = self._session.trim_start(intent.clip_id, new_start=target)
        if (
            not result.accepted
            and current_start is not None
            and target < current_start
            and isinstance(result.error, CoreError)
            and result.error.code == ErrorCode.FRAME_MISALIGNED
        ):
            result = self._retry_trim_start_toward_current(
                intent.clip_id,
                target=target,
                current_start=current_start,
            )
        return self._to_result(result)

    def apply_trim_end_intent(self, intent: TrimClipEndIntent) -> TimelineEditResult:
        if not isinstance(intent, TrimClipEndIntent):
            raise TypeError("intent must be a TrimClipEndIntent")
        target, current_end = self._clamp_trim_end_intent(intent)
        result = self._session.trim_end(intent.clip_id, new_end=target)
        if (
            not result.accepted
            and current_end is not None
            and target > current_end
            and isinstance(result.error, CoreError)
            and result.error.code == ErrorCode.FRAME_MISALIGNED
        ):
            result = self._retry_trim_end_toward_current(
                intent.clip_id,
                target=target,
                current_end=current_end,
            )
        return self._to_result(result)

    def apply_delete_intent(self, intent: DeleteClipIntent) -> TimelineEditResult:
        if not isinstance(intent, DeleteClipIntent):
            raise TypeError("intent must be a DeleteClipIntent")
        return self._to_result(self._session.delete(intent.clip_id))

    def apply_split_intent(self, intent: SplitClipIntent) -> TimelineEditResult:
        if not isinstance(intent, SplitClipIntent):
            raise TypeError("intent must be a SplitClipIntent")
        return self._to_result(self._session.split(intent.clip_id, at=intent.at))

    @property
    def can_undo(self) -> bool:
        return self._session.can_undo

    @property
    def can_redo(self) -> bool:
        return self._session.can_redo

    def undo(self) -> TimelineEditResult:
        return self._to_result(self._session.undo())

    def redo(self) -> TimelineEditResult:
        return self._to_result(self._session.redo())

    def _clamp_trim_start_intent(
        self,
        intent: TrimClipStartIntent,
    ) -> tuple[Time, Time | None]:
        if not isinstance(intent.new_start, Time):
            return intent.new_start, None
        located = self._locate_clip_for_trim(intent.clip_id)
        if located is None:
            return intent.new_start, None
        timeline, track, item, item_index = located
        current_start = item.timeline_range.start
        if intent.new_start >= current_start:
            return intent.new_start, current_start

        lower_bound = Time.zero()
        for _, member_track, member, member_index in self._trim_members(located):
            if member_index > 0:
                lower_bound = max(
                    lower_bound,
                    member_track.items[member_index - 1].timeline_range.end,
                )
            if isinstance(member, MediaClip):
                lower_bound = max(
                    lower_bound,
                    current_start - member.source_range.start,
                )
        target = max(intent.new_start, lower_bound)
        target = _ceil_to_frame(target, timeline.edit_rate)
        if target >= current_start:
            return intent.new_start, current_start
        return target, current_start

    def _clamp_trim_end_intent(
        self,
        intent: TrimClipEndIntent,
    ) -> tuple[Time, Time | None]:
        if not isinstance(intent.new_end, Time):
            return intent.new_end, None
        located = self._locate_clip_for_trim(intent.clip_id)
        if located is None:
            return intent.new_end, None
        timeline, track, item, item_index = located
        current_end = item.timeline_range.end
        if intent.new_end <= current_end:
            return intent.new_end, current_end

        upper_bound = intent.new_end
        for _, member_track, member, member_index in self._trim_members(located):
            if member_index + 1 < len(member_track.items):
                upper_bound = min(
                    upper_bound,
                    member_track.items[member_index + 1].timeline_range.start,
                )
            if isinstance(member, MediaClip):
                stream = self._project.get_asset(member.asset_id).get_stream(
                    member.stream_id
                )
                if stream.duration is not None:
                    upper_bound = min(
                        upper_bound,
                        current_end + (stream.duration - member.source_range.end),
                    )
        target = _floor_to_frame(upper_bound, timeline.edit_rate)
        if target <= current_end:
            return intent.new_end, current_end
        return target, current_end

    def _locate_clip_for_trim(
        self,
        clip_id: EntityId,
    ) -> tuple[Timeline, Track, TimelineItem, int] | None:
        try:
            timeline = self._project.get_timeline(self._timeline_id)
            for track in timeline.tracks:
                for item_index, item in enumerate(track.items):
                    if item.id == clip_id:
                        return timeline, track, item, item_index
            timeline.get_item(clip_id)
        except CoreError:
            return None
        raise AssertionError("Timeline.get_item must reject a Clip absent from all tracks")

    def _trim_members(
        self,
        located: tuple[Timeline, Track, TimelineItem, int],
    ) -> tuple[tuple[Timeline, Track, TimelineItem, int], ...]:
        timeline, _, item, _ = located
        link = timeline.find_av_clip_link_for_clip(item.id)
        if link is None:
            return (located,)
        partner_id = (
            link.audio_clip_id
            if item.id == link.video_clip_id
            else link.video_clip_id
        )
        partner = self._locate_clip_for_trim(partner_id)
        if partner is None:
            raise AssertionError("AVClipLink partner must exist in its Timeline")
        return (located, partner)

    def _retry_trim_start_toward_current(
        self,
        clip_id: EntityId,
        *,
        target: Time,
        current_start: Time,
    ) -> EditSessionResult:
        frame_duration = self._project.get_timeline(
            self._timeline_id
        ).edit_rate.frame_duration
        candidate = target + frame_duration
        while candidate < current_start:
            result = self._session.trim_start(clip_id, new_start=candidate)
            if result.accepted or not (
                isinstance(result.error, CoreError)
                and result.error.code == ErrorCode.FRAME_MISALIGNED
            ):
                return result
            candidate = candidate + frame_duration
        return self._session.trim_start(clip_id, new_start=current_start)

    def _retry_trim_end_toward_current(
        self,
        clip_id: EntityId,
        *,
        target: Time,
        current_end: Time,
    ) -> EditSessionResult:
        frame_duration = self._project.get_timeline(
            self._timeline_id
        ).edit_rate.frame_duration
        candidate = target - frame_duration
        while candidate > current_end:
            result = self._session.trim_end(clip_id, new_end=candidate)
            if result.accepted or not (
                isinstance(result.error, CoreError)
                and result.error.code == ErrorCode.FRAME_MISALIGNED
            ):
                return result
            candidate = candidate - frame_duration
        return self._session.trim_end(clip_id, new_end=current_end)

    def _to_result(self, result: EditSessionResult) -> TimelineEditResult:
        av_preview_state = (
            None if self._av_preview is None else self._av_preview.refresh()
        )
        if av_preview_state is None:
            preview_state = self._preview.refresh()
        else:
            preview_state = self._preview.seek(av_preview_state.video_time)
            # Legacy PreviewState is a compatibility projection only.  The
            # internal v0.9 coordinator remains paused and never owns a timer
            # once AVPreviewCoordinator is present.
            preview_state = replace(
                preview_state,
                is_playing=(
                    av_preview_state.requested_playing
                    and av_preview_state.playback_status
                    not in (
                        PlaybackStatus.ENDED,
                        PlaybackStatus.ERROR,
                        PlaybackStatus.CLOSED,
                    )
                ),
            )
        return TimelineEditResult(
            accepted=result.accepted,
            view_model=self.build_view_model(),
            preview_state=preview_state,
            av_preview_state=av_preview_state,
            error=result.error,
        )

    def save_project(self) -> Path:
        if self._project_json_path is None:
            raise ValueError("project_json_path is required to save project")
        self._project.save_json(self._project_json_path)
        self._session.mark_saved()
        return self._project_json_path


def _floor_to_frame(value: Time, rate: FrameRate) -> Time:
    frame_position = value.to_fraction() * rate.numerator / rate.denominator
    frame_count = frame_position.numerator // frame_position.denominator
    return Time.frames(frame_count, rate)


def _ceil_to_frame(value: Time, rate: FrameRate) -> Time:
    frame_position = value.to_fraction() * rate.numerator / rate.denominator
    frame_count = -(-frame_position.numerator // frame_position.denominator)
    return Time.frames(frame_count, rate)


__all__ = [
    "TimelineEditCoordinator",
    "TimelineEditResult",
]
