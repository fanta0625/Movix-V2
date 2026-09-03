import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys

import pytest


_REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
_HARNESS_ROOT = _REPOSITORY_ROOT / "tools" / "windows_ssh_ui_regression"
_RUNNER_PATH = _HARNESS_ROOT / "interactive_runner.py"
_CONTROLLER_PATH = _HARNESS_ROOT / "run.ps1"
_REQUIREMENTS_PATH = _HARNESS_ROOT / "requirements.txt"


def _load_runner_module():
    spec = importlib.util.spec_from_file_location(
        "movix_windows_ssh_ui_regression_runner",
        _RUNNER_PATH,
    )
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


runner = _load_runner_module()


def _control(
    *,
    name: str,
    control_type: str,
    runtime_id: tuple[int, ...],
):
    return runner.ControlRecord(
        name=name,
        control_type=control_type,
        automation_id="",
        class_name="",
        process_id=101,
        handle=0,
        runtime_id=runtime_id,
        rectangle=(0, 0, 20, 20),
    )


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        ("Movix", True),
        ("Movix - Sample Project", True),
        ("Movix-V2 - File Explorer", False),
        ("Movix project", False),
        ("", False),
    ],
)
def test_product_title_shape_rejects_title_only_false_positives(
    title: str,
    expected: bool,
) -> None:
    assert runner.is_movix_window_title(title) is expected


def test_product_window_requires_qt_identity_and_launched_process() -> None:
    record = runner.WindowRecord(
        title="Movix - Sample Project",
        class_name="WorkspaceWindow",
        automation_id="_FatalDiagnosticsApplication.WorkspaceWindow",
        framework_id="Qt",
        process_id=101,
        handle=202,
    )

    assert runner.is_movix_product_window(
        record,
        allowed_process_ids={101, 102},
    )
    assert not runner.is_movix_product_window(
        record,
        allowed_process_ids={999},
    )
    assert not runner.is_movix_product_window(
        runner.WindowRecord(
            title=record.title,
            class_name="CabinetWClass",
            automation_id=record.automation_id,
            framework_id=record.framework_id,
            process_id=record.process_id,
            handle=record.handle,
        )
    )


def test_qquick_duplicate_runtime_ids_are_collapsed() -> None:
    first = _control(name="", control_type="Pane", runtime_id=(1, 2, 3))
    duplicate = _control(
        name="Snap",
        control_type="Text",
        runtime_id=(1, 2, 3),
    )
    distinct = _control(
        name="Timeline",
        control_type="Text",
        runtime_id=(4, 5, 6),
    )

    assert runner.deduplicate_control_records(
        (first, duplicate, distinct)
    ) == (first, distinct)


def test_missing_native_handle_is_valid_for_virtual_uia_control() -> None:
    class VirtualElementInfo:
        name = "Timeline"
        control_type = "Text"
        automation_id = ""
        class_name = "QLabel"
        process_id = 101
        handle = None
        runtime_id = (1, 2, 3)

    class VirtualWrapper:
        element_info = VirtualElementInfo()

        @staticmethod
        def rectangle():
            return None

    record = runner._control_record(VirtualWrapper())

    assert record.handle == 0
    assert record.rectangle == (0, 0, 0, 0)


def test_required_shell_controls_do_not_require_qml_snap() -> None:
    records = tuple(
        _control(
            name=next(iter(names)),
            control_type=next(iter(control_types)),
            runtime_id=(index,),
        )
        for index, (names, control_types) in enumerate(
            runner._REQUIRED_CONTROLS.values(),
            start=1,
        )
    )

    assert runner.find_missing_required_controls(records) == ()
    assert all(record.name != "Snap" for record in records)


def test_required_shell_control_report_uses_stable_check_ids() -> None:
    records = (
        _control(name="Timeline", control_type="Text", runtime_id=(1,)),
    )

    missing = runner.find_missing_required_controls(records)

    assert "timeline" not in missing
    assert "fit_sequence" in missing
    assert "product_menu" not in missing


def _run_git(repository: Path, *arguments: str) -> None:
    subprocess.run(
        ["git", "-C", str(repository), *arguments],
        check=True,
        capture_output=True,
    )


def test_git_fingerprint_includes_untracked_file_contents(
    tmp_path: Path,
) -> None:
    repository = tmp_path / "repository"
    repository.mkdir()
    _run_git(repository, "init")
    tracked = repository / "tracked.txt"
    tracked.write_text("tracked\n", encoding="utf-8")
    _run_git(repository, "add", "tracked.txt")
    subprocess.run(
        [
            "git",
            "-C",
            str(repository),
            "-c",
            "user.name=Movix Test",
            "-c",
            "user.email=movix-test@example.invalid",
            "commit",
            "-m",
            "test fixture",
        ],
        check=True,
        capture_output=True,
    )
    git_path = shutil.which("git")
    assert git_path is not None
    git_executable = Path(git_path)
    untracked = repository / "candidate.txt"
    untracked.write_text("before\n", encoding="utf-8")
    before = runner.capture_git_state(git_executable, repository)

    untracked.write_text("after\n", encoding="utf-8")
    after = runner.capture_git_state(git_executable, repository)

    assert before["dirty"] is True
    assert after["dirty"] is True
    assert before["fingerprint"] != after["fingerprint"]


def test_config_must_keep_artifacts_under_repository_tests_tmp(
    tmp_path: Path,
) -> None:
    workspace = tmp_path / "workspace"
    artifact_dir = workspace / "tests" / ".tmp" / "run"
    artifact_dir.mkdir(parents=True)
    project = workspace / "sample.movix.json"
    launcher = artifact_dir / "movix.exe"
    git_executable = artifact_dir / "git.exe"
    for path in (project, launcher, git_executable):
        path.write_text("fixture", encoding="utf-8")
    config_path = artifact_dir / "config.json"
    config_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "run_id": "run-1",
                "workspace": str(workspace),
                "project_path": str(project),
                "launcher": str(launcher),
                "git_executable": str(git_executable),
                "artifact_dir": str(artifact_dir),
                "timeout_seconds": 90,
                "expected_git_fingerprint": "a" * 64,
            }
        ),
        encoding="utf-8",
    )

    config = runner._read_config(config_path)

    assert config.artifact_dir == artifact_dir.resolve()
    assert config.expected_git_fingerprint == "a" * 64


def test_config_rejects_artifacts_outside_repository_tests_tmp(
    tmp_path: Path,
) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    project = workspace / "sample.movix.json"
    launcher = outside / "movix.exe"
    git_executable = outside / "git.exe"
    for path in (project, launcher, git_executable):
        path.write_text("fixture", encoding="utf-8")
    config_path = outside / "config.json"
    config_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "run_id": "run-1",
                "workspace": str(workspace),
                "project_path": str(project),
                "launcher": str(launcher),
                "git_executable": str(git_executable),
                "artifact_dir": str(outside),
                "timeout_seconds": 90,
                "expected_git_fingerprint": "a" * 64,
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(
        runner.HarnessError,
        match="artifact directory must be under tests/.tmp",
    ):
        runner._read_config(config_path)


def test_config_rejects_launcher_outside_run_artifact(
    tmp_path: Path,
) -> None:
    workspace = tmp_path / "workspace"
    artifact_dir = workspace / "tests" / ".tmp" / "run"
    artifact_dir.mkdir(parents=True)
    project = workspace / "sample.movix.json"
    launcher = workspace / "movix.exe"
    git_executable = artifact_dir / "git.exe"
    for path in (project, launcher, git_executable):
        path.write_text("fixture", encoding="utf-8")
    config_path = artifact_dir / "config.json"
    config_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "run_id": "run-1",
                "workspace": str(workspace),
                "project_path": str(project),
                "launcher": str(launcher),
                "git_executable": str(git_executable),
                "artifact_dir": str(artifact_dir),
                "timeout_seconds": 90,
                "expected_git_fingerprint": "a" * 64,
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(
        runner.HarnessError,
        match="launcher must be inside the run artifact directory",
    ):
        runner._read_config(config_path)


def test_controller_uses_bounded_limited_interactive_task() -> None:
    source = _CONTROLLER_PATH.read_text(encoding="utf-8")

    assert "Get-CimInstance" in source
    assert "Invoke-CimMethod" in source
    assert "-IncludeUserName" not in source
    assert "-LogonType Interactive" in source
    assert "-RunLevel Limited" in source
    assert "New-ScheduledTaskTrigger" not in source
    assert "Unregister-ScheduledTask" in source
    assert "finally" in source
    assert "-ExecutionTimeLimit" in source
    assert "-Confirm:$false" in source
    assert "-RunLevel Highest" not in source
    assert "-LogonType Password" not in source


def test_controller_installs_and_runs_the_current_working_tree() -> None:
    source = _CONTROLLER_PATH.read_text(encoding="utf-8")

    assert "--force-reinstall" in source
    assert "$workspace" in source
    assert 'Join-Path $venvRoot "Scripts\\python.exe"' in source
    assert 'Join-Path $venvRoot "Scripts\\movix.exe"' in source
    assert "expected_git_fingerprint" in source
    assert "git add" not in source
    assert "git commit" not in source
    assert "git push" not in source


def test_harness_dependency_is_isolated_and_pinned() -> None:
    assert _REQUIREMENTS_PATH.read_text(encoding="utf-8").splitlines() == [
        "comtypes==1.4.16",
        "Pillow==12.3.0",
        "pywin32==312",
        "pywinauto==0.6.9",
        "six==1.17.0",
    ]
