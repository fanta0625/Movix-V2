"""Public import surface and dependency direction for Export target safety."""

from __future__ import annotations

import ast
from pathlib import Path

import movix.app as app
import movix.core as core
import movix.export as export
from movix.core import LocalFileObservation
from movix.export import (
    ExportArtifact,
    ExportArtifactKind,
    ExportCleanupCode,
    ExportPublicationReport,
    local_file_matches_current,
    local_file_publication_issue,
    local_file_stale_reason,
    observe_local_file,
)


_SRC = Path(__file__).resolve().parents[2] / "src" / "movix"


def _imported_modules(path: Path) -> set[str]:
    modules: set[str] = set()
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules.add(node.module)
    return modules


def _package_modules(package: str) -> set[str]:
    return {
        ".".join(module.relative_to(_SRC).with_suffix("").parts)
        for module in (_SRC / package).rglob("*.py")
    }


def test_export_public_names_are_unique_and_resolvable() -> None:
    assert len(set(export.__all__)) == len(export.__all__)
    for name in export.__all__:
        assert getattr(export, name) is not None


def test_export_public_observations_use_their_exact_owner() -> None:
    assert export.observe_local_file is observe_local_file
    assert export.local_file_stale_reason is local_file_stale_reason
    assert export.local_file_publication_issue is local_file_publication_issue
    assert export.local_file_matches_current is local_file_matches_current
    assert export.ExportArtifact is ExportArtifact
    assert export.ExportArtifactKind is ExportArtifactKind
    assert export.ExportCleanupCode is ExportCleanupCode
    assert export.ExportPublicationReport is ExportPublicationReport
    assert LocalFileObservation is core.LocalFileObservation
    assert "ExportTargetObservation" not in export.__all__


def test_app_exports_the_observation_payload_without_export_dependency() -> None:
    assert "ExportStartCommandPayload" in app.__all__
    assert len(set(app.__all__)) == len(app.__all__)
    for module in _package_modules("app"):
        imported = _imported_modules(
            _SRC.joinpath(*module.split(".")).with_suffix(".py")
        )
        for name in imported:
            assert not name.startswith("movix.export"), (
                f"{module} must not import movix.export"
            )


def test_core_has_no_upward_dependency() -> None:
    forbidden = (
        "movix.app",
        "movix.export",
        "movix.ui",
        "movix.media",
        "movix.editing",
        "movix.preflight",
    )
    for module in _package_modules("core"):
        imported = _imported_modules(
            _SRC.joinpath(*module.split(".")).with_suffix(".py")
        )
        for name in forbidden:
            assert not any(
                value == name or value.startswith(f"{name}.")
                for value in imported
            ), f"{module} must not import {name}"


def test_export_does_not_depend_on_app_ui_or_editing() -> None:
    forbidden = ("movix.app", "movix.ui", "movix.editing")
    for module in _package_modules("export"):
        imported = _imported_modules(
            _SRC.joinpath(*module.split(".")).with_suffix(".py")
        )
        for name in forbidden:
            assert not any(
                value == name or value.startswith(f"{name}.")
                for value in imported
            ), f"{module} must not import {name}"
