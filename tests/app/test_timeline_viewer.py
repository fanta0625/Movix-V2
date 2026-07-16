from __future__ import annotations

from dataclasses import replace
import importlib.util
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from movix.core import CoreError, Project

ROOT = Path(__file__).resolve().parents[2]
EXAMPLES = ROOT / "examples"
if str(EXAMPLES) not in sys.path:
    sys.path.insert(0, str(EXAMPLES))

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
