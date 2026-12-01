"""Command-line surface: argv, exit codes and the stdout/stderr boundary."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from movix.cli.main import main
from tests.cli import support


def _json_lines(text: str) -> list[object]:
    lines = [line for line in text.splitlines() if line.strip()]
    return [json.loads(line) for line in lines]


def test_json_inspect_prints_exactly_one_result_document(
    tmp_path: Path, capsys
) -> None:
    project = support.build_two_clip_project(tmp_path / "p")

    assert main(["--json", "inspect", str(project)]) == 0

    captured = capsys.readouterr()
    documents = _json_lines(captured.out)
    assert len(documents) == 1
    assert documents[0]["ok"] is True
    assert documents[0]["command"] == "inspect"
    assert captured.err == ""


def test_missing_project_argument_is_a_usage_error(capsys) -> None:
    assert main(["--json", "inspect"]) == 2

    captured = capsys.readouterr()
    document = _json_lines(captured.out)[0]
    assert document["ok"] is False
    assert document["error"]["code"]
    assert captured.err == ""


def test_unknown_option_is_a_usage_error(capsys) -> None:
    assert main(["inspect", "a.movix", "--nope"]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "unknown_option" in captured.err


def test_invalid_frame_value_is_a_usage_error(tmp_path: Path, capsys) -> None:
    project = support.build_two_clip_project(tmp_path / "p")

    assert main(["preview", str(project), "--frame", "x", "--out", "a.png"]) == 2

    captured = capsys.readouterr()
    assert "invalid_frame" in captured.err


def test_invalid_operation_json_is_a_usage_error(tmp_path: Path, capsys) -> None:
    project = support.build_two_clip_project(tmp_path / "p")

    assert (
        main(
            [
                "edit",
                str(project),
                "--out",
                str(tmp_path / "out.movix"),
                "--op",
                "{not json",
            ]
        )
        == 2
    )

    captured = capsys.readouterr()
    assert "invalid_json" in captured.err


def test_operation_failure_exits_one_and_keeps_stdout_structured(
    tmp_path: Path, capsys
) -> None:
    project = support.build_two_clip_project(tmp_path / "p")
    output = tmp_path / "out.movix"
    output.write_text("stale", encoding="utf-8")

    code = main(
        [
            "--json",
            "edit",
            str(project),
            "--out",
            str(output),
            "--op",
            json.dumps({"kind": "split_clip", "clip_id": "clip1", "timeline_frame": 10}),
        ]
    )

    assert code == 1
    document = _json_lines(capsys.readouterr().out)[0]
    assert document["ok"] is False
    assert document["error"]["code"] == "document_target_exists"
    assert output.read_text(encoding="utf-8") == "stale"


def test_json_operation_failure_prints_one_document_and_exits_one(
    tmp_path: Path, capsys
) -> None:
    project = support.build_two_clip_project(tmp_path / "p")
    target = tmp_path / "dir-as.png"
    target.mkdir()

    assert (
        main(
            [
                "--json",
                "preview",
                str(project),
                "--frame",
                "5",
                "--out",
                str(target),
            ]
        )
        == 1
    )

    captured = capsys.readouterr()
    documents = _json_lines(captured.out)
    assert len(documents) == 1
    assert documents[0]["ok"] is False
    assert documents[0]["error"]["code"] == "preview_output_invalid"
    assert captured.err == ""


def test_version_and_help_are_successful(capsys) -> None:
    assert main(["--json", "--version"]) == 0
    document = _json_lines(capsys.readouterr().out)[0]
    assert document["result"]["version"]

    assert main(["--help"]) == 0
    assert "headless commands" in capsys.readouterr().out


def test_debug_is_a_desktop_profile_only(tmp_path: Path, capsys) -> None:
    project = support.build_two_clip_project(tmp_path / "p")

    assert main(["--debug", "inspect", str(project)]) == 2

    captured = capsys.readouterr()
    assert "debug_not_supported" in captured.err


def test_operations_command_lists_the_catalog(capsys) -> None:
    assert main(["--json", "operations"]) == 0
    document = _json_lines(capsys.readouterr().out)[0]
    assert [item["kind"] for item in document["result"]["operations"]][0] == (
        "split_clip"
    )

    assert main(["operations", "extra"]) == 2


def _movix_executable() -> str:
    executable = shutil.which("movix")
    if executable is None:
        pytest.skip("the installed movix console script is not on PATH")
    return executable


def test_installed_command_streams_json_through_a_windows_subprocess(
    tmp_path: Path,
) -> None:
    project = support.build_two_clip_project(tmp_path / "p")
    directory = tmp_path / "带 空格 的目录"
    directory.mkdir()
    output = directory / "剪辑 结果.movix"
    executable = _movix_executable()

    inspected = subprocess.run(
        [executable, "--json", "inspect", str(project)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=600,
    )
    assert inspected.returncode == 0, inspected.stderr
    assert inspected.stderr == ""
    payload = _json_lines(inspected.stdout)
    assert len(payload) == 1
    assert payload[0]["result"]["project"]["duration_frames"] == 50

    edited = subprocess.run(
        [
            executable,
            "--json",
            "edit",
            str(project),
            "--out",
            str(output),
            "--op",
            json.dumps({"kind": "move_clip", "clip_id": "clip2", "track_id": "track-v1", "timeline_frame": 30}),
            "--op",
            json.dumps(
                {
                    "kind": "add_clip_effect",
                    "clip_id": "clip1",
                    "radius": {"numerator": 4, "denominator": 1},
                }
            ),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=900,
    )
    assert edited.returncode == 0, edited.stderr
    assert output.is_file()
    result = _json_lines(edited.stdout)[0]["result"]
    assert result["output_path"] == str(output.resolve())
    assert result["applied_operations"] == ["move_clip", "add_clip_effect"]


def test_installed_command_separates_usage_and_operation_failures(
    tmp_path: Path,
) -> None:
    executable = _movix_executable()

    usage = subprocess.run(
        [executable, "--json", "inspect"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=300,
    )
    assert usage.returncode == 2
    assert _json_lines(usage.stdout)[0]["ok"] is False

    missing = subprocess.run(
        [executable, "--json", "inspect", str(tmp_path / "missing.movix")],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=300,
    )
    assert missing.returncode == 1
    assert _json_lines(missing.stdout)[0]["ok"] is False


def test_installed_command_reports_the_version() -> None:
    executable = _movix_executable()
    completed = subprocess.run(
        [executable, "--version"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=300,
    )
    assert completed.returncode == 0
    assert completed.stdout.strip()


def test_module_entry_point_matches_the_console_script(
    tmp_path: Path,
) -> None:
    project = support.build_two_clip_project(tmp_path / "p")
    completed = subprocess.run(
        [sys.executable, "-m", "movix.cli", "--json", "inspect", str(project)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=600,
    )
    assert completed.returncode == 0, completed.stderr
    assert _json_lines(completed.stdout)[0]["command"] == "inspect"
