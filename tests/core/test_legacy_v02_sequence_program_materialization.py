from __future__ import annotations

from fractions import Fraction
from types import MappingProxyType
from typing import Any

import pytest

from movix.core import (
    AudioStream,
    CoreError,
    ErrorCode,
    FrameRate,
    Time,
    TimeRange,
    TrackKind,
    VideoStream,
)
from movix.core.models import Project
from movix.core._legacy_v02_materialization import (
    LegacyV02SequenceProgramCandidate,
    materialize_legacy_v02_sequence_program_candidate,
)
from movix.core._sequence_program import ProgramCanvas, ProgramSettings
from movix.core._media_target import LocalSemanticMediaTarget, MediaPathFlavor


_DEFAULT_SETTINGS = object()


def _make_settings(rate: FrameRate = FrameRate(25, 1)) -> ProgramSettings:
    return ProgramSettings(
        edit_rate=rate,
        canvas=ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
    )


def _make_legacy_project(*, set_main: bool) -> Project:
    rate = FrameRate(25, 1)
    project = Project.create(
        name="Legacy",
        project_id="project-legacy",
        metadata={"movix.project": {"tags": ["root"]}},
    )
    project.add_asset(
        asset_id="asset-1",
        name="Camera",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX, "/project/media/camera.mp4"
        ),
        streams=(
            VideoStream(
                id="video-0",
                duration=Time.seconds(20),
                frame_rate=rate,
                metadata={"movix.stream": {"labels": ["video"]}},
            ),
            AudioStream(
                id="audio-0",
                duration=Time.seconds(20),
                sample_rate=48_000,
                metadata={"movix.stream": {"labels": ["audio"]}},
            ),
        ),
        metadata={"movix.asset": {"labels": ["camera"]}},
    )
    timeline = project.create_timeline(
        timeline_id="timeline-1",
        name="Timeline",
        edit_rate=rate,
        metadata={"movix.timeline": {"labels": ["program"]}},
    )
    editor = project.edit_timeline(timeline.id)
    video_track = editor.add_track(
        track_id="track-v1",
        name="V1",
        kind=TrackKind.VIDEO,
        metadata={"movix.track": {"labels": ["video"]}},
    )
    audio_track = editor.add_track(
        track_id="track-a1",
        name="A1",
        kind=TrackKind.AUDIO,
        metadata={"movix.track": {"labels": ["audio"]}},
    )
    subtitle_track = editor.add_track(
        track_id="track-s1",
        name="S1",
        kind=TrackKind.SUBTITLE,
        metadata={"movix.track": {"labels": ["subtitle"]}},
    )
    editor.insert_linked_av_clips(
        video_track_id=video_track.id,
        audio_track_id=audio_track.id,
        asset_id="asset-1",
        video_stream_id="video-0",
        audio_stream_id="audio-0",
        at=Time.zero(),
        asset_source_range=TimeRange(Time.zero(), Time.seconds(4)),
        video_clip_id="clip-video",
        audio_clip_id="clip-audio",
        link_id="link-1",
        video_metadata={"movix.clip": {"labels": ["video"]}},
        audio_metadata={"movix.clip": {"labels": ["audio"]}},
    )
    editor.insert_text_clip(
        track_id=subtitle_track.id,
        text="Caption",
        timeline_range=TimeRange(Time.zero(), Time.seconds(1)),
        clip_id="clip-text",
        metadata={"movix.clip": {"labels": ["text"]}},
    )
    if set_main:
        project.set_main_timeline(timeline.id)
    project.validate()
    return project


def _materialize(
    project: Project,
    *,
    timeline_id: str = "timeline-1",
    settings: object = _DEFAULT_SETTINGS,
) -> LegacyV02SequenceProgramCandidate:
    resolved_settings = (
        _make_settings() if settings is _DEFAULT_SETTINGS else settings
    )
    return materialize_legacy_v02_sequence_program_candidate(
        legacy_project=project,
        sequence_id="sequence-1",
        sequence_name="Program",
        timeline_id=timeline_id,
        program_settings=resolved_settings,  # type: ignore[arg-type]
    )


def _capture_legacy_ownership(project: Project) -> tuple[object, ...]:
    return (
        project.assets,
        project.timelines,
        object.__getattribute__(project, "_main_timeline_id"),
        object.__getattribute__(project, "_metadata"),
    )


def _assert_legacy_ownership_unchanged(
    project: Project,
    before: tuple[object, ...],
) -> None:
    assert project.assets is before[0]
    assert project.timelines is before[1]
    assert object.__getattribute__(project, "_main_timeline_id") == before[2]
    assert object.__getattribute__(project, "_metadata") is before[3]


def _assert_reason(error: CoreError, code: ErrorCode, reason: str) -> None:
    assert error.code is code
    assert error.details["reason"] == reason


def test_materializes_explicit_valid_isolated_candidate_without_main() -> None:
    legacy = _make_legacy_project(set_main=False)

    candidate = _materialize(legacy)

    assert candidate.project_id == "project-legacy"
    assert candidate.sequence_id == "sequence-1"
    assert candidate.timeline_id == "timeline-1"
    assert candidate.program_settings == _make_settings()
    assert candidate.model.sequences[0].program_settings == candidate.program_settings
    assert candidate.model.timeline_graph_ids == ("timeline-1",)
    assert object.__getattribute__(candidate.project, "_main_timeline_id") is None
    candidate.project.validate()


def test_materializer_never_reads_main_timeline_id(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    legacy = _make_legacy_project(set_main=True)

    def forbidden_main_read(_project: Project) -> str | None:
        raise AssertionError("main_timeline_id must not be read")

    monkeypatch.setattr(
        Project,
        "main_timeline_id",
        property(forbidden_main_read),
    )

    candidate = _materialize(legacy)

    assert candidate.timeline_id == "timeline-1"


@pytest.mark.parametrize("timeline_count", (0, 2))
def test_rejects_unsupported_legacy_timeline_shape_without_ownership_change(
    timeline_count: int,
) -> None:
    legacy = Project.create(name="Legacy", project_id="project-legacy")
    for index in range(timeline_count):
        timeline = legacy.create_timeline(
            timeline_id=f"timeline-{index + 1}",
            name=f"Timeline {index + 1}",
            edit_rate=FrameRate(25, 1),
        )
        if index == 0:
            legacy.set_main_timeline(timeline.id)
    before = _capture_legacy_ownership(legacy)

    with pytest.raises(CoreError) as raised:
        _materialize(legacy)

    _assert_reason(
        raised.value,
        ErrorCode.INVALID_PROJECT,
        "legacy_v02_shape_unsupported",
    )
    assert raised.value.details["timeline_count"] == timeline_count
    _assert_legacy_ownership_unchanged(legacy, before)


def test_rejects_explicit_target_mismatch_without_ownership_change() -> None:
    legacy = _make_legacy_project(set_main=True)
    before = _capture_legacy_ownership(legacy)

    with pytest.raises(CoreError) as raised:
        _materialize(legacy, timeline_id="missing")

    _assert_reason(
        raised.value,
        ErrorCode.ENTITY_NOT_FOUND,
        "mutation_target_mismatch",
    )
    _assert_legacy_ownership_unchanged(legacy, before)


def test_rejects_edit_rate_mismatch_without_ownership_change() -> None:
    legacy = _make_legacy_project(set_main=False)
    before = _capture_legacy_ownership(legacy)

    with pytest.raises(CoreError) as raised:
        _materialize(legacy, settings=_make_settings(FrameRate(30, 1)))

    _assert_reason(raised.value, ErrorCode.INVALID_TIME, "edit_rate_mismatch")
    _assert_legacy_ownership_unchanged(legacy, before)


@pytest.mark.parametrize("settings", (None, False, object()))
def test_rejects_missing_or_invalid_complete_settings_without_ownership_change(
    settings: object,
) -> None:
    legacy = _make_legacy_project(set_main=False)
    before = _capture_legacy_ownership(legacy)

    with pytest.raises(CoreError) as raised:
        _materialize(legacy, settings=settings)

    _assert_reason(
        raised.value,
        ErrorCode.INVALID_PROJECT,
        "invalid_program_settings",
    )
    _assert_legacy_ownership_unchanged(legacy, before)


def test_invalid_canvas_value_is_rejected_before_legacy_ownership_can_change() -> None:
    legacy = _make_legacy_project(set_main=False)
    before = _capture_legacy_ownership(legacy)

    with pytest.raises(CoreError) as raised:
        ProgramSettings(
            edit_rate=FrameRate(25, 1),
            canvas=None,  # type: ignore[arg-type]
        )

    _assert_reason(
        raised.value,
        ErrorCode.INVALID_PROJECT,
        "invalid_program_settings",
    )
    _assert_legacy_ownership_unchanged(legacy, before)


def test_legacy_and_candidate_have_no_writable_aliases_in_either_direction() -> None:
    legacy = _make_legacy_project(set_main=True)
    candidate = _materialize(legacy)
    candidate_project = candidate.project

    legacy_asset = legacy.get_asset("asset-1")
    candidate_asset = candidate_project.get_asset("asset-1")
    legacy_timeline = legacy.get_timeline("timeline-1")
    candidate_timeline = candidate_project.get_timeline("timeline-1")
    assert candidate_project is not legacy
    assert candidate_project.assets is not legacy.assets
    assert candidate_project.timelines is not legacy.timelines
    assert candidate_asset is not legacy_asset
    assert all(
        candidate_stream is not legacy_stream
        for candidate_stream, legacy_stream in zip(
            candidate_asset.streams,
            legacy_asset.streams,
            strict=True,
        )
    )
    assert candidate_timeline is not legacy_timeline
    assert candidate_timeline.tracks is not legacy_timeline.tracks
    assert all(
        candidate_track is not legacy_track
        for candidate_track, legacy_track in zip(
            candidate_timeline.tracks,
            legacy_timeline.tracks,
            strict=True,
        )
    )
    assert candidate_timeline.av_clip_links is not legacy_timeline.av_clip_links
    assert candidate_timeline.av_clip_links[0] is not legacy_timeline.av_clip_links[0]
    for candidate_track, legacy_track in zip(
        candidate_timeline.tracks,
        legacy_timeline.tracks,
        strict=True,
    ):
        assert candidate_track.items is not legacy_track.items
        assert all(
            candidate_item is not legacy_item
            for candidate_item, legacy_item in zip(
                candidate_track.items,
                legacy_track.items,
                strict=True,
            )
        )

    metadata_owners: tuple[tuple[Any, Any], ...] = (
        (candidate_project, legacy),
        (candidate_asset, legacy_asset),
        *tuple(zip(candidate_asset.streams, legacy_asset.streams, strict=True)),
        (candidate_timeline, legacy_timeline),
        *tuple(zip(candidate_timeline.tracks, legacy_timeline.tracks, strict=True)),
        *tuple(
            (candidate_item, legacy_item)
            for candidate_track, legacy_track in zip(
                candidate_timeline.tracks,
                legacy_timeline.tracks,
                strict=True,
            )
            for candidate_item, legacy_item in zip(
                candidate_track.items,
                legacy_track.items,
                strict=True,
            )
        ),
    )
    for candidate_owner, legacy_owner in metadata_owners:
        assert object.__getattribute__(candidate_owner, "_metadata") is not (
            object.__getattribute__(legacy_owner, "_metadata")
        )

    legacy_editor = legacy.edit_timeline("timeline-1")
    legacy_editor.move_linked_av("link-1", new_start=Time.seconds(5))
    legacy.add_asset(
        asset_id="asset-legacy-only",
        name="Legacy only",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX, "/project/media/legacy-only.mp4"
        ),
        streams=(VideoStream(id="video-legacy"),),
    )
    legacy_metadata_view = legacy.metadata
    assert isinstance(legacy_metadata_view, MappingProxyType)
    legacy_metadata_view["movix.project"]["tags"].append("view-only")  # type: ignore[index,union-attr]

    candidate_pair = candidate_project.get_timeline("timeline-1").get_item(
        "clip-video"
    )
    assert candidate_pair.timeline_range.start == Time.zero()
    assert len(candidate_project.assets) == 1
    assert candidate_project.metadata["movix.project"] == {"tags": ["root"]}

    legacy_assets_after_legacy_mutation = legacy.assets
    legacy_timelines_after_legacy_mutation = legacy.timelines
    candidate_editor = candidate_project.edit_timeline("timeline-1")
    candidate_editor.split_linked_av("link-1", Time.seconds(2))
    candidate_editor.add_track(
        track_id="track-candidate-only",
        name="Candidate only",
        kind=TrackKind.VIDEO,
    )
    candidate_project.add_asset(
        asset_id="asset-candidate-only",
        name="Candidate only",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX, "/project/media/candidate-only.mp4"
        ),
        streams=(VideoStream(id="video-candidate"),),
    )

    assert legacy.assets is legacy_assets_after_legacy_mutation
    assert legacy.timelines is legacy_timelines_after_legacy_mutation
    assert legacy.get_timeline("timeline-1").get_item(
        "clip-video"
    ).timeline_range.start == Time.seconds(5)
    assert len(legacy.get_timeline("timeline-1").av_clip_links) == 1
    assert len(legacy.assets) == 2
    assert legacy.metadata["movix.project"] == {"tags": ["root"]}


def test_materialization_does_not_depend_on_project_json_entry_points() -> None:
    legacy = _make_legacy_project(set_main=False)

    assert not any(
        hasattr(Project, name)
        for name in ("to_dict", "from_dict", "save_json", "load_json")
    )

    candidate = _materialize(legacy)

    candidate.project.validate()
    assert candidate.model.sequences[0].timeline_id == "timeline-1"
