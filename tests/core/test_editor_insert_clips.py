"""insert_clips invalid-argument contract tests (typed CoreError, zero mutation)."""

from __future__ import annotations

import pytest

from movix.core import CoreError, ErrorCode, Time, TimeRange, create_project_semantic_snapshot
from tests.core.support import make_scenario


def _insert_kwargs() -> dict[str, object]:
    return {
        "at": Time.zero(),
        "asset_id": "asset-1",
        "source_range": TimeRange(Time.zero(), Time.seconds(2)),
    }


@pytest.mark.parametrize(
    "component_kwargs",
    (
        {},
        {"video_track_id": "track-v1"},
        {"video_stream_id": "video-0"},
        {"audio_track_id": "track-a1"},
        {"audio_stream_id": "audio-0"},
    ),
)
def test_insert_rejects_invalid_component_combinations(
    component_kwargs: dict[str, object],
) -> None:
    scenario = make_scenario()
    before = create_project_semantic_snapshot(scenario.project)

    with pytest.raises(CoreError) as raised:
        scenario.editor.insert_clips(
            **_insert_kwargs(),  # type: ignore[arg-type]
            **component_kwargs,  # type: ignore[arg-type]
        )

    assert raised.value.code is ErrorCode.INVALID_OPERATION
    assert raised.value.message
    assert create_project_semantic_snapshot(scenario.project) == before


def test_insert_rejects_shift_of_non_participating_track() -> None:
    scenario = make_scenario()
    editor = scenario.editor
    editor.set_track_sync_lock(scenario.subtitle_track.id, sync_locked=False)
    before = create_project_semantic_snapshot(scenario.project)

    with pytest.raises(CoreError) as raised:
        editor.insert_clips(
            **_insert_kwargs(),  # type: ignore[arg-type]
            video_track_id=scenario.video_track.id,
            video_stream_id="video-0",
            shift_track_ids=(scenario.subtitle_track.id,),
        )

    assert raised.value.code is ErrorCode.INVALID_OPERATION
    assert raised.value.message
    assert raised.value.entity_id == scenario.subtitle_track.id
    assert create_project_semantic_snapshot(scenario.project) == before
