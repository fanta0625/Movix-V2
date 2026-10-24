"""Cross-process acceptance: abnormal exit, restart, explicit Recover.

The protecting process is a real child process using the real product
composition and the real on-disk candidate store. It terminates with
``os._exit`` and never runs a normal Close/Exit, so the only surviving evidence
of the unsaved edit is the candidate that was already atomically published. A
second child process then discovers and restores it.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path


CHILD = Path(__file__).with_name("_project_recovery_crash_child.py")
_TIMEOUT_SECONDS = 120


def _run_child(
    mode: str,
    workspace: Path,
    recovery: Path,
) -> subprocess.CompletedProcess[str]:
    environment = dict(os.environ)
    environment["QT_QPA_PLATFORM"] = "offscreen"
    environment["PYTHONPATH"] = str(Path(__file__).resolve().parents[2] / "src")
    completed = subprocess.run(
        [sys.executable, str(CHILD), mode, str(workspace), str(recovery)],
        capture_output=True,
        text=True,
        timeout=_TIMEOUT_SECONDS,
        env=environment,
    )
    return completed


def _last_json_line(stream: str) -> dict[str, object]:
    for line in reversed(stream.strip().splitlines()):
        candidate = line.strip()
        if candidate.startswith("{") and candidate.endswith("}"):
            return json.loads(candidate)
    raise AssertionError(f"child produced no JSON result: {stream!r}")


def test_abnormal_exit_keeps_a_published_candidate_that_a_new_process_recovers(
    tmp_path: Path,
) -> None:
    workspace_dir = tmp_path / "workspace"
    workspace_dir.mkdir()
    recovery_root = tmp_path / "recovery"

    protected = _run_child("protect", workspace_dir, recovery_root)
    assert protected.returncode == 1, protected.stderr
    outcome = _last_json_line(protected.stdout)
    assert outcome["mode"] == "protect"
    assert outcome["state"] == "usable"
    assert outcome["display_name"] == "Crash Project"
    assert outcome["protections"] == 1
    source_file = workspace_dir / "Crash Project.movix"
    assert source_file.is_file()
    assert source_file.stat().st_size == outcome["project_file_size"]
    source_bytes = source_file.read_bytes()

    # A second, independent process sees the published candidate and restores
    # it into a new dirty tab without touching the original file.
    recovered = _run_child("recover", workspace_dir, recovery_root)
    assert recovered.returncode == 0, recovered.stderr
    result = _last_json_line(recovered.stdout)
    assert result["mode"] == "recover"
    assert result["restore_status"] == "committed"
    assert result["recovered_tabs"] == 1
    assert result["is_dirty"] is True
    assert result["display_name"] == "Crash Project"
    assert result["source_file_exists"] is True
    assert result["source_file_size"] == len(source_bytes)
    assert source_file.read_bytes() == source_bytes


def test_partial_candidate_from_a_crashed_write_is_never_usable(
    tmp_path: Path,
) -> None:
    from uuid import uuid4

    workspace_dir = tmp_path / "workspace"
    workspace_dir.mkdir()
    recovery_root = tmp_path / "recovery"
    candidates = recovery_root / "candidates"
    candidates.mkdir(parents=True)
    # A crashed writer leaves an owned payload without its management manifest.
    partial = candidates / uuid4().hex
    partial.mkdir()
    (partial / "project.movix.json").write_bytes(b'{"schema": "broken"}')

    recovered = _run_child("recover", workspace_dir, recovery_root)

    assert recovered.returncode == 2
    result = _last_json_line(recovered.stdout)
    assert result["error"] == "no usable candidate"
    assert result["states"] == ["pending"]
    assert partial.is_dir()


def test_child_process_has_a_bounded_external_timeout(
    tmp_path: Path,
) -> None:
    """The acceptance runs are bounded; a hang is a failure, not a pass."""

    assert _TIMEOUT_SECONDS <= 180
    source = CHILD.read_text(encoding="utf-8")
    assert "os._exit(1)" in source
    assert "timeout=" in Path(__file__).read_text(encoding="utf-8")
