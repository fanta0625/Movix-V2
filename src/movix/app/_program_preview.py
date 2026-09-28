from __future__ import annotations

from collections.abc import Mapping
from fractions import Fraction

from movix.core import (
    CoreError,
    ErrorCode,
    FrameRate,
    Time,
    TimeRange,
)
from movix.program import (
    ProgramEvaluationSuccess,
    ProgramExecutionWindow,
    ProgramExecutionWindowAudio,
    ProgramExecutionWindowVideo,
    ProgramExecutionWindowVideoSample,
    compile_program_execution_window,
)
from movix.ui import PreviewRequest

from .preview_audio import (
    PreviewAudioResolution,
    PreviewAudioSilenceReason,
    ResolvedPreviewAudioContent,
    ResolvedPreviewAudioMix,
    ResolvedPreviewAudioSilence,
    ResolvedPreviewOutsideTimeline,
)


def compile_full_program_window(
    program: ProgramEvaluationSuccess,
    source_revisions: Mapping[str, int] | None = None,
) -> ProgramExecutionWindow:
    """Compile the whole Program into one window for non-streaming consumers."""

    return compile_program_execution_window(
        program,
        source_revisions=source_revisions,
    )


class _ProgramPreviewProjection:
    """Map one immutable Program execution window onto Preview demands.

    The canonical contribution, source mapping, and exact sample resolution are
    owned by the compiled `ProgramExecutionWindow`; this adapter only turns the
    window's values into the existing `PreviewRequest` and preview-audio DTOs.
    It never scans Track/Clip or re-derives Program contributions.
    """

    def __init__(
        self,
        program: ProgramEvaluationSuccess,
        window: ProgramExecutionWindow,
        *,
        source_pixel_aspect_ratios: Mapping[tuple[str, int], Fraction]
        | None = None,
    ) -> None:
        if type(program) is not ProgramEvaluationSuccess:
            raise TypeError("program must be an exact ProgramEvaluationSuccess")
        if not isinstance(window, ProgramExecutionWindow):
            raise TypeError("window must be a ProgramExecutionWindow")
        self._program = program
        self._window = window
        self._source_pixel_aspect_ratios = dict(
            source_pixel_aspect_ratios or {}
        )

    @property
    def program(self) -> ProgramEvaluationSuccess:
        return self._program

    @property
    def window(self) -> ProgramExecutionWindow:
        return self._window

    @property
    def project_id(self) -> str:
        return self._program.correlation.project_id

    @property
    def timeline_id(self) -> str:
        return self._program.correlation.graph_id

    @property
    def edit_rate(self) -> FrameRate:
        return self._window.edit_rate

    @property
    def duration(self) -> Time:
        return self._window.duration

    def covers(self, start: Time, end: Time) -> bool:
        window_range = self._window.range
        return (
            window_range is not None
            and window_range.start <= start
            and window_range.end >= end
        )

    def has_future_audio(self, at: Time = Time.zero()) -> bool:
        return self._window.has_future_audio(at)

    def resolve_video_request(
        self,
        at: Time,
        *,
        generation: int,
    ) -> PreviewRequest | None:
        if not isinstance(at, Time) or at < Time.zero():
            raise CoreError(
                ErrorCode.INVALID_TIME,
                "Preview Program time must be a non-negative Time",
                path="at",
                details={"at": repr(at)},
            )
        sample = self._window.video_sample_at(at)
        if sample is None:
            return None
        video = sample.video
        return PreviewRequest(
            generation=generation,
            timeline_id=self.timeline_id,
            timeline_time=sample.program_time,
            track_id=video.track_id,
            clip_id=video.clip_id,
            asset_id=video.source.asset_id,
            stream_id=video.source.stream_id,
            media_target=video.media_target,
            source_time=sample.source_time,
            sample_time=sample.sample_time,
            source_frame=sample.source_frame,
            binding=video.binding,
            display_transform=video.display_transform,
            source_revision=self._video_revision(video.media_revision, video.clip_id),
            window_sample=sample,
            canvas=self._window.canvas_intent.canvas,
            source_pixel_aspect_ratio=self._source_pixel_aspect_ratio(video),
        )

    def resolve_video_lookahead(
        self,
        current: PreviewRequest,
        *,
        generation: int,
    ) -> PreviewRequest | None:
        """Resolve at most one same-source future frame from the window.

        The lookahead is the next edit-frame Program demand.  It is returned
        only when it belongs to the same physical source (clip, asset, stream,
        media target, binding and source revision) as the current demand, so a
        hard cut, gap, EOS or unsupported neighbour never becomes a decoder
        guess.  A neighbour outside the compiled window is simply not
        prefetched.
        """

        if not isinstance(current, PreviewRequest):
            raise TypeError("current must be a PreviewRequest")
        next_time = current.timeline_time + self.edit_rate.frame_duration
        if next_time >= self.duration:
            return None
        try:
            candidate = self.resolve_video_request(
                next_time,
                generation=generation,
            )
        except CoreError:
            return None
        if candidate is None or candidate == current:
            return None
        if not _same_video_source(current, candidate):
            return None
        return candidate

    def resolve_video_cut_prewarm(
        self,
        current: PreviewRequest,
        *,
        generation: int,
    ) -> PreviewRequest | None:
        """Resolve the exact cut-point sample of the directly adjacent cut.

        The target is only the video contribution that starts exactly at the
        current contribution's end (a direct hard cut), is explicitly present
        in the bounded window, and carries a valid binding and media
        observation revision.  A gap (V1 -> gap -> V2), EOS, a window that does
        not yet reach the cut, or a missing binding/revision all resolve to
        ``None``: the decoder never guesses a neighbouring clip, prewarms
        across a gap or fills the cut with the previous contribution's frame.
        """

        if not isinstance(current, PreviewRequest):
            raise TypeError("current must be a PreviewRequest")
        if self._window.range is None:
            return None
        sample = current.window_sample
        if not isinstance(sample, ProgramExecutionWindowVideoSample):
            return None
        next_video = self._next_adjacent_video(sample.video)
        if next_video is None:
            return None
        if next_video.binding is None or next_video.media_revision is None:
            return None
        cut = next_video.timeline_range.start
        if cut <= current.timeline_time:
            return None
        try:
            candidate = self.resolve_video_request(cut, generation=generation)
        except CoreError:
            return None
        if candidate is None or candidate == current:
            return None
        return candidate

    def _next_adjacent_video(
        self,
        current_video: ProgramExecutionWindowVideo,
    ) -> ProgramExecutionWindowVideo | None:
        """Return the video contribution starting exactly at the current end.

        A gap or a window that does not reach the cut yields ``None``; only a
        direct adjacent hard cut is prewarmed.
        """

        end = current_video.timeline_range.end
        for video in self._window.video:
            if video.timeline_range.start == end:
                return video
        return None

    def resolve_audio_at(self, at: Time) -> PreviewAudioResolution:
        if not isinstance(at, Time) or at < Time.zero():
            raise CoreError(
                ErrorCode.INVALID_TIME,
                "Preview Program time must be a non-negative Time",
                path="at",
                details={"at": repr(at)},
            )
        if at >= self.duration:
            return ResolvedPreviewOutsideTimeline(
                timeline_id=self.timeline_id,
                timeline_time=at,
                timeline_duration=self.duration,
            )
        segment = self._window.audio_segment_at(at)
        if segment is None:
            raise CoreError(
                ErrorCode.INVALID_PROJECT,
                "Preview execution window does not cover an in-range time",
                entity_id=self.timeline_id,
            )
        remaining = TimeRange(at, segment.timeline_range.end - at)
        if not segment.contributions:
            return ResolvedPreviewAudioSilence(
                timeline_id=self.timeline_id,
                timeline_range=remaining,
                reason=PreviewAudioSilenceReason.CANONICAL_SILENCE,
            )
        contents = tuple(
            self._audio_content(
                contribution,
                at,
                segment.timeline_range.start,
                remaining,
            )
            for contribution in segment.contributions
        )
        if len(contents) == 1:
            return contents[0]
        return ResolvedPreviewAudioMix(
            timeline_id=self.timeline_id,
            timeline_range=remaining,
            contributions=contents,
        )

    def _audio_content(
        self,
        contribution: object,
        at: Time,
        segment_start: Time,
        remaining: TimeRange,
    ) -> ResolvedPreviewAudioContent:
        if not isinstance(contribution, ProgramExecutionWindowAudio):
            raise TypeError(
                "Preview execution window has an unsupported audio value"
            )
        source_start = contribution.source_range.start + (at - segment_start)
        if contribution.sample_rate is None:
            raise CoreError(
                ErrorCode.UNSUPPORTED_OPERATION,
                "Preview audio requires an approved source sample rate",
                entity_id=contribution.source.asset_id,
            )
        return ResolvedPreviewAudioContent(
            timeline_id=self.timeline_id,
            timeline_range=remaining,
            track_id=contribution.track_id,
            clip_id=contribution.clip_id,
            asset_id=contribution.source.asset_id,
            stream_id=contribution.source.stream_id,
            media_target=contribution.media_target,
            source_range=TimeRange(source_start, remaining.duration),
            asset_presentation_range=TimeRange(
                contribution.presentation_offset + source_start,
                remaining.duration,
            ),
            source_sample_rate=contribution.sample_rate,
            binding=contribution.binding,
            physical_first_presentation_time=contribution.presentation_offset,
        )

    def _video_revision(self, revision: int | None, clip_id: str) -> int:
        if revision is None:
            raise CoreError(
                ErrorCode.INVALID_PROJECT,
                "Preview Program video dependency has no media observation revision",
                entity_id=clip_id,
            )
        return revision

    def _source_pixel_aspect_ratio(
        self,
        video: ProgramExecutionWindowVideo,
    ) -> Fraction | None:
        """Return the admitted exact source pixel aspect for one contribution.

        The value is a resource fact recorded by admission/preflight, keyed by
        the bound container stream.  Missing facts stay ``None``; the native
        executor structurally rejects the demand instead of guessing square
        pixels or falling back to another geometry.
        """

        binding = video.binding
        if binding is None:
            return None
        return self._source_pixel_aspect_ratios.get(
            (video.source.asset_id, binding.container_stream_index)
        )


def _same_video_source(
    current: PreviewRequest,
    candidate: PreviewRequest,
) -> bool:
    """True when two Program demands address the same physical video source."""

    return (
        current.clip_id == candidate.clip_id
        and current.asset_id == candidate.asset_id
        and current.stream_id == candidate.stream_id
        and current.media_target == candidate.media_target
        and current.binding == candidate.binding
        and current.source_revision == candidate.source_revision
    )


__all__: list[str] = []
