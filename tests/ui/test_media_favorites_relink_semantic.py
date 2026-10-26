"""Favorites follow an accepted Strict Relink and never follow a refusal.

Owner: ``movix.ui.qt`` + ``movix.app.media_favorites``. These tests drive the
real Workspace controls only:

* click the Media Panel Strict Relink entry;
* in the modal review click **Choose Candidate…** (the native file chooser is
  substituted with the existing Qt dialog boundary), then wait for the strict
  check;
* click **Confirm Relink** when the check accepts it, or **Cancel** after a
  rejected check.

The observation port is substituted only to provide deterministic media
evidence (including a changed file revision for the refusal case). No test
assigns the dialog's candidate target, starts a check or rejects on the user's
behalf, and the Confirm Relink button state is asserted before every click.
"""

from __future__ import annotations

from dataclasses import replace
import importlib.util
from pathlib import Path
import time

import pytest

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None,
    reason="PySide6 is not installed",
)

from movix.app import MediaFavoritesOwner  # noqa: E402
from tests.ui.support import WorkspaceDriver  # noqa: E402
from tests.ui.support.semantic import MediaRelinkDialogDriver  # noqa: E402

_ASSET = "asset-relink-favorite"
_DRIVE_TIMEOUT_SECONDS = 20.0


def _asset(asset_id: str, media_path: Path, baseline):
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

    target = LocalSemanticMediaTarget(
        MediaPathFlavor.WINDOWS,
        str(media_path.resolve()).replace("\\", "/"),
    )
    return Asset(
        id=asset_id,
        name="Camera",
        semantic_media_target=target,
        expected_media_baseline=baseline,
        streams=(
            VideoStream(
                id=f"{asset_id}-video",
                duration=Time.seconds(1),
                frame_rate=FrameRate(25),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 11),
            ),
        ),
    )


def _project_file(path: Path, asset) -> Path:
    from tests.core.support import make_empty_project

    project = make_empty_project(
        name=path.stem, project_id=f"project-{path.stem}"
    )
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


def _target_for(path: Path):
    from movix.core import LocalSemanticMediaTarget, MediaPathFlavor

    return LocalSemanticMediaTarget(
        MediaPathFlavor.WINDOWS,
        str(path.resolve()).replace("\\", "/"),
    )


def _session(window):
    tab = next(
        item for item in window.workspace.observe().tabs if item.is_current
    )
    return window.workspace.get_project_session(
        tab_id=tab.tab_id, session_id=tab.session_id
    )


def _key(target) -> str:
    return target.normalized_absolute_path


def _open(window, driver, project: Path, asset_id: str):
    assert window.open_project(project) is not None
    window.resize(1_920, 1_080)
    window.show()
    driver.process_events()
    media = driver.media_panel()
    driver.wait_for(
        lambda: media.row(asset_id).status_token == "match",
        description="Media Panel Asset to reach a fresh match",
        observe=lambda: media.row(asset_id).status_token,
        timeout_ms=20_000,
    )
    assert media.relink_enabled() is True
    return media


def _dispose(window, application) -> None:
    window.hide()
    window.deleteLater()
    application.processEvents()


def _observe_with_baseline(monkeypatch, baseline, *, changed_candidate_key=None):
    import movix.media.observation_owner as observation_owner
    from movix.media import AssetObservedMedia

    def observe(asset_id, _target, *, location, **_kwargs):
        signature = baseline
        if (
            changed_candidate_key is not None
            and location.requested_uri == changed_candidate_key
        ):
            signature = replace(
                baseline,
                modified_time_ns=baseline.modified_time_ns + 1,
            )
        return AssetObservedMedia(asset_id, location, signature)

    monkeypatch.setattr(observation_owner, "observe_media_target", observe)


def _substitute_file_dialog(monkeypatch, candidate: Path) -> None:
    """Replace only the native chooser; the dialog code path stays real."""

    import movix.ui.qt._workspace_media_relink as relink_module

    class _FakeFileDialog:
        @staticmethod
        def getOpenFileName(*_args, **_kwargs):
            return (str(candidate), "")

    monkeypatch.setattr(relink_module, "QFileDialog", _FakeFileDialog)


def _drive_review(
    driver: WorkspaceDriver,
    *,
    accept: bool,
    state: dict[str, object],
) -> None:
    """One scheduled step of the real review interaction.

    The Media Relink entry blocks in ``QDialog.exec()``; this step runs inside
    that nested loop and only clicks production buttons.
    """

    from PySide6.QtCore import QTimer

    def step() -> None:
        dialog = MediaRelinkDialogDriver.find(driver.application)
        if time.monotonic() > float(state["deadline"]):
            state["timed_out"] = True
            if dialog is not None:
                # The driver failed to reach the expected control state; close
                # the modal review so the blocking entry returns and the test
                # fails on the recorded state instead of hanging.
                dialog.cancel()
            return
        if dialog is None:
            QTimer.singleShot(10, step)
            return
        if not state.get("chosen"):
            state["confirm_enabled_on_open"] = dialog.confirm_enabled()
            dialog.choose_candidate()
            state["chosen"] = True
            state["chosen_at"] = time.monotonic()
            QTimer.singleShot(20, step)
            return
        text = dialog.compatibility_text()
        if accept:
            if dialog.confirm_enabled():
                state["confirm_enabled_before_accept"] = True
                dialog.confirm()
                state["confirmed"] = True
                return
            QTimer.singleShot(20, step)
            return
        rejected = (
            "Candidate rejected" in text
            or "The candidate evidence was invalid" in text
        )
        if rejected or (
            not dialog.confirm_enabled()
            and "Checking candidate" not in text
            and "Waiting for complete" not in text
            and time.monotonic() - float(state["chosen_at"]) > 1.0
        ):
            state["rejected_text"] = text
            state["confirm_enabled_after_reject"] = dialog.confirm_enabled()
            dialog.cancel()
            state["cancelled"] = True
            return
        QTimer.singleShot(20, step)

    state["deadline"] = time.monotonic() + _DRIVE_TIMEOUT_SECONDS
    QTimer.singleShot(0, step)


def _drive_state() -> dict[str, object]:
    return {
        "deadline": 0.0,
        "chosen": False,
        "confirmed": False,
        "cancelled": False,
        "timed_out": False,
    }


def test_accepted_strict_relink_moves_the_favorite(
    qt_application, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from PySide6.QtCore import QTimer

    from movix.ui.qt import WorkspaceWindow
    from tests.preflight.expected_media_support import expected_media_baseline

    baseline = expected_media_baseline()
    original = tmp_path / "original.mov"
    candidate = tmp_path / "relinked.mov"
    original.write_bytes(b"original")
    candidate.write_bytes(b"candidate")
    asset = _asset(_ASSET, original, baseline)
    project = _project_file(tmp_path / "favorite-relink.movix", asset)
    owner = MediaFavoritesOwner(tmp_path / "media_favorites.json")
    assert owner.add(_key(asset.semantic_media_target)) is True
    _observe_with_baseline(monkeypatch, baseline)
    _substitute_file_dialog(monkeypatch, candidate)

    window = WorkspaceWindow(_media_favorites=owner)
    driver = WorkspaceDriver(window, application=qt_application)
    try:
        media = _open(window, driver, project, _ASSET)
        assert media.is_favorite(_ASSET) is True
        candidate_target = _target_for(candidate)
        state = _drive_state()

        # The entry blocks in the real modal review; the scheduled step runs
        # inside it and clicks Choose Candidate…, then Confirm Relink.
        QTimer.singleShot(0, lambda: _drive_review(
            driver, accept=True, state=state
        ))
        media.click_relink()

        assert state["timed_out"] is False, state
        assert state["confirmed"] is True, state
        assert state["confirm_enabled_on_open"] is False, state
        assert state["confirm_enabled_before_accept"] is True, state
        driver.wait_for(
            lambda: _session(window).observe().project.assets[0]
            .semantic_media_target == candidate_target,
            description="accepted relink to update the Asset location",
            observe=lambda: _session(window).observe().project.assets[0]
            .semantic_media_target,
            timeout_ms=20_000,
        )
        driver.wait_for(
            lambda: owner.is_favorite(_key(candidate_target)),
            description="favorite to follow the accepted location",
            observe=lambda: owner.is_favorite(_key(candidate_target)),
        )
        assert not owner.is_favorite(_key(asset.semantic_media_target))
        driver.wait_for(
            lambda: media.is_favorite(_ASSET) is True,
            description="Media Panel card to keep its favorite mark",
            observe=lambda: media.is_favorite(_ASSET),
        )
        assert media.visible_asset_ids() == (_ASSET,)
    finally:
        _dispose(window, qt_application)


def test_refused_strict_relink_does_not_move_the_favorite(
    qt_application, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from PySide6.QtCore import QTimer

    from movix.ui.qt import WorkspaceWindow
    from tests.preflight.expected_media_support import expected_media_baseline

    baseline = expected_media_baseline()
    original = tmp_path / "original-fail.mov"
    candidate = tmp_path / "changed-fail.mov"
    original.write_bytes(b"original")
    candidate.write_bytes(b"candidate")
    asset = _asset(_ASSET, original, baseline)
    project = _project_file(tmp_path / "favorite-relink-fail.movix", asset)
    owner = MediaFavoritesOwner(tmp_path / "media_favorites.json")
    original_key = _key(asset.semantic_media_target)
    assert owner.add(original_key) is True
    candidate_target = _target_for(candidate)
    _observe_with_baseline(
        monkeypatch,
        baseline,
        changed_candidate_key=_key(candidate_target),
    )
    _substitute_file_dialog(monkeypatch, candidate)

    window = WorkspaceWindow(_media_favorites=owner)
    driver = WorkspaceDriver(window, application=qt_application)
    try:
        media = _open(window, driver, project, _ASSET)
        assert media.is_favorite(_ASSET) is True
        before = _session(window).observe()
        state = _drive_state()

        QTimer.singleShot(0, lambda: _drive_review(
            driver, accept=False, state=state
        ))
        media.click_relink()

        assert state["timed_out"] is False, state
        assert state["cancelled"] is True, state
        assert state["confirm_enabled_on_open"] is False, state
        assert state["confirm_enabled_after_reject"] is False, state
        assert "Candidate rejected" in str(state["rejected_text"]), state
        assert "file revision changed" in str(state["rejected_text"]), state

        after = _session(window).observe()
        assert after.project.assets[0].semantic_media_target == (
            asset.semantic_media_target
        )
        assert after.editing == before.editing
        assert after.state == before.state
        assert owner.is_favorite(original_key) is True
        assert not owner.is_favorite(_key(candidate_target))
        assert media.is_favorite(_ASSET) is True
    finally:
        _dispose(window, qt_application)
