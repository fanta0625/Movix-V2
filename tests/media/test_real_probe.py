from __future__ import annotations

from tests.core.support import local_media_target, insert_av_clip

from movix.core import create_project_semantic_snapshot

import importlib.util
from fractions import Fraction
from pathlib import Path

import pytest

from movix.core import (
    AudioStream,
    FrameRate,
    Project,
    StreamKind,
    Time,
    TimeRange,
    TrackKind,
    VideoDisplayTransform,
    VideoFrameRateMode,
    VideoStream,
)
from movix.media import (
    CadenceProbeMode,
    MediaError,
    ProbedAudioStream,
    ProbedVideoStream,
    adapt_probe_to_expected_media_baseline,
    import_probed_asset,
    probe_local_media,
    select_bound_stream,
)

from tests.core.support import make_empty_project


PYAV_AVAILABLE = importlib.util.find_spec("av") is not None
pytestmark = pytest.mark.skipif(
    not PYAV_AVAILABLE,
    reason='PyAV is not installed; run python -m pip install -e ".[media]"',
)
MEDIA_ROOT = Path(__file__).parents[1] / "fixtures" / "media"


def test_real_av_offset_defaults_unknown_and_full_scan_proves_exact_cfr() -> None:
    path = MEDIA_ROOT / "av_cfr_offset.mp4"

    default_probe = probe_local_media(path)
    full_probe = probe_local_media(
        path,
        cadence_probe_mode=CadenceProbeMode.FULL_SCAN,
    )

    default_video, default_audio = default_probe.streams
    full_video, full_audio = full_probe.streams
    assert isinstance(default_video, ProbedVideoStream)
    assert isinstance(default_audio, ProbedAudioStream)
    assert isinstance(full_video, ProbedVideoStream)
    assert isinstance(full_audio, ProbedAudioStream)
    assert default_video.frame_rate_mode is VideoFrameRateMode.UNKNOWN
    assert default_video.frame_rate is None
    assert any(
        diagnostic.code == "header_frame_rate_candidates"
        and dict(diagnostic.details)["average_rate"] == "30000/1001"
        for diagnostic in default_probe.diagnostics
    )
    assert full_video.frame_rate_mode is VideoFrameRateMode.CONSTANT
    assert full_video.frame_rate == FrameRate(30_000, 1_001)
    assert default_audio.first_presentation_time == Time(1, 4)
    assert default_audio.presentation_offset == Time(1, 4)
    assert full_audio.presentation_offset == Time(1, 4)
    assert full_audio.sample_rate == 48_000


def test_real_offset_import_preserves_continuous_audio_logic_time() -> None:
    rate = FrameRate(30_000, 1_001)
    probe = probe_local_media(
        MEDIA_ROOT / "av_cfr_offset.mp4",
        cadence_probe_mode=CadenceProbeMode.FULL_SCAN,
    )
    project = make_empty_project(
        name="Exact A/V", project_id="project-1", edit_rate=rate
    )
    asset = import_probed_asset(
        project,
        probe,
        asset_id="asset-1",
        name="Offset A/V",
        semantic_media_target=local_media_target("media/av_cfr_offset.mp4"),
    )
    timeline = project.timeline
    editor = project.edit_timeline(timeline.id)
    video_track = editor.add_track(
        track_id="v1", name="V1", kind=TrackKind.MEDIA
    )
    audio_track = editor.add_track(
        track_id="a1", name="A1", kind=TrackKind.MEDIA
    )
    asset_start = Time.frames(8, rate)

    pair = insert_av_clip(editor,
        video_track_id=video_track.id,
        audio_track_id=audio_track.id,
        asset_id=asset.id,
        video_stream_id="video-stream-0",
        audio_stream_id="audio-stream-1",
        at=Time.zero(),
        asset_source_range=TimeRange(asset_start, Time.frames(1, rate)),
        video_clip_id="video-clip",
        audio_clip_id="audio-clip",
        link_id="link-1",
    )

    audio = asset.get_stream("audio-stream-1")
    assert isinstance(audio, AudioStream)
    expected_audio_start = asset_start - Time(1, 4)
    assert pair.clip.audio_elements[0].source_range.start == expected_audio_start
    assert (expected_audio_start.to_fraction() * audio.sample_rate).denominator != 1  # type: ignore[operator]
    assert editor.timeline.get_clip(pair.id) == pair.clip


def test_real_multistream_probe_and_import_keep_every_global_index() -> None:
    probe = probe_local_media(MEDIA_ROOT / "av_multistream.mp4")
    project = make_empty_project(name="Multi", project_id="project-1")

    asset = import_probed_asset(
        project,
        probe,
        asset_id="asset-1",
        name="Multi",
        semantic_media_target=local_media_target("media/av_multistream.mp4"),
    )

    assert [stream.container_stream_index for stream in probe.streams] == [0, 1, 2, 3]
    assert [stream.kind for stream in probe.streams] == [
        StreamKind.VIDEO,
        StreamKind.AUDIO,
        StreamKind.VIDEO,
        StreamKind.AUDIO,
    ]
    assert [stream.format_stream_id for stream in probe.streams] == [1, 2, 3, 4]
    assert [stream.binding.container_stream_index for stream in asset.streams] == [  # type: ignore[union-attr]
        0,
        1,
        2,
        3,
    ]
    second_video = asset.get_stream("video-stream-2")
    assert select_bound_stream(probe, second_video).container_stream_index == 2


def test_real_video_only_is_a_valid_bound_asset() -> None:
    probe = probe_local_media(MEDIA_ROOT / "video_only.mp4")
    project = make_empty_project(name="Silent", project_id="project-1")

    asset = import_probed_asset(
        project,
        probe,
        asset_id="asset-1",
        name="Silent",
        semantic_media_target=local_media_target("media/video_only.mp4"),
    )

    assert len(asset.streams) == 1
    assert isinstance(asset.streams[0], VideoStream)
    assert asset.streams[0].binding is not None
    assert not any(isinstance(stream, AudioStream) for stream in asset.streams)


def test_real_vfr_requires_full_pts_scan_and_never_uses_header_rate_as_truth() -> None:
    path = MEDIA_ROOT / "video_vfr.mp4"

    default_probe = probe_local_media(path)
    full_probe = probe_local_media(
        path,
        cadence_probe_mode=CadenceProbeMode.FULL_SCAN,
    )
    default_video = default_probe.streams[0]
    full_video = full_probe.streams[0]

    assert isinstance(default_video, ProbedVideoStream)
    assert isinstance(full_video, ProbedVideoStream)
    assert default_video.frame_rate_mode is VideoFrameRateMode.UNKNOWN
    assert default_video.frame_rate is None
    assert dict(default_probe.diagnostics[0].details) == {
        "average_rate": "45/4",
        "base_rate": "30/1",
        "guessed_rate": "30/1",
    }
    assert full_video.frame_rate_mode is VideoFrameRateMode.VARIABLE
    assert full_video.frame_rate is None


def test_real_rotation_display_matrix_normalizes_to_core_clockwise_transform() -> None:
    probe = probe_local_media(MEDIA_ROOT / "video_rotated.mp4")

    video = probe.streams[0]

    assert isinstance(video, ProbedVideoStream)
    assert video.display_transform == VideoDisplayTransform(90, False)


def test_real_missing_sample_aspect_ratio_becomes_square_pixels() -> None:
    path = MEDIA_ROOT / "video_missing_sar.mp4"

    probe = probe_local_media(
        path,
        cadence_probe_mode=CadenceProbeMode.FULL_SCAN,
    )
    video = probe.streams[0]
    assert isinstance(video, ProbedVideoStream)
    assert video.pixel_aspect_ratio == Fraction(1, 1)

    before = path.stat()
    baseline = adapt_probe_to_expected_media_baseline(
        probe,
        file_identity=None,
        size_bytes=before.st_size,
        modified_time_ns=before.st_mtime_ns,
    )
    assert baseline.physical_streams[0].pixel_aspect_ratio == Fraction(1, 1)

    project = make_empty_project(name="Square", project_id="project-1")
    asset = import_probed_asset(
        project,
        probe,
        asset_id="asset-1",
        name="Square",
        semantic_media_target=local_media_target(
            "media/video_missing_sar.mp4"
        ),
        expected_media_baseline=baseline,
    )
    assert [
        stream.binding.container_stream_index for stream in asset.streams
    ] == [0]


@pytest.mark.parametrize(
    ("relative_path", "expected_code"),
    [
        ("missing.mp4", "media_file_missing"),
        (".", "media_not_file"),
    ],
)
def test_probe_reports_stable_local_path_errors(
    relative_path: str,
    expected_code: str,
) -> None:
    with pytest.raises(MediaError) as raised:
        probe_local_media(MEDIA_ROOT / relative_path)

    assert raised.value.code == expected_code


def test_invalid_media_open_failure_is_structured(tmp_path: Path) -> None:
    invalid = tmp_path / "invalid.mp4"
    invalid.write_text("not media", encoding="utf-8")
    project = make_empty_project(name="Atomic", project_id="project-1")
    before = create_project_semantic_snapshot(project)

    with pytest.raises(MediaError) as raised:
        probe_local_media(invalid)

    assert raised.value.code == "media_open_failed"
    assert create_project_semantic_snapshot(project) == before


def test_missing_optional_dependency_is_structured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.media import _pyav

    def missing_import(name: str):
        raise ModuleNotFoundError(f"No module named {name!r}", name=name)

    monkeypatch.setattr(_pyav, "import_module", missing_import)

    with pytest.raises(MediaError) as raised:
        probe_local_media(MEDIA_ROOT / "video_only.mp4")

    assert raised.value.code == "media_dependency_missing"
