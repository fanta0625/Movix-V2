"""Shared headless project access built on the production app owners."""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

from movix.app import (
    OpenWorkspaceProjectRequest,
    ProjectSession,
    ProjectTabState,
    Workspace,
    WorkspaceLifecycleResultStatus,
    WorkspaceOperationError,
    WorkspaceState,
)
from movix.core import (
    Clip,
    FrameRate,
    Project,
    ProjectFormatError,
    Time,
    Track,
    VideoElement,
    transition_program_range,
)

from .errors import OperationFailure
from .models import (
    ClipView,
    EffectView,
    ElementView,
    InspectResult,
    TrackView,
    TransitionView,
)


@dataclass(frozen=True, slots=True)
class OpenProject:
    """One headless Workspace plus the single tab it opened."""

    workspace: Workspace
    tab: ProjectTabState
    session: ProjectSession
    project: Project

    @property
    def edit_rate(self) -> FrameRate:
        return self.project.sequence.program_settings.edit_rate


def open_project(path: Path) -> OpenProject:
    """Open exactly one Project through the production Workspace lifecycle."""

    resolved = _absolute_project_path(path)
    workspace = Workspace()
    result = workspace.open_project(
        OpenWorkspaceProjectRequest(
            path=resolved,
            expected_workspace_revision=0,
        )
    )
    if result.status is not WorkspaceLifecycleResultStatus.COMMITTED:
        raise _open_failure(result, resolved)
    state = result.workspace_state
    tab = _single_tab(state)
    session = workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )
    observation = session.observe()
    if observation.project is None:
        raise OperationFailure(
            "project_not_open",
            "The Project session is not open",
            details=(("project_path", str(resolved)),),
        )
    return OpenProject(workspace, tab, session, observation.project)


def observe_tab(open_project_value: OpenProject) -> ProjectTabState:
    """Return the current tab projection of the already opened Project."""

    state = open_project_value.workspace.observe()
    for tab in state.tabs:
        if tab.tab_id == open_project_value.tab.tab_id:
            return tab
    raise OperationFailure(
        "project_tab_missing",
        "The opened Project tab no longer exists",
        details=(("tab_id", open_project_value.tab.tab_id),),
    )


def build_inspect_result(open_project_value: OpenProject) -> InspectResult:
    """Project one opened Project into the stable inspection payload."""

    project = open_project_value.session.observe().project
    if project is None:
        raise OperationFailure(
            "project_not_open",
            "The Project session is not open",
        )
    rate = project.sequence.program_settings.edit_rate
    canvas = project.sequence.program_settings.canvas
    transitions_by_clip: dict[str, list[str]] = {}
    transition_views: list[TransitionView] = []
    for transition in project.timeline.transitions:
        transitions_by_clip.setdefault(transition.left_clip_id, []).append(
            transition.id
        )
        if transition.right_clip_id is not None:
            transitions_by_clip.setdefault(
                transition.right_clip_id, []
            ).append(transition.id)
        program_range = transition_program_range(project, transition)
        transition_views.append(
            TransitionView(
                transition_id=transition.id,
                kind=transition.kind.value,
                track_id=transition.track_id,
                left_clip_id=transition.left_clip_id,
                right_clip_id=transition.right_clip_id,
                duration_frames=transition.duration_frames,
                timeline_start_frame=frames_of(program_range.start, rate),
                program_start_frame=frames_of(program_range.start, rate),
            )
        )
    tracks = tuple(
        _track_view(project, track, transitions_by_clip)
        for track in project.timeline.tracks
    )
    return InspectResult(
        project_id=project.id,
        project_name=project.name,
        project_path=str(open_project_value.tab.path),
        sequence_id=project.sequence.id,
        timeline_id=project.timeline.id,
        edit_rate_numerator=rate.numerator,
        edit_rate_denominator=rate.denominator,
        canvas_width=canvas.width_pixels,
        canvas_height=canvas.height_pixels,
        duration_frames=frames_of(project.timeline.duration, rate),
        tracks=tracks,
        transitions=tuple(transition_views),
    )


def frames_of(value: Time, rate: FrameRate) -> int:
    """Return the exact whole frame count of one frame-aligned instant."""

    if not isinstance(value, Time):
        raise TypeError("value must be a Time")
    exact = value.to_fraction() * Fraction(rate.numerator, rate.denominator)
    if exact.denominator != 1:
        raise OperationFailure(
            "time_not_frame_aligned",
            "The requested instant is not on the Sequence frame grid",
            details=(("instant", str(value.to_fraction())),),
        )
    return exact.numerator


def time_of(frame: int, rate: FrameRate) -> Time:
    return Time.frames(frame, rate)


def _track_view(
    project: Project,
    track: Track,
    transitions_by_clip: dict[str, list[str]],
) -> TrackView:
    rate = project.sequence.program_settings.edit_rate
    return TrackView(
        track_id=track.id,
        name=track.name,
        kind=track.kind.value,
        locked=bool(track.locked),
        sync_locked=bool(track.sync_locked),
        muted=bool(getattr(track, "muted", False)),
        solo=bool(track.soloed),
        clips=tuple(
            _clip_view(clip, track, rate, transitions_by_clip)
            for clip in track.items
            if isinstance(clip, Clip)
        ),
    )


def _clip_view(
    clip: Clip,
    track: Track,
    rate: FrameRate,
    transitions_by_clip: dict[str, list[str]],
) -> ClipView:
    return ClipView(
        clip_id=clip.id,
        track_id=track.id,
        name=clip.name,
        timeline_start_frame=frames_of(clip.timeline_range.start, rate),
        timeline_duration_frames=frames_of(clip.timeline_range.duration, rate),
        elements=tuple(
            ElementView(
                element_id=element.id,
                kind=(
                    "video" if isinstance(element, VideoElement) else "audio"
                ),
                asset_id=element.asset_id,
                stream_id=element.stream_id,
                source_start_frame=frames_of(element.source_range.start, rate),
                source_duration_frames=frames_of(
                    element.source_range.duration, rate
                ),
                clip_start_frame=frames_of(element.clip_range.start, rate),
                clip_duration_frames=frames_of(element.clip_range.duration, rate),
            )
            for element in clip.elements
        ),
        effects=tuple(
            _effect_view(effect, rate) for effect in clip.effects
        ),
        transition_ids=tuple(
            sorted(set(transitions_by_clip.get(clip.id, ())))
        ),
    )


def _effect_view(effect: object, rate: FrameRate) -> EffectView:
    params = getattr(effect, "params", None)
    params_payload: dict[str, object] = {}
    for field_name in ("radius", "amount", "similarity", "feather"):
        value = getattr(params, field_name, None)
        if isinstance(value, Fraction):
            params_payload[field_name] = _fraction_payload(value)
    active_range = getattr(effect, "active_range", None)
    return EffectView(
        effect_id=effect.id,
        kind=effect.kind.value,
        enabled=bool(effect.enabled),
        active_range=(
            None
            if active_range is None
            else (
                frames_of(active_range.start, rate),
                frames_of(active_range.duration, rate),
            )
        ),
        params=params_payload,
    )


def _fraction_payload(value: Fraction) -> dict[str, object]:
    return {
        "numerator": value.numerator,
        "denominator": value.denominator,
    }


def _absolute_project_path(path: Path) -> Path:
    try:
        return Path(path).expanduser().resolve()
    except (OSError, RuntimeError) as error:
        raise OperationFailure(
            "project_path_invalid",
            "The Project path could not be resolved",
            details=(("project_path", str(path)),),
        ) from error


def _single_tab(state: WorkspaceState) -> ProjectTabState:
    if len(state.tabs) != 1:
        raise OperationFailure(
            "project_not_open",
            "Exactly one Project tab was expected after opening",
            details=(("tab_count", str(len(state.tabs))),),
        )
    return state.tabs[0]


def _open_failure(
    result: object,
    path: Path,
) -> OperationFailure:
    error = getattr(result, "error", None)
    details: list[tuple[str, str]] = [("project_path", str(path))]
    code = "project_not_opened"
    message = "The Project could not be opened"
    if isinstance(error, ProjectFormatError):
        code = error.code.value
        message = error.message
    elif isinstance(error, WorkspaceOperationError):
        code = error.code.value
        message = error.message
        if error.path is not None:
            details.append(("path", str(error.path)))
    elif error is not None:
        error_code = getattr(error, "code", None)
        error_message = getattr(error, "message", None)
        if isinstance(error_code, str) and error_code:
            code = error_code
        elif error_code is not None:
            code = str(getattr(error_code, "value", error_code))
        if isinstance(error_message, str) and error_message:
            message = error_message
    details.append(
        (
            "status",
            str(getattr(getattr(result, "status", None), "value", result)),
        )
    )
    return OperationFailure(code, message, details=tuple(details))


__all__ = (
    "OpenProject",
    "build_inspect_result",
    "frames_of",
    "observe_tab",
    "open_project",
    "time_of",
)
