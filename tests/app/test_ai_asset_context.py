"""The private read-only Asset context of one Assistant request.

The context is built only from already-committed Core facts: no media probe,
decode, thumbnail, transcription or index is started, and the Project is never
mutated. These tests pin the payload's honest-null rules, its refusal matrix and
its content identity (the epoch that keeps provider history from carrying an
earlier authorization into a new one).
"""

from __future__ import annotations

import hashlib
import json

import pytest

from movix.app._ai_asset_context import (
    AiAssetContextError,
    AiAssetContextErrorCode,
    AiAssetContextField,
    AiAssetContextScope,
    MAX_CONTEXT_ASSETS,
    MAX_CONTEXT_CHARACTERS,
    build_asset_context_snapshot,
)
from movix.core import (
    AssetUserMetadata,
    AudioStream,
    ContainerStreamBinding,
    FrameRate,
    MediaValidationRecord,
    StreamKind,
    Time,
    VideoFrameRateMode,
    VideoStream,
    create_project_semantic_snapshot,
)

from tests.core.support import local_media_target, make_empty_project
from tests.preflight.expected_media_support import expected_media_baseline


_PATH = "E:/Users/private/media/clip.mov"
_SENT_MARKER = (
    "AUTHORIZED ASSET CONTEXT (JSON, movix.ai.asset-context.v1):\n"
)


def _project(assets: int = 1):
    project = make_empty_project(name="AI context", project_id="project-1")
    for index in range(assets):
        project.add_asset(
            asset_id=f"asset-{index:02d}",
            name=f"Raw {index:02d}.mov",
            semantic_media_target=local_media_target(
                _PATH.replace("clip", f"raw-{index:02d}")
            ),
            expected_media_baseline=expected_media_baseline(),
            streams=(
                VideoStream(
                    id=f"asset-{index:02d}-video",
                    duration=Time.seconds("12.48"),
                    frame_rate=FrameRate(25),
                    binding=ContainerStreamBinding(
                        0, StreamKind.VIDEO, 11
                    ),
                ),
                AudioStream(
                    id=f"asset-{index:02d}-audio",
                    duration=Time.seconds("12.48"),
                    sample_rate=48_000,
                    binding=ContainerStreamBinding(
                        1, StreamKind.AUDIO, 12
                    ),
                ),
            ),
            user_metadata=AssetUserMetadata(
                display_name=f"Sunset {index:02d}",
                notes="handheld, needs confirmation",
                tags=("beach",),
            ),
        )
    return project


def _sent_json_text(prompt: str) -> str:
    assert _SENT_MARKER in prompt
    return prompt.split(_SENT_MARKER, 1)[1]


def _payload(snapshot) -> dict:
    return json.loads(_sent_json_text(snapshot.prompt))


def _bulk_project(*, assets: int, notes: int = 0):
    """A project of ordinary dual-stream Assets, optionally with long notes."""

    project = make_empty_project(name="Bulk", project_id="project-bulk")
    baseline = expected_media_baseline()
    for index in range(assets):
        project.add_asset(
            asset_id=f"asset-{index:02d}",
            name=f"Raw {index:02d}.mov",
            semantic_media_target=local_media_target(
                _PATH.replace("clip", f"raw-{index:02d}")
            ),
            expected_media_baseline=baseline,
            streams=(
                VideoStream(
                    id=f"asset-{index:02d}-video",
                    duration=Time.seconds("12.48"),
                    frame_rate=FrameRate(25),
                    binding=ContainerStreamBinding(
                        0, StreamKind.VIDEO, 11
                    ),
                ),
                AudioStream(
                    id=f"asset-{index:02d}-audio",
                    duration=Time.seconds("12.48"),
                    sample_rate=48_000,
                    binding=ContainerStreamBinding(
                        1, StreamKind.AUDIO, 12
                    ),
                ),
            ),
            user_metadata=(
                None
                if notes == 0
                else AssetUserMetadata(notes="n" * notes)
            ),
        )
    return project


def _compact_size(sent_json: str) -> int:
    """The size of a compact copy; never the size the budget must use."""

    return len(
        json.dumps(
            json.loads(sent_json),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
    )


def test_selection_scope_sends_only_the_authorized_asset_and_fields() -> None:
    project = _project(assets=2)
    before = create_project_semantic_snapshot(project)

    snapshot = build_asset_context_snapshot(
        AiAssetContextScope.SELECTION,
        project=project,
        selected_asset_ids=("asset-01",),
    )

    assert snapshot is not None
    assert snapshot.asset_count == 1
    assert snapshot.scope is AiAssetContextScope.SELECTION
    assert snapshot.fields == tuple(AiAssetContextField)
    payload = _payload(snapshot)
    assert payload["schema"] == "movix.ai.asset-context.v1"
    assert payload["scope"] == "selection"
    assert payload["read_only"] is True
    assert payload["asset_count"] == 1
    asset = payload["assets"][0]
    assert asset["asset_id"] == "asset-01"
    assert asset["name"] == "Sunset 01"
    assert asset["media_type"] == "video"
    assert asset["duration_seconds"] == "12.48"
    assert asset["duration_status"] == "known"
    assert asset["validation"] == "full_scan_ready"
    assert asset["tags"] == ["beach"]
    assert asset["notes"] == "handheld, needs confirmation"
    video, audio = asset["streams"]
    assert video["kind"] == "video"
    assert video["frame_rate"] == "25/1"
    assert video["frame_rate_mode"] == "constant"
    assert (video["width_pixels"], video["height_pixels"]) == (1_920, 1_080)
    assert audio["kind"] == "audio"
    assert audio["sample_rate_hz"] == 48_000
    assert audio["frame_rate"] is None

    # The Project is the same value before and after: building the context is a
    # pure read and does not touch history, dirty or revision.
    assert create_project_semantic_snapshot(project) == before


def test_payload_never_contains_local_paths_or_media_identity() -> None:
    project = _project(assets=1)
    snapshot = build_asset_context_snapshot(
        AiAssetContextScope.PROJECT,
        project=project,
    )

    assert snapshot is not None
    for forbidden in (
        "E:/",
        "Users",
        "private",
        ".mov",
        "inode",
        "lightweight_file_stream",
    ):
        assert forbidden not in snapshot.prompt


def test_unknown_facts_stay_null_instead_of_defaults() -> None:
    project = make_empty_project(name="Unknown", project_id="project-unknown")
    project.add_asset(
        asset_id="asset-unknown",
        name="unprobed",
        semantic_media_target=local_media_target(_PATH),
        streams=(
            VideoStream(
                id="asset-unknown-video",
                frame_rate_mode=VideoFrameRateMode.UNKNOWN,
            ),
        ),
        validation=MediaValidationRecord.pending(FrameRate(30_000, 1001)),
    )

    snapshot = build_asset_context_snapshot(
        AiAssetContextScope.PROJECT,
        project=project,
    )

    assert snapshot is not None
    asset = _payload(snapshot)["assets"][0]
    assert asset["duration_seconds"] is None
    assert asset["duration_status"] == "unknown"
    assert asset["validation"] == "full_scan_pending"
    assert asset["declared_frame_rate_unverified"] == "30000/1001"
    stream = asset["streams"][0]
    assert stream["duration_seconds"] is None
    assert stream["frame_rate"] is None
    assert stream["frame_rate_mode"] == "unknown"
    assert stream["width_pixels"] is None
    assert stream["height_pixels"] is None


def test_project_scope_uses_project_order() -> None:
    project = _project(assets=3)
    snapshot = build_asset_context_snapshot(
        AiAssetContextScope.PROJECT,
        project=project,
    )

    assert snapshot is not None
    payload = _payload(snapshot)
    assert [asset["asset_id"] for asset in payload["assets"]] == [
        "asset-00",
        "asset-01",
        "asset-02",
    ]


def test_selection_order_is_the_authorization_order() -> None:
    project = _project(assets=3)
    snapshot = build_asset_context_snapshot(
        AiAssetContextScope.SELECTION,
        project=project,
        selected_asset_ids=("asset-02", "asset-00"),
    )

    assert snapshot is not None
    assert [asset.asset_id for asset in snapshot.assets] == [
        "asset-02",
        "asset-00",
    ]


def test_unknown_selected_id_is_not_swapped_for_another_asset() -> None:
    project = _project(assets=1)

    with pytest.raises(AiAssetContextError) as refused:
        build_asset_context_snapshot(
            AiAssetContextScope.SELECTION,
            project=project,
            selected_asset_ids=("asset-missing",),
        )
    assert refused.value.code is AiAssetContextErrorCode.SELECTION_EMPTY
    assert refused.value.asset_count == 0


def test_empty_selection_and_empty_project_are_typed_refusals() -> None:
    project = _project(assets=1)
    with pytest.raises(AiAssetContextError) as selection:
        build_asset_context_snapshot(
            AiAssetContextScope.SELECTION,
            project=project,
        )
    assert selection.value.code is AiAssetContextErrorCode.SELECTION_EMPTY

    empty = make_empty_project(name="Empty", project_id="project-empty")
    with pytest.raises(AiAssetContextError) as whole:
        build_asset_context_snapshot(
            AiAssetContextScope.PROJECT,
            project=empty,
        )
    assert whole.value.code is AiAssetContextErrorCode.PROJECT_EMPTY


def test_no_assets_scope_returns_no_context() -> None:
    project = _project(assets=1)
    assert (
        build_asset_context_snapshot(
            AiAssetContextScope.NONE,
            project=project,
        )
        is None
    )


def test_asset_count_budget_is_refused_not_truncated() -> None:
    project = _project(assets=MAX_CONTEXT_ASSETS + 1)
    with pytest.raises(AiAssetContextError) as refused:
        build_asset_context_snapshot(
            AiAssetContextScope.PROJECT,
            project=project,
        )
    assert refused.value.code is AiAssetContextErrorCode.BUDGET_EXCEEDED
    assert refused.value.asset_count == MAX_CONTEXT_ASSETS + 1
    assert refused.value.limit == MAX_CONTEXT_ASSETS
    assert refused.value.size == 0


def test_accepted_context_counts_the_exact_sent_json() -> None:
    project = _bulk_project(assets=30)
    snapshot = build_asset_context_snapshot(
        AiAssetContextScope.PROJECT,
        project=project,
    )

    assert snapshot is not None
    sent = _sent_json_text(snapshot.prompt)
    # The budget unit is exactly the text placed in the system turn: the
    # indented, sorted representation, not a compact variant.
    assert sent == json.dumps(
        json.loads(sent),
        ensure_ascii=False,
        indent=2,
        sort_keys=True,
    )
    assert len(sent) <= MAX_CONTEXT_CHARACTERS
    assert len(sent) > _compact_size(sent)
    # The epoch is the content identity of the sent representation.
    assert snapshot.epoch == hashlib.sha256(
        f"{snapshot.scope.value}\n{sent}".encode("utf-8")
    ).hexdigest()


def test_forty_ordinary_assets_are_refused_by_the_sent_size() -> None:
    project = _bulk_project(assets=40)

    with pytest.raises(AiAssetContextError) as refused:
        build_asset_context_snapshot(
            AiAssetContextScope.PROJECT,
            project=project,
        )

    assert refused.value.code is AiAssetContextErrorCode.BUDGET_EXCEEDED
    assert refused.value.asset_count == 40
    assert refused.value.limit == MAX_CONTEXT_CHARACTERS
    assert refused.value.size > MAX_CONTEXT_CHARACTERS


def test_compact_copy_can_never_mask_an_oversized_sent_context(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import movix.app._ai_asset_context as context_module

    monkeypatch.setattr(
        context_module, "MAX_CONTEXT_CHARACTERS", 1_000_000
    )
    baseline = _bulk_project(assets=40)
    snapshot = build_asset_context_snapshot(
        AiAssetContextScope.PROJECT,
        project=baseline,
    )
    assert snapshot is not None
    baseline_sent = _sent_json_text(snapshot.prompt)
    # One note character is one note character per Asset in both the compact
    # and the indented form, so the required length is exact.
    notes = max(
        0,
        (MAX_CONTEXT_CHARACTERS - _compact_size(baseline_sent) - 200) // 40,
    )
    project = _bulk_project(assets=40, notes=notes)
    snapshot = build_asset_context_snapshot(
        AiAssetContextScope.PROJECT,
        project=project,
    )
    assert snapshot is not None
    sent = _sent_json_text(snapshot.prompt)
    assert _compact_size(sent) < MAX_CONTEXT_CHARACTERS <= len(sent)

    monkeypatch.undo()
    with pytest.raises(AiAssetContextError) as refused:
        build_asset_context_snapshot(
            AiAssetContextScope.PROJECT,
            project=project,
        )
    assert refused.value.code is AiAssetContextErrorCode.BUDGET_EXCEEDED
    assert refused.value.limit == MAX_CONTEXT_CHARACTERS
    assert refused.value.asset_count == 40
    # The reported size is the exact text that would have been sent.
    assert refused.value.size == len(sent)
    # Rejection truncates nothing: every note is still the full original text.
    assert all(
        asset.user_metadata.notes == "n" * notes
        for asset in project.assets
    )


def test_long_notes_are_refused_without_truncating_the_source() -> None:
    notes = 3_000
    project = _bulk_project(assets=20, notes=notes)

    with pytest.raises(AiAssetContextError) as refused:
        build_asset_context_snapshot(
            AiAssetContextScope.PROJECT,
            project=project,
        )

    assert refused.value.code is AiAssetContextErrorCode.BUDGET_EXCEEDED
    assert refused.value.asset_count == 20
    assert refused.value.size > MAX_CONTEXT_CHARACTERS
    assert all(
        asset.user_metadata.notes == "n" * notes
        for asset in project.assets
    )


def test_accepted_payload_keeps_notes_and_tags_verbatim() -> None:
    project = _bulk_project(assets=2, notes=500)
    snapshot = build_asset_context_snapshot(
        AiAssetContextScope.PROJECT,
        project=project,
    )

    assert snapshot is not None
    assets = _payload(snapshot)["assets"]
    assert [asset["notes"] for asset in assets] == ["n" * 500] * 2


def test_epoch_is_content_identity_of_the_authorized_scope() -> None:
    project = _project(assets=2)
    first = build_asset_context_snapshot(
        AiAssetContextScope.SELECTION,
        project=project,
        selected_asset_ids=("asset-00",),
    )
    same = build_asset_context_snapshot(
        AiAssetContextScope.SELECTION,
        project=project,
        selected_asset_ids=("asset-00",),
    )
    wider = build_asset_context_snapshot(
        AiAssetContextScope.SELECTION,
        project=project,
        selected_asset_ids=("asset-00", "asset-01"),
    )
    whole = build_asset_context_snapshot(
        AiAssetContextScope.PROJECT,
        project=project,
    )

    assert first is not None and same is not None
    assert wider is not None and whole is not None
    assert first.epoch == same.epoch
    assert first.prompt == same.prompt
    assert first.epoch != wider.epoch
    assert first.epoch != whole.epoch

    # A user metadata edit changes the authorized content, so it changes the
    # epoch instead of silently reusing the previous authorization's history.
    edited = project.set_asset_user_metadata(
        "asset-00",
        AssetUserMetadata(display_name="Renamed"),
    )
    renamed = build_asset_context_snapshot(
        AiAssetContextScope.SELECTION,
        project=project,
        selected_asset_ids=(edited.id,),
    )
    assert renamed is not None
    assert renamed.epoch != first.epoch


def test_snapshot_reports_exact_decimal_and_fraction_durations() -> None:
    project = make_empty_project(name="Exact", project_id="project-exact")
    project.add_asset(
        asset_id="asset-exact",
        name="exact",
        semantic_media_target=local_media_target(_PATH),
        streams=(
            VideoStream(
                id="asset-exact-video",
                duration=Time(1, 3),
                frame_rate=FrameRate(30_000, 1001),
            ),
        ),
    )
    snapshot = build_asset_context_snapshot(
        AiAssetContextScope.PROJECT,
        project=project,
    )

    assert snapshot is not None
    asset = _payload(snapshot)["assets"][0]
    assert asset["duration_seconds"] == "1/3"
    assert asset["streams"][0]["frame_rate"] == "30000/1001"


def test_differing_stream_durations_are_not_collapsed() -> None:
    project = make_empty_project(name="Differ", project_id="project-differ")
    project.add_asset(
        asset_id="asset-differ",
        name="differ",
        semantic_media_target=local_media_target(_PATH),
        streams=(
            VideoStream(
                id="asset-differ-video",
                duration=Time(3, 2),
                frame_rate=FrameRate(25),
            ),
            AudioStream(
                id="asset-differ-audio",
                duration=Time.seconds(2),
                sample_rate=44_100,
            ),
        ),
    )
    snapshot = build_asset_context_snapshot(
        AiAssetContextScope.PROJECT,
        project=project,
    )

    assert snapshot is not None
    asset = _payload(snapshot)["assets"][0]
    assert asset["duration_seconds"] is None
    assert asset["duration_status"] == "differs"
    assert asset["media_type"] == "video"
