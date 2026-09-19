from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from uuid import uuid4

from movix.core import (
    ConformPolicy,
    CoreError,
    EntityId,
    FrameRate,
    MarkerColor,
    MediaClip,
    Project,
    TextClip,
    Time,
    TimeRange,
    Timeline,
    TimelineItem,
    Track,
    TrackKind,
)
from movix.editing.project_edits import (
    AddSequenceMarkerEdit,
    AddTrackEdit,
    AppendClipsEdit,
    DeleteSequenceMarkerEdit,
    InsertClipsEdit,
    MoveClipEdit,
    MoveClipsEdit,
    MoveSequenceMarkerEdit,
    OverwriteClipsEdit,
    PlaceClipsEdit,
    ProjectEditOperation,
    ProjectEditRequest,
    RecolorSequenceMarkerEdit,
    RemoveTrackEdit,
    RenameSequenceMarkerEdit,
    ReorderTrackEdit,
    RenameTrackEdit,
    ReplaceProgramSettingsEdit,
    RippleTrimClipEndEdit,
    RippleTrimClipStartEdit,
    RollTrimEdit,
    SetClipMuteEdit,
    SetMainVideoTrackEdit,
    SetTrackLockEdit,
    SetTrackMuteEdit,
    SetTrackSoloEdit,
    SetTrackSyncLockEdit,
    SlideClipEdit,
    SlipClipEdit,
    TrimClipEndEdit,
    TrimClipStartEdit,
)
from movix.editing.project_result import (
    ProjectEditingError,
    ProjectEditingErrorCode,
    ProjectEditResult,
    ProjectEditStatus,
)
from movix.editing.project_session import ProjectEditSession
from movix.editing.project_session import ProjectEditVersion
from movix.ui import (
    MoveClipIntent,
    RippleTrimClipEndIntent,
    RippleTrimClipStartIntent,
    RollTrimIntent,
    SlideClipIntent,
    SlipClipIntent,
    TrimClipEndIntent,
    TrimClipStartIntent,
)
from movix.ui.viewmodel import TimelineViewModel

from .magnetic import MagneticPlanRejection, plan_magnetic_move
from .project_session import ProjectSession, ProjectSessionObservation
from .target_patch import MediaDropNewTrack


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
class _TimelineRippleTrimBounds:
    """Press-time frozen bounds for ripple trim gestures."""

    clip_id: EntityId
    start_min: Time        # leftmost new_start (source handle limited)
    start_max: Time        # rightmost new_start (one frame before current end)
    end_min: Time          # leftmost new_end (one frame after current start)
    end_max: Time | None   # rightmost new_end (source handle; None = unlimited)
    # Participating shift tracks (resolved at press time)
    shift_track_ids: tuple[EntityId, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.clip_id, str) or not self.clip_id.strip():
            raise ValueError("clip_id must be a non-empty EntityId")


@dataclass(frozen=True, slots=True)
class _TimelineRollTrimBounds:
    """Press-time frozen bounds for roll trim gestures."""

    clip_id: EntityId       # left (primary) Clip
    right_clip_id: EntityId # right adjacent Clip
    delta_min: Time         # most-negative delta allowed (trim left / extend right)
    delta_max: Time         # most-positive delta allowed (extend left / trim right)

    def __post_init__(self) -> None:
        if not isinstance(self.clip_id, str) or not self.clip_id.strip():
            raise ValueError("clip_id must be a non-empty EntityId")
        if not isinstance(self.right_clip_id, str) or not self.right_clip_id.strip():
            raise ValueError("right_clip_id must be a non-empty EntityId")


@dataclass(frozen=True, slots=True)
class _TimelineSlipBounds:
    """Press-time frozen bounds for slip gestures, expressed in source time."""

    clip_id: EntityId
    delta_min: Time
    delta_max: Time | None

    def __post_init__(self) -> None:
        if not isinstance(self.clip_id, str) or not self.clip_id.strip():
            raise ValueError("clip_id must be a non-empty EntityId")
        if not isinstance(self.delta_min, Time):
            raise TypeError("delta_min must be a Time")
        if self.delta_max is not None and not isinstance(self.delta_max, Time):
            raise TypeError("delta_max must be a Time or None")
        if self.delta_max is not None and self.delta_min > self.delta_max:
            raise ValueError("delta_min must not exceed delta_max")


@dataclass(frozen=True, slots=True)
class _TimelineSlideBounds:
    """Press-time frozen bounds for slide gestures, expressed in Timeline time."""

    clip_id: EntityId
    delta_min: Time
    delta_max: Time
    left_clip_ids: tuple[EntityId, ...]
    right_clip_ids: tuple[EntityId, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.clip_id, str) or not self.clip_id.strip():
            raise ValueError("clip_id must be a non-empty EntityId")
        if not isinstance(self.delta_min, Time):
            raise TypeError("delta_min must be a Time")
        if not isinstance(self.delta_max, Time):
            raise TypeError("delta_max must be a Time")
        if self.delta_min > self.delta_max:
            raise ValueError("delta_min must not exceed delta_max")
        if not self.left_clip_ids or not self.right_clip_ids:
            raise ValueError("slide bounds require adjacent neighbour Clips")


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


@dataclass(frozen=True, slots=True)
class _TimelineBatchMoveMember:
    """One frozen participant of a single selection move gesture."""

    clip_id: EntityId
    track_id: EntityId
    start: Time
    duration: Time


@dataclass(frozen=True, slots=True)
class _TimelineBatchMoveTarget:
    """One kind-compatible, unlocked primary target Track frozen at press.

    ``TE-REQ-056`` free drag visual: the press freezes *which* Tracks the
    gesture may target, not a single contiguous free gap. The exact drop time
    on the hovered Track is decided at release against the same final-state
    collision owner the commit uses, so one press-time gap can never limit the
    whole gesture.
    """

    track_id: EntityId


@dataclass(frozen=True, slots=True)
class _TimelineBatchMoveCandidate:
    """One exact release-time Move candidate and its structured blocker.

    ``operation`` is the same ``MoveClipsEdit`` the release would submit, built
    from the frozen members and the exact pointer time; it is ``None`` only when
    an app planner already reported a typed rejection. ``blocker`` is the
    structured cause code (``clip_overlap``, ``track_type_mismatch``,
    ``track_locked``, ...) or ``None`` when the final state is legal.
    """

    operation: MoveClipsEdit | None
    blocker: str | None


@dataclass(frozen=True, slots=True)
class _TimelineBatchMovePlan:
    """Immutable press-time plan for one atomic selection move gesture."""

    primary_clip_id: EntityId
    primary_track_id: EntityId
    primary_start: Time
    members: tuple[_TimelineBatchMoveMember, ...]
    targets: tuple[_TimelineBatchMoveTarget, ...]
    new_track: Track | None = None
    new_companion_clip_id: EntityId | None = None
    new_companion_track: Track | None = None

    def __post_init__(self) -> None:
        if not any(
            member.clip_id == self.primary_clip_id for member in self.members
        ):
            raise ValueError("plan members must include the primary Clip")
        if not any(
            target.track_id == self.primary_track_id
            for target in self.targets
        ):
            raise ValueError("plan targets must include the primary Track")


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
            main_video_track_id=project.sequence.main_video_track_id,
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

    def _batch_move_plan_at(
        self,
        primary_clip_id: EntityId,
        selected_clip_ids: tuple[EntityId, ...],
        *,
        expected: ProjectEditVersion,
    ) -> _TimelineBatchMovePlan | None:
        """Freeze the exact selection batch and its compatible target Tracks.

        ``TE-REQ-056``: the press freezes the selection closure and which
        kind-compatible, unlocked Tracks the gesture may target. It does not
        freeze a single contiguous free gap; the exact drop time on the hovered
        Track is decided at release by
        :meth:`_batch_move_candidate_at`.
        """

        observation = self.observe()
        project = observation.project
        if project is None or observation.editing.version != expected:
            return None
        timeline = project.timeline
        primary_located = _locate_timeline_item(timeline, primary_clip_id)
        if primary_located is None:
            return None
        _, primary_track, primary_item, _ = primary_located
        primary_start = primary_item.timeline_range.start

        member_ids: list[EntityId] = []
        for clip_id in (primary_clip_id, *selected_clip_ids):
            if clip_id in member_ids:
                continue
            if _locate_timeline_item(timeline, clip_id) is None:
                continue
            member_ids.append(clip_id)
        for clip_id in tuple(member_ids):
            link = timeline.find_av_clip_link_for_clip(clip_id)
            if link is None:
                continue
            companion_id = (
                link.audio_clip_id
                if clip_id == link.video_clip_id
                else link.video_clip_id
            )
            if (
                companion_id not in member_ids
                and _locate_timeline_item(timeline, companion_id) is not None
            ):
                member_ids.append(companion_id)

        members: list[_TimelineBatchMoveMember] = []
        for clip_id in member_ids:
            located = _locate_timeline_item(timeline, clip_id)
            if located is None:
                return None
            _, track, item, _ = located
            members.append(
                _TimelineBatchMoveMember(
                    clip_id=clip_id,
                    track_id=track.id,
                    start=item.timeline_range.start,
                    duration=item.timeline_range.duration,
                )
            )
        source_locked = any(
            timeline.get_track(member.track_id).locked for member in members
        )

        targets: list[_TimelineBatchMoveTarget] = []
        for candidate in timeline.tracks:
            if candidate.kind != primary_track.kind:
                continue
            if candidate.id != primary_track.id and (
                candidate.locked or source_locked
            ):
                continue
            targets.append(_TimelineBatchMoveTarget(track_id=candidate.id))
        if not targets:
            return None
        new_track = (
            Track(
                id=str(uuid4()),
                name=_generate_default_track_name(timeline, primary_track.kind),
                kind=primary_track.kind,
            )
            if primary_track.kind in (TrackKind.VIDEO, TrackKind.AUDIO)
            else None
        )
        companion_clip_id: EntityId | None = None
        companion_track: Track | None = None
        primary_link = timeline.find_av_clip_link_for_clip(primary_clip_id)
        if primary_link is not None and new_track is not None:
            companion_clip_id = (
                primary_link.audio_clip_id
                if primary_clip_id == primary_link.video_clip_id
                else primary_link.video_clip_id
            )
            companion_located = _locate_timeline_item(
                timeline, companion_clip_id
            )
            if companion_located is not None:
                _, companion_source, _, _ = companion_located
                companion_track = Track(
                    id=str(uuid4()),
                    name=_generate_default_track_name(
                        timeline, companion_source.kind
                    ),
                    kind=companion_source.kind,
                )
        return _TimelineBatchMovePlan(
            primary_clip_id=primary_clip_id,
            primary_track_id=primary_track.id,
            primary_start=primary_start,
            members=tuple(members),
            targets=tuple(targets),
            new_track=new_track,
            new_companion_clip_id=companion_clip_id,
            new_companion_track=companion_track,
        )

    def _batch_move_candidate_at(
        self,
        plan: _TimelineBatchMovePlan,
        *,
        target_track_id: EntityId | None,
        new_start: Time,
        expected: ProjectEditVersion,
        magnetic_main_track_id: EntityId | None = None,
    ) -> _TimelineBatchMoveCandidate | None:
        """Evaluate one exact release candidate on the hovered Track.

        ``TE-REQ-056``: the press freezes the members and the compatible Track
        set, but the exact drop time is only known at release. This returns the
        same ``MoveClipsEdit`` the commit would submit plus a structured
        blocker derived from the same final-state collision owner (the Core
        ``Track`` layout rule), so the transient visual, the drag feedback and
        the release agree without any press-time gap clamp. It observes the
        Project only; it never writes Project, history, dirty or revision.
        """

        if not isinstance(new_start, Time):
            raise TypeError("new_start must be a Time")
        observation = self.observe()
        project = observation.project
        if project is None or observation.editing.version != expected:
            return None
        timeline = project.timeline
        if plan.new_track is not None and target_track_id == plan.new_track.id:
            added_tracks = (plan.new_track,) + (
                ()
                if plan.new_companion_track is None
                else (plan.new_companion_track,)
            )
            timeline = Timeline(
                id=timeline.id,
                name=timeline.name,
                tracks=(*timeline.tracks, *added_tracks),
                metadata=timeline.metadata,
                av_clip_links=timeline.av_clip_links,
            )
        try:
            primary_track = timeline.get_track(plan.primary_track_id)
            effective_target = (
                plan.primary_track_id
                if target_track_id is None
                else target_track_id
            )
            target_track = timeline.get_track(effective_target)
            member_tracks = tuple(
                timeline.get_track(member.track_id)
                for member in plan.members
            )
        except CoreError:
            # A hovered lane or member that is not part of this frozen revision
            # carries no candidate; release still targets the hovered Track and
            # the owner rejects it structurally.
            return None
        if target_track.kind is not primary_track.kind:
            return _TimelineBatchMoveCandidate(None, "track_type_mismatch")
        if target_track.locked and effective_target != plan.primary_track_id:
            return _TimelineBatchMoveCandidate(None, "track_locked")
        if any(track.locked for track in member_tracks):
            return _TimelineBatchMoveCandidate(None, "track_locked")
        if new_start < Time.zero():
            return _TimelineBatchMoveCandidate(None, "invalid_time")
        operation: MoveClipsEdit | None
        if magnetic_main_track_id is not None and (
            plan.primary_track_id == magnetic_main_track_id
            or effective_target == magnetic_main_track_id
        ):
            magnetic = plan_magnetic_move(
                timeline=timeline,
                main_track_id=magnetic_main_track_id,
                primary_clip_id=plan.primary_clip_id,
                selected_clip_ids=tuple(
                    member.clip_id for member in plan.members
                ),
                target_track_id=effective_target,
                at=new_start,
                companion_track_id=(
                    plan.new_companion_track.id
                    if plan.new_track is not None
                    and effective_target == plan.new_track.id
                    and plan.new_companion_track is not None
                    else None
                ),
            )
            if isinstance(magnetic, MagneticPlanRejection):
                return _TimelineBatchMoveCandidate(None, magnetic.code.value)
            operation = next(
                (
                    entry
                    for entry in magnetic
                    if isinstance(entry, MoveClipsEdit)
                ),
                None,
            )
        else:
            operation = _batch_move_operation(
                plan,
                target_track_id=effective_target,
                new_start=new_start,
            )
        if (
            operation is not None
            and plan.new_track is not None
            and effective_target == plan.new_track.id
            and plan.new_companion_clip_id is not None
            and plan.new_companion_track is not None
        ):
            operation = MoveClipsEdit(
                tuple(
                    MoveClipEdit(
                        clip_id=move.clip_id,
                        new_start=move.new_start,
                        target_track_id=(
                            plan.new_companion_track.id
                            if move.clip_id == plan.new_companion_clip_id
                            else move.target_track_id
                        ),
                    )
                    for move in operation.moves
                )
            )
        if operation is None:
            return _TimelineBatchMoveCandidate(None, None)
        return _TimelineBatchMoveCandidate(
            operation=operation,
            blocker=_move_operation_blocker(timeline, operation),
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

    def apply_ripple_trim_start_intent(
        self, intent: RippleTrimClipStartIntent
    ) -> ProjectEditResult:
        """Commit a ripple trim start gesture as one atomic history entry."""
        if not isinstance(intent, RippleTrimClipStartIntent):
            raise TypeError("intent must be a RippleTrimClipStartIntent")
        return self.execute(
            RippleTrimClipStartEdit(intent.clip_id, intent.new_start),
            name="Ripple trim start",
            impact_summary=(intent.clip_id,),
        )

    def apply_ripple_trim_end_intent(
        self, intent: RippleTrimClipEndIntent
    ) -> ProjectEditResult:
        """Commit a ripple trim end gesture as one atomic history entry."""
        if not isinstance(intent, RippleTrimClipEndIntent):
            raise TypeError("intent must be a RippleTrimClipEndIntent")
        return self.execute(
            RippleTrimClipEndEdit(intent.clip_id, intent.new_end),
            name="Ripple trim end",
            impact_summary=(intent.clip_id,),
        )

    def apply_roll_trim_intent(
        self, intent: RollTrimIntent
    ) -> ProjectEditResult:
        """Commit a roll trim gesture as one atomic history entry."""
        if not isinstance(intent, RollTrimIntent):
            raise TypeError("intent must be a RollTrimIntent")
        return self.execute(
            RollTrimEdit(intent.clip_id, intent.delta),
            name="Roll trim",
            impact_summary=(intent.clip_id,),
        )

    def apply_slip_intent(self, intent: SlipClipIntent) -> ProjectEditResult:
        """Commit a slip gesture as one atomic history entry."""
        if not isinstance(intent, SlipClipIntent):
            raise TypeError("intent must be a SlipClipIntent")
        return self.execute(
            SlipClipEdit(intent.clip_id, intent.delta),
            name="Slip clip",
            impact_summary=(intent.clip_id,),
        )

    def apply_slide_intent(self, intent: SlideClipIntent) -> ProjectEditResult:
        """Commit a slide gesture as one atomic history entry."""
        if not isinstance(intent, SlideClipIntent):
            raise TypeError("intent must be a SlideClipIntent")
        return self.execute(
            SlideClipEdit(intent.clip_id, intent.delta),
            name="Slide clip",
            impact_summary=(intent.clip_id,),
        )

    def _ripple_trim_bounds_at(
        self,
        clip_id: EntityId,
        *,
        expected: ProjectEditVersion,
    ) -> _TimelineRippleTrimBounds | None:
        """Compute and freeze ripple trim bounds at gesture press time."""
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
        start_min: Time | None = None
        end_max: Time | None = None
        try:
            for track, member, item_index in members:
                if not isinstance(member, MediaClip):
                    continue
                candidate = current_start - member.source_range.start
                start_min = candidate if start_min is None else max(start_min, candidate)
                stream = project.get_asset(member.asset_id).get_stream(member.stream_id)
                if stream.duration is not None:
                    candidate = current_end + (stream.duration - member.source_range.end)
                    end_max = candidate if end_max is None else min(end_max, candidate)
        except CoreError:
            return None
        if start_min is None:
            start_min = current_start
        start_min = _ceil_to_frame(start_min, edit_rate)
        end_max = None if end_max is None else _floor_to_frame(end_max, edit_rate)
        # Determine participating shift tracks (sync-locked, non-locked, non-primary)
        primary_track_id = located[1].id
        shift_ids = tuple(
            t.id
            for t in timeline.tracks
            if t.id != primary_track_id and t.sync_locked
        )
        return _TimelineRippleTrimBounds(
            clip_id=clip_id,
            start_min=start_min,
            start_max=current_end - frame_duration,
            end_min=current_start + frame_duration,
            end_max=end_max,
            shift_track_ids=shift_ids,
        )

    def _roll_trim_bounds_at(
        self,
        clip_id: EntityId,
        *,
        expected: ProjectEditVersion,
    ) -> _TimelineRollTrimBounds | None:
        """Compute and freeze roll trim bounds at gesture press time."""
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
        _, _, item, item_index = located
        edit_rate = project.sequence.program_settings.edit_rate
        frame_duration = edit_rate.frame_duration

        # Find the right adjacent Clip on primary track
        primary_track = located[1]
        if item_index + 1 >= len(primary_track.items):
            return None  # No right adjacent Clip; roll not possible
        right_item = primary_track.items[item_index + 1]
        if right_item.timeline_range.start != item.timeline_range.end:
            return None  # Gap exists; roll not possible

        # delta_max: how much we can extend left / trim right
        # Constrained by: left Clip source handle right side, right Clip minimum 1 frame
        delta_max_from_right_min = right_item.timeline_range.duration - frame_duration
        delta_max_from_left_source: Time | None = None
        if isinstance(item, MediaClip):
            stream = project.get_asset(item.asset_id).get_stream(item.stream_id)
            if stream.duration is not None:
                delta_max_from_left_source = stream.duration - item.source_range.end
        if delta_max_from_left_source is not None:
            delta_max = min(delta_max_from_right_min, delta_max_from_left_source)
        else:
            delta_max = delta_max_from_right_min
        delta_max = _floor_to_frame(delta_max, edit_rate)

        # delta_min: how much we can trim left / extend right (negative)
        delta_min_from_left_min = -(item.timeline_range.duration - frame_duration)
        delta_min_from_right_source: Time | None = None
        if isinstance(right_item, MediaClip):
            right_stream = project.get_asset(right_item.asset_id).get_stream(right_item.stream_id)
            delta_min_from_right_source = -right_item.source_range.start
        if delta_min_from_right_source is not None:
            delta_min = max(delta_min_from_left_min, delta_min_from_right_source)
        else:
            delta_min = delta_min_from_left_min
        delta_min = _ceil_to_frame(delta_min, edit_rate)

        if delta_min >= delta_max:
            return None  # No room to roll
        return _TimelineRollTrimBounds(
            clip_id=clip_id,
            right_clip_id=right_item.id,
            delta_min=delta_min,
            delta_max=delta_max,
        )

    def _slip_bounds_at(
        self,
        clip_id: EntityId,
        *,
        expected: ProjectEditVersion,
    ) -> _TimelineSlipBounds | None:
        """Freeze a slip gesture's exact source-time delta window."""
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
        edit_rate = project.sequence.program_settings.edit_rate
        delta_min: Time | None = None
        delta_max: Time | None = None
        try:
            for track, member, _ in members:
                if track.locked:
                    return None
                if not isinstance(member, MediaClip):
                    return None
                candidate_min = Time.zero() - member.source_range.start
                delta_min = (
                    candidate_min
                    if delta_min is None
                    else max(delta_min, candidate_min)
                )
                stream = project.get_asset(member.asset_id).get_stream(
                    member.stream_id
                )
                if stream.duration is None:
                    continue
                candidate = stream.duration - member.source_range.end
                delta_max = candidate if delta_max is None else min(
                    delta_max,
                    candidate,
                )
        except CoreError:
            return None
        resolved_min = Time.zero() if delta_min is None else delta_min
        delta_min = _ceil_to_frame(resolved_min, edit_rate)
        if delta_max is not None:
            delta_max = _floor_to_frame(delta_max, edit_rate)
        if delta_max is not None and delta_min > delta_max:
            return None
        if delta_max is not None and delta_min == delta_max:
            return None
        return _TimelineSlipBounds(
            clip_id=clip_id,
            delta_min=delta_min,
            delta_max=delta_max,
        )

    def _slide_bounds_at(
        self,
        clip_id: EntityId,
        *,
        expected: ProjectEditVersion,
    ) -> _TimelineSlideBounds | None:
        """Freeze a slide gesture's exact Timeline delta window."""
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
        edit_rate = project.sequence.program_settings.edit_rate
        frame_duration = edit_rate.frame_duration

        left_neighbours: dict[EntityId, tuple[Track, TimelineItem]] = {}
        right_neighbours: dict[EntityId, tuple[Track, TimelineItem]] = {}
        try:
            for track, member, item_index in members:
                if track.locked:
                    return None
                if item_index == 0:
                    return None
                left = track.items[item_index - 1]
                if left.timeline_range.end != member.timeline_range.start:
                    return None
                if item_index + 1 >= len(track.items):
                    return None
                right = track.items[item_index + 1]
                if right.timeline_range.start != member.timeline_range.end:
                    return None
                left_neighbours[left.id] = (track, left)
                right_neighbours[right.id] = (track, right)
        except CoreError:
            return None

        for neighbours in (left_neighbours, right_neighbours):
            for neighbour_id in neighbours:
                link = timeline.find_av_clip_link_for_clip(neighbour_id)
                if link is None:
                    continue
                companion_id = (
                    link.audio_clip_id
                    if neighbour_id == link.video_clip_id
                    else link.video_clip_id
                )
                if companion_id not in neighbours:
                    return None

        delta_min: Time | None = None
        delta_max: Time | None = None
        try:
            for neighbour_track, left in left_neighbours.values():
                if neighbour_track.locked:
                    return None
                candidate_min = frame_duration - left.timeline_range.duration
                delta_min = (
                    candidate_min
                    if delta_min is None
                    else max(delta_min, candidate_min)
                )
                if isinstance(left, MediaClip):
                    stream = project.get_asset(left.asset_id).get_stream(
                        left.stream_id
                    )
                    if stream.duration is not None:
                        candidate = stream.duration - left.source_range.end
                        delta_max = candidate if delta_max is None else min(
                            delta_max,
                            candidate,
                        )
            for neighbour_track, right in right_neighbours.values():
                if neighbour_track.locked:
                    return None
                candidate = right.timeline_range.duration - frame_duration
                delta_max = candidate if delta_max is None else min(
                    delta_max,
                    candidate,
                )
                if isinstance(right, MediaClip):
                    candidate_min = Time.zero() - right.source_range.start
                    delta_min = (
                        candidate_min
                        if delta_min is None
                        else max(delta_min, candidate_min)
                    )
        except CoreError:
            return None
        resolved_min = Time.zero() if delta_min is None else delta_min
        delta_min = _ceil_to_frame(resolved_min, edit_rate)
        if delta_max is None:
            return None
        delta_max = _floor_to_frame(delta_max, edit_rate)
        if delta_min >= delta_max:
            return None
        return _TimelineSlideBounds(
            clip_id=clip_id,
            delta_min=delta_min,
            delta_max=delta_max,
            left_clip_ids=tuple(left_neighbours),
            right_clip_ids=tuple(right_neighbours),
        )

    def _apply_drag_intent_at(
        self,
        intent: MoveClipIntent | TrimClipStartIntent | TrimClipEndIntent | RippleTrimClipStartIntent | RippleTrimClipEndIntent | RollTrimIntent | SlipClipIntent | SlideClipIntent,
        *,
        expected: ProjectEditVersion,
    ) -> ProjectEditResult:
        """Translate one exact drag intent using its drag-start edit version."""

        if isinstance(intent, MoveClipIntent):
            operation: ProjectEditOperation = MoveClipEdit(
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
        elif isinstance(intent, RippleTrimClipStartIntent):
            operation = RippleTrimClipStartEdit(intent.clip_id, intent.new_start)
            name = "Ripple trim start"
        elif isinstance(intent, RippleTrimClipEndIntent):
            operation = RippleTrimClipEndEdit(intent.clip_id, intent.new_end)
            name = "Ripple trim end"
        elif isinstance(intent, RollTrimIntent):
            operation = RollTrimEdit(intent.clip_id, intent.delta)
            name = "Roll trim"
        elif isinstance(intent, SlipClipIntent):
            operation = SlipClipEdit(intent.clip_id, intent.delta)
            name = "Slip clip"
        elif isinstance(intent, SlideClipIntent):
            operation = SlideClipEdit(intent.clip_id, intent.delta)
            name = "Slide clip"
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

    def _apply_move_batch_at(
        self,
        operation: MoveClipsEdit,
        *,
        expected: ProjectEditVersion,
    ) -> ProjectEditResult:
        """Submit one exact atomic selection move at its drag-start version."""

        if not isinstance(operation, MoveClipsEdit):
            raise TypeError("operation must be a MoveClipsEdit")
        return self._editing.execute(
            ProjectEditRequest(
                expected=expected,
                operations=(operation,),
                name="Move clip",
                impact_summary=tuple(
                    move.clip_id for move in operation.moves
                ),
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

    def set_main_video_track(
        self,
        track_id: EntityId | None,
        *,
        expected: ProjectEditVersion | None = None,
    ) -> ProjectEditResult:
        if track_id is None:
            name = "Clear main video track"
            impact_summary: tuple[str, ...] = ()
        else:
            name = "Set main video track"
            impact_summary = (track_id,)
        return self.execute(
            SetMainVideoTrackEdit(track_id=track_id),
            name=name,
            impact_summary=impact_summary,
            expected=expected,
        )

    def set_track_mute(
        self,
        track_id: EntityId,
        muted: bool,
        *,
        expected: ProjectEditVersion | None = None,
    ) -> ProjectEditResult:
        if not isinstance(muted, bool):
            raise TypeError("muted must be a bool")
        return self.execute(
            SetTrackMuteEdit(track_id=track_id, muted=muted),
            name="Set track mute",
            impact_summary=(track_id,),
            expected=expected,
        )

    def set_track_solo(
        self,
        track_id: EntityId,
        soloed: bool,
        *,
        expected: ProjectEditVersion | None = None,
    ) -> ProjectEditResult:
        if not isinstance(soloed, bool):
            raise TypeError("soloed must be a bool")
        return self.execute(
            SetTrackSoloEdit(track_id=track_id, soloed=soloed),
            name="Set track solo",
            impact_summary=(track_id,),
            expected=expected,
        )

    def set_clip_mute(
        self,
        clip_id: EntityId,
        muted: bool,
        *,
        expected: ProjectEditVersion | None = None,
    ) -> ProjectEditResult:
        if not isinstance(muted, bool):
            raise TypeError("muted must be a bool")
        return self.execute(
            SetClipMuteEdit(clip_id=clip_id, muted=muted),
            name="Set clip mute",
            impact_summary=(clip_id,),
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

    def add_sequence_marker(
        self,
        *,
        time: Time,
        name: str,
        color: MarkerColor = MarkerColor.DEFAULT,
        marker_id: EntityId | None = None,
        expected: ProjectEditVersion | None = None,
    ) -> ProjectEditResult:
        return self.execute(
            AddSequenceMarkerEdit(
                time=time,
                name=name,
                color=color,
                marker_id=marker_id,
            ),
            name="Add marker",
            impact_summary=("sequence_marker",),
            expected=expected,
        )

    def move_sequence_marker(
        self,
        marker_id: EntityId,
        new_time: Time,
        *,
        expected: ProjectEditVersion | None = None,
    ) -> ProjectEditResult:
        return self.execute(
            MoveSequenceMarkerEdit(
                marker_id=marker_id,
                new_time=new_time,
            ),
            name="Move marker",
            impact_summary=(marker_id,),
            expected=expected,
        )

    def rename_sequence_marker(
        self,
        marker_id: EntityId,
        new_name: str,
        *,
        expected: ProjectEditVersion | None = None,
    ) -> ProjectEditResult:
        return self.execute(
            RenameSequenceMarkerEdit(
                marker_id=marker_id,
                new_name=new_name,
            ),
            name="Rename marker",
            impact_summary=(marker_id,),
            expected=expected,
        )

    def recolor_sequence_marker(
        self,
        marker_id: EntityId,
        new_color: MarkerColor,
        *,
        expected: ProjectEditVersion | None = None,
    ) -> ProjectEditResult:
        if not isinstance(new_color, MarkerColor):
            raise TypeError("new_color must be a MarkerColor")
        return self.execute(
            RecolorSequenceMarkerEdit(
                marker_id=marker_id,
                new_color=new_color,
            ),
            name="Recolor marker",
            impact_summary=(marker_id,),
            expected=expected,
        )

    def delete_sequence_marker(
        self,
        marker_id: EntityId,
        *,
        expected: ProjectEditVersion | None = None,
    ) -> ProjectEditResult:
        return self.execute(
            DeleteSequenceMarkerEdit(marker_id=marker_id),
            name="Delete marker",
            impact_summary=(marker_id,),
            expected=expected,
        )

    def append(
        self,
        *,
        asset_id: EntityId,
        source_range: TimeRange,
        video_track_id: EntityId | None = None,
        video_stream_id: EntityId | None = None,
        audio_track_id: EntityId | None = None,
        audio_stream_id: EntityId | None = None,
        video_clip_id: EntityId | None = None,
        audio_clip_id: EntityId | None = None,
        link_id: EntityId | None = None,
        video_name: str = "",
        audio_name: str = "",
        video_conform: ConformPolicy = ConformPolicy.NONE,
        expected: ProjectEditVersion | None = None,
    ) -> ProjectEditResult:
        has_video = video_track_id is not None and video_stream_id is not None
        has_audio = audio_track_id is not None and audio_stream_id is not None
        if not has_video and not has_audio:
            raise ValueError("append requires at least one video or audio component")

        resolved_video_id = (
            str(uuid4()) if has_video and video_clip_id is None else video_clip_id
        )
        resolved_audio_id = (
            str(uuid4()) if has_audio and audio_clip_id is None else audio_clip_id
        )
        resolved_link_id = (
            str(uuid4()) if has_video and has_audio and link_id is None else link_id
        )

        if has_video and has_audio:
            name = "Append linked A/V"
            impact_summary = (resolved_video_id, resolved_audio_id)
        elif has_video:
            name = "Append video clip"
            impact_summary = (resolved_video_id,)
        else:
            name = "Append audio clip"
            impact_summary = (resolved_audio_id,)

        operation = AppendClipsEdit(
            asset_id=asset_id,
            source_range=source_range,
            video_track_id=video_track_id,
            video_stream_id=video_stream_id,
            audio_track_id=audio_track_id,
            audio_stream_id=audio_stream_id,
            video_clip_id=resolved_video_id,
            audio_clip_id=resolved_audio_id,
            link_id=resolved_link_id,
            video_name=video_name,
            audio_name=audio_name,
            video_conform=video_conform,
        )
        return self.execute(
            operation,
            name=name,
            impact_summary=impact_summary,
            expected=expected,
        )

    def insert(
        self,
        *,
        asset_id: EntityId,
        source_range: TimeRange,
        record_time: Time,
        video_track_id: EntityId | None = None,
        video_stream_id: EntityId | None = None,
        audio_track_id: EntityId | None = None,
        audio_stream_id: EntityId | None = None,
        video_clip_id: EntityId | None = None,
        audio_clip_id: EntityId | None = None,
        link_id: EntityId | None = None,
        video_name: str = "",
        audio_name: str = "",
        video_conform: ConformPolicy = ConformPolicy.NONE,
        sync_locked_track_ids: tuple[EntityId, ...] | None = None,
        new_tracks: tuple[MediaDropNewTrack, ...] = (),
        expected: ProjectEditVersion | None = None,
    ) -> ProjectEditResult:
        has_video = video_track_id is not None and video_stream_id is not None
        has_audio = audio_track_id is not None and audio_stream_id is not None
        if not has_video and not has_audio:
            raise ValueError("insert requires at least one video or audio component")

        if new_tracks:
            # ``TE-REQ-126``: a magnetic main-Track Media Panel drop may create
            # only its Audio companion Track while the directly placed Video
            # keeps the existing main Track. The same restricted gate as
            # ``place`` keeps every other ``new_tracks`` request out.
            observation = self.observe()
            project = observation.project
            if project is None or not _new_tracks_gate_allows(
                project=project,
                new_tracks=new_tracks,
                video_track_id=video_track_id,
                video_stream_id=video_stream_id,
                audio_track_id=audio_track_id,
                audio_stream_id=audio_stream_id,
                allow_created_direct=False,
            ):
                return ProjectEditResult(
                    status=ProjectEditStatus.REJECTED,
                    observation=self._editing.observe(),
                    error=ProjectEditingError(
                        ProjectEditingErrorCode.INVALID_REQUEST,
                        "New-Track insertion must place its directly "
                        "dropped component on an existing Track",
                        details={"reason": "new_track_target_not_created"},
                    ),
                )

        resolved_video_id = (
            str(uuid4()) if has_video and video_clip_id is None else video_clip_id
        )
        resolved_audio_id = (
            str(uuid4()) if has_audio and audio_clip_id is None else audio_clip_id
        )
        resolved_link_id = (
            str(uuid4()) if has_video and has_audio and link_id is None else link_id
        )

        if has_video and has_audio:
            name = "Insert linked A/V"
            impact_summary = (resolved_video_id, resolved_audio_id)
        elif has_video:
            name = "Insert video clip"
            impact_summary = (resolved_video_id,)
        else:
            name = "Insert audio clip"
            impact_summary = (resolved_audio_id,)

        operation = InsertClipsEdit(
            asset_id=asset_id,
            source_range=source_range,
            record_time=record_time,
            video_track_id=video_track_id,
            video_stream_id=video_stream_id,
            audio_track_id=audio_track_id,
            audio_stream_id=audio_stream_id,
            video_clip_id=resolved_video_id,
            audio_clip_id=resolved_audio_id,
            link_id=resolved_link_id,
            video_name=video_name,
            audio_name=audio_name,
            video_conform=video_conform,
            sync_locked_track_ids=sync_locked_track_ids,
        )
        if not new_tracks:
            return self.execute(
                operation,
                name=name,
                impact_summary=impact_summary,
                expected=expected,
            )
        observed = self.observe()
        timeline_for_names = (
            None if observed.project is None else observed.project.timeline
        )
        operations: list[ProjectEditOperation] = [
            AddTrackEdit(
                kind=track.kind,
                name=(
                    track.name
                    if track.name.strip()
                    else (
                        _generate_default_track_name(
                            timeline_for_names, track.kind
                        )
                        if timeline_for_names is not None
                        else track.name
                    )
                ),
                track_id=track.track_id,
            )
            for track in new_tracks
        ]
        operations.append(operation)
        return self.execute(
            *operations,
            name=name,
            impact_summary=impact_summary,
            expected=expected,
        )

    def overwrite(
        self,
        *,
        asset_id: EntityId,
        source_range: TimeRange,
        record_time: Time,
        video_track_id: EntityId | None = None,
        video_stream_id: EntityId | None = None,
        audio_track_id: EntityId | None = None,
        audio_stream_id: EntityId | None = None,
        video_clip_id: EntityId | None = None,
        audio_clip_id: EntityId | None = None,
        link_id: EntityId | None = None,
        video_name: str = "",
        audio_name: str = "",
        video_conform: ConformPolicy = ConformPolicy.NONE,
        expected: ProjectEditVersion | None = None,
    ) -> ProjectEditResult:
        has_video = video_track_id is not None and video_stream_id is not None
        has_audio = audio_track_id is not None and audio_stream_id is not None
        if not has_video and not has_audio:
            raise ValueError(
                "overwrite requires at least one video or audio component"
            )

        resolved_video_id = (
            str(uuid4()) if has_video and video_clip_id is None else video_clip_id
        )
        resolved_audio_id = (
            str(uuid4()) if has_audio and audio_clip_id is None else audio_clip_id
        )
        resolved_link_id = (
            str(uuid4()) if has_video and has_audio and link_id is None else link_id
        )

        if has_video and has_audio:
            name = "Overwrite linked A/V"
            impact_summary = (resolved_video_id, resolved_audio_id)
        elif has_video:
            name = "Overwrite video clip"
            impact_summary = (resolved_video_id,)
        else:
            name = "Overwrite audio clip"
            impact_summary = (resolved_audio_id,)

        operation = OverwriteClipsEdit(
            asset_id=asset_id,
            source_range=source_range,
            record_time=record_time,
            video_track_id=video_track_id,
            video_stream_id=video_stream_id,
            audio_track_id=audio_track_id,
            audio_stream_id=audio_stream_id,
            video_clip_id=resolved_video_id,
            audio_clip_id=resolved_audio_id,
            link_id=resolved_link_id,
            video_name=video_name,
            audio_name=audio_name,
            video_conform=video_conform,
        )
        return self.execute(
            operation,
            name=name,
            impact_summary=impact_summary,
            expected=expected,
        )

    def place(
        self,
        *,
        asset_id: EntityId,
        source_range: TimeRange,
        at: Time,
        video_track_id: EntityId | None = None,
        video_stream_id: EntityId | None = None,
        audio_track_id: EntityId | None = None,
        audio_stream_id: EntityId | None = None,
        video_clip_id: EntityId | None = None,
        audio_clip_id: EntityId | None = None,
        link_id: EntityId | None = None,
        video_name: str = "",
        audio_name: str = "",
        video_conform: ConformPolicy = ConformPolicy.NONE,
        new_tracks: tuple[MediaDropNewTrack, ...] = (),
        expected: ProjectEditVersion | None = None,
    ) -> ProjectEditResult:
        """Add confirmed media at one exact user-chosen position, atomically.

        ``new_tracks`` is the direct-Add new-Track exception (``TE-REQ-052A``
        empty-Timeline first drop and ``TE-REQ-115`` new-Track canvas): the same
        transaction creates those Tracks before placing the Clips, so Undo once
        removes both the new content and the Tracks it required.
        """
        has_video = video_track_id is not None and video_stream_id is not None
        has_audio = audio_track_id is not None and audio_stream_id is not None
        if not has_video and not has_audio:
            raise ValueError("place requires at least one video or audio component")

        if new_tracks:
            # Creating Tracks while dropping is an app product rule: it is only
            # legal for the zero-Track first drop, the explicit new-Track
            # canvas outside every real lane, and a linked A/V drop on an
            # existing Video Track that only creates its Audio companion. The
            # editing composite stays generic; the single app command path
            # enforces the product limit before any Project mutation, so an
            # arbitrary ``new_tracks`` request on an existing lane is rejected.
            observation = self.observe()
            project = observation.project
            if project is None:
                return ProjectEditResult(
                    status=ProjectEditStatus.REJECTED,
                    observation=self._editing.observe(),
                    error=ProjectEditingError(
                        ProjectEditingErrorCode.INVALID_REQUEST,
                        "Track creation requires a live Project",
                        details={"reason": "no_project"},
                    ),
                )
            if not _new_tracks_gate_allows(
                project=project,
                new_tracks=new_tracks,
                video_track_id=video_track_id,
                video_stream_id=video_stream_id,
                audio_track_id=audio_track_id,
                audio_stream_id=audio_stream_id,
                allow_created_direct=True,
            ):
                return ProjectEditResult(
                    status=ProjectEditStatus.REJECTED,
                    observation=self._editing.observe(),
                    error=ProjectEditingError(
                        ProjectEditingErrorCode.INVALID_REQUEST,
                        "New-Track placement must place its directly "
                        "dropped component on a created Track",
                        details={"reason": "new_track_target_not_created"},
                    ),
                )

        resolved_video_id = (
            str(uuid4()) if has_video and video_clip_id is None else video_clip_id
        )
        resolved_audio_id = (
            str(uuid4()) if has_audio and audio_clip_id is None else audio_clip_id
        )
        resolved_link_id = (
            str(uuid4()) if has_video and has_audio and link_id is None else link_id
        )

        if has_video and has_audio:
            name = "Add linked A/V at position"
            impact_summary = (resolved_video_id, resolved_audio_id)
        elif has_video:
            name = "Add video clip at position"
            impact_summary = (resolved_video_id,)
        else:
            name = "Add audio clip at position"
            impact_summary = (resolved_audio_id,)

        operation = PlaceClipsEdit(
            asset_id=asset_id,
            source_range=source_range,
            at=at,
            video_track_id=video_track_id,
            video_stream_id=video_stream_id,
            audio_track_id=audio_track_id,
            audio_stream_id=audio_stream_id,
            video_clip_id=resolved_video_id,
            audio_clip_id=resolved_audio_id,
            link_id=resolved_link_id,
            video_name=video_name,
            audio_name=audio_name,
            video_conform=video_conform,
        )
        operations: list[ProjectEditOperation] = []
        # TE-REQ-097: only the zero-Track first drop auto-designates the created
        # Video Track as the main video Track; a new secondary Track must never
        # change main-Track identity (``TE-REQ-117``).
        observed = self.observe()
        timeline_for_names = (
            None if observed.project is None else observed.project.timeline
        )
        for track in new_tracks:
            operations.append(
                AddTrackEdit(
                    kind=track.kind,
                    name=(
                        track.name
                        if track.name.strip()
                        else (
                            _generate_default_track_name(
                                timeline_for_names, track.kind
                            )
                            if timeline_for_names is not None
                            else track.name
                        )
                    ),
                    track_id=track.track_id,
                )
            )
        if (
            observed.project is not None
            and not observed.project.timeline.tracks
            and observed.project.sequence.main_video_track_id is None
        ):
            video_track = next(
                (track for track in new_tracks if track.kind is TrackKind.VIDEO),
                None,
            )
            if video_track is not None:
                operations.append(
                    SetMainVideoTrackEdit(track_id=video_track.track_id)
                )
        operations.append(operation)
        return self.execute(
            *operations,
            name=name,
            impact_summary=impact_summary,
            expected=expected,
        )


def _new_tracks_gate_allows(
    *,
    project: Project,
    new_tracks: tuple[MediaDropNewTrack, ...],
    video_track_id: EntityId | None,
    video_stream_id: EntityId | None,
    audio_track_id: EntityId | None,
    audio_stream_id: EntityId | None,
    allow_created_direct: bool,
) -> bool:
    """Whether one composite placement may create Tracks in this Project.

    ``TE-REQ-052A``/``TE-REQ-115``/``TE-REQ-126``: outside the zero-Track first
    drop only two exact shapes are allowed:

    - the directly placed component is the newly created Track itself (the
      explicit new-Track canvas; ``allow_created_direct``), or
    - the directly placed Video keeps an existing, mouse-resolved Video Track
      and only its Audio companion Track is created.

    A magnetic Insert only ever creates the Audio companion, so it passes
    ``allow_created_direct=False``. Every other combination is rejected before
    any Project mutation, so an arbitrary ``new_tracks`` payload never bypasses
    target, kind or component validation.
    """

    if not project.timeline.tracks:
        return True
    created_ids = {track.track_id for track in new_tracks}
    has_video = video_track_id is not None and video_stream_id is not None
    has_audio = audio_track_id is not None and audio_stream_id is not None
    video_created = has_video and video_track_id in created_ids
    audio_primary = (
        video_track_id is None
        and has_audio
        and audio_track_id in created_ids
    )
    audio_companion_only = (
        has_video
        and video_track_id not in created_ids
        and has_audio
        and audio_track_id in created_ids
        and all(track.kind is TrackKind.AUDIO for track in new_tracks)
    )
    if not allow_created_direct:
        return audio_companion_only
    return video_created or audio_primary or audio_companion_only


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


def _batch_move_operation(
    plan: _TimelineBatchMovePlan,
    *,
    target_track_id: EntityId,
    new_start: Time,
) -> MoveClipsEdit:
    """Build the exact selection Move the release commit would submit.

    The primary member changes to the hovered Track; every linked companion and
    other selected member keeps its own Track and shares the same exact
    Timeline delta. The press-time members are reused verbatim, so the preview
    and the commit describe one identical batch.
    """

    delta = new_start - plan.primary_start
    return MoveClipsEdit(
        tuple(
            MoveClipEdit(
                clip_id=member.clip_id,
                new_start=member.start + delta,
                target_track_id=(
                    target_track_id
                    if member.clip_id == plan.primary_clip_id
                    else None
                ),
            )
            for member in plan.members
        )
    )


def _move_operation_blocker(
    timeline: Timeline,
    operation: MoveClipsEdit,
) -> str | None:
    """Structured blocker for one final-state Move, or ``None`` when legal.

    The candidate is placed on the frozen Timeline and every affected Track is
    rebuilt through the Core ``Track`` constructor, so the non-overlap and kind
    invariants are decided by the same owner the commit uses. The helper reads
    the Timeline only; it never mutates Project, history or revision.
    """

    relocated: dict[EntityId, TimelineItem] = {}
    target_by_clip: dict[EntityId, EntityId] = {}
    for move in operation.moves:
        located = _locate_timeline_item(timeline, move.clip_id)
        if located is None:
            return "entity_not_found"
        _, source_track, item, _ = located
        target_track = (
            source_track
            if move.target_track_id is None
            else timeline.get_track(move.target_track_id)
        )
        if source_track.locked or target_track.locked:
            return "track_locked"
        if move.new_start < Time.zero():
            return "invalid_time"
        relocated[move.clip_id] = _relocated_timeline_item(
            item,
            move.new_start,
        )
        target_by_clip[move.clip_id] = target_track.id
    batch_ids = frozenset(relocated)
    for track in timeline.tracks:
        additions = tuple(
            relocated[clip_id]
            for clip_id, track_id in target_by_clip.items()
            if track_id == track.id
        )
        if not additions and not any(
            item.id in batch_ids for item in track.items
        ):
            continue
        items = (
            tuple(
                item for item in track.items if item.id not in batch_ids
            )
            + additions
        )
        try:
            Track(
                id=track.id,
                name=track.name,
                kind=track.kind,
                items=items,
                metadata=track.metadata,
                locked=track.locked,
                sync_locked=track.sync_locked,
                muted=track.muted,
                soloed=track.soloed,
            )
        except CoreError as error:
            return error.code.value
    return None


def _relocated_timeline_item(
    item: TimelineItem,
    new_start: Time,
) -> TimelineItem:
    """Copy one Timeline item to ``new_start`` exactly as Core's move does."""

    timeline_range = TimeRange(
        start=new_start,
        duration=item.timeline_range.duration,
    )
    if isinstance(item, MediaClip):
        return MediaClip(
            id=item.id,
            name=item.name,
            asset_id=item.asset_id,
            stream_id=item.stream_id,
            source_range=item.source_range,
            timeline_range=timeline_range,
            conform=item.conform,
            metadata=item.metadata,
            muted=item.muted,
        )
    return TextClip(
        id=item.id,
        name=item.name,
        text=item.text,
        timeline_range=timeline_range,
        metadata=item.metadata,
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
