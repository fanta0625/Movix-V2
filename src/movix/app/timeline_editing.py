from __future__ import annotations

from dataclasses import dataclass
from uuid import uuid4

from movix.core import (
    Asset,
    ConformPolicy,
    CoreError,
    EntityId,
    FrameRate,
    MarkerColor,
    Project,
    Time,
    TimeRange,
    Timeline,
    Track,
    TrackKind,
    assemble_clip,
)
from movix.core._clip import AudioElement, Clip, VideoElement
from ._frame_time import ceil_time_to_frame, floor_time_to_frame
from .placement import PlacementPlan, PlacementRequest
from movix.editing.project_edits import (
    AddSequenceMarkerEdit,
    AddTrackEdit,
    AppendClipsEdit,
    DeleteClipEdit,
    DeleteSequenceMarkerEdit,
    DetachClipEdit,
    ImportMediaAssetsEdit,
    InsertClipsEdit,
    MoveClipEdit,
    MoveClipsEdit,
    MoveSequenceMarkerEdit,
    OverwriteClipsEdit,
    PlaceClipsEdit,
    ProjectEditOperation,
    ProjectEditRequest,
    RecolorSequenceMarkerEdit,
    RemoveTimelineTransitionEdit,
    RemoveTrackEdit,
    RenameSequenceMarkerEdit,
    RenameTrackEdit,
    ReorderTrackEdit,
    ReplaceProgramSettingsEdit,
    RippleTrimClipEndEdit,
    RippleTrimClipStartEdit,
    RollTrimEdit,
    SetElementMuteEdit,
    SetMainMediaTrackEdit,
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

from .magnetic import (
    MagneticPlanCode,
    MagneticPlanRejection,
    plan_magnetic_move,
    plan_magnetic_insert,
)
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

    operation: object | None
    blocker: str | None


@dataclass(frozen=True, slots=True)
class _TimelineBatchMovePlan:
    """Immutable press-time plan for one atomic selection move gesture."""

    primary_clip_id: EntityId
    primary_track_id: EntityId
    primary_start: Time
    members: tuple[_TimelineBatchMoveMember, ...]
    targets: tuple[_TimelineBatchMoveTarget, ...]
    new_track: object | None = None
    composite: bool = False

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
            main_media_track_id=project.sequence.main_media_track_id,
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
        return _composite_trim_bounds(project, clip_id)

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
        return self._composite_batch_move_plan_at(
            project,
            primary_clip_id,
            selected_clip_ids,
        )
    def _batch_move_candidate_at(
        self,
        plan: _TimelineBatchMovePlan,
        *,
        target_track_id: EntityId | None,
        new_start: Time,
        expected: ProjectEditVersion,
        magnetic_main_track_id: EntityId | None = None,
        magnetic_track_ids: frozenset[EntityId] | None = None,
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
        return self._composite_batch_move_candidate_at(
            project,
            plan,
            target_track_id=target_track_id,
            new_start=new_start,
            magnetic_main_track_id=magnetic_main_track_id,
            magnetic_track_ids=magnetic_track_ids,
        )
    def _composite_batch_move_plan_at(
        self,
        project: Project,
        primary_clip_id: EntityId,
        selected_clip_ids: tuple[EntityId, ...],
    ) -> _TimelineBatchMovePlan | None:
        """Freeze one composite selection Move plan.

        A composite Clip is its own move unit: there is no companion member to
        expand because every Element already moves with the container. The
        press freezes the selected Clip member set and every kind-compatible,
        unlocked Track as a candidate target; the exact drop time is decided at
        release by :meth:`_composite_batch_move_candidate_at`.
        """

        timeline = project.timeline
        primary_located = _composite_locate(timeline, primary_clip_id)
        if primary_located is None:
            return None
        primary_track, primary_clip, _ = primary_located

        members: list[_TimelineBatchMoveMember] = []
        for clip_id in _composite_member_ids(
            timeline, primary_clip_id, selected_clip_ids
        ):
            located = _composite_locate(timeline, clip_id)
            if located is None:
                return None
            track, clip, _ = located
            members.append(
                _TimelineBatchMoveMember(
                    clip_id=clip.id,
                    track_id=track.id,
                    start=clip.timeline_range.start,
                    duration=clip.timeline_range.duration,
                )
            )
        if not members:
            return None

        targets: list[_TimelineBatchMoveTarget] = []
        for candidate in timeline.tracks:
            if candidate.kind is not primary_track.kind:
                continue
            if candidate.id != primary_track.id and candidate.locked:
                continue
            targets.append(_TimelineBatchMoveTarget(track_id=candidate.id))
        if not targets:
            return None

        new_track = Track(
            id=str(uuid4()),
            name=_generate_default_track_name(timeline, primary_track.kind),
            kind=primary_track.kind,
        )
        return _TimelineBatchMovePlan(
            primary_clip_id=primary_clip_id,
            primary_track_id=primary_track.id,
            primary_start=primary_clip.timeline_range.start,
            members=tuple(members),
            targets=tuple(targets),
            new_track=new_track,
            composite=True,
        )

    def _composite_batch_move_candidate_at(
        self,
        project: Project,
        plan: _TimelineBatchMovePlan,
        *,
        target_track_id: EntityId | None,
        new_start: Time,
        magnetic_main_track_id: EntityId | None = None,
        magnetic_track_ids: frozenset[EntityId] | None = None,
    ) -> _TimelineBatchMoveCandidate | None:
        """Evaluate one exact composite release candidate on the hovered Track.

        The candidate is the same ``MoveClipEdit`` batch the release would
        submit; the blocker is derived from the same final-state collision owner
        (the Core ``Track`` layout rule) so visual, feedback and commit
        agree without a press-time gap clamp.
        """

        timeline = project.timeline
        effective_target = (
            plan.primary_track_id
            if target_track_id is None
            else target_track_id
        )
        if plan.new_track is not None and effective_target == plan.new_track.id:
            timeline = Timeline(
                id=timeline.id,
                name=timeline.name,
                tracks=(*timeline.tracks, plan.new_track),
                metadata=timeline.metadata,
                transitions=timeline.transitions,
            )
        try:
            primary_track = timeline.get_track(plan.primary_track_id)
            target_track = timeline.get_track(effective_target)
            member_tracks = tuple(
                timeline.get_track(member.track_id)
                for member in plan.members
            )
        except CoreError:
            return None
        if target_track.kind is not primary_track.kind:
            return _TimelineBatchMoveCandidate(None, "track_type_mismatch")
        if target_track.locked and effective_target != plan.primary_track_id:
            return _TimelineBatchMoveCandidate(None, "track_locked")
        if any(track.locked for track in member_tracks):
            return _TimelineBatchMoveCandidate(None, "track_locked")
        if new_start < Time.zero():
            return _TimelineBatchMoveCandidate(None, "invalid_time")
        resolved_magnetic_track_ids = (
            magnetic_track_ids
            if magnetic_track_ids is not None
            else (
                frozenset()
                if magnetic_main_track_id is None
                else frozenset({magnetic_main_track_id})
            )
        )
        if resolved_magnetic_track_ids or (
            magnetic_main_track_id is not None
            and (
                plan.primary_track_id == magnetic_main_track_id
                or effective_target == magnetic_main_track_id
            )
        ):
            magnetic = plan_magnetic_move(
                timeline=timeline,
                main_track_id=magnetic_main_track_id,
                magnetic_track_ids=resolved_magnetic_track_ids,
                primary_clip_id=plan.primary_clip_id,
                selected_clip_ids=tuple(
                    member.clip_id for member in plan.members
                ),
                target_track_id=effective_target,
                at=new_start,
            )
            if isinstance(magnetic, MagneticPlanRejection):
                if magnetic.code is MagneticPlanCode.MOVE_NOT_MAGNETIC:
                    # The target Track is not magnetic: fall back to the plain
                    # exact Move below so a collision is a structured refusal
                    # instead of an automatic gap search.
                    pass
                else:
                    return _TimelineBatchMoveCandidate(None, magnetic.code.value)
            else:
                operation = tuple(
                    entry
                    for entry in magnetic
                    if isinstance(entry, MoveClipsEdit)
                )
                if not operation:
                    return _TimelineBatchMoveCandidate(None, None)
                return _TimelineBatchMoveCandidate(
                    operation=operation[0],
                    blocker=_composite_move_blocker(timeline, operation[0]),
                )
        operation = _batch_move_operation(
            plan,
            target_track_id=effective_target,
            new_start=new_start,
        )
        return _TimelineBatchMoveCandidate(
            operation=operation,
            blocker=_composite_move_blocker(timeline, operation),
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

    def place_composite_plan(
        self,
        plan: PlacementPlan,
        *,
        expected: ProjectEditVersion | None = None,
    ) -> ProjectEditResult:
        """Execute one resolved Q1-A placement plan as a single Clip."""

        if not isinstance(plan, PlacementPlan):
            raise TypeError("plan must be a PlacementPlan")
        return self.execute(
            PlaceClipsEdit(
                components=plan.components,
                clip_id=plan.clip_id,
                name=plan.name,
                track_id=plan.track_id,
                at=plan.at,
                primary_element_id=plan.primary_element_id,
            ),
            name="Place Clip",
            impact_summary=(plan.clip_id,),
            expected=expected,
        )

    def move_clip(
        self,
        *,
        clip_id: EntityId,
        target_track_id: EntityId,
        at: Time,
        expected: ProjectEditVersion | None = None,
    ) -> ProjectEditResult:
        return self.execute(
            MoveClipEdit(clip_id, target_track_id, at),
            name="Move Clip",
            impact_summary=(clip_id,),
            expected=expected,
        )

    def detach_clip(
        self,
        *,
        clip_id: EntityId,
        element_ids: tuple[EntityId, ...] | None,
        new_clip_ids: tuple[EntityId, ...],
        new_track_ids: tuple[EntityId, ...],
        new_track_names: tuple[str, ...] | None = None,
        expected: ProjectEditVersion | None = None,
    ) -> ProjectEditResult:
        return self.execute(
            DetachClipEdit(
                clip_id=clip_id,
                element_ids=element_ids,
                new_clip_ids=new_clip_ids,
                new_track_ids=new_track_ids,
                new_track_names=new_track_names,
            ),
            name="Detach Clip Elements",
            impact_summary=(clip_id,),
            expected=expected,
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
        return _composite_ripple_trim_bounds(project, clip_id)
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
        return _composite_roll_trim_bounds(project, clip_id)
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
        return _composite_slip_bounds(project, clip_id)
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
        return _composite_slide_bounds(project, clip_id)
    def _apply_drag_intent_at(
        self,
        intent: MoveClipIntent | TrimClipStartIntent | TrimClipEndIntent | RippleTrimClipStartIntent | RippleTrimClipEndIntent | RollTrimIntent | SlipClipIntent | SlideClipIntent,
        *,
        expected: ProjectEditVersion,
        remove_transition_operations: tuple[ProjectEditOperation, ...] = (),
    ) -> ProjectEditResult:
        """Translate one exact drag intent using its drag-start edit version."""

        if isinstance(intent, MoveClipIntent):
            if intent.target_track_id is None:
                raise ValueError(
                    "MoveClipIntent requires a target Track"
                )
            operation: ProjectEditOperation = MoveClipEdit(
                clip_id=intent.clip_id,
                target_track_id=intent.target_track_id,
                at=intent.new_start,
            )
            name = "Move clip"
        elif isinstance(intent, TrimClipStartIntent):
            operation = TrimClipStartEdit(intent.clip_id, intent.new_start)
            name = "Trim clip start"
        elif isinstance(intent, TrimClipEndIntent):
            operation = TrimClipEndEdit(intent.clip_id, intent.new_end)
            name = "Trim clip end"
        elif isinstance(intent, RippleTrimClipStartIntent):
            operation = RippleTrimClipStartEdit(
                intent.clip_id, intent.new_start
            )
            name = "Ripple trim start"
        elif isinstance(intent, RippleTrimClipEndIntent):
            operation = RippleTrimClipEndEdit(
                intent.clip_id, intent.new_end
            )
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
                operations=(
                    *remove_transition_operations,
                    operation,
                ),
                name=name,
                impact_summary=(
                    intent.clip_id,
                    *(
                        operation.transition_id
                        for operation in remove_transition_operations
                        if isinstance(operation, RemoveTimelineTransitionEdit)
                    ),
                ),
            )
        )

    def _apply_move_batch_at(
        self,
        operation: MoveClipsEdit,
        *,
        expected: ProjectEditVersion,
        remove_transition_operations: tuple[ProjectEditOperation, ...] = (),
    ) -> ProjectEditResult:
        """Submit one exact atomic selection move at its drag-start version."""

        if not isinstance(operation, MoveClipsEdit):
            raise TypeError("operation must be a MoveClipsEdit")
        return self._editing.execute(
            ProjectEditRequest(
                expected=expected,
                operations=(
                    *remove_transition_operations,
                    operation,
                ),
                name="Move clip",
                impact_summary=(
                    *(move.clip_id for move in operation.moves),
                    *(
                        removal.transition_id
                        for removal in remove_transition_operations
                        if isinstance(removal, RemoveTimelineTransitionEdit)
                    ),
                ),
            )
        )

    def _project_or_none(self) -> Project | None:
        return self.observe().project

    # -- Q1-A plan-driven composite placement (one ordered component set) ----
    #
    # These consume the frozen app plan from ``movix.app.placement``:
    # the ordered components (video + every selected audio Element), the single
    # Media target Track and the app-allocated Clip/Element identity. The scalar
    # ``_composite_*`` methods below stay for direct callers and the legacy
    # v0.4-shaped command path.

    def _composite_add_track_operations(
        self,
        *,
        project: Project,
        new_tracks: tuple[MediaDropNewTrack, ...],
    ) -> list[ProjectEditOperation]:
        operations: list[ProjectEditOperation] = []
        for track in new_tracks:
            kind = track.kind
            operations.append(
                AddTrackEdit(
                    kind=kind,
                    name=(
                        track.name
                        if track.name.strip()
                        else _generate_default_track_name(project.timeline, kind)
                    ),
                    track_id=track.track_id,
                )
            )
            if track.video_band_top:
                # ``TE-REQ-157``: the reserved band above the video band creates
                # the topmost video layer, as a real Core Track order change in
                # the same transaction. ``timeline.tracks`` is bottom-to-top, so
                # the created Track owns the highest video-band index; the
                # added Track is appended first, so one reorder places it and
                # the Track Add default naming and every other Track stay
                # untouched.
                to_index = _video_band_top_index(project)
                if to_index < len(project.timeline.tracks):
                    operations.append(
                        ReorderTrackEdit(
                            track_id=track.track_id,
                            to_index=to_index,
                        )
                    )
        return operations

    def _composite_append_request(
        self,
        *,
        project: Project,
        request: PlacementRequest,
        expected: ProjectEditVersion | None,
    ) -> ProjectEditResult:
        return self.execute(
            AppendClipsEdit(
                components=request.components,
                clip_id=request.clip_id,
                name=request.name,
                track_id=request.track_id,
                primary_element_id=request.primary_element_id,
            ),
            name="Append clip",
            impact_summary=(request.clip_id,),
            expected=expected,
        )

    def _composite_insert_request(
        self,
        *,
        project: Project,
        request: PlacementRequest,
        record_time: Time,
        new_tracks: tuple[MediaDropNewTrack, ...],
        expected: ProjectEditVersion | None,
    ) -> ProjectEditResult:
        if new_tracks:
            created_ids = {track.track_id for track in new_tracks}
            if project.timeline.tracks and request.track_id not in created_ids:
                return ProjectEditResult(
                    status=ProjectEditStatus.REJECTED,
                    observation=self._editing.observe(),
                    error=ProjectEditingError(
                        ProjectEditingErrorCode.INVALID_REQUEST,
                        "New-Track Insert must place its directly dropped "
                        "component on a created Track",
                        details={"reason": "new_track_target_not_created"},
                    ),
                )
        shift_track_ids = tuple(
            track.id
            for track in project.timeline.tracks
            if track.sync_locked and track.id != request.track_id
        )
        operations = self._composite_add_track_operations(
            project=project, new_tracks=new_tracks
        )
        operations.append(
            InsertClipsEdit(
                components=request.components,
                clip_id=request.clip_id,
                name=request.name,
                track_id=request.track_id,
                at=record_time,
                shift_track_ids=shift_track_ids,
                primary_element_id=request.primary_element_id,
            )
        )
        return self.execute(
            *operations,
            name="Insert clip",
            impact_summary=(request.clip_id,),
            expected=expected,
        )

    def _composite_overwrite_request(
        self,
        *,
        project: Project,
        request: PlacementRequest,
        record_time: Time,
        expected: ProjectEditVersion | None,
    ) -> ProjectEditResult:
        from movix.editing._operations import SplitIdentity

        container_start = min(
            item.asset_range.start for item in request.components
        )
        container_end = max(item.asset_range.end for item in request.components)
        record_end = record_time + (container_end - container_start)
        target = project.timeline.get_track(request.track_id)
        identities: list[SplitIdentity] = []
        for existing in target.items:
            if not (
                existing.timeline_range.start < record_end
                and existing.timeline_range.end > record_time
            ):
                continue
            crossing = tuple(
                str(uuid4())
                for element in existing.elements
                if (
                    existing.timeline_range.start + element.clip_range.start
                    < record_time
                    < existing.timeline_range.start
                    + element.clip_range.end
                    and existing.timeline_range.start
                    + element.clip_range.start
                    < record_end
                    < existing.timeline_range.start
                    + element.clip_range.end
                )
            )
            if crossing:
                identities.append(
                    SplitIdentity(str(uuid4()), crossing)
                )
        return self.execute(
            OverwriteClipsEdit(
                components=request.components,
                clip_id=request.clip_id,
                name=request.name,
                track_id=request.track_id,
                at=record_time,
                split_identities=tuple(identities),
                primary_element_id=request.primary_element_id,
            ),
            name="Overwrite clip",
            impact_summary=(request.clip_id,),
            expected=expected,
        )

    def _composite_place_request(
        self,
        *,
        project: Project,
        request: PlacementRequest,
        at: Time,
        new_tracks: tuple[MediaDropNewTrack, ...],
        expected: ProjectEditVersion | None,
        magnetic: bool = False,
        import_assets: tuple[Asset, ...] = (),
        name: str = "Add clip at position",
    ) -> ProjectEditResult:
        operations: list[ProjectEditOperation] = []
        if import_assets:
            operations.append(ImportMediaAssetsEdit(import_assets))
        operations.extend(
            self._composite_add_track_operations(
                project=project, new_tracks=new_tracks
            )
        )
        if not project.timeline.tracks and _main_track_id(project) is None:
            operations.append(
                SetMainMediaTrackEdit(request.track_id)
            )
        if magnetic and not new_tracks:
            clip = assemble_clip(
                clip_id=request.clip_id, name=request.name, at=at,
                components=request.components,
                primary_element_id=request.primary_element_id,
            )
            moves = plan_magnetic_insert(
                timeline=project.timeline, track_id=request.track_id,
                at=at, duration=clip.timeline_range.duration,
            )
            if moves:
                operations.append(MoveClipsEdit(moves))
        operations.append(
            PlaceClipsEdit(
                components=request.components,
                clip_id=request.clip_id,
                name=request.name,
                track_id=request.track_id,
                at=at,
                primary_element_id=request.primary_element_id,
            )
        )
        return self.execute(
            *operations,
            name=name,
            impact_summary=(
                *(asset.id for asset in import_assets),
                request.clip_id,
            ),
            expected=expected,
        )

    def replace_program_settings(
        self,
        operation: ReplaceProgramSettingsEdit,
    ) -> ProjectEditResult:
        if not isinstance(operation, ReplaceProgramSettingsEdit):
            raise TypeError("operation must be a ReplaceProgramSettingsEdit")
        return self.execute(
            ReplaceProgramSettingsEdit(operation.program_settings),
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
            RenameTrackEdit(track_id=track_id, name=new_name),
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
                to_index=target_ordinal,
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
        if kind is not TrackKind.MEDIA:
            raise ValueError(
                "kind must be MEDIA; a Caption Track is created with the "
                "EDIT_ADD_CAPTION_TRACK command payload"
            )
        project = self._project_or_none()
        if project is None:
            raise RuntimeError("closed ProjectSession has no Project")
        timeline = project.timeline
        if name is not None and not isinstance(name, str):
            raise TypeError("name must be a string or None")
        if name is not None and name.strip():
            resolved_name = name.strip()
        else:
            resolved_name = _generate_default_track_name(timeline, kind)
        resolved_track_id = str(uuid4()) if track_id is None else track_id
        return self.execute(
            AddTrackEdit(
                kind=kind,
                name=resolved_name,
                track_id=resolved_track_id,
            ),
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
    def set_track_locked(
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
    def set_main_media_track(
        self,
        track_id: EntityId | None,
        *,
        expected: ProjectEditVersion | None = None,
    ) -> ProjectEditResult:
        if track_id is None:
            name = "Clear main media track"
            impact_summary: tuple[str, ...] = ()
        else:
            name = "Set main media track"
            impact_summary = (track_id,)
        return self.execute(
            SetMainMediaTrackEdit(track_id=track_id),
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
        project = self._project_or_none()
        if project is None:
            raise RuntimeError("closed ProjectSession has no Project")
        clip = project.timeline.get_clip(clip_id)
        operations = tuple(
            SetElementMuteEdit(
                clip_id=clip.id,
                element_id=element.id,
                muted=muted,
            )
            for element in clip.elements
            if isinstance(element, AudioElement)
        )
        if not operations:
            return self.execute(
                SetElementMuteEdit(
                    clip_id=clip.id,
                    element_id=clip.primary_element_id,
                    muted=muted,
                ),
                name="Set clip mute",
                impact_summary=(clip_id,),
                expected=expected,
            )
        return self.execute(
            *operations,
            name="Set clip mute",
            impact_summary=(clip_id,),
            expected=expected,
        )

    def set_track_sync_locked(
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
        from movix.core import SequenceMarker

        resolved_marker_id = (
            str(uuid4()) if marker_id is None else marker_id
        )
        return self.execute(
            AddSequenceMarkerEdit(
                SequenceMarker(resolved_marker_id, time, name, color)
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
                time=new_time,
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
                name=new_name,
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
                color=new_color,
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
        request: PlacementRequest,
        expected: ProjectEditVersion | None = None,
    ) -> ProjectEditResult:
        project = self._project_or_none()
        if project is None:
            raise RuntimeError("closed ProjectSession has no Project")
        return self._composite_append_request(
            project=project,
            request=request,
            expected=expected,
        )

    def insert(
        self,
        *,
        request: PlacementRequest,
        record_time: Time,
        new_tracks: tuple[MediaDropNewTrack, ...] = (),
        expected: ProjectEditVersion | None = None,
    ) -> ProjectEditResult:
        project = self._project_or_none()
        if project is None:
            raise RuntimeError("closed ProjectSession has no Project")
        return self._composite_insert_request(
            project=project,
            request=request,
            record_time=record_time,
            new_tracks=new_tracks,
            expected=expected,
        )

    def overwrite(
        self,
        *,
        request: PlacementRequest,
        record_time: Time,
        expected: ProjectEditVersion | None = None,
    ) -> ProjectEditResult:
        project = self._project_or_none()
        if project is None:
            raise RuntimeError("closed ProjectSession has no Project")
        return self._composite_overwrite_request(
            project=project,
            request=request,
            record_time=record_time,
            expected=expected,
        )

    def place(
        self,
        *,
        request: PlacementRequest,
        at: Time,
        new_tracks: tuple[MediaDropNewTrack, ...] = (),
        expected: ProjectEditVersion | None = None,
        magnetic: bool = False,
        import_assets: tuple[Asset, ...] = (),
        name: str = "Add clip at position",
    ) -> ProjectEditResult:
        """Add confirmed media, optionally packing a magnetic target tail.

        ``new_tracks`` is the direct-Add new-Track exception (``TE-REQ-052A``
        empty-Timeline first drop and ``TE-REQ-115`` new-Track canvas): the same
        transaction creates those Tracks before placing the Clip, so Undo once
        removes both the new content and the Track it required.

        ``import_assets`` admits freshly recorded media in that *same*
        transaction (``AUD-UC-002``): the Assets are imported first, then the
        new Tracks and the Clip are placed, so a rejected placement leaves no
        Asset, Track or history entry behind.
        """
        project = self._project_or_none()
        if project is None:
            raise RuntimeError("closed ProjectSession has no Project")
        return self._composite_place_request(
            project=project,
            request=request,
            at=at,
            new_tracks=new_tracks,
            expected=expected,
            magnetic=magnetic,
            import_assets=import_assets,
            name=name,
        )

def _main_track_id(project: Project) -> EntityId | None:
    """Return the persistent main Media Track identity."""

    return project.sequence.main_media_track_id


def _video_band_top_index(project: Project) -> int:
    """Core index that makes a newly created Media Track the topmost layer.

    ``TE-REQ-157``: the band drop creates a Track that has to both display at
    the top of the video band and composite above every existing video layer.
    ``timeline.tracks`` is the single layer order and it is bottom-to-top (the
    last item composites on top), so the created Track has to own the highest
    index inside the video band; the ViewModel then derives the display order
    from that same canonical order instead of a second one.

    The presentation classification stays the ViewModel's single derivation (a
    ``MEDIA`` Track owning a Video Element belongs to the video band, and the
    main Media lane is the band boundary); this helper only answers where that
    lane has to sit in the persistent order. Without any existing video layer
    the created Track owns the first index.
    """

    timeline = project.timeline
    main_track_id = _main_track_id(project)
    top_video_index = -1
    for index, track in enumerate(timeline.tracks):
        if track.kind is not TrackKind.MEDIA:
            continue
        if track.id == main_track_id or any(
            isinstance(element, VideoElement)
            for clip in track.items
            for element in clip.elements
        ):
            top_video_index = index
    return top_video_index + 1


def _generate_default_track_name(timeline: Timeline, kind: TrackKind) -> str:
    prefix = {
        TrackKind.MEDIA: "M",
        TrackKind.CAPTION: "C",
    }.get(kind, "M")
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


def _batch_move_operation(
    plan: _TimelineBatchMovePlan,
    *,
    target_track_id: EntityId,
    new_start: Time,
) -> MoveClipsEdit:
    """Build the exact selection Move the release commit would submit.

    The primary member changes to the hovered Track; every other member keeps
    its own Track and shares the same exact Timeline delta. The press-time
    members are reused verbatim, so preview and commit describe one identical
    batch.
    """

    delta = new_start - plan.primary_start
    return MoveClipsEdit(
        tuple(
            MoveClipEdit(
                clip_id=member.clip_id,
                target_track_id=(
                    target_track_id
                    if member.clip_id == plan.primary_clip_id
                    else member.track_id
                ),
                at=member.start + delta,
            )
            for member in plan.members
        )
    )


def _composite_locate(
    timeline: Timeline,
    clip_id: EntityId,
) -> tuple[Track, Clip, int] | None:
    """Resolve a composite Clip to its Track and index, or ``None``."""

    for track in timeline.tracks:
        for clip_index, clip in enumerate(track.items):
            if clip.id == clip_id:
                return track, clip, clip_index
    return None


def _composite_member_ids(
    timeline: Timeline,
    primary_clip_id: EntityId,
    selected_clip_ids: tuple[EntityId, ...],
) -> tuple[EntityId, ...]:
    """Freeze the composite selection member set (no companion expansion).

    A composite Clip owns every Element, so the move unit is the Clip itself;
    there is no linked companion to add. Stale ids are dropped, order preserved.
    """

    member_ids: list[EntityId] = []
    for clip_id in (primary_clip_id, *selected_clip_ids):
        if clip_id in member_ids:
            continue
        if _composite_locate(timeline, clip_id) is None:
            continue
        member_ids.append(clip_id)
    return tuple(member_ids)


def _relocate_clip(clip: Clip, new_start: Time) -> Clip:
    """Copy one composite Clip to ``new_start`` keeping its elements exact."""

    return Clip(
        id=clip.id,
        name=clip.name,
        timeline_range=TimeRange(new_start, clip.timeline_range.duration),
        elements=clip.elements,
        primary_element_id=clip.primary_element_id,
        compositing=clip.compositing,
        effects=clip.effects,
        metadata=clip.metadata,
        color=clip.color,
        audio_fade=clip.audio_fade,
        time_map=clip.time_map,
    )


def _composite_move_blocker(
    timeline: Timeline,
    operation: MoveClipsEdit,
) -> str | None:
    """Structured blocker for one final-state composite Move, or ``None``.

    Every affected Track is rebuilt through the Core ``Track``
    constructor, so non-overlap, kind compatibility and identity are decided by
    the same owner the commit uses. It reads the Timeline only; it never mutates
    Project, history or revision.
    """

    relocated: dict[EntityId, Clip] = {}
    target_by_clip: dict[EntityId, EntityId] = {}
    for move in operation.moves:
        located = _composite_locate(timeline, move.clip_id)
        if located is None:
            return "entity_not_found"
        _, clip, _ = located
        if move.target_track_id is None:
            return "track_type_mismatch"
        relocated[move.clip_id] = _relocate_clip(clip, move.at)
        target_by_clip[move.clip_id] = move.target_track_id
    batch_ids = frozenset(relocated)
    for track in timeline.tracks:
        additions = tuple(
            relocated[clip_id]
            for clip_id, track_id in target_by_clip.items()
            if track_id == track.id
        )
        if not additions and not any(item.id in batch_ids for item in track.items):
            continue
        items = (
            tuple(item for item in track.items if item.id not in batch_ids)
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
                audio_level_db=track.audio_level_db,
            )
        except CoreError as error:
            return error.code.value
    return None


def _composite_trim_bounds(
    project: Project,
    clip_id: EntityId,
) -> _TimelineTrimBounds | None:
    """Press-time frozen bounds for one composite Clip trim gesture."""

    timeline = project.timeline
    located = _composite_locate(timeline, clip_id)
    if located is None:
        return None
    track, clip, clip_index = located
    edit_rate = project.sequence.program_settings.edit_rate
    frame_duration = edit_rate.frame_duration
    start_min = Time.zero()
    end_max: Time | None = None
    if clip_index > 0:
        start_min = max(
            start_min, track.items[clip_index - 1].timeline_range.end
        )
    if clip_index + 1 < len(track.items):
        end_max = track.items[clip_index + 1].timeline_range.start
    duration = clip.timeline_range.duration
    try:
        for element in clip.elements:
            if element.clip_range.start == Time.zero():
                start_min = max(
                    start_min,
                    clip.timeline_range.start - element.source_range.start,
                )
            if element.clip_range.end == duration:
                stream = project.get_asset(element.asset_id).get_stream(
                    element.stream_id
                )
                if stream.duration is not None:
                    candidate = clip.timeline_range.end + (
                        stream.duration - element.source_range.end
                    )
                    end_max = (
                        candidate if end_max is None else min(end_max, candidate)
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
        start_max=clip.timeline_range.end - frame_duration,
        end_min=clip.timeline_range.start + frame_duration,
        end_max=end_max,
    )


def _composite_slip_bounds(
    project: Project,
    clip_id: EntityId,
) -> _TimelineSlipBounds | None:
    """Freeze a composite slip gesture's exact source-time delta window."""

    timeline = project.timeline
    located = _composite_locate(timeline, clip_id)
    if located is None:
        return None
    track, clip, _ = located
    if track.locked:
        return None
    edit_rate = project.sequence.program_settings.edit_rate
    delta_min: Time | None = None
    delta_max: Time | None = None
    try:
        for element in clip.elements:
            candidate_min = Time.zero() - element.source_range.start
            delta_min = (
                candidate_min
                if delta_min is None
                else max(delta_min, candidate_min)
            )
            stream = project.get_asset(element.asset_id).get_stream(
                element.stream_id
            )
            if stream.duration is None:
                continue
            candidate = stream.duration - element.source_range.end
            delta_max = (
                candidate if delta_max is None else min(delta_max, candidate)
            )
    except CoreError:
        return None
    resolved_min = Time.zero() if delta_min is None else delta_min
    delta_min = _ceil_to_frame(resolved_min, edit_rate)
    if delta_max is not None:
        delta_max = _floor_to_frame(delta_max, edit_rate)
    if delta_max is not None and delta_min >= delta_max:
        return None
    return _TimelineSlipBounds(
        clip_id=clip_id,
        delta_min=delta_min,
        delta_max=delta_max,
    )


def _composite_slide_bounds(
    project: Project,
    clip_id: EntityId,
) -> _TimelineSlideBounds | None:
    """Freeze a composite slide gesture's exact Timeline delta window."""

    timeline = project.timeline
    located = _composite_locate(timeline, clip_id)
    if located is None:
        return None
    track, clip, clip_index = located
    if track.locked:
        return None
    if clip_index == 0 or clip_index + 1 >= len(track.items):
        return None
    left = track.items[clip_index - 1]
    right = track.items[clip_index + 1]
    if left.timeline_range.end != clip.timeline_range.start:
        return None
    if right.timeline_range.start != clip.timeline_range.end:
        return None
    edit_rate = project.sequence.program_settings.edit_rate
    frame_duration = edit_rate.frame_duration
    delta_min = frame_duration - left.timeline_range.duration
    delta_max = right.timeline_range.duration - frame_duration
    try:
        for element in left.elements:
            stream = project.get_asset(element.asset_id).get_stream(
                element.stream_id
            )
            if stream.duration is not None:
                candidate = stream.duration - element.source_range.end
                delta_max = min(delta_max, candidate)
        for element in right.elements:
            candidate_min = Time.zero() - element.source_range.start
            delta_min = max(delta_min, candidate_min)
    except CoreError:
        return None
    delta_min = _ceil_to_frame(delta_min, edit_rate)
    delta_max = _floor_to_frame(delta_max, edit_rate)
    if delta_min >= delta_max:
        return None
    return _TimelineSlideBounds(
        clip_id=clip_id,
        delta_min=delta_min,
        delta_max=delta_max,
        left_clip_ids=(left.id,),
        right_clip_ids=(right.id,),
    )


def _composite_ripple_trim_bounds(
    project: Project,
    clip_id: EntityId,
) -> _TimelineRippleTrimBounds | None:
    """Press-time frozen bounds for one composite ripple trim gesture."""

    timeline = project.timeline
    located = _composite_locate(timeline, clip_id)
    if located is None:
        return None
    track, clip, _ = located
    if track.locked:
        return None
    edit_rate = project.sequence.program_settings.edit_rate
    frame_duration = edit_rate.frame_duration
    current_start = clip.timeline_range.start
    current_end = clip.timeline_range.end
    start_min: Time | None = None
    end_max: Time | None = None
    try:
        for element in clip.elements:
            candidate = current_start - element.source_range.start
            start_min = (
                candidate if start_min is None else max(start_min, candidate)
            )
            stream = project.get_asset(element.asset_id).get_stream(
                element.stream_id
            )
            if stream.duration is not None:
                candidate = current_end + (
                    stream.duration - element.source_range.end
                )
                end_max = (
                    candidate if end_max is None else min(end_max, candidate)
                )
    except CoreError:
        return None
    if start_min is None:
        start_min = current_start
    start_min = _ceil_to_frame(start_min, edit_rate)
    end_max = (
        None if end_max is None else _floor_to_frame(end_max, edit_rate)
    )
    shift_track_ids = tuple(
        candidate.id
        for candidate in timeline.tracks
        if candidate.id != track.id and candidate.sync_locked
    )
    return _TimelineRippleTrimBounds(
        clip_id=clip_id,
        start_min=start_min,
        start_max=current_end - frame_duration,
        end_min=current_start + frame_duration,
        end_max=end_max,
        shift_track_ids=shift_track_ids,
    )


def _composite_roll_trim_bounds(
    project: Project,
    clip_id: EntityId,
) -> _TimelineRollTrimBounds | None:
    """Press-time frozen bounds for one composite roll trim gesture."""

    timeline = project.timeline
    located = _composite_locate(timeline, clip_id)
    if located is None:
        return None
    track, clip, clip_index = located
    if track.locked or clip_index + 1 >= len(track.items):
        return None
    right = track.items[clip_index + 1]
    if right.timeline_range.start != clip.timeline_range.end:
        return None
    edit_rate = project.sequence.program_settings.edit_rate
    frame_duration = edit_rate.frame_duration
    delta_max = right.timeline_range.duration - frame_duration
    delta_min = -(clip.timeline_range.duration - frame_duration)
    try:
        for element in clip.elements:
            stream = project.get_asset(element.asset_id).get_stream(
                element.stream_id
            )
            if stream.duration is None:
                continue
            delta_max = min(
                delta_max,
                stream.duration - element.source_range.end,
            )
        for element in right.elements:
            delta_min = max(
                delta_min,
                Time.zero() - element.source_range.start,
            )
    except CoreError:
        return None
    delta_max = _floor_to_frame(delta_max, edit_rate)
    delta_min = _ceil_to_frame(delta_min, edit_rate)
    if delta_min >= delta_max:
        return None
    return _TimelineRollTrimBounds(
        clip_id=clip_id,
        right_clip_id=right.id,
        delta_min=delta_min,
        delta_max=delta_max,
    )


# The single edit-rate frame quantizer lives in ``movix.app._frame_time`` so
# placement, trim bounds and range resolution share one exact implementation.
_floor_to_frame = floor_time_to_frame
_ceil_to_frame = ceil_time_to_frame


__all__ = ["TimelineEditCoordinator"]
