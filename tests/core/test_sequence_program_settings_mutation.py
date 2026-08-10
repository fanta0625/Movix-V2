from __future__ import annotations

from fractions import Fraction
from typing import Any

import pytest

import movix.core as core
from movix.core import (
    AudioStream,
    ConformPolicy,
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
from movix.core._sequence_program_mutation import replace_program_settings
from movix.core._media_target import LocalSemanticMediaTarget, MediaPathFlavor


def _settings(
    rate: FrameRate = FrameRate(25, 1),
    *,
    width: int = 1_920,
    height: int = 1_080,
) -> ProgramSettings:
    return ProgramSettings(
        edit_rate=rate,
        canvas=ProgramCanvas(width, height, Fraction(1, 1)),
    )


def _candidate(
    *,
    clip_start: Time = Time.zero(),
    clip_duration: Time = Time.seconds(4),
    video_conform: ConformPolicy = ConformPolicy.NONE,
) -> LegacyV02SequenceProgramCandidate:
    rate = FrameRate(25, 1)
    project = Project.create(
        name="Candidate",
        project_id="project-1",
        metadata={"movix.project": {"labels": ["candidate"]}},
    )
    project.add_asset(
        asset_id="asset-1",
        name="Camera",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            "/project/media/camera.mp4",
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
        name="Program Graph",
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
        at=clip_start,
        asset_source_range=TimeRange(Time.zero(), clip_duration),
        video_clip_id="clip-video",
        audio_clip_id="clip-audio",
        link_id="link-1",
        video_conform=video_conform,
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
    return materialize_legacy_v02_sequence_program_candidate(
        legacy_project=project,
        sequence_id="sequence-1",
        sequence_name="Program",
        timeline_id="timeline-1",
        program_settings=_settings(),
    )


def _replace(
    candidate: LegacyV02SequenceProgramCandidate,
    after: object,
    *,
    project_id: str = "project-1",
    sequence_id: str = "sequence-1",
    timeline_id: str = "timeline-1",
    before: object | None = None,
) -> LegacyV02SequenceProgramCandidate:
    resolved_before = candidate.program_settings if before is None else before
    return replace_program_settings(
        candidate=candidate,
        project_id=project_id,
        sequence_id=sequence_id,
        timeline_id=timeline_id,
        before_program_settings=resolved_before,  # type: ignore[arg-type]
        after_program_settings=after,  # type: ignore[arg-type]
    )


def _ownership(candidate: LegacyV02SequenceProgramCandidate) -> tuple[object, ...]:
    project = candidate.project
    timeline = project.get_timeline(candidate.timeline_id)
    asset = project.get_asset("asset-1") if project.assets else None
    return (
        project.assets,
        project.timelines,
        object.__getattribute__(project, "_metadata"),
        timeline,
        timeline.tracks,
        timeline.av_clip_links,
        None if asset is None else asset.streams,
        candidate.model,
        candidate.program_settings,
    )


def _assert_ownership_unchanged(
    candidate: LegacyV02SequenceProgramCandidate,
    before: tuple[object, ...],
) -> None:
    after = _ownership(candidate)
    assert all(current is original for current, original in zip(after, before, strict=True))


def _time_values(candidate: LegacyV02SequenceProgramCandidate) -> tuple[Time, ...]:
    values: list[Time] = []
    for track in candidate.project.get_timeline(candidate.timeline_id).tracks:
        for item in track.items:
            values.extend((item.timeline_range.start, item.timeline_range.duration))
            if hasattr(item, "source_range"):
                values.extend((item.source_range.start, item.source_range.duration))
    return tuple(values)


def _assert_reason(error: CoreError, code: ErrorCode, reason: str) -> None:
    assert error.code is code
    assert error.details["reason"] == reason


def test_canvas_only_replacement_preserves_exact_graph_and_identity() -> None:
    candidate = _candidate()
    candidate.project.set_main_timeline("timeline-1")
    before_ownership = _ownership(candidate)
    before_timeline = candidate.project.get_timeline("timeline-1")
    replacement = _settings(width=1_080, height=1_920)

    result = _replace(candidate, replacement)

    assert result is not candidate
    assert result.project is not candidate.project
    assert result.project_id == candidate.project_id == "project-1"
    assert result.sequence_id == candidate.sequence_id == "sequence-1"
    assert result.timeline_id == candidate.timeline_id == "timeline-1"
    assert result.model.sequences[0].name == "Program"
    assert result.model.sequences[0].program_settings == replacement
    assert result.program_settings == replacement
    assert result.project.main_timeline_id == "timeline-1"
    assert result.project.get_timeline("timeline-1") == before_timeline
    result.project.validate()
    _assert_ownership_unchanged(candidate, before_ownership)


def test_rate_replacement_updates_projection_and_preserves_all_exact_times() -> None:
    candidate = _candidate()
    before_times = _time_values(candidate)
    before_ownership = _ownership(candidate)
    replacement = _settings(FrameRate(50, 1))

    result = _replace(candidate, replacement)

    assert result.program_settings.edit_rate == FrameRate(50, 1)
    assert result.model.sequences[0].program_settings == replacement
    assert result.project.get_timeline("timeline-1").edit_rate == FrameRate(50, 1)
    assert _time_values(result) == before_times
    assert candidate.project.get_timeline("timeline-1").edit_rate == FrameRate(25, 1)
    _assert_ownership_unchanged(candidate, before_ownership)


def test_rate_replacement_accepts_new_aligned_graph_with_explicit_conform() -> None:
    candidate = _candidate(video_conform=ConformPolicy.NEAREST_FRAME)

    result = _replace(candidate, _settings(FrameRate(24, 1)))

    assert result.project.get_timeline("timeline-1").edit_rate == FrameRate(24, 1)
    assert result.project.get_timeline("timeline-1").get_item(
        "clip-video"
    ).conform is ConformPolicy.NEAREST_FRAME


def test_new_rate_frame_misalignment_fails_atomically_with_structured_error() -> None:
    candidate = _candidate(
        clip_start=Time(1, 25),
        clip_duration=Time(2, 25),
    )
    before = _ownership(candidate)

    with pytest.raises(CoreError) as raised:
        _replace(candidate, _settings(FrameRate(30, 1)))

    _assert_reason(raised.value, ErrorCode.FRAME_MISALIGNED, "frame_misaligned")
    _assert_ownership_unchanged(candidate, before)
    assert candidate.project.get_timeline("timeline-1").edit_rate == FrameRate(25, 1)


def test_new_rate_conform_failure_is_atomic_and_not_collapsed() -> None:
    candidate = _candidate()
    before = _ownership(candidate)

    with pytest.raises(CoreError) as raised:
        _replace(candidate, _settings(FrameRate(24, 1)))

    _assert_reason(raised.value, ErrorCode.CONFORM_REQUIRED, "conform_required")
    _assert_ownership_unchanged(candidate, before)


@pytest.mark.parametrize(
    ("overrides", "path"),
    (
        ({"project_id": "wrong-project"}, "project_id"),
        ({"sequence_id": "wrong-sequence"}, "sequence_id"),
        ({"timeline_id": "wrong-timeline"}, "timeline_id"),
    ),
)
def test_exact_identity_mismatch_never_redirects(
    overrides: dict[str, str],
    path: str,
) -> None:
    candidate = _candidate()
    candidate.project.set_main_timeline("timeline-1")
    before = _ownership(candidate)

    with pytest.raises(CoreError) as raised:
        _replace(candidate, _settings(width=1_080, height=1_920), **overrides)

    _assert_reason(
        raised.value,
        ErrorCode.ENTITY_NOT_FOUND,
        "mutation_target_mismatch",
    )
    assert raised.value.path == path
    _assert_ownership_unchanged(candidate, before)


def test_stale_before_settings_fails_atomically() -> None:
    candidate = _candidate()
    before = _ownership(candidate)

    with pytest.raises(CoreError) as raised:
        _replace(
            candidate,
            _settings(width=1_080, height=1_920),
            before=_settings(width=720, height=1_280),
        )

    _assert_reason(
        raised.value,
        ErrorCode.ENTITY_NOT_FOUND,
        "mutation_target_mismatch",
    )
    assert raised.value.path == "before_program_settings"
    _assert_ownership_unchanged(candidate, before)


def test_existing_rate_projection_mismatch_fails_before_replacement() -> None:
    candidate = _candidate()
    timeline = candidate.project.get_timeline("timeline-1")
    candidate.project._replace_timeline(
        type(timeline)(
            id=timeline.id,
            name=timeline.name,
            edit_rate=FrameRate(30, 1),
            tracks=timeline.tracks,
            metadata=timeline.metadata,
            av_clip_links=timeline.av_clip_links,
        )
    )
    before = _ownership(candidate)

    with pytest.raises(CoreError) as raised:
        _replace(candidate, _settings(width=1_080, height=1_920))

    _assert_reason(raised.value, ErrorCode.INVALID_TIME, "edit_rate_mismatch")
    _assert_ownership_unchanged(candidate, before)


@pytest.mark.parametrize("boundary", ("before", "after"))
def test_invalid_settings_values_are_safely_rejected_at_mutation_boundary(
    boundary: str,
) -> None:
    candidate = _candidate()
    before = _ownership(candidate)

    with pytest.raises(CoreError) as raised:
        if boundary == "before":
            _replace(candidate, _settings(), before=object())
        else:
            _replace(candidate, object())

    _assert_reason(
        raised.value,
        ErrorCode.INVALID_PROJECT,
        "invalid_program_settings",
    )
    _assert_ownership_unchanged(candidate, before)


def test_invalid_canvas_is_rejected_before_mutation_can_observe_it() -> None:
    candidate = _candidate()
    before = _ownership(candidate)

    with pytest.raises(CoreError) as raised:
        ProgramCanvas(0, 1_080, Fraction(1, 1))

    _assert_reason(
        raised.value,
        ErrorCode.INVALID_PROJECT,
        "invalid_program_canvas",
    )
    _assert_ownership_unchanged(candidate, before)


def test_invalid_candidate_type_is_structurally_rejected() -> None:
    with pytest.raises(CoreError) as raised:
        replace_program_settings(
            candidate=object(),  # type: ignore[arg-type]
            project_id="project-1",
            sequence_id="sequence-1",
            timeline_id="timeline-1",
            before_program_settings=_settings(),
            after_program_settings=_settings(width=1_080, height=1_920),
        )

    _assert_reason(
        raised.value,
        ErrorCode.INVALID_PROJECT,
        "invalid_sequence_program_candidate",
    )


def test_full_core_validation_failure_is_atomic_and_structured() -> None:
    candidate = _candidate()
    object.__setattr__(candidate.project, "_assets", ())
    before = _ownership(candidate)

    with pytest.raises(CoreError) as raised:
        _replace(candidate, _settings(width=1_080, height=1_920))

    _assert_reason(raised.value, ErrorCode.ENTITY_NOT_FOUND, "entity_not_found")
    _assert_ownership_unchanged(candidate, before)


def test_success_result_has_no_writable_aliases_with_input_candidate() -> None:
    candidate = _candidate()
    result = _replace(candidate, _settings(width=1_080, height=1_920))

    source_project = candidate.project
    result_project = result.project
    source_asset = source_project.get_asset("asset-1")
    result_asset = result_project.get_asset("asset-1")
    source_timeline = source_project.get_timeline("timeline-1")
    result_timeline = result_project.get_timeline("timeline-1")
    assert result_project.assets is not source_project.assets
    assert result_project.timelines is not source_project.timelines
    assert result_asset is not source_asset
    assert result_asset.streams is not source_asset.streams
    assert all(
        result_stream is not source_stream
        for result_stream, source_stream in zip(
            result_asset.streams,
            source_asset.streams,
            strict=True,
        )
    )
    assert result_timeline is not source_timeline
    assert result_timeline.tracks is not source_timeline.tracks
    assert result_timeline.av_clip_links is not source_timeline.av_clip_links
    assert result_timeline.av_clip_links[0] is not source_timeline.av_clip_links[0]
    for result_track, source_track in zip(
        result_timeline.tracks,
        source_timeline.tracks,
        strict=True,
    ):
        assert result_track is not source_track
        assert result_track.items is not source_track.items
        assert all(
            result_item is not source_item
            for result_item, source_item in zip(
                result_track.items,
                source_track.items,
                strict=True,
            )
        )

    metadata_pairs: tuple[tuple[Any, Any], ...] = (
        (result_project, source_project),
        (result_asset, source_asset),
        *tuple(zip(result_asset.streams, source_asset.streams, strict=True)),
        (result_timeline, source_timeline),
        *tuple(zip(result_timeline.tracks, source_timeline.tracks, strict=True)),
        *tuple(
            (result_item, source_item)
            for result_track, source_track in zip(
                result_timeline.tracks,
                source_timeline.tracks,
                strict=True,
            )
            for result_item, source_item in zip(
                result_track.items,
                source_track.items,
                strict=True,
            )
        ),
    )
    for result_owner, source_owner in metadata_pairs:
        assert object.__getattribute__(result_owner, "_metadata") is not (
            object.__getattribute__(source_owner, "_metadata")
        )


def test_mutation_does_not_depend_on_project_json_entry_points(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    candidate = _candidate()

    def forbidden_json(*_args: object, **_kwargs: object) -> object:
        raise AssertionError("Project JSON entry point must not be used")

    for name in ("to_dict", "from_dict", "save_json", "load_json"):
        if hasattr(Project, name):
            monkeypatch.setattr(Project, name, forbidden_json)

    result = _replace(candidate, _settings(width=1_080, height=1_920))

    result.project.validate()


def test_mutation_adapter_remains_private_to_core_package() -> None:
    assert len(core.__all__) == 63
    assert len(core.__all__) == len(set(core.__all__))
    for name in ("replace_program_settings",):
        assert name not in core.__all__
        assert not hasattr(core, name)
