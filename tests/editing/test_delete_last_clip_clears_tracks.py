"""Editing-level tests for the ``TE-REQ-017`` empty-Project cleanup.

A confirmed Clip delete that leaves the Project with no Clip at all must clear
every now-empty Track and the main video Track identity in the same
``ProjectSession`` transaction, with one history entry. Undo restores the
Clips, links, Track set/order and main identity together; Redo clears again.
"""

from __future__ import annotations

from fractions import Fraction

from movix.app import TimelineEditCoordinator
from movix.core import (
    AudioStream,
    ContainerStreamBinding,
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
from movix.editing import (
    DeleteClipEdit,
    ProjectEditStatus,
    SetMainVideoTrackEdit,
    SetTrackLockEdit,
)
from tests.app.test_track_add_remove import stage_session


RATE = FrameRate(30, 1)


def _seconds(value: int) -> Time:
    return Time.frames(value * 30, RATE)


def _make_project(*, subtitle: bool = True) -> Project:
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
    editor.add_track(name="V1", kind=TrackKind.VIDEO, track_id="track-v1")
    editor.add_track(name="A1", kind=TrackKind.AUDIO, track_id="track-a1")
    if subtitle:
        editor.add_track(
            name="S1", kind=TrackKind.SUBTITLE, track_id="track-s1"
        )
    return project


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
    editor = project.edit_timeline(project.timeline.id)
    editor.insert_linked_av_clips(
        video_track_id="track-v1",
        audio_track_id="track-a1",
        asset_id="asset-1",
        video_stream_id="video-0",
        audio_stream_id="audio-0",
        at=_seconds(0),
        asset_source_range=TimeRange(_seconds(0), _seconds(3)),
        video_clip_id="video-clip",
        audio_clip_id="audio-clip",
        link_id="link-1",
    )
    editor.set_main_video_track("track-v1")

    coordinator, session, result = _delete(project, "video-clip")
    assert result.status is ProjectEditStatus.COMMITTED
    after = coordinator.observe().project
    assert after.timeline.tracks == ()
    assert after.sequence.main_video_track_id is None
    assert after.timeline.av_clip_links == ()
    assert result.observation.history.entry_count == 1

    undo = session.editing.undo(expected=session.editing.observe().version)
    assert undo.status is ProjectEditStatus.COMMITTED
    restored = coordinator.observe().project
    assert [track.id for track in restored.timeline.tracks] == [
        "track-v1",
        "track-a1",
        "track-s1",
    ]
    assert restored.sequence.main_video_track_id == "track-v1"
    assert restored.timeline.get_track("track-v1").items[0].id == "video-clip"
    assert restored.timeline.get_track("track-a1").items[0].id == "audio-clip"
    link = restored.timeline.find_av_clip_link_for_clip("video-clip")
    assert link is not None and link.id == "link-1"

    redo = session.editing.redo(expected=session.editing.observe().version)
    assert redo.status is ProjectEditStatus.COMMITTED
    redone = coordinator.observe().project
    assert redone.timeline.tracks == ()
    assert redone.sequence.main_video_track_id is None


def test_delete_last_video_clip_clears_empty_audio_and_subtitle_tracks() -> None:
    project = _make_project()
    editor = project.edit_timeline(project.timeline.id)
    editor.insert_media_clip(
        track_id="track-v1",
        asset_id="asset-1",
        stream_id="video-0",
        at=_seconds(0),
        source_range=TimeRange(_seconds(0), _seconds(3)),
        clip_id="video-clip",
    )
    editor.set_main_video_track("track-v1")

    coordinator, _session, result = _delete(project, "video-clip")
    assert result.status is ProjectEditStatus.COMMITTED
    after = coordinator.observe().project
    assert after.timeline.tracks == ()
    assert after.sequence.main_video_track_id is None


def test_delete_last_audio_clip_clears_all_tracks() -> None:
    project = _make_project()
    editor = project.edit_timeline(project.timeline.id)
    editor.insert_media_clip(
        track_id="track-a1",
        asset_id="asset-1",
        stream_id="audio-0",
        at=_seconds(0),
        source_range=TimeRange(_seconds(0), _seconds(3)),
        clip_id="audio-clip",
    )

    coordinator, _session, result = _delete(project, "audio-clip")
    assert result.status is ProjectEditStatus.COMMITTED
    after = coordinator.observe().project
    assert after.timeline.tracks == ()
    assert after.sequence.main_video_track_id is None


def test_delete_last_text_clip_clears_all_tracks() -> None:
    project = _make_project()
    editor = project.edit_timeline(project.timeline.id)
    editor.insert_text_clip(
        track_id="track-s1",
        text="caption",
        timeline_range=TimeRange(_seconds(0), _seconds(2)),
        clip_id="text-clip",
    )

    coordinator, _session, result = _delete(project, "text-clip")
    assert result.status is ProjectEditStatus.COMMITTED
    after = coordinator.observe().project
    assert after.timeline.tracks == ()


def test_delete_with_remaining_clips_keeps_content_tracks_and_empty_tracks() -> None:
    project = _make_project()
    editor = project.edit_timeline(project.timeline.id)
    for clip_id, start in (("clip-a", 0), ("clip-b", 3)):
        editor.insert_media_clip(
            track_id="track-v1",
            asset_id="asset-1",
            stream_id="video-0",
            at=_seconds(start),
            source_range=TimeRange(_seconds(0), _seconds(3)),
            clip_id=clip_id,
        )
    editor.set_main_video_track("track-v1")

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
    assert after.sequence.main_video_track_id == "track-v1"


def test_delete_locked_clip_is_rejected_with_zero_side_effect() -> None:
    project = _make_project()
    editor = project.edit_timeline(project.timeline.id)
    editor.insert_media_clip(
        track_id="track-v1",
        asset_id="asset-1",
        stream_id="video-0",
        at=_seconds(0),
        source_range=TimeRange(_seconds(0), _seconds(3)),
        clip_id="video-clip",
    )
    editor.set_main_video_track("track-v1")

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

    project = _make_project(subtitle=False)
    editor = project.edit_timeline(project.timeline.id)
    editor.insert_media_clip(
        track_id="track-v1",
        asset_id="asset-1",
        stream_id="video-0",
        at=_seconds(0),
        source_range=TimeRange(_seconds(0), _seconds(3)),
        clip_id="video-clip",
    )

    _request, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)
    designated = coordinator.execute(
        SetMainVideoTrackEdit("track-v1"),
        name="Set main track",
    )
    assert designated.status is ProjectEditStatus.COMMITTED
    assert (
        coordinator.observe().project.sequence.main_video_track_id == "track-v1"
    )

    result = coordinator.execute(
        DeleteClipEdit("video-clip"),
        name="Delete selected clips",
    )
    assert result.status is ProjectEditStatus.COMMITTED
    after = coordinator.observe().project
    assert after.timeline.tracks == ()
    assert after.sequence.main_video_track_id is None


def test_delete_last_clip_also_clears_an_empty_locked_track() -> None:
    """``TE-REQ-017`` clears every empty Track, including an empty locked one.

    Only Tracks that still hold a Clip are protected; a lock on an empty,
    non-participating Track does not survive the empty-Project invariant, and
    Undo restores its identity, order and lock.
    """

    project = _make_project(subtitle=False)
    editor = project.edit_timeline(project.timeline.id)
    editor.insert_media_clip(
        track_id="track-v1",
        asset_id="asset-1",
        stream_id="video-0",
        at=_seconds(0),
        source_range=TimeRange(_seconds(0), _seconds(3)),
        clip_id="video-clip",
    )
    editor.set_main_video_track("track-v1")
    editor.set_track_lock("track-a1", True)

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
    from movix.core import (
        ProjectDocumentContext,
        target_project_from_v04_bytes,
        target_project_to_v04_bytes,
    )

    project = _make_project()
    editor = project.edit_timeline(project.timeline.id)
    editor.insert_media_clip(
        track_id="track-v1",
        asset_id="asset-1",
        stream_id="video-0",
        at=_seconds(0),
        source_range=TimeRange(_seconds(0), _seconds(3)),
        clip_id="video-clip",
    )
    editor.set_main_video_track("track-v1")

    coordinator, session, result = _delete(project, "video-clip")
    assert result.status is ProjectEditStatus.COMMITTED
    cleared = coordinator.observe().project

    context = ProjectDocumentContext(
        MediaPathFlavor.POSIX, "/media/cleanup.movix.json"
    )
    reloaded = target_project_from_v04_bytes(
        target_project_to_v04_bytes(cleared, target_context=context),
        source_context=context,
    )
    assert reloaded.timeline.tracks == ()
    assert reloaded.sequence.main_video_track_id is None

    undo = session.editing.undo(expected=session.editing.observe().version)
    assert undo.status is ProjectEditStatus.COMMITTED
    restored = coordinator.observe().project
    restored_reload = target_project_from_v04_bytes(
        target_project_to_v04_bytes(restored, target_context=context),
        source_context=context,
    )
    assert [track.id for track in restored_reload.timeline.tracks] == [
        "track-v1",
        "track-a1",
        "track-s1",
    ]
    assert restored_reload.sequence.main_video_track_id == "track-v1"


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
