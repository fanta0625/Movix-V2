from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


def test_app_boundary_does_not_import_pyav_pyside_or_private_export_backend() -> None:
    source = "\n".join(
        path.read_text(encoding="utf-8")
        for path in (ROOT / "src" / "movix" / "app").glob("*.py")
    )

    assert "import av" not in source
    assert "from av" not in source
    assert "PySide6" not in source
    assert "_pyav_backend" not in source


def test_qt_export_boundary_consumes_public_state_without_project_or_time_parsing() -> None:
    qt_root = ROOT / "src" / "movix" / "ui" / "qt"
    source = "\n".join(
        (qt_root / name).read_text(encoding="utf-8")
        for name in ("export_panel.py", "export_controller.py")
    )

    assert "from movix.core" not in source
    assert "build_export_plan" not in source
    assert "resolve_encoding_spec" not in source
    assert "source_time" not in source
    assert "sample_grid" not in source
    assert "_pyav_backend" not in source


def test_native_cutover_composition_uses_one_workspace_export_runtime_route() -> None:
    example = (ROOT / "examples" / "timeline_viewer.py").read_text(
        encoding="utf-8"
    )
    shell = (ROOT / "src" / "movix" / "ui" / "qt" / "product_shell.py").read_text(
        encoding="utf-8"
    )
    runtime = (
        ROOT / "src" / "movix" / "ui" / "qt" / "_workspace_export.py"
    ).read_text(encoding="utf-8")

    assert "movix.ui.qt.application" in example
    assert "WorkspaceWindow" not in example
    assert "application_main" in example
    assert "ExportCoordinator(" not in example
    assert "QtExportController(" not in example + shell + runtime
    assert "_WorkspaceExportRuntime" in shell
    assert runtime.count("ExportCoordinator(") == 1
    assert runtime.count("PyAVExportBackend()") == 1
    assert "_bind_export_runtime" in shell
    assert "_dispatch_export_command" in shell
