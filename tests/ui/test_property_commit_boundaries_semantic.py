"""Property-editor commit boundaries in the real Workspace.

The documented rules are: one finished edit of an independent scalar commits
once; an Enter followed by the focus-out boundary never double submits; an
invalid value changes nothing; a composite draft (multi-line text, cue range,
channel mapping) stays local until its explicit Apply and says so; a plain
re-projection never overwrites a draft, while a real object or revision change
drops it.
"""

from __future__ import annotations

import sys
from dataclasses import replace
from fractions import Fraction
from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QLabel, QPlainTextEdit, QPushButton  # noqa: E402

from movix.core import Time  # noqa: E402

from tests.ui.test_clip_compositing_editor_semantic import (  # noqa: E402
    _project as _compositing_project,
    _select as _compositing_select,
)


def _dispose(window: object, application: object) -> None:
    window.hide()
    window.deleteLater()
    application.processEvents()


def _flavor() -> object:
    import os

    from movix.core import MediaPathFlavor

    return (
        MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX
    )


def _two_clip_project(path: Path) -> Path:
    """Build one project with two video Clips carrying identical compositing.

    Both Clips start from the same default ``ClipCompositing`` and share one
    Project revision, so a draft can only be bound to the right Clip by target
    identity rather than by value.
    """

    from movix.core import (
        Clip,
        ClipCompositing,
        ContainerStreamBinding,
        FrameRate,
        LocalSemanticMediaTarget,
        ProgramCanvas,
        ProgramSettings,
        Project,
        ProjectDocumentContext,
        StreamKind,
        TimeRange,
        TrackKind,
        VideoDisplayTransform,
        VideoStream,
    )
    from movix.core._clip import VideoElement
    from movix.core._project_codec import project_to_bytes
    from tests.preflight.expected_media_support import expected_media_baseline

    edit_rate = FrameRate(25)
    project = Project.create(
        name="Two Clips",
        sequence_name="Main",
        timeline_name="Timeline",
        program_settings=ProgramSettings(
            edit_rate=edit_rate,
            canvas=ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
        ),
    )
    media_path = path.parent / "clip.mov"
    project.add_asset(
        asset_id="asset-1",
        name="Clip media",
        semantic_media_target=LocalSemanticMediaTarget(
            _flavor(),
            str(media_path.resolve()).replace("\\", "/"),
        ),
        streams=(
            VideoStream(
                id="video-0",
                duration=Time.seconds(4),
                frame_rate=edit_rate,
                display_transform=VideoDisplayTransform(),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 11),
            ),
        ),
        expected_media_baseline=expected_media_baseline(),
        confirmed_stream_ids=("video-0",),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(track_id="track-v1", name="V1", kind=TrackKind.MEDIA)
    editor.set_main_media_track("track-v1")
    for index, clip_id in enumerate(("clip-v1", "clip-v2")):
        start = Time.seconds(1 + 4 * index)
        element = VideoElement(
            f"{clip_id}-element",
            "asset-1",
            "video-0",
            TimeRange(Time.zero(), Time.seconds(1)),
            TimeRange(Time.zero(), Time.seconds(1)),
        )
        editor.insert_clip(
            "track-v1",
            Clip(
                id=clip_id,
                name=clip_id,
                timeline_range=TimeRange(start, Time.seconds(1)),
                elements=(element,),
                primary_element_id=element.id,
                compositing=ClipCompositing(),
            ),
        )
    context = ProjectDocumentContext(
        _flavor(),
        str(path.resolve()).replace("\\", "/"),
    )
    path.write_bytes(project_to_bytes(project, target_context=context))
    return path


def _entry_count(session: object) -> int:
    return session.observe().editing.history.entry_count


def _type_into(editor: object, text: str) -> None:
    QTest.keyClick(editor, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
    QTest.keyClicks(editor, text)


def test_single_value_enter_then_focus_out_commits_once(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = None
    try:
        window = WorkspaceWindow()
        window, workspace, timeline, session, preview = _compositing_select(
            window,
            qt_application,
            _compositing_project(tmp_path / "enter-once.movix"),
        )
        assert _entry_count(session) == 0
        preview.set_compositing_field("movix-preview-opacity", "1/2")
        assert _entry_count(session) == 1
        # Returning focus to another control re-emits editingFinished with the
        # same value; the project must not receive a second transaction.
        workspace.timeline().click_clip("clip-v1")
        workspace.process_events()
        QTest.keyClick(
            preview.root.compositing_panel()._opacity_field,
            Qt.Key.Key_Return,
        )
        workspace.process_events()
        assert _entry_count(session) == 1
        clip = session.observe().project.timeline.get_clip("clip-v1")
        assert clip.compositing is not None
        assert clip.compositing.opacity.denominator == 2
    finally:
        if window is not None:
            _dispose(window, qt_application)


def test_invalid_single_value_keeps_every_field_unchanged(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = None
    try:
        window = WorkspaceWindow()
        window, workspace, timeline, session, preview = _compositing_select(
            window,
            qt_application,
            _compositing_project(tmp_path / "invalid.movix"),
        )
        preview.set_compositing_field("movix-preview-transform-x", "120")
        baseline = session.observe()
        panel = preview.root.compositing_panel()
        scale = panel._fields["scale"]
        _type_into(scale, "abc")
        QTest.keyClick(scale, Qt.Key.Key_Return)
        workspace.process_events()
        # The invalid draft is rejected without writing anything and without
        # rewriting the other transform values.
        assert session.observe().editing == baseline.editing
        assert session.observe().state == baseline.state
        assert panel._fields["position_x"].text() == "120"
        assert panel._fields["scale"].text() == "1"
        # A later valid edit still commits exactly once.
        preview.set_compositing_field("movix-preview-transform-scale", "2")
        assert _entry_count(session) == 2
        clip = session.observe().project.timeline.get_clip("clip-v1")
        assert clip.compositing is not None
        assert clip.compositing.transform.scale == 2
    finally:
        if window is not None:
            _dispose(window, qt_application)


def test_domain_invalid_transform_restores_the_field_and_keeps_legal_ones(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """A parseable but domain-invalid value must revert to the persisted one.

    ``scale = -1`` parses as an exact Fraction yet the Core value object rejects
    it. The rejection has to restore that single field to its persisted value,
    keep the other legal edits, and leave Project/history/revision untouched —
    even though the ordinary re-projection rule keeps uncommitted drafts.
    """

    from movix.ui.qt import WorkspaceWindow

    window = None
    try:
        window = WorkspaceWindow()
        window, workspace, timeline, session, preview = _compositing_select(
            window,
            qt_application,
            _compositing_project(tmp_path / "invalid-range.movix"),
        )
        panel = preview.root.compositing_panel()
        # Two legal edits first, so a rejected third edit must not disturb them.
        preview.set_compositing_field("movix-preview-transform-x", "120")
        preview.set_compositing_field("movix-preview-transform-y", "35")
        baseline = session.observe()
        assert _entry_count(session) == 2

        scale = panel._fields["scale"]
        _type_into(scale, "-1")
        QTest.keyClick(scale, Qt.Key.Key_Return)
        workspace.process_events()

        # Nothing was written, and the illegal field shows the persisted value
        # again while the other two keep their committed numbers.
        assert session.observe().editing == baseline.editing
        assert session.observe().state == baseline.state
        assert scale.text() == "1"
        assert panel._fields["position_x"].text() == "120"
        assert panel._fields["position_y"].text() == "35"
        clip = session.observe().project.timeline.get_clip("clip-v1")
        assert clip.compositing is not None
        assert clip.compositing.transform.scale == 1

        # A following legal edit still commits exactly once.
        preview.set_compositing_field("movix-preview-transform-scale", "3/2")
        assert _entry_count(session) == 3
        clip = session.observe().project.timeline.get_clip("clip-v1")
        assert clip.compositing is not None
        assert clip.compositing.transform.scale == Fraction(3, 2)
    finally:
        if window is not None:
            _dispose(window, qt_application)


def test_rejected_transform_and_opacity_revert_through_the_preview_boundary(
    qt_application: object,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A command-level rejection restores the fields through the real chain.

    The rejection is injected at the existing command boundary: the same real
    Router still decides, using a payload whose Clip no longer exists, so the
    owner returns its own structured rejection. The user input itself goes
    through the real Inspector fields, and the Workspace rejection handling has
    to reach the editor through the Preview panel's own API - a slot exception
    there would otherwise be printed by Qt and silently ignored, so it is
    captured explicitly.
    """

    from movix.app import WorkspaceCommandInvocation
    from movix.app.workspace_commands import (
        SetClipOpacityCommandPayload,
        SetClipTransformCommandPayload,
    )
    from movix.ui.qt import WorkspaceWindow

    window = None
    slot_errors: list[BaseException] = []
    original_hook = sys.excepthook
    try:
        window = WorkspaceWindow()
        window, workspace, timeline, session, preview = _compositing_select(
            window,
            qt_application,
            _compositing_project(tmp_path / "rejected-fields.movix"),
        )
        baseline = session.observe()
        assert _entry_count(session) == 0
        assert preview.compositing_field_text("movix-preview-transform-scale") == "1"
        assert preview.compositing_field_text("movix-preview-opacity") == "1"

        router = window._command_router
        real_dispatch = router.dispatch
        rejecting = {"active": True}

        def rejecting_dispatch(invocation):
            payload = invocation.payload
            if not rejecting["active"] or not isinstance(
                payload,
                (
                    SetClipTransformCommandPayload,
                    SetClipOpacityCommandPayload,
                ),
            ):
                return real_dispatch(invocation)
            # The production owner rejects a target that no longer exists with
            # its own structured rejection; nothing in the UI fakes the status.
            return real_dispatch(
                WorkspaceCommandInvocation(
                    invocation.invocation_id,
                    invocation.command_id,
                    invocation.expected_workspace_revision,
                    target=invocation.target,
                    payload=replace(payload, clip_id="missing-clip"),
                )
            )

        def capture_hook(exc_type, exc_value, exc_tb):
            slot_errors.append(exc_value)
            return original_hook(exc_type, exc_value, exc_tb)

        sys.excepthook = capture_hook
        monkeypatch.setattr(router, "dispatch", rejecting_dispatch)

        # 1. A rejected Transform value reverts without raising out of the slot.
        preview.set_compositing_field("movix-preview-transform-scale", "2")
        workspace.process_events()
        assert slot_errors == []
        assert preview.compositing_field_text(
            "movix-preview-transform-scale"
        ) == "1"
        assert session.observe().editing == baseline.editing
        assert session.observe().state == baseline.state

        # 2. The same for a rejected Opacity value.
        preview.set_compositing_field("movix-preview-opacity", "1/2")
        workspace.process_events()
        assert slot_errors == []
        assert preview.compositing_field_text("movix-preview-opacity") == "1"
        assert session.observe().editing == baseline.editing
        assert session.observe().state == baseline.state

        # 3. Once the owner accepts the command again, the same edits commit.
        rejecting["active"] = False
        preview.set_compositing_field("movix-preview-transform-scale", "2")
        workspace.wait_for(
            lambda: _entry_count(session) == 1,
            description="the retried Transform to commit one entry",
        )
        preview.set_compositing_field("movix-preview-opacity", "1/2")
        workspace.wait_for(
            lambda: _entry_count(session) == 2,
            description="the retried Opacity to commit one entry",
        )
        clip = session.observe().project.timeline.get_clip("clip-v1")
        assert clip.compositing is not None
        assert clip.compositing.transform.scale == 2
        assert clip.compositing.opacity == Fraction(1, 2)
        assert preview.compositing_field_text("movix-preview-transform-scale") == "2"
        assert preview.compositing_field_text("movix-preview-opacity") == "1/2"

        # 4. The successful no-op path still writes nothing.
        preview.set_compositing_field("movix-preview-transform-scale", "2")
        preview.set_compositing_field("movix-preview-opacity", "1/2")
        workspace.process_events()
        assert _entry_count(session) == 2
        assert slot_errors == []
    finally:
        sys.excepthook = original_hook
        if window is not None:
            _dispose(window, qt_application)


def test_opacity_out_of_range_restores_the_persisted_value(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """Opacity outside [0, 1] is rejected without writing or drifting."""

    from movix.ui.qt import WorkspaceWindow

    window = None
    try:
        window = WorkspaceWindow()
        window, workspace, timeline, session, preview = _compositing_select(
            window,
            qt_application,
            _compositing_project(tmp_path / "invalid-opacity.movix"),
        )
        panel = preview.root.compositing_panel()
        baseline = session.observe()
        field = panel._opacity_field
        _type_into(field, "3/2")
        QTest.keyClick(field, Qt.Key.Key_Return)
        workspace.process_events()
        assert session.observe().editing == baseline.editing
        assert session.observe().state == baseline.state
        assert field.text() == "1"
        clip = session.observe().project.timeline.get_clip("clip-v1")
        assert clip.compositing is not None
        assert clip.compositing.opacity == 1
    finally:
        if window is not None:
            _dispose(window, qt_application)


def test_draft_never_crosses_a_clip_identity_change(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """A draft belongs to one Clip; another target never inherits it.

    Both Clips carry the same default compositing values and share one Project
    revision, so only the target identity distinguishes them. The editor must
    reload B's persisted values instead of keeping A's draft — otherwise the
    next commit would write A's numbers into B.
    """

    from movix.app.clip_compositing import build_clip_compositing_projection
    from movix.ui.qt import WorkspaceWindow

    window = None
    try:
        path = _two_clip_project(tmp_path / "two-clips.movix")
        window = WorkspaceWindow()
        window, workspace, timeline, session, preview = _compositing_select(
            window, qt_application, path
        )
        panel = preview.root.compositing_panel()
        observed = session.observe()
        project = observed.project
        revision = observed.state.project_revision
        program_time = Time.zero()
        projection_a = build_clip_compositing_projection(
            project, "clip-v1", revision, program_time=program_time
        )
        projection_b = build_clip_compositing_projection(
            project, "clip-v2", revision, program_time=program_time
        )
        assert projection_a is not None and projection_b is not None
        assert projection_a.project_revision == projection_b.project_revision
        assert projection_a.transform == projection_b.transform

        # 1. A typed draft stays put while the same target is re-projected.
        preview.root.set_clip_compositing_projection(projection_a)
        assert panel._fields["position_x"].text() == "0"
        editor = panel._fields["position_x"]
        workspace._click_widget(editor, description="transform x field")
        _type_into(editor, "150")
        assert editor.text() == "150"
        preview.root.set_clip_compositing_projection(projection_a)
        assert editor.text() == "150"

        # 2. The same revision and the same values, but another Clip: the draft
        # must not survive into the other target.
        preview.root.set_clip_compositing_projection(projection_b)
        assert editor.text() == "0"

        # 3. Projecting A again shows A's persisted value, not a leaked draft.
        preview.root.set_clip_compositing_projection(projection_a)
        assert editor.text() == "0"

        # 4. A cleared projection (another tab/Sequence) also drops the binding;
        # returning to A afterwards starts from the persisted value.
        workspace._click_widget(editor, description="transform x field")
        _type_into(editor, "150")
        assert editor.text() == "150"
        preview.root.set_clip_compositing_projection(None)
        preview.root.set_clip_compositing_projection(projection_a)
        assert editor.text() == "0"
        assert session.observe().editing == observed.editing
        assert session.observe().state == observed.state
    finally:
        if window is not None:
            _dispose(window, qt_application)


def test_commit_after_a_clip_switch_targets_the_new_clip(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """An explicit commit after a switch writes the newly selected Clip only."""

    from movix.ui.qt import WorkspaceWindow

    window = None
    try:
        path = _two_clip_project(tmp_path / "switch-target.movix")
        window = WorkspaceWindow()
        window, workspace, timeline, session, preview = _compositing_select(
            window, qt_application, path
        )
        preview.set_compositing_field("movix-preview-transform-x", "150")
        assert _entry_count(session) == 1
        timeline.select_clip("clip-v2")
        workspace.wait_for(
            lambda: preview.compositing_field_text(
                "movix-preview-transform-x"
            ) == "0",
            description="the second Clip's own transform values to project",
            observe=lambda: preview.compositing_field_text(
                "movix-preview-transform-x"
            ),
        )
        preview.set_compositing_field("movix-preview-transform-x", "40")
        after = session.observe()
        clip_a = after.project.timeline.get_clip("clip-v1")
        clip_b = after.project.timeline.get_clip("clip-v2")
        assert clip_a.compositing is not None
        assert clip_b.compositing is not None
        assert clip_a.compositing.transform.position_x == 150
        assert clip_b.compositing.transform.position_x == 40
        assert _entry_count(session) == 2
    finally:
        if window is not None:
            _dispose(window, qt_application)


def test_multiline_title_enter_inserts_a_line_break_without_commit(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow
    from tests.ui.support import WorkspaceDriver

    window = None
    try:
        path = _graphics_project(tmp_path / "multiline.movix")
        window = WorkspaceWindow()
        assert window.open_project(path) is not None
        window.resize(1_920, 1_080)
        window.show()
        qt_application.processEvents()
        workspace = WorkspaceDriver(window, application=qt_application)
        tab = next(
            item for item in window.workspace.observe().tabs if item.is_current
        )
        session = window.workspace.get_project_session(
            tab_id=tab.tab_id, session_id=tab.session_id,
        )
        panel = window._current_runtime().graphics_panel
        workspace.open_titles()
        workspace.wait_for(
            lambda: workspace.graphics_object_count() == 1,
            description="the seeded graphics object to be projected",
            observe=workspace.graphics_object_count,
        )
        baseline = session.observe()
        editor = panel.findChild(QPlainTextEdit, "movix-graphics-title-text")
        assert editor is not None
        workspace._click_widget(editor, description="title text")
        _type_into(editor, "Line one")
        QTest.keyClick(editor, Qt.Key.Key_Return)
        QTest.keyClicks(editor, "Line two")
        qt_application.processEvents()
        # Enter started a new line; nothing was committed and the panel says the
        # visible text is not saved yet.
        assert editor.toPlainText() == "Line one\nLine two"
        assert session.observe().editing == baseline.editing
        assert session.observe().state == baseline.state
        pending = panel.findChild(QLabel, "movix-graphics-pending")
        assert pending is not None and pending.text() == "Unapplied edits"
        apply_button = panel.findChild(QPushButton, "movix-graphics-apply")
        assert apply_button is not None
        workspace._click_widget(apply_button, description="graphics apply")
        workspace.wait_for(
            lambda: session.observe().state.project_revision
            > baseline.state.project_revision,
            description="the explicit Apply to commit the multi-line text",
            observe=lambda: session.observe().state.project_revision,
        )
        objects = session.observe().project.timeline.graphics_tracks[
            0
        ].graphics_objects
        assert objects[0].text_blocks[0][1].text == "Line one\nLine two"
        assert pending.text() == ""
    finally:
        if window is not None:
            _dispose(window, qt_application)


def test_graphics_draft_survives_reprojection_and_drops_on_real_change(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow
    from tests.ui.support import WorkspaceDriver

    window = None
    try:
        path = _graphics_project(tmp_path / "draft.movix")
        window = WorkspaceWindow()
        assert window.open_project(path) is not None
        window.resize(1_920, 1_080)
        window.show()
        qt_application.processEvents()
        workspace = WorkspaceDriver(window, application=qt_application)
        timeline = workspace.timeline()
        workspace.wait_for(
            lambda: timeline.visible_track_count() >= 1,
            description="rendered tracks to appear",
            observe=timeline.visible_track_count,
        )
        tab = next(
            item for item in window.workspace.observe().tabs if item.is_current
        )
        session = window.workspace.get_project_session(
            tab_id=tab.tab_id, session_id=tab.session_id,
        )
        panel = window._current_runtime().graphics_panel
        workspace.open_titles()
        workspace.wait_for(
            lambda: workspace.graphics_object_count() == 1,
            description="the seeded graphics object to be projected",
            observe=workspace.graphics_object_count,
        )
        editor = panel.findChild(QPlainTextEdit, "movix-graphics-title-text")
        assert editor is not None
        workspace._click_widget(editor, description="title text")
        _type_into(editor, "Draft body")

        # A plain re-projection from another command must not overwrite the
        # draft the user is editing.
        timeline.toggle_track_lock(0)
        workspace.process_events()
        assert editor.toPlainText() == "Draft body"
        timeline.toggle_track_lock(0)
        workspace.process_events()
        assert editor.toPlainText() == "Draft body"

        # Committing through the real Apply makes the draft the persisted text.
        original = session.observe().project.timeline.graphics_tracks[
            0
        ].graphics_objects[0].text_blocks[0][1].text
        workspace._click_widget(
            panel.findChild(QPushButton, "movix-graphics-apply"),
            description="graphics apply",
        )
        workspace.wait_for(
            lambda: session.observe().project.timeline.graphics_tracks[
                0
            ].graphics_objects[0].text_blocks[0][1].text == "Draft body",
            description="the applied graphics text to persist",
        )
        # A further unsaved draft is dropped when the object's own persisted
        # value changes underneath it (Undo).
        workspace._click_widget(editor, description="title text")
        _type_into(editor, "Stale draft")
        assert editor.toPlainText() == "Stale draft"
        timeline.click_undo()
        workspace.wait_for(
            lambda: editor.toPlainText() == original,
            description="Undo to restore the persisted text into the editor",
            observe=editor.toPlainText,
        )
        assert panel.findChild(QLabel, "movix-graphics-pending").text() == ""
    finally:
        if window is not None:
            _dispose(window, qt_application)


def test_caption_cue_draft_survives_reprojection_and_switches(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    from tests.ui.test_qt_caption_edit_semantic import (
        _caption_project,
        _open as _open_captions,
    )

    window = None
    try:
        window = WorkspaceWindow()
        driver, session = _open_captions(
            window, qt_application, _caption_project(tmp_path / "cues.movix")
        )
        panel = window._current_runtime().caption_panel
        driver.open_captions()
        driver.add_caption_track(name="S1", language="zh-CN")
        driver.add_caption_cue(text="first", start=0, end=25)
        driver.add_caption_cue(text="second", start=25, end=50)
        driver.wait_for(
            lambda: driver.caption_cue_count() == 2,
            description="both cues to be projected",
            observe=driver.caption_cue_count,
        )
        driver.select_caption_cue(0)
        editor = panel.findChild(QPlainTextEdit, "captionCueText")
        assert editor is not None
        driver._click_widget(editor, description="caption cue text")
        _type_into(editor, "first draft")
        QTest.keyClick(editor, Qt.Key.Key_Return)
        QTest.keyClicks(editor, "second line")
        settled = session.observe()
        # Enter is a line break in the cue body, never a commit.
        assert editor.toPlainText() == "first draft\nsecond line"
        assert session.observe().editing == settled.editing
        pending = panel.findChild(QLabel, "captionCuePending")
        assert pending is not None and pending.text() == "Unapplied edits"

        # An unrelated re-projection keeps the draft.
        driver.timeline().toggle_track_lock(0)
        driver.process_events()
        assert editor.toPlainText() == "first draft\nsecond line"
        driver.timeline().toggle_track_lock(0)
        driver.process_events()
        assert editor.toPlainText() == "first draft\nsecond line"

        # Selecting another cue abandons the draft for that cue only.
        driver.select_caption_cue(1)
        driver.process_events()
        assert editor.toPlainText() == "second"
        assert pending.text() == ""
        driver.select_caption_cue(0)
        driver.process_events()
        assert editor.toPlainText() == "first"
    finally:
        if window is not None:
            _dispose(window, qt_application)


def _graphics_project(path: Path) -> Path:
    """Copy the compositing fixture and add one seeded graphics object at 10 s."""

    from dataclasses import replace

    from movix.app import graphics_default_title
    from movix.core import GraphicsTrack, Time, TimeRange, TrackKind
    from movix.core._project_codec import project_from_bytes, project_to_bytes
    from tests.core.support import project_document_context

    source = _compositing_project(path)
    project = project_from_bytes(
        source.read_bytes(),
        source_context=project_document_context(source),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(
        track_id="track-g1",
        name="G1",
        kind=TrackKind.GRAPHICS,
        graphics=GraphicsTrack(()),
    )
    seeded = replace(
        graphics_default_title(font_family="Segoe UI"),
        id="seeded-title",
        timeline_range=TimeRange(Time.seconds(10), Time.seconds(2)),
    )
    editor.replace_graphics("track-g1", GraphicsTrack((seeded,)))
    path.write_bytes(project_to_bytes(
        project, target_context=project_document_context(path),
    ))
    return path


def test_pending_scalar_draft_never_crosses_a_tab_switch(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """A draft belongs to the field, Clip and tab that received the input.

    Leaving the tab neither commits it into its own project behind the user's
    back nor writes anything into the newly active project; returning keeps the
    uncommitted text in the same field, and that field's own boundary still
    commits exactly once to its own Clip.
    """

    from PySide6.QtWidgets import QLineEdit

    from movix.ui.qt import WorkspaceWindow

    from tests.ui.test_clip_compositing_editor_semantic import (
        _compositing,
        _project as _compositing_project,
        _select as _compositing_select,
    )
    from tests.ui.test_qt_workspace_window import _dispose_window

    window = WorkspaceWindow()
    try:
        _, driver, _, first_session, preview = _compositing_select(
            window, qt_application,
            _compositing_project(tmp_path / "tab-one.movix"),
        )
        preview.set_compositing_field(
            "movix-preview-opacity", "1/2", commit=False
        )
        editor = preview.root.compositing_panel().findChild(
            QLineEdit, "movix-preview-opacity"
        )
        assert editor is not None and editor.hasFocus()
        assert editor.text() == "1/2"
        assert _entry_count(first_session) == 0

        assert window.open_project(
            _compositing_project(tmp_path / "tab-two.movix")
        ) is not None
        driver.process_events()
        second_tab = next(
            item for item in window.workspace.observe().tabs if item.is_current
        )
        second_session = window.workspace.get_project_session(
            tab_id=second_tab.tab_id, session_id=second_tab.session_id,
        )
        # Leaving the tab commits nothing anywhere.
        assert _entry_count(first_session) == 0
        assert _compositing(first_session).opacity == 1
        assert _entry_count(second_session) == 0

        driver.select_tab(0)
        driver.process_events()
        assert window._tabs.currentIndex() == 0
        # The uncommitted input is still owned by the field that received it.
        assert editor.text() == "1/2"
        assert _entry_count(first_session) == 0
        editor.setFocus()
        QTest.keyClick(editor, Qt.Key.Key_Return)
        driver.wait_for(
            lambda: _entry_count(first_session) == 1,
            description="the field's own boundary to commit once",
        )
        assert _compositing(first_session).opacity == Fraction(1, 2)
        assert _entry_count(second_session) == 0
    finally:
        _dispose_window(window, qt_application)
