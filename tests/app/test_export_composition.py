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


def test_formal_composition_uses_explicit_provider_and_export_controller() -> None:
    source = (ROOT / "examples" / "timeline_viewer.py").read_text(
        encoding="utf-8"
    )

    assert "ExportCoordinator(" in source
    assert "backend=PyAVExportBackend()" in source
    assert "profile_family=STANDARD_H264_SDR_V2" in source
    assert "provider_variant=LIBX264_REFERENCE_V1" in source
    assert "QtExportController(" in source
    assert "ExportPanel(" in source
    assert "export_controller.close()" in source
