"""Real Workspace admission for missing and confirmed input color."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import shutil

import pytest

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None,
    reason="PySide6 is not installed",
)

from movix.core import ColorInterpretationOrigin  # noqa: E402
from tests.ui.test_qt_workspace_window import _dispose_window

_FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "media"
_FIXTURE = _FIXTURES / "preview_project.movix.json"
_MEDIA = _FIXTURES / "preview_25fps.mp4"


def _write_unconfirmed_project(tmp_path: Path) -> Path:
    document = json.loads(_FIXTURE.read_text(encoding="utf-8"))
    document["sequence"]["color_interpretations"] = []
    path = tmp_path / "unconfirmed.movix"
    path.write_text(
        json.dumps(document, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    shutil.copyfile(_MEDIA, tmp_path / _MEDIA.name)
    return path


def test_missing_input_color_blocks_program_until_explicit_confirmation(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow
    from tests.ui.support import WorkspaceDriver

    path = _write_unconfirmed_project(tmp_path)
    window = WorkspaceWindow()
    try:
        assert window.open_project(path) is not None
        window.resize(1_920, 1_080)
        window.show()
        qt_application.processEvents()
        workspace = WorkspaceDriver(window, application=qt_application)
        timeline = workspace.timeline()
        preview = workspace.preview()
        workspace.wait_for(
            lambda: preview.error_code() == "color_confirmation_required",
            description="missing input color to block Program admission",
            observe=preview.error_code,
            timeout_ms=15_000,
        )
        assert not preview.has_preview_image()
        assert not preview.play_enabled()
        assert "Select the Clip, open Color" in preview.root.preview_text
        preview.show_scopes()
        assert preview.scopes_measurement() is None
        assert "Ready" not in preview.scopes_status()

        timeline.select_clip("clip-base-a")
        workspace.wait_for(
            lambda: preview.color_projection() is not None,
            description="Color inspector to bind the selected Clip",
            observe=preview.color_projection,
        )
        preview.click_color_control("movix-color-check-input")
        workspace.wait_for(
            preview.color_confirm_enabled,
            description="missing input color to expose the confirmation entry",
            observe=preview.color_confirm_enabled,
        )
        assert "confirm" in preview.color_input_status().lower()

        preview.click_color_control("movix-color-confirm-input")
        workspace.wait_for(
            lambda: preview.error_code() is None,
            description="confirmed input color to admit Program",
            observe=preview.error_code,
            timeout_ms=15_000,
        )
        workspace.wait_for(
            preview.has_preview_image,
            description="confirmed input color to deliver a Program frame",
            observe=preview.has_preview_image,
            timeout_ms=15_000,
        )
        assert preview.play_enabled()
        preview.show_scopes()
        workspace.wait_for(
            lambda: preview.scopes_measurement() is not None,
            description="scopes to measure the fresh admitted Program frame",
            observe=preview.scopes_measurement,
            timeout_ms=15_000,
        )

        tab = window.workspace.observe().tabs[0]
        session = window.workspace.get_project_session(
            tab_id=tab.tab_id,
            session_id=tab.session_id,
        )
        interpretations = session.observe().project.color_interpretations
        assert len(interpretations) == 1
        assert interpretations[0].origin is ColorInterpretationOrigin.CONFIRMED
        workspace.save_current_project()
    finally:
        _dispose_window(window, qt_application)

def _write_forged_interpretation_project(
    tmp_path: Path,
    *,
    origin: str,
    confirmed_fields: list[str],
) -> Path:
    document = json.loads(_FIXTURE.read_text(encoding="utf-8"))
    from movix.media import observe_video_color

    template = dict(document["sequence"]["color_interpretations"][0])
    media = tmp_path / _MEDIA.name
    shutil.copy2(_MEDIA, media)
    facts = observe_video_color(media, 0)
    template.update(
        {
            "origin": origin,
            "confirmed_fields": list(confirmed_fields),
            "source_size_bytes": facts.media_size_bytes,
            "source_modified_time_ns": facts.media_modified_time_ns,
        }
    )
    document["sequence"]["color_interpretations"] = [template]
    path = tmp_path / f"forged-{origin}.movix"
    path.write_text(
        json.dumps(document, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return path


@pytest.mark.parametrize(
    ("origin", "confirmed_fields"),
    (
        ("derived", []),
        ("confirmed", ["primaries"]),
    ),
)
def test_derived_or_partial_interpretation_cannot_authorize_grading(
    qt_application: object,
    tmp_path: Path,
    origin: str,
    confirmed_fields: list[str],
) -> None:
    from movix.ui.qt import WorkspaceWindow
    from tests.ui.support import WorkspaceDriver

    path = _write_forged_interpretation_project(
        tmp_path,
        origin=origin,
        confirmed_fields=confirmed_fields,
    )
    window = WorkspaceWindow()
    try:
        assert window.open_project(path) is not None
        window.resize(1_920, 1_080)
        window.show()
        qt_application.processEvents()
        workspace = WorkspaceDriver(window, application=qt_application)
        timeline = workspace.timeline()
        preview = workspace.preview()
        workspace.wait_for(
            lambda: preview.error_code() == "color_confirmation_required",
            description="incomplete confirmation coverage to block Program",
            observe=preview.error_code,
            timeout_ms=15_000,
        )
        assert not preview.has_preview_image()
        preview.show_scopes()
        assert preview.scopes_measurement() is None

        tab = window.workspace.observe().tabs[0]
        session = window.workspace.get_project_session(
            tab_id=tab.tab_id,
            session_id=tab.session_id,
        )
        before = session.observe()
        assert not before.state.is_dirty
        assert before.state.project_revision == 0
        assert before.editing.history.entry_count == 0

        timeline.select_clip("clip-base-a")
        workspace.wait_for(
            lambda: preview.color_projection() is not None,
            description="Color inspector to bind the incomplete Clip",
            observe=preview.color_projection,
        )
        assert not preview.color_field_enabled("movix-color-exposure")
        preview.click_color_control("movix-color-check-input")
        workspace.wait_for(
            preview.color_confirm_enabled,
            description="incomplete coverage to expose confirmation",
            observe=preview.color_confirm_enabled,
        )
        assert not preview.color_field_enabled("movix-color-exposure")
        assert not session.observe().state.is_dirty
        assert session.observe().state.project_revision == 0
        assert session.observe().editing.history.entry_count == 0

        preview.click_color_control("movix-color-confirm-input")
        workspace.wait_for(
            lambda: preview.error_code() is None,
            description="full confirmation to admit Program",
            observe=preview.error_code,
            timeout_ms=15_000,
        )
        workspace.wait_for(
            preview.has_preview_image,
            description="full confirmation to deliver a Program frame",
            observe=preview.has_preview_image,
            timeout_ms=15_000,
        )
        assert preview.color_field_enabled("movix-color-exposure")
        after = session.observe()
        assert after.state.is_dirty
        assert after.state.project_revision == 1
        assert after.editing.history.entry_count == 1
        interpretation = after.project.color_interpretations[0]
        assert interpretation.origin is ColorInterpretationOrigin.CONFIRMED
        assert {field.value for field in interpretation.confirmed_fields} == {
            "primaries",
            "transfer",
            "matrix",
            "range",
        }
        workspace.save_current_project()
    finally:
        _dispose_window(window, qt_application)
