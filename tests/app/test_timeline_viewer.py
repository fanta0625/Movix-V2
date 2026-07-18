from __future__ import annotations

import builtins
from dataclasses import replace
import importlib.util
import os
import subprocess
import sys
from argparse import Namespace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from movix.app import (
    ProjectStorageError,
    ProjectStorageErrorCode,
    ProjectStoragePhase,
)
from movix.core import CoreError, Project

ROOT = Path(__file__).resolve().parents[2]
EXAMPLES = ROOT / "examples"
if str(EXAMPLES) not in sys.path:
    sys.path.insert(0, str(EXAMPLES))

import timeline_viewer
from timeline_viewer import _formal_split_time, _load_project

import pytest


class TimelineViewerProjectPathContractTests(TestCase):
    def test_missing_project_json_path_is_initialized_from_demo_project(self) -> None:
        with TemporaryDirectory() as directory:
            path = Path(directory) / "new" / "project.movix.json"

            project = _load_project(path)
            restored = Project.load_json(path)
            self.assertTrue(path.is_file())
            self.assertEqual(restored.to_dict(), project.to_dict())

    def test_empty_project_json_path_is_initialized_from_demo_project(self) -> None:
        with TemporaryDirectory() as directory:
            path = Path(directory) / "project.movix.json"
            path.touch()

            project = _load_project(path)
            restored = Project.load_json(path)

            self.assertEqual(restored.to_dict(), project.to_dict())

    def test_non_empty_invalid_project_json_is_not_overwritten(self) -> None:
        with TemporaryDirectory() as directory:
            path = Path(directory) / "project.movix.json"
            contents = "not valid JSON"
            path.write_text(contents, encoding="utf-8")

            with self.assertRaises(CoreError):
                _load_project(path)

            self.assertEqual(path.read_text(encoding="utf-8"), contents)


def test_main_reports_structured_storage_error_before_qt_initialization(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    args = Namespace(
        project_json=tmp_path / "project.movix",
        bootstrap_media=tmp_path / "source.mp4",
        video_stream_index=0,
        audio_stream_index=1,
        asset_start="0",
        asset_duration="1",
        edit_rate="25/1",
        overwrite_project=True,
        exit_after_ms=None,
        timeline_id=None,
        pixels_per_second=100,
        tick_interval="1",
    )
    failure = ProjectStorageError(
        code=ProjectStorageErrorCode.WRITE_FAILED,
        message="simulated structured storage failure",
        phase=ProjectStoragePhase.WRITE,
        operation_id="viewer-storage-failure",
        path=args.project_json,
    )
    monkeypatch.setattr(timeline_viewer, "parse_args", lambda: args)

    def fail_bootstrap(request: object) -> None:
        del request
        raise failure

    monkeypatch.setattr(
        timeline_viewer,
        "bootstrap_linked_av_project",
        fail_bootstrap,
    )
    original_import = builtins.__import__
    qt_imports: list[str] = []

    def guarded_import(name: str, *values: object, **keywords: object) -> object:
        if name == "PySide6" or name.startswith("PySide6."):
            qt_imports.append(name)
            raise AssertionError("Qt initialization must not run after storage failure")
        return original_import(name, *values, **keywords)

    monkeypatch.setattr(builtins, "__import__", guarded_import)

    result = timeline_viewer.main()
    captured = capsys.readouterr()

    assert result == 2
    assert ProjectStorageErrorCode.WRITE_FAILED.value in captured.err
    assert "[write]" in captured.err
    assert "simulated structured storage failure" in captured.err
    assert "Traceback" not in captured.err
    assert qt_imports == []


@pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None
    or importlib.util.find_spec("av") is None,
    reason="formal Qt playback requires PySide6 and PyAV",
)
@pytest.mark.parametrize(
    "project_name",
    (
        "av_sync_preview_project.movix.json",
        "linked_av_unbound_project.movix.json",
        "preview_project.movix.json",
    ),
)
def test_formal_qt_composition_opens_and_closes_without_legacy_transport(
    project_name: str,
) -> None:
    project_path = ROOT / "tests" / "fixtures" / "media" / project_name
    environment = os.environ.copy()
    environment["QT_QPA_PLATFORM"] = "offscreen"

    completed = subprocess.run(
        (
            sys.executable,
            str(EXAMPLES / "timeline_viewer.py"),
            str(project_path),
            "--exit-after-ms",
            "100",
        ),
        cwd=ROOT,
        env=environment,
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )

    assert completed.returncode == 0, completed.stderr
    assert "Traceback" not in completed.stderr
    assert "QThread: Destroyed" not in completed.stderr
    assert "QObject::" not in completed.stderr


def test_formal_viewer_source_has_no_legacy_transport_timer() -> None:
    source = (EXAMPLES / "timeline_viewer.py").read_text(encoding="utf-8")

    assert "AVPreviewCoordinator(" in source
    assert "QtAVPreviewController(" in source
    assert "coordinator.preview.play(" not in source
    assert "coordinator.preview.advance(" not in source
    assert "playback_timer" not in source
    assert "RealMediaAdapter(" not in source
    assert "view.request_split(_formal_split_time(av_preview.state))" in source
    assert "view.request_split(av_preview.state.position)" not in source


def test_formal_split_uses_frame_aligned_video_time_not_continuous_position() -> None:
    from movix.app import AVPreviewCoordinator, FakePlaybackClock
    from movix.core import Time

    project_path = (
        ROOT / "tests" / "fixtures" / "media" / "av_sync_preview_project.movix.json"
    )
    project = Project.load_json(project_path)
    preview = AVPreviewCoordinator(
        project=project,
        timeline_id=project.main_timeline_id,
        clock=FakePlaybackClock(),
    )
    observation_state = replace(
        preview.state,
        position=Time(1, 10),
        video_time=Time(2, 25),
    )

    assert observation_state.position == Time(1, 10)
    assert _formal_split_time(observation_state) == Time(2, 25)
