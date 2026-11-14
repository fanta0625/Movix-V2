"""Editing-level tests for the ``TE-REQ-017`` empty-Project cleanup.

A confirmed Clip delete that leaves the Project with no Clip at all must clear
every now-empty Track and the main Media Track identity in the same
``ProjectSession`` transaction, with one history entry. Undo restores the
Clips, Track set/order and main identity together; Redo clears again.

Migrated to the sole composite ``Clip -> Element`` model: a linked pair is one
Clip with two Elements, so deleting it deletes the whole container.
"""

from __future__ import annotations

from fractions import Fraction

import pytest

from movix.app import TimelineEditCoordinator
from movix.core import (
    AudioStream,
    ContainerStreamBinding,
    ElementKind,
    FrameRate,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    ProgramCanvas,
    ProgramSettings,
    Project,
    StreamKind,
    Time,
    TimeRange,
    TrackKind,
    VideoStream,
)
from movix.core._placement import PlacementComponent, assemble_clip
from movix.core._project_codec import project_from_bytes, project_to_bytes
from movix.editing import (
    DeleteClipEdit,
    ProjectEditStatus,
    SetMainMediaTrackEdit,
    SetTrackLockEdit,
)
from tests.app.test_track_add_remove import stage_session
from tests.core.support import insert_caption_track, insert_media_clip

RATE = FrameRate(30, 1)


def _seconds(value: int) -> Time:
    return Time.frames(value * 30, RATE)


def _make_project(*, caption: bool = True) -> Project:
    project = Project.create(
        name="Cleanup",
        sequence_name="Main",
        timeline_name="Timeline",
        program_settings=ProgramSettings(
            edit_rate=RATE,
            canvas=ProgramCanvas(1920, 1080, Fraction(1, 1)),
        ),
    )
    project.add_asset(
        asset_id="asset-1",
        name="Media",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            "/media/cleanup.mov",
        ),
        streams=(
            VideoStream(
                id="video-0",
                duration=_seconds(60),
                frame_rate=RATE,
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
            AudioStream(
                id="audio-0",
                duration=_seconds(60),
                sample_rate=48_000,
                binding=ContainerStreamBinding(1, StreamKind.AUDIO, 2),
            ),
        ),
        confirmed_stream_ids=("video-0", "audio-0"),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(name="V1", kind=TrackKind.MEDIA, track_id="track-v1")
    editor.add_track(name="A1", kind=TrackKind.MEDIA, track_id="track-a1")
    if caption:
        insert_caption_track(editor, track_id="track-s1", name="S1")
    return project


def _insert_media(project, *, clip_id, stream_id="video-0", track_id="track-v1") -> None:
    editor = project.edit_timeline(project.timeline.id)
    insert_media_clip(
        editor,
        project,
        track_id=track_id,
        clip_id=clip_id,
        asset_id="asset-1",
        stream_id=stream_id,
        at=_seconds(0),
        source_range=TimeRange(_seconds(0), _seconds(3)),
    )


def _insert_linked_pair(project, *, clip_id: str) -> None:
    editor = project.edit_timeline(project.timeline.id)
    clip = assemble_clip(
        clip_id=clip_id,
        name=clip_id,
        at=_seconds(0),
        components=(
            PlacementComponent(
                f"{clip_id}-v",
                "asset-1",
                "video-0",
                ElementKind.VIDEO,
                TimeRange(_seconds(0), _seconds(3)),
                stream_duration=_seconds(60),
            ),
            PlacementComponent(
                f"{clip_id}-a",
                "asset-1",
                "audio-0",
                ElementKind.AUDIO,
                TimeRange(_seconds(0), _seconds(3)),
                stream_duration=_seconds(60),
            ),
        ),
    )
    editor.insert_clip("track-v1", clip)


def _delete(project: Project, clip_id: str):
    _request, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)
    result = coordinator.execute(
        DeleteClipEdit(clip_id),
        name="Delete selected clips",
    )
    return coordinator, session, result


def test_delete_last_linked_pair_clears_all_tracks_and_main_identity() -> None:
    project = _make_project()
    _insert_linked_pair(project, clip_id="video-clip")
    project.edit_timeline(project.timeline.id).set_main_media_track("track-v1")

    coordinator, session, result = _delete(project, "video-clip")
    assert result.status is ProjectEditStatus.COMMITTED
    after = coordinator.observe().project
    assert after.timeline.tracks == ()
    assert after.sequence.main_media_track_id is None
    assert result.observation.history.entry_count == 1

    undo = session.editing.undo(expected=session.editing.observe().version)
    assert undo.status is ProjectEditStatus.COMMITTED
    restored = coordinator.observe().project
    assert [track.id for track in restored.timeline.tracks] == [
        "track-v1",
        "track-a1",
        "track-s1",
    ]
    assert restored.sequence.main_media_track_id == "track-v1"
    restored_clip = restored.timeline.get_track("track-v1").items[0]
    assert restored_clip.id == "video-clip"
    assert [element.id for element in restored_clip.elements] == [
        "video-clip-v",
        "video-clip-a",
    ]

    redo = session.editing.redo(expected=session.editing.observe().version)
    assert redo.status is ProjectEditStatus.COMMITTED
    redone = coordinator.observe().project
    assert redone.timeline.tracks == ()
    assert redone.sequence.main_media_track_id is None


def test_delete_last_video_clip_clears_empty_audio_and_caption_tracks() -> None:
    project = _make_project()
    _insert_media(project, clip_id="video-clip")
    project.edit_timeline(project.timeline.id).set_main_media_track("track-v1")

    coordinator, _session, result = _delete(project, "video-clip")
    assert result.status is ProjectEditStatus.COMMITTED
    after = coordinator.observe().project
    assert after.timeline.tracks == ()
    assert after.sequence.main_media_track_id is None


def test_delete_last_audio_clip_clears_all_tracks() -> None:
    project = _make_project()
    _insert_media(project, clip_id="audio-clip", stream_id="audio-0", track_id="track-a1")

    coordinator, _session, result = _delete(project, "audio-clip")
    assert result.status is ProjectEditStatus.COMMITTED
    after = coordinator.observe().project
    assert after.timeline.tracks == ()
    assert after.sequence.main_media_track_id is None


def test_delete_with_remaining_clips_keeps_content_tracks_and_empty_tracks() -> None:
    project = _make_project()
    editor = project.edit_timeline(project.timeline.id)
    for clip_id, start in (("clip-a", 0), ("clip-b", 3)):
        insert_media_clip(
            editor,
            project,
            track_id="track-v1",
            clip_id=clip_id,
            asset_id="asset-1",
            stream_id="video-0",
            at=_seconds(start),
            source_range=TimeRange(_seconds(0), _seconds(3)),
        )
    editor.set_main_media_track("track-v1")

    coordinator, _session, result = _delete(project, "clip-a")
    assert result.status is ProjectEditStatus.COMMITTED
    after = coordinator.observe().project
    assert [track.id for track in after.timeline.tracks] == [
        "track-v1",
        "track-a1",
        "track-s1",
    ]
    assert [item.id for item in after.timeline.get_track("track-v1").items] == [
        "clip-b"
    ]
    assert after.sequence.main_media_track_id == "track-v1"


def test_delete_locked_clip_is_rejected_with_zero_side_effect() -> None:
    project = _make_project()
    _insert_media(project, clip_id="video-clip")
    project.edit_timeline(project.timeline.id).set_main_media_track("track-v1")

    _request, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)
    locked = coordinator.execute(
        SetTrackLockEdit("track-v1", True),
        name="Lock track",
    )
    assert locked.status is ProjectEditStatus.COMMITTED

    result = coordinator.execute(
        DeleteClipEdit("video-clip"),
        name="Delete selected clips",
    )
    assert result.status is ProjectEditStatus.REJECTED
    after = coordinator.observe().project
    assert [track.id for track in after.timeline.tracks] == [
        "track-v1",
        "track-a1",
        "track-s1",
    ]
    assert after.timeline.get_track("track-v1").items[0].id == "video-clip"
    assert session.editing.observe().history.entry_count == 1


def test_set_main_track_then_delete_clears_identity() -> None:
    """The main identity is cleared with the Tracks even when set explicitly."""

    project = _make_project(caption=False)
    _insert_media(project, clip_id="video-clip")

    _request, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)
    designated = coordinator.execute(
        SetMainMediaTrackEdit("track-v1"),
        name="Set main track",
    )
    assert designated.status is ProjectEditStatus.COMMITTED
    assert (
        coordinator.observe().project.sequence.main_media_track_id == "track-v1"
    )

    result = coordinator.execute(
        DeleteClipEdit("video-clip"),
        name="Delete selected clips",
    )
    assert result.status is ProjectEditStatus.COMMITTED
    after = coordinator.observe().project
    assert after.timeline.tracks == ()
    assert after.sequence.main_media_track_id is None


def test_delete_last_clip_also_clears_an_empty_locked_track() -> None:
    """``TE-REQ-017`` clears every empty Track, including an empty locked one.

    Only Tracks that still hold a Clip are protected; a lock on an empty,
    non-participating Track does not survive the empty-Project invariant, and
    Undo restores its identity, order and lock.
    """

    project = _make_project(caption=False)
    _insert_media(project, clip_id="video-clip")
    editor = project.edit_timeline(project.timeline.id)
    editor.set_main_media_track("track-v1")
    editor.set_track_locked("track-a1", True)

    coordinator, session, result = _delete(project, "video-clip")
    assert result.status is ProjectEditStatus.COMMITTED
    assert coordinator.observe().project.timeline.tracks == ()

    undo = session.editing.undo(expected=session.editing.observe().version)
    assert undo.status is ProjectEditStatus.COMMITTED
    restored = coordinator.observe().project.timeline
    assert [track.id for track in restored.tracks] == ["track-v1", "track-a1"]
    assert restored.get_track("track-a1").locked is True
    assert restored.get_track("track-v1").items[0].id == "video-clip"


def test_cleared_tracks_survive_save_and_reopen() -> None:
    from movix.core import ProjectDocumentContext

    project = _make_project()
    _insert_media(project, clip_id="video-clip")
    project.edit_timeline(project.timeline.id).set_main_media_track("track-v1")

    coordinator, session, result = _delete(project, "video-clip")
    assert result.status is ProjectEditStatus.COMMITTED
    cleared = coordinator.observe().project

    context = ProjectDocumentContext(
        MediaPathFlavor.POSIX, "/media/cleanup.movix.json"
    )
    reloaded = project_from_bytes(
        project_to_bytes(cleared, target_context=context),
        source_context=context,
    )
    assert reloaded.timeline.tracks == ()
    assert reloaded.sequence.main_media_track_id is None

    undo = session.editing.undo(expected=session.editing.observe().version)
    assert undo.status is ProjectEditStatus.COMMITTED
    restored = coordinator.observe().project
    restored_reload = project_from_bytes(
        project_to_bytes(restored, target_context=context),
        source_context=context,
    )
    assert [track.id for track in restored_reload.timeline.tracks] == [
        "track-v1",
        "track-a1",
        "track-s1",
    ]
    assert restored_reload.sequence.main_media_track_id == "track-v1"


def test_delete_missing_clip_fails_without_side_effect() -> None:
    project = _make_project()
    _request, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)
    result = coordinator.execute(
        DeleteClipEdit("does-not-exist"),
        name="Delete selected clips",
    )
    assert result.status is ProjectEditStatus.REJECTED
    after = coordinator.observe().project
    assert [track.id for track in after.timeline.tracks] == [
        "track-v1",
        "track-a1",
        "track-s1",
    ]
    assert session.editing.observe().history.entry_count == 0


def _caption_cue(cue_id: str = "cue-1") -> object:
    from movix.core import CaptionCue

    return CaptionCue(
        cue_id,
        "hello",
        TimeRange(_seconds(0), _seconds(2)),
    )


def test_delete_last_clip_keeps_a_caption_track_that_owns_cues() -> None:
    """A Caption Track with cues is not empty, so the cleanup keeps it.

    ``TE-REQ-017`` clears the *empty* Tracks of an emptied Timeline. A Caption
    Track that still owns cues (or a Graphics Track that still owns objects) is
    not empty: the delete must neither fail on it nor silently discard user
    content. The Media Track and the main Media identity are still cleared in
    the same history entry, and Undo restores everything.
    """

    from tests.core.support import make_caption_track

    project = _make_project(caption=False)
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(
        track_id="track-s1",
        name="S1",
        kind=TrackKind.CAPTION,
        caption=make_caption_track(cues=(_caption_cue(),)),
    )
    editor.set_main_media_track("track-v1")
    _insert_media(project, clip_id="video-clip")

    coordinator, session, result = _delete(project, "video-clip")
    assert result.status is ProjectEditStatus.COMMITTED
    after = coordinator.observe().project
    assert [track.id for track in after.timeline.tracks] == ["track-s1"]
    assert [cue.id for cue in after.timeline.get_track("track-s1").caption_cues] == [
        "cue-1"
    ]
    assert after.sequence.main_media_track_id is None
    assert session.editing.observe().history.entry_count == 1

    undo = session.editing.undo(expected=session.editing.observe().version)
    assert undo.status is ProjectEditStatus.COMMITTED
    restored = coordinator.observe().project
    assert [track.id for track in restored.timeline.tracks] == [
        "track-v1",
        "track-a1",
        "track-s1",
    ]
    assert restored.sequence.main_media_track_id == "track-v1"
    assert restored.timeline.get_track("track-v1").items[0].id == "video-clip"


def test_delete_last_clip_keeps_a_graphics_track_that_owns_objects() -> None:
    """A Graphics Track with objects is not empty either."""

    from movix.core import (
        GraphicObject,
        GraphicsColor,
        GraphicsFade,
        GraphicsShapeStyle,
        GraphicsTrack,
    )

    project = _make_project(caption=False)
    project.edit_timeline(project.timeline.id).add_track(
        track_id="track-g1",
        name="G1",
        kind=TrackKind.GRAPHICS,
        graphics=GraphicsTrack(
            (
                GraphicObject(
                    "graphic-1",
                    TimeRange(_seconds(0), _seconds(2)),
                    GraphicsFade(),
                    GraphicsShapeStyle.solid(
                        GraphicsColor(10, 20, 30, 255), Fraction(1, 2)
                    ),
                ),
            )
        ),
    )
    _insert_media(project, clip_id="video-clip")
    project.edit_timeline(project.timeline.id).set_main_media_track("track-v1")

    coordinator, _session, result = _delete(project, "video-clip")
    assert result.status is ProjectEditStatus.COMMITTED
    after = coordinator.observe().project
    assert [track.id for track in after.timeline.tracks] == ["track-g1"]
    assert [
        item.id for item in after.timeline.get_track("track-g1").graphics_objects
    ] == ["graphic-1"]
    assert after.sequence.main_media_track_id is None


def test_delete_last_clip_clears_an_empty_main_caption_track() -> None:
    """An empty main Caption Track is removed and its identity cleared once."""

    project = _make_project()
    _insert_media(project, clip_id="video-clip")
    editor = project.edit_timeline(project.timeline.id)
    editor.set_main_media_track("track-v1")
    editor.set_main_caption_track("track-s1")

    coordinator, session, result = _delete(project, "video-clip")
    assert result.status is ProjectEditStatus.COMMITTED
    after = coordinator.observe().project
    assert after.timeline.tracks == ()
    assert after.sequence.main_media_track_id is None
    assert after.sequence.main_caption_track_id is None

    undo = session.editing.undo(expected=session.editing.observe().version)
    assert undo.status is ProjectEditStatus.COMMITTED
    restored = coordinator.observe().project
    assert [track.id for track in restored.timeline.tracks] == [
        "track-v1",
        "track-a1",
        "track-s1",
    ]
    assert restored.sequence.main_caption_track_id == "track-s1"


@pytest.mark.parametrize("deleted_track", ["track-v1", "track-a1"])
def test_delete_emptied_track_with_other_clips_is_atomic(
    deleted_track: str,
) -> None:
    project = _make_project()
    _insert_media(project, clip_id="video-clip")
    _insert_media(
        project,
        clip_id="audio-clip",
        stream_id="audio-0",
        track_id="track-a1",
    )
    project.edit_timeline(project.timeline.id).set_main_media_track("track-v1")
    clip_id = "video-clip" if deleted_track == "track-v1" else "audio-clip"
    coordinator, session, result = _delete(project, clip_id)
    assert result.status is ProjectEditStatus.COMMITTED
    after = coordinator.observe().project
    remaining_ids = [
        track.id for track in project.timeline.tracks
        if track.id != deleted_track
    ]
    assert [track.id for track in after.timeline.tracks] == remaining_ids
    # An unrelated intentionally empty Caption Track is retained.
    assert after.timeline.get_track("track-s1").caption_cues == ()
    expected_main = None if deleted_track == "track-v1" else "track-v1"
    assert after.sequence.main_media_track_id == expected_main
    assert result.observation.history.entry_count == 1

    assert session.editing.undo(
        expected=session.editing.observe().version
    ).status is ProjectEditStatus.COMMITTED
    restored = coordinator.observe().project
    assert [track.id for track in restored.timeline.tracks] == [
        "track-v1", "track-a1", "track-s1",
    ]
    assert restored.sequence.main_media_track_id == "track-v1"
    assert restored.timeline.get_track(deleted_track).items[0].id == clip_id

    assert session.editing.redo(
        expected=session.editing.observe().version
    ).status is ProjectEditStatus.COMMITTED
    redone = coordinator.observe().project
    assert [track.id for track in redone.timeline.tracks] == remaining_ids
    assert redone.sequence.main_media_track_id == expected_main
