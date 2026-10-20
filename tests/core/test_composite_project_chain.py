"""End-to-end Core data-operation chain for the composite model.

Chain under test: assemble composite Clip -> place it in a ``Project``
-> edit/Detach -> serialize -> read back -> compare **value for value** (Clip,
Element, Track and Sequence identity, precise time mapping, Track ownership,
control state). Replay equivalence across the serialization boundary is what
Undo/Redo will replay; the real history entry is owned by ``movix.editing`` and
is not claimed here.
"""

from __future__ import annotations

from fractions import Fraction

import pytest

from movix.core import (
    AudioStream,
    CoreError,
    ErrorCode,
    FrameRate,
    ProgramCanvas,
    ProgramSettings,
    Time,
    TimeRange,
    VideoStream,
)
from movix.core._clip import TrackKind, ElementKind
from movix.core._placement import PlacementComponent, assemble_clip
from movix.core import Project
from movix.core._project_codec import (
    PROJECT_JSON_V10_SCHEMA,
    project_from_bytes,
    project_from_dict,
    project_to_bytes,
    project_to_dict,
)
from movix.core._project_snapshot import (
    create_project_semantic_snapshot,
)
from movix.core._media_locator_codec import ProjectDocumentContext
from movix.core._media_target import MediaPathFlavor
from tests.core.support import local_media_target

_EDIT_RATE = FrameRate(25)
_VIDEO_OFFSET = Time.seconds(1)
_AUDIO_0_OFFSET = Time.seconds(2)
_AUDIO_1_OFFSET = Time.seconds(Fraction(5, 2))
_CONTEXT = ProjectDocumentContext(MediaPathFlavor.POSIX, "/project/Edit.movix")


def _project() -> Project:
    project = Project.create(
        name="Composite chain",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            _EDIT_RATE,
            ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
        ),
        project_id="project-1",
        sequence_id="sequence-1",
        timeline_id="timeline-1",
    )
    project.add_asset(
        asset_id="asset-1",
        name="Camera",
        semantic_media_target=local_media_target("media/camera.mov"),
        streams=(
            VideoStream(
                "stream-v",
                Time.seconds(20),
                frame_rate=_EDIT_RATE,
                presentation_offset=_VIDEO_OFFSET,
            ),
            AudioStream(
                "stream-a1",
                Time.seconds(20),
                48000,
                presentation_offset=_AUDIO_0_OFFSET,
            ),
            AudioStream(
                "stream-a2",
                Time.seconds(20),
                48000,
                presentation_offset=_AUDIO_1_OFFSET,
            ),
        ),
        confirmed_stream_ids=("stream-v", "stream-a1", "stream-a2"),
    )
    return project


def _seconds(value: str | int | Fraction) -> Time:
    return Time.seconds(value)


def _component(
    element_id: str,
    stream_id: str,
    kind: ElementKind,
    *,
    start: str | int | Fraction,
    duration: str | int | Fraction,
) -> PlacementComponent:
    offsets = {
        "stream-v": _VIDEO_OFFSET,
        "stream-a1": _AUDIO_0_OFFSET,
        "stream-a2": _AUDIO_1_OFFSET,
    }
    return PlacementComponent(
        element_id,
        "asset-1",
        stream_id,
        kind,
        TimeRange(_seconds(start), _seconds(duration)),
        presentation_offset=offsets[stream_id],
        stream_duration=Time.seconds(20),
    )


def _clip(
    *,
    clip_id: str = "clip-1",
    at: str | int | Fraction = 100,
    element_prefix: str = "element",
):
    return assemble_clip(
        clip_id=clip_id,
        name="Shot",
        at=_seconds(at),
        components=(
            _component(
                f"{element_prefix}-v", "stream-v", ElementKind.VIDEO, start=3, duration=4
            ),
            _component(
                f"{element_prefix}-a1",
                "stream-a1",
                ElementKind.AUDIO,
                start=3,
                duration=4,
            ),
            _component(
                f"{element_prefix}-a2",
                "stream-a2",
                ElementKind.AUDIO,
                start=Fraction(7, 2),
                duration=Fraction(5, 2),
            ),
        ),
    )


def _populated_project() -> Project:
    project = _project()
    editor = project.edit_timeline("timeline-1")
    track = editor.add_track(
        track_id="track-1",
        name="M1",
        kind=TrackKind.MEDIA,
        muted=True,
        soloed=True,
    )
    editor.insert_clip(track.id, _clip())
    editor.set_main_media_track(track.id)
    return project


def _round_trip(project: Project) -> Project:
    encoded = project_to_bytes(project, target_context=_CONTEXT)
    return project_from_bytes(encoded, source_context=_CONTEXT)


def _assert_equivalent(left: Project, right: Project) -> None:
    assert left.id == right.id
    assert left.name == right.name
    assert left.metadata == right.metadata
    assert left.sequence.id == right.sequence.id
    assert left.sequence.name == right.sequence.name
    assert left.sequence.timeline_id == right.sequence.timeline_id
    assert (
        left.sequence.main_media_track_id
        == right.sequence.main_media_track_id
    )
    assert (
        left.sequence.program_settings == right.sequence.program_settings
    )
    assert left.sequence.markers == right.sequence.markers
    assert left.timeline.id == right.timeline.id
    assert left.timeline.name == right.timeline.name
    assert [track.id for track in left.timeline.tracks] == [
        track.id for track in right.timeline.tracks
    ]
    for left_track, right_track in zip(
        left.timeline.tracks, right.timeline.tracks
    ):
        assert left_track.kind is right_track.kind
        assert left_track.name == right_track.name
        assert left_track.locked == right_track.locked
        assert left_track.sync_locked == right_track.sync_locked
        assert left_track.muted == right_track.muted
        assert left_track.soloed == right_track.soloed
        assert left_track.metadata == right_track.metadata
        assert [clip.id for clip in left_track.items] == [
            clip.id for clip in right_track.items
        ]
    for left_clip in left.timeline.clips:
        right_clip = right.timeline.get_clip(left_clip.id)
        assert right_clip.name == left_clip.name
        assert right_clip.timeline_range == left_clip.timeline_range
        assert right_clip.primary_element_id == left_clip.primary_element_id
        assert right_clip.metadata == left_clip.metadata
        assert [element.id for element in right_clip.elements] == [
            element.id for element in left_clip.elements
        ]
        for left_element, right_element in zip(
            left_clip.elements, right_clip.elements
        ):
            assert right_element.kind is left_element.kind
            assert right_element.clip_range == left_element.clip_range
            if isinstance(left_element, type(right_element)) and hasattr(
                left_element, "source_range"
            ):
                assert right_element.source_range == left_element.source_range
                assert right_element.asset_id == left_element.asset_id
                assert right_element.stream_id == left_element.stream_id
                assert right_element.conform == left_element.conform
            if hasattr(left_element, "muted"):
                assert right_element.muted == left_element.muted
            if hasattr(left_element, "text"):
                assert right_element.text == left_element.text


# --------------------------------------------------------------------------
# Chain
# --------------------------------------------------------------------------


def test_assemble_place_serialize_and_read_back_value_for_value() -> None:
    project = _populated_project()

    clip = project.timeline.get_clip("clip-1")
    assert clip.timeline_range == TimeRange(_seconds(100), _seconds(4))
    assert [element.id for element in clip.elements] == [
        "element-v",
        "element-a1",
        "element-a2",
    ]
    # Precise mapping: stream-local source ranges, per-element local offsets.
    assert clip.video_elements[0].source_range == TimeRange(
        _seconds(2), _seconds(4)
    )
    assert clip.audio_elements[0].source_range == TimeRange(
        _seconds(1), _seconds(4)
    )
    assert clip.audio_elements[1].clip_range == TimeRange(
        _seconds(Fraction(1, 2)), _seconds(Fraction(5, 2))
    )
    assert clip.audio_elements[1].source_range == TimeRange(
        _seconds(1), _seconds(Fraction(5, 2))
    )
    assert project.sequence.main_media_track_id == "track-1"

    restored = _round_trip(project)

    _assert_equivalent(project, restored)
    assert restored.timeline.find_track_for_clip("clip-1").id == "track-1"
    assert restored.timeline.get_element("element-a2").id == "element-a2"


def test_snapshot_is_stable_across_the_serialization_boundary() -> None:
    project = _populated_project()
    before = create_project_semantic_snapshot(project)

    restored = _round_trip(project)
    after = create_project_semantic_snapshot(restored)

    assert before.normalized_bytes == after.normalized_bytes
    assert before.sha256 == after.sha256


def test_snapshot_detects_element_level_changes() -> None:
    project = _populated_project()
    before = create_project_semantic_snapshot(project)

    editor = project.edit_timeline("timeline-1")
    editor.move_clip("clip-1", target_track_id="track-1", at=_seconds(102))
    after_move = create_project_semantic_snapshot(project)
    assert after_move.sha256 != before.sha256

    editor.detach_clip(
        "clip-1",
        ["element-a2"],
        new_clip_ids=["clip-2"],
        new_track_ids=["track-2"],
    )
    after_detach = create_project_semantic_snapshot(project)
    assert after_detach.sha256 != after_move.sha256
    assert after_detach.sha256 != before.sha256


def test_replay_equivalence_across_serialized_states() -> None:
    """What Undo/Redo will replay: identical states read from identical bytes."""

    project = _populated_project()
    bytes_original = project_to_bytes(project, target_context=_CONTEXT)
    original_snapshot = create_project_semantic_snapshot(project)

    editor = project.edit_timeline("timeline-1")
    editor.move_clip("clip-1", target_track_id="track-1", at=_seconds(102))
    bytes_moved = project_to_bytes(project, target_context=_CONTEXT)
    moved_snapshot = create_project_semantic_snapshot(project)

    editor.detach_clip(
        "clip-1",
        ["element-a2"],
        new_clip_ids=["clip-2"],
        new_track_ids=["track-2"],
    )
    bytes_detached = project_to_bytes(project, target_context=_CONTEXT)
    detached_snapshot = create_project_semantic_snapshot(project)

    # Undo one step, then two; redo forward again. Every state is replayed from
    # its serialized bytes and must match the live state exactly.
    moved_replay = project_from_bytes(
        bytes_moved, source_context=_CONTEXT
    )
    assert create_project_semantic_snapshot(moved_replay).sha256 == (
        moved_snapshot.sha256
    )
    original_replay = project_from_bytes(
        bytes_original, source_context=_CONTEXT
    )
    assert create_project_semantic_snapshot(original_replay).sha256 == (
        original_snapshot.sha256
    )
    assert [
        clip.id for clip in original_replay.timeline.clips
    ] == ["clip-1"]
    detached_replay = project_from_bytes(
        bytes_detached, source_context=_CONTEXT
    )
    assert create_project_semantic_snapshot(detached_replay).sha256 == (
        detached_snapshot.sha256
    )
    _assert_equivalent(moved_replay, project_state_of(bytes_moved))
    _assert_equivalent(detached_replay, project_state_of(bytes_detached))
    assert len(detached_replay.timeline.clips) == 2


def project_state_of(encoded: bytes) -> Project:
    return project_from_bytes(encoded, source_context=_CONTEXT)


def test_dict_round_trip_uses_only_the_v06_schema() -> None:
    project = _populated_project()
    document = project_to_dict(project, target_context=_CONTEXT)

    assert document["schema"] == PROJECT_JSON_V10_SCHEMA
    assert "av_clip_links" not in document["timeline"]
    assert "main_video_track_id" not in document["sequence"]
    assert document["sequence"]["main_media_track_id"] == "track-1"

    restored = project_from_dict(document, source_context=_CONTEXT)
    _assert_equivalent(project, restored)


def test_v05_document_is_rejected() -> None:
    from copy import deepcopy

    from movix.core._project_document_fields import (
        ProjectFormatError,
        ProjectFormatErrorCode,
    )

    project = _populated_project()
    document = project_to_dict(project, target_context=_CONTEXT)
    legacy = deepcopy(document)
    legacy["schema"] = "movix.project.v0.5"
    for track in legacy["timeline"]["tracks"]:
        for item in track["items"]:
            item.pop("compositing", None)

    with pytest.raises(ProjectFormatError) as error:
        project_from_dict(legacy, source_context=_CONTEXT)

    assert error.value.code is ProjectFormatErrorCode.UNSUPPORTED_SCHEMA


def test_v04_documents_are_rejected() -> None:
    from movix.core._project_document_fields import (
        ProjectFormatError,
        ProjectFormatErrorCode,
    )

    project = _populated_project()
    document = project_to_dict(project, target_context=_CONTEXT)
    document["schema"] = "movix.project.v0.4"

    with pytest.raises(ProjectFormatError) as error:
        project_from_dict(document, source_context=_CONTEXT)

    assert error.value.code is ProjectFormatErrorCode.UNSUPPORTED_SCHEMA


# --------------------------------------------------------------------------
# Detach Track plan
# --------------------------------------------------------------------------


def test_partial_detach_places_a_new_track_below_the_source() -> None:
    project = _populated_project()
    editor = project.edit_timeline("timeline-1")

    result = editor.detach_clip(
        "clip-1",
        ["element-a2"],
        new_clip_ids=["clip-2"],
        new_track_ids=["track-2"],
    )

    assert result.remaining is not None
    assert result.remaining.clip_id == "clip-1"
    assert result.remaining.track_id == "track-1"
    assert result.remaining.is_original_id_owner is True
    assert [(item.clip_id, item.track_id) for item in result.detached] == [
        ("clip-2", "track-2")
    ]
    assert result.new_track_ids == ("track-2",)
    assert result.original_id_owner_clip_id == "clip-1"
    assert [track.id for track in project.timeline.tracks] == [
        "track-1",
        "track-2",
    ]
    remaining = project.timeline.get_clip("clip-1")
    assert [element.id for element in remaining.elements] == [
        "element-v",
        "element-a1",
    ]
    detached = project.timeline.get_clip("clip-2")
    assert detached.timeline_range == remaining.timeline_range
    assert detached.elements[0].id == "element-a2"
    # Output-equivalent control state inherited from the muted+soloed source.
    new_track = project.timeline.get_track("track-2")
    assert new_track.kind is TrackKind.MEDIA
    assert new_track.muted is True
    assert new_track.soloed is True
    assert new_track.locked is False
    assert project.sequence.main_media_track_id == "track-1"


def test_detach_all_and_replay_keep_identity_and_ownership() -> None:
    project = _populated_project()
    editor = project.edit_timeline("timeline-1")

    result = editor.detach_clip(
        "clip-1",
        new_clip_ids=["clip-2", "clip-3"],
        new_track_ids=["track-2", "track-3"],
        new_track_names=["M2", "M3"],
    )

    assert result.remaining is None
    assert [item.clip_id for item in result.detached] == [
        "clip-1",
        "clip-2",
        "clip-3",
    ]
    assert result.original_id_owner_clip_id == "clip-1"
    assert result.new_track_ids == ("track-2", "track-3")
    assert {
        item.clip_id: item.track_id for item in result.detached
    } == {"clip-1": "track-1", "clip-2": "track-2", "clip-3": "track-3"}
    assert [track.id for track in project.timeline.tracks] == [
        "track-1",
        "track-2",
        "track-3",
    ]
    # The ID-inheriting result stays on the source Track when compatible.
    assert project.timeline.get_track("track-1").items[0].id == "clip-1"
    assert project.timeline.get_track("track-2").items[0].id == "clip-2"
    assert project.timeline.get_track("track-3").items[0].id == "clip-3"


def test_remaining_subtitle_only_result_moves_to_a_legal_subtitle_track() -> None:
    project = _project()
    editor = project.edit_timeline("timeline-1")
    track = editor.add_track(
        track_id="track-1",
        name="M1",
        kind=TrackKind.MEDIA,
        muted=True,
        soloed=True,
    )
    clip = assemble_clip(
        clip_id="clip-1",
        name="Mixed",
        at=_seconds(100),
        components=(
            _component("element-a1", "stream-a1", ElementKind.AUDIO, start=3, duration=4),
        ),
    )
    subtitle_clip = _with_subtitle(clip)
    editor.insert_clip(track.id, subtitle_clip)
    editor.set_main_media_track(track.id)

    result = editor.detach_clip(
        "clip-1",
        ["element-a1"],
        new_clip_ids=["clip-2"],
        new_track_ids=("track-sub", "track-media-audio"),
        new_track_names=("S1", "M1"),
    )

    # Remaining {Subtitle} keeps the original Clip ID but must move to a
    # Subtitle Track (its content is no longer Media-compatible).
    assert result.remaining is not None
    assert result.remaining.clip_id == "clip-1"
    assert result.remaining.track_id == "track-sub"
    assert result.remaining.moved_to_new_track is True
    subtitle_track = project.timeline.get_track("track-sub")
    assert subtitle_track.kind is TrackKind.SUBTITLE
    # C1: a Subtitle承接 Track takes the only legal control state, never the
    # source Track's mute/solo, and it carries no audio contribution.
    assert subtitle_track.muted is False
    assert subtitle_track.soloed is False
    audio_track = project.timeline.get_track("track-media-audio")
    assert audio_track.kind is TrackKind.MEDIA
    assert audio_track.muted is True
    assert audio_track.soloed is True
    # Source Track is retained even though it is now empty, and the main Track
    # identity is unchanged.
    assert project.timeline.get_track("track-1").items == ()
    assert project.sequence.main_media_track_id == "track-1"
    _round_trip_project(project)


def _with_subtitle(clip):
    from movix.core._clip import Clip, SubtitleElement

    return Clip(
        id=clip.id,
        name=clip.name,
        timeline_range=clip.timeline_range,
        elements=(
            clip.audio_elements[0],
            SubtitleElement("element-s", "Cue", TimeRange(_seconds(0), _seconds(2))),
        ),
        primary_element_id="element-a1",
        metadata=clip.metadata,
    )


def _round_trip_project(project: Project) -> None:
    restored = _round_trip(project)
    _assert_equivalent(project, restored)


def test_detach_failure_leaves_the_project_unchanged() -> None:
    project = _populated_project()
    before = create_project_semantic_snapshot(project)
    editor = project.edit_timeline("timeline-1")

    with pytest.raises(CoreError) as error:
        editor.detach_clip(
            "clip-1",
            ["element-a2"],
            new_clip_ids=["clip-2"],
            new_track_ids=("track-2", "track-3"),
        )

    assert error.value.code is ErrorCode.INVALID_TRACK
    after = create_project_semantic_snapshot(project)
    assert after.sha256 == before.sha256


def test_locked_track_rejects_edits_with_zero_side_effect() -> None:
    from movix.core._timeline import Track

    project = _populated_project()
    source = project.timeline.get_track("track-1")
    project._replace_timeline(
        type(project.timeline)(
            project.timeline.id,
            project.timeline.name,
            (
                Track(
                    source.id,
                    source.name,
                    source.kind,
                    source.items,
                    source.metadata,
                    locked=True,
                    sync_locked=source.sync_locked,
                    muted=source.muted,
                    soloed=source.soloed,
                ),
            ),
            project.timeline.metadata,
        )
    )
    locked_snapshot = create_project_semantic_snapshot(project)
    editor = project.edit_timeline("timeline-1")

    with pytest.raises(CoreError) as insert_error:
        editor.insert_clip("track-1", _clip(clip_id="clip-9", at=120))
    assert insert_error.value.code is ErrorCode.TRACK_LOCKED

    with pytest.raises(CoreError) as detach_error:
        editor.detach_clip(
            "clip-1",
            ["element-a2"],
            new_clip_ids=["clip-2"],
            new_track_ids=["track-2"],
        )
    assert detach_error.value.code is ErrorCode.TRACK_LOCKED

    assert create_project_semantic_snapshot(project).sha256 == locked_snapshot.sha256


def test_same_asset_placed_twice_keeps_distinct_identity() -> None:
    project = _project()
    editor = project.edit_timeline("timeline-1")
    track = editor.add_track(
        track_id="track-1", name="M1", kind=TrackKind.MEDIA
    )
    editor.insert_clip(track.id, _clip(clip_id="clip-1", at=100))
    editor.insert_clip(
        track.id, _clip(clip_id="clip-2", at=104, element_prefix="second")
    )
    editor.set_main_media_track(track.id)

    restored = _round_trip(project)

    assert [clip.id for clip in restored.timeline.clips] == ["clip-1", "clip-2"]
    assert {
        element.id
        for clip in restored.timeline.clips
        for element in clip.elements
    } == {
        "element-v",
        "element-a1",
        "element-a2",
        "second-v",
        "second-a1",
        "second-a2",
    }
    assert len(
        {
            element.id
            for clip in restored.timeline.clips
            for element in clip.elements
        }
    ) == 6
    _assert_equivalent(project, restored)
