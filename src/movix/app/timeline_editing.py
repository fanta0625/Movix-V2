from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from uuid import uuid4

from movix.core import (
    CoreError,
    EntityId,
    FrameRate,
    MediaClip,
    Time,
    Timeline,
    TimelineItem,
    Track,
    TrackKind,
)
from movix.editing.project_edits import (
    AddTrackEdit,
    MoveClipEdit,
    ProjectEditOperation,
    ProjectEditRequest,
    RemoveTrackEdit,
    ReorderTrackEdit,
    RenameTrackEdit,
    ReplaceProgramSettingsEdit,
    SetTrackLockEdit,
    SetTrackSyncLockEdit,
    TrimClipEndEdit,
    TrimClipStartEdit,
)
from movix.editing.project_result import ProjectEditResult
from movix.editing.project_session import ProjectEditSession
from movix.editing.project_session import ProjectEditVersion
from movix.ui import (
    MoveClipIntent,
    TrimClipEndIntent,
    TrimClipStartIntent,
)
from movix.ui.viewmodel import TimelineViewModel

from .project_session import ProjectSession, ProjectSessionObservation


@dataclass(frozen=True, slots=True)
class _TimelineTrimBounds:
    clip_id: EntityId
    start_min: Time
    start_max: Time
    end_min: Time
    end_max: Time | None

    def __post_init__(self) -> None:
        if not isinstance(self.clip_id, str) or not self.clip_id.strip():
            raise ValueError("clip_id must be a non-empty EntityId")
        for name in ("start_min", "start_max", "end_min"):
            if not isinstance(getattr(self, name), Time):
                raise TypeError(f"{name} must be a Time")
        if self.end_max is not None and not isinstance(self.end_max, Time):
            raise TypeError("end_max must be a Time or None")
        if self.start_min > self.start_max:
            raise ValueError("start_min must not exceed start_max")
        if self.end_max is not None and self.end_min > self.end_max:
            raise ValueError("end_min must not exceed end_max")


@dataclass(frozen=True, slots=True)
class _TimelineMoveBounds:
    clip_id: EntityId
    start_min: Time
    start_max: Time | None

    def __post_init__(self) -> None:
        if not isinstance(self.clip_id, str) or not self.clip_id.strip():
            raise ValueError("clip_id must be a non-empty EntityId")
        if not isinstance(self.start_min, Time):
            raise TypeError("start_min must be a Time")
        if self.start_max is not None and not isinstance(self.start_max, Time):
            raise TypeError("start_max must be a Time or None")
        if self.start_max is not None and self.start_min > self.start_max:
            raise ValueError("start_min must not exceed start_max")


class TimelineEditCoordinator:
    """Translate Timeline UI intents for one exact ProjectSession.

    The coordinator owns no Project, history, baseline or revision.  Every
    operation observes and commits through the stable editing façade held by
    the exact ProjectSession.
    """

    __slots__ = (
        "_editing",
        "_project_session",
        "_pixels_per_second",
        "_ruler_height",
        "_tick_interval",
        "_track_gap",
        "_track_height",
    )

    def __init__(
        self,
        *,
        project_session: ProjectSession,
        pixels_per_second: int = 100,
        track_height: int = 64,
        track_gap: int = 4,
        ruler_height: int = 32,
        tick_interval: Time = Time.seconds(1),
    ) -> None:
        if not isinstance(project_session, ProjectSession):
            raise TypeError("project_session must be a ProjectSession")
        self._project_session = project_session
        self._editing = project_session.editing
        self._pixels_per_second = pixels_per_second
        self._track_height = track_height
        self._track_gap = track_gap
        self._ruler_height = ruler_height
        self._tick_interval = tick_interval

    @property
    def session_id(self) -> EntityId:
        return self._project_session.session_id

    @property
    def project_editing(self) -> ProjectEditSession:
        return self._editing

    def observe(self) -> ProjectSessionObservation:
        return self._project_session.observe()

    def build_view_model(self) -> TimelineViewModel:
        observation = self.observe()
        project = observation.project
        if project is None:
            raise RuntimeError("closed ProjectSession has no Timeline view")
        return TimelineViewModel.from_timeline(
            project.timeline,
            edit_rate=project.sequence.program_settings.edit_rate,
            pixels_per_second=self._pixels_per_second,
            track_height=self._track_height,
            track_gap=self._track_gap,
            ruler_height=self._ruler_height,
            tick_interval=self._tick_interval,
        )

    def _trim_bounds_at(
        self,
        clip_id: EntityId,
        *,
        expected: ProjectEditVersion,
    ) -> _TimelineTrimBounds | None:
        observation = self.observe()
        project = observation.project
        if project is None or observation.editing.version != expected:
            return None
        timeline = project.timeline
        located = _locate_timeline_item(timeline, clip_id)
        if located is None:
            return None
        members = _linked_edit_members(timeline, located)
        if members is None:
            return None
        _, _, item, _ = located
        current_start = item.timeline_range.start
        current_end = item.timeline_range.end
        edit_rate = project.sequence.program_settings.edit_rate
        frame_duration = edit_rate.frame_duration
        start_min = Time.zero()
        end_max: Time | None = None
        try:
            for track, member, item_index in members:
                if item_index > 0:
                    start_min = max(
                        start_min,
                        track.items[item_index - 1].timeline_range.end,
                    )
                if item_index + 1 < len(track.items):
                    candidate = track.items[item_index + 1].timeline_range.start
                    end_max = (
                        candidate
                        if end_max is None
                        else min(end_max, candidate)
                    )
                if not isinstance(member, MediaClip):
                    continue
                start_min = max(
                    start_min,
                    current_start - member.source_range.start,
                )
                stream = project.get_asset(member.asset_id).get_stream(
                    member.stream_id
                )
                if stream.duration is not None:
                    candidate = current_end + (
                        stream.duration - member.source_range.end
                    )
                    end_max = candidate if end_max is None else min(
                        end_max,
                        candidate,
                    )
        except CoreError:
            return None
        start_min = _ceil_to_frame(start_min, edit_rate)
        end_max = (
            None if end_max is None else _floor_to_frame(end_max, edit_rate)
        )
        return _TimelineTrimBounds(
            clip_id=clip_id,
            start_min=start_min,
            start_max=current_end - frame_duration,
            end_min=current_start + frame_duration,
            end_max=end_max,
        )

    def _move_bounds_at(
        self,
        clip_id: EntityId,
        *,
        expected: ProjectEditVersion,
    ) -> _TimelineMoveBounds | None:
        observation = self.observe()
        project = observation.project
        if project is None or observation.editing.version != expected:
            return None
        located = _locate_timeline_item(project.timeline, clip_id)
        if located is None:
            return None
        members = _linked_edit_members(project.timeline, located)
        if members is None:
            return None

        start_min = Time.zero()
        start_max: Time | None = None
        current_start = located[2].timeline_range.start
        for track, member, item_index in members:
            member_min = Time.zero()
            if item_index > 0:
                member_min = track.items[item_index - 1].timeline_range.end
            start_min = max(start_min, member_min)
            if item_index + 1 < len(track.items):
                member_max = (
                    track.items[item_index + 1].timeline_range.start
                    - member.timeline_range.duration
                )
                start_max = (
                    member_max
                    if start_max is None
                    else min(start_max, member_max)
                )
        if current_start < start_min or (
            start_max is not None and current_start > start_max
        ):
            return None
        return _TimelineMoveBounds(
            clip_id=clip_id,
            start_min=start_min,
            start_max=start_max,
        )

    def execute(
        self,
        *operations: ProjectEditOperation,
        name: str,
        impact_summary: tuple[str, ...] = (),
        transaction_id: EntityId | None = None,
        expected: ProjectEditVersion | None = None,
    ) -> ProjectEditResult:
        observation = self.observe()
        return self._editing.execute(
            ProjectEditRequest(
                expected=(
                    observation.editing.version
                    if expected is None
                    else expected
                ),
                operations=tuple(operations),
                name=name,
                impact_summary=impact_summary,
                transaction_id=transaction_id,
            )
        )

    def apply_move_intent(self, intent: MoveClipIntent) -> ProjectEditResult:
        if not isinstance(intent, MoveClipIntent):
            raise TypeError("intent must be a MoveClipIntent")
        return self.execute(
            MoveClipEdit(
                clip_id=intent.clip_id,
                new_start=intent.new_start,
                target_track_id=intent.target_track_id,
            ),
            name="Move clip",
            impact_summary=(intent.clip_id,),
        )

    def apply_trim_start_intent(
        self, intent: TrimClipStartIntent
    ) -> ProjectEditResult:
        if not isinstance(intent, TrimClipStartIntent):
            raise TypeError("intent must be a TrimClipStartIntent")
        return self.execute(
            TrimClipStartEdit(intent.clip_id, intent.new_start),
            name="Trim clip start",
            impact_summary=(intent.clip_id,),
        )

    def apply_trim_end_intent(
        self, intent: TrimClipEndIntent
    ) -> ProjectEditResult:
        if not isinstance(intent, TrimClipEndIntent):
            raise TypeError("intent must be a TrimClipEndIntent")
        return self.execute(
            TrimClipEndEdit(intent.clip_id, intent.new_end),
            name="Trim clip end",
            impact_summary=(intent.clip_id,),
        )

    def _apply_drag_intent_at(
        self,
        intent: MoveClipIntent | TrimClipStartIntent | TrimClipEndIntent,
        *,
        expected: ProjectEditVersion,
    ) -> ProjectEditResult:
        """Translate one exact drag intent using its drag-start edit version."""

        if isinstance(intent, MoveClipIntent):
            operation = MoveClipEdit(
                clip_id=intent.clip_id,
                new_start=intent.new_start,
                target_track_id=intent.target_track_id,
            )
            name = "Move clip"
        elif isinstance(intent, TrimClipStartIntent):
            operation = TrimClipStartEdit(intent.clip_id, intent.new_start)
            name = "Trim clip start"
        elif isinstance(intent, TrimClipEndIntent):
            operation = TrimClipEndEdit(intent.clip_id, intent.new_end)
            name = "Trim clip end"
        else:
            raise TypeError("intent must be a typed Timeline drag intent")
        return self._editing.execute(
            ProjectEditRequest(
                expected=expected,
                operations=(operation,),
                name=name,
                impact_summary=(intent.clip_id,),
            )
        )

    def replace_program_settings(
        self,
        operation: ReplaceProgramSettingsEdit,
    ) -> ProjectEditResult:
        if not isinstance(operation, ReplaceProgramSettingsEdit):
            raise TypeError("operation must be a ReplaceProgramSettingsEdit")
        return self.execute(
            operation,
            name="Replace program settings",
            impact_summary=("program_settings",),
        )

    def rename_track(
        self,
        track_id: EntityId,
        new_name: str,
        *,
        expected: ProjectEditVersion | None = None,
    ) -> ProjectEditResult:
        return self.execute(
            RenameTrackEdit(track_id=track_id, new_name=new_name),
            name="Rename track",
            impact_summary=(track_id,),
            expected=expected,
        )

    def reorder_track(
        self,
        track_id: EntityId,
        target_ordinal: int,
        *,
        expected: ProjectEditVersion | None = None,
    ) -> ProjectEditResult:
        return self.execute(
            ReorderTrackEdit(
                track_id=track_id,
                target_ordinal=target_ordinal,
            ),
            name="Reorder track",
            impact_summary=(track_id,),
            expected=expected,
        )

    def add_track(
        self,
        kind: TrackKind,
        name: str | None = None,
        *,
        track_id: EntityId | None = None,
        expected: ProjectEditVersion | None = None,
    ) -> ProjectEditResult:
        if not isinstance(kind, TrackKind):
            raise TypeError("kind must be a TrackKind")
        if kind not in (TrackKind.VIDEO, TrackKind.AUDIO):
            raise ValueError("kind must be VIDEO or AUDIO")

        observation = self.observe()
        timeline = observation.project.timeline

        if name is not None and not isinstance(name, str):
            raise TypeError("name must be a string or None")

        if name is not None and name.strip():
            resolved_name = name.strip()
        else:
            resolved_name = _generate_default_track_name(timeline, kind)

        resolved_track_id = str(uuid4()) if track_id is None else track_id

        operation = AddTrackEdit(
            kind=kind,
            name=resolved_name,
            track_id=resolved_track_id,
        )
        return self.execute(
            operation,
            name=f"Add {kind.value} track",
            impact_summary=(resolved_track_id,),
            expected=expected,
        )

    def remove_track(
        self,
        track_id: EntityId,
        *,
        expected: ProjectEditVersion | None = None,
    ) -> ProjectEditResult:
        return self.execute(
            RemoveTrackEdit(track_id=track_id),
            name="Remove track",
            impact_summary=(track_id,),
            expected=expected,
        )

    def set_track_lock(
        self,
        track_id: EntityId,
        locked: bool,
        *,
        expected: ProjectEditVersion | None = None,
    ) -> ProjectEditResult:
        if not isinstance(locked, bool):
            raise TypeError("locked must be a bool")
        return self.execute(
            SetTrackLockEdit(track_id=track_id, locked=locked),
            name="Set track lock",
            impact_summary=(track_id,),
            expected=expected,
        )

    def set_track_sync_lock(
        self,
        track_id: EntityId,
        sync_locked: bool,
        *,
        expected: ProjectEditVersion | None = None,
    ) -> ProjectEditResult:
        if not isinstance(sync_locked, bool):
            raise TypeError("sync_locked must be a bool")
        return self.execute(
            SetTrackSyncLockEdit(
                track_id=track_id,
                sync_locked=sync_locked,
            ),
            name="Set track sync lock",
            impact_summary=(track_id,),
            expected=expected,
        )


def _generate_default_track_name(timeline: Timeline, kind: TrackKind) -> str:
    prefix = "V" if kind == TrackKind.VIDEO else "A"
    existing_names = {track.name for track in timeline.tracks}
    max_num = 0
    for track in timeline.tracks:
        if track.kind == kind and track.name.startswith(prefix):
            suffix = track.name[len(prefix):]
            if suffix.isdigit():
                max_num = max(max_num, int(suffix))
    candidate_num = max_num + 1 if max_num > 0 else 1
    candidate_name = f"{prefix}{candidate_num}"
    while candidate_name in existing_names:
        candidate_num += 1
        candidate_name = f"{prefix}{candidate_num}"
    return candidate_name


def _locate_timeline_item(
    timeline: Timeline,
    clip_id: EntityId,
) -> tuple[Timeline, Track, TimelineItem, int] | None:
    for track in timeline.tracks:
        for item_index, item in enumerate(track.items):
            if item.id == clip_id:
                return timeline, track, item, item_index
    return None


def _linked_edit_members(
    timeline: Timeline,
    located: tuple[Timeline, Track, TimelineItem, int],
) -> tuple[tuple[Track, TimelineItem, int], ...] | None:
    _, track, item, item_index = located
    link = timeline.find_av_clip_link_for_clip(item.id)
    if link is None:
        return ((track, item, item_index),)
    partner_id = (
        link.audio_clip_id
        if item.id == link.video_clip_id
        else link.video_clip_id
    )
    partner = _locate_timeline_item(timeline, partner_id)
    if partner is None:
        return None
    _, partner_track, partner_item, partner_index = partner
    return (
        (track, item, item_index),
        (partner_track, partner_item, partner_index),
    )


def _floor_to_frame(value: Time, edit_rate: FrameRate) -> Time:
    frame_position = value.to_fraction() * Fraction(
        edit_rate.numerator,
        edit_rate.denominator,
    )
    frame_count = frame_position.numerator // frame_position.denominator
    return Time.frames(frame_count, edit_rate)


def _ceil_to_frame(value: Time, edit_rate: FrameRate) -> Time:
    frame_position = value.to_fraction() * Fraction(
        edit_rate.numerator,
        edit_rate.denominator,
    )
    frame_count = -(-frame_position.numerator // frame_position.denominator)
    return Time.frames(frame_count, edit_rate)


__all__ = ["TimelineEditCoordinator"]
