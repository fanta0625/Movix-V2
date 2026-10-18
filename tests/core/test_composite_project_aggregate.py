"""Composite aggregate: Detach Track plan, atomic main-Track removal, reader.

Covers the three review fixes:

1. the Detach **identity inheritor** is found by Clip ID (never by position) and
   every returned result is explicitly mapped to the Track that owns it;
2. removing the main Media Track and clearing
   ``Sequence.main_media_track_id`` are one validated candidate published
   atomically with full rollback;
3. the v0.5 reader converts every domain-construction ``CoreError`` into a
   typed ``ProjectFormatError``, preserves existing ``ProjectFormatError`` and
   does not swallow programming errors.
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
from movix.core._clip import (
    Clip,
    ClipCompositing,
    TrackKind,
    ElementKind,
    SubtitleElement,
    VideoElement,
)
from movix.core._placement import PlacementComponent, assemble_clip
from movix.core import Project
from movix.core._project_codec import project_from_dict
from movix.core._project_snapshot import (
    create_project_semantic_snapshot,
)
from movix.core._timeline import Timeline
from movix.core._media_locator_codec import ProjectDocumentContext
from movix.core._media_target import MediaPathFlavor
from movix.core._project_document_fields import (
    ProjectFormatError,
    ProjectFormatErrorCode,
)
from tests.core.support import local_media_target

_EDIT_RATE = FrameRate(25)
_CONTEXT = ProjectDocumentContext(MediaPathFlavor.POSIX, "/project/Edit.movix")


def _seconds(value: str | int | Fraction) -> Time:
    return Time.seconds(value)


def _project() -> Project:
    project = Project.create(
        name="Aggregate",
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
        streams=(
            VideoStream("stream-v", Time.seconds(20), frame_rate=_EDIT_RATE),
            AudioStream("stream-a1", Time.seconds(20), 48000),
            AudioStream("stream-a2", Time.seconds(20), 48000),
        ),
        confirmed_stream_ids=("stream-v", "stream-a1", "stream-a2"),
    )
    return project


def _video(element_id: str = "element-v") -> PlacementComponent:
    return PlacementComponent(
        element_id,
        "asset-1",
        "stream-v",
        ElementKind.VIDEO,
        TimeRange(_seconds(0), _seconds(4)),
    )


def _audio(element_id: str, stream_id: str) -> PlacementComponent:
    return PlacementComponent(
        element_id,
        "asset-1",
        stream_id,
        ElementKind.AUDIO,
        TimeRange(_seconds(0), _seconds(4)),
    )


def _media_track(
    project: Project,
    *,
    track_id: str = "track-1",
    clip: Clip,
    muted: bool = False,
    soloed: bool = False,
) -> str:
    editor = project.edit_timeline("timeline-1")
    editor.add_track(
        track_id=track_id,
        name="M1",
        kind=TrackKind.MEDIA,
        muted=muted,
        soloed=soloed,
    )
    editor.insert_clip(track_id, clip)
    editor.set_main_media_track(track_id)
    return track_id


# --------------------------------------------------------------------------
# 1. Detach identity inheritor and result/Track mapping
# --------------------------------------------------------------------------


def test_detach_all_finds_the_inheritor_by_id_not_by_position() -> None:
    """Elements are [A1, V, A2] with the video primary in the middle."""

    project = _project()
    clip = assemble_clip(
        clip_id="clip-1",
        name="Shot",
        at=_seconds(100),
        components=(
            _audio("element-a1", "stream-a1"),
            _video("element-v"),
            _audio("element-a2", "stream-a2"),
        ),
        primary_element_id="element-v",
    )
    _media_track(project, clip=clip)
    editor = project.edit_timeline("timeline-1")

    result = editor.detach_clip(
        "clip-1",
        new_clip_ids=["clip-2", "clip-3"],
        new_track_ids=["track-2", "track-3"],
        new_track_names=["M2", "M3"],
    )

    # Results stay in original element order, and the identity owner is the
    # video result even though it is not the first element.
    assert [item.clip_id for item in result.detached] == [
        "clip-2",
        "clip-1",
        "clip-3",
    ]
    assert result.remaining is None
    assert result.original_id_owner_clip_id == "clip-1"
    owner = next(
        item for item in result.detached if item.is_original_id_owner
    )
    assert owner.clip_id == "clip-1"
    # The owner is Media-compatible with the source Track, so it stays there.
    assert owner.track_id == "track-1"
    assert owner.moved_to_new_track is False
    # Every other result is explicitly mapped to the new Track that holds it.
    assert result.new_track_ids == ("track-2", "track-3")
    assert {item.clip_id: item.track_id for item in result.detached} == {
        "clip-2": "track-2",
        "clip-1": "track-1",
        "clip-3": "track-3",
    }
    assert [
        item.id for item in project.timeline.get_track("track-1").items
    ] == ["clip-1"]
    assert [
        item.id for item in project.timeline.get_track("track-2").items
    ] == ["clip-2"]
    assert [
        item.id for item in project.timeline.get_track("track-3").items
    ] == ["clip-3"]
    # Element order inside each result follows the original order too.
    assert project.timeline.get_clip("clip-1").elements[0].id == "element-v"


def test_detach_all_with_audio_before_video_keeps_plan_order() -> None:
    project = _project()
    clip = assemble_clip(
        clip_id="clip-1",
        name="Shot",
        at=_seconds(100),
        components=(
            _audio("element-a1", "stream-a1"),
            _video("element-v"),
        ),
        primary_element_id="element-v",
    )
    _media_track(project, clip=clip)
    editor = project.edit_timeline("timeline-1")

    result = editor.detach_clip(
        "clip-1",
        new_clip_ids=["clip-2"],
        new_track_ids=["track-2"],
    )

    # The audio result comes first in element order but is not the identity
    # owner; the video result owns the original Clip ID.
    assert [item.clip_id for item in result.detached] == ["clip-2", "clip-1"]
    assert result.new_track_ids == ("track-2",)
    assert {
        item.clip_id: (item.track_id, item.is_original_id_owner)
        for item in result.detached
    } == {
        "clip-2": ("track-2", False),
        "clip-1": ("track-1", True),
    }


def test_detach_all_with_primary_last_still_finds_the_inheritor() -> None:
    project = _project()
    clip = assemble_clip(
        clip_id="clip-1",
        name="Shot",
        at=_seconds(100),
        components=(
            _audio("element-a1", "stream-a1"),
            _video("element-v"),
        ),
        primary_element_id="element-v",
    )
    _media_track(project, clip=clip)
    editor = project.edit_timeline("timeline-1")

    result = editor.detach_clip(
        "clip-1",
        new_clip_ids=["clip-2"],
        new_track_ids=["track-2"],
    )

    assert result.original_id_owner_clip_id == "clip-1"
    assert [item.clip_id for item in result.detached] == ["clip-2", "clip-1"]


def test_subtitle_primary_moves_the_inheritor_to_a_subtitle_track() -> None:
    project = _project()
    clip = Clip(
        "clip-1",
        "Shot",
        TimeRange(_seconds(100), _seconds(4)),
        (
            VideoElement(
                "element-v",
                "asset-1",
                "stream-v",
                TimeRange(_seconds(0), _seconds(4)),
                TimeRange(_seconds(0), _seconds(4)),
            ),
            SubtitleElement(
                "element-s", "Cue", TimeRange(_seconds(0), _seconds(2))
            ),
        ),
        primary_element_id="element-s",
        compositing=ClipCompositing(),
    )
    _media_track(project, clip=clip)
    editor = project.edit_timeline("timeline-1")

    result = editor.detach_clip(
        "clip-1",
        new_clip_ids=["clip-2"],
        new_track_ids=["track-sub", "track-v"],
        new_track_names=["S1", "M2"],
    )

    # The Subtitle-only result owns the original ID and is incompatible with the
    # Media source Track, so it moves to the first new Track.
    assert result.original_id_owner_clip_id == "clip-1"
    owner = next(
        item for item in result.detached if item.is_original_id_owner
    )
    assert owner.track_id == "track-sub"
    assert owner.moved_to_new_track is True
    assert result.new_track_ids == ("track-sub", "track-v")
    assert {
        item.clip_id: item.track_id for item in result.detached
    } == {"clip-1": "track-sub", "clip-2": "track-v"}
    assert project.timeline.get_track("track-sub").kind is (
        TrackKind.SUBTITLE
    )
    assert project.timeline.get_track("track-sub").muted is False
    assert project.timeline.get_track("track-sub").soloed is False
    assert project.timeline.get_track("track-v").kind is TrackKind.MEDIA
    # Source Track is retained even though it is now empty.
    assert project.timeline.get_track("track-1").items == ()
    assert [track.id for track in project.timeline.tracks] == [
        "track-1",
        "track-sub",
        "track-v",
    ]


def test_partial_detach_reports_the_kept_container_and_its_track() -> None:
    project = _project()
    clip = assemble_clip(
        clip_id="clip-1",
        name="Shot",
        at=_seconds(100),
        components=(
            _video("element-v"),
            _audio("element-a1", "stream-a1"),
            _audio("element-a2", "stream-a2"),
        ),
    )
    _media_track(project, clip=clip, muted=True, soloed=True)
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
    assert result.remaining.moved_to_new_track is False
    assert [(item.clip_id, item.track_id) for item in result.detached] == [
        ("clip-2", "track-2")
    ]
    assert result.new_track_ids == ("track-2",)
    assert result.original_id_owner_clip_id == "clip-1"


def test_detach_plan_failure_leaves_the_project_unchanged() -> None:
    project = _project()
    clip = assemble_clip(
        clip_id="clip-1",
        name="Shot",
        at=_seconds(100),
        components=(
            _audio("element-a1", "stream-a1"),
            _video("element-v"),
        ),
        primary_element_id="element-v",
    )
    _media_track(project, clip=clip)
    before = create_project_semantic_snapshot(project)
    editor = project.edit_timeline("timeline-1")

    # Detach All on [A1, V] needs exactly one new Track; two is a plan mismatch.
    with pytest.raises(CoreError) as error:
        editor.detach_clip(
            "clip-1",
            new_clip_ids=["clip-2"],
            new_track_ids=["track-2", "track-3"],
        )

    assert error.value.code is ErrorCode.INVALID_TRACK
    assert create_project_semantic_snapshot(project).sha256 == before.sha256


# --------------------------------------------------------------------------
# 2. Atomic removal of the main Media Track
# --------------------------------------------------------------------------


def test_removing_the_empty_main_track_clears_identity_in_one_candidate() -> None:
    project = _project()
    editor = project.edit_timeline("timeline-1")
    editor.add_track(
        track_id="track-1", name="M1", kind=TrackKind.MEDIA
    )
    editor.add_track(
        track_id="track-2", name="M2", kind=TrackKind.MEDIA
    )
    editor.set_main_media_track("track-1")

    # Spy on validation to prove no intermediate state is ever validated: the
    # Track must already be gone AND the main identity already cleared.
    seen: list[tuple[tuple[str, ...], str | None]] = []
    original_validate = project.validate

    def spy() -> None:
        seen.append(
            (
                tuple(track.id for track in project.timeline.tracks),
                project.sequence.main_media_track_id,
            )
        )
        original_validate()

    project.validate = spy  # type: ignore[method-assign]
    editor.remove_track("track-1")

    assert seen == [(("track-2",), None)]
    assert project.sequence.main_media_track_id is None
    assert [track.id for track in project.timeline.tracks] == ["track-2"]
    assert project.timeline.get_track("track-2").items == ()


def test_removing_the_main_track_rolls_back_if_the_candidate_is_invalid() -> None:
    project = _project()
    editor = project.edit_timeline("timeline-1")
    editor.add_track(
        track_id="track-1", name="M1", kind=TrackKind.MEDIA
    )
    editor.set_main_media_track("track-1")
    before = create_project_semantic_snapshot(project)

    with pytest.raises(CoreError) as error:
        project._replace_timeline_and_main_media_track(
            Timeline("timeline-1", "Main", ()),
            "track-missing",
        )

    assert error.value.code is ErrorCode.ENTITY_NOT_FOUND
    assert create_project_semantic_snapshot(project).sha256 == before.sha256
    assert project.sequence.main_media_track_id == "track-1"
    assert [track.id for track in project.timeline.tracks] == ["track-1"]


def test_malformed_main_track_id_rejects_before_any_state_change() -> None:
    """A different failure mode from an unknown-but-well-formed Track ID.

    The candidate Timeline is valid on its own; only the main Track ID is
    malformed (empty / non-string). Construction of the candidate Sequence must
    be rejected before the graph is touched, so the Timeline, the Sequence and
    the semantic snapshot all stay exactly as they were.
    """

    project = _project()
    editor = project.edit_timeline("timeline-1")
    editor.add_track(
        track_id="track-1", name="M1", kind=TrackKind.MEDIA
    )
    editor.add_track(
        track_id="track-2", name="M2", kind=TrackKind.MEDIA
    )
    editor.set_main_media_track("track-1")

    before = create_project_semantic_snapshot(project)
    before_tracks = tuple(track.id for track in project.timeline.tracks)
    # A valid candidate graph that really differs from the current one: if the
    # graph were published before the Sequence was built, this reduction would
    # survive the failure.
    candidate = Timeline(
        "timeline-1",
        "Main",
        (project.timeline.get_track("track-1"),),
    )

    for malformed in ("", 123):
        with pytest.raises(CoreError) as error:
            project._replace_timeline_and_main_media_track(candidate, malformed)
        assert error.value.code is ErrorCode.INVALID_ID

        assert tuple(track.id for track in project.timeline.tracks) == before_tracks
        assert project.sequence.main_media_track_id == "track-1"
        assert create_project_semantic_snapshot(project).sha256 == before.sha256


def test_removing_a_non_empty_track_is_rejected_without_side_effect() -> None:
    project = _project()
    clip = assemble_clip(
        clip_id="clip-1",
        name="Shot",
        at=_seconds(100),
        components=(_video(),),
    )
    _media_track(project, clip=clip)
    before = create_project_semantic_snapshot(project)
    editor = project.edit_timeline("timeline-1")

    with pytest.raises(CoreError) as error:
        editor.remove_track("track-1")

    assert error.value.code is ErrorCode.ENTITY_IN_USE
    assert create_project_semantic_snapshot(project).sha256 == before.sha256
    assert project.sequence.main_media_track_id == "track-1"


def test_removing_a_non_main_empty_track_keeps_the_main_identity() -> None:
    project = _project()
    editor = project.edit_timeline("timeline-1")
    editor.add_track(
        track_id="track-1", name="M1", kind=TrackKind.MEDIA
    )
    editor.add_track(
        track_id="track-2", name="M2", kind=TrackKind.MEDIA
    )
    editor.set_main_media_track("track-1")

    editor.remove_track("track-2")

    assert project.sequence.main_media_track_id == "track-1"
    assert [track.id for track in project.timeline.tracks] == ["track-1"]


# --------------------------------------------------------------------------
# 3. v0.5 reader conversion boundary
# --------------------------------------------------------------------------


def _document() -> dict:
    from movix.core._project_codec import project_to_dict

    project = _project()
    editor = project.edit_timeline("timeline-1")
    editor.add_track(
        track_id="track-1", name="M1", kind=TrackKind.MEDIA
    )
    return project_to_dict(project, target_context=_CONTEXT)


def test_reader_rejects_an_invalid_sequence_id() -> None:
    document = _document()
    document["sequence"]["id"] = ""

    with pytest.raises(ProjectFormatError) as error:
        project_from_dict(document, source_context=_CONTEXT)

    assert error.value.code is ProjectFormatErrorCode.INVALID_FIELD
    assert error.value.path == "sequence.id"


def test_reader_rejects_duplicate_sequence_markers() -> None:
    document = _document()
    document["sequence"]["markers"] = [
        {
            "id": "marker-1",
            "time": {"value": 0, "timescale": 1},
            "name": "A",
            "color": "default",
        },
        {
            "id": "marker-1",
            "time": {"value": 25, "timescale": 25},
            "name": "B",
            "color": "red",
        },
    ]

    with pytest.raises(ProjectFormatError) as error:
        project_from_dict(document, source_context=_CONTEXT)

    assert error.value.code is ProjectFormatErrorCode.MODEL_INVALID
    assert error.value.cause_code == ErrorCode.DUPLICATE_ID.value


def test_reader_rejects_an_unknown_main_media_track() -> None:
    document = _document()
    document["sequence"]["main_media_track_id"] = "track-missing"

    with pytest.raises(ProjectFormatError) as error:
        project_from_dict(document, source_context=_CONTEXT)

    assert error.value.code is ProjectFormatErrorCode.REFERENCE_ERROR
    assert error.value.cause_code == ErrorCode.ENTITY_NOT_FOUND.value


def test_reader_rejects_a_subtitle_track_as_the_main_track() -> None:
    document = _document()
    document["timeline"]["tracks"].append(
        {
            "id": "track-s",
            "audio_level_db": {"numerator": 0, "denominator": 1},
            "name": "S1",
            "kind": "subtitle",
            "locked": False,
            "sync_locked": True,
            "muted": False,
            "soloed": False,
            "audio_level_db": {"numerator": 0, "denominator": 1},
            "metadata": {},
            "items": [],
        }
    )
    document["sequence"]["main_media_track_id"] = "track-s"

    with pytest.raises(ProjectFormatError) as error:
        project_from_dict(document, source_context=_CONTEXT)

    assert error.value.code is ProjectFormatErrorCode.MODEL_INVALID
    assert error.value.cause_code == ErrorCode.INVALID_TRACK.value
    assert error.value.path == "sequence.main_media_track_id"


def test_reader_does_not_swallow_programming_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import movix.core._project_codec as codec

    document = _document()

    class _Boom(RuntimeError):
        pass

    def explode(*args: object, **kwargs: object) -> None:
        raise _Boom("programming error")

    monkeypatch.setattr(codec, "Sequence", explode)

    with pytest.raises(_Boom):
        codec.project_from_dict(document, source_context=_CONTEXT)


def test_reader_preserves_existing_project_format_errors() -> None:
    document = _document()
    document["sequence"]["program_settings"] = {
        "edit_rate": {"numerator": 0, "denominator": 1},
        "canvas": {
            "width_pixels": 1920,
            "height_pixels": 1080,
            "pixel_aspect_ratio": {"numerator": 1, "denominator": 1},
        },
    }

    with pytest.raises(ProjectFormatError) as error:
        project_from_dict(document, source_context=_CONTEXT)

    assert error.value.code is ProjectFormatErrorCode.INVALID_FIELD
    assert error.value.cause_code is None


def test_reader_rejects_unknown_fields_at_every_level() -> None:
    document = _document()
    document["timeline"]["av_clip_links"] = []
    with pytest.raises(ProjectFormatError) as error:
        project_from_dict(document, source_context=_CONTEXT)
    assert error.value.code is ProjectFormatErrorCode.UNKNOWN_FIELD

    document = _document()
    document["sequence"]["main_video_track_id"] = None
    with pytest.raises(ProjectFormatError) as error:
        project_from_dict(document, source_context=_CONTEXT)
    assert error.value.code is ProjectFormatErrorCode.UNKNOWN_FIELD

# --------------------------------------------------------------------------
# Core edit algorithms driven through the editor (Trim / Slip / Split)
# --------------------------------------------------------------------------


def _four_second_clip(*, clip_id: str = "clip-1") -> Clip:
    return assemble_clip(
        clip_id=clip_id,
        name="Shot",
        at=_seconds(100),
        components=(
            _video("element-v"),
            _audio("element-a", "stream-a1"),
        ),
    )


def test_editor_trim_start_publishes_and_validates() -> None:
    project = _project()
    _media_track(project, clip=_four_second_clip())
    editor = project.edit_timeline("timeline-1")
    before = create_project_semantic_snapshot(project)

    trimmed = editor.trim_clip_start("clip-1", _seconds(101))

    assert trimmed.timeline_range == TimeRange(_seconds(101), _seconds(3))
    assert trimmed.video_elements[0].source_range == TimeRange(
        _seconds(1), _seconds(3)
    )
    assert create_project_semantic_snapshot(project).sha256 != before.sha256
    assert [element.id for element in project.timeline.get_clip("clip-1").elements] == [
        "element-v",
        "element-a",
    ]


def test_editor_trim_rejects_frame_misaligned_result_without_side_effect() -> None:
    project = _project()
    _media_track(project, clip=_four_second_clip())
    editor = project.edit_timeline("timeline-1")
    before = create_project_semantic_snapshot(project)

    with pytest.raises(CoreError) as error:
        editor.trim_clip_start("clip-1", _seconds(Fraction(203, 2)))

    assert error.value.code is ErrorCode.FRAME_MISALIGNED
    assert create_project_semantic_snapshot(project).sha256 == before.sha256
    assert project.timeline.get_clip("clip-1").timeline_range == TimeRange(
        _seconds(100), _seconds(4)
    )


def test_editor_slip_changes_only_the_source_window() -> None:
    project = _project()
    _media_track(project, clip=_four_second_clip())
    editor = project.edit_timeline("timeline-1")

    slipped = editor.slip_clip("clip-1", _seconds(2))

    assert slipped.timeline_range == TimeRange(_seconds(100), _seconds(4))
    assert slipped.video_elements[0].source_range == TimeRange(
        _seconds(2), _seconds(4)
    )
    assert slipped.audio_elements[0].source_range == TimeRange(
        _seconds(2), _seconds(4)
    )
    assert project.timeline.get_clip("clip-1").timeline_range == TimeRange(
        _seconds(100), _seconds(4)
    )


def test_editor_slip_beyond_the_stream_is_rejected_without_side_effect() -> None:
    project = _project()
    _media_track(project, clip=_four_second_clip())
    editor = project.edit_timeline("timeline-1")
    before = create_project_semantic_snapshot(project)

    # Streams are 20s long; 0..4 +18 ends at 22s.
    with pytest.raises(CoreError) as error:
        editor.slip_clip("clip-1", _seconds(18))

    assert error.value.code is ErrorCode.SOURCE_OUT_OF_BOUNDS
    assert create_project_semantic_snapshot(project).sha256 == before.sha256


def test_editor_slip_before_the_stream_start_is_rejected() -> None:
    project = _project()
    _media_track(project, clip=_four_second_clip())
    editor = project.edit_timeline("timeline-1")
    before = create_project_semantic_snapshot(project)

    with pytest.raises(CoreError) as error:
        editor.slip_clip("clip-1", _seconds(-1))

    assert error.value.code is ErrorCode.INVALID_TIME_RANGE
    assert create_project_semantic_snapshot(project).sha256 == before.sha256


def test_editor_split_creates_two_clips_in_one_commit() -> None:
    project = _project()
    _media_track(project, clip=_four_second_clip())
    editor = project.edit_timeline("timeline-1")

    left, right = editor.split_clip(
        "clip-1",
        _seconds(102),
        new_clip_id="clip-2",
        new_element_ids=("element-v2", "element-a2"),
    )

    assert left.id == "clip-1"
    assert right.id == "clip-2"
    assert [item.id for item in project.timeline.get_track("track-1").items] == [
        "clip-1",
        "clip-2",
    ]
    assert left.timeline_range == TimeRange(_seconds(100), _seconds(2))
    assert right.timeline_range == TimeRange(_seconds(102), _seconds(2))
    assert [element.id for element in right.elements] == [
        "element-v2",
        "element-a2",
    ]
    assert right.primary_element_id == "element-v2"
    assert right.video_elements[0].source_range == TimeRange(
        _seconds(2), _seconds(2)
    )
    # One state change, still valid as a whole.
    project.validate()


def test_editor_split_rejects_duplicate_result_clip_id() -> None:
    project = _project()
    _media_track(project, clip=_four_second_clip())
    editor = project.edit_timeline("timeline-1")
    before = create_project_semantic_snapshot(project)

    with pytest.raises(CoreError) as error:
        editor.split_clip(
            "clip-1",
            _seconds(102),
            new_clip_id="clip-1",
            new_element_ids=("element-v2", "element-a2"),
        )

    assert error.value.code is ErrorCode.DUPLICATE_ID
    assert create_project_semantic_snapshot(project).sha256 == before.sha256


def test_locked_track_rejects_trim_slip_and_split() -> None:
    from movix.core._timeline import Track

    project = _project()
    _media_track(project, clip=_four_second_clip())
    source = project.timeline.get_track("track-1")
    project._replace_timeline(
        Timeline(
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
    before = create_project_semantic_snapshot(project)
    editor = project.edit_timeline("timeline-1")

    for call in (
        lambda: editor.trim_clip_start("clip-1", _seconds(101)),
        lambda: editor.trim_clip_end("clip-1", _seconds(103)),
        lambda: editor.slip_clip("clip-1", _seconds(1)),
        lambda: editor.split_clip(
            "clip-1",
            _seconds(102),
            new_clip_id="clip-2",
            new_element_ids=("element-v2", "element-a2"),
        ),
    ):
        with pytest.raises(CoreError) as error:
            call()
        assert error.value.code is ErrorCode.TRACK_LOCKED

    assert create_project_semantic_snapshot(project).sha256 == before.sha256

def _delayed_tail_clip(*, clip_id: str = "clip-1") -> Clip:
    """Video [0,4) plus an audio element ending flush at the container end."""

    return assemble_clip(
        clip_id=clip_id,
        name="Shot",
        at=_seconds(100),
        components=(
            _video("element-v"),
            PlacementComponent(
                "element-a",
                "asset-1",
                "stream-a1",
                ElementKind.AUDIO,
                TimeRange(_seconds(2), _seconds(2)),
            ),
        ),
    )


def test_editor_outward_trim_end_keeps_a_flush_audio_offset() -> None:
    project = _project()
    _media_track(project, clip=_delayed_tail_clip())
    editor = project.edit_timeline("timeline-1")

    trimmed = editor.trim_clip_end("clip-1", _seconds(106))

    assert trimmed.timeline_range == TimeRange(_seconds(100), _seconds(6))
    video, audio = trimmed.elements
    assert video.clip_range == TimeRange(_seconds(0), _seconds(6))
    assert audio.clip_range == TimeRange(_seconds(2), _seconds(4))
    # Source start is unchanged for the delayed element; its window grows.
    assert audio.source_range == TimeRange(_seconds(2), _seconds(4))
    assert project.timeline.get_clip("clip-1").timeline_range == TimeRange(
        _seconds(100), _seconds(6)
    )


def test_editor_outward_trim_end_without_handle_is_rejected() -> None:
    project = _project()
    _media_track(project, clip=_delayed_tail_clip())
    editor = project.edit_timeline("timeline-1")
    before = create_project_semantic_snapshot(project)

    # Streams are 20s long; 4s of content plus 17s of extension exceeds them.
    with pytest.raises(CoreError) as error:
        editor.trim_clip_end("clip-1", _seconds(121))

    assert error.value.code is ErrorCode.SOURCE_OUT_OF_BOUNDS
    assert create_project_semantic_snapshot(project).sha256 == before.sha256
    assert project.timeline.get_clip("clip-1").timeline_range == TimeRange(
        _seconds(100), _seconds(4)
    )

# --------------------------------------------------------------------------
# Slide / Ripple / Roll (track level, driven through the Core editor entry)
# --------------------------------------------------------------------------


def _clip_at(*, clip_id: str, prefix: str, start: int) -> Clip:
    return assemble_clip(
        clip_id=clip_id,
        name="Shot",
        at=_seconds(start),
        components=(
            _video(f"{prefix}-v"),
            _audio(f"{prefix}-a", "stream-a1"),
        ),
    )


def _three_clip_track_project() -> Project:
    """track-1: [100,104) [104,108) [108,112); track-2 sync clip [108,112)."""

    project = _project()
    editor = project.edit_timeline("timeline-1")
    editor.add_track(
        track_id="track-1", name="M1", kind=TrackKind.MEDIA
    )
    for clip_id, prefix, start in (
        ("clip-a", "a", 100),
        ("clip-b", "b", 104),
        ("clip-c", "c", 108),
    ):
        editor.insert_clip("track-1", _clip_at(clip_id=clip_id, prefix=prefix, start=start))
    editor.add_track(
        track_id="track-2",
        name="M2",
        kind=TrackKind.MEDIA,
        sync_locked=True,
    )
    editor.insert_clip(
        "track-2", _clip_at(clip_id="clip-d", prefix="d", start=108)
    )
    editor.set_main_media_track("track-1")
    return project


def test_slide_moves_the_clip_and_compensates_both_neighbours() -> None:
    project = _three_clip_track_project()
    editor = project.edit_timeline("timeline-1")
    track = project.timeline.get_track("track-1")
    total = track.duration

    moved = editor.slide_clip("clip-b", _seconds(1))

    assert moved.timeline_range == TimeRange(_seconds(105), _seconds(4))
    left = project.timeline.get_clip("clip-a")
    right = project.timeline.get_clip("clip-c")
    assert left.timeline_range == TimeRange(_seconds(100), _seconds(5))
    assert right.timeline_range == TimeRange(_seconds(109), _seconds(3))
    # The left neighbour grew into handle, the right one shrank.
    assert left.video_elements[0].source_range == TimeRange(
        _seconds(0), _seconds(5)
    )
    assert right.video_elements[0].clip_range == TimeRange(
        _seconds(0), _seconds(3)
    )
    assert right.video_elements[0].source_range == TimeRange(
        _seconds(1), _seconds(3)
    )
    # The Track's program duration is unchanged and untouched content stays put.
    assert project.timeline.get_track("track-1").duration == total
    assert project.timeline.get_clip("clip-d").timeline_range == TimeRange(
        _seconds(108), _seconds(4)
    )


def test_slide_requires_adjacent_neighbours_on_both_sides() -> None:
    project = _three_clip_track_project()
    editor = project.edit_timeline("timeline-1")
    before = create_project_semantic_snapshot(project)

    with pytest.raises(CoreError) as error:
        editor.slide_clip("clip-a", _seconds(1))

    assert error.value.code is ErrorCode.INVALID_OPERATION
    assert create_project_semantic_snapshot(project).sha256 == before.sha256


# --------------------------------------------------------------------------
# Ripple at Timeline zero and the existing lock-participation rule
# --------------------------------------------------------------------------


def _placed_clip(
    *,
    clip_id: str,
    prefix: str,
    at: int,
    asset_start: int,
    duration: int = 4,
    audio_asset_start: int | None = None,
    audio_duration: int | None = None,
) -> Clip:
    components = [
        PlacementComponent(
            f"{prefix}-v",
            "asset-1",
            "stream-v",
            ElementKind.VIDEO,
            TimeRange(_seconds(asset_start), _seconds(duration)),
        )
    ]
    if audio_asset_start is not None:
        components.append(
            PlacementComponent(
                f"{prefix}-a",
                "asset-1",
                "stream-a1",
                ElementKind.AUDIO,
                TimeRange(
                    _seconds(audio_asset_start),
                    _seconds(
                        duration if audio_duration is None else audio_duration
                    ),
                ),
            )
        )
    return assemble_clip(
        clip_id=clip_id,
        name="Shot",
        at=_seconds(at),
        components=tuple(components),
    )


def _ripple_zero_project(*, head_handle: bool = True) -> Project:
    """track-1: clip-a at [0,4), clip-b at [4,8)."""

    project = _project()
    editor = project.edit_timeline("timeline-1")
    editor.add_track(
        track_id="track-1", name="M1", kind=TrackKind.MEDIA
    )
    editor.insert_clip(
        "track-1",
        _placed_clip(
            clip_id="clip-a",
            prefix="a",
            at=0,
            asset_start=2 if head_handle else 0,
        ),
    )
    editor.insert_clip(
        "track-1",
        _placed_clip(clip_id="clip-b", prefix="b", at=4, asset_start=0),
    )
    editor.set_main_media_track("track-1")
    return project


def _add_secondary_track(
    project: Project,
    *,
    items: tuple[Clip, ...] = (),
) -> None:
    editor = project.edit_timeline("timeline-1")
    editor.add_track(
        track_id="track-2",
        name="M2",
        kind=TrackKind.MEDIA,
        sync_locked=True,
    )
    for item in items:
        editor.insert_clip("track-2", item)


def _lock_track(project: Project, track_id: str) -> None:
    from movix.core._timeline import Track

    project._replace_timeline(
        Timeline(
            project.timeline.id,
            project.timeline.name,
            tuple(
                Track(
                    track.id,
                    track.name,
                    track.kind,
                    track.items,
                    track.metadata,
                    locked=track.id == track_id or track.locked,
                    sync_locked=track.sync_locked,
                    muted=track.muted,
                    soloed=track.soloed,
                )
                for track in project.timeline.tracks
            ),
            project.timeline.metadata,
        )
    )


def test_ripple_start_restores_leftward_at_timeline_zero() -> None:
    project = _ripple_zero_project()
    editor = project.edit_timeline("timeline-1")

    trimmed = editor.ripple_trim_clip_start("clip-a", _seconds(1))

    # The container start never moves; only the content head advanced.
    assert trimmed.timeline_range == TimeRange(_seconds(0), _seconds(3))
    assert trimmed.video_elements[0].source_range == TimeRange(
        _seconds(3), _seconds(3)
    )
    assert project.timeline.get_clip("clip-b").timeline_range == TimeRange(
        _seconds(3), _seconds(4)
    )

    # ``new_start`` is the in-point edit against the current start, so -1 means
    # "restore one second leftward" while the container stays at zero.
    restored = editor.ripple_trim_clip_start("clip-a", _seconds(-1))

    assert restored.timeline_range == TimeRange(_seconds(0), _seconds(4))
    assert restored.video_elements[0].source_range == TimeRange(
        _seconds(2), _seconds(4)
    )
    assert project.timeline.get_clip("clip-b").timeline_range == TimeRange(
        _seconds(4), _seconds(4)
    )


def test_ripple_start_at_zero_without_handle_is_rejected_atomically() -> None:
    project = _ripple_zero_project(head_handle=False)
    editor = project.edit_timeline("timeline-1")
    before = create_project_semantic_snapshot(project)

    # source is [0,4): restoring leftward needs one second of handle.
    with pytest.raises(CoreError) as error:
        editor.ripple_trim_clip_start("clip-a", _seconds(-1))

    assert error.value.code is ErrorCode.INVALID_TIME_RANGE
    assert create_project_semantic_snapshot(project).sha256 == before.sha256
    assert project.timeline.get_clip("clip-a").timeline_range == TimeRange(
        _seconds(0), _seconds(4)
    )
    assert project.timeline.get_clip("clip-b").timeline_range == TimeRange(
        _seconds(4), _seconds(4)
    )


def test_ripple_start_maps_delayed_and_short_elements() -> None:
    project = _project()
    editor = project.edit_timeline("timeline-1")
    editor.add_track(
        track_id="track-1", name="M1", kind=TrackKind.MEDIA
    )
    editor.insert_clip(
        "track-1",
        _placed_clip(
            clip_id="clip-a",
            prefix="a",
            at=0,
            asset_start=2,
            audio_asset_start=3,
            audio_duration=2,
        ),
    )
    editor.insert_clip(
        "track-1",
        _placed_clip(clip_id="clip-b", prefix="b", at=4, asset_start=0),
    )
    editor.set_main_media_track("track-1")

    trimmed = editor.ripple_trim_clip_start("clip-a", _seconds(1))

    assert trimmed.timeline_range == TimeRange(_seconds(0), _seconds(3))
    video, audio = trimmed.elements
    # The delayed short audio sat at absolute [1,3); after the head trim it
    # starts at the container origin and keeps its source window.
    assert audio.clip_range == TimeRange(_seconds(0), _seconds(2))
    assert audio.source_range == TimeRange(_seconds(3), _seconds(2))
    assert video.clip_range == TimeRange(_seconds(0), _seconds(3))
    assert video.source_range == TimeRange(_seconds(3), _seconds(3))
    assert project.timeline.get_clip("clip-b").timeline_range == TimeRange(
        _seconds(3), _seconds(4)
    )

    restored = editor.ripple_trim_clip_start("clip-a", _seconds(-1))

    # The now-flush audio follows the origin and consumes handle (reverse trim
    # is not Undo), while the video mapping is restored exactly.
    restored_video, restored_audio = restored.elements
    assert restored_video.source_range == TimeRange(_seconds(2), _seconds(4))
    assert restored_audio.clip_range == TimeRange(_seconds(0), _seconds(3))
    assert restored_audio.source_range == TimeRange(_seconds(2), _seconds(3))
    assert project.timeline.get_clip("clip-b").timeline_range == TimeRange(
        _seconds(4), _seconds(4)
    )


def test_ripple_locked_secondary_track_participation_rule() -> None:
    # Locked but empty: nothing to shift, so it is not a blocker.
    empty_project = _ripple_zero_project()
    _add_secondary_track(empty_project)
    _lock_track(empty_project, "track-2")
    empty_editor = empty_project.edit_timeline("timeline-1")
    empty_editor.ripple_trim_clip_start(
        "clip-a",
        _seconds(1),
        sync_locked_track_ids=("track-2",),
    )
    assert empty_project.timeline.get_clip("clip-b").timeline_range == TimeRange(
        _seconds(3), _seconds(4)
    )

    # Locked with content only before the threshold: allowed.
    before_project = _ripple_zero_project()
    _add_secondary_track(
        before_project,
        items=(_placed_clip(clip_id="clip-x", prefix="x", at=0, asset_start=0),),
    )
    _lock_track(before_project, "track-2")
    before_editor = before_project.edit_timeline("timeline-1")
    before_editor.ripple_trim_clip_start(
        "clip-a",
        _seconds(1),
        sync_locked_track_ids=("track-2",),
    )
    assert before_project.timeline.get_clip("clip-x").timeline_range == TimeRange(
        _seconds(0), _seconds(4)
    )

    # Locked with content at/after the threshold: rejected with zero side effect.
    after_project = _ripple_zero_project()
    _add_secondary_track(
        after_project,
        items=(_placed_clip(clip_id="clip-y", prefix="y", at=4, asset_start=0),),
    )
    _lock_track(after_project, "track-2")
    before_snapshot = create_project_semantic_snapshot(after_project)
    after_editor = after_project.edit_timeline("timeline-1")

    with pytest.raises(CoreError) as error:
        after_editor.ripple_trim_clip_start(
            "clip-a",
            _seconds(1),
            sync_locked_track_ids=("track-2",),
        )

    assert error.value.code is ErrorCode.TRACK_LOCKED
    assert create_project_semantic_snapshot(after_project).sha256 == (
        before_snapshot.sha256
    )
    assert after_project.timeline.get_clip("clip-y").timeline_range == TimeRange(
        _seconds(4), _seconds(4)
    )


def test_ripple_rejects_a_locked_primary_track() -> None:
    project = _ripple_zero_project()
    _lock_track(project, "track-1")
    before = create_project_semantic_snapshot(project)
    editor = project.edit_timeline("timeline-1")

    with pytest.raises(CoreError) as error:
        editor.ripple_trim_clip_start("clip-a", _seconds(1))

    assert error.value.code is ErrorCode.TRACK_LOCKED
    assert create_project_semantic_snapshot(project).sha256 == before.sha256


def test_slide_beyond_the_neighbours_reach_is_rejected() -> None:
    project = _three_clip_track_project()
    editor = project.edit_timeline("timeline-1")
    before = create_project_semantic_snapshot(project)

    # A 18s slide would push the right neighbour's new start past its own end,
    # which the shared Trim algebra rejects before anything is published.
    with pytest.raises(CoreError) as error:
        editor.slide_clip("clip-b", _seconds(18))

    assert error.value.code is ErrorCode.INVALID_TIME_RANGE
    assert create_project_semantic_snapshot(project).sha256 == before.sha256


def test_ripple_trim_start_shifts_downstream_and_sync_locked_tracks() -> None:
    project = _three_clip_track_project()
    editor = project.edit_timeline("timeline-1")

    trimmed = editor.ripple_trim_clip_start(
        "clip-b",
        _seconds(105),
        sync_locked_track_ids=("track-2",),
    )

    # Head trim: the Clip keeps its start and becomes shorter.
    assert trimmed.timeline_range == TimeRange(_seconds(104), _seconds(3))
    assert trimmed.video_elements[0].source_range == TimeRange(
        _seconds(1), _seconds(3)
    )
    # Downstream content on the Clip's Track and on the sync-locked Track closes
    # the gap by the same negative delta.
    assert project.timeline.get_clip("clip-c").timeline_range == TimeRange(
        _seconds(107), _seconds(4)
    )
    assert project.timeline.get_clip("clip-d").timeline_range == TimeRange(
        _seconds(107), _seconds(4)
    )
    assert project.timeline.get_clip("clip-a").timeline_range == TimeRange(
        _seconds(100), _seconds(4)
    )


def test_ripple_trim_end_shifts_downstream_by_the_same_delta() -> None:
    project = _three_clip_track_project()
    editor = project.edit_timeline("timeline-1")

    trimmed = editor.ripple_trim_clip_end(
        "clip-b",
        _seconds(109),
        sync_locked_track_ids=("track-2",),
    )

    assert trimmed.timeline_range == TimeRange(_seconds(104), _seconds(5))
    assert project.timeline.get_clip("clip-c").timeline_range == TimeRange(
        _seconds(109), _seconds(4)
    )
    assert project.timeline.get_clip("clip-d").timeline_range == TimeRange(
        _seconds(109), _seconds(4)
    )


def test_ripple_leaves_non_participating_tracks_untouched() -> None:
    project = _three_clip_track_project()
    editor = project.edit_timeline("timeline-1")

    editor.ripple_trim_clip_start("clip-b", _seconds(105))

    assert project.timeline.get_clip("clip-c").timeline_range == TimeRange(
        _seconds(107), _seconds(4)
    )
    assert project.timeline.get_clip("clip-d").timeline_range == TimeRange(
        _seconds(108), _seconds(4)
    )


def test_ripple_rejects_a_locked_participant_without_side_effect() -> None:
    from movix.core._timeline import Track

    project = _three_clip_track_project()
    editor = project.edit_timeline("timeline-1")
    secondary = project.timeline.get_track("track-2")
    project._replace_timeline(
        Timeline(
            project.timeline.id,
            project.timeline.name,
            tuple(
                Track(
                    secondary.id,
                    secondary.name,
                    secondary.kind,
                    secondary.items,
                    secondary.metadata,
                    locked=True,
                    sync_locked=secondary.sync_locked,
                    muted=secondary.muted,
                    soloed=secondary.soloed,
                )
                if track.id == secondary.id
                else track
                for track in project.timeline.tracks
            ),
            project.timeline.metadata,
        )
    )
    before = create_project_semantic_snapshot(project)

    with pytest.raises(CoreError) as error:
        editor.ripple_trim_clip_start(
            "clip-b",
            _seconds(105),
            sync_locked_track_ids=("track-2",),
        )

    assert error.value.code is ErrorCode.TRACK_LOCKED
    assert create_project_semantic_snapshot(project).sha256 == before.sha256


def test_roll_trim_moves_the_seam_and_keeps_the_other_content() -> None:
    project = _three_clip_track_project()
    editor = project.edit_timeline("timeline-1")

    left, right = editor.roll_trim("clip-a", _seconds(105))

    assert left.timeline_range == TimeRange(_seconds(100), _seconds(5))
    assert right.timeline_range == TimeRange(_seconds(105), _seconds(3))
    assert left.video_elements[0].source_range == TimeRange(
        _seconds(0), _seconds(5)
    )
    assert right.video_elements[0].source_range == TimeRange(
        _seconds(1), _seconds(3)
    )
    # Only the two members of the seam changed.
    assert project.timeline.get_clip("clip-c").timeline_range == TimeRange(
        _seconds(108), _seconds(4)
    )
    assert project.timeline.get_track("track-1").duration == _seconds(112)


def test_roll_trim_rejects_an_out_of_range_seam() -> None:
    project = _three_clip_track_project()
    editor = project.edit_timeline("timeline-1")
    before = create_project_semantic_snapshot(project)

    for seam in (_seconds(100), _seconds(108)):
        with pytest.raises(CoreError) as error:
            editor.roll_trim("clip-a", seam)
        assert error.value.code is ErrorCode.INVALID_TIME_RANGE

    assert create_project_semantic_snapshot(project).sha256 == before.sha256


def test_roll_trim_requires_an_adjacent_right_neighbour() -> None:
    project = _three_clip_track_project()
    editor = project.edit_timeline("timeline-1")
    before = create_project_semantic_snapshot(project)

    # clip-c is the last Clip on the Track: there is no shared seam to roll.
    with pytest.raises(CoreError) as error:
        editor.roll_trim("clip-c", _seconds(110))

    assert error.value.code is ErrorCode.INVALID_OPERATION
    assert create_project_semantic_snapshot(project).sha256 == before.sha256


def test_locked_track_rejects_slide_ripple_and_roll() -> None:
    from movix.core._timeline import Track

    project = _three_clip_track_project()
    primary = project.timeline.get_track("track-1")
    project._replace_timeline(
        Timeline(
            project.timeline.id,
            project.timeline.name,
            tuple(
                Track(
                    primary.id,
                    primary.name,
                    primary.kind,
                    primary.items,
                    primary.metadata,
                    locked=True,
                    sync_locked=primary.sync_locked,
                    muted=primary.muted,
                    soloed=primary.soloed,
                )
                if track.id == primary.id
                else track
                for track in project.timeline.tracks
            ),
            project.timeline.metadata,
        )
    )
    before = create_project_semantic_snapshot(project)
    editor = project.edit_timeline("timeline-1")

    for call in (
        lambda: editor.slide_clip("clip-b", _seconds(1)),
        lambda: editor.ripple_trim_clip_start("clip-b", _seconds(105)),
        lambda: editor.ripple_trim_clip_end("clip-b", _seconds(109)),
        lambda: editor.roll_trim("clip-a", _seconds(105)),
    ):
        with pytest.raises(CoreError) as error:
            call()
        assert error.value.code is ErrorCode.TRACK_LOCKED

    assert create_project_semantic_snapshot(project).sha256 == before.sha256
