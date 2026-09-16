from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from threading import Event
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


def _asset(
    asset_id: str,
    media_path: Path,
    *,
    baseline: object,
    streams: tuple[object, ...] | None = None,
    confirmed_stream_ids: tuple[str, ...] | None = None,
):
    from movix.core import (
        Asset,
        ContainerStreamBinding,
        FrameRate,
        LocalSemanticMediaTarget,
        MediaPathFlavor,
        StreamKind,
        Time,
        VideoStream,
    )

    values = streams or (
        VideoStream(
            id=f"{asset_id}-video",
            duration=Time.seconds(1),
            frame_rate=FrameRate(25),
            binding=ContainerStreamBinding(0, StreamKind.VIDEO, 11),
        ),
    )
    return Asset(
        id=asset_id,
        name=f"{asset_id}-long-media-name-for-elision-测试",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.WINDOWS,
            str(media_path.resolve()).replace("\\", "/"),
        ),
        expected_media_baseline=baseline,
        streams=values,
        confirmed_stream_ids=confirmed_stream_ids,
    )


def _project_file(path: Path, assets: tuple[object, ...]) -> Path:
    from tests.core.support import make_empty_project

    project = make_empty_project(name=path.stem, project_id=f"project-{path.stem}")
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


def _dispose(window) -> None:
    window.hide()
    window.deleteLater()
    _app().processEvents()


def _rows_by_asset_id(panel) -> dict[str, object]:
    return {projection.asset_id: projection for projection in panel.projections}


def _click_card(panel, asset_id: str) -> None:
    """Press one real Asset card through the same path a user pointer takes."""

    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    card = panel.asset_view.card(asset_id)
    assert card is not None
    QTest.mouseClick(
        card,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        card.rect().center(),
    )
    _app().processEvents()


def test_empty_panel_reuses_the_formal_import_action(tmp_path: Path) -> None:
    from PySide6.QtWidgets import QToolButton, QWidget
    from movix.ui.qt import WorkspaceWindow

    source = _project_file(tmp_path / "empty.movix", ())
    window = WorkspaceWindow()
    assert window.open_project(source) is not None
    runtime = window._current_runtime()
    assert runtime is not None
    panel = runtime.media_panel_runtime.panel

    assert panel.projections == ()
    assert not panel.findChild(QWidget, "movix-media-panel-empty").isHidden()
    button = panel.findChild(QToolButton, "movix-media-panel-empty-import")
    assert button is not None
    assert button.defaultAction() is window._actions["import_media"]
    _dispose(window)


def test_asset_card_tooltip_and_recheck_are_runtime_only(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.core import create_project_semantic_snapshot
    from movix.media import AssetObservedMedia
    from PySide6.QtWidgets import QLabel, QToolButton
    from movix.ui.qt import WorkspaceWindow
    from tests.preflight.expected_media_support import expected_media_baseline
    import movix.media.observation_owner as observation_owner

    media_path = tmp_path / "media" / "camera.mov"
    media_path.parent.mkdir()
    media_path.write_bytes(b"media")
    baseline = expected_media_baseline()
    source = _project_file(
        tmp_path / "rows.movix",
        (_asset("asset-camera", media_path, baseline=baseline),),
    )
    calls: list[str] = []

    def observe(asset_id, _target, *, location, **_kwargs):
        calls.append(asset_id)
        assert location is not None
        return AssetObservedMedia(asset_id, location, baseline)

    monkeypatch.setattr(observation_owner, "observe_media_target", observe)
    window = WorkspaceWindow()
    assert window.open_project(source) is not None
    runtime = window._current_runtime()
    assert runtime is not None
    media_runtime = runtime.media_panel_runtime
    panel = media_runtime.panel
    _wait_until(
        lambda: panel.projections
        and panel.projections[0].status_token == "match"
    )
    projection = panel.projections[0]
    assert projection.stream_summary == "Video only, 1 stream(s)"
    assert projection.stream_identity_summary == "Confirmed streams: Video #0"
    assert projection.duration_summary == "Duration 00:00:01"
    assert projection.status_text == "Match"
    assert projection.full_path == str(media_path.resolve()).replace("\\", "/")
    tooltip = panel.asset_view.card("asset-camera").toolTip()
    assert projection.full_path in tooltip
    assert projection.name in tooltip
    assert projection.duration_summary in tooltip
    assert projection.stream_identity_summary in tooltip
    assert projection.status_text in tooltip
    assert projection.recovery_text in tooltip
    reselect_button = panel.findChild(
        QToolButton,
        "movix-media-panel-reselect-streams",
    )
    assert reselect_button is not None and reselect_button.isEnabled()
    monkeypatch.setattr(
        window,
        "_reselect_media_streams",
        lambda *_args: None,
    )
    reselect_intents: list[str] = []
    panel.reselect_streams_requested.connect(reselect_intents.append)
    reselect_button.click()
    assert reselect_intents == ["asset-camera"]
    remove_intents: list[str] = []
    monkeypatch.setattr(window, "_remove_media_asset", lambda *_args: None)
    panel.remove_requested.connect(remove_intents.append)
    # The panel keeps no persistent Asset detail area: the card tooltip is the
    # detail surface and the grid owns the freed space.
    assert panel.findChild(QLabel, "movix-media-asset-details") is None
    assert panel.asset_view.card("asset-camera").accessibleName().startswith(
        projection.name
    )

    tab = window.workspace.observe().tabs[0]
    before = window.workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    ).observe()
    before_snapshot = create_project_semantic_snapshot(before.project)
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    panel.asset_view.setFocus()
    QTest.keyClick(panel.asset_view, Qt.Key.Key_Delete)
    assert media_runtime.selected_asset_id == "asset-camera"
    assert panel.asset_view.asset_ids() == ("asset-camera",)
    # Media focus `Delete` never reaches Timeline Clip deletion; it only
    # requests the formal Media Asset removal entry.
    assert remove_intents == ["asset-camera"]
    before_calls = len(calls)
    panel.findChild(QToolButton, "movix-media-panel-recheck").click()
    _wait_until(
        lambda: len(calls) > before_calls
        and media_runtime.subscription is None
    )
    after = window.workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    ).observe()
    assert create_project_semantic_snapshot(after.project) == before_snapshot
    assert after.state == before.state
    assert after.editing == before.editing
    _dispose(window)


def test_recheck_preserves_other_results_and_runtime_selection(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.media import AssetObservedMedia
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QToolButton
    from movix.ui.qt import WorkspaceWindow
    from tests.preflight.expected_media_support import expected_media_baseline
    import movix.media.observation_owner as observation_owner

    baseline = expected_media_baseline()
    a_media = tmp_path / "a.mov"
    b_media = tmp_path / "b.mov"
    a_media.write_bytes(b"a")
    b_media.write_bytes(b"b")
    source = _project_file(
        tmp_path / "selection.movix",
        (
            _asset("asset-a", a_media, baseline=baseline),
            _asset("asset-b", b_media, baseline=baseline),
        ),
    )
    recheck_started = Event()
    release_recheck = Event()
    a_calls = 0

    def observe(asset_id, target, *, location, **_kwargs):
        nonlocal a_calls
        if target.normalized_absolute_path.endswith("/a.mov"):
            a_calls += 1
            if a_calls == 2:
                recheck_started.set()
                assert release_recheck.wait(5)
        return AssetObservedMedia(asset_id, location, baseline)

    monkeypatch.setattr(observation_owner, "observe_media_target", observe)
    window = WorkspaceWindow()
    assert window.open_project(source) is not None
    runtime = window._current_runtime()
    assert runtime is not None
    media_runtime = runtime.media_panel_runtime
    panel = media_runtime.panel
    _wait_until(
        lambda: {
            row.status_token for row in panel.projections
        } == {"match"}
    )
    _click_card(panel, "asset-b")
    assert media_runtime.selected_asset_id == "asset-b"
    media_runtime._publish_rows()
    assert panel.asset_view.selected_asset_id == "asset-b"

    _click_card(panel, "asset-a")
    recheck = panel.findChild(QToolButton, "movix-media-panel-recheck")
    assert recheck is not None
    recheck.click()
    _wait_until(recheck_started.is_set)
    rows = _rows_by_asset_id(panel)
    assert rows["asset-a"].status_token == "checking"
    assert rows["asset-b"].status_token == "match"
    release_recheck.set()
    _wait_until(
        lambda: _rows_by_asset_id(panel)["asset-a"].status_token == "match"
    )
    assert _rows_by_asset_id(panel)["asset-b"].status_token == "match"
    _dispose(window)


def test_fast_asset_publishes_before_a_slow_asset_finishes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.media import AssetObservedMedia
    from movix.ui.qt import WorkspaceWindow
    from tests.preflight.expected_media_support import expected_media_baseline
    import movix.media.observation_owner as observation_owner

    baseline = expected_media_baseline()
    slow_media = tmp_path / "slow.mov"
    fast_media = tmp_path / "fast.mov"
    slow_media.write_bytes(b"slow")
    fast_media.write_bytes(b"fast")
    source = _project_file(
        tmp_path / "independent.movix",
        (
            _asset("asset-slow", slow_media, baseline=baseline),
            _asset("asset-fast", fast_media, baseline=baseline),
        ),
    )
    slow_started = Event()
    release_slow = Event()

    def observe(asset_id, target, *, location, **_kwargs):
        if target.normalized_absolute_path.endswith("/slow.mov"):
            slow_started.set()
            assert release_slow.wait(5)
        return AssetObservedMedia(asset_id, location, baseline)

    monkeypatch.setattr(observation_owner, "observe_media_target", observe)
    window = WorkspaceWindow()
    assert window.open_project(source) is not None
    runtime = window._current_runtime()
    assert runtime is not None
    panel = runtime.media_panel_runtime.panel
    _wait_until(slow_started.is_set)
    _wait_until(
        lambda: _rows_by_asset_id(panel)["asset-fast"].status_token == "match"
    )
    assert _rows_by_asset_id(panel)["asset-slow"].status_token == "checking"
    release_slow.set()
    _wait_until(
        lambda: _rows_by_asset_id(panel)["asset-slow"].status_token == "match"
    )
    _dispose(window)


def test_recheck_keeps_another_active_asset_checking(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.media import AssetObservedMedia
    from PySide6.QtWidgets import QToolButton
    from movix.ui.qt import WorkspaceWindow
    from tests.preflight.expected_media_support import expected_media_baseline
    import movix.media.observation_owner as observation_owner

    baseline = expected_media_baseline()
    a_media = tmp_path / "a.mov"
    b_media = tmp_path / "b.mov"
    a_media.write_bytes(b"a")
    b_media.write_bytes(b"b")
    source = _project_file(
        tmp_path / "independent-recheck.movix",
        (
            _asset("asset-a", a_media, baseline=baseline),
            _asset("asset-b", b_media, baseline=baseline),
        ),
    )
    b_started = Event()
    release_b = Event()
    a_calls = 0

    def observe(asset_id, target, *, location, **_kwargs):
        nonlocal a_calls
        if target.normalized_absolute_path.endswith("/a.mov"):
            a_calls += 1
        else:
            b_started.set()
            assert release_b.wait(5)
        return AssetObservedMedia(asset_id, location, baseline)

    monkeypatch.setattr(observation_owner, "observe_media_target", observe)
    window = WorkspaceWindow()
    assert window.open_project(source) is not None
    runtime = window._current_runtime()
    assert runtime is not None
    panel = runtime.media_panel_runtime.panel
    _wait_until(b_started.is_set)
    _wait_until(
        lambda: _rows_by_asset_id(panel)["asset-a"].status_token == "match"
    )
    assert _rows_by_asset_id(panel)["asset-b"].status_token == "checking"

    recheck = panel.findChild(QToolButton, "movix-media-panel-recheck")
    assert recheck is not None and recheck.isEnabled()
    recheck.click()
    _wait_until(
        lambda: a_calls >= 2
        and _rows_by_asset_id(panel)["asset-a"].status_token == "match"
    )
    assert _rows_by_asset_id(panel)["asset-b"].status_token == "checking"

    release_b.set()
    _wait_until(
        lambda: _rows_by_asset_id(panel)["asset-b"].status_token == "match"
    )
    _dispose(window)


def test_stale_revoke_clears_checking_and_ready_sync_resumes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.media import AssetObservedMedia
    from PySide6.QtWidgets import QToolButton
    from movix.ui.qt import WorkspaceWindow
    from tests.preflight.expected_media_support import expected_media_baseline
    import movix.media.observation_owner as observation_owner

    baseline = expected_media_baseline()
    media_path = tmp_path / "suspended.mov"
    media_path.write_bytes(b"media")
    source = _project_file(
        tmp_path / "suspended.movix",
        (_asset("asset-suspended", media_path, baseline=baseline),),
    )
    first_started = Event()
    release_first = Event()
    call_count = 0

    def observe(asset_id, _target, *, location, **_kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            first_started.set()
            assert release_first.wait(5)
        return AssetObservedMedia(asset_id, location, baseline)

    monkeypatch.setattr(observation_owner, "observe_media_target", observe)
    window = WorkspaceWindow()
    assert window.open_project(source) is not None
    runtime = window._current_runtime()
    assert runtime is not None
    media_runtime = runtime.media_panel_runtime
    panel = media_runtime.panel
    _wait_until(first_started.is_set)
    media_runtime.revoke(stale=True)
    assert media_runtime.is_suspended
    assert media_runtime.subscription is None
    assert panel.projections[0].status_token == "check_cancelled"
    recheck = panel.findChild(QToolButton, "movix-media-panel-recheck")
    assert recheck is not None and recheck.isEnabled()

    window._sync_from_workspace()
    _wait_until(
        lambda: call_count >= 2
        and panel.projections[0].status_token == "match"
    )
    assert not media_runtime.is_suspended
    release_first.set()
    _app().processEvents()
    assert panel.projections[0].status_token == "match"
    _dispose(window)


def test_panel_refreshes_after_import_undo_redo_and_save_as(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.app import (
        CommandId,
        MediaImportConfirmation,
        WorkspaceCommandInvocation,
    )
    from movix.media import AssetObservedMedia
    from movix.ui.qt import WorkspaceWindow
    from tests.preflight.expected_media_support import expected_media_baseline
    import movix.media.observation_owner as observation_owner

    media_path = tmp_path / "media" / "imported.mov"
    media_path.parent.mkdir()
    media_path.write_bytes(b"media")
    baseline = expected_media_baseline()

    def observe(asset_id, _target, *, location, **_kwargs):
        return AssetObservedMedia(asset_id, location, baseline)

    monkeypatch.setattr(observation_owner, "observe_media_target", observe)
    source = _project_file(tmp_path / "import.movix", ())
    save_as = tmp_path / "other" / "import-copy.movix"
    save_as.parent.mkdir()
    window = WorkspaceWindow()
    assert window.open_project(source) is not None
    runtime = window._current_runtime()
    assert runtime is not None
    media_runtime = runtime.media_panel_runtime
    asset = _asset("asset-imported", media_path, baseline=baseline)
    command_state = window._command_router.snapshot()
    result = window._command_router.dispatch(
        WorkspaceCommandInvocation(
            "media-panel-import",
            CommandId.MEDIA_IMPORT,
            command_state.workspace_revision,
            target=command_state.current_target,
            payload=MediaImportConfirmation((asset,), "media-panel-transaction"),
        )
    )
    assert window._accept_command_result(result)
    _wait_until(
        lambda: media_runtime.panel.projections
        and media_runtime.panel.projections[0].asset_id == "asset-imported"
        and media_runtime.panel.projections[0].status_token == "match"
    )
    assert window.undo_current().status.value == "executed"
    _wait_until(lambda: not media_runtime.panel.projections)
    assert window.redo_current().status.value == "executed"
    _wait_until(
        lambda: media_runtime.panel.projections
        and media_runtime.panel.projections[0].asset_id == "asset-imported"
        and media_runtime.panel.projections[0].status_token == "match"
    )
    assert media_runtime.plan is not None
    before_context_revision = media_runtime.plan.scope.source_context_revision
    saved = window.save_current_as(save_as)
    assert saved is not None and saved.status.value == "committed"
    _wait_until(
        lambda: media_runtime.plan is not None
        and media_runtime.plan.scope.source_context_revision
        > before_context_revision
        and media_runtime.panel.projections
        and media_runtime.panel.projections[0].status_token == "match"
    )
    _dispose(window)


def test_media_panel_zh_catalogue_has_no_english_status_fallback() -> None:
    from PySide6.QtCore import QCoreApplication
    from movix.ui.qt._translation import _QtTranslationOwner

    owner = _QtTranslationOwner(
        application=_app(),
        _locale_name="zh_CN",
    )
    try:
        assert QCoreApplication.translate(
            "_WorkspaceMediaPanel", "Recheck selected media"
        ) == "重新检查所选媒体"
        assert QCoreApplication.translate(
            "_WorkspaceMediaPanel", "Decode failure"
        ) == "解码失败"
        assert QCoreApplication.translate(
            "_WorkspaceMediaPanel", "Duration unknown"
        ) == "时长未知"
        assert QCoreApplication.translate(
            "_WorkspaceMediaPanel", "Check cancelled"
        ) == "检查已取消"
        assert QCoreApplication.translate(
            "_WorkspaceMediaPanel", "Loading representative thumbnail"
        ) == "正在加载代表缩略图"
        assert QCoreApplication.translate(
            "_WorkspaceMediaPanel", "Confirm one representative video stream"
        ) == "请确认一个代表视频流"
    finally:
        owner.close()


def test_projection_statuses_are_explicit_and_use_distinct_placeholders(
    tmp_path: Path,
) -> None:
    from movix.core import (
        AudioStream,
        ContainerStreamBinding,
        FrameRate,
        StreamKind,
        Time,
        VideoStream,
    )
    from movix.media import (
        AssetObservedMedia,
        AssetUnavailableMedia,
        AssetUnresolvedMedia,
        MediaLocationObservation,
        MediaObservationOutcome,
        MediaObservationReason,
        MediaUriKind,
    )
    from movix.ui.qt._workspace_media_panel import _projection_for_asset
    from tests.preflight.expected_media_support import expected_media_baseline

    media_path = tmp_path / "states.mov"
    media_path.write_bytes(b"media")
    baseline = expected_media_baseline()
    verified = _asset("verified", media_path, baseline=baseline)

    def observed_for(asset):
        target = asset.semantic_media_target
        return AssetObservedMedia(
            asset.id,
            MediaLocationObservation(
                target.normalized_absolute_path,
                MediaUriKind.ABSOLUTE_LOCAL,
                target.resolved_location_key,
            ),
            baseline,
        )

    observed = observed_for(verified)
    unverified = _asset("unverified", media_path, baseline=None)
    changed = _asset(
        "changed",
        media_path,
        baseline=replace(baseline, size_bytes=baseline.size_bytes + 1),
    )
    unbound = _asset(
        "unbound",
        media_path,
        baseline=baseline,
        streams=(VideoStream("unbound-video", duration=Time.seconds(1)),),
    )
    audio_only = _asset(
        "audio",
        media_path,
        baseline=baseline,
        streams=(
            AudioStream(
                "audio-stream",
                duration=Time.seconds(1),
                sample_rate=48_000,
                binding=ContainerStreamBinding(2, StreamKind.AUDIO, 99),
            ),
        ),
    )
    multi_stream = _asset(
        "multi",
        media_path,
        baseline=baseline,
        streams=(
            VideoStream(
                "multi-video",
                duration=Time.seconds(1),
                frame_rate=FrameRate(25),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 11),
            ),
            AudioStream(
                "multi-audio",
                duration=Time.seconds(2),
                sample_rate=48_000,
                binding=ContainerStreamBinding(2, StreamKind.AUDIO, 99),
            ),
        ),
    )
    missing = AssetUnavailableMedia(
        verified.id,
        observed.location,
        MediaObservationOutcome.MISSING,
        MediaObservationReason.MEDIA_FILE_MISSING,
    )
    offline = AssetUnavailableMedia(
        verified.id,
        observed.location,
        MediaObservationOutcome.OFFLINE,
        MediaObservationReason.MEDIA_ACCESS_DENIED,
    )
    decode_failure = AssetUnresolvedMedia(
        verified.id,
        observed.location,
        MediaObservationOutcome.FAILED,
        MediaObservationReason.MEDIA_OPEN_FAILED,
    )
    unsupported = AssetUnresolvedMedia(
        verified.id,
        observed.location,
        MediaObservationOutcome.UNKNOWN,
        MediaObservationReason.UNSUPPORTED_LOCATOR,
    )

    projections = {
        "checking": _projection_for_asset(verified, checking=True),
        "unverified": _projection_for_asset(
            unverified, observation=observed_for(unverified), checking=False
        ),
        "match": _projection_for_asset(
            verified, observation=observed, checking=False
        ),
        "changed": _projection_for_asset(
            changed, observation=observed_for(changed), checking=False
        ),
        "missing": _projection_for_asset(
            verified, observation=missing, checking=False
        ),
        "offline": _projection_for_asset(
            verified, observation=offline, checking=False
        ),
        "decode_failure": _projection_for_asset(
            verified, observation=decode_failure, checking=False
        ),
        "unsupported": _projection_for_asset(
            verified, observation=unsupported, checking=False
        ),
        "cancelled": _projection_for_asset(
            verified, cancelled=True, checking=False
        ),
        "unbound": _projection_for_asset(unbound, checking=False),
        "binding_mismatch": _projection_for_asset(
            audio_only, observation=observed_for(audio_only), checking=False
        ),
        "audio": _projection_for_asset(audio_only, checking=True),
        "mixed": _projection_for_asset(multi_stream, checking=True),
    }
    assert {key: item.status_token for key, item in projections.items()} == {
        "checking": "checking",
        "unverified": "unverified",
        "match": "match",
        "changed": "changed",
        "missing": "missing",
        "offline": "offline",
        "decode_failure": "decode_failure",
        "unsupported": "unsupported",
        "cancelled": "check_cancelled",
        "unbound": "unbound",
        "binding_mismatch": "binding_mismatch",
        "audio": "checking",
        "mixed": "checking",
    }
    assert projections["audio"].placeholder_token == "audio"
    assert projections["mixed"].placeholder_token == "checking"
    assert projections["changed"].placeholder_token == "changed"
    assert projections["decode_failure"].placeholder_token == "decode_failure"
    assert projections["unsupported"].thumbnail_state == "unsupported"
    assert projections["cancelled"].thumbnail_state == "cancelled"
    assert _projection_for_asset(multi_stream, checking=True).duration_summary == (
        "Stream durations differ"
    )


def test_multiple_confirmed_video_streams_require_an_explicit_representative(
    tmp_path: Path,
) -> None:
    from movix.core import (
        ContainerStreamBinding,
        FrameRate,
        StreamKind,
        Time,
        VideoStream,
    )
    from movix.ui.qt._workspace_media_panel import _projection_for_asset
    from tests.preflight.expected_media_support import expected_media_baseline

    asset = _asset(
        "multi-video",
        tmp_path / "multi-video.mov",
        baseline=expected_media_baseline(),
        streams=(
            VideoStream(
                "video-a",
                duration=Time.seconds(1),
                frame_rate=FrameRate(25),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 11),
            ),
            VideoStream(
                "video-b",
                duration=Time.seconds(1),
                frame_rate=FrameRate(25),
                binding=ContainerStreamBinding(2, StreamKind.VIDEO, 12),
            ),
        ),
        confirmed_stream_ids=("video-a", "video-b"),
    )

    projection = _projection_for_asset(asset, checking=True)

    assert projection.thumbnail_state == "no_representative_stream"
    assert projection.thumbnail_text == (
        "Confirm one representative video stream"
    )
    assert projection.placeholder_token == "no_representative_stream"


def test_formal_panel_renders_real_thumbnail_without_project_side_effects(
    tmp_path: Path,
    qt_application: object,
) -> None:
    from movix.core import (
        LocalSemanticMediaTarget,
        MediaPathFlavor,
        create_project_semantic_snapshot,
    )
    from movix.media import (
        CadenceProbeMode,
        import_probed_asset,
        probe_local_media,
    )
    from movix.ui.qt import WorkspaceWindow
    from tests.core.support import make_empty_project

    media_path = (
        Path(__file__).parents[1] / "fixtures" / "media" / "video_only.mp4"
    ).resolve()
    target_path = str(media_path).replace("\\", "/")
    project = make_empty_project(
        name="Real Thumbnail",
        project_id="real-thumbnail",
    )
    asset = import_probed_asset(
        project,
        probe_local_media(
            media_path,
            cadence_probe_mode=CadenceProbeMode.FULL_SCAN,
        ),
        asset_id="asset-real-thumbnail",
        name="Real thumbnail fixture",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.WINDOWS,
            target_path,
        ),
        confirmed_stream_ids=("video-stream-0",),
    )
    source = tmp_path / "real-thumbnail.movix"
    project.save_json(source)

    window = WorkspaceWindow()
    try:
        assert window.open_project(source) is not None
        runtime = window._current_runtime()
        assert runtime is not None
        media_runtime = runtime.media_panel_runtime
        assert media_runtime is not None
        panel = media_runtime.panel
        _wait_until(
            lambda: panel.projections
            and panel.projections[0].thumbnail_state == "ready"
        )

        projection = panel.projections[0]
        artifact = projection.thumbnail_artifact
        assert artifact is not None
        assert artifact.width_pixels > 0
        assert artifact.height_pixels > 0
        assert any(artifact.rgb_bytes)
        assert artifact.binding.container_stream_index == 0
        assert panel.asset_view.asset_ids() == ("asset-real-thumbnail",)

        tab = window.workspace.observe().tabs[0]
        before = window.workspace.get_project_session(
            tab_id=tab.tab_id,
            session_id=tab.session_id,
        ).observe()
        before_snapshot = create_project_semantic_snapshot(before.project)
        before_revision = before.state.project_revision
        window.hide()
        qt_application.processEvents()
        window.show()
        qt_application.processEvents()
        after = window.workspace.get_project_session(
            tab_id=tab.tab_id,
            session_id=tab.session_id,
        ).observe()
        assert (
            create_project_semantic_snapshot(after.project) == before_snapshot
        )
        assert after.state.project_revision == before_revision
        assert after.editing == before.editing
    finally:
        _dispose(window)


def test_tabs_keep_exact_media_runtime_scope_and_late_work_stays_closed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.media import AssetObservedMedia
    from movix.ui.qt import WorkspaceWindow
    from tests.preflight.expected_media_support import expected_media_baseline
    import movix.media.observation_owner as observation_owner

    baseline = expected_media_baseline()
    a_media = tmp_path / "a.mov"
    b_media = tmp_path / "b.mov"
    a_media.write_bytes(b"a")
    b_media.write_bytes(b"b")
    source_a = _project_file(
        tmp_path / "a.movix", (_asset("asset-a", a_media, baseline=baseline),)
    )
    source_b = _project_file(
        tmp_path / "b.movix", (_asset("asset-b", b_media, baseline=baseline),)
    )
    entered = Event()
    release = Event()

    def delayed(_operation_id, target, *, location, **_kwargs):
        if target.normalized_absolute_path.endswith("/a.mov"):
            entered.set()
            assert release.wait(5)
        assert location is not None
        asset_id = (
            "asset-a"
            if target.normalized_absolute_path.endswith("/a.mov")
            else "asset-b"
        )
        return AssetObservedMedia(asset_id, location, baseline)

    monkeypatch.setattr(observation_owner, "observe_media_target", delayed)
    window = WorkspaceWindow()
    assert window.open_project(source_a) is not None
    _wait_until(entered.is_set)
    tab_a = window.workspace.observe().tabs[0]
    runtime_a = window._tabs_by_id[tab_a.tab_id].media_panel_runtime
    assert runtime_a.plan.scope.tab_id == tab_a.tab_id
    assert window.open_project(source_b) is not None
    state = window.workspace.observe()
    tab_b = next(tab for tab in state.tabs if tab.tab_id != tab_a.tab_id)
    runtime_b = window._tabs_by_id[tab_b.tab_id].media_panel_runtime
    assert runtime_b.plan.scope.tab_id == tab_b.tab_id
    assert runtime_b.plan.scope.session_id == tab_b.session_id
    assert runtime_a.selected_asset_id == "asset-a"
    assert runtime_b.selected_asset_id == "asset-b"

    window.tab_widget.setCurrentWidget(window._tabs_by_id[tab_a.tab_id].page)
    _app().processEvents()
    assert window.close_current()
    release.set()
    _wait_until(lambda: runtime_a.is_closed)
    _wait_until(lambda: runtime_b.panel.projections[0].status_token == "match")
    assert tab_a.tab_id not in window._tabs_by_id
    assert window.workspace.observe().current_tab_id == tab_b.tab_id
    _dispose(window)
