from __future__ import annotations

from dataclasses import replace
from fractions import Fraction

from movix.core import (
    Asset,
    ContainerStreamBinding,
    ExpectedMediaBaseline,
    FrameRate,
    LocalSemanticMediaTarget,
    PhysicalStreamSignature,
    StreamKind,
    Time,
    TimeRange,
    TrackKind,
    VideoDisplayTransform,
    VideoFrameRateMode,
    VideoStream,
)
from movix.media import (
    AssetMediaObservation,
    AssetObservedMedia,
    CadenceProbeMode,
    MediaLocationObservation,
    MediaObservationBatchDelivery,
    MediaObservationBatchRequest,
    MediaObservationDelivery,
    MediaObservationFailure,
    MediaObservationFailureReason,
    MediaObservationLifecycle,
    MediaObservationRequest,
    MediaObservationScope,
    MediaUriKind,
    ObservedVideoStreamColor,
)

from tests.core.support import local_media_target
from tests.media.support import color_facts


def expected_media_baseline() -> ExpectedMediaBaseline:
    return ExpectedMediaBaseline(
        "lightweight_file_stream.v0.1",
        "inode:1",
        10,
        20,
        (
            PhysicalStreamSignature(
                0,
                11,
                StreamKind.VIDEO,
                Fraction(1, 90_000),
                Time.zero(),
                Time.zero(),
                Time.seconds(1),
                VideoFrameRateMode.CONSTANT,
                FrameRate(25),
                VideoDisplayTransform(),
                1_920,
                1_080,
                Fraction(1, 1),
                None,
            ),
        ),
    )


def project_with_video(
    *,
    project_id: str,
    expected_baseline: ExpectedMediaBaseline | None,
):
    from movix.core import ProgramCanvas, ProgramSettings
    from movix.core._clip import Clip, ClipCompositing, VideoElement
    from movix.core import Project

    project = Project.create(
        name="Program preflight",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            FrameRate(25, 1), ProgramCanvas(1_920, 1_080, Fraction(1, 1))
        ),
        project_id=project_id,
        sequence_id="sequence-1",
        timeline_id="timeline-1",
    )
    asset = project.add_asset(
        asset_id="asset-1",
        name="Camera",
        semantic_media_target=local_media_target("media/camera.mov"),
        expected_media_baseline=expected_baseline,
        streams=(
            VideoStream(
                id="video-1",
                duration=Time.seconds(1),
                frame_rate=FrameRate(25),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 11),
            ),
        ),
    )
    editor = project.edit_timeline(project.timeline.id)
    track = editor.add_track(track_id="v1", name="V1", kind=TrackKind.MEDIA)
    element = VideoElement(
        "video-clip-1-element",
        asset.id,
        asset.streams[0].id,
        TimeRange(Time.zero(), Time.seconds(1)),
        TimeRange(Time.zero(), Time.seconds(1)),
    )
    editor.insert_clip(
        track.id,
        Clip(
            "video-clip-1",
            "video-clip-1",
            TimeRange(Time.zero(), Time.seconds(1)),
            (element,),
            primary_element_id=element.id,
            compositing=ClipCompositing(),
        ),
    )
    return project, asset


def observed(
    asset: Asset,
    *,
    signature: ExpectedMediaBaseline | None = None,
) -> AssetObservedMedia:
    target = asset.semantic_media_target
    baseline = expected_media_baseline() if signature is None else signature
    video = next(
        (
            stream
            for stream in baseline.physical_streams
            if stream.kind is StreamKind.VIDEO
        ),
        None,
    )
    video_color = (
        ()
        if video is None
        else (
            ObservedVideoStreamColor(
                video.container_stream_index,
                video.format_stream_id,
                color_facts(
                    size_bytes=baseline.size_bytes,
                    modified_time_ns=baseline.modified_time_ns,
                ),
            ),
        )
    )
    return AssetObservedMedia(
        asset.id,
        MediaLocationObservation(
            target.normalized_absolute_path,
            MediaUriKind.ABSOLUTE_LOCAL,
            target.resolved_location_key,
        ),
        baseline,
        video_color,
    )


def media_delivery(
    asset: Asset,
    observation: AssetMediaObservation,
    *,
    tab_id: str,
    session_id: str,
    runtime_id: str,
    runtime_generation: int,
    project_id: str,
    project_revision: int,
    source_context_id: str,
    source_context_revision: int,
    target: LocalSemanticMediaTarget | None = None,
    request_location: MediaLocationObservation | None = None,
    evidence_set_id: str = "owner-media-set-1",
    revision: int = 17,
    cadence_probe_mode: CadenceProbeMode = CadenceProbeMode.FULL_SCAN,
) -> MediaObservationDelivery:
    request = MediaObservationRequest(
        asset.id,
        asset.semantic_media_target if target is None else target,
        observation.location if request_location is None else request_location,
        MediaObservationScope(
            tab_id,
            session_id,
            runtime_id,
            runtime_generation,
            project_id,
            project_revision,
            source_context_id,
            source_context_revision,
        ),
        cadence_probe_mode=cadence_probe_mode,
    )
    ready = isinstance(observation, AssetObservedMedia)
    failure = None
    if not ready:
        failure = MediaObservationFailure(
            MediaObservationFailureReason(observation.reason.value),
            observation.reason.value,
        )
    return MediaObservationDelivery(
        "owner-subscription-1",
        request,
        request.work_key,
        (
            MediaObservationLifecycle.READY
            if ready
            else MediaObservationLifecycle.FAILED
        ),
        "owner-evidence-1",
        evidence_set_id,
        revision,
        observation,
        failure,
    )


def container_index_observation(
    observation: AssetObservedMedia,
) -> AssetObservedMedia:
    """Return the same observation with no proven cadence (quick index).

    A quick container index proves every consuming fact except cadence: the
    video streams stay ``frame_rate_mode=unknown`` with no frame rate, exactly
    as ``CadenceProbeMode.NONE`` produces them.
    """

    if not isinstance(observation, AssetObservedMedia):
        raise TypeError("observation must be an AssetObservedMedia")
    signature = observation.revision_signature
    return replace(
        observation,
        revision_signature=replace(
            signature,
            physical_streams=tuple(
                replace(
                    stream,
                    frame_rate_mode=VideoFrameRateMode.UNKNOWN,
                    frame_rate=None,
                )
                if stream.kind is StreamKind.VIDEO
                else stream
                for stream in signature.physical_streams
            ),
        ),
    )


def media_batch(
    deliveries: tuple[MediaObservationDelivery, ...],
    *,
    evidence_set_id: str = "owner-media-batch-1",
    revision: int | None = 19,
    lifecycle: MediaObservationLifecycle | None = None,
) -> MediaObservationBatchDelivery:
    ordered = tuple(sorted(deliveries, key=lambda value: value.request.asset_id))
    request = MediaObservationBatchRequest(
        tuple(value.request for value in ordered)
    )
    if lifecycle is None:
        lifecycle = (
            MediaObservationLifecycle.FAILED
            if any(
                value.lifecycle is MediaObservationLifecycle.FAILED
                for value in ordered
            )
            else MediaObservationLifecycle.READY
        )
    return MediaObservationBatchDelivery(
        "owner-batch-subscription-1",
        request,
        lifecycle,
        evidence_set_id,
        revision,
        ordered,
    )
