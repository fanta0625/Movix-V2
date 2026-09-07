from __future__ import annotations

from dataclasses import replace

from tests.core.support import local_media_target

from movix.core import create_project_semantic_snapshot

import pytest

from movix.core import (
    AudioStream,
    CoreError,
    ErrorCode,
    Project,
    StreamKind,
    Time,
    VideoStream,
)
from movix.media import MediaError, import_probed_asset

from tests.core.support import make_empty_project

from .support import make_probe


def make_project() -> Project:
    return make_empty_project(name="Media import", project_id="project-1")


def test_import_preserves_global_order_and_binds_every_real_stream() -> None:
    project = make_project()

    asset = import_probed_asset(
        project,
        make_probe(),
        asset_id="asset-1",
        name="Camera",
        semantic_media_target=local_media_target("media/camera.mp4"),
    )

    assert project.assets == (asset,)
    assert [stream.id for stream in asset.streams] == [
        "video-stream-0",
        "audio-stream-2",
    ]
    assert [stream.kind for stream in asset.streams] == [
        StreamKind.VIDEO,
        StreamKind.AUDIO,
    ]
    assert [stream.binding.container_stream_index for stream in asset.streams] == [  # type: ignore[union-attr]
        0,
        2,
    ]
    assert [stream.binding.format_stream_id for stream in asset.streams] == [  # type: ignore[union-attr]
        11,
        None,
    ]
    assert all(stream.binding is not None for stream in asset.streams)


def test_import_accepts_partial_explicit_ids_without_parsing_them_as_bindings() -> None:
    project = make_project()

    asset = import_probed_asset(
        project,
        make_probe(),
        asset_id="asset-1",
        name="Camera",
        semantic_media_target=local_media_target("media/camera.mp4"),
        stream_ids={2: "original-audio"},
    )

    assert [stream.id for stream in asset.streams] == [
        "video-stream-0",
        "original-audio",
    ]
    assert asset.streams[1].binding.container_stream_index == 2  # type: ignore[union-attr]


def test_import_keeps_exact_audio_time_without_sample_grid_quantization() -> None:
    project = make_project()

    asset = import_probed_asset(
        project,
        make_probe(),
        asset_id="asset-1",
        name="Camera",
        semantic_media_target=local_media_target("media/camera.mp4"),
    )
    audio = asset.streams[1]

    assert isinstance(audio, AudioStream)
    assert audio.sample_rate == 48_000
    assert audio.presentation_offset == Time(1_001, 30_000)
    assert (audio.presentation_offset.to_fraction() * audio.sample_rate).denominator != 1


def test_import_accepts_audio_only_and_persists_explicit_confirmation() -> None:
    source = make_probe()
    audio_only = replace(
        source,
        streams=(
            replace(
                source.streams[1],
                container_stream_index=0,
                presentation_offset=Time.zero(),
            ),
        ),
        ignored_streams=(),
    )
    project = make_project()

    asset = import_probed_asset(
        project,
        audio_only,
        asset_id="asset-audio-only",
        name="Audio only",
        semantic_media_target=local_media_target("media/audio-only.wav"),
        confirmed_stream_ids=("audio-stream-0",),
    )

    assert len(asset.streams) == 1
    assert isinstance(asset.streams[0], AudioStream)
    assert asset.streams[0].binding is not None
    assert asset.confirmed_stream_ids == ("audio-stream-0",)


@pytest.mark.parametrize(
    "stream_ids",
    [
        {99: "missing"},
        {True: "invalid"},
        [(0, "not-a-mapping")],
    ],
)
def test_invalid_stream_mapping_is_media_error_and_project_is_atomic(
    stream_ids: object,
) -> None:
    project = make_project()
    before = create_project_semantic_snapshot(project)

    with pytest.raises(MediaError) as raised:
        import_probed_asset(
            project,
            make_probe(),
            asset_id="asset-1",
            name="Camera",
            semantic_media_target=local_media_target("media/camera.mp4"),
            stream_ids=stream_ids,  # type: ignore[arg-type]
        )

    assert raised.value.code == "media_stream_selection_required"
    assert create_project_semantic_snapshot(project) == before


def test_core_validation_failure_during_add_asset_is_atomic() -> None:
    project = make_project()
    before = create_project_semantic_snapshot(project)

    with pytest.raises(CoreError) as raised:
        import_probed_asset(
            project,
            make_probe(),
            asset_id="asset-1",
            name="Camera",
            semantic_media_target=local_media_target("media/camera.mp4"),
            stream_ids={0: "same", 2: "same"},
        )

    assert raised.value.code is ErrorCode.DUPLICATE_ID
    assert create_project_semantic_snapshot(project) == before


def test_success_calls_project_add_asset_once_and_does_not_create_links(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = make_project()
    original = project.add_asset
    calls = 0

    def counted_add_asset(**kwargs: object):
        nonlocal calls
        calls += 1
        return original(**kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(project, "add_asset", counted_add_asset)

    asset = import_probed_asset(
        project,
        make_probe(),
        asset_id="asset-1",
        name="Camera",
        semantic_media_target=local_media_target("media/camera.mp4"),
    )

    assert calls == 1
    assert len(asset.streams) == 2
    assert project.timeline.tracks == ()
    assert isinstance(asset.streams[0], VideoStream)
