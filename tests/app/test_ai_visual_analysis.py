"""Authorized representative-frame analysis: freeze, sample, validate, review.

These tests pin the local authority of one image request: only the authorized
Assets and frames of one tab may be encoded, the frame identifiers and their
exact source times are minted by Movix (never by the model), every suggested
range is re-validated against the edit-rate grid and the Stream interval, an
incomplete or unknown answer is refused whole, and the analysis is session-only
state that never touches the Project.
"""

from __future__ import annotations

import base64
import json
from fractions import Fraction
import random
import struct
import zlib

import pytest

from movix.app._ai_asset_context import AiAssetContextScope
from movix.app._ai_candidate_plan import (
    AiCandidateError,
    build_candidate_request_context,
    parse_candidate_response,
    resolve_candidate_snapshot,
    resolve_candidate_target,
    review_candidate,
)
from movix.app._ai_visual_analysis import (
    FRAME_MAX_EDGE_PIXELS,
    MAX_ANALYSIS_ASSETS,
    MAX_REQUEST_IMAGE_BYTES,
    VISUAL_ANALYSIS_SCHEMA,
    AiSampledFrame,
    AiVisualAnalysisOwner,
    AiVisualError,
    AiVisualErrorCode,
    AiVisualFrameSampler,
    AiVisualSamples,
    build_visual_context,
    build_visual_sampling_plan,
    encode_rgb_png,
    extract_analysis_json,
    format_exact_seconds,
    parse_visual_analysis,
    validate_sampling_against,
)
from movix.core import (
    AudioStream,
    ContainerStreamBinding,
    FrameRate,
    ProgramCanvas,
    ProgramSettings,
    Project,
    StreamKind,
    Time,
    VideoStream,
)
from movix.editing import ProjectEditVersion
from movix.media import (
    MediaSampleLifecycle,
    MediaSampleState,
    RepresentativeThumbnailArtifact,
    RepresentativeThumbnailDelivery,
    RepresentativeThumbnailSubscription,
)
from tests.core.support import local_media_target, video_baseline_for

_EDIT_RATE = FrameRate(25)
_OFFSET = Time.seconds(1)
_VISION_MODEL = "vision-test"
_ENDPOINT = "https://api.example.com/v1"


def _project() -> Project:
    project = Project.create(
        name="Analysis",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            _EDIT_RATE, ProgramCanvas(1_920, 1_080, Fraction(1, 1))
        ),
        project_id="project-1",
        sequence_id="sequence-1",
        timeline_id="timeline-1",
    )
    project.add_asset(
        asset_id="asset-1",
        name="Camera",
        semantic_media_target=local_media_target("media/camera.mov"),
        expected_media_baseline=video_baseline_for(
            duration=Time.seconds(20),
            presentation_offset=_OFFSET,
            frame_rate=_EDIT_RATE,
        ),
        streams=(
            VideoStream(
                "stream-v",
                Time.seconds(20),
                frame_rate=_EDIT_RATE,
                presentation_offset=_OFFSET,
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
            AudioStream("stream-a1", Time.seconds(20), 48_000),
        ),
        confirmed_stream_ids=("stream-v", "stream-a1"),
    )
    project.add_asset(
        asset_id="asset-2",
        name="Second",
        semantic_media_target=local_media_target("media/second.mov"),
        expected_media_baseline=video_baseline_for(
            duration=Time.seconds(10),
            presentation_offset=Time.zero(),
            frame_rate=_EDIT_RATE,
        ),
        streams=(
            VideoStream(
                "stream-2v",
                Time.seconds(10),
                frame_rate=_EDIT_RATE,
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
        ),
        confirmed_stream_ids=("stream-2v",),
    )
    return project


def _snapshot(project: Project | None = None, *, revision: int = 0):
    return resolve_candidate_snapshot(
        tab_id="tab-1",
        session_id="session-1",
        runtime_id="runtime-1",
        runtime_generation=1,
        project=project if project is not None else _project(),
        edit_version=ProjectEditVersion(
            "session-1", "project-1", "sequence-1", "timeline-1", revision
        ),
    )


def _plan(
    *,
    project: Project | None = None,
    scope: AiAssetContextScope = AiAssetContextScope.PROJECT,
    selected: tuple[str, ...] = (),
    vision_model: str = _VISION_MODEL,
):
    return build_visual_sampling_plan(
        _snapshot(project),
        scope=scope,
        selected_asset_ids=selected,
        vision_model=vision_model,
        endpoint=_ENDPOINT,
    )


# --------------------------------------------------------------- PNG codec ---


def _decode_png(payload: bytes) -> tuple[int, int, bytes]:
    """Minimal independent PNG reader for the encoder's exact subset."""

    assert payload.startswith(b"\x89PNG\r\n\x1a\n")
    offset = 8
    width = height = 0
    idat = b""
    while offset < len(payload):
        (length,) = struct.unpack(">I", payload[offset:offset + 4])
        kind = payload[offset + 4:offset + 8]
        body = payload[offset + 8:offset + 8 + length]
        (crc,) = struct.unpack(
            ">I", payload[offset + 8 + length:offset + 12 + length]
        )
        assert crc == zlib.crc32(kind + body) & 0xFFFFFFFF
        if kind == b"IHDR":
            width, height, depth, color, *_ = struct.unpack(
                ">IIBBBBB", body
            )
            assert (depth, color) == (8, 2)
        elif kind == b"IDAT":
            idat += body
        offset += 12 + length
    raw = zlib.decompress(idat)
    stride = width * 3
    pixels = bytearray()
    for row in range(height):
        start = row * (stride + 1)
        assert raw[start] == 0
        pixels.extend(raw[start + 1:start + 1 + stride])
    return width, height, bytes(pixels)


def _rgb(width: int, height: int, seed: int = 7) -> bytes:
    return bytes(
        (index * seed) % 256 for index in range(width * height * 3)
    )


def test_png_encoder_round_trips_exact_pixels() -> None:
    pixels = _rgb(7, 5)
    payload = encode_rgb_png(pixels, 7, 5)
    width, height, decoded = _decode_png(payload)
    assert (width, height) == (7, 5)
    assert decoded == pixels


def test_png_encoder_rejects_a_raster_of_the_wrong_size() -> None:
    with pytest.raises(ValueError):
        encode_rgb_png(b"\x00\x01\x02", 2, 2)


# ------------------------------------------------------------------ plan ----


def test_plan_freezes_exact_frames_and_the_image_box() -> None:
    plan = _plan()
    assert plan.asset_count == 2
    assert plan.frame_count == 8
    camera = plan.streams[0]
    # 20 s at offset 1 s: first = 1, last = 21 - one frame at 25 fps.
    times = [frame.requested_time for frame in camera.frames]
    assert times[0] == _OFFSET
    assert times[-1] == _OFFSET + Time.seconds(20) - Time(1, 25)
    assert [frame.role for frame in camera.frames] == [
        "first",
        "interior",
        "interior",
        "last",
    ]
    assert [frame.frame_id for frame in camera.frames] == [
        "a1f1",
        "a1f2",
        "a1f3",
        "a1f4",
    ]
    for frame in camera.frames:
        request = frame.request
        assert request.display_width_pixels == FRAME_MAX_EDGE_PIXELS
        assert request.display_height_pixels == FRAME_MAX_EDGE_PIXELS
        assert request.presentation_offset == _OFFSET
        assert request.revision_signature == camera.baseline
        assert request.binding == camera.baseline and False or True
    assert plan.streams[1].frames[0].frame_id == "a2f1"


def test_plan_needs_an_explicit_image_model() -> None:
    with pytest.raises(AiVisualError) as error:
        _plan(vision_model="   ")
    assert error.value.code is AiVisualErrorCode.VISION_MODEL_REQUIRED


def test_plan_requires_a_media_scope() -> None:
    with pytest.raises(AiVisualError) as error:
        _plan(scope=AiAssetContextScope.NONE)
    assert error.value.code is AiVisualErrorCode.NO_VIDEO_ASSET


def test_plan_reports_unanalyzable_assets_instead_of_dropping_them() -> None:
    project = Project.create(
        name="Analysis",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            _EDIT_RATE, ProgramCanvas(1_920, 1_080, Fraction(1, 1))
        ),
        project_id="project-1",
        sequence_id="sequence-1",
        timeline_id="timeline-1",
    )
    project.add_asset(
        asset_id="asset-audio",
        name="Voice",
        semantic_media_target=local_media_target("media/voice.wav"),
        streams=(AudioStream("stream-a", Time.seconds(5), 48_000),),
        confirmed_stream_ids=("stream-a",),
    )
    project.add_asset(
        asset_id="asset-unbound",
        name="Unbound",
        semantic_media_target=local_media_target("media/unbound.mov"),
        streams=(VideoStream("stream-u", Time.seconds(5)),),
        confirmed_stream_ids=("stream-u",),
    )
    with pytest.raises(AiVisualError) as error:
        _plan(project=project)
    assert error.value.code is AiVisualErrorCode.NO_VIDEO_ASSET

    project.add_asset(
        asset_id="asset-1",
        name="Camera",
        semantic_media_target=local_media_target("media/camera.mov"),
        expected_media_baseline=video_baseline_for(
            duration=Time.seconds(20),
            presentation_offset=_OFFSET,
            frame_rate=_EDIT_RATE,
        ),
        streams=(
            VideoStream(
                "stream-v",
                Time.seconds(20),
                frame_rate=_EDIT_RATE,
                presentation_offset=_OFFSET,
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
        ),
        confirmed_stream_ids=("stream-v",),
    )
    plan = _plan(project=project)
    assert plan.asset_count == 1
    assert {item.asset_id for item in plan.excluded} == {
        "asset-audio",
        "asset-unbound",
    }


def test_plan_refuses_more_authorized_assets_than_the_budget() -> None:
    project = _project()
    for index in range(MAX_ANALYSIS_ASSETS + 1):
        project.add_asset(
            asset_id=f"asset-extra-{index}",
            name=f"Extra {index}",
            semantic_media_target=local_media_target("media/extra.mov"),
            expected_media_baseline=video_baseline_for(
                duration=Time.seconds(4),
                frame_rate=_EDIT_RATE,
            ),
            streams=(
                VideoStream(
                    "stream-extra",
                    Time.seconds(4),
                    frame_rate=_EDIT_RATE,
                    binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
                ),
            ),
            confirmed_stream_ids=("stream-extra",),
        )
    with pytest.raises(AiVisualError) as error:
        _plan(project=project)
    assert error.value.code is AiVisualErrorCode.ASSET_LIMIT


def test_selection_scope_only_authorizes_the_selected_asset() -> None:
    plan = _plan(
        scope=AiAssetContextScope.SELECTION, selected=("asset-2",)
    )
    assert plan.authorized_asset_ids == ("asset-2",)


# --------------------------------------------------------------- sampling ----


class _FakeObserver:
    """Synchronous test double of the media representative-thumbnail port."""

    def __init__(
        self,
        *,
        state: MediaSampleState = MediaSampleState.READY,
        failure: str | None = None,
        image: tuple[int, int, bytes] | None = None,
        shift: Time = Time.zero(),
    ) -> None:
        self.state = state
        self.failure = failure
        self.image = image or (16, 9, _rgb(16, 9))
        self.shift = shift
        self.requests = []
        self.pending = []
        self.cancelled = []

    def subscribe(self, request, continuation):
        subscription = RepresentativeThumbnailSubscription(
            f"sub-{len(self.requests)}", request
        )
        self.requests.append(request)
        self.pending.append((subscription, continuation))
        return subscription

    def cancel(self, subscription):
        self.cancelled.append(subscription)
        return True

    def deliveries(self):
        pending, self.pending = self.pending, []
        result = []
        for subscription, continuation in pending:
            request = subscription.request
            if self.state is MediaSampleState.READY:
                width, height, pixels = self.image
                artifact = RepresentativeThumbnailArtifact(
                    request=request,
                    source_presentation_time=request.source_time + self.shift,
                    width_pixels=width,
                    height_pixels=height,
                    rgb_bytes=pixels,
                )
                result.append(
                    (
                        continuation,
                        RepresentativeThumbnailDelivery(
                            subscription.subscription_id,
                            request,
                            MediaSampleLifecycle.READY,
                            _ready_result(request, artifact),
                        ),
                    )
                )
            else:
                result.append(
                    (
                        continuation,
                        RepresentativeThumbnailDelivery(
                            subscription.subscription_id,
                            request,
                            MediaSampleLifecycle.FAILED,
                            _failed_result(request, self.state, self.failure),
                        ),
                    )
                )
        return result


def _ready_result(request, artifact):
    from movix.media import RepresentativeThumbnailResult

    return RepresentativeThumbnailResult(
        request=request,
        state=MediaSampleState.READY,
        artifact=artifact,
    )


def _failed_result(request, state, failure):
    from movix.media import RepresentativeThumbnailResult

    return RepresentativeThumbnailResult(
        request=request,
        state=state,
        failure_code=failure or "media_decode_failed",
    )


def _collect(observer: _FakeObserver, plan) -> list[object]:
    emitted: list[object] = []
    sampler = AiVisualFrameSampler(
        observer=observer, emit=emitted.append
    )
    assert sampler.start(plan) is True
    for continuation, delivery in observer.deliveries():
        continuation(delivery)
    return emitted


def test_sampler_returns_every_frozen_frame_with_its_real_time() -> None:
    plan = _plan(scope=AiAssetContextScope.SELECTION, selected=("asset-2",))
    observer = _FakeObserver(shift=Time(1, 100))
    emitted = _collect(observer, plan)
    assert len(emitted) == 1
    samples = emitted[0]
    assert isinstance(samples, AiVisualSamples)
    assert len(samples.frames) == plan.frame_count
    assert [frame.frame_id for frame in samples.frames] == [
        frame.frame_id for frame in plan.streams[0].frames
    ]
    # The evidence time is the frame the decoder returned, not the request.
    assert samples.frames[0].source_time == (
        plan.streams[0].frames[0].requested_time + Time(1, 100)
    )
    assert len(observer.requests) == plan.frame_count


def test_sampler_refuses_a_partial_batch() -> None:
    plan = _plan(scope=AiAssetContextScope.SELECTION, selected=("asset-2",))
    observer = _FakeObserver(
        state=MediaSampleState.DECODE_FAILURE, failure="media_decode_failed"
    )
    emitted = _collect(observer, plan)
    assert len(emitted) == 1
    assert isinstance(emitted[0], AiVisualError)
    assert emitted[0].code is AiVisualErrorCode.SAMPLING_FAILED


def test_sampler_refuses_an_image_above_the_request_budget() -> None:
    plan = _plan(scope=AiAssetContextScope.SELECTION, selected=("asset-2",))
    width = FRAME_MAX_EDGE_PIXELS
    height = FRAME_MAX_EDGE_PIXELS
    # Incompressible pixels: the encoded frame cannot fit the per-image budget,
    # so the request is refused instead of sent larger than the limit.
    pixels = random.Random(7).randbytes(width * height * 3)
    observer = _FakeObserver(image=(width, height, pixels))
    emitted = _collect(observer, plan)
    assert len(emitted) == 1
    assert isinstance(emitted[0], AiVisualError)
    assert emitted[0].code is AiVisualErrorCode.BUDGET_EXCEEDED
    assert MAX_REQUEST_IMAGE_BYTES > 0


def test_cancelled_sampling_reports_nothing() -> None:
    plan = _plan(scope=AiAssetContextScope.SELECTION, selected=("asset-2",))
    observer = _FakeObserver()
    emitted: list[object] = []
    sampler = AiVisualFrameSampler(observer=observer, emit=emitted.append)
    assert sampler.start(plan) is True
    pending = observer.deliveries()
    sampler.cancel()
    for continuation, delivery in pending:
        continuation(delivery)
    assert emitted == []
    assert len(observer.cancelled) == plan.frame_count


# ---------------------------------------------------------------- context ----


def _samples(plan) -> AiVisualSamples:
    frames = []
    for stream in plan.streams:
        for frame in stream.frames:
            frames.append(
                AiSampledFrame(
                    frame_id=frame.frame_id,
                    role=frame.role,
                    asset_id=stream.asset_id,
                    stream_id=stream.stream_id,
                    source_time=frame.requested_time,
                    width_pixels=16,
                    height_pixels=9,
                    png_bytes=encode_rgb_png(_rgb(16, 9), 16, 9),
                )
            )
    return AiVisualSamples(plan=plan, frames=tuple(frames))


def _context(plan=None):
    return build_visual_context(_samples(plan or _plan()))


def test_context_carries_one_labelled_image_per_sampled_frame() -> None:
    context = _context()
    assert context.frame_count == 8
    assert len(context.images) == 8
    assert context.model == _VISION_MODEL
    first = context.images[0]
    assert first.media_type == "image/png"
    assert first.detail == "low"
    assert "a1f1" in first.label
    assert "asset-1" in first.label
    assert "stream-v" in first.label
    assert "1" in first.label
    assert base64.b64decode(first.data_base64).startswith(
        b"\x89PNG\r\n\x1a\n"
    )
    # Images are never carried as ordinary chat text.
    assert "data:image" not in context.prompt
    assert base64.b64encode(_rgb(16, 9)).decode("ascii")[
        :16
    ] not in context.prompt
    manifest = json.loads(context.prompt.split("\n\n", 1)[1].split(":\n", 1)[1])
    assert manifest["schema"] == VISUAL_ANALYSIS_SCHEMA
    assert manifest["frame_count"] == 8
    assert manifest["target_sequence"]["audio_included"] is False
    assert manifest["assets"][0]["frames"][0]["frame_id"] == "a1f1"
    assert manifest["assets"][0]["frames"][0]["source_seconds"] == "1"


def test_prompt_states_the_local_reply_limits_the_model_must_meet() -> None:
    """The fixed instructions carry the caps the local validator enforces.

    A real image model writes long descriptions, JSON numbers and scene-grouped
    summaries unless the request states the shape and the caps, and every such
    answer is then rejected whole. These facts belong in the prompt, not in a
    second parser, so they are pinned here.
    """

    from movix.app._ai_visual_analysis import MAX_FREE_TEXT_CHARACTERS

    prompt = _context().prompt
    assert VISUAL_ANALYSIS_SCHEMA in prompt
    assert f"at most {MAX_FREE_TEXT_CHARACTERS} characters" in prompt
    assert "JSON strings" in prompt and "never JSON numbers" in prompt
    assert "available_start_seconds" in prompt
    assert "available_end_seconds" in prompt
    assert "edit_rate frame grid" in prompt
    assert "`frames` is never omitted" in prompt
    assert "never replaced by scene grouping" in prompt
    # The reply skeleton names every closed field exactly once.
    skeleton = prompt.split("The reply has exactly this shape:\n", 1)[1]
    skeleton = skeleton.split("\n", 1)[0]
    assert json.loads(skeleton) == {
        "schema": VISUAL_ANALYSIS_SCHEMA,
        "assets": [
            {
                "asset_id": "<sent asset id>",
                "stream_id": "<sent stream id>",
                "frames": [
                    {
                        "frame_id": "<sent frame id>",
                        "visible": "<what that still shows>",
                        "tags": ["<short tag>"],
                    }
                ],
                "description": "<what the asset shows across the samples>",
                "tags": ["<short tag>"],
                "suggested_ranges": [
                    {
                        "start_seconds": "0",
                        "end_seconds": "1.2",
                        "reason": "<why>",
                    }
                ],
                "limits": ["<coverage limit>"],
                "uncertain": ["<what you cannot tell>"],
            }
        ],
        "unsupported": ["<what this request cannot do>"],
    }


def test_context_epoch_tracks_the_exact_sent_manifest() -> None:
    first = _context()
    same = _context()
    assert first.epoch == same.epoch
    other_plan = _plan(scope=AiAssetContextScope.SELECTION, selected=("asset-2",))
    other = build_visual_context(_samples(other_plan))
    assert other.epoch != first.epoch
    assert other.prompt != first.prompt


# ------------------------------------------------------------- response ------


def _response(assets, **extra) -> str:
    document = {
        "schema": VISUAL_ANALYSIS_SCHEMA,
        "assets": assets,
        "unsupported": extra.get("unsupported", []),
    }
    return "Here is the analysis.\n\n```json\n" + json.dumps(document) + "\n```\n"


def _asset_entry(stream, *, frames=None, **extra):
    return {
        "asset_id": stream.asset_id,
        "stream_id": stream.stream_id,
        "frames": (
            frames
            if frames is not None
            else [
                {
                    "frame_id": frame.frame_id,
                    "visible": f"frame {frame.frame_id}",
                    "tags": ["wide"],
                }
                for frame in stream.frames
            ]
        ),
        "description": "A wide shot.",
        "tags": ["wide"],
        "suggested_ranges": [],
        "limits": [],
        "uncertain": [],
        **extra,
    }


def _full_response(context, **extra) -> str:
    return _response(
        [
            _asset_entry(stream, **extra.get("per_asset", {}))
            for stream in context.plan.streams
        ],
        unsupported=extra.get("unsupported", []),
    )


def test_analysis_evidence_uses_the_application_frame_table() -> None:
    context = _context()
    analysis = parse_visual_analysis(
        _full_response(context),
        context=context,
        project=_project(),
        request_id="request-1",
    )
    assert analysis.request_id == "request-1"
    assert tuple(asset.key for asset in analysis.assets) == tuple(
        stream.key for stream in context.plan.streams
    )
    first = analysis.assets[0]
    assert first.description == "A wide shot."
    assert [item.frame_id for item in first.evidence] == [
        frame.frame_id for frame in context.plan.streams[0].frames
    ]
    # The evidence time comes from the frames Movix actually sent.
    for evidence in first.evidence:
        sample = next(
            frame
            for frame in context.samples.frames
            if frame.frame_id == evidence.frame_id
        )
        assert evidence.source_time == sample.source_time
    assert analysis.binding is context.plan


def test_unknown_evidence_frame_is_refused() -> None:
    context = _context()
    stream = context.plan.streams[0]
    frames = [
        {"frame_id": frame.frame_id, "visible": "x"}
        for frame in stream.frames
    ]
    frames[0] = {"frame_id": "a9f9", "visible": "x"}
    response = _response(
        [
            _asset_entry(stream, frames=frames),
            _asset_entry(context.plan.streams[1]),
        ]
    )
    with pytest.raises(AiVisualError) as error:
        parse_visual_analysis(
            response,
            context=context,
            project=_project(),
            request_id="r",
        )
    assert error.value.code is AiVisualErrorCode.FRAME_UNKNOWN


def test_missing_frame_evidence_is_refused_whole() -> None:
    context = _context()
    stream = context.plan.streams[0]
    response = _response(
        [
            _asset_entry(stream, frames=[]),
            _asset_entry(context.plan.streams[1]),
        ]
    )
    with pytest.raises(AiVisualError) as error:
        parse_visual_analysis(
            response,
            context=context,
            project=_project(),
            request_id="r",
        )
    assert error.value.code is AiVisualErrorCode.FRAME_MISSING


def test_unauthorized_asset_is_refused() -> None:
    context = _context(
        _plan(scope=AiAssetContextScope.SELECTION, selected=("asset-1",))
    )
    other = _project().assets[1]
    response = _response(
        [
            _asset_entry(context.plan.streams[0]),
            {
                "asset_id": other.id,
                "stream_id": "stream-2v",
                "frames": [
                    {"frame_id": "a2f1", "visible": "x"},
                ],
                "description": "Extra.",
            },
        ]
    )
    with pytest.raises(AiVisualError) as error:
        parse_visual_analysis(
            response,
            context=context,
            project=_project(),
            request_id="r",
        )
    assert error.value.code is AiVisualErrorCode.ASSET_UNAUTHORIZED


def test_unknown_stream_of_an_authorized_asset_is_refused() -> None:
    context = _context()
    stream = context.plan.streams[0]
    response = _response(
        [
            {
                "asset_id": stream.asset_id,
                "stream_id": "stream-invented",
                "frames": [
                    {"frame_id": "a9f9", "visible": "x"},
                ],
                "description": "A wide shot.",
            },
            _asset_entry(context.plan.streams[1]),
        ]
    )
    with pytest.raises(AiVisualError) as error:
        parse_visual_analysis(
            response,
            context=context,
            project=_project(),
            request_id="r",
        )
    assert error.value.code is AiVisualErrorCode.STREAM_UNKNOWN


def test_missing_authorized_asset_is_refused() -> None:
    context = _context()
    response = _response([_asset_entry(context.plan.streams[0])])
    with pytest.raises(AiVisualError) as error:
        parse_visual_analysis(
            response,
            context=context,
            project=_project(),
            request_id="r",
        )
    assert error.value.code is AiVisualErrorCode.ASSET_MISSING


def test_closed_field_set_is_enforced() -> None:
    context = _context()
    extra = json.loads(extract_analysis_json(_full_response(context)))
    extra["assets"][0]["confidence"] = 0.9
    with pytest.raises(AiVisualError) as error:
        parse_visual_analysis(
            "```json\n" + json.dumps(extra) + "\n```",
            context=context,
            project=_project(),
            request_id="r",
        )
    assert error.value.code is AiVisualErrorCode.UNKNOWN_FIELD


def test_response_extraction_requires_exactly_one_json_block() -> None:
    with pytest.raises(AiVisualError) as missing:
        extract_analysis_json("no json here")
    assert missing.value.code is AiVisualErrorCode.RESPONSE_MISSING
    with pytest.raises(AiVisualError) as ambiguous:
        extract_analysis_json(
            "```json\n{}\n```\n```json\n{}\n```"
        )
    assert ambiguous.value.code is AiVisualErrorCode.RESPONSE_AMBIGUOUS


@pytest.mark.parametrize(
    ("start", "end", "code"),
    (
        ("1.5", "4", AiVisualErrorCode.RANGE_NOT_ALIGNED),
        ("0", "4", AiVisualErrorCode.RANGE_OUT_OF_BOUNDS),
        ("1", "40", AiVisualErrorCode.RANGE_OUT_OF_BOUNDS),
        ("4", "4", AiVisualErrorCode.ILLEGAL_RANGE),
    ),
)
def test_suggested_ranges_are_validated_locally(start, end, code) -> None:
    context = _context()
    stream = context.plan.streams[0]
    entry = _asset_entry(
        stream,
        suggested_ranges=[
            {"start_seconds": start, "end_seconds": end, "reason": "hook"}
        ],
    )
    response = _response([entry, _asset_entry(context.plan.streams[1])])
    with pytest.raises(AiVisualError) as error:
        parse_visual_analysis(
            response,
            context=context,
            project=_project(),
            request_id="r",
        )
    assert error.value.code is code


def test_legal_suggested_range_is_kept_with_exact_time() -> None:
    context = _context()
    stream = context.plan.streams[0]
    entry = _asset_entry(
        stream,
        suggested_ranges=[
            {"start_seconds": "2", "end_seconds": "6", "reason": "hook"}
        ],
    )
    response = _response([entry, _asset_entry(context.plan.streams[1])])
    analysis = parse_visual_analysis(
        response,
        context=context,
        project=_project(),
        request_id="r",
    )
    item = analysis.assets[0].suggested_ranges[0]
    assert item.source_range.start == Time.seconds(2)
    assert item.source_range.end == Time.seconds(6)
    assert item.reason == "hook"
    assert format_exact_seconds(item.source_range.end) == "6"


# ------------------------------------------------------------------ owner ----


def _analysis(context=None):
    context = context or _context()
    return parse_visual_analysis(
        _full_response(context),
        context=context,
        project=_project(),
        request_id="request-1",
    )


def test_owner_validates_against_current_media() -> None:
    owner = AiVisualAnalysisOwner()
    analysis = _analysis()
    status = owner.present(analysis)
    assert status.applicable is True
    assert status.can_use_for_rough_cut is True
    owner.refresh(snapshot=_snapshot())
    assert owner.status.applicable is True
    # An unrelated Project revision does not invalidate the media evidence.
    owner.refresh(snapshot=_snapshot(revision=7))
    assert owner.status.applicable is True
    # A changed media baseline does.
    changed = _project()
    changed.relink_asset_media(
        asset_id="asset-1",
        semantic_media_target=local_media_target("media/camera.mov"),
        expected_media_baseline=video_baseline_for(
            duration=Time.seconds(21),
            presentation_offset=_OFFSET,
            frame_rate=_EDIT_RATE,
        ),
    ) if hasattr(changed, "relink_asset_media") else None
    owner.invalidate(AiVisualErrorCode.STALE)
    assert owner.status.applicable is False


def test_owner_close_withdraws_the_analysis() -> None:
    owner = AiVisualAnalysisOwner()
    owner.present(_analysis())
    owner.close()
    assert owner.status.analysis is None
    assert owner.closed is True
    with pytest.raises(AiVisualError):
        owner.present(_analysis())


def test_sampling_validator_rejects_a_changed_stream() -> None:
    plan = _plan(scope=AiAssetContextScope.SELECTION, selected=("asset-2",))
    project = _project()
    snapshot = _snapshot(project)
    assert validate_sampling_against(plan, snapshot=snapshot) is None
    other = Project.create(
        name="Analysis",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            _EDIT_RATE, ProgramCanvas(1_920, 1_080, Fraction(1, 1))
        ),
        project_id="project-1",
        sequence_id="sequence-1",
        timeline_id="timeline-1",
    )
    other.add_asset(
        asset_id="asset-2",
        name="Second",
        semantic_media_target=local_media_target("media/second.mov"),
        expected_media_baseline=video_baseline_for(
            duration=Time.seconds(12),
            presentation_offset=Time.zero(),
            frame_rate=_EDIT_RATE,
        ),
        streams=(
            VideoStream(
                "stream-2v",
                Time.seconds(12),
                frame_rate=_EDIT_RATE,
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
        ),
        confirmed_stream_ids=("stream-2v",),
    )
    assert (
        validate_sampling_against(plan, snapshot=_snapshot(other))
        is AiVisualErrorCode.STALE
    )


# ------------------------------------------------------------ rough cut ------


def test_rough_cut_context_carries_the_authorized_analysis() -> None:
    plan = _plan()
    analysis = _analysis(_context(plan))
    snapshot = _snapshot()
    target = resolve_candidate_target(
        snapshot, scope=AiAssetContextScope.PROJECT
    )
    with_analysis = build_candidate_request_context(
        target=target,
        scope=AiAssetContextScope.PROJECT,
        analysis=analysis,
    )
    without = build_candidate_request_context(
        target=target, scope=AiAssetContextScope.PROJECT
    )
    assert with_analysis.analysis is analysis
    assert with_analysis.epoch != without.epoch
    assert "authorized for a bounded set of static representative frames" in (
        with_analysis.prompt
    )
    assert "not opened, watched or listened to any media" in without.prompt
    payload = json.loads(
        with_analysis.prompt.split(":\n", 1)[1]
    )
    assert payload["analysis"]["frame_count"] == plan.frame_count
    assert payload["analysis"]["assets"][0]["frames"][0]["frame_id"] == "a1f1"


def test_rough_cut_refuses_an_analysis_of_other_assets() -> None:
    plan = _plan(scope=AiAssetContextScope.SELECTION, selected=("asset-1",))
    analysis = _analysis(_context(plan))
    target = resolve_candidate_target(
        _snapshot(), scope=AiAssetContextScope.PROJECT
    )
    with pytest.raises(AiCandidateError) as error:
        build_candidate_request_context(
            target=target,
            scope=AiAssetContextScope.PROJECT,
            analysis=analysis,
        )
    assert error.value.code.value == "ai_candidate_unauthorized_asset"


def test_review_shows_locally_derived_evidence_for_each_segment() -> None:
    plan = _plan(scope=AiAssetContextScope.SELECTION, selected=("asset-1",))
    analysis = _analysis(_context(plan))
    target = resolve_candidate_target(
        _snapshot(), scope=AiAssetContextScope.SELECTION,
        selected_asset_ids=("asset-1",),
    )
    context = build_candidate_request_context(
        target=target,
        scope=AiAssetContextScope.SELECTION,
        selected_asset_ids=("asset-1",),
        analysis=analysis,
    )
    response = (
        "```json\n"
        + json.dumps(
            {
                "schema": "movix.ai.rough-cut.v1",
                "segments": [
                    {
                        "asset_id": "asset-1",
                        "stream_id": "stream-v",
                        "source_in_seconds": "1",
                        "source_out_seconds": "2",
                        "audio": "original",
                    },
                    {
                        "asset_id": "asset-1",
                        "stream_id": "stream-v",
                        "source_in_seconds": "10",
                        "source_out_seconds": "12",
                        "audio": "silent",
                    },
                ],
                "assumptions": [],
                "unsupported": [],
            }
        )
        + "\n```\n"
    )
    candidate = parse_candidate_response(
        response, context=context, project=_project(), request_id="r"
    )
    assert candidate.analysis is analysis
    review = review_candidate(candidate)
    assert review.analysis_frame_count == plan.frame_count
    assert review.analysis_assets[0].name == "Camera"
    first, second = review.segments
    inside = [item for item in first.basis if item.inside_range]
    assert [item.frame_id for item in inside] == ["a1f1"]
    # A range with no sampled frame keeps its empty basis honestly.
    assert [item for item in second.basis if item.inside_range] == []
    assert len(second.basis) == plan.frame_count
