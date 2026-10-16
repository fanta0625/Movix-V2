"""Semantic Qt tests for the formal composite Detach product closure.

``TE-REQ-139``-``TE-REQ-155`` / ``TE-SC-056``-``TE-SC-062``: the target model is
``Timeline -> Track -> Clip -> Element`` with no ``AVClipLink`` and no hidden
companion Track. This suite drives the real ``WorkspaceWindow``, the unique
Widgets -> Qt Quick Timeline adapter and the unique ``WorkspaceCommandRouter``
through the Product > Edit "Detach All Elements" action and the per-Element card
right-click menu.

It locks down identity inheritance, the Core ``DetachPlacement``
mapping, Subtitle-only migration, independent editing of each result, one
history entry per Detach, Undo/Redo, selection and Save/Reopen, plus the
single-Element, locked, stale, empty/unknown/duplicate element id rejections
with zero side effects.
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
    DetachClipCommandPayload,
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

_EDIT_RATE = FrameRate(25)
_ONE_SECOND = TimeRange(Time.zero(), Time.seconds(1))


def _flavor() -> MediaPathFlavor:
    return MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX


def _project(
    path: Path,
    *,
    elements: tuple[str, ...] = ("video", "audio", "audio"),
    primary_element_id: str | None = None,
    locked: bool = False,
    subtitle_track: bool = False,
) -> Project:
    project = Project.create(
        name="Detach",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            _EDIT_RATE, ProgramCanvas(1_920, 1_080, Fraction(1, 1))
        ),
        project_id="project-detach",
        sequence_id="sequence-detach",
        timeline_id="timeline-detach",
    )
    project.add_asset(
        asset_id="asset-1",
        name="Camera",
        semantic_media_target=LocalSemanticMediaTarget(
            _flavor(),
            str((path.parent / "camera.mov").resolve()).replace("\\", "/"),
        ),
        streams=(
            VideoStream(
                "stream-v",
                Time.seconds(20),
                frame_rate=_EDIT_RATE,
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
            AudioStream(
                "stream-a1",
                Time.seconds(20),
                sample_rate=48_000,
                binding=ContainerStreamBinding(1, StreamKind.AUDIO, 2),
            ),
            AudioStream(
                "stream-a2",
                Time.seconds(20),
                sample_rate=48_000,
                binding=ContainerStreamBinding(2, StreamKind.AUDIO, 3),
            ),
        ),
        confirmed_stream_ids=("stream-v", "stream-a1", "stream-a2"),
    )
    editor = project.edit_timeline("timeline-detach")
    track_kind = (
        TrackKind.SUBTITLE
        if all(kind == "subtitle" for kind in elements)
        else TrackKind.MEDIA
    )
    editor.add_track(
        track_id="track-1",
        name="M1",
        kind=track_kind,
        sync_locked=False,
    )
    if track_kind is TrackKind.MEDIA:
        editor.set_main_media_track("track-1")
    if subtitle_track:
        editor.add_track(
            track_id="track-s1",
            name="S1",
            kind=TrackKind.SUBTITLE,
            sync_locked=False,
        )
    clip_elements = tuple(
        _element(kind, index) for index, kind in enumerate(elements)
    )
    resolved_primary = primary_element_id or clip_elements[0].id
    has_video = any(
        isinstance(element, VideoElement) for element in clip_elements
    )
    editor.insert_clip(
        "track-1",
        Clip(
            id="clip-1",
            name="Shot",
            timeline_range=TimeRange(Time.seconds(1), Time.seconds(2)),
            elements=clip_elements,
            primary_element_id=resolved_primary,
            compositing=ClipCompositing() if has_video else None,
        ),
    )
    if locked:
        editor.set_track_locked("track-1", True)
    return project


def _element(kind: str, index: int):
    local = TimeRange(Time.zero(), Time.seconds(2))
    source = TimeRange(Time.seconds(1), Time.seconds(2))
    if kind == "video":
        return VideoElement("el-video", "asset-1", "stream-v", source, local)
    if kind == "audio":
        return AudioElement(
            f"el-audio-{index}",
            "asset-1",
            "stream-a1" if index == 1 else "stream-a2",
            source,
            local,
        )
    return SubtitleElement("el-subtitle-1", "Cue 1", local)


def _write(path: Path, project: Project) -> Path:
    context = ProjectDocumentContext(
        _flavor(),
        str(path.resolve()).replace("\\", "/"),
    )
    path.write_bytes(project_to_bytes(project, target_context=context))
    return path


def _open(window: object, application: object, path: Path):
    from tests.ui.support import WorkspaceDriver

    assert window.open_project(path) is not None
    window.resize(1_920, 1_080)
    window.show()
    application.processEvents()
    workspace = WorkspaceDriver(window, application=application)
    timeline = workspace.timeline()
    workspace.wait_for(
        lambda: timeline.rendered_card_count() >= 1,
        description="rendered composite cards to appear",
        observe=timeline.rendered_card_count,
    )
    return workspace, timeline, _current_session(window)


def _dispose(window: object, application: object) -> None:
    window.hide()
    window.deleteLater()
    application.processEvents()


def _current_session(window: object) -> object:
    state = window.workspace.observe()
    tab = next(tab for tab in state.tabs if tab.is_current)
    return window.workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )


def _detach_action(window: object):
    action = window._actions["detach"]
    edit_menu = window._window_chrome.edit_menu
    assert action in edit_menu.actions()
    return action


def _clip_ids(project: Project) -> dict[str, Clip]:
    return {
        clip.id: clip
        for track in project.timeline.tracks
        for clip in track.items
    }


def _track_kind_for(project: Project, clip_id: str) -> TrackKind:
    return project.timeline.find_track_for_clip(clip_id).kind


def _router_selection(window: object) -> tuple[tuple[str, ...], str | None]:
    router = window._command_router
    target = router.snapshot().current_target
    assert target is not None
    projection = router._projection.tab_projection(target)
    assert projection is not None
    selection = projection.interaction.selection
    assert selection is not None
    return selection.selected_clip_ids, selection.primary_clip_id


def _assert_single_selection(
    window: object,
    timeline,
    clip_id: str,
) -> None:
    assert _router_selection(window) == ((clip_id,), clip_id)
    assert timeline.root._selected_clip_ids == (clip_id,)
    assert timeline.selected_card_tokens() == {
        timeline.card_key_for_clip(clip_id): frozenset({"selected", "primary"})
    }


def test_product_edit_detach_all_splits_every_element_once(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        path = _write(tmp_path / "detach-all.movix", _project(tmp_path))
        _, timeline, session = _open(window, qt_application, path)
        before = session.observe()
        assert len(before.project.timeline.get_clip("clip-1").elements) == 3
        assert len(timeline.rendered_card_keys()) == 1

        timeline.select_clip("clip-1")
        assert _detach_action(window).isEnabled()
        timeline.detach_from_product_menu()

        after = session.observe()
        project = after.project
        # Exactly one history entry; no double writer.
        assert after.editing.history.entry_count == 1
        assert after.editing.history.cursor == 1
        assert after.state.project_revision == before.state.project_revision + 1
        assert after.state.is_dirty is True

        clips = _clip_ids(project)
        assert len(clips) == 3
        # The primary's result inherits the original Clip ID and keeps its exact
        # timeline range; every other element becomes its own new Clip.
        original = clips["clip-1"]
        assert tuple(element.id for element in original.elements) == ("el-video",)
        assert original.primary_element_id == "el-video"
        moved = [clip for clip_id, clip in clips.items() if clip_id != "clip-1"]
        assert {clip.elements[0].id for clip in moved} == {
            "el-audio-1",
            "el-audio-2",
        }
        for clip in clips.values():
            assert clip.timeline_range == TimeRange(
                Time.seconds(1), Time.seconds(2)
            )

        # Three independently selectable cards; the primary keeps selection.
        assert len(timeline.rendered_card_keys()) == 3
        _assert_single_selection(window, timeline, "clip-1")
        for clip_id in clips:
            timeline.select_clip(clip_id)
            assert timeline.root._selected_clip_ids == (clip_id,)

        # Detach is now unavailable for the single-element Clip.
        timeline.select_clip("clip-1")
        assert _detach_action(window).isEnabled() is False
    finally:
        _dispose(window, qt_application)


def test_card_menu_partial_detach_uses_real_element_ids(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        path = _write(tmp_path / "partial.movix", _project(tmp_path))
        _, timeline, session = _open(window, qt_application, path)
        timeline.select_clip("clip-1")
        timeline.request_clip_detach_menu("clip-1")
        names = timeline.clip_detach_action_names()
        assert names == (
            "timelineDetachElement-el-video",
            "timelineDetachElement-el-audio-1",
            "timelineDetachElement-el-audio-2",
            "timelineDetachAll",
        )

        before = session.observe()
        timeline.click_clip_detach_action("timelineDetachElement-el-audio-1")

        after = session.observe()
        assert after.editing.history.entry_count == 1
        remaining = after.project.timeline.get_clip("clip-1")
        assert tuple(element.id for element in remaining.elements) == (
            "el-video",
            "el-audio-2",
        )
        assert remaining.primary_element_id == "el-video"
        moved = [
            clip
            for track in after.project.timeline.tracks
            for clip in track.items
            if clip.id != "clip-1"
        ]
        assert len(moved) == 1
        assert tuple(element.id for element in moved[0].elements) == (
            "el-audio-1",
        )
        assert moved[0].timeline_range == TimeRange(
            Time.seconds(1), Time.seconds(2)
        )
        assert len(timeline.rendered_card_keys()) == 2
        _assert_single_selection(window, timeline, "clip-1")
    finally:
        _dispose(window, qt_application)


@pytest.mark.parametrize(
    "primary_element_id",
    ("el-video", "el-audio-1", "el-audio-2"),
)
def test_detach_all_inherits_primary_identity(
    qt_application: object,
    tmp_path: Path,
    primary_element_id: str,
) -> None:
    """The primary Element's result keeps Clip ID and element identity."""

    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        project = _project(
            tmp_path,
            elements=("video", "audio", "audio"),
            primary_element_id=primary_element_id,
        )
        path = _write(tmp_path / f"primary-{primary_element_id}.movix", project)
        _, timeline, session = _open(window, qt_application, path)
        timeline.select_clip("clip-1")
        timeline.detach_from_product_menu()

        after = session.observe()
        clips = _clip_ids(after.project)
        inherited = clips["clip-1"]
        assert tuple(element.id for element in inherited.elements) == (
            primary_element_id,
        )
        assert inherited.primary_element_id == primary_element_id
        assert len(clips) == 3
        _assert_single_selection(window, timeline, "clip-1")
    finally:
        _dispose(window, qt_application)


def test_detaching_subtitle_element_lands_on_a_subtitle_track(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        project = _project(
            tmp_path,
            elements=("video", "subtitle"),
            primary_element_id="el-video",
        )
        path = _write(tmp_path / "subtitle.movix", project)
        _, timeline, session = _open(window, qt_application, path)
        timeline.select_clip("clip-1")
        timeline.request_clip_detach_menu("clip-1")
        assert "timelineDetachElement-el-subtitle-1" in (
            timeline.clip_detach_action_names()
        )
        timeline.click_clip_detach_action(
            "timelineDetachElement-el-subtitle-1"
        )

        after = session.observe()
        remaining = after.project.timeline.get_clip("clip-1")
        assert tuple(element.id for element in remaining.elements) == ("el-video",)
        subtitle_clips = [
            clip
            for track in after.project.timeline.tracks
            if track.kind is TrackKind.SUBTITLE
            for clip in track.items
        ]
        assert len(subtitle_clips) == 1
        assert tuple(
            element.id for element in subtitle_clips[0].elements
        ) == ("el-subtitle-1",)
        assert _track_kind_for(after.project, subtitle_clips[0].id) is (
            TrackKind.SUBTITLE
        )
    finally:
        _dispose(window, qt_application)


def test_single_element_clip_is_not_detachable(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        project = _project(tmp_path, elements=("video",))
        path = _write(tmp_path / "single.movix", project)
        _, timeline, session = _open(window, qt_application, path)
        timeline.select_clip("clip-1")
        before = session.observe()

        assert _detach_action(window).isEnabled() is False
        # The card right-click menu has no Detach entry at all.
        timeline.request_clip_detach_menu("clip-1")
        with pytest.raises(AssertionError):
            timeline.clip_detach_menu()

        after = session.observe()
        assert after.editing.history.entry_count == 0
        assert after.state.project_revision == before.state.project_revision
        assert after.state.is_dirty is False
    finally:
        _dispose(window, qt_application)


def test_locked_track_detach_is_rejected_with_zero_side_effect(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        path = _write(tmp_path / "locked.movix", _project(tmp_path, locked=True))
        _, timeline, session = _open(window, qt_application, path)
        timeline.select_clip("clip-1")
        before = session.observe()
        selection_before = timeline.root._selected_clip_ids

        assert _detach_action(window).isEnabled() is False
        timeline.detach_from_product_menu()

        after = session.observe()
        assert after.editing.history.entry_count == 0
        assert after.state.project_revision == before.state.project_revision
        assert after.project.timeline.tracks == before.project.timeline.tracks
        assert timeline.root._selected_clip_ids == selection_before
    finally:
        _dispose(window, qt_application)


def test_unknown_empty_and_duplicate_element_ids_are_rejected(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        path = _write(tmp_path / "bad-elements.movix", _project(tmp_path))
        _, timeline, session = _open(window, qt_application, path)
        timeline.select_clip("clip-1")
        router = window._command_router
        before = session.observe()

        def dispatch(element_ids):
            target = router.snapshot().current_target
            return router.dispatch(
                WorkspaceCommandInvocation(
                    f"detach-{uuid4().hex}",
                    CommandId.EDIT_DETACH,
                    router.snapshot().workspace_revision,
                    target=target,
                    payload=DetachClipCommandPayload("clip-1", element_ids),
                )
            )

        for element_ids in (("missing-element",),):
            result = dispatch(element_ids)
            assert result.status.value != "executed"
            after = session.observe()
            assert after.state.project_revision == before.state.project_revision
            assert after.editing.history.entry_count == 0

        with pytest.raises(ValueError):
            DetachClipCommandPayload("clip-1", ())
        with pytest.raises(ValueError):
            DetachClipCommandPayload("clip-1", ("el-video", "el-video"))
    finally:
        _dispose(window, qt_application)


def test_stale_detach_target_is_zero_effect(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.app import CommandId as _CommandId
    from movix.editing import ProjectEditRequest, ProjectEditStatus
    from movix.editing.project_edits import ReplaceProgramSettingsEdit
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        path = _write(tmp_path / "stale.movix", _project(tmp_path))
        _, timeline, session = _open(window, qt_application, path)
        timeline.select_clip("clip-1")
        router = window._command_router
        stale_target = router.snapshot().current_target

        advanced = session.editing.execute(
            ProjectEditRequest(
                expected=session.editing.observe().version,
                operations=(
                    ReplaceProgramSettingsEdit(
                        ProgramSettings(
                            _EDIT_RATE,
                            ProgramCanvas(1_280, 720, Fraction(1, 1)),
                        )
                    ),
                ),
                name="Advance session",
            )
        )
        assert advanced.status is ProjectEditStatus.COMMITTED
        before = session.observe()
        selection_before = timeline.root._selected_clip_ids

        result = router.dispatch(
            WorkspaceCommandInvocation(
                f"detach-stale-{uuid4().hex}",
                _CommandId.EDIT_DETACH,
                router.snapshot().workspace_revision,
                target=stale_target,
                payload=DetachClipCommandPayload("clip-1", None),
            )
        )

        assert result.status.value == "command_state_stale"
        after = session.observe()
        assert after.state.project_revision == before.state.project_revision
        assert after.editing.history.entry_count == 1  # only the advance edit
        assert len(after.project.timeline.get_clip("clip-1").elements) == 3
        assert timeline.root._selected_clip_ids == selection_before
    finally:
        _dispose(window, qt_application)


def test_detach_undo_redo_and_save_reopen(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        path = _write(tmp_path / "round-trip.movix", _project(tmp_path))
        _, timeline, session = _open(window, qt_application, path)
        timeline.select_clip("clip-1")
        timeline.detach_from_product_menu()
        assert len(_clip_ids(session.observe().project)) == 3

        timeline.click_undo()
        restored = session.observe().project
        assert tuple(
            element.id for element in restored.timeline.get_clip("clip-1").elements
        ) == ("el-video", "el-audio-1", "el-audio-2")
        assert len(_clip_ids(restored)) == 1

        timeline.click_redo()
        redone = session.observe().project
        assert len(_clip_ids(redone)) == 3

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
            assert len(_clip_ids(reopened)) == 3
            assert tuple(
                element.id
                for element in reopened.timeline.get_clip("clip-1").elements
            ) == ("el-video",)
        finally:
            reopened_window.close()
    finally:
        _dispose(window, qt_application)
