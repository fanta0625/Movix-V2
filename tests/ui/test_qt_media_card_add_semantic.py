"""Media card quick add through the existing Source -> Timeline Append path."""

from fractions import Fraction
import importlib.util
import os
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None,
    reason="PySide6 is not installed",
)

from movix.core import (  # noqa: E402
    ContainerStreamBinding,
    FrameRate,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    ProgramCanvas,
    ProgramSettings,
    Project,
    ProjectDocumentContext,
    StreamKind,
    Time,
    TimeRange,
    TrackKind,
    VideoDisplayTransform,
    VideoStream,
)
from movix.core._clip import Clip, ClipCompositing, VideoElement  # noqa: E402
from movix.core._project_codec import project_to_bytes  # noqa: E402
from tests.preflight.expected_media_support import (  # noqa: E402
    expected_media_baseline,
)

_EDIT_RATE = FrameRate(25)


def _flavor() -> MediaPathFlavor:
    return MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX


def _project_with_asset(path: Path, *, with_track: bool) -> Path:
    """One Asset whose Streams are confirmed, with or without a Media Track."""

    project = Project.create(
        name="Media Quick Add",
        sequence_name="Main",
        timeline_name="Timeline",
        program_settings=ProgramSettings(
            edit_rate=_EDIT_RATE,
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
                duration=Time.seconds(2),
                frame_rate=_EDIT_RATE,
                display_transform=VideoDisplayTransform(),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 11),
            ),
        ),
        expected_media_baseline=expected_media_baseline(),
        confirmed_stream_ids=("video-0",),
    )
    if with_track:
        editor = project.edit_timeline(project.timeline.id)
        editor.add_track(track_id="track-v1", name="V1", kind=TrackKind.MEDIA)
        editor.set_main_media_track("track-v1")
    context = ProjectDocumentContext(
        _flavor(),
        str(path.resolve()).replace("\\", "/"),
    )
    path.write_bytes(project_to_bytes(project, target_context=context))
    return path


def _open_tab(window: object, application: object, path: Path):
    from tests.ui.support import WorkspaceDriver

    assert window.open_project(path) is not None
    window.resize(1_920, 1_080)
    window.show()
    application.processEvents()
    driver = WorkspaceDriver(window, application=application)
    tab = next(
        item for item in window.workspace.observe().tabs if item.is_current
    )
    session = window.workspace.get_project_session(
        tab_id=tab.tab_id, session_id=tab.session_id,
    )
    return driver, session


def test_media_card_add_appends_once_through_the_source_patch(
    qt_application, tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow
    from tests.ui.test_qt_source_timeline_append_semantic import (
        _make_empty_project,
    )
    from tests.ui.test_qt_workspace_window import _dispose_window

    window = WorkspaceWindow()
    try:
        driver, session = _open_tab(
            window, qt_application, _make_empty_project(tmp_path)
        )
        media = driver.media_panel()
        asset_id = media.root.projections[0].asset_id
        # Browsing the card alone must not write the Project.
        media.select_asset(asset_id)
        before = session.observe()
        assert before.project.timeline.tracks[0].items == ()
        timeline = driver.timeline()
        assert timeline.rendered_card_keys() == ()

        driver.wait_for(
            media.add_to_timeline_enabled,
            description="Media card Add entry to become available",
        )
        media.click_add_to_timeline()
        driver.wait_for(
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="Append to place the media once",
            observe=timeline.rendered_card_keys,
        )
        placed = session.observe().project.timeline.tracks[0].items[0]
        # The placement uses the documented Append rules: the main Media Track,
        # starting at its content end, with the confirmed source range.
        assert placed.timeline_range.start == Time.zero()
        assert media.add_feedback_text() == ""

        # A second activation is a second explicit Append, not a duplicate.
        media.click_add_to_timeline()
        driver.wait_for(
            lambda: len(timeline.rendered_card_keys()) == 2,
            description="second Append to place the media again",
            observe=timeline.rendered_card_keys,
        )
        timeline.click_undo()
        driver.wait_for(
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="Undo to remove the second placement",
        )
        timeline.click_redo()
        driver.wait_for(
            lambda: len(timeline.rendered_card_keys()) == 2,
            description="Redo to restore the second placement",
        )
    finally:
        _dispose_window(window, qt_application)


def test_media_card_add_refuses_without_a_legal_target_track(
    qt_application, tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow
    from tests.ui.test_qt_workspace_window import _dispose_window

    window = WorkspaceWindow()
    try:
        driver, session = _open_tab(
            window, qt_application, _project_with_asset(
                tmp_path / "no-target.movix", with_track=False,
            )
        )
        media = driver.media_panel()
        media.select_asset("asset-1")
        driver.wait_for(
            media.add_to_timeline_enabled,
            description="Media card Add entry to become available",
        )
        before = session.observe()
        media.click_add_to_timeline()
        driver.wait_for(
            lambda: media.add_feedback_text() != "",
            description="explicit refusal feedback",
            observe=media.add_feedback_text,
        )
        # No Track is guessed and no Track is created.
        after = session.observe()
        assert after.project.timeline.tracks == ()
        assert after.state == before.state
        assert after.editing == before.editing
        assert after.semantic_snapshot == before.semantic_snapshot
        # Switching the selected Asset clears the stale refusal.
        media.select_asset("asset-1")
        assert media.add_feedback_text() == ""
    finally:
        _dispose_window(window, qt_application)
