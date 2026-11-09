from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from fractions import Fraction

from movix.core import (
    AnimationStickerObject,
    AudioFadeEnvelope,
    ClipColorAdjustments,
    CoreError,
    ErrorCode,
    FrameRate,
    Time,
    TimeRange,
)
from movix.program import (
    ProgramCaptionLayer,
    ProgramEvaluationSuccess,
    ProgramExecutionWindow,
    ProgramExecutionWindowAudio,
    ProgramExecutionWindowVideo,
    ProgramExecutionWindowVideoSample,
    compile_program_execution_window,
)
from movix.media import (
    AnimationResourceResolver,
    MediaError,
    render_animation_sticker,
)
from movix.media.lut import (
    LutLibrary,
    LutResourceError,
    default_lut_library,
    resolve_creative_lut,
)
from movix.ui import (
    PreviewCaptionRequest,
    PreviewCreativeLut,
    PreviewGraphicsObject,
    PreviewLayerRequest,
    PreviewRequest,
    PreviewStickerRaster,
)

from .monitor_draft import (
    MonitorAudioFadeDraft,
    MonitorAudioLevelDraft,
    MonitorGraphicsDraft,
    MonitorVideoParameterDraft,
    MonitorVideoTransformSetDraft,
    _require_monitor_draft,
)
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
        monitor_bypass: frozenset[tuple[str, str]] = frozenset(),
        monitor_color_bypass: frozenset[str] = frozenset(),
        monitor_draft: object | None = None,
        lut_library: LutLibrary | None = None,
        animation_resolver: AnimationResourceResolver | None = None,
        approximate_scrub: bool = False,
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
        self._monitor_bypass = frozenset(monitor_bypass)
        self._monitor_color_bypass = frozenset(monitor_color_bypass)
        self._monitor_draft = _require_monitor_draft(monitor_draft)
        if lut_library is None:
            self._lut_library = default_lut_library()
        elif not isinstance(lut_library, LutLibrary):
            raise TypeError("lut_library must be a LutLibrary or None")
        else:
            self._lut_library = lut_library
        if animation_resolver is None:
            self._animation_resolver = AnimationResourceResolver()
        elif not isinstance(animation_resolver, AnimationResourceResolver):
            raise TypeError(
                "animation_resolver must be an AnimationResourceResolver or "
                "None"
            )
        else:
            self._animation_resolver = animation_resolver
        if not isinstance(approximate_scrub, bool):
            raise TypeError("approximate_scrub must be a bool")
        # Only a continuous scrub generation may ask for a nearby decoded
        # source frame; every other demand of this projection stays exact.
        self._approximate_scrub = approximate_scrub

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
        raster_scale: Fraction = Fraction(1),
    ) -> PreviewRequest | None:
        if not isinstance(at, Time) or at < Time.zero():
            raise CoreError(
                ErrorCode.INVALID_TIME,
                "Preview Program time must be a non-negative Time",
                path="at",
                details={"at": repr(at)},
            )
        if not isinstance(raster_scale, Fraction) or isinstance(raster_scale, bool):
            raise TypeError("raster_scale must be an exact Fraction")
        if not Fraction(0) < raster_scale <= Fraction(1):
            raise ValueError("raster_scale must stay inside (0, 1]")
        approximate = self._approximate_scrub
        samples = self._window.video_samples_at(at)
        canvas = self._window.canvas_intent.canvas
        if not samples:
            # No video contribution at this frame.  A visible main-Track cue
            # still makes it a Program frame: the Program canvas supplies the
            # canonical black background and the shared caption stage paints
            # the cue, exactly as Export burns it in over a gap.  A gap without
            # a cue stays a gap.
            frame_time = self._frame_time(at)
            caption = self._caption_request(frame_time)
            graphics = self._graphics_request(frame_time)
            if caption is None and not graphics:
                return None
            return PreviewRequest(
                generation=generation,
                timeline_id=self.timeline_id,
                timeline_time=frame_time,
                canvas=canvas,
                layers=(),
                caption=caption,
                graphics=graphics,
                raster_scale=raster_scale,
                approximate_scrub=approximate,
            )
        frame_time = samples[0].program_time
        return PreviewRequest(
            generation=generation,
            timeline_id=self.timeline_id,
            timeline_time=frame_time,
            canvas=canvas,
            layers=tuple(self._layer_request(sample) for sample in samples),
            caption=self._caption_request(frame_time),
            graphics=self._graphics_request(frame_time),
            raster_scale=raster_scale,
            approximate_scrub=approximate,
        )

    def _frame_time(self, at: Time) -> Time:
        """Floor one Program time to the Sequence edit-rate frame grid."""

        position = at.to_fraction() * Fraction(
            self.edit_rate.numerator, self.edit_rate.denominator
        )
        index = position.numerator // position.denominator
        return Time.frames(index, self.edit_rate)

    def _caption_request(
        self,
        at: Time,
    ) -> PreviewCaptionRequest | None:
        """Project the visible main-Caption-Track cue of one Program time.

        Visibility, cue identity and the unified style are owned by the Program
        execution window; this adapter only forwards that value.  Preview is a
        monitor, so a restricted (fallback) paint is allowed here whereas
        Export refuses it.
        """

        layer = self._window.caption_at(at)
        if layer is None:
            return None
        if not isinstance(layer, ProgramCaptionLayer):
            raise TypeError(
                "Program execution window returned an unsupported caption value"
            )
        return PreviewCaptionRequest(
            track_id=layer.track_id,
            cue_id=layer.cue_id,
            language=layer.language,
            text=layer.text,
            style=layer.style,
            timeline_range=layer.timeline_range,
            frame_time=at if layer.frame_time is None else layer.frame_time,
            fallback_allowed=True,
        )

    def _graphics_request(
        self,
        at: Time,
    ) -> tuple[PreviewGraphicsObject, ...]:
        """Project the visible Title/Graphics objects of one Program time.

        Visibility, Track order and the persistent object values are owned by
        the Program execution window; the per-frame Fade alpha is resolved here
        by the one Core policy (``ProgramGraphicsLayer.alpha_at``), so Preview
        and Export cannot diverge. Preview is a monitor, so a restricted
        (fallback) paint is allowed here whereas Export refuses it.
        """

        layers = self._window.graphics_at(at)
        canvas = self._window.canvas_intent.canvas
        projected: list[PreviewGraphicsObject] = []
        for layer in layers:
            graphic = self._graphics_value(layer)
            sticker = None
            failure = ""
            if isinstance(graphic, AnimationStickerObject):
                resource = layer.animation_resource
                if resource is None or resource.id != graphic.resource_id:
                    failure = "animation_resource_missing"
                else:
                    resolution = self._animation_resolver.resolve(resource)
                    if not resolution.is_resolved:
                        failure = resolution.code
                    else:
                        try:
                            rendered = render_animation_sticker(
                                resolution,
                                sticker=graphic,
                                at=at,
                                canvas=canvas,
                            )
                        except MediaError as error:
                            failure = error.code
                        else:
                            if rendered is not None:
                                raster = rendered.raster
                                sticker = PreviewStickerRaster(
                                    width=raster.width,
                                    height=raster.height,
                                    rgba=raster.rgba,
                                    source_width=rendered.source_width,
                                    source_height=rendered.source_height,
                                )
            alpha = layer.alpha_at(at)
            if isinstance(graphic, AnimationStickerObject):
                alpha = alpha * graphic.opacity
            projected.append(
                PreviewGraphicsObject(
                    track_id=layer.track_id,
                    object_id=layer.object_id,
                    graphic=graphic,
                    opacity=alpha,
                    reveal_elapsed=layer.reveal_elapsed_at(at),
                    fallback_allowed=True,
                    sticker=sticker,
                    sticker_failure=failure,
                )
            )
        return tuple(projected)

    def _graphics_value(self, layer: object) -> object:
        """Return one Program graphics value, with the monitor draft applied.

        The draft is session-only monitor state: it can only replace the value
        of the exact object it belongs to, it never enters the Project, history,
        dirty, revision or the Export plan, and clearing it restores the
        persisted object on the next refresh.
        """

        draft = self._monitor_draft
        if not isinstance(draft, MonitorGraphicsDraft):
            return layer.graphics
        if draft.object_id != layer.object_id:
            return layer.graphics
        return draft.graphics

    def _video_draft(
        self,
        clip_id: str,
    ) -> MonitorVideoParameterDraft | None:
        """Return the video parameter draft bound to exactly this Clip.

        A multi-target canvas Transform draft is resolved to the same
        single-Clip value shape here: only the member whose ``clip_id`` matches
        contributes, and the derived value carries just that member's Transform.
        It is a view of the one live draft, never a second draft state, so the
        Program projection keeps one application path.
        """

        draft = self._monitor_draft
        if isinstance(draft, MonitorVideoTransformSetDraft):
            transform = draft.transform_for(clip_id)
            if transform is None:
                return None
            return MonitorVideoParameterDraft(
                clip_id=clip_id, transform=transform
            )
        if not isinstance(draft, MonitorVideoParameterDraft):
            return None
        if draft.clip_id != clip_id:
            return None
        return draft

    def _drafted_effects(
        self,
        clip_id: str,
        effects: tuple[object, ...],
    ) -> tuple[object, ...]:
        """Replace only the parameters/mask of the accepted entries a draft names.

        The accepted stack keeps owning identity, kind, order, enablement and
        ``active_range``: a drafted entry is substituted in place only when its
        ``effect_id`` exists in the accepted stack *and* the drafted kind equals
        that accepted entry's kind. Everything else (unknown identity, another
        kind, an entry the demand does not contain) resolves to the accepted
        entry, so a draft can never add, drop, re-order, re-kind, enable or
        disable anything. ``MonitorEffectDraft`` already rejects illegal
        parameters/mask combinations at construction, so this never raises while
        a Preview demand is being built.
        """

        draft = self._video_draft(clip_id)
        if draft is None or not draft.effects:
            return effects
        updated: list[object] = []
        for effect in effects:
            candidate = draft.effect(effect.id)
            if candidate is None or candidate.kind is not effect.kind:
                updated.append(effect)
                continue
            updated.append(
                replace(effect, params=candidate.params, mask=candidate.mask)
            )
        return tuple(updated)

    def _drafted_sample(
        self,
        sample: ProgramExecutionWindowVideoSample,
    ) -> ProgramExecutionWindowVideoSample:
        """Return one sample with the monitor draft applied to its video value.

        The draft replaces the accepted static Transform, Opacity and/or the
        parameters of the effect entries it names inside the *Program
        contribution* carried by the sample. Everything else (identity, source
        mapping, range, blend, transition, color) is unchanged, so the demand
        stays one authoritative Program contribution and Preview keeps showing
        only values the Project could accept. Applying it here, rather than only
        on the layer, keeps the layer and its window sample consistent.
        """

        video = sample.video
        draft = self._video_draft(video.clip_id)
        if draft is None:
            return sample
        effects = self._drafted_effects(video.clip_id, video.effects)
        transform = video.transform if draft.transform is None else draft.transform
        opacity = video.opacity if draft.opacity is None else draft.opacity
        lut = video.lut if draft.lut is None else draft.lut
        if (
            transform == video.transform
            and opacity == video.opacity
            and effects == video.effects
            and lut == video.lut
        ):
            return sample
        updated = replace(
            video,
            transform=transform,
            opacity=opacity,
            effects=effects,
            lut=lut,
        )
        return replace(sample, video=updated)

    def _resolved_creative_lut(self, video: object) -> PreviewCreativeLut | None:
        """Resolve one Clip's creative LUT to its verified grid.

        The persistent reference is the exact content identity the Project
        records, so resolution can only succeed or fail: there is no
        same-name fallback and no silent unfiltered frame. A zero intensity is
        the documented identity and is not sent to the compositor at all.
        """

        reference = getattr(video, "lut", None)
        if reference is None or reference.intensity == 0:
            return None
        try:
            resolved = resolve_creative_lut(reference, self._lut_library)
        except LutResourceError as error:
            raise MediaError(
                error.code,
                f"Creative LUT {reference.name!r} is not available",
                details=(
                    ("clip_id", getattr(video, "clip_id", "")),
                    ("lut_id", reference.lut_id),
                ),
            ) from None
        return PreviewCreativeLut(
            lut_id=resolved.grid.lut_id,
            size=resolved.grid.size,
            intensity=resolved.intensity,
            data=resolved.grid.data,
        )

    def _layer_request(
        self,
        sample: ProgramExecutionWindowVideoSample,
    ) -> PreviewLayerRequest:
        sample = self._drafted_sample(sample)
        video = sample.video
        return PreviewLayerRequest(
            track_id=video.track_id,
            clip_id=video.clip_id,
            element_id=video.element_id,
            asset_id=video.source.asset_id,
            stream_id=video.source.stream_id,
            media_target=video.media_target,
            binding=video.binding,
            source_revision=self._video_revision(
                video.media_revision, video.clip_id
            ),
            source_time=sample.source_time,
            sample_time=sample.sample_time,
            source_frame=sample.source_frame,
            display_transform=video.display_transform,
            transform=video.transform,
            opacity=video.opacity,
            blend_mode=video.blend_mode,
            window_sample=sample,
            source_pixel_aspect_ratio=self._source_pixel_aspect_ratio(video),
            transition_group=video.transition_group,
            mix_weight=video.mix_weight,
            fade_color=video.fade_color,
            effects=tuple(
                effect
                for effect in video.effects
                if (video.clip_id, effect.id) not in self._monitor_bypass
            ),
            color=(
                ClipColorAdjustments()
                if video.clip_id in self._monitor_color_bypass
                else video.color
            ),
            lut=self._resolved_creative_lut(video),
        )

    def resolve_video_lookaheads(
        self,
        current: PreviewRequest,
        *,
        generation: int,
        max_frames: int,
        max_span: Time,
    ) -> tuple[PreviewRequest, ...]:
        """Resolve the bounded same-source future window from the window.

        The window is a run of successive edit-frame Program demands of the
        current contribution. It stops at the first frame that would belong to
        another physical source (clip, asset, stream, media target, binding or
        source revision), at a gap, at EOS, at the compiled window's edge, at
        ``max_frames`` entries or when the next frame is farther than
        ``max_span`` from the current demand. A hard cut therefore never
        becomes a decoder guess, and a slow source never queues a long run of
        frames nobody will reach.
        """

        if not isinstance(current, PreviewRequest):
            raise TypeError("current must be a PreviewRequest")
        if isinstance(max_frames, bool) or max_frames < 0:
            raise ValueError("max_frames must be a non-negative integer")
        if not isinstance(max_span, Time) or max_span <= Time.zero():
            raise ValueError("max_span must be a positive Time")
        window: list[PreviewRequest] = []
        frame = self.edit_rate.frame_duration
        for index in range(1, max_frames + 1):
            offset = Time.seconds(frame.to_fraction() * index)
            if offset > max_span:
                break
            next_time = current.timeline_time + offset
            if next_time >= self.duration:
                break
            try:
                candidate = self.resolve_video_request(
                    next_time,
                    generation=generation,
                    raster_scale=current.raster_scale,
                )
            except CoreError:
                break
            if candidate is None or candidate == current:
                break
            if not _same_layer_stack(current, candidate):
                break
            window.append(candidate)
        return tuple(window)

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
        adjacent = []
        for current_layer in current.layers:
            sample = current_layer.window_sample
            if not isinstance(sample, ProgramExecutionWindowVideoSample):
                continue
            next_video = self._next_adjacent_video(sample.video)
            if (
                next_video is not None
                and next_video.binding is not None
                and next_video.media_revision is not None
                and next_video.timeline_range.start > current.timeline_time
            ):
                adjacent.append(next_video)
        if not adjacent:
            return None
        next_video = min(
            adjacent,
            key=lambda video: video.timeline_range.start,
        )
        cut = next_video.timeline_range.start
        try:
            candidate = self.resolve_video_request(
                cut,
                generation=generation,
                raster_scale=current.raster_scale,
            )
        except CoreError:
            return None
        if candidate is None or candidate == current:
            return None
        # The authoritative demand at the cut contains every layer that will
        # be displayed there.  Prewarm that complete stack, including overlays
        # that continue across the cut, so promotion can remove the loading
        # flash without inventing a second composition path.
        if not any(
            layer.clip_id == next_video.clip_id for layer in candidate.layers
        ):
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
            limiter=self._window.audio_limiter,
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
        speed = contribution.speed
        source_start = contribution.source_range.start + Time.seconds(
            (at - segment_start).to_fraction() * speed
        )
        if contribution.sample_rate is None:
            raise CoreError(
                ErrorCode.UNSUPPORTED_OPERATION,
                "Preview audio requires an approved source sample rate",
                entity_id=contribution.source.asset_id,
            )
        return ResolvedPreviewAudioContent(
            level_db=(
                contribution.level_db
                + self._audio_level_adjustment(contribution)
            ),
            channels=contribution.channels,
            fade=self._audio_fade(contribution, remaining),
            element_id=contribution.element_id,
            effects=contribution.effects,
            limiter=self._window.audio_limiter,
            timeline_id=self.timeline_id,
            timeline_range=remaining,
            track_id=contribution.track_id,
            clip_id=contribution.clip_id,
            asset_id=contribution.source.asset_id,
            stream_id=contribution.source.stream_id,
            media_target=contribution.media_target,
            source_range=TimeRange(
                source_start,
                Time.seconds(remaining.duration.to_fraction() * speed),
            ),
            asset_presentation_range=TimeRange(
                contribution.presentation_offset + source_start,
                Time.seconds(remaining.duration.to_fraction() * speed),
            ),
            speed=speed,
            source_sample_rate=contribution.sample_rate,
            binding=contribution.binding,
            physical_first_presentation_time=contribution.presentation_offset,
        )

    def _audio_fade(
        self,
        contribution: ProgramExecutionWindowAudio,
        remaining: TimeRange,
    ) -> AudioFadeEnvelope | None:
        """Return the audio fade of one contribution with the monitor draft.

        Only the exact Clip named by a fade draft is affected, and the draft's
        own Clip range is the envelope anchor. A draft for another Clip, or one
        whose Clip range does not cover the window being resolved, contributes
        nothing, so a late or mismatched result can never re-anchor another
        Clip's envelope.
        """

        draft = self._monitor_draft
        if not isinstance(draft, MonitorAudioFadeDraft):
            return contribution.fade
        if draft.clip_id != contribution.clip_id:
            return contribution.fade
        if (
            draft.clip_range.start > remaining.start
            or draft.clip_range.end < remaining.end
        ):
            return contribution.fade
        if draft.fade is None:
            return None
        return AudioFadeEnvelope(fade=draft.fade, clip_range=draft.clip_range)

    def _audio_level_adjustment(
        self,
        contribution: ProgramExecutionWindowAudio,
    ) -> Fraction:
        """Return the drafted level difference for one Program contribution.

        Only the exact Track (and, when the draft names one, the exact
        Clip/Element) is affected. Program keeps owning the composed
        ``element + track`` gain, so the draft cannot become a second level
        owner; a draft for another target contributes nothing.
        """

        draft = self._monitor_draft
        if not isinstance(draft, MonitorAudioLevelDraft):
            return Fraction(0)
        if draft.track_id != contribution.track_id:
            return Fraction(0)
        adjustment = draft.level_adjustment_db
        if (
            draft.clip_id is not None
            and draft.element_id is not None
            and draft.clip_id == contribution.clip_id
            and draft.element_id == contribution.element_id
        ):
            adjustment += draft.element_level_adjustment_db
        return adjustment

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


def _same_layer_stack(
    current: PreviewRequest,
    candidate: PreviewRequest,
) -> bool:
    """True when two frames address the same ordered physical layer stack.

    Only the sample times and frame numbers may differ (the next edit frame of
    the same segment); every Program contribution identity, physical source
    identity, binding, revision, display transform, pixel aspect and Clip-owned
    parameter must match exactly.
    """

    if len(current.layers) != len(candidate.layers):
        return False
    for left, right in zip(current.layers, candidate.layers):
        if (
            left.track_id != right.track_id
            or left.clip_id != right.clip_id
            or left.element_id != right.element_id
            or left.asset_id != right.asset_id
            or left.stream_id != right.stream_id
            or left.media_target != right.media_target
            or left.binding != right.binding
            or left.source_revision != right.source_revision
            or left.display_transform != right.display_transform
            or left.transform != right.transform
            or left.opacity != right.opacity
            or left.blend_mode != right.blend_mode
            or left.source_pixel_aspect_ratio != right.source_pixel_aspect_ratio
            or left.transition_group != right.transition_group
            or left.mix_weight != right.mix_weight
            or left.fade_color != right.fade_color
        ):
            return False
    return True


__all__: list[str] = []
