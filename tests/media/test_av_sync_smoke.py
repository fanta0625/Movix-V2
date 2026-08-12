"""Focused technical smoke coverage for the current A/V decoder boundary."""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest


REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
SMOKE_SCRIPT = REPOSITORY_ROOT / "tests" / "fixtures" / "media" / "run_av_sync_smoke.py"
pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None,
    reason="PySide6 is not installed",
)


def test_av_sync_smoke_validate_constructs_and_closes_decoders_without_audio_device() -> None:
    environment = os.environ.copy()
    environment["QT_QPA_PLATFORM"] = "offscreen"
    result = subprocess.run(
        [sys.executable, str(SMOKE_SCRIPT), "--validate"],
        cwd=REPOSITORY_ROOT,
        env=environment,
        capture_output=True,
        text=True,
        timeout=30,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    report = json.loads(result.stdout)
    assert report["mode"] == "validate"
    assert report["program_evaluated"] is True
    assert report["decoders_constructed"] is True
    assert report["audio_decoder_retained_tasks_after_close"] == 0
    assert report["video_decoder_retained_tasks_after_close"] == 0
