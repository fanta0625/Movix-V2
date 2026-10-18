"""Session-only Media Panel search and sort behaviour.

The filter/sort state is presentation-only: it must never touch the Project,
history, dirty, revision, Asset identity, binding or observation status. These
tests drive the real Media Panel controls through the semantic Driver and read
the frozen projections the panel publishes.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import importlib.util
import time

import pytest


pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None,
    reason="PySide6 is not installed",
)


def _app():
    from PySide6.QtWidgets import QApplication

    application = QApplication.instance()
    assert application is not None
    return application


def _wait_until(predicate, *, timeout_seconds: float = 5.0) -> None:
    deadline = time.monotonic() + timeout_seconds
    application = _app()
    while not predicate():
        if time.monotonic() >= deadline:
            raise AssertionError("timed out waiting for Media Panel state")
        application.processEvents()
        time.sleep(0.005)
    application.processEvents()


def _video_asset(
    asset_id: str,
    media_path: Path,
    *,
    name: str,
    duration,
    baseline,
):
    from movix.core import (
        Asset,
        ContainerStreamBinding,
        FrameRate,
        LocalSemanticMediaTarget,
        MediaPathFlavor,
        StreamKind,
        VideoStream,
    )

    return Asset(
        id=asset_id,
        name=name,
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.WINDOWS,
            str(media_path.resolve()).replace("\\", "/"),
        ),
        expected_media_baseline=baseline,
        streams=(
            VideoStream(
                id=f"{asset_id}-video",
                duration=duration,
                frame_rate=FrameRate(25),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 11),
            ),
        ),
        confirmed_stream_ids=None,
    )


def _project_file(path: Path, assets) -> Path:
    from tests.core.support import make_empty_project

    project = make_empty_project(
        name=path.stem,
        project_id=f"project-{path.stem}",
    )
    for asset in assets:
        project.add_asset(
            asset_id=asset.id,
            name=asset.name,
            semantic_media_target=asset.semantic_media_target,
            expected_media_baseline=asset.expected_media_baseline,
            streams=asset.streams,
            confirmed_stream_ids=asset.confirmed_stream_ids,
        )
    project.save_json(path)
    return path


def _install_observation(
    monkeypatch: pytest.MonkeyPatch,
    baseline,
    *,
    missing_asset_ids: tuple[str, ...] = (),
) -> None:
    import movix.media.observation_owner as observation_owner
    from pathlib import Path
    from movix.media import (
        AssetObservedMedia,
        AssetUnavailableMedia,
        MediaObservationOutcome,
        MediaObservationReason,
    )

    missing_names = {
        f"{asset_id}.mov" for asset_id in missing_asset_ids
    }

    def observe(_asset_id, target, *, location, **_kwargs):
        if Path(target.normalized_absolute_path).name in missing_names:
            return AssetUnavailableMedia(
                _asset_id,
                location,
                MediaObservationOutcome.MISSING,
                MediaObservationReason.MEDIA_FILE_MISSING,
            )
        return AssetObservedMedia(_asset_id, location, baseline)

    monkeypatch.setattr(
        observation_owner,
        "observe_media_target",
        observe,
    )


def _fixture_assets(tmp_path: Path):
    from movix.core import Time
    from tests.preflight.expected_media_support import expected_media_baseline

    base = expected_media_baseline()

    def path_for(asset_id: str) -> Path:
        path = tmp_path / f"{asset_id}.mov"
        path.write_bytes(b"media")
        return path

    assets = (
        _video_asset(
            "asset-bravo",
            path_for("asset-bravo"),
            name="bravo-clip",
            duration=Time.seconds(3),
            baseline=base,
        ),
        _video_asset(
            "asset-alpha",
            path_for("asset-alpha"),
            name="Alpha-clip",
            duration=Time.seconds(1),
            baseline=base,
        ),
        _video_asset(
            "asset-charlie",
            path_for("asset-charlie"),
            name="CHARLIE-clip",
            duration=Time.seconds(2),
            baseline=None,
        ),
        _video_asset(
            "asset-delta",
            path_for("asset-delta"),
            name="delta-unknown",
            duration=None,
            baseline=base,
        ),
        _video_asset(
            "asset-echo",
            path_for("asset-echo"),
            name="Echo-missing",
            duration=Time.seconds(1),
            baseline=base,
        ),
        _video_asset(
            "asset-foxtrot",
            path_for("asset-foxtrot"),
            name="Foxtrot-changed",
            duration=Time.seconds(2),
            baseline=replace(base, size_bytes=base.size_bytes + 1),
        ),
    )
    return assets, base


def _open_workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    from movix.ui.qt import WorkspaceWindow

    assets, base = _fixture_assets(tmp_path)
    _install_observation(monkeypatch, base, missing_asset_ids=("asset-echo",))
    source = _project_file(tmp_path / "search-sort.movix", assets)
    window = WorkspaceWindow()
    window.resize(1_200, 800)
    window.show()
    assert window.open_project(source) is not None
    _app().processEvents()
    return window, assets


def _dispose(window) -> None:
    window.hide()
    window.deleteLater()
    _app().processEvents()


def _runtime_panel(window):
    runtime = window._current_runtime()
    assert runtime is not None
    return runtime.media_panel_runtime


def _status_tokens(panel) -> dict[str, str]:
    return {
        projection.asset_id: projection.status_token
        for projection in panel.projections
    }


def test_visible_ordered_assets_is_stable_with_unknown_duration_last() -> None:
    from movix.core import Time
    from movix.ui.qt._workspace_media_panel import (
        _MediaPanelSortDirection,
        _MediaPanelSortField,
        _visible_ordered_assets,
    )

    class _FakeAsset:
        def __init__(self, name, duration):
            self.name = name
            self.streams = (
                type("_Stream", (), {"duration": duration})(),
            )

    def order(field, direction):
        assets = (
            _FakeAsset("bravo", Time.seconds(2)),
            _FakeAsset("alpha", Time.seconds(2)),
            _FakeAsset("charlie", None),
            _FakeAsset("delta", Time.seconds(1)),
        )
        return tuple(
            asset.name
            for asset in _visible_ordered_assets(
                assets,
                search_text="",
                sort_field=field,
                sort_direction=direction,
            )
        )

    assert order(
        _MediaPanelSortField.IMPORT_ORDER,
        _MediaPanelSortDirection.ASCENDING,
    ) == ("bravo", "alpha", "charlie", "delta")
    # Equal names/durations keep the import-order tie-breaker.
    assert order(
        _MediaPanelSortField.NAME,
        _MediaPanelSortDirection.ASCENDING,
    ) == ("alpha", "bravo", "charlie", "delta")
    assert order(
        _MediaPanelSortField.DURATION,
        _MediaPanelSortDirection.ASCENDING,
    ) == ("delta", "bravo", "alpha", "charlie")
    # Unknown duration groups last in both directions.
    assert order(
        _MediaPanelSortField.DURATION,
        _MediaPanelSortDirection.DESCENDING,
    ) == ("bravo", "alpha", "delta", "charlie")


def test_search_filters_case_insensitively_and_clears(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.ui.qt import WorkspaceWindow
    from tests.ui.support.semantic import WorkspaceDriver

    window, _ = _open_workspace(tmp_path, monkeypatch)
    try:
        panel = _runtime_panel(window).panel
        _wait_until(
            lambda: all(
                projection.status_token != "checking"
                for projection in panel.projections
            )
        )
        driver = WorkspaceDriver(window)
        media = driver.media_panel()

        assert media.visible_asset_ids() == (
            "asset-bravo",
            "asset-alpha",
            "asset-charlie",
            "asset-delta",
            "asset-echo",
            "asset-foxtrot",
        )

        media.search_assets("alpha")
        assert media.search_text() == "alpha"
        assert media.visible_asset_ids() == ("asset-alpha",)

        media.search_assets("CLIP")
        assert media.visible_asset_ids() == (
            "asset-bravo",
            "asset-alpha",
            "asset-charlie",
        )

        media.clear_search()
        assert media.search_text() == ""
        assert media.visible_asset_ids() == (
            "asset-bravo",
            "asset-alpha",
            "asset-charlie",
            "asset-delta",
            "asset-echo",
            "asset-foxtrot",
        )
        assert not media.no_results_visible()
    finally:
        _dispose(window)


def test_search_without_match_shows_result_state_not_import_empty(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from tests.ui.support.semantic import WorkspaceDriver

    window, _ = _open_workspace(tmp_path, monkeypatch)
    try:
        media = WorkspaceDriver(window).media_panel()
        media.search_assets("no-such-asset")

        assert media.visible_asset_ids() == ()
        assert media.no_results_visible()
        assert not media.empty_state_visible()

        media.clear_search()
        assert media.visible_asset_ids() != ()
        assert not media.no_results_visible()
        assert not media.empty_state_visible()
    finally:
        _dispose(window)


@pytest.mark.parametrize(
    ("availability", "expected"),
    (
        ("online", (
            "asset-bravo", "asset-alpha", "asset-charlie", "asset-delta"
        )),
        ("offline", ("asset-echo",)),
        ("changed", ("asset-foxtrot",)),
        ("attention", ("asset-echo", "asset-foxtrot")),
    ),
)
def test_availability_filters_use_observations_and_compose_with_search(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    availability: str,
    expected: tuple[str, ...],
) -> None:
    from tests.ui.support.semantic import WorkspaceDriver

    window, _ = _open_workspace(tmp_path, monkeypatch)
    try:
        panel = _runtime_panel(window).panel
        _wait_until(lambda: all(
            row.status_token != "checking" for row in panel.projections
        ))
        media = WorkspaceDriver(window).media_panel()
        media.filter_assets(availability=availability)
        assert media.visible_asset_ids() == expected
        media.search_assets("CLIP")
        assert media.visible_asset_ids() == tuple(
            asset_id for asset_id in expected
            if asset_id in {"asset-bravo", "asset-alpha", "asset-charlie"}
        )
        media.clear_search()
        media.filter_assets(availability="all", media_type="audio")
        assert media.visible_asset_ids() == ()
        assert media.no_results_visible()
        media.filter_assets(media_type="video", usage="used")
        assert media.visible_asset_ids() == ()
        media.filter_assets(usage="unused")
        assert len(media.visible_asset_ids()) == 6
    finally:
        _dispose(window)


def test_active_availability_filter_updates_after_recheck(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from tests.preflight.expected_media_support import expected_media_baseline
    from tests.ui.support.semantic import WorkspaceDriver

    window, _ = _open_workspace(tmp_path, monkeypatch)
    try:
        runtime = _runtime_panel(window)
        media = WorkspaceDriver(window).media_panel()
        _wait_until(lambda: runtime.subscription is None)
        media.filter_assets(availability="offline")
        assert media.visible_asset_ids() == ("asset-echo",)
        media.select_asset("asset-echo")
        _install_observation(monkeypatch, expected_media_baseline())
        media.click_recheck()
        _wait_until(lambda: runtime.subscription is None)
        assert media.visible_asset_ids() == ()
        assert media.no_results_visible()
        media.filter_assets(availability="online")
        assert "asset-echo" in media.visible_asset_ids()
        assert runtime.panel.asset_view.selected_asset_id == "asset-echo"
    finally:
        _dispose(window)


def test_type_and_usage_filters_follow_audio_and_video_element_references(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.core import (
        Asset,
        AudioStream,
        ContainerStreamBinding,
        Project,
        StreamKind,
        Time,
        TimeRange,
        TrackKind,
    )
    from movix.ui.qt import WorkspaceWindow
    from tests.core.support import insert_media_clip
    from tests.ui.support.semantic import WorkspaceDriver

    assets, baseline = _fixture_assets(tmp_path)
    audio = Asset(
        id="asset-audio",
        name="Audio only",
        semantic_media_target=assets[0].semantic_media_target,
        expected_media_baseline=baseline,
        streams=(AudioStream(
            "stream-audio", duration=Time.seconds(3), sample_rate=48_000,
            binding=ContainerStreamBinding(0, StreamKind.AUDIO, 12),
        ),),
    )
    source = _project_file(tmp_path / "mixed.movix", (*assets, audio))
    project = Project.load_json(source)
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(
        track_id="media", name="Media", kind=TrackKind.MEDIA,
    )
    for index, asset in enumerate((assets[0], audio)):
        insert_media_clip(
            editor, project,
            track_id="media", clip_id=f"clip-{index}",
            asset_id=asset.id, stream_id=asset.streams[0].id,
            at=Time.seconds(index),
            source_range=TimeRange(Time.zero(), Time.seconds(1)),
        )
    project.save_json(source)
    _install_observation(monkeypatch, baseline)
    window = WorkspaceWindow()
    window.resize(1_200, 800)
    window.show()
    try:
        assert window.open_project(source) is not None
        media = WorkspaceDriver(window).media_panel()
        media.filter_assets(usage="used")
        assert media.visible_asset_ids() == ("asset-bravo", "asset-audio")
        media.filter_assets(media_type="audio")
        assert media.visible_asset_ids() == ("asset-audio",)
        media.filter_assets(media_type="video")
        assert media.visible_asset_ids() == ("asset-bravo",)
        media.filter_assets(usage="unused")
        assert media.visible_asset_ids() == tuple(
            asset.id for asset in assets[1:]
        )
        media.filter_assets(media_type="audio")
        assert media.visible_asset_ids() == ()
    finally:
        _dispose(window)


def test_sort_fields_and_directions_are_stable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from tests.ui.support.semantic import WorkspaceDriver

    window, _ = _open_workspace(tmp_path, monkeypatch)
    try:
        panel = _runtime_panel(window).panel
        _wait_until(
            lambda: all(
                projection.status_token != "checking"
                for projection in panel.projections
            )
        )
        media = WorkspaceDriver(window).media_panel()
        field_names = media.sort_field_names()
        direction_names = media.sort_direction_names()
        import_order, name_field, duration_field = field_names
        ascending, descending = direction_names

        assert media.visible_asset_ids() == (
            "asset-bravo",
            "asset-alpha",
            "asset-charlie",
            "asset-delta",
            "asset-echo",
            "asset-foxtrot",
        )

        media.select_sort_field(name_field)
        assert media.sort_field_text() == name_field
        assert media.visible_asset_ids() == (
            "asset-alpha",
            "asset-bravo",
            "asset-charlie",
            "asset-delta",
            "asset-echo",
            "asset-foxtrot",
        )

        media.select_sort_direction(descending)
        assert media.visible_asset_ids() == (
            "asset-foxtrot",
            "asset-echo",
            "asset-delta",
            "asset-charlie",
            "asset-bravo",
            "asset-alpha",
        )

        media.select_sort_field(duration_field)
        assert media.visible_asset_ids() == (
            "asset-bravo",
            "asset-charlie",
            "asset-foxtrot",
            "asset-alpha",
            "asset-echo",
            "asset-delta",
        )

        media.select_sort_direction(ascending)
        assert media.visible_asset_ids() == (
            "asset-alpha",
            "asset-echo",
            "asset-charlie",
            "asset-foxtrot",
            "asset-bravo",
            "asset-delta",
        )

        media.select_sort_field(import_order)
        media.select_sort_direction(descending)
        assert media.visible_asset_ids() == (
            "asset-foxtrot",
            "asset-echo",
            "asset-delta",
            "asset-charlie",
            "asset-alpha",
            "asset-bravo",
        )
    finally:
        _dispose(window)


def test_search_then_sort_keeps_both_and_clear_keeps_sort(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from tests.ui.support.semantic import WorkspaceDriver

    window, _ = _open_workspace(tmp_path, monkeypatch)
    try:
        media = WorkspaceDriver(window).media_panel()
        field_names = media.sort_field_names()
        media.select_sort_field(field_names[1])

        media.search_assets("clip")
        # Filter first, then the active Name sort; Echo is filtered out.
        assert media.visible_asset_ids() == (
            "asset-alpha",
            "asset-bravo",
            "asset-charlie",
        )

        media.search_assets("missing")
        assert media.visible_asset_ids() == ("asset-echo",)

        media.clear_search()
        # Clearing the search keeps the Name sort.
        assert media.visible_asset_ids() == (
            "asset-alpha",
            "asset-bravo",
            "asset-charlie",
            "asset-delta",
            "asset-echo",
            "asset-foxtrot",
        )
    finally:
        _dispose(window)


def test_search_and_sort_do_not_touch_project_or_observation_state(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.core import create_project_semantic_snapshot
    from tests.ui.support.semantic import WorkspaceDriver

    window, _ = _open_workspace(tmp_path, monkeypatch)
    try:
        runtime = _runtime_panel(window)
        panel = runtime.panel
        _wait_until(
            lambda: all(
                projection.status_token != "checking"
                for projection in panel.projections
            )
        )
        target = window.workspace.observe().tabs[0]
        session = window.workspace.get_project_session(
            tab_id=target.tab_id,
            session_id=target.session_id,
        )
        before = session.observe()
        before_snapshot = create_project_semantic_snapshot(before.project)
        before_status = _status_tokens(panel)
        before_bindings = {
            asset.id: tuple(stream.binding for stream in asset.streams)
            for asset in before.project.assets
        }
        before_revision = before.state.project_revision
        before_dirty = before.state.is_dirty
        before_history = before.editing.history.cursor
        # Representative classifications that must survive reordering.
        assert before_status["asset-bravo"] == "match"
        assert before_status["asset-charlie"] == "unverified"
        assert before_status["asset-echo"] == "missing"
        assert before_status["asset-foxtrot"] == "changed"

        media = WorkspaceDriver(window).media_panel()
        media.select_asset("asset-alpha")
        media.search_assets("clip")
        media.select_sort_field(media.sort_field_names()[1])
        media.select_sort_direction(media.sort_direction_names()[1])
        media.search_assets("missing")
        media.clear_search()
        media.filter_assets(availability="offline", usage="unused")
        assert media.visible_asset_ids() == ("asset-echo",)
        media.filter_assets(availability="all", usage="all")

        after = session.observe()
        assert (
            create_project_semantic_snapshot(after.project) == before_snapshot
        )
        assert after.state.project_revision == before_revision
        assert after.state.is_dirty == before_dirty
        assert after.editing.history.cursor == before_history
        assert _status_tokens(panel) == before_status
        assert {
            asset.id: tuple(stream.binding for stream in asset.streams)
            for asset in after.project.assets
        } == before_bindings
        # The session selection survives a filter that hides it, and the
        # state owner still holds it for when the filter is cleared.
        assert runtime.selected_asset_id == "asset-alpha"
    finally:
        _dispose(window)


def test_tab_search_and_sort_state_is_isolated(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.ui.qt import WorkspaceWindow
    from movix.core import Time
    from tests.preflight.expected_media_support import expected_media_baseline
    from tests.ui.support.semantic import WorkspaceDriver

    base = expected_media_baseline()
    media_path = tmp_path / "tab.mov"
    media_path.write_bytes(b"media")
    _install_observation(monkeypatch, base)

    def make(asset_id, name):
        return _video_asset(
            asset_id,
            media_path,
            name=name,
            duration=Time.seconds(1),
            baseline=base,
        )

    source_a = _project_file(
        tmp_path / "tab-a.movix",
        (make("asset-a1", "alpha-one"), make("asset-a2", "beta-two")),
    )
    source_b = _project_file(
        tmp_path / "tab-b.movix",
        (make("asset-b1", "gamma-one"), make("asset-b2", "delta-two")),
    )

    window = WorkspaceWindow()
    window.resize(1_200, 800)
    window.show()
    try:
        assert window.open_project(source_a) is not None
        assert window.open_project(source_b) is not None
        driver = WorkspaceDriver(window)

        driver.select_tab(0)
        media_a = driver.media_panel()
        assert media_a.visible_asset_ids() == ("asset-a1", "asset-a2")
        media_a.search_assets("alpha")
        media_a.filter_assets(usage="unused")
        media_a.select_sort_direction(media_a.sort_direction_names()[1])
        assert media_a.visible_asset_ids() == ("asset-a1",)

        driver.select_tab(1)
        media_b = driver.media_panel()
        # Tab B keeps its own default, unfiltered state.
        assert media_b.search_text() == ""
        media_b.filter_assets(usage="used")
        assert media_b.visible_asset_ids() == ()
        media_b.filter_assets(usage="all")
        assert media_b.sort_direction_text() == (
            media_b.sort_direction_names()[0]
        )
        assert media_b.visible_asset_ids() == ("asset-b1", "asset-b2")
        media_b.search_assets("gamma")

        driver.select_tab(0)
        media_a_again = driver.media_panel()
        assert media_a_again.search_text() == "alpha"
        assert media_a_again.visible_asset_ids() == ("asset-a1",)

        driver.select_tab(1)
        media_b_again = driver.media_panel()
        assert media_b_again.search_text() == "gamma"
        assert media_b_again.visible_asset_ids() == ("asset-b1",)
    finally:
        _dispose(window)


def test_import_respects_active_search_and_sort_without_mutation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.app import (
        CommandId,
        MediaImportConfirmation,
        WorkspaceCommandInvocation,
    )
    from movix.core import create_project_semantic_snapshot
    from tests.preflight.expected_media_support import expected_media_baseline
    from tests.ui.support.semantic import WorkspaceDriver

    window, _ = _open_workspace(tmp_path, monkeypatch)
    try:
        runtime = _runtime_panel(window)
        panel = runtime.panel
        _wait_until(
            lambda: all(
                projection.status_token != "checking"
                for projection in panel.projections
            )
        )
        media = WorkspaceDriver(window).media_panel()
        media.search_assets("clip")
        media.select_sort_field(media.sort_field_names()[1])

        target = window.workspace.observe().tabs[0]
        session = window.workspace.get_project_session(
            tab_id=target.tab_id,
            session_id=target.session_id,
        )
        before = session.observe()
        before_snapshot = create_project_semantic_snapshot(before.project)

        base = expected_media_baseline()
        matched = _video_asset(
            "asset-zulu",
            tmp_path / "matched.mov",
            name="zulu-clip",
            duration=None,
            baseline=base,
        )
        unmatched = _video_asset(
            "asset-yankee",
            tmp_path / "unmatched.mov",
            name="yankee-other",
            duration=None,
            baseline=base,
        )
        command_state = window._command_router.snapshot()
        result = window._command_router.dispatch(
            WorkspaceCommandInvocation(
                "search-sort-import",
                CommandId.MEDIA_IMPORT,
                command_state.workspace_revision,
                target=command_state.current_target,
                payload=MediaImportConfirmation(
                    (matched, unmatched),
                    "search-sort-import",
                ),
            )
        )
        assert window._accept_command_result(result)

        _wait_until(
            lambda: media.visible_asset_ids()
            == (
                "asset-alpha",
                "asset-bravo",
                "asset-charlie",
                "asset-zulu",
            )
        )
        media.clear_search()
        assert media.visible_asset_ids() == (
            "asset-alpha",
            "asset-bravo",
            "asset-charlie",
            "asset-delta",
            "asset-echo",
            "asset-foxtrot",
            "asset-yankee",
            "asset-zulu",
        )
        # The search/sort itself never mutated the Project; the import did.
        after = session.observe()
        assert (
            create_project_semantic_snapshot(after.project) != before_snapshot
        )
        assert after.state.project_revision == before.state.project_revision + 1
    finally:
        _dispose(window)


def test_search_hides_and_restores_selection(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from tests.ui.support.semantic import WorkspaceDriver

    window, _ = _open_workspace(tmp_path, monkeypatch)
    try:
        runtime = _runtime_panel(window)
        panel = runtime.panel
        _wait_until(
            lambda: all(
                projection.status_token != "checking"
                for projection in panel.projections
            )
        )
        media = WorkspaceDriver(window).media_panel()
        media.select_asset("asset-alpha")
        assert panel.asset_view.selected_asset_id == "asset-alpha"

        media.search_assets("missing")
        assert media.visible_asset_ids() == ("asset-echo",)
        # Hiding the selected Asset does not clear the session-only selection.
        assert panel.asset_view.selected_asset_id is None
        assert runtime.selected_asset_id == "asset-alpha"

        media.clear_search()
        assert panel.asset_view.selected_asset_id == "asset-alpha"
        assert runtime.selected_asset_id == "asset-alpha"
    finally:
        _dispose(window)


def test_empty_project_keeps_import_empty_state(tmp_path: Path) -> None:
    from movix.ui.qt import WorkspaceWindow
    from tests.ui.support.semantic import WorkspaceDriver

    source = _project_file(tmp_path / "empty.movix", ())
    window = WorkspaceWindow()
    window.resize(1_000, 700)
    window.show()
    try:
        assert window.open_project(source) is not None
        _app().processEvents()
        media = WorkspaceDriver(window).media_panel()
        assert media.visible_asset_ids() == ()
        assert media.empty_state_visible()
        assert not media.no_results_visible()
    finally:
        _dispose(window)


def test_search_and_sort_controls_use_zh_catalogue(
    qt_application: object,
) -> None:
    from PySide6.QtCore import QCoreApplication
    from movix.ui.qt._translation import _QtTranslationOwner

    owner = _QtTranslationOwner(
        application=qt_application,
        _locale_name="zh_CN",
    )
    try:
        assert QCoreApplication.translate(
            "_WorkspaceMediaPanel", "Search assets"
        ) == "搜索素材"
        assert QCoreApplication.translate(
            "_WorkspaceMediaPanel", "No matching assets."
        ) == "没有匹配的素材。"

        from PySide6.QtGui import QAction
        from PySide6.QtWidgets import QComboBox

        from movix.ui.qt._workspace_media_panel import _WorkspaceMediaPanel

        panel = _WorkspaceMediaPanel(QAction("&Import Media…"), None)
        try:
            field = panel.findChild(
                QComboBox, "movix-media-panel-sort-field"
            )
            direction = panel.findChild(
                QComboBox, "movix-media-panel-sort-direction"
            )
            assert field is not None and direction is not None
            assert tuple(
                field.itemText(index) for index in range(field.count())
            ) == ("导入顺序", "名称", "时长")
            assert tuple(
                direction.itemText(index)
                for index in range(direction.count())
            ) == ("升序", "降序")
        finally:
            panel.deleteLater()
            _app().processEvents()
    finally:
        owner.close()
