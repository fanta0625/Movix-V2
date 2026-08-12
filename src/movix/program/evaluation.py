from __future__ import annotations

from dataclasses import dataclass
from typing import Final, TypeAlias

from movix.core import (
    AVClipLink,
    Asset,
    AudioStream,
    ConformPolicy,
    ContainerStreamBinding,
    CoreError,
    FrameRate,
    MediaClip,
    ProgramCanvas,
    ProgramSettings,
    Project,
    ProjectSemanticSnapshot,
    ResolvedVideoContent,
    ResolvedVideoGap,
    ResolvedVideoOutsideTimeline,
    Sequence,
    StreamKind,
    TextClip,
    Time,
    Timeline,
    TimeRange,
    Track,
    TrackKind,
    VideoDisplayTransform,
    VideoFrameRateMode,
    VideoStream,
    create_project_semantic_snapshot,
    resolve_video_at,
)

from .models import (
    PROGRAM_SEMANTICS_VERSION,
    FullProgramQuery,
    ProgramAlignment,
    ProgramAudioSilence,
    ProgramAudioSpan,
    ProgramBackground,
    ProgramCapabilityKind,
    ProgramCapabilityRequirement,
    ProgramCanvasIntent,
    ProgramContentKind,
    ProgramEvaluationInvalid,
    ProgramEvaluationIssue,
    ProgramEvaluationMode,
    ProgramEvaluationQuery,
    ProgramEvaluationResult,
    ProgramEvaluationSuccess,
    ProgramEvaluationUnknown,
    ProgramEvaluationUnsupported,
    ProgramFitMode,
    ProgramFullSemantics as _ProgramFullSemantics,
    ProgramHeader,
    ProgramInputCorrelation,
    ProgramInstantAudio,
    ProgramInstantSemantics,
    ProgramInstantSilence,
    ProgramInstantVideo,
    ProgramInvalidCode,
    ProgramMediaRevisionConstraint,
    ProgramRangeRequest,
    ProgramRangeSemantics as _ProgramRangeSemantics,
    ProgramSegment as _ProgramSegment,
    ProgramSilenceReason,
    ProgramSourceDependency,
    ProgramSourceKey,
    ProgramTimeQuery,
    ProgramTimeState,
    ProgramUnknownCode,
    ProgramUnsupportedCode,
    ProgramVideoSpan as _ProgramVideoSpan,
    _AUDIO_REQUIRED_FACTS,
    _VIDEO_REQUIRED_FACTS,
    _frame_time_at,
)


__all__ = (
    "evaluate_full_program",
    "evaluate_program_at",
    "evaluate_program_range",
)


@dataclass(frozen=True, slots=True)
class _ProgramEvaluationAdmission:
    project: Project
    correlation: ProgramInputCorrelation
    query: ProgramEvaluationQuery
    project_snapshot: ProjectSemanticSnapshot
    content_end: Time
    requested_range: TimeRange | None


@dataclass(frozen=True, slots=True)
class _ProgramEvaluationScope:
    mode: ProgramEvaluationMode
    time_range: TimeRange | None
    at: Time | None

    def __post_init__(self) -> None:
        if not isinstance(self.mode, ProgramEvaluationMode):
            raise TypeError("mode must be a ProgramEvaluationMode")
        if self.mode is ProgramEvaluationMode.TIME:
            if not isinstance(self.at, Time) or self.time_range is not None:
                raise ValueError("TIME scope requires only an exact at value")
            return
        if self.at is not None:
            raise ValueError("FULL and RANGE scopes must not contain at")
        if self.mode is ProgramEvaluationMode.RANGE:
            if not isinstance(self.time_range, TimeRange):
                raise ValueError("RANGE scope requires an exact TimeRange")
            return
        if self.time_range is not None and not isinstance(
            self.time_range,
            TimeRange,
        ):
            raise TypeError("FULL scope time_range must be a TimeRange or None")


@dataclass(frozen=True, slots=True)
class _ProgramVideoSelection:
    track: Track
    clip: MediaClip
    asset: Asset
    stream: VideoStream
    frame_time: Time
    source_time: Time
    sample_time: Time
    source_frame: int | None
    conform: ConformPolicy


@dataclass(frozen=True, slots=True)
class _ProgramVideoIntervalSelection:
    timeline_range: TimeRange
    video: _ProgramVideoSelection | None
    source_range: TimeRange | None

    def __post_init__(self) -> None:
        if (self.video is None) != (self.source_range is None):
            raise ValueError(
                "video and source_range must either both exist or both be None"
            )


@dataclass(frozen=True, slots=True)
class _ProgramLinkedAudioSelection:
    link: AVClipLink
    track: Track
    clip: MediaClip
    asset: Asset
    stream: AudioStream


_ProgramEvaluationAdmissionResult: TypeAlias = (
    _ProgramEvaluationAdmission
    | ProgramEvaluationInvalid
    | ProgramEvaluationUnsupported
    | ProgramEvaluationUnknown
)


_CORE_RELATED_ENTITY_DETAIL_KEYS: Final = (
    "asset_id",
    "audio_asset_id",
    "audio_clip_id",
    "audio_stream_id",
    "clip_id",
    "conflicting_item_id",
    "conflicting_link_id",
    "conflicting_sequence_id",
    "first_sequence_id",
    "left_audio_clip_id",
    "left_link_id",
    "left_video_clip_id",
    "link_id",
    "project_id",
    "right_audio_clip_id",
    "right_clip_id",
    "right_link_id",
    "right_video_clip_id",
    "sequence_id",
    "source_timeline_id",
    "stream_id",
    "timeline_id",
    "track_id",
    "video_asset_id",
    "video_clip_id",
    "video_stream_id",
)


# Program Semantic Evaluation v0.1 treats Core enums as closed inputs.  Keep
# these member lists explicit: iterating an Enum class here would silently
# teach an older evaluator about a member added by a future Core release.
_V0_1_STREAM_KINDS: Final = (
    StreamKind.VIDEO,
    StreamKind.AUDIO,
)
_V0_1_VIDEO_FRAME_RATE_MODES: Final = (
    VideoFrameRateMode.CONSTANT,
    VideoFrameRateMode.VARIABLE,
    VideoFrameRateMode.UNKNOWN,
)
_V0_1_TRACK_KINDS: Final = (
    TrackKind.VIDEO,
    TrackKind.AUDIO,
    TrackKind.SUBTITLE,
)
_V0_1_CONFORM_POLICIES: Final = (
    ConformPolicy.NONE,
    ConformPolicy.NEAREST_FRAME,
)


def _admit_program_evaluation(
    project: object,
    *,
    correlation: ProgramInputCorrelation,
    query: ProgramEvaluationQuery,
) -> _ProgramEvaluationAdmissionResult:
    if not isinstance(project, Project):
        return ProgramEvaluationInvalid(
            correlation=correlation,
            query=query,
            issues=(
                ProgramEvaluationIssue(
                    code=ProgramInvalidCode.INVALID_PROJECT_TYPE,
                    path="project",
                ),
            ),
        )

    try:
        project.validate()
    except CoreError as error:
        return ProgramEvaluationInvalid(
            correlation=correlation,
            query=query,
            issues=(_core_graph_issue(error),),
        )

    project_snapshot = create_project_semantic_snapshot(project)
    correlation_issues = _validate_correlation(
        project,
        correlation=correlation,
        project_snapshot=project_snapshot,
    )
    if correlation_issues:
        return ProgramEvaluationInvalid(
            correlation=correlation,
            query=query,
            issues=correlation_issues,
        )

    query_issues, requested_range = _validate_query(
        query,
        content_end=project.timeline.duration,
    )
    if query_issues:
        return ProgramEvaluationInvalid(
            correlation=correlation,
            query=query,
            issues=query_issues,
        )

    unknown_issues = _scan_program_unknowns(project)
    if unknown_issues:
        return ProgramEvaluationUnknown(
            correlation=correlation,
            query=query,
            issues=unknown_issues,
        )

    unsupported_issues = _scan_program_unsupported(project)
    if unsupported_issues:
        return ProgramEvaluationUnsupported(
            correlation=correlation,
            query=query,
            issues=unsupported_issues,
        )

    return _ProgramEvaluationAdmission(
        project=project,
        correlation=correlation,
        query=query,
        project_snapshot=project_snapshot,
        content_end=project.timeline.duration,
        requested_range=requested_range,
    )


def _build_program_header(
    admission: _ProgramEvaluationAdmission,
) -> ProgramHeader:
    settings = admission.project.sequence.program_settings
    return ProgramHeader(
        semantics_version=PROGRAM_SEMANTICS_VERSION,
        program_start=Time.zero(),
        content_end=admission.content_end,
        eos=admission.content_end,
        edit_rate=settings.edit_rate,
        canvas_intent=ProgramCanvasIntent(
            canvas=settings.canvas,
            fit_mode=ProgramFitMode.FIT,
            alignment=ProgramAlignment.CENTER,
            background=ProgramBackground.BLACK,
            crop=False,
            stretch=False,
        ),
    )


def _build_program_evaluation_scope(
    admission: _ProgramEvaluationAdmission,
) -> _ProgramEvaluationScope:
    query = admission.query
    if isinstance(query, ProgramTimeQuery):
        return _ProgramEvaluationScope(
            mode=ProgramEvaluationMode.TIME,
            time_range=None,
            at=query.at,
        )
    if isinstance(query, ProgramRangeRequest):
        if admission.requested_range is None:
            raise RuntimeError("admitted RANGE query must contain requested_range")
        return _ProgramEvaluationScope(
            mode=ProgramEvaluationMode.RANGE,
            time_range=admission.requested_range,
            at=None,
        )

    return _ProgramEvaluationScope(
        mode=ProgramEvaluationMode.FULL,
        time_range=(
            None
            if admission.content_end == Time.zero()
            else TimeRange(Time.zero(), admission.content_end)
        ),
        at=None,
    )


def _collect_video_candidate_boundaries(
    admission: _ProgramEvaluationAdmission,
    *,
    scope: _ProgramEvaluationScope,
) -> tuple[Time, ...]:
    if scope.time_range is None:
        return ()

    scope_start = scope.time_range.start
    scope_end = scope.time_range.end
    candidates = [scope_start, scope_end, admission.content_end]
    for track in admission.project.timeline.tracks:
        if track.kind is not TrackKind.VIDEO:
            continue
        for item in track.items:
            candidates.extend(
                (item.timeline_range.start, item.timeline_range.end)
            )

    return tuple(
        sorted(
            {
                boundary
                for boundary in candidates
                if scope_start <= boundary <= scope_end
            }
        )
    )


def _select_top_visible_video(
    admission: _ProgramEvaluationAdmission,
    *,
    at: Time,
) -> _ProgramVideoSelection | None:
    if at >= admission.content_end:
        return None

    edit_rate = admission.project.sequence.program_settings.edit_rate
    frame_time = _frame_time_at(at, edit_rate)
    resolution = resolve_video_at(
        admission.project,
        admission.project.timeline.id,
        frame_time,
    )
    if isinstance(resolution, ResolvedVideoGap):
        return None
    if isinstance(resolution, ResolvedVideoOutsideTimeline):
        raise RuntimeError(
            "in-range admitted Program time resolved outside its Timeline"
        )
    if not isinstance(resolution, ResolvedVideoContent):
        raise RuntimeError("Core returned an unrecognized video resolution")

    layer = resolution.visible
    timeline = admission.project.timeline
    track = timeline.get_track(layer.track_id)
    clip = timeline.get_item(layer.clip_id)
    asset = admission.project.get_asset(layer.asset_id)
    stream = asset.get_stream(layer.stream_id)
    if (
        track.kind is not TrackKind.VIDEO
        or not isinstance(clip, MediaClip)
        or not isinstance(stream, VideoStream)
    ):
        raise RuntimeError(
            "admitted Core video resolution violated selection invariants"
        )

    return _ProgramVideoSelection(
        track=track,
        clip=clip,
        asset=asset,
        stream=stream,
        frame_time=frame_time,
        source_time=layer.source_time,
        sample_time=layer.sample_time,
        source_frame=layer.source_frame,
        conform=layer.conform,
    )


def _select_video_intervals(
    admission: _ProgramEvaluationAdmission,
    *,
    scope: _ProgramEvaluationScope,
) -> tuple[_ProgramVideoIntervalSelection, ...]:
    boundaries = _collect_video_candidate_boundaries(
        admission,
        scope=scope,
    )
    intervals: list[_ProgramVideoIntervalSelection] = []
    for start, end in zip(boundaries, boundaries[1:]):
        timeline_range = TimeRange.from_start_end(start, end)
        video = _select_top_visible_video(admission, at=start)
        source_range = None
        if video is not None:
            source_range = TimeRange(
                start=(
                    video.clip.source_range.start
                    + (start - video.clip.timeline_range.start)
                ),
                duration=timeline_range.duration,
            )
        intervals.append(
            _ProgramVideoIntervalSelection(
                timeline_range=timeline_range,
                video=video,
                source_range=source_range,
            )
        )
    return tuple(intervals)


def _select_exact_linked_audio(
    admission: _ProgramEvaluationAdmission,
    *,
    video: _ProgramVideoSelection,
) -> _ProgramLinkedAudioSelection | None:
    timeline = admission.project.timeline
    link = timeline.find_av_clip_link_for_clip(video.clip.id)
    if link is None:
        return None
    if link.video_clip_id != video.clip.id:
        raise RuntimeError(
            "admitted top-visible video was not the video member of its AVClipLink"
        )

    audio_clip = timeline.get_item(link.audio_clip_id)
    audio_track = next(
        (
            track
            for track in timeline.tracks
            if any(item is audio_clip for item in track.items)
        ),
        None,
    )
    if audio_track is None:
        raise RuntimeError("admitted linked audio Clip had no containing Track")

    audio_asset = admission.project.get_asset(audio_clip.asset_id)
    audio_stream = audio_asset.get_stream(audio_clip.stream_id)
    if (
        audio_track.kind is not TrackKind.AUDIO
        or not isinstance(audio_clip, MediaClip)
        or not isinstance(audio_stream, AudioStream)
        or audio_clip.conform is not ConformPolicy.NONE
        or audio_clip.timeline_range != video.clip.timeline_range
        or audio_asset.id != video.asset.id
    ):
        raise RuntimeError(
            "admitted Core AVClipLink violated linked audio selection invariants"
        )

    return _ProgramLinkedAudioSelection(
        link=link,
        track=audio_track,
        clip=audio_clip,
        asset=audio_asset,
        stream=audio_stream,
    )


def _select_audio_for_interval(
    admission: _ProgramEvaluationAdmission,
    *,
    interval: _ProgramVideoIntervalSelection,
) -> ProgramAudioSpan | ProgramAudioSilence:
    timeline_range = interval.timeline_range
    if (
        timeline_range.start < Time.zero()
        or timeline_range.end > admission.content_end
    ):
        raise RuntimeError("Program audio interval must stay within Program EOS")

    video = interval.video
    if video is None:
        return ProgramAudioSilence(
            timeline_range=timeline_range,
            reason=ProgramSilenceReason.PROGRAM_GAP,
        )
    if (
        timeline_range.start < video.clip.timeline_range.start
        or timeline_range.end > video.clip.timeline_range.end
    ):
        raise RuntimeError(
            "Program video interval must stay within its selected video Clip"
        )

    audio = _select_exact_linked_audio(admission, video=video)
    if audio is None:
        return ProgramAudioSilence(
            timeline_range=timeline_range,
            reason=_canonical_silence_reason(video),
        )

    return ProgramAudioSpan(
        link_id=audio.link.id,
        track_id=audio.track.id,
        clip_id=audio.clip.id,
        source=_program_source_key(audio.asset, audio.stream),
        linked_video_source=_program_source_key(video.asset, video.stream),
        timeline_range=timeline_range,
        source_range=TimeRange(
            start=(
                audio.clip.source_range.start
                + (timeline_range.start - audio.clip.timeline_range.start)
            ),
            duration=timeline_range.duration,
        ),
    )


def _select_audio_intervals(
    admission: _ProgramEvaluationAdmission,
    *,
    video_intervals: tuple[_ProgramVideoIntervalSelection, ...],
) -> tuple[ProgramAudioSpan | ProgramAudioSilence, ...]:
    return tuple(
        _select_audio_for_interval(admission, interval=interval)
        for interval in video_intervals
    )


def _select_instant_audio(
    admission: _ProgramEvaluationAdmission,
    *,
    at: Time,
    video: _ProgramVideoSelection | None,
) -> ProgramInstantAudio | ProgramInstantSilence | None:
    if at < Time.zero():
        raise RuntimeError("admitted Program instant must not be negative")
    if at >= admission.content_end:
        return None
    if video is None:
        return ProgramInstantSilence(
            reason=ProgramSilenceReason.PROGRAM_GAP,
            program_time=at,
        )
    if not video.clip.timeline_range.contains(at):
        raise RuntimeError(
            "Program instant must be contained by its selected video Clip"
        )

    audio = _select_exact_linked_audio(admission, video=video)
    if audio is None:
        return ProgramInstantSilence(
            reason=_canonical_silence_reason(video),
            program_time=at,
        )

    return ProgramInstantAudio(
        link_id=audio.link.id,
        track_id=audio.track.id,
        clip_id=audio.clip.id,
        source=_program_source_key(audio.asset, audio.stream),
        linked_video_source=_program_source_key(video.asset, video.stream),
        program_time=at,
        source_time=(
            audio.clip.source_range.start
            + (at - audio.clip.timeline_range.start)
        ),
    )


def _canonical_silence_reason(
    video: _ProgramVideoSelection,
) -> ProgramSilenceReason:
    if any(isinstance(stream, AudioStream) for stream in video.asset.streams):
        return ProgramSilenceReason.VISIBLE_VIDEO_UNLINKED
    return ProgramSilenceReason.VIDEO_ONLY_ASSET


def _program_source_key(
    asset: Asset,
    stream: VideoStream | AudioStream,
) -> ProgramSourceKey:
    return ProgramSourceKey(
        asset_id=asset.id,
        stream_id=stream.id,
        kind=stream.kind,
    )


def _build_program_segment(
    *,
    video_interval: _ProgramVideoIntervalSelection,
    audio: ProgramAudioSpan | ProgramAudioSilence,
) -> _ProgramSegment:
    timeline_range = video_interval.timeline_range
    if audio.timeline_range != timeline_range:
        raise RuntimeError(
            "Program audio leaf must match its video interval Timeline range"
        )

    video_selection = video_interval.video
    video_span = None
    if video_selection is not None:
        if video_interval.source_range is None:
            raise RuntimeError(
                "selected Program video interval must contain a source range"
            )
        video_span = _ProgramVideoSpan(
            track_id=video_selection.track.id,
            clip_id=video_selection.clip.id,
            source=_program_source_key(
                video_selection.asset,
                video_selection.stream,
            ),
            timeline_range=timeline_range,
            source_range=video_interval.source_range,
            conform=video_selection.conform,
        )

    if video_span is None:
        content_kind = ProgramContentKind.GAP
    elif isinstance(audio, ProgramAudioSpan):
        content_kind = ProgramContentKind.VIDEO_AUDIO
    else:
        content_kind = ProgramContentKind.VIDEO_ONLY

    return _ProgramSegment(
        timeline_range=timeline_range,
        content_kind=content_kind,
        video=video_span,
        audio=audio,
    )


def _program_segments_can_merge(
    left: _ProgramSegment,
    right: _ProgramSegment,
) -> bool:
    return (
        left.timeline_range.end == right.timeline_range.start
        and left.content_kind is right.content_kind
        and _program_video_spans_can_merge(left.video, right.video)
        and _program_audio_leaves_can_merge(left.audio, right.audio)
    )


def _program_video_spans_can_merge(
    left: _ProgramVideoSpan | None,
    right: _ProgramVideoSpan | None,
) -> bool:
    if left is None or right is None:
        return left is right
    return (
        left.track_id == right.track_id
        and left.clip_id == right.clip_id
        and left.source == right.source
        and left.conform is right.conform
        and left.source_range.end == right.source_range.start
    )


def _program_audio_leaves_can_merge(
    left: ProgramAudioSpan | ProgramAudioSilence,
    right: ProgramAudioSpan | ProgramAudioSilence,
) -> bool:
    if isinstance(left, ProgramAudioSilence) or isinstance(
        right,
        ProgramAudioSilence,
    ):
        return (
            isinstance(left, ProgramAudioSilence)
            and isinstance(right, ProgramAudioSilence)
            and left.reason is right.reason
        )
    return (
        left.link_id == right.link_id
        and left.track_id == right.track_id
        and left.clip_id == right.clip_id
        and left.source == right.source
        and left.linked_video_source == right.linked_video_source
        and left.source_range.end == right.source_range.start
    )


def _merge_program_segments(
    left: _ProgramSegment,
    right: _ProgramSegment,
) -> _ProgramSegment:
    if not _program_segments_can_merge(left, right):
        raise ValueError("Program segments do not share one continuous mapping")

    timeline_range = TimeRange.from_start_end(
        left.timeline_range.start,
        right.timeline_range.end,
    )
    video = None
    if left.video is not None and right.video is not None:
        video = _ProgramVideoSpan(
            track_id=left.video.track_id,
            clip_id=left.video.clip_id,
            source=left.video.source,
            timeline_range=timeline_range,
            source_range=TimeRange.from_start_end(
                left.video.source_range.start,
                right.video.source_range.end,
            ),
            conform=left.video.conform,
        )

    if isinstance(left.audio, ProgramAudioSilence) and isinstance(
        right.audio,
        ProgramAudioSilence,
    ):
        audio: ProgramAudioSpan | ProgramAudioSilence = ProgramAudioSilence(
            timeline_range=timeline_range,
            reason=left.audio.reason,
        )
    elif isinstance(left.audio, ProgramAudioSpan) and isinstance(
        right.audio,
        ProgramAudioSpan,
    ):
        audio = ProgramAudioSpan(
            link_id=left.audio.link_id,
            track_id=left.audio.track_id,
            clip_id=left.audio.clip_id,
            source=left.audio.source,
            linked_video_source=left.audio.linked_video_source,
            timeline_range=timeline_range,
            source_range=TimeRange.from_start_end(
                left.audio.source_range.start,
                right.audio.source_range.end,
            ),
        )
    else:
        raise RuntimeError("mergeable Program audio leaves changed representation")

    return _ProgramSegment(
        timeline_range=timeline_range,
        content_kind=left.content_kind,
        video=video,
        audio=audio,
    )


def _build_program_segments(
    *,
    video_intervals: tuple[_ProgramVideoIntervalSelection, ...],
    audio_leaves: tuple[ProgramAudioSpan | ProgramAudioSilence, ...],
) -> tuple[_ProgramSegment, ...]:
    if len(video_intervals) != len(audio_leaves):
        raise RuntimeError(
            "Program video intervals and audio leaves must correspond exactly"
        )

    segments: list[_ProgramSegment] = []
    for video_interval, audio in zip(video_intervals, audio_leaves):
        segment = _build_program_segment(
            video_interval=video_interval,
            audio=audio,
        )
        if segments and _program_segments_can_merge(segments[-1], segment):
            segments[-1] = _merge_program_segments(segments[-1], segment)
        else:
            segments.append(segment)
    return tuple(segments)


def _build_scoped_program_segments(
    admission: _ProgramEvaluationAdmission,
    *,
    scope: _ProgramEvaluationScope,
) -> tuple[_ProgramSegment, ...]:
    if scope.mode is ProgramEvaluationMode.TIME:
        raise RuntimeError("TIME scope does not produce Program segments")
    video_intervals = _select_video_intervals(admission, scope=scope)
    audio_leaves = _select_audio_intervals(
        admission,
        video_intervals=video_intervals,
    )
    return _build_program_segments(
        video_intervals=video_intervals,
        audio_leaves=audio_leaves,
    )


def _build_full_program_semantics(
    admission: _ProgramEvaluationAdmission,
) -> _ProgramFullSemantics:
    scope = _build_program_evaluation_scope(admission)
    if scope.mode is not ProgramEvaluationMode.FULL:
        raise RuntimeError("full semantics require an admitted FULL query")
    segments = _build_scoped_program_segments(admission, scope=scope)
    return _ProgramFullSemantics(
        header=_build_program_header(admission),
        is_empty=admission.content_end == Time.zero(),
        segments=segments,
    )


def _build_range_program_semantics(
    admission: _ProgramEvaluationAdmission,
) -> _ProgramRangeSemantics:
    scope = _build_program_evaluation_scope(admission)
    if (
        scope.mode is not ProgramEvaluationMode.RANGE
        or admission.requested_range is None
    ):
        raise RuntimeError("range semantics require an admitted RANGE query")
    segments = _build_scoped_program_segments(admission, scope=scope)
    return _ProgramRangeSemantics(
        header=_build_program_header(admission),
        requested_range=admission.requested_range,
        segments=segments,
    )


def _build_instant_program_semantics(
    admission: _ProgramEvaluationAdmission,
) -> ProgramInstantSemantics:
    scope = _build_program_evaluation_scope(admission)
    if scope.mode is not ProgramEvaluationMode.TIME or scope.at is None:
        raise RuntimeError("instant semantics require an admitted TIME query")

    at = scope.at
    header = _build_program_header(admission)
    if admission.content_end == Time.zero():
        state = (
            ProgramTimeState.EMPTY
            if at == Time.zero()
            else ProgramTimeState.AFTER_EOS
        )
        return ProgramInstantSemantics(
            header=header,
            at=at,
            state=state,
            content_kind=None,
            video=None,
            audio=None,
        )
    if at == admission.content_end:
        return ProgramInstantSemantics(
            header=header,
            at=at,
            state=ProgramTimeState.EOS,
            content_kind=None,
            video=None,
            audio=None,
        )
    if at > admission.content_end:
        return ProgramInstantSemantics(
            header=header,
            at=at,
            state=ProgramTimeState.AFTER_EOS,
            content_kind=None,
            video=None,
            audio=None,
        )

    video_selection = _select_top_visible_video(admission, at=at)
    audio = _select_instant_audio(
        admission,
        at=at,
        video=video_selection,
    )
    if video_selection is None:
        if not isinstance(audio, ProgramInstantSilence):
            raise RuntimeError("an in-Program video gap must produce silence")
        return ProgramInstantSemantics(
            header=header,
            at=at,
            state=ProgramTimeState.GAP,
            content_kind=ProgramContentKind.GAP,
            video=None,
            audio=audio,
        )

    video = ProgramInstantVideo(
        track_id=video_selection.track.id,
        clip_id=video_selection.clip.id,
        source=_program_source_key(
            video_selection.asset,
            video_selection.stream,
        ),
        frame_time=video_selection.frame_time,
        source_time=video_selection.source_time,
        sample_time=video_selection.sample_time,
        source_frame=video_selection.source_frame,
        conform=video_selection.conform,
    )
    if isinstance(audio, ProgramInstantAudio):
        content_kind = ProgramContentKind.VIDEO_AUDIO
    elif isinstance(audio, ProgramInstantSilence):
        content_kind = ProgramContentKind.VIDEO_ONLY
    else:
        raise RuntimeError("in-Program video content must produce audio or silence")
    return ProgramInstantSemantics(
        header=header,
        at=at,
        state=ProgramTimeState.CONTENT,
        content_kind=content_kind,
        video=video,
        audio=audio,
    )


def _selected_video_requirements(
    semantics: _ProgramFullSemantics
    | ProgramInstantSemantics
    | _ProgramRangeSemantics,
) -> tuple[tuple[ProgramSourceKey, ConformPolicy], ...]:
    if isinstance(semantics, ProgramInstantSemantics):
        if semantics.video is None:
            return ()
        return ((semantics.video.source, semantics.video.conform),)
    return tuple(
        (segment.video.source, segment.video.conform)
        for segment in semantics.segments
        if segment.video is not None
    )


def _selected_linked_audio_requirements(
    semantics: _ProgramFullSemantics
    | ProgramInstantSemantics
    | _ProgramRangeSemantics,
) -> tuple[tuple[ProgramSourceKey, str], ...]:
    if isinstance(semantics, ProgramInstantSemantics):
        if not isinstance(semantics.audio, ProgramInstantAudio):
            return ()
        return ((semantics.audio.source, semantics.audio.link_id),)
    return tuple(
        (segment.audio.source, segment.audio.link_id)
        for segment in semantics.segments
        if isinstance(segment.audio, ProgramAudioSpan)
    )


def _semantics_contains_canonical_silence(
    semantics: _ProgramFullSemantics
    | ProgramInstantSemantics
    | _ProgramRangeSemantics,
) -> bool:
    if isinstance(semantics, ProgramInstantSemantics):
        return isinstance(semantics.audio, ProgramInstantSilence)
    return any(
        isinstance(segment.audio, ProgramAudioSilence)
        for segment in semantics.segments
    )


def _segments_have_hard_cut(
    segments: tuple[_ProgramSegment, ...],
) -> bool:
    for left, right in zip(segments, segments[1:]):
        left_video = (
            None
            if left.video is None
            else (left.video.clip_id, left.video.source)
        )
        right_video = (
            None
            if right.video is None
            else (right.video.clip_id, right.video.source)
        )
        left_link = (
            left.audio.link_id
            if isinstance(left.audio, ProgramAudioSpan)
            else None
        )
        right_link = (
            right.audio.link_id
            if isinstance(right.audio, ProgramAudioSpan)
            else None
        )
        if left_video != right_video or left_link != right_link:
            return True
    return False


def _resolve_source(
    project: Project,
    source: ProgramSourceKey,
) -> tuple[Asset, VideoStream | AudioStream]:
    asset = project.get_asset(source.asset_id)
    stream = asset.get_stream(source.stream_id)
    expected_type = VideoStream if source.kind is StreamKind.VIDEO else AudioStream
    if not isinstance(stream, expected_type) or stream.kind is not source.kind:
        raise RuntimeError("admitted Program source key did not match Core source")
    return asset, stream


def _build_source_dependency(
    project: Project,
    source: ProgramSourceKey,
) -> ProgramSourceDependency:
    asset, stream = _resolve_source(project, source)
    if isinstance(stream, VideoStream):
        return ProgramSourceDependency(
            source=source,
            semantic_media_target=asset.semantic_media_target,
            binding=stream.binding,
            presentation_offset=stream.presentation_offset,
            declared_duration=stream.duration,
            frame_rate_mode=stream.frame_rate_mode,
            frame_rate=stream.frame_rate,
            declared_sample_rate=None,
            display_transform=stream.display_transform,
            media_revision_constraint=(
                ProgramMediaRevisionConstraint.MATCH_EXPECTED_MEDIA_BASELINE
            ),
            required_facts=_VIDEO_REQUIRED_FACTS,
        )
    return ProgramSourceDependency(
        source=source,
        semantic_media_target=asset.semantic_media_target,
        binding=stream.binding,
        presentation_offset=stream.presentation_offset,
        declared_duration=stream.duration,
        frame_rate_mode=None,
        frame_rate=None,
        declared_sample_rate=stream.sample_rate,
        display_transform=None,
        media_revision_constraint=(
            ProgramMediaRevisionConstraint.MATCH_EXPECTED_MEDIA_BASELINE
        ),
        required_facts=_AUDIO_REQUIRED_FACTS,
    )


def _collect_source_dependencies(
    project: Project,
    semantics: _ProgramFullSemantics
    | ProgramInstantSemantics
    | _ProgramRangeSemantics,
) -> tuple[ProgramSourceDependency, ...]:
    sources = tuple(
        source for source, _ in _selected_video_requirements(semantics)
    ) + tuple(
        source for source, _ in _selected_linked_audio_requirements(semantics)
    )
    return tuple(_build_source_dependency(project, source) for source in sources)


def _collect_capability_requirements(
    project: Project,
    semantics: _ProgramFullSemantics
    | ProgramInstantSemantics
    | _ProgramRangeSemantics,
) -> tuple[ProgramCapabilityRequirement, ...]:
    requirements: list[ProgramCapabilityRequirement] = [
        ProgramCapabilityRequirement(
            kind=ProgramCapabilityKind.BLACK_CANVAS_BACKGROUND,
        )
    ]
    for source, conform in _selected_video_requirements(semantics):
        _, stream = _resolve_source(project, source)
        if not isinstance(stream, VideoStream):
            raise RuntimeError("selected Program video source was not a VideoStream")
        requirements.extend(
            (
                ProgramCapabilityRequirement(
                    kind=ProgramCapabilityKind.VIDEO_DECODE_EXACT_STREAM,
                    source=source,
                ),
                ProgramCapabilityRequirement(
                    kind=ProgramCapabilityKind.VIDEO_SAMPLE_CONFORM,
                    source=source,
                    conform=conform,
                ),
                ProgramCapabilityRequirement(
                    kind=ProgramCapabilityKind.VIDEO_DISPLAY_TRANSFORM,
                    source=source,
                    display_transform=stream.display_transform,
                ),
                ProgramCapabilityRequirement(
                    kind=ProgramCapabilityKind.VIDEO_CANVAS_FIT,
                    source=source,
                ),
            )
        )

    if isinstance(semantics, (_ProgramFullSemantics, _ProgramRangeSemantics)):
        if _segments_have_hard_cut(semantics.segments):
            requirements.append(
                ProgramCapabilityRequirement(
                    kind=ProgramCapabilityKind.VIDEO_HARD_CUT,
                )
            )

    for source, link_id in _selected_linked_audio_requirements(semantics):
        requirements.extend(
            (
                ProgramCapabilityRequirement(
                    kind=ProgramCapabilityKind.AUDIO_DECODE_EXACT_STREAM,
                    source=source,
                ),
                ProgramCapabilityRequirement(
                    kind=ProgramCapabilityKind.LINKED_AUDIO_TIME_MAPPING,
                    source=source,
                    link_id=link_id,
                ),
            )
        )
    if _semantics_contains_canonical_silence(semantics):
        requirements.append(
            ProgramCapabilityRequirement(
                kind=ProgramCapabilityKind.CANONICAL_SILENCE,
            )
        )
    return tuple(requirements)


def _evaluate_program(
    project: object,
    *,
    correlation: ProgramInputCorrelation,
    query: ProgramEvaluationQuery,
) -> ProgramEvaluationResult:
    admission = _admit_program_evaluation(
        project,
        correlation=correlation,
        query=query,
    )
    if not isinstance(admission, _ProgramEvaluationAdmission):
        return admission

    if isinstance(query, FullProgramQuery):
        semantics = _build_full_program_semantics(admission)
    elif isinstance(query, ProgramTimeQuery):
        semantics = _build_instant_program_semantics(admission)
    else:
        semantics = _build_range_program_semantics(admission)

    return ProgramEvaluationSuccess(
        correlation=correlation,
        query=query,
        semantics=semantics,
        source_dependencies=_collect_source_dependencies(
            admission.project,
            semantics,
        ),
        capability_requirements=_collect_capability_requirements(
            admission.project,
            semantics,
        ),
    )


def evaluate_full_program(
    project: Project,
    *,
    correlation: ProgramInputCorrelation,
) -> ProgramEvaluationResult:
    return _evaluate_program(
        project,
        correlation=correlation,
        query=FullProgramQuery(),
    )


def evaluate_program_at(
    project: Project,
    *,
    correlation: ProgramInputCorrelation,
    at: Time,
) -> ProgramEvaluationResult:
    return _evaluate_program(
        project,
        correlation=correlation,
        query=ProgramTimeQuery(at=at),
    )


def evaluate_program_range(
    project: Project,
    *,
    correlation: ProgramInputCorrelation,
    request: ProgramRangeRequest,
) -> ProgramEvaluationResult:
    if not isinstance(request, ProgramRangeRequest):
        raise TypeError("request must be a ProgramRangeRequest")
    return _evaluate_program(
        project,
        correlation=correlation,
        query=request,
    )


def _core_graph_issue(error: CoreError) -> ProgramEvaluationIssue:
    path = (
        error.path
        if isinstance(error.path, str) and error.path.strip()
        else "project"
    )
    related_entity_ids = tuple(
        value
        for key in _CORE_RELATED_ENTITY_DETAIL_KEYS
        if isinstance((value := error.details.get(key)), str)
        and value.strip()
        and value != error.entity_id
    )
    return ProgramEvaluationIssue(
        code=ProgramInvalidCode.CORE_GRAPH_INVALID,
        path=path,
        entity_id=(
            error.entity_id
            if isinstance(error.entity_id, str) and error.entity_id.strip()
            else None
        ),
        related_entity_ids=related_entity_ids,
    )


def _validate_correlation(
    project: Project,
    *,
    correlation: ProgramInputCorrelation,
    project_snapshot: ProjectSemanticSnapshot,
) -> tuple[ProgramEvaluationIssue, ...]:
    issues: list[ProgramEvaluationIssue] = []
    if not _snapshots_match(correlation.project_snapshot, project_snapshot):
        issues.append(
            ProgramEvaluationIssue(
                code=ProgramInvalidCode.PROJECT_SNAPSHOT_MISMATCH,
                path="correlation.project_snapshot",
            )
        )

    for code, path, expected_id, actual_id in (
        (
            ProgramInvalidCode.PROJECT_ID_MISMATCH,
            "project.id",
            correlation.project_id,
            project.id,
        ),
        (
            ProgramInvalidCode.SEQUENCE_ID_MISMATCH,
            "sequence.id",
            correlation.sequence_id,
            project.sequence.id,
        ),
        (
            ProgramInvalidCode.GRAPH_ID_MISMATCH,
            "timeline.id",
            correlation.graph_id,
            project.sequence.timeline_id,
        ),
    ):
        if expected_id != actual_id:
            issues.append(
                ProgramEvaluationIssue(
                    code=code,
                    path=path,
                    expected_id=expected_id,
                    actual_id=actual_id,
                )
            )
    return tuple(issues)


def _snapshots_match(
    expected: ProjectSemanticSnapshot,
    actual: ProjectSemanticSnapshot,
) -> bool:
    return (
        expected.schema == actual.schema
        and expected.sha256 == actual.sha256
        and expected.normalized_bytes == actual.normalized_bytes
    )


def _validate_query(
    query: ProgramEvaluationQuery,
    *,
    content_end: Time,
) -> tuple[tuple[ProgramEvaluationIssue, ...], TimeRange | None]:
    if isinstance(query, FullProgramQuery):
        return (), None
    if isinstance(query, ProgramTimeQuery):
        if query.at < Time.zero():
            return (
                (
                    ProgramEvaluationIssue(
                        code=ProgramInvalidCode.NEGATIVE_TIME,
                        path="query.at",
                        at=query.at,
                    ),
                ),
                None,
            )
        return (), None

    issues: list[ProgramEvaluationIssue] = []
    if query.start < Time.zero():
        issues.append(
            ProgramEvaluationIssue(
                code=ProgramInvalidCode.NEGATIVE_TIME,
                path="query.start",
                at=query.start,
            )
        )

    if query.duration == Time.zero():
        issues.append(
            ProgramEvaluationIssue(
                code=ProgramInvalidCode.RANGE_EMPTY,
                path="query.duration",
                at=query.duration,
            )
        )
        return tuple(issues), None
    if query.duration < Time.zero():
        issues.append(
            ProgramEvaluationIssue(
                code=ProgramInvalidCode.RANGE_REVERSED,
                path="query.duration",
                at=query.duration,
            )
        )
        return tuple(issues), None

    requested_range = TimeRange(start=query.start, duration=query.duration)
    if content_end == Time.zero() or query.start >= content_end:
        issues.append(
            ProgramEvaluationIssue(
                code=ProgramInvalidCode.RANGE_STARTS_AT_OR_AFTER_EOS,
                path="query.range",
                at=query.start,
                time_range=requested_range,
            )
        )
    elif requested_range.end > content_end:
        issues.append(
            ProgramEvaluationIssue(
                code=ProgramInvalidCode.RANGE_CROSSES_EOS,
                path="query.range",
                at=content_end,
                time_range=requested_range,
            )
        )
    return tuple(issues), requested_range


def _scan_program_unknowns(
    project: Project,
) -> tuple[ProgramEvaluationIssue, ...]:
    issues: list[ProgramEvaluationIssue] = []
    _append_unknown_object(
        issues,
        value=project,
        expected_types=(Project,),
        path="project",
        entity_id=project.id,
    )

    sequence = project.sequence
    sequence_path = f"sequences.{sequence.id}"
    _append_unknown_object(
        issues,
        value=sequence,
        expected_types=(Sequence,),
        path=sequence_path,
        entity_id=sequence.id,
        related_entity_ids=(project.id,),
    )
    settings = sequence.program_settings
    settings_path = f"{sequence_path}.program_settings"
    _append_unknown_object(
        issues,
        value=settings,
        expected_types=(ProgramSettings,),
        path=settings_path,
        entity_id=sequence.id,
    )
    _append_unknown_object(
        issues,
        value=settings.edit_rate,
        expected_types=(FrameRate,),
        path=f"{settings_path}.edit_rate",
        entity_id=sequence.id,
    )
    _append_unknown_object(
        issues,
        value=settings.canvas,
        expected_types=(ProgramCanvas,),
        path=f"{settings_path}.canvas",
        entity_id=sequence.id,
    )

    for asset in project.assets:
        asset_path = f"assets.{asset.id}"
        _append_unknown_object(
            issues,
            value=asset,
            expected_types=(Asset,),
            path=asset_path,
            entity_id=asset.id,
            related_entity_ids=(project.id,),
        )
        for stream in asset.streams:
            stream_path = f"{asset_path}.streams.{stream.id}"
            _append_unknown_object(
                issues,
                value=stream,
                expected_types=(VideoStream, AudioStream),
                path=stream_path,
                entity_id=stream.id,
                related_entity_ids=(asset.id,),
            )
            _append_unknown_enum(
                issues,
                value=stream.kind,
                expected_type=StreamKind,
                known_members=_V0_1_STREAM_KINDS,
                path=f"{stream_path}.kind",
                entity_id=stream.id,
                related_entity_ids=(asset.id,),
            )
            if stream.duration is not None:
                _append_unknown_object(
                    issues,
                    value=stream.duration,
                    expected_types=(Time,),
                    path=f"{stream_path}.duration",
                    entity_id=stream.id,
                    related_entity_ids=(asset.id,),
                )
            _append_unknown_object(
                issues,
                value=stream.presentation_offset,
                expected_types=(Time,),
                path=f"{stream_path}.presentation_offset",
                entity_id=stream.id,
                related_entity_ids=(asset.id,),
            )
            if stream.binding is not None:
                binding_path = f"{stream_path}.binding"
                _append_unknown_object(
                    issues,
                    value=stream.binding,
                    expected_types=(ContainerStreamBinding,),
                    path=binding_path,
                    entity_id=stream.id,
                    related_entity_ids=(asset.id,),
                )
                _append_unknown_enum(
                    issues,
                    value=stream.binding.kind,
                    expected_type=StreamKind,
                    known_members=_V0_1_STREAM_KINDS,
                    path=f"{binding_path}.kind",
                    entity_id=stream.id,
                    related_entity_ids=(asset.id,),
                )
            if isinstance(stream, VideoStream):
                _append_unknown_enum(
                    issues,
                    value=stream.frame_rate_mode,
                    expected_type=VideoFrameRateMode,
                    known_members=_V0_1_VIDEO_FRAME_RATE_MODES,
                    path=f"{stream_path}.frame_rate_mode",
                    entity_id=stream.id,
                    related_entity_ids=(asset.id,),
                )
                if stream.frame_rate is not None:
                    _append_unknown_object(
                        issues,
                        value=stream.frame_rate,
                        expected_types=(FrameRate,),
                        path=f"{stream_path}.frame_rate",
                        entity_id=stream.id,
                        related_entity_ids=(asset.id,),
                    )
                _append_unknown_object(
                    issues,
                    value=stream.display_transform,
                    expected_types=(VideoDisplayTransform,),
                    path=f"{stream_path}.display_transform",
                    entity_id=stream.id,
                    related_entity_ids=(asset.id,),
                )

    timeline = project.timeline
    timeline_path = f"timelines.{timeline.id}"
    _append_unknown_object(
        issues,
        value=timeline,
        expected_types=(Timeline,),
        path=timeline_path,
        entity_id=timeline.id,
        related_entity_ids=(sequence.id,),
    )
    for track in timeline.tracks:
        track_path = f"{timeline_path}.tracks.{track.id}"
        _append_unknown_object(
            issues,
            value=track,
            expected_types=(Track,),
            path=track_path,
            entity_id=track.id,
            related_entity_ids=(timeline.id,),
        )
        _append_unknown_enum(
            issues,
            value=track.kind,
            expected_type=TrackKind,
            known_members=_V0_1_TRACK_KINDS,
            path=f"{track_path}.kind",
            entity_id=track.id,
            related_entity_ids=(timeline.id,),
        )
        for item in track.items:
            item_path = f"{track_path}.items.{item.id}"
            _append_unknown_object(
                issues,
                value=item,
                expected_types=(MediaClip, TextClip),
                path=item_path,
                entity_id=item.id,
                related_entity_ids=(track.id,),
            )
            _scan_item_value_objects(
                issues,
                item=item,
                path=item_path,
                track_id=track.id,
            )

    for link in timeline.av_clip_links:
        _append_unknown_object(
            issues,
            value=link,
            expected_types=(AVClipLink,),
            path=f"{timeline_path}.av_clip_links.{link.id}",
            entity_id=link.id,
            related_entity_ids=(link.video_clip_id, link.audio_clip_id),
        )
    return tuple(issues)


def _scan_item_value_objects(
    issues: list[ProgramEvaluationIssue],
    *,
    item: MediaClip | TextClip,
    path: str,
    track_id: str,
) -> None:
    _scan_time_range(
        issues,
        value=item.timeline_range,
        path=f"{path}.timeline_range",
        entity_id=item.id,
        related_entity_ids=(track_id,),
    )
    if isinstance(item, MediaClip):
        _scan_time_range(
            issues,
            value=item.source_range,
            path=f"{path}.source_range",
            entity_id=item.id,
            related_entity_ids=(track_id,),
        )
        _append_unknown_enum(
            issues,
            value=item.conform,
            expected_type=ConformPolicy,
            known_members=_V0_1_CONFORM_POLICIES,
            path=f"{path}.conform",
            entity_id=item.id,
            related_entity_ids=(track_id,),
        )


def _scan_time_range(
    issues: list[ProgramEvaluationIssue],
    *,
    value: TimeRange,
    path: str,
    entity_id: str,
    related_entity_ids: tuple[str, ...],
) -> None:
    _append_unknown_object(
        issues,
        value=value,
        expected_types=(TimeRange,),
        path=path,
        entity_id=entity_id,
        related_entity_ids=related_entity_ids,
    )
    _append_unknown_object(
        issues,
        value=value.start,
        expected_types=(Time,),
        path=f"{path}.start",
        entity_id=entity_id,
        related_entity_ids=related_entity_ids,
    )
    _append_unknown_object(
        issues,
        value=value.duration,
        expected_types=(Time,),
        path=f"{path}.duration",
        entity_id=entity_id,
        related_entity_ids=related_entity_ids,
    )


def _append_unknown_object(
    issues: list[ProgramEvaluationIssue],
    *,
    value: object,
    expected_types: tuple[type[object], ...],
    path: str,
    entity_id: str,
    related_entity_ids: tuple[str, ...] = (),
) -> None:
    if type(value) in expected_types:
        return
    issues.append(
        ProgramEvaluationIssue(
            code=ProgramUnknownCode.UNRECOGNIZED_CORE_OBJECT,
            path=path,
            entity_id=entity_id,
            related_entity_ids=related_entity_ids,
        )
    )


def _append_unknown_enum(
    issues: list[ProgramEvaluationIssue],
    *,
    value: object,
    expected_type: type[object],
    known_members: tuple[object, ...],
    path: str,
    entity_id: str,
    related_entity_ids: tuple[str, ...] = (),
) -> None:
    if type(value) is expected_type and any(
        value is member for member in known_members
    ):
        return
    issues.append(
        ProgramEvaluationIssue(
            code=ProgramUnknownCode.UNRECOGNIZED_CORE_ENUM,
            path=path,
            entity_id=entity_id,
            related_entity_ids=related_entity_ids,
        )
    )


def _scan_program_unsupported(
    project: Project,
) -> tuple[ProgramEvaluationIssue, ...]:
    timeline = project.timeline
    timeline_path = f"timelines.{timeline.id}"
    video_clips: list[MediaClip] = []
    audio_clips: list[tuple[Track, MediaClip]] = []
    text_clips: list[tuple[Track, TextClip]] = []

    for track in timeline.tracks:
        for item in track.items:
            if isinstance(item, TextClip):
                text_clips.append((track, item))
                continue
            stream = project.get_asset(item.asset_id).get_stream(item.stream_id)
            if isinstance(stream, VideoStream):
                video_clips.append(item)
            else:
                audio_clips.append((track, item))

    issues: list[ProgramEvaluationIssue] = []
    if audio_clips and not video_clips:
        issues.append(
            ProgramEvaluationIssue(
                code=ProgramUnsupportedCode.AUDIO_ONLY_PROGRAM,
                path=timeline_path,
                entity_id=timeline.id,
                detected_content_kind=ProgramContentKind.AUDIO_ONLY,
                related_entity_ids=tuple(clip.id for _, clip in audio_clips),
            )
        )
    elif video_clips:
        linked_audio_clip_ids = {
            link.audio_clip_id for link in timeline.av_clip_links
        }
        for track, clip in audio_clips:
            if clip.id not in linked_audio_clip_ids:
                issues.append(
                    ProgramEvaluationIssue(
                        code=ProgramUnsupportedCode.INDEPENDENT_AUDIO_CLIP,
                        path=(
                            f"{timeline_path}.tracks.{track.id}.items.{clip.id}"
                        ),
                        entity_id=clip.id,
                        detected_content_kind=ProgramContentKind.AUDIO_ONLY,
                    )
                )

    for track, clip in text_clips:
        issues.append(
            ProgramEvaluationIssue(
                code=ProgramUnsupportedCode.TEXT_CLIP,
                path=f"{timeline_path}.tracks.{track.id}.items.{clip.id}",
                entity_id=clip.id,
            )
        )
    return tuple(issues)
