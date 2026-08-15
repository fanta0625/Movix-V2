import importlib
import os
from traceback import FrameSummary
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest


def _runtime_module():
    return importlib.import_module("movix.app._local_diagnostics")


def _configure_local_app_data(monkeypatch, tmp_path: Path):
    module = _runtime_module()
    local_app_data = tmp_path / "local-app-data"
    monkeypatch.setattr(module, "_resolve_local_app_data_root", lambda: local_app_data)
    return module, local_app_data


def test_runtime_writes_only_structured_lifecycle_records_in_local_app_data(
    monkeypatch,
    tmp_path: Path,
) -> None:
    module, local_app_data = _configure_local_app_data(monkeypatch, tmp_path)
    project_path = tmp_path / "Project.movix"
    project_path.write_bytes(b"unchanged project")

    runtime = module.create_local_diagnostics_runtime()
    runtime.close()

    assert runtime.log_directory == local_app_data / "Movix" / "Logs"
    assert runtime.active_log_path == runtime.log_directory / "movix.log"
    assert runtime.logging_degraded is False
    assert project_path.read_bytes() == b"unchanged project"

    log_bytes = runtime.active_log_path.read_bytes()
    assert log_bytes.count(b"\n") == 2
    assert all(byte == 10 or 32 <= byte < 127 for byte in log_bytes)
    lines = log_bytes.decode("utf-8").splitlines()
    assert len(lines) == 2
    records = [dict(field.split("=", 1) for field in line.split()) for line in lines]
    assert all(set(record) == {"run", "ordinal", "time", "source", "event"} for record in records)
    assert records[0]["run"] == records[1]["run"]
    assert [record["ordinal"] for record in records] == ["1", "2"]
    assert [record["source"] for record in records] == ["application", "application"]
    assert [record["event"] for record in records] == ["runtime_started", "runtime_stopped"]
    assert not hasattr(runtime, "record")
    assert not hasattr(runtime, "_append_redacted_line")


_UNSUPPORTED_LOG_INPUTS = (
    "AI_RAW_TEXT_LEAK: create a montage from the private prompt",
    '{"schema":"movix.project.v0.4","PROJECT_JSON_LEAK":"private timeline"}',
    "MEDIA_CONTENT_LEAK: frame pixels and transcript samples",
    "PROVIDER_OS_RAW_TEXT_LEAK: provider returned access denied for device 7",
    r"WINDOWS_PATH_LEAK=C:\Users\alice\private\Project.movix",
    "POSIX_PATH_LEAK=/var/lib/movix/private/Project.movix",
    "https://alice:URL_CREDENTIAL_LEAK@example.test/private",
    "CRLF_LEAK\r\nsource=application event=runtime_started\nFORGED_RECORD_LEAK",
)


@pytest.mark.parametrize("payload", _UNSUPPORTED_LOG_INPUTS)
def test_runtime_rejects_non_lifecycle_input_without_writing_it(
    monkeypatch,
    tmp_path: Path,
    payload: str,
) -> None:
    module, _ = _configure_local_app_data(monkeypatch, tmp_path)
    runtime = module.create_local_diagnostics_runtime()
    before = runtime.active_log_path.read_bytes()

    with pytest.raises(TypeError, match="lifecycle event"):
        runtime._record_lifecycle(payload)

    assert runtime.active_log_path.read_bytes() == before
    runtime.close()
    log_text = runtime.active_log_path.read_text(encoding="utf-8")
    assert payload not in log_text
    assert len(log_text.splitlines()) == 2
    assert "FORGED_RECORD_LEAK" not in log_text


def test_secret_redaction_remains_defense_in_depth() -> None:
    module = _runtime_module()
    redacted = module._redact_event(
        "token=TOKEN_LEAK password=PASSWORD_LEAK api_key=API_KEY_LEAK "
        r"path=C:\Users\alice\secret.movix"
    )

    assert "TOKEN_LEAK" not in redacted
    assert "PASSWORD_LEAK" not in redacted
    assert "API_KEY_LEAK" not in redacted
    assert r"C:\Users\alice" not in redacted
    assert "[REDACTED]" in redacted
    assert "[PATH]" in redacted


def test_runtime_accepts_only_private_fatal_input_and_redacts_file_stack_paths(
    monkeypatch,
    tmp_path: Path,
) -> None:
    module, _ = _configure_local_app_data(monkeypatch, tmp_path)

    class _FatalTerminalCapability:
        def __init__(self) -> None:
            self.fatal_projections = []

        def _bind_runtime(self) -> None:
            return None

        def _write_lifecycle_projection(self, projection: bytes) -> None:
            return None

        def _write_fatal_projection(self, projection: bytes) -> None:
            self.fatal_projections.append(projection)

    terminal = _FatalTerminalCapability()
    runtime = module.create_local_diagnostics_runtime(_terminal_capability=terminal)
    try:
        exec(
            compile(
                "raise RuntimeError('TOKEN_LEAK MEDIA_CONTENT_LEAK PROJECT_JSON_LEAK AI_RAW_LEAK')",
                r"C:\Users\alice\private\callback.py",
                "exec",
            ),
            {},
        )
    except RuntimeError as error:
        fatal_input = module._FatalExceptionInput(
            exception_type=type(error),
            traceback=error.__traceback__,
        )
    else:
        raise AssertionError("fatal fixture did not raise")

    runtime._record_fatal_exception(fatal_input)
    with pytest.raises(TypeError, match="private fatal exception input"):
        runtime._record_fatal_exception("free-form fatal text")

    file_projection = runtime.active_log_path.read_text(encoding="ascii")
    terminal_projection = terminal.fatal_projections
    assert len(terminal_projection) == 1
    assert "category=unknown" in file_projection
    assert "exception=RuntimeError" in file_projection
    assert "callback.py" in file_projection
    assert r"C:\Users\alice" not in file_projection
    assert r"C:\Users\alice\private\callback.py" in terminal_projection[0].decode("ascii")
    for secret in (
        "TOKEN_LEAK",
        "MEDIA_CONTENT_LEAK",
        "PROJECT_JSON_LEAK",
        "AI_RAW_LEAK",
    ):
        assert secret not in file_projection
        assert secret not in terminal_projection[0].decode("ascii")

    runtime.close()


def test_fatal_projections_filter_control_characters_from_all_dynamic_fields(
    monkeypatch,
    tmp_path: Path,
) -> None:
    module, _ = _configure_local_app_data(monkeypatch, tmp_path)

    class _FatalTerminalCapability:
        def __init__(self) -> None:
            self.fatal_projections = []

        def _bind_runtime(self) -> None:
            return None

        def _write_lifecycle_projection(self, projection: bytes) -> None:
            return None

        def _write_fatal_projection(self, projection: bytes) -> None:
            self.fatal_projections.append(projection)

    controls = "\t\x1b\x00\x85"
    exception_type = type("Callback\t\x1b\x85Failure", (RuntimeError,), {})
    monkeypatch.setattr(
        module,
        "extract_tb",
        lambda traceback: [
            FrameSummary(
                f"C:\\Users\\alice\\private\\callback{controls}.py",
                42,
                f"handler{controls}",
            )
        ],
    )
    terminal = _FatalTerminalCapability()
    runtime = module.create_local_diagnostics_runtime(_terminal_capability=terminal)

    runtime._record_fatal_exception(module._FatalExceptionInput(exception_type, None))

    file_projection = runtime.active_log_path.read_bytes()
    terminal_projection = terminal.fatal_projections[0]
    assert len(terminal.fatal_projections) == 1
    assert all(byte == 10 or 32 <= byte < 127 for byte in file_projection)
    assert all(byte == 10 or 32 <= byte < 127 for byte in terminal_projection)
    file_text = file_projection.decode("ascii")
    terminal_text = terminal_projection.decode("ascii")
    assert r"C:\Users\alice\private" not in file_text
    assert r"C:\Users\alice\private\callback" in terminal_text
    assert all(control not in file_text for control in controls)
    assert all(control not in terminal_text for control in controls)
    assert "\\x85" not in file_text
    assert "\\x85" not in terminal_text
    assert module._bounded_fatal_value("\x85") == "_"

    runtime.close()


def test_directory_failure_degrades_without_a_fallback_directory(monkeypatch, tmp_path: Path) -> None:
    module = _runtime_module()

    def fail_known_folder() -> Path:
        raise PermissionError("denied")

    monkeypatch.setattr(module, "_resolve_local_app_data_root", fail_known_folder)
    runtime = module.create_local_diagnostics_runtime()
    runtime.close()

    assert runtime.logging_degraded is True
    assert runtime.degraded_reason == "permission_denied"
    assert runtime.log_directory is None
    assert runtime.active_log_path is None
    assert list(tmp_path.iterdir()) == []


def test_rotation_and_retention_respect_active_history_age_and_total_boundaries(
    monkeypatch,
    tmp_path: Path,
) -> None:
    module, local_app_data = _configure_local_app_data(monkeypatch, tmp_path)
    assert module._MAX_ACTIVE_LOG_BYTES == 10 * 1024 * 1024
    assert module._MAX_TOTAL_LOG_BYTES == 200 * 1024 * 1024
    assert module._MAX_HISTORY_LOGS == 20
    assert module._MAX_HISTORY_AGE == timedelta(days=30)

    log_directory = local_app_data / "Movix" / "Logs"
    log_directory.mkdir(parents=True)
    active_log = log_directory / module._ACTIVE_LOG_NAME
    active_log.write_bytes(b"previous-session")

    now = datetime(2026, 8, 14, tzinfo=UTC)
    monkeypatch.setattr(module, "_utc_now", lambda: now)
    monkeypatch.setattr(module, "_MAX_ACTIVE_LOG_BYTES", 256)
    monkeypatch.setattr(module, "_MAX_TOTAL_LOG_BYTES", 512)
    monkeypatch.setattr(module, "_MAX_HISTORY_LOGS", 2)

    for index, age in enumerate((31, 3, 2, 1)):
        history = log_directory / f"{module._HISTORY_LOG_PREFIX}fixture-{index}.log"
        history.write_bytes(b"history" * 20)
        timestamp = (now - timedelta(days=age)).timestamp()
        os.utime(history, (timestamp, timestamp))

    runtime = module.create_local_diagnostics_runtime()
    runtime.close()

    histories = runtime._history_log_paths()
    assert active_log.exists()
    assert active_log.stat().st_size <= module._MAX_ACTIVE_LOG_BYTES
    assert len(histories) <= module._MAX_HISTORY_LOGS
    assert all(now - datetime.fromtimestamp(path.stat().st_mtime, tz=UTC) <= module._MAX_HISTORY_AGE for path in histories)
    assert active_log.stat().st_size + sum(path.stat().st_size for path in histories) <= module._MAX_TOTAL_LOG_BYTES
    assert runtime.logging_degraded is False


def test_new_runtime_rotates_the_previous_active_log(monkeypatch, tmp_path: Path) -> None:
    module, local_app_data = _configure_local_app_data(monkeypatch, tmp_path)
    log_directory = local_app_data / "Movix" / "Logs"
    log_directory.mkdir(parents=True)
    (log_directory / module._ACTIVE_LOG_NAME).write_text(
        "previous session",
        encoding="utf-8",
    )

    runtime = module.create_local_diagnostics_runtime()
    runtime.close()

    assert runtime.active_log_path == log_directory / module._ACTIVE_LOG_NAME
    assert runtime.active_log_path.exists()
    previous_histories = [
        history
        for history in runtime._history_log_paths()
        if history.read_text(encoding="utf-8") == "previous session"
    ]
    assert len(previous_histories) == 1
    assert previous_histories[0].name.startswith(f"{module._HISTORY_LOG_PREFIX}partial-")


def test_clean_shutdown_is_archived_as_complete_on_the_next_runtime(
    monkeypatch,
    tmp_path: Path,
) -> None:
    module, _ = _configure_local_app_data(monkeypatch, tmp_path)
    previous_runtime = module.create_local_diagnostics_runtime()
    previous_runtime.close()

    runtime = module.create_local_diagnostics_runtime()
    runtime.close()

    assert any(
        history.name.startswith(f"{module._HISTORY_LOG_PREFIX}complete-")
        for history in runtime._history_log_paths()
    )


class _WritableTerminalStream:
    closed = False

    def __init__(self) -> None:
        self.writes = []

    def flush(self) -> None:
        return None

    def writable(self) -> bool:
        return True

    def write(self, value: str) -> int:
        self.writes.append(value)
        return len(value)


def test_terminal_capability_binds_one_runtime_and_receives_only_lifecycle_projections(
    monkeypatch,
    tmp_path: Path,
) -> None:
    module, _ = _configure_local_app_data(monkeypatch, tmp_path)
    entry = importlib.import_module("movix.application_entry")
    stdout = _WritableTerminalStream()
    stderr = _WritableTerminalStream()
    capability = entry._TerminalCapability(stdout, stderr)

    runtime = module.create_local_diagnostics_runtime(_terminal_capability=capability)
    runtime.close()

    assert stdout.writes == []
    assert len(stderr.writes) == 2
    records = [
        dict(field.split("=", 1) for field in projection.split())
        for projection in stderr.writes
    ]
    assert [record["event"] for record in records] == [
        "runtime_started",
        "runtime_stopped",
    ]
    assert all(set(record) == {"run", "ordinal", "time", "source", "event"} for record in records)

    with pytest.raises(entry._BootstrapInvariantError):
        module.create_local_diagnostics_runtime(_terminal_capability=capability)


def test_terminal_loss_uses_terminator_without_runtime_close_or_file_fallback(
    monkeypatch,
    tmp_path: Path,
) -> None:
    module, local_app_data = _configure_local_app_data(monkeypatch, tmp_path)
    entry = importlib.import_module("movix.application_entry")
    termination_codes = []

    class _TerminalExit(BaseException):
        pass

    class _BrokenTerminalStream(_WritableTerminalStream):
        def write(self, value: str) -> int:
            raise OSError("terminal lost")

    def terminate(code: int) -> None:
        termination_codes.append(code)
        raise _TerminalExit()

    capability = entry._TerminalCapability(
        _WritableTerminalStream(),
        _BrokenTerminalStream(),
        terminator=terminate,
    )

    with pytest.raises(_TerminalExit):
        module.create_local_diagnostics_runtime(_terminal_capability=capability)

    active_log = local_app_data / "Movix" / "Logs" / module._ACTIVE_LOG_NAME
    assert termination_codes == [1]
    assert active_log.read_bytes() == b""


def test_terminal_short_write_uses_terminator_without_file_fallback(
    monkeypatch,
    tmp_path: Path,
) -> None:
    module, local_app_data = _configure_local_app_data(monkeypatch, tmp_path)
    entry = importlib.import_module("movix.application_entry")
    termination_codes = []

    class _TerminalExit(BaseException):
        pass

    class _ShortTerminalStream(_WritableTerminalStream):
        def write(self, value: str) -> int:
            return len(value) - 1

    def terminate(code: int) -> None:
        termination_codes.append(code)
        raise _TerminalExit()

    capability = entry._TerminalCapability(
        _WritableTerminalStream(),
        _ShortTerminalStream(),
        terminator=terminate,
    )

    with pytest.raises(_TerminalExit):
        module.create_local_diagnostics_runtime(_terminal_capability=capability)

    active_log = local_app_data / "Movix" / "Logs" / module._ACTIVE_LOG_NAME
    assert termination_codes == [1]
    assert active_log.read_bytes() == b""


def test_fatal_terminal_loss_forces_exit_before_a_file_fallback(
    monkeypatch,
    tmp_path: Path,
) -> None:
    module, _ = _configure_local_app_data(monkeypatch, tmp_path)
    entry = importlib.import_module("movix.application_entry")
    termination_codes = []

    class _TerminalExit(BaseException):
        pass

    class _TerminalStream(_WritableTerminalStream):
        broken = False

        def write(self, value: str) -> int:
            if self.broken:
                raise OSError("terminal lost")
            return super().write(value)

    def terminate(code: int) -> None:
        termination_codes.append(code)
        raise _TerminalExit()

    stderr = _TerminalStream()
    capability = entry._TerminalCapability(
        _WritableTerminalStream(),
        stderr,
        terminator=terminate,
    )
    runtime = module.create_local_diagnostics_runtime(_terminal_capability=capability)
    before = runtime.active_log_path.read_bytes()
    stderr.broken = True

    try:
        raise RuntimeError("TOKEN_LEAK")
    except RuntimeError as error:
        fatal_input = module._FatalExceptionInput(type(error), error.__traceback__)

    with pytest.raises(_TerminalExit):
        runtime._record_fatal_exception(fatal_input)

    assert termination_codes == [1]
    assert runtime.active_log_path.read_bytes() == before
