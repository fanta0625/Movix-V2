from __future__ import annotations

import pytest

from movix.app import media_observation_planning as planning
from movix.core import (
    CaptionCue,
    ContainerStreamBinding,
    FrameRate,
    MediaValidationRecord,
    MediaValidationState,
    StreamKind,
    Time,
    TimeRange,
    TrackKind,
    VideoStream,
)
from movix.media import (
    AssetUnresolvedMedia,
    MediaObservationFailure,
    MediaObservationFailureReason,
    MediaObservationOutcome,
    MediaObservationReason,
)
from tests.core.support import (
    insert_caption_track,
    insert_media_clip,
    local_media_target,
    make_empty_project,
)


def _timeline_project(
    *,
    binding: ContainerStreamBinding | None = None,
    asset_a_streams: tuple[
        tuple[str, ContainerStreamBinding | None], ...
    ] | None = None,
    validation: MediaValidationRecord | None = None,
    expected_baseline: object | None = None,
):
    project = make_empty_project(
        name="Timeline resource planning",
        project_id="timeline-resource-project",
        edit_rate=FrameRate(25, 1),
    )
    provisional = (
        validation is not None
        and validation.state is MediaValidationState.FULL_SCAN_PENDING
    )
    for asset_id in ("asset-a", "asset-b"):
        stream_specs = (
            asset_a_streams
            if asset_id == "asset-a" and asset_a_streams is not None
            else ((f"stream-{asset_id}", binding),)
        )
        project.add_asset(
            asset_id=asset_id,
            name=asset_id,
            semantic_media_target=local_media_target(
                f"media/{asset_id}.mov"
            ),
            streams=tuple(
                VideoStream(
                    id=stream_id,
                    duration=Time.seconds(10),
                    frame_rate=None if provisional else FrameRate(25, 1),
                    binding=stream_binding,
                )
                for stream_id, stream_binding in stream_specs
            ),
            expected_media_baseline=expected_baseline,
            validation=validation,
        )
    editor = project.edit_timeline(project.timeline.id)
    video = editor.add_track(track_id="track-v1", name="V1", kind=TrackKind.MEDIA)
    insert_caption_track(
        editor,
        track_id="track-s1",
        name="S1",
        cues=(
            CaptionCue(
                "caption-1",
                "caption",
                TimeRange(Time.zero(), Time.seconds(1)),
            ),
        ),
    )
    insert_media_clip(editor, editor.project,
        track_id=video.id,
        clip_id="clip-b",
        asset_id="asset-b",
        stream_id="stream-asset-b",
        at=Time.zero(),
        source_range=TimeRange(Time.zero(), Time.seconds(1)),
    )
    insert_media_clip(editor, editor.project,
        track_id=video.id,
        clip_id="clip-a-1",
        asset_id="asset-a",
        stream_id=(
            asset_a_streams[0][0]
            if asset_a_streams is not None
            else "stream-asset-a"
        ),
        at=Time.seconds(1),
        source_range=TimeRange(Time.zero(), Time.seconds(1)),
    )
    insert_media_clip(editor, editor.project,
        track_id=video.id,
        clip_id="clip-a-2",
        asset_id="asset-a",
        stream_id=(
            asset_a_streams[1][0]
            if asset_a_streams is not None and len(asset_a_streams) > 1
            else (
                asset_a_streams[0][0]
                if asset_a_streams is not None
                else "stream-asset-a"
            )
        ),
        at=Time.seconds(2),
        source_range=TimeRange(Time.zero(), Time.seconds(1)),
    )
    return project


def test_timeline_scope_covers_sequence_media_clips_and_dedupes_assets(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = _timeline_project()
    monkeypatch.setattr(
        planning,
        "evaluate_full_program",
        lambda *_args, **_kwargs: pytest.fail("Timeline must not evaluate Program"),
    )

    plan = planning._build_timeline_media_observation_plan(
        project,
        session_id="session-1",
        project_revision=7,
        tab_id="tab-1",
        runtime_id="runtime-1",
        runtime_generation=2,
        source_context_id="source-1",
        source_context_revision=3,
    )

    assert plan.sequence_id == project.sequence.id
    assert plan.timeline_id == project.timeline.id
    assert plan.asset_ids == ("asset-a", "asset-b")
    assert tuple(request.asset_id for request in plan.request.requests) == (
        "asset-a",
        "asset-b",
    )
    assert plan.clip_asset_ids == (
        ("clip-a-1", "asset-a"),
        ("clip-a-2", "asset-a"),
        ("clip-b", "asset-b"),
    )
    assert tuple(
        (
            binding.clip_id,
            binding.asset_id,
            binding.stream_id,
            binding.binding,
        )
        for binding in plan.clip_bindings
    ) == (
        ("clip-a-1", "asset-a", "stream-asset-a", None),
        ("clip-a-2", "asset-a", "stream-asset-a", None),
        ("clip-b", "asset-b", "stream-asset-b", None),
    )
    assert all(
        request.scope == plan.scope for request in plan.request.requests
    )


def test_timeline_leaf_classification_uses_typed_source_failures_only() -> None:
    unsupported = AssetUnresolvedMedia(
        "asset-a",
        None,
        MediaObservationOutcome.UNKNOWN,
        MediaObservationReason.UNSUPPORTED_LOCATOR,
    )
    failed = AssetUnresolvedMedia(
        "asset-a",
        None,
        MediaObservationOutcome.FAILED,
        MediaObservationReason.MEDIA_PROBE_FAILED,
    )
    worker_failure = MediaObservationFailure(
        MediaObservationFailureReason.WORKER_FAILED,
        "private worker detail must not reach leaf",
    )

    assert planning._classify_timeline_media_observation(
        expected_asset_id="asset-a",
        observation=unsupported,
    ).token == "unsupported"
    assert planning._classify_timeline_media_observation(
        expected_asset_id="asset-a",
        observation=failed,
    ).token == "observation_failed"
    assert planning._classify_timeline_media_observation(
        expected_asset_id="asset-a",
        observation=None,
        failure=worker_failure,
    ).token == "observation_failed"


def test_timeline_plan_expands_same_asset_clips_by_stream_binding() -> None:
    project = _timeline_project(
        asset_a_streams=(
            (
                "stream-asset-a-0",
                ContainerStreamBinding(0, StreamKind.VIDEO, 11),
            ),
            (
                "stream-asset-a-1",
                ContainerStreamBinding(1, StreamKind.VIDEO, 12),
            ),
        ),
    )

    plan = planning._build_timeline_media_observation_plan(
        project,
        session_id="session-1",
        project_revision=7,
        tab_id="tab-1",
        runtime_id="runtime-1",
        runtime_generation=2,
        source_context_id="source-1",
        source_context_revision=3,
    )

    assert plan.asset_ids == ("asset-a", "asset-b")
    assert tuple(
        (
            binding.clip_id,
            binding.asset_id,
            binding.stream_id,
            binding.binding,
        )
        for binding in plan.clip_bindings
    ) == (
        (
            "clip-a-1",
            "asset-a",
            "stream-asset-a-0",
            ContainerStreamBinding(0, StreamKind.VIDEO, 11),
        ),
        (
            "clip-a-2",
            "asset-a",
            "stream-asset-a-1",
            ContainerStreamBinding(1, StreamKind.VIDEO, 12),
        ),
        ("clip-b", "asset-b", "stream-asset-b", None),
    )


def test_timeline_binding_classification_is_derived_from_accepted_observation() -> None:
    from movix.media import (
        AssetObservedMedia,
        MediaLocationObservation,
        MediaUriKind,
    )
    from tests.preflight.expected_media_support import expected_media_baseline

    observed = AssetObservedMedia(
        "asset-a",
        MediaLocationObservation(
            "/project/media/asset-a.mov",
            MediaUriKind.ABSOLUTE_LOCAL,
            "asset-a-location",
        ),
        expected_media_baseline(),
    )
    baseline = expected_media_baseline()

    assert planning._classify_timeline_media_against_asset(
        asset_baseline=baseline,
        observation=observed,
        expected_asset_id="asset-a",
        expected_binding=None,
    ).token == "unbound"
    assert planning._classify_timeline_media_against_asset(
        asset_baseline=baseline,
        observation=observed,
        expected_asset_id="asset-a",
        expected_binding=ContainerStreamBinding(0, StreamKind.VIDEO, 11),
    ).token == "match"
    assert planning._classify_timeline_media_against_asset(
        asset_baseline=baseline,
        observation=observed,
        expected_asset_id="asset-a",
        expected_binding=ContainerStreamBinding(1, StreamKind.VIDEO, 12),
    ).token == "binding_mismatch"


def test_timeline_binding_classification_reports_changed_revision() -> None:
    from dataclasses import replace

    from movix.media import (
        AssetObservedMedia,
        MediaLocationObservation,
        MediaUriKind,
    )
    from tests.preflight.expected_media_support import expected_media_baseline

    baseline = expected_media_baseline()
    location = MediaLocationObservation(
        "/project/media/asset-a.mov",
        MediaUriKind.ABSOLUTE_LOCAL,
        "asset-a-location",
    )
    binding = ContainerStreamBinding(0, StreamKind.VIDEO, 11)
    matching = AssetObservedMedia("asset-a", location, baseline)
    changed = AssetObservedMedia(
        "asset-a",
        location,
        replace(baseline, size_bytes=baseline.size_bytes + 1),
    )

    assert planning._classify_timeline_media_against_asset(
        asset_baseline=baseline,
        observation=matching,
        expected_asset_id="asset-a",
        expected_binding=binding,
    ).token == "match"
    changed_classification = planning._classify_timeline_media_against_asset(
        asset_baseline=baseline,
        observation=changed,
        expected_asset_id="asset-a",
        expected_binding=binding,
    )
    assert changed_classification.token == "changed"
    assert changed_classification.status_text == "Media changed"


@pytest.mark.parametrize(
    "validation",
    (
        MediaValidationRecord.ready(),
        MediaValidationRecord.pending(FrameRate(25, 1)),
    ),
    ids=("verified", "provisional"),
)
def test_timeline_request_never_asks_for_a_whole_file_cadence_scan(
    validation: MediaValidationRecord,
) -> None:
    """The Timeline card samples real source time, not whole-file cadence.

    A verified Asset keeps the cadence proof of its persisted validation record;
    re-decoding it end to end just to draw its card left every Clip on
    ``V pending`` for the length of a full scan.
    """

    from movix.media import CadenceProbeMode

    project = _timeline_project(validation=validation)
    plan = planning._build_timeline_media_observation_plan(
        project,
        session_id="session-1",
        project_revision=7,
        tab_id="tab-1",
        runtime_id="runtime-1",
        runtime_generation=2,
        source_context_id="source-1",
        source_context_revision=3,
    )

    assert plan.request.requests
    assert {
        request.cadence_probe_mode for request in plan.request.requests
    } == {CadenceProbeMode.NONE}


def test_timeline_verified_asset_projects_match_from_the_container_index() -> None:
    """The persisted record carries cadence; the index re-proves the rest."""

    from tests.preflight.expected_media_support import (
        container_index_observation,
        expected_media_baseline,
    )

    baseline = expected_media_baseline()
    classification = planning._classify_timeline_media_against_asset(
        asset_baseline=baseline,
        observation=container_index_observation(
            _observed_for_baseline(baseline)
        ),
        expected_asset_id="asset-a",
        expected_binding=ContainerStreamBinding(0, StreamKind.VIDEO, 11),
        asset_validation=MediaValidationState.FULL_SCAN_READY,
    )

    assert classification.token == "match"
    assert classification.status_text == "Media verified"


def test_timeline_provisional_asset_projects_unverified_from_the_index() -> None:
    """A quick index never claims verified media for a provisional Asset."""

    from tests.preflight.expected_media_support import (
        container_index_observation,
        expected_media_baseline,
    )

    baseline = expected_media_baseline()
    classification = planning._classify_timeline_media_against_asset(
        asset_baseline=baseline,
        observation=container_index_observation(
            _observed_for_baseline(baseline)
        ),
        expected_asset_id="asset-a",
        expected_binding=ContainerStreamBinding(0, StreamKind.VIDEO, 11),
        asset_validation=MediaValidationState.FULL_SCAN_PENDING,
    )

    assert classification.token == "unverified"
    assert classification.status_text == "Media verifying"


def _observed_for_baseline(baseline):
    from movix.media import (
        AssetObservedMedia,
        MediaLocationObservation,
        MediaUriKind,
    )

    return AssetObservedMedia(
        "asset-a",
        MediaLocationObservation(
            "/project/media/asset-a.mov",
            MediaUriKind.ABSOLUTE_LOCAL,
            "asset-a-location",
        ),
        baseline,
    )
