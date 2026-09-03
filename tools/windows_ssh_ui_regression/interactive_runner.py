"""Run a bounded Movix UIA smoke inside an interactive Windows session."""

from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
from dataclasses import asdict, dataclass
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from typing import Any, Iterable, Sequence


_REPORT_SCHEMA_VERSION = 1
_PRODUCT_WINDOW_CLASS = "WorkspaceWindow"
_PRODUCT_AUTOMATION_ID_SUFFIX = ".WorkspaceWindow"
_PRODUCT_FRAMEWORK = "Qt"
_REQUIRED_CONTROLS = {
    "timeline": (frozenset({"Timeline"}), frozenset({"Text"})),
    "zoom_out": (frozenset({"Zoom Out"}), frozenset({"Button"})),
    "zoom_in": (frozenset({"Zoom In"}), frozenset({"Button"})),
    "fit_sequence": (
        frozenset({"Fit Sequence"}),
        frozenset({"Button"}),
    ),
    "fit_selection": (
        frozenset({"Fit Selection"}),
        frozenset({"Button"}),
    ),
}
_KNOWN_OPTIONAL_CONTROL_NAMES = frozenset(
    {"\u83dc\u5355", "Product Menu", "Program Monitor", "Program Settings"}
)


class HarnessError(RuntimeError):
    """A bounded harness check failed."""


@dataclass(frozen=True, slots=True)
class HarnessConfig:
    """Validated private configuration supplied by the SSH controller."""

    run_id: str
    workspace: Path
    project_path: Path
    launcher: Path
    git_executable: Path
    artifact_dir: Path
    timeout_seconds: int
    expected_git_fingerprint: str


@dataclass(frozen=True, slots=True)
class WindowRecord:
    """Small, serializable identity projection for a top-level window."""

    title: str
    class_name: str
    automation_id: str
    framework_id: str
    process_id: int
    handle: int


@dataclass(frozen=True, slots=True)
class ControlRecord:
    """Small UIA projection used for deterministic de-duplication."""

    name: str
    control_type: str
    automation_id: str
    class_name: str
    process_id: int
    handle: int
    runtime_id: tuple[int, ...]
    rectangle: tuple[int, int, int, int]


def is_movix_window_title(title: str) -> bool:
    """Return whether a title follows the formal product title shape."""

    return title == "Movix" or title.startswith("Movix - ")


def is_movix_product_window(
    record: WindowRecord,
    *,
    allowed_process_ids: set[int] | None = None,
) -> bool:
    """Identify the current product window without relying on title alone."""

    if not is_movix_window_title(record.title):
        return False
    if record.class_name != _PRODUCT_WINDOW_CLASS:
        return False
    if not record.automation_id.endswith(_PRODUCT_AUTOMATION_ID_SUFFIX):
        return False
    if record.framework_id != _PRODUCT_FRAMEWORK:
        return False
    return (
        allowed_process_ids is None
        or record.process_id in allowed_process_ids
    )


def deduplicate_control_records(
    records: Iterable[ControlRecord],
) -> tuple[ControlRecord, ...]:
    """Collapse repeated UIA projections emitted by embedded QQuick content."""

    unique: list[ControlRecord] = []
    seen: set[tuple[object, ...]] = set()
    for record in records:
        identity = _control_identity(record)
        if identity in seen:
            continue
        seen.add(identity)
        unique.append(record)
    return tuple(unique)


def _control_identity(record: ControlRecord) -> tuple[object, ...]:
    if record.runtime_id:
        return ("runtime", record.process_id, record.runtime_id)
    return (
        "fallback",
        record.process_id,
        record.handle,
        record.name,
        record.control_type,
        record.automation_id,
        record.class_name,
        record.rectangle,
    )


def find_missing_required_controls(
    records: Iterable[ControlRecord],
) -> tuple[str, ...]:
    """Return IDs for required shell controls not exposed by UIA."""

    materialized = tuple(records)
    missing = []
    for check_id, control_spec in _REQUIRED_CONTROLS.items():
        expected_names, expected_types = control_spec
        if not any(
            record.name in expected_names
            and record.control_type in expected_types
            for record in materialized
        ):
            missing.append(check_id)
    return tuple(missing)


def _is_descendant_path(path: Path, parent: Path) -> bool:
    try:
        common = os.path.commonpath((str(path), str(parent)))
    except ValueError:
        return False
    return common.casefold() == str(parent).casefold()


def _read_config(path: Path) -> HarnessConfig:
    raw = json.loads(path.read_text(encoding="utf-8-sig"))
    expected_keys = {
        "schema_version",
        "run_id",
        "workspace",
        "project_path",
        "launcher",
        "git_executable",
        "artifact_dir",
        "timeout_seconds",
        "expected_git_fingerprint",
    }
    if not isinstance(raw, dict) or set(raw) != expected_keys:
        raise HarnessError("config fields do not match schema version 1")
    if raw["schema_version"] != _REPORT_SCHEMA_VERSION:
        raise HarnessError("unsupported config schema version")

    workspace = Path(raw["workspace"]).resolve()
    project_path = Path(raw["project_path"]).resolve()
    launcher = Path(raw["launcher"]).resolve()
    git_executable = Path(raw["git_executable"]).resolve()
    artifact_dir = Path(raw["artifact_dir"]).resolve()
    timeout_seconds = raw["timeout_seconds"]
    fingerprint = raw["expected_git_fingerprint"]
    run_id = raw["run_id"]

    if not isinstance(run_id, str) or not run_id:
        raise HarnessError("run_id must be a non-empty string")
    if not workspace.is_dir():
        raise HarnessError("workspace does not exist")
    if not project_path.is_file():
        raise HarnessError("project path does not exist")
    if not launcher.is_file() or launcher.name.casefold() != "movix.exe":
        raise HarnessError("launcher must be the run-local movix.exe")
    if not git_executable.is_file():
        raise HarnessError("git executable does not exist")
    allowed_artifact_root = (workspace / "tests" / ".tmp").resolve()
    if not _is_descendant_path(artifact_dir, allowed_artifact_root):
        raise HarnessError("artifact directory must be under tests/.tmp")
    if not _is_descendant_path(launcher, artifact_dir):
        raise HarnessError("launcher must be inside the run artifact directory")
    if not isinstance(timeout_seconds, int) or not 10 <= timeout_seconds <= 600:
        raise HarnessError("timeout_seconds must be between 10 and 600")
    if (
        not isinstance(fingerprint, str)
        or len(fingerprint) != 64
        or any(character not in "0123456789abcdef" for character in fingerprint)
    ):
        raise HarnessError("expected Git fingerprint must be lowercase SHA-256")

    return HarnessConfig(
        run_id=run_id,
        workspace=workspace,
        project_path=project_path,
        launcher=launcher,
        git_executable=git_executable,
        artifact_dir=artifact_dir,
        timeout_seconds=timeout_seconds,
        expected_git_fingerprint=fingerprint,
    )


def _write_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".writing")
    temporary.write_text(
        json.dumps(value, ensure_ascii=True, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def _run_git(
    git_executable: Path,
    workspace: Path,
    arguments: Sequence[str],
    *,
    check: bool = True,
) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        [str(git_executable), "-C", str(workspace), *arguments],
        check=check,
        capture_output=True,
    )


def capture_git_state(git_executable: Path, workspace: Path) -> dict[str, Any]:
    """Fingerprint HEAD plus all tracked, staged, and untracked contents."""

    head = _run_git(
        git_executable,
        workspace,
        ("rev-parse", "HEAD"),
    ).stdout.decode("ascii").strip()
    branch_result = _run_git(
        git_executable,
        workspace,
        ("symbolic-ref", "--quiet", "--short", "HEAD"),
        check=False,
    )
    branch = branch_result.stdout.decode("utf-8", errors="replace").strip()
    status = _run_git(
        git_executable,
        workspace,
        ("status", "--porcelain=v1", "-z", "--untracked-files=all"),
    ).stdout
    working_diff = _run_git(
        git_executable,
        workspace,
        ("diff", "--binary", "--no-ext-diff"),
    ).stdout
    cached_diff = _run_git(
        git_executable,
        workspace,
        ("diff", "--cached", "--binary", "--no-ext-diff"),
    ).stdout
    untracked = _run_git(
        git_executable,
        workspace,
        ("ls-files", "--others", "--exclude-standard", "-z"),
    ).stdout

    digest = hashlib.sha256()
    for label, value in (
        (b"HEAD", head.encode("ascii")),
        (b"BRANCH", branch.encode("utf-8")),
        (b"STATUS", status),
        (b"WORKING", working_diff),
        (b"CACHED", cached_diff),
        (b"UNTRACKED", untracked),
    ):
        digest.update(label)
        digest.update(b"\0")
        digest.update(value)
        digest.update(b"\0")

    for raw_relative_path in sorted(filter(None, untracked.split(b"\0"))):
        relative_path = raw_relative_path.decode(
            "utf-8",
            errors="surrogateescape",
        )
        file_path = workspace / relative_path
        digest.update(raw_relative_path)
        digest.update(b"\0")
        if file_path.is_symlink():
            digest.update(b"SYMLINK\0")
            digest.update(os.fsencode(os.readlink(file_path)))
        elif file_path.is_file():
            with file_path.open("rb") as stream:
                while chunk := stream.read(1024 * 1024):
                    digest.update(chunk)
        digest.update(b"\0")

    return {
        "branch": branch or "(detached)",
        "head": head,
        "dirty": bool(status),
        "fingerprint": digest.hexdigest(),
    }


def _prepare_run_environment(config: HarnessConfig) -> None:
    os_temp = config.artifact_dir / "os-temp"
    pycache = config.artifact_dir / "pycache"
    os_temp.mkdir(parents=True, exist_ok=True)
    pycache.mkdir(parents=True, exist_ok=True)
    for variable in ("TMP", "TEMP", "TMPDIR"):
        os.environ[variable] = str(os_temp)
    os.environ["PYTHONPYCACHEPREFIX"] = str(pycache)


def _current_session_id() -> int:
    session_id = wintypes.DWORD()
    if not ctypes.windll.kernel32.ProcessIdToSessionId(
        os.getpid(),
        ctypes.byref(session_id),
    ):
        raise HarnessError("cannot resolve the runner Windows session")
    return int(session_id.value)


class _ProcessEntry32W(ctypes.Structure):
    _fields_ = (
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.c_size_t),
        ("th32ModuleID", wintypes.DWORD),
        ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD),
        ("pcPriClassBase", wintypes.LONG),
        ("dwFlags", wintypes.DWORD),
        ("szExeFile", wintypes.WCHAR * 260),
    )


def _process_tree(root_process_id: int) -> set[int]:
    kernel32 = ctypes.windll.kernel32
    kernel32.CreateToolhelp32Snapshot.argtypes = (
        wintypes.DWORD,
        wintypes.DWORD,
    )
    kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel32.Process32FirstW.argtypes = (
        wintypes.HANDLE,
        ctypes.POINTER(_ProcessEntry32W),
    )
    kernel32.Process32FirstW.restype = wintypes.BOOL
    kernel32.Process32NextW.argtypes = (
        wintypes.HANDLE,
        ctypes.POINTER(_ProcessEntry32W),
    )
    kernel32.Process32NextW.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    kernel32.CloseHandle.restype = wintypes.BOOL
    snapshot = kernel32.CreateToolhelp32Snapshot(0x00000002, 0)
    invalid_handle = wintypes.HANDLE(-1).value
    if snapshot == invalid_handle:
        raise HarnessError("cannot enumerate the launched process tree")

    parents: dict[int, int] = {}
    entry = _ProcessEntry32W()
    entry.dwSize = ctypes.sizeof(entry)
    try:
        has_entry = kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
        while has_entry:
            parents[int(entry.th32ProcessID)] = int(entry.th32ParentProcessID)
            has_entry = kernel32.Process32NextW(snapshot, ctypes.byref(entry))
    finally:
        kernel32.CloseHandle(snapshot)

    result = {root_process_id}
    changed = True
    while changed:
        changed = False
        for process_id, parent_process_id in parents.items():
            if parent_process_id in result and process_id not in result:
                result.add(process_id)
                changed = True
    return result


def _safe_value(target: object, attribute: str, default: Any) -> Any:
    try:
        value = getattr(target, attribute)
        result = value() if callable(value) else value
        return default if result is None else result
    except Exception:
        return default


def _window_record(wrapper: object) -> WindowRecord:
    element_info = getattr(wrapper, "element_info")
    return WindowRecord(
        title=str(_safe_value(wrapper, "window_text", "")),
        class_name=str(_safe_value(element_info, "class_name", "")),
        automation_id=str(_safe_value(element_info, "automation_id", "")),
        framework_id=str(_safe_value(element_info, "framework_id", "")),
        process_id=int(_safe_value(element_info, "process_id", 0)),
        handle=int(_safe_value(element_info, "handle", 0)),
    )


def _rectangle_tuple(wrapper: object) -> tuple[int, int, int, int]:
    rectangle = _safe_value(wrapper, "rectangle", None)
    if rectangle is None:
        return (0, 0, 0, 0)
    return (
        int(_safe_value(rectangle, "left", 0)),
        int(_safe_value(rectangle, "top", 0)),
        int(_safe_value(rectangle, "right", 0)),
        int(_safe_value(rectangle, "bottom", 0)),
    )


def _control_record(wrapper: object) -> ControlRecord:
    element_info = getattr(wrapper, "element_info")
    runtime_id = _safe_value(element_info, "runtime_id", ()) or ()
    return ControlRecord(
        name=str(_safe_value(element_info, "name", "")),
        control_type=str(_safe_value(element_info, "control_type", "")),
        automation_id=str(_safe_value(element_info, "automation_id", "")),
        class_name=str(_safe_value(element_info, "class_name", "")),
        process_id=int(_safe_value(element_info, "process_id", 0)),
        handle=int(_safe_value(element_info, "handle", 0)),
        runtime_id=tuple(int(value) for value in runtime_id),
        rectangle=_rectangle_tuple(wrapper),
    )


def _top_level_windows(desktop: object) -> list[tuple[object, WindowRecord]]:
    windows = []
    for wrapper in desktop.windows(top_level_only=True, visible_only=True):
        try:
            windows.append((wrapper, _window_record(wrapper)))
        except Exception:
            continue
    return windows


def _wait_for_product_window(
    desktop: object,
    launcher_process_id: int,
    baseline_handles: set[int],
    timeout_seconds: int,
) -> tuple[object, WindowRecord]:
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        allowed_process_ids = _process_tree(launcher_process_id)
        for wrapper, record in _top_level_windows(desktop):
            if record.handle in baseline_handles:
                continue
            if is_movix_product_window(
                record,
                allowed_process_ids=allowed_process_ids,
            ):
                return wrapper, record
        time.sleep(0.25)
    raise HarnessError(
        "formal Movix product window did not appear before timeout"
    )


def _collect_process_control_wrappers(
    desktop: object,
    process_id: int,
    *,
    limit: int = 2000,
) -> list[tuple[object, ControlRecord]]:
    collected: list[tuple[object, ControlRecord]] = []
    seen: set[tuple[object, ...]] = set()
    wrappers = desktop.windows(
        process=process_id,
        top_level_only=False,
        visible_only=False,
        enabled_only=False,
    )
    for wrapper in wrappers[:limit]:
        try:
            record = _control_record(wrapper)
        except Exception:
            continue
        key = _control_identity(record)
        if key in seen:
            continue
        seen.add(key)
        collected.append((wrapper, record))
    return collected


def _find_control(
    controls: Iterable[tuple[object, ControlRecord]],
    names: set[str] | frozenset[str],
    control_types: set[str] | frozenset[str],
) -> object:
    for wrapper, record in controls:
        if record.name in names and record.control_type in control_types:
            return wrapper
    raise HarnessError(
        "required UIA control is unavailable: " + ", ".join(sorted(names))
    )


def _wait_for_menu_items(
    desktop: object,
    product_process_id: int,
    timeout_seconds: float = 5.0,
) -> None:
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        controls = _collect_process_control_wrappers(
            desktop,
            product_process_id,
        )
        names = {
            record.name.replace("&", "")
            for _, record in controls
        }
        if {"File", "Edit"}.issubset(names):
            return
        time.sleep(0.2)
    raise HarnessError("Product Menu did not expose File and Edit through UIA")


def _contains_forbidden_console_output(value: str) -> bool:
    lowered = value.casefold()
    return "traceback (most recent call last)" in lowered or "fatal" in lowered


def _terminate_process_tree(process: subprocess.Popen[bytes]) -> None:
    if process.poll() is not None:
        return
    subprocess.run(
        ["taskkill.exe", "/PID", str(process.pid), "/T", "/F"],
        check=False,
        capture_output=True,
    )
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=10)


def _run_harness(config: HarnessConfig) -> int:
    if os.name != "nt":
        raise HarnessError("the UI regression harness requires Windows")
    _prepare_run_environment(config)

    report: dict[str, Any] = {
        "schema_version": _REPORT_SCHEMA_VERSION,
        "run_id": config.run_id,
        "status": "CONFLICT",
        "authority": (
            "technical SSH regression evidence; not formal physical GUI "
            "acceptance"
        ),
        "entry": "run-local movix.exe",
        "project_name": config.project_path.name,
        "checks": [],
        "qml_timeline_uia": {
            "status": "DEFERRED",
            "reason": (
                "current QQuick Timeline internals are not exposed as stable "
                "UIA controls; use QTest and physical-console smoke"
            ),
        },
    }
    report_path = config.artifact_dir / "report.json"
    process: subprocess.Popen[bytes] | None = None
    window: object | None = None
    stdout_stream = None
    stderr_stream = None
    forced_cleanup = False
    failure: str | None = None

    try:
        git_before = capture_git_state(config.git_executable, config.workspace)
        report["git_before"] = git_before
        if git_before["branch"] != "main":
            raise HarnessError("the harness only runs from branch main")
        if git_before["fingerprint"] != config.expected_git_fingerprint:
            raise HarnessError(
                "working tree changed after environment creation"
            )

        from pywinauto import Desktop, keyboard
        from PySide6.QtCore import qVersion

        bootstrap = {
            "status": "VERIFIED",
            "session_id": _current_session_id(),
            "python": sys.version.split()[0],
            "pyside6": importlib.metadata.version("PySide6"),
            "qt": qVersion(),
            "pywinauto": importlib.metadata.version("pywinauto"),
            "movix": importlib.metadata.version("movix-v2"),
        }
        report["interactive_import"] = bootstrap

        desktop = Desktop(backend="uia")
        existing_windows = _top_level_windows(desktop)
        existing_product_windows = [
            record
            for _, record in existing_windows
            if is_movix_product_window(record)
        ]
        if existing_product_windows:
            raise HarnessError(
                "a Movix product window already exists in the "
                "interactive session"
            )
        baseline_handles = {record.handle for _, record in existing_windows}

        stdout_path = config.artifact_dir / "movix.stdout.txt"
        stderr_path = config.artifact_dir / "movix.stderr.txt"
        stdout_stream = stdout_path.open("wb")
        stderr_stream = stderr_path.open("wb")
        process = subprocess.Popen(
            [str(config.launcher), str(config.project_path)],
            cwd=config.workspace,
            stdout=stdout_stream,
            stderr=stderr_stream,
        )
        _write_json(
            config.artifact_dir / "runtime.json",
            {"launcher_process_id": process.pid},
        )

        window, window_record = _wait_for_product_window(
            desktop,
            process.pid,
            baseline_handles,
            config.timeout_seconds,
        )
        report["window"] = asdict(window_record)
        window.set_focus()

        controls = _collect_process_control_wrappers(
            desktop,
            window_record.process_id,
        )
        records = tuple(record for _, record in controls)
        missing = find_missing_required_controls(records)
        report["uia"] = {
            "raw_count": len(controls),
            "unique_count": len(deduplicate_control_records(records)),
            "required_control_ids": sorted(_REQUIRED_CONTROLS),
            "missing_control_ids": list(missing),
            "snap_control_exposed": any(
                record.name == "Snap" for record in records
            ),
            "known_control_roles": {
                name: sorted(
                    {
                        record.control_type
                        for record in records
                        if record.name == name
                    }
                )
                for name in sorted(
                    set().union(
                        *(
                            names
                            for names, _ in _REQUIRED_CONTROLS.values()
                        )
                    ).union(_KNOWN_OPTIONAL_CONTROL_NAMES)
                )
                if any(record.name == name for record in records)
            },
        }
        if missing:
            raise HarnessError(
                "required shell controls are unavailable: " + ", ".join(missing)
            )
        report["checks"].append(
            {"id": "shell-controls", "status": "VERIFIED"}
        )

        fit_sequence = _find_control(
            controls,
            {"Fit Sequence"},
            {"Button"},
        )
        fit_sequence.click_input()
        time.sleep(0.3)
        if process.poll() is not None:
            raise HarnessError("Movix exited during Fit Sequence interaction")
        report["checks"].append(
            {"id": "fit-sequence-click", "status": "VERIFIED"}
        )

        keyboard.send_keys("%m")
        _wait_for_menu_items(desktop, window_record.process_id)
        keyboard.send_keys("{ESC}")
        report["checks"].append(
            {"id": "product-menu-open-close", "status": "VERIFIED"}
        )

        screenshot_path = config.artifact_dir / "workspace.png"
        window.capture_as_image().save(screenshot_path)
        if not screenshot_path.is_file() or screenshot_path.stat().st_size == 0:
            raise HarnessError("workspace screenshot is empty")
        report["checks"].append(
            {"id": "workspace-screenshot", "status": "VERIFIED"}
        )

        window.close()
        process.wait(timeout=15)
        if process.returncode != 0:
            raise HarnessError(
                f"formal movix entry exited with code {process.returncode}"
            )
        report["checks"].append(
            {"id": "normal-window-close", "status": "VERIFIED"}
        )
    except Exception as error:
        failure = f"{type(error).__name__}: {error}"
    finally:
        if process is not None and process.poll() is None:
            forced_cleanup = True
            try:
                _terminate_process_tree(process)
            except Exception as cleanup_error:
                cleanup_message = (
                    f"{type(cleanup_error).__name__}: {cleanup_error}"
                )
                failure = (
                    f"{failure}; cleanup failed: {cleanup_message}"
                    if failure
                    else f"cleanup failed: {cleanup_message}"
                )
        if stdout_stream is not None:
            stdout_stream.close()
        if stderr_stream is not None:
            stderr_stream.close()

        try:
            stdout_text = (
                (config.artifact_dir / "movix.stdout.txt").read_text(
                    encoding="utf-8",
                    errors="replace",
                )
                if (config.artifact_dir / "movix.stdout.txt").exists()
                else ""
            )
            stderr_text = (
                (config.artifact_dir / "movix.stderr.txt").read_text(
                    encoding="utf-8",
                    errors="replace",
                )
                if (config.artifact_dir / "movix.stderr.txt").exists()
                else ""
            )
            report["console"] = {
                "stdout_bytes": len(stdout_text.encode("utf-8")),
                "stderr_bytes": len(stderr_text.encode("utf-8")),
                "forbidden_output": (
                    _contains_forbidden_console_output(stdout_text)
                    or _contains_forbidden_console_output(stderr_text)
                ),
            }
            if report["console"]["forbidden_output"] and failure is None:
                failure = "formal movix entry emitted traceback or fatal output"
        except Exception as console_error:
            if failure is None:
                failure = f"cannot inspect console output: {console_error}"

        try:
            git_after = capture_git_state(
                config.git_executable,
                config.workspace,
            )
            report["git_after"] = git_after
            git_unchanged = (
                git_after["fingerprint"]
                == config.expected_git_fingerprint
            )
            report["git_unchanged"] = git_unchanged
            if not git_unchanged and failure is None:
                failure = (
                    "working tree changed while the UI harness was running"
                )
        except Exception as git_error:
            if failure is None:
                failure = f"cannot capture final Git state: {git_error}"

        report["forced_process_cleanup"] = forced_cleanup
        if forced_cleanup and failure is None:
            failure = "Movix required forced process cleanup"
        if failure is None:
            report["status"] = "VERIFIED"
        else:
            report["error"] = failure
        _write_json(report_path, report)

    return 0 if report["status"] == "VERIFIED" else 1


def _create_argument_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--config", type=Path)
    mode.add_argument("--fingerprint-output", type=Path)
    parser.add_argument("--workspace", type=Path)
    parser.add_argument("--git-executable", type=Path)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    arguments = _create_argument_parser().parse_args(argv)
    if arguments.fingerprint_output is not None:
        if arguments.workspace is None or arguments.git_executable is None:
            raise HarnessError(
                "fingerprint mode requires --workspace and --git-executable"
            )
        state = capture_git_state(
            arguments.git_executable.resolve(),
            arguments.workspace.resolve(),
        )
        _write_json(arguments.fingerprint_output.resolve(), state)
        return 0
    if arguments.workspace is not None or arguments.git_executable is not None:
        raise HarnessError(
            "--workspace and --git-executable are only valid in "
            "fingerprint mode"
        )
    return _run_harness(_read_config(arguments.config.resolve()))


if __name__ == "__main__":
    raise SystemExit(main())
