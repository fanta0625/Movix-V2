"""Semantic Qt tests for composite Clip mute / MEDIA Track mute / Track solo.

Migrated to the v0.5 composite model (ADR-0008): a ``MEDIA`` Track owns
``muted``/``soloed``, an ``AudioElement`` inside a composite Clip owns element
mute, and a ``SUBTITLE`` Track can never be muted or soloed. There is no
``AVClipLink`` and no hidden companion lane.

The suite drives the real Track action menu and Product > Edit menu through the
unique Qt Quick adapter and ``WorkspaceCommandRouter``, then checks the
persisted flags, the rendered header indicators, history/Undo/Redo,
Save/Reopen and the shared ``movix.program`` contribution filtering.
"""

from __future__ import annotations

from fractions import Fraction
import importlib.util
import os
from pathlib import Path
from uuid import uuid4

import pytest

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None,
    reason="PySide6 is not installed",
)

from movix.app import (  # noqa: E402
    CommandId,
    SaveWorkspaceProjectRequest,
    WorkspaceCommandInvocation,
)
from movix.core import (  # noqa: E402
    AudioStream,
    ContainerStreamBinding,
    FrameRate,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    ProgramCanvas,
    ProgramSettings,
    ProjectDocumentContext,
    StreamKind,
    Time,
    TimeRange,
    TrackKind,
    VideoStream,
)
from movix.core._clip import (  # noqa: E402
    AudioElement,
    Clip,
    ClipCompositing,
    SubtitleElement,
    VideoElement,
)
from movix.core import Project  # noqa: E402
from movix.core._project_codec import (  # noqa: E402
    project_to_bytes,
)
from movix.core._project_snapshot import (  # noqa: E402
    create_project_semantic_snapshot,
)
from movix.program import (  # noqa: E402
    ProgramInputCorrelation,
    evaluate_full_program,
)

_EDIT_RATE = FrameRate(25)


def _flavor() -> MediaPathFlavor:
    return MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX


def _base_project(name: str, path: Path) -> Project:
    project = Project.create(
        name=name,
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            edit_rate=_EDIT_RATE,
            canvas=ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
        ),
        project_id="project-mute",
        sequence_id="sequence-mute",
        timeline_id="timeline-mute",
    )
    project.add_asset(
        asset_id="asset-1",
        name="Clip media",
        semantic_media_target=LocalSemanticMediaTarget(
            _flavor(),
            str((path.parent / "clip.mov").resolve()).replace("\\", "/"),
        ),
        streams=(
            VideoStream(
                id="video-0",
                duration=Time.seconds(20),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
            AudioStream(
                id="audio-0",
                duration=Time.seconds(20),
                sample_rate=48_000,
                binding=ContainerStreamBinding(1, StreamKind.AUDIO, 2),
            ),
            AudioStream(
                id="audio-1",
                duration=Time.seconds(20),
                sample_rate=48_000,
                binding=ContainerStreamBinding(2, StreamKind.AUDIO, 3),
            ),
        ),
    )
    return project


def _local(duration: Time = Time.seconds(2)) -> TimeRange:
    return TimeRange(Time.zero(), duration)


def _av_clip(clip_id: str, *, start: Time = Time.seconds(1)) -> Clip:
    return Clip(
        id=clip_id,
        name=clip_id,
        timeline_range=TimeRange(start, Time.seconds(2)),
        elements=(
            VideoElement(
                f"{clip_id}-video",
                "asset-1",
                "video-0",
                _local(),
                _local(),
            ),
            AudioElement(
                f"{clip_id}-audio",
                "asset-1",
                "audio-0",
                _local(),
                _local(),
            ),
        ),
        primary_element_id=f"{clip_id}-video",
        compositing=ClipCompositing(),
    )


def _audio_only_clip(clip_id: str, *, start: Time = Time.seconds(1)) -> Clip:
    return Clip(
        id=clip_id,
        name=clip_id,
        timeline_range=TimeRange(start, Time.seconds(2)),
        elements=(
            AudioElement(
                f"{clip_id}-audio",
                "asset-1",
                "audio-1",
                _local(),
                _local(),
            ),
        ),
        primary_element_id=f"{clip_id}-audio",
    )


def _subtitle_clip(clip_id: str) -> Clip:
    return Clip(
        id=clip_id,
        name=clip_id,
        timeline_range=TimeRange(Time.seconds(1), Time.seconds(2)),
        elements=(SubtitleElement(f"{clip_id}-subtitle", "Cue", _local()),),
        primary_element_id=f"{clip_id}-subtitle",
    )


def _mute_project(
    path: Path,
    *,
    empty_track: bool = False,
    subtitle: bool = True,
) -> Path:
    project = _base_project("Mute Solo", path)
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(track_id="track-m1", name="M1", kind=TrackKind.MEDIA)
    editor.set_main_media_track("track-m1")
    editor.add_track(track_id="track-m2", name="M2", kind=TrackKind.MEDIA)
    if subtitle:
        editor.add_track(track_id="track-s1", name="S1", kind=TrackKind.SUBTITLE)
    if empty_track:
        editor.add_track(track_id="track-m3", name="M3", kind=TrackKind.MEDIA)
    editor.insert_clip("track-m1", _av_clip("clip-av"))
    editor.insert_clip("track-m2", _audio_only_clip("clip-a2"))
    if subtitle:
        editor.insert_clip("track-s1", _subtitle_clip("clip-s1"))
    return _write(path, project)


def _write(path: Path, project: Project) -> Path:
    context = ProjectDocumentContext(
        _flavor(),
        str(path.resolve()).replace("\\", "/"),
    )
    path.write_bytes(project_to_bytes(project, target_context=context))
    return path


def _current_session(window: object) -> object:
    state = window.workspace.observe()
    tab = next(tab for tab in state.tabs if tab.is_current)
    return window.workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )


def _track(session: object, track_id: str) -> object:
    return session.observe().project.timeline.get_track(track_id)


def _open(window: object, application: object, path: Path, *, min_tracks: int = 2):
    from tests.ui.support import WorkspaceDriver

    assert window.open_project(path) is not None
    window.resize(1_920, 1_080)
    window.show()
    application.processEvents()
    workspace = WorkspaceDriver(window, application=application)
    timeline = workspace.timeline()
    workspace.wait_for(
        lambda: timeline.visible_track_count() >= min_tracks,
        description="rendered tracks to appear",
        observe=timeline.visible_track_count,
    )
    return workspace, timeline, _current_session(window)


def _dispose(window: object, application: object) -> None:
    window.hide()
    window.deleteLater()
    application.processEvents()


def _full(project: Project):
    return evaluate_full_program(
        project,
        correlation=ProgramInputCorrelation(
            session_id="session-mute",
            project_id=project.id,
            sequence_id=project.sequence.id,
            graph_id=project.timeline.id,
            project_revision=1,
            project_snapshot=create_project_semantic_snapshot(project),
        ),
    )


def _audio_clip_ids(result) -> tuple[str, ...]:
    return tuple(
        sorted(
            {
                contribution.clip_id
                for segment in result.semantics.segments
                for contribution in segment.audio_contributions
            }
        )
    )


def _video_clip_ids(result) -> tuple[str, ...]:
    return tuple(
        sorted(
            {
                layer.clip_id
                for segment in result.semantics.segments
                for layer in segment.video_layers
            }
        )
    )


def test_media_track_mute_and_solo_indicators_and_history(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    path = _mute_project(tmp_path / "mix.movix", subtitle=False)
    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(window, qt_application, path)
        m1 = timeline.track_index("track-m1")
        m2 = timeline.track_index("track-m2")
        before_revision = session.observe().state.project_revision

        # 1. MEDIA Track mute is persistent and renders its header indicator.
        timeline.toggle_track_mute(m1)
        assert timeline.track_mute_active(m1) is True
        assert timeline.track_mute_indicator_visible(m1) is True
        after_mute = session.observe()
        assert after_mute.project.timeline.get_track("track-m1").muted is True
        assert after_mute.state.project_revision == before_revision + 1
        assert after_mute.editing.history.entry_count == 1

        # 2. A different MEDIA Track solo filters this one and shows "filtered".
        timeline.toggle_track_solo(m2)
        assert timeline.track_solo_active(m2) is True
        assert timeline.track_solo_indicator_visible(m2) is True
        assert timeline.track_audio_solo_filtered(m1) is True
        after_solo = session.observe()
        assert after_solo.project.timeline.get_track("track-m2").soloed is True
        assert after_solo.editing.history.entry_count == 2

        # 3. Program filtering: only the soloed MEDIA Track's audio survives,
        #    while the muted/unsoloed Track's video contribution is untouched.
        result = _full(after_solo.project)
        assert _audio_clip_ids(result) == ("clip-a2",)
        assert _video_clip_ids(result) == ("clip-av",)

        # 4. Undo/Redo restore both flags.
        timeline.click_undo()
        assert timeline.track_solo_active(m2) is False
        assert _track(session, "track-m1").muted is True
        timeline.click_undo()
        assert timeline.track_mute_active(m1) is False
        assert session.observe().state.is_dirty is False
        timeline.click_redo()
        assert timeline.track_mute_active(m1) is True
        timeline.click_redo()
        assert timeline.track_solo_active(m2) is True

        # 5. Save/Reopen keeps the persisted Track flags.
        router = window._command_router
        target = router.snapshot().current_target
        assert target is not None
        save = router.dispatch(
            WorkspaceCommandInvocation(
                f"save-{uuid4().hex}",
                CommandId.DOCUMENT_SAVE,
                router.snapshot().workspace_revision,
                target=target,
                payload=SaveWorkspaceProjectRequest(
                    target.tab_id,
                    target.session_id,
                    target.expected_tab_revision,
                    target.expected_session_revision,
                    target.expected_project_revision,
                ),
            )
        )
        assert save.status.value == "executed"

        reopened_window = WorkspaceWindow()
        try:
            assert reopened_window.open_project(path) is not None
            reopened_window.resize(1_920, 1_080)
            reopened_window.show()
            qt_application.processEvents()
            reopened = _current_session(reopened_window).observe().project
            assert reopened.timeline.get_track("track-m1").muted is True
            assert reopened.timeline.get_track("track-m2").soloed is True
        finally:
            reopened_window.close()
    finally:
        _dispose(window, qt_application)


def test_empty_media_track_solo_filters_other_tracks(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    path = _mute_project(tmp_path / "empty.movix", empty_track=True, subtitle=False)
    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window, qt_application, path, min_tracks=3
        )
        m1 = timeline.track_index("track-m1")
        empty = timeline.track_index("track-m3")

        timeline.toggle_track_solo(empty)
        assert timeline.track_solo_active(empty) is True
        assert timeline.track_audio_solo_filtered(m1) is True
        assert session.observe().project.timeline.get_track("track-m3").soloed is True

        result = _full(session.observe().project)
        assert _audio_clip_ids(result) == ()
        # Video is never removed by audio solo filtering.
        assert _video_clip_ids(result) == ("clip-av",)
    finally:
        _dispose(window, qt_application)


def test_element_mute_via_product_edit_menu_mutes_only_audio(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    path = _mute_project(tmp_path / "clip_mute.movix", subtitle=False)
    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(window, qt_application, path)
        timeline.click_clip("clip-av")
        assert timeline.card_muted("clip-av") is False

        timeline.toggle_clip_mute()
        clip = session.observe().project.timeline.get_clip("clip-av")
        assert clip.element("clip-av-audio").muted is True
        video = clip.element("clip-av-video")
        assert not hasattr(video, "muted") or getattr(video, "muted", False) is False
        assert timeline.card_muted("clip-av") is True
        after = session.observe()
        assert after.editing.history.entry_count == 1

        result = _full(after.project)
        assert _audio_clip_ids(result) == ("clip-a2",)
        assert _video_clip_ids(result) == ("clip-av",)

        timeline.click_undo()
        assert timeline.card_muted("clip-av") is False
        assert session.observe().state.is_dirty is False
    finally:
        _dispose(window, qt_application)


def test_locked_media_track_rejects_mute_and_solo_without_side_effects(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    path = _mute_project(tmp_path / "locked.movix", subtitle=False)
    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(window, qt_application, path)
        m1 = timeline.track_index("track-m1")
        timeline.toggle_track_lock(m1)
        before = session.observe()
        assert before.project.timeline.get_track("track-m1").locked is True
        assert "toggle_mute" in timeline.track_action_names(m1)

        timeline.toggle_track_mute(m1)
        after_mute = session.observe()
        assert after_mute.project.timeline.get_track("track-m1").muted is False
        assert after_mute.state.project_revision == before.state.project_revision
        assert after_mute.editing.history.entry_count == (
            before.editing.history.entry_count
        )

        timeline.toggle_track_solo(m1)
        after_solo = session.observe()
        assert after_solo.project.timeline.get_track("track-m1").soloed is False
        assert after_solo.state.project_revision == before.state.project_revision
        assert create_project_semantic_snapshot(
            after_solo.project
        ) == create_project_semantic_snapshot(before.project)
    finally:
        _dispose(window, qt_application)


def test_subtitle_track_has_no_mute_or_solo_entry(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    path = _mute_project(tmp_path / "subtitle.movix")
    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(window, qt_application, path)
        subtitle = timeline.track_index("track-s1")
        actions = timeline.track_action_names(subtitle)
        assert "toggle_mute" not in actions
        assert "toggle_solo" not in actions
        track = _track(session, "track-s1")
        assert track.muted is False
        assert track.soloed is False
        assert timeline.track_mute_indicator_visible(subtitle) is False
        assert timeline.track_solo_indicator_visible(subtitle) is False
    finally:
        _dispose(window, qt_application)
