"""The headless package publishes one unique, importable public surface."""

from __future__ import annotations


def test_cli_all_names_are_unique_and_importable() -> None:
    import movix.cli as cli

    names = cli.__all__
    assert len(names) == len(set(names))
    assert len(names) >= 24
    for name in names:
        assert hasattr(cli, name), name


def test_cli_does_not_expose_composition_internals() -> None:
    import movix.cli as cli

    for private in ("main", "mcp", "_project", "_render", "_operations"):
        assert private not in cli.__all__


def test_cli_import_does_not_load_qt() -> None:
    import subprocess
    import sys

    completed = subprocess.run(
        [
            sys.executable,
            "-c",
            "import movix.cli, sys; "
            "print(any(name == 'PySide6' or name.startswith('PySide6.') "
            "for name in sys.modules))",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=300,
    )

    assert completed.returncode == 0, completed.stderr
    assert completed.stdout.strip() == "False"
