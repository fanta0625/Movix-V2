from __future__ import annotations

import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from movix.core import CoreError, Project

ROOT = Path(__file__).resolve().parents[2]
EXAMPLES = ROOT / "examples"
if str(EXAMPLES) not in sys.path:
    sys.path.insert(0, str(EXAMPLES))

from timeline_viewer import _load_project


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