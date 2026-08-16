import importlib
import ctypes
import errno
import os
from traceback import FrameSummary
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest


def _runtime_module():
    return importlib.import_module("movix.app._local_diagnostics")


def _configure_local_app_data(monkeypatch, tmp_path: Path):
    module = _runtime_module()
    local_app_data = tmp_path / "local-app-data"
    monkeypatch.setattr(module, "_resolve_local_app_data_root", lambda: local_app_data)
    return module, local_app_data


class _DiagnosticsFatal(BaseException):
    pass


class _FakeWin32Function:
    def __init__(self, callback):
        self._callback = callback
        self.calls = []
        self.argtypes = None
        self.restype = None

    def __call__(self, *args):
        self.calls.append(args)
        return self._callback(*args)


def _install_fake_windows_api(
    monkeypatch,
    module,
    tmp_path: Path,
    *,
    identity_result: int,
    root: Path | None = None,
    known_folder_result: int = 0,
    identity_exception: BaseException | None = None,
    known_folder_exception: BaseException | None = None,
    free_exception: BaseException | None = None,
    include_family: bool = True,
    include_known_folder: bool = True,
    include_free: bool = True,
):
    allocations = []

    def get_current_package_family_name(length_pointer, family_buffer):
        assert length_pointer._obj.value == 0
        assert family_buffer is None
        if identity_exception is not None:
            raise identity_exception
        return identity_result

    def sh_get_known_folder_path(_folder_id, _flags, _token, output_pointer):
        if root is not None:
            storage = ctypes.create_unicode_buffer(str(root))
            allocations.append(storage)
            ctypes.cast(output_pointer, ctypes.POINTER(module._PWSTR))[0] = ctypes.cast(
                storage,
                module._PWSTR,
            )
        if known_folder_exception is not None:
            raise known_folder_exception
        return known_folder_result

    freed_pointers = []

    def co_task_mem_free(pointer):
        freed_pointers.append(pointer.value)
        if free_exception is not None:
            raise free_exception

    family = _FakeWin32Function(get_current_package_family_name)
    known_folder = _FakeWin32Function(sh_get_known_folder_path)
    free = _FakeWin32Function(co_task_mem_free)
    kernel32 = SimpleNamespace()
    shell32 = SimpleNamespace()
    ole32 = SimpleNamespace()
    if include_family:
        kernel32.GetCurrentPackageFamilyName = family
    if include_known_folder:
        shell32.SHGetKnownFolderPath = known_folder
    if include_free:
        ole32.CoTaskMemFree = free
    windll = SimpleNamespace(kernel32=kernel32, shell32=shell32, ole32=ole32)

    monkeypatch.setattr(module.sys, "platform", "win32")
    monkeypatch.setattr(module.ctypes, "windll", windll, raising=False)
    return SimpleNamespace(
        family=family,
        known_folder=known_folder,
        free=free,
        freed_pointers=freed_pointers,
        allocations=allocations,
    )


@pytest.mark.parametrize(
    ("identity_result", "expected_flags"),
    (
        (15700, 0),
        (122, 0x00040000),
    ),
)
def test_windows_provider_selects_exact_known_folder_flags_without_reading_family(
    monkeypatch,
    tmp_path: Path,
    identity_result: int,
    expected_flags: int,
) -> None:
    module = _runtime_module()
    root = tmp_path / "real-local-data-root"
    api = _install_fake_windows_api(
        monkeypatch,
        module,
        tmp_path,
        identity_result=identity_result,
        root=root,
    )

    assert module._resolve_local_app_data_root() == root
    assert len(api.family.calls) == 1
    assert api.known_folder.calls[0][1] == expected_flags
    assert len(api.known_folder.calls) == 1
    assert api.family.argtypes == [ctypes.POINTER(ctypes.c_uint32), module._PWSTR]
    assert api.family.restype is ctypes.c_long
    assert api.known_folder.argtypes == [
        ctypes.POINTER(module._Guid),
        ctypes.c_uint32,
        ctypes.c_void_p,
        ctypes.POINTER(module._PWSTR),
    ]
    assert api.known_folder.restype is ctypes.c_long
    assert api.free.argtypes == [ctypes.c_void_p]
    assert api.free.restype is None
    assert len(api.freed_pointers) == 1


@pytest.mark.parametrize("identity_result", (0, 1, 15701))
def test_unexpected_package_identity_is_stable_and_never_calls_known_folder(
    monkeypatch,
    tmp_path: Path,
    identity_result: int,
) -> None:
    module = _runtime_module()
    api = _install_fake_windows_api(
        monkeypatch,
        module,
        tmp_path,
        identity_result=identity_result,
    )

    runtime = module.create_local_diagnostics_runtime()
    runtime.close()

    assert runtime.degraded_reason == "package_identity_unavailable"
    assert runtime.log_directory is None
    assert runtime.active_log_path is None
    assert api.known_folder.calls == []
    assert api.freed_pointers == []
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize(
    ("identity_result", "expected_category"),
    (
        (15700, "known_folder_unavailable"),
        (122, "package_redirection_target_unavailable"),
    ),
)
def test_known_folder_failure_keeps_packaged_and_unpacked_categories_distinct(
    monkeypatch,
    tmp_path: Path,
    identity_result: int,
    expected_category: str,
) -> None:
    module = _runtime_module()
    api = _install_fake_windows_api(
        monkeypatch,
        module,
        tmp_path,
        identity_result=identity_result,
        root=tmp_path / "allocated-but-unusable-root",
        known_folder_result=1,
    )

    runtime = module.create_local_diagnostics_runtime()
    try:
        assert runtime.degraded_reason == expected_category
        assert runtime.log_directory is None
        assert runtime.active_log_path is None
        observation = runtime._log_directory_observation_for_open()
        assert observation.path is None
        assert observation.failure_category == expected_category
        with pytest.raises(OSError, match=expected_category):
            runtime._log_directory_for_open()
        assert len(api.known_folder.calls) == 1
        assert len(api.freed_pointers) == 1
        assert list(tmp_path.iterdir()) == []
    finally:
        runtime.close()


@pytest.mark.parametrize("branch", ("success", "failure", "exception"))
def test_nonempty_known_folder_pwstr_is_freed_exactly_once_on_all_branches(
    monkeypatch,
    tmp_path: Path,
    branch: str,
) -> None:
    module = _runtime_module()
    known_folder_exception = OSError("KNOWN_FOLDER_SYSTEM_FAILURE") if branch == "exception" else None
    api = _install_fake_windows_api(
        monkeypatch,
        module,
        tmp_path,
        identity_result=15700,
        root=tmp_path / "allocated-root",
        known_folder_result=1 if branch == "failure" else 0,
        known_folder_exception=known_folder_exception,
    )

    if branch == "success":
        assert module._resolve_local_app_data_root() == tmp_path / "allocated-root"
    else:
        with pytest.raises(module._LocalDataProviderError) as raised:
            module._resolve_local_app_data_root()
        assert str(raised.value) == "known_folder_unavailable"
        assert "KNOWN_FOLDER_SYSTEM_FAILURE" not in str(raised.value)

    assert len(api.freed_pointers) == 1


@pytest.mark.parametrize("error_type", (RuntimeError, _DiagnosticsFatal))
def test_package_identity_unknown_exception_propagates_without_known_folder(
    monkeypatch,
    tmp_path: Path,
    error_type: type[BaseException],
) -> None:
    module = _runtime_module()
    error = error_type("PACKAGE_IDENTITY_UNKNOWN")
    api = _install_fake_windows_api(
        monkeypatch,
        module,
        tmp_path,
        identity_result=15700,
        identity_exception=error,
    )

    with pytest.raises(error_type) as raised:
        module._resolve_local_app_data_root()

    assert raised.value is error
    assert api.known_folder.calls == []
    assert api.freed_pointers == []


@pytest.mark.parametrize("error_type", (RuntimeError, _DiagnosticsFatal))
def test_known_folder_unknown_exception_propagates_after_exactly_once_free(
    monkeypatch,
    tmp_path: Path,
    error_type: type[BaseException],
) -> None:
    module = _runtime_module()
    error = error_type("KNOWN_FOLDER_UNKNOWN")
    api = _install_fake_windows_api(
        monkeypatch,
        module,
        tmp_path,
        identity_result=15700,
        root=tmp_path / "allocated-root",
        known_folder_exception=error,
    )

    with pytest.raises(error_type) as raised:
        module._resolve_local_app_data_root()

    assert raised.value is error
    assert len(api.known_folder.calls) == 1
    assert len(api.freed_pointers) == 1


@pytest.mark.parametrize("error_type", (RuntimeError, _DiagnosticsFatal))
def test_wstring_at_unknown_exception_propagates_after_exactly_once_free(
    monkeypatch,
    tmp_path: Path,
    error_type: type[BaseException],
) -> None:
    module = _runtime_module()
    error = error_type("WSTRING_UNKNOWN")
    api = _install_fake_windows_api(
        monkeypatch,
        module,
        tmp_path,
        identity_result=15700,
        root=tmp_path / "allocated-root",
    )

    def read_wstring(_pointer):
        raise error

    monkeypatch.setattr(module.ctypes, "wstring_at", read_wstring)

    with pytest.raises(error_type) as raised:
        module._resolve_local_app_data_root()

    assert raised.value is error
    assert len(api.freed_pointers) == 1


@pytest.mark.parametrize("error", (OSError("WSTRING_OS_FAILURE"), ValueError("WSTRING_VALUE_FAILURE")))
def test_wstring_at_expected_invalid_return_errors_degrade_after_free(
    monkeypatch,
    tmp_path: Path,
    error: BaseException,
) -> None:
    module = _runtime_module()
    api = _install_fake_windows_api(
        monkeypatch,
        module,
        tmp_path,
        identity_result=15700,
        root=tmp_path / "allocated-root",
    )

    def read_wstring(_pointer):
        raise error

    monkeypatch.setattr(module.ctypes, "wstring_at", read_wstring)

    with pytest.raises(module._LocalDataProviderError) as raised:
        module._resolve_local_app_data_root()

    assert str(raised.value) == "known_folder_unavailable"
    assert len(api.freed_pointers) == 1


@pytest.mark.parametrize("error_type", (RuntimeError, _DiagnosticsFatal))
def test_co_task_mem_free_unknown_exception_propagates_after_recording_free(
    monkeypatch,
    tmp_path: Path,
    error_type: type[BaseException],
) -> None:
    module = _runtime_module()
    error = error_type("FREE_UNKNOWN")
    api = _install_fake_windows_api(
        monkeypatch,
        module,
        tmp_path,
        identity_result=15700,
        root=tmp_path / "allocated-root",
        free_exception=error,
    )

    with pytest.raises(error_type) as raised:
        module._resolve_local_app_data_root()

    assert raised.value is error
    assert len(api.freed_pointers) == 1


def test_co_task_mem_free_expected_oserror_degrades_after_exactly_once_free(
    monkeypatch,
    tmp_path: Path,
) -> None:
    module = _runtime_module()
    api = _install_fake_windows_api(
        monkeypatch,
        module,
        tmp_path,
        identity_result=15700,
        root=tmp_path / "allocated-root",
        free_exception=OSError("FREE_SYSTEM_FAILURE"),
    )

    with pytest.raises(module._LocalDataProviderError) as raised:
        module._resolve_local_app_data_root()

    assert str(raised.value) == "known_folder_unavailable"
    assert len(api.freed_pointers) == 1


def test_empty_known_folder_pwstr_is_not_freed_and_api_missing_is_stable(
    monkeypatch,
    tmp_path: Path,
) -> None:
    module = _runtime_module()
    api = _install_fake_windows_api(
        monkeypatch,
        module,
        tmp_path,
        identity_result=15700,
        known_folder_result=0,
    )

    with pytest.raises(module._LocalDataProviderError) as raised:
        module._resolve_local_app_data_root()
    assert str(raised.value) == "known_folder_unavailable"
    assert api.freed_pointers == []

    missing_family = _install_fake_windows_api(
        monkeypatch,
        module,
        tmp_path,
        identity_result=15700,
        include_family=False,
    )
    with pytest.raises(module._LocalDataProviderError) as raised:
        module._resolve_local_app_data_root()
    assert str(raised.value) == "package_identity_unavailable"
    assert missing_family.known_folder.calls == []


@pytest.mark.parametrize(
    ("include_known_folder", "include_free"),
    (
        (False, True),
        (True, False),
    ),
)
def test_known_folder_capability_missing_is_stable_without_a_flags_fallback(
    monkeypatch,
    tmp_path: Path,
    include_known_folder: bool,
    include_free: bool,
) -> None:
    module = _runtime_module()
    api = _install_fake_windows_api(
        monkeypatch,
        module,
        tmp_path,
        identity_result=122,
        include_known_folder=include_known_folder,
        include_free=include_free,
    )

    runtime = module.create_local_diagnostics_runtime()
    runtime.close()

    assert runtime.degraded_reason == "package_redirection_target_unavailable"
    assert runtime.log_directory is None
    assert runtime.active_log_path is None
    assert api.known_folder.calls == []
    assert api.freed_pointers == []


def test_runtime_writer_and_open_observation_share_one_real_provider_path_without_fallback(
    monkeypatch,
    tmp_path: Path,
) -> None:
    module = _runtime_module()
    real_root = tmp_path / "redirected-root"
    api = _install_fake_windows_api(
        monkeypatch,
        module,
        tmp_path,
        identity_result=122,
        root=real_root,
    )

    class _ForbiddenEnvironment:
        def __getitem__(self, _key):
            raise AssertionError("environment access is forbidden")

        def get(self, _key, _default=None):
            raise AssertionError("environment access is forbidden")

        def __iter__(self):
            raise AssertionError("environment access is forbidden")

    class _OsProxy:
        environ = _ForbiddenEnvironment()

        def __getattr__(self, name):
            return getattr(os, name)

    monkeypatch.setattr(module, "os", _OsProxy())

    runtime = module.create_local_diagnostics_runtime()
    try:
        expected_directory = real_root / "Movix" / "Logs"
        observation = runtime._log_directory_observation_for_open()

        assert runtime.log_directory == expected_directory
        assert runtime.active_log_path.parent == expected_directory
        assert observation.path == expected_directory
        assert runtime._log_directory_for_open() == expected_directory
        assert api.known_folder.calls[0][1] == 0x00040000
        assert "PFN_SECRET" not in str(runtime.log_directory)
    finally:
        runtime.close()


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


def test_product_projection_copy_payload_and_details_keep_distinct_privacy_scopes(
    monkeypatch,
    tmp_path: Path,
) -> None:
    module, local_app_data = _configure_local_app_data(monkeypatch, tmp_path)
    runtime = module.create_local_diagnostics_runtime()
    try:
        snapshot = runtime._product_snapshot()
        payload = runtime._copy_summary_payload()
        details = runtime._details_projection()
        directory = runtime._log_directory_observation_for_open()

        assert snapshot.errors == ("No current error recorded.",)
        assert snapshot.tasks == ("No active or recent task summary.",)
        assert str(runtime.log_directory) not in payload.text
        assert str(runtime.log_directory) in dict(details.items)["Log directory"]
        assert directory.path == runtime.log_directory
        assert directory.exists is True
        assert directory.has_logs is True
        assert directory.failure_category is None
        assert runtime._log_directory_for_open() == runtime.log_directory
        assert str(local_app_data) not in payload.text
        assert "token" not in payload.text.lower()
    finally:
        runtime.close()


def test_directory_observation_distinguishes_no_logs_and_same_path_repair(
    monkeypatch,
    tmp_path: Path,
) -> None:
    module, _ = _configure_local_app_data(monkeypatch, tmp_path)
    runtime = module.create_local_diagnostics_runtime()
    directory = runtime.log_directory
    assert directory is not None
    try:
        runtime.active_log_path.unlink()
        no_logs = runtime._log_directory_observation()
        assert no_logs.path == directory
        assert no_logs.exists is True
        assert no_logs.has_logs is False
        assert no_logs.failure_category is None

        directory.rmdir()
        missing = runtime._log_directory_observation()
        assert missing.path == directory
        assert missing.exists is False
        assert missing.has_logs is False
        assert missing.failure_category == "directory_missing"

        repaired = runtime._log_directory_observation_for_open()
        assert repaired.path == directory
        assert repaired.exists is True
        assert repaired.has_logs is False
        assert repaired.failure_category is None
    finally:
        runtime.close()


@pytest.mark.parametrize(
    ("error", "category"),
    (
        (PermissionError("PERMISSION_SENSITIVE"), "permission_denied"),
        (OSError(28, "DISK_SENSITIVE"), "disk_full"),
    ),
)
def test_open_directory_verification_returns_stable_failure_category(
    monkeypatch,
    tmp_path: Path,
    error: BaseException,
    category: str,
) -> None:
    module, _ = _configure_local_app_data(monkeypatch, tmp_path)
    runtime = module.create_local_diagnostics_runtime()
    try:
        def fail_probe(_directory: Path) -> None:
            raise error

        monkeypatch.setattr(module, "_probe_log_directory", fail_probe)
        observation = runtime._log_directory_observation_for_open()
        assert observation.path == runtime.log_directory
        assert observation.failure_category == category
        assert observation.has_logs is False
        with pytest.raises(OSError) as raised:
            runtime._log_directory_for_open()
        assert category in str(raised.value)
        assert "SENSITIVE" not in str(raised.value)
    finally:
        runtime.close()


def test_directory_replacement_is_a_stable_open_failure(
    monkeypatch,
    tmp_path: Path,
) -> None:
    module, _ = _configure_local_app_data(monkeypatch, tmp_path)
    runtime = module.create_local_diagnostics_runtime()
    directory = runtime.log_directory
    assert directory is not None
    try:
        monkeypatch.setattr(
            module.Path,
            "is_symlink",
            lambda path: path == directory,
        )
        observation = runtime._log_directory_observation_for_open()
        assert observation.path == directory
        assert observation.failure_category == "directory_replaced"
        with pytest.raises(OSError) as raised:
            runtime._log_directory_for_open()
        assert "directory_replaced" in str(raised.value)
    finally:
        runtime.close()


@pytest.mark.parametrize(
    ("error", "category"),
    (
        (OSError(errno.EACCES, "SNAPSHOT_SECRET"), "permission_denied"),
        (OSError(errno.EIO, "DETAILS_SECRET"), "directory_unavailable"),
    ),
)
def test_product_projections_map_expected_directory_oserror_to_stable_values(
    monkeypatch,
    tmp_path: Path,
    error: OSError,
    category: str,
) -> None:
    module, _ = _configure_local_app_data(monkeypatch, tmp_path)
    runtime = module.create_local_diagnostics_runtime()
    try:
        def fail_observation(**_kwargs):
            raise error

        monkeypatch.setattr(runtime, "_log_directory_observation", fail_observation)
        snapshot = runtime._product_snapshot()
        details = runtime._details_projection()
        assert snapshot.application_version
        assert snapshot.platform
        assert snapshot.capabilities
        assert snapshot.log_status == f"Unavailable: {category}"
        assert dict(details.items)["Logging state"] == f"Unavailable: {category}"
        assert dict(details.items)["Degraded reason"] == category
        assert "SECRET" not in repr(snapshot)
        assert "SECRET" not in repr(details)
    finally:
        runtime.close()


@pytest.mark.parametrize("projection", ("_product_snapshot", "_details_projection"))
@pytest.mark.parametrize("error_type", (RuntimeError, _DiagnosticsFatal))
def test_product_projections_propagate_unknown_errors_without_raw_projection(
    monkeypatch,
    tmp_path: Path,
    projection: str,
    error_type: type[BaseException],
) -> None:
    module, _ = _configure_local_app_data(monkeypatch, tmp_path)
    runtime = module.create_local_diagnostics_runtime()
    error = error_type("UNEXPECTED_DIAGNOSTICS_SECRET C:\\Users\\alice\\private")
    try:
        def fail_observation(**_kwargs):
            raise error

        monkeypatch.setattr(runtime, "_log_directory_observation", fail_observation)
        with pytest.raises(error_type) as raised:
            getattr(runtime, projection)()
        assert raised.value is error
    finally:
        runtime.close()


@pytest.mark.parametrize("error_type", (RuntimeError, _DiagnosticsFatal))
def test_directory_observation_does_not_translate_unknown_errors(
    monkeypatch,
    tmp_path: Path,
    error_type: type[BaseException],
) -> None:
    module, _ = _configure_local_app_data(monkeypatch, tmp_path)
    runtime = module.create_local_diagnostics_runtime()
    error = error_type("DIRECTORY_OBSERVATION_SECRET")
    try:
        def fail_log_scan(_directory: Path) -> bool:
            raise error

        monkeypatch.setattr(module, "_contains_movix_logs", fail_log_scan)
        with pytest.raises(error_type) as raised:
            runtime._log_directory_observation()
        assert raised.value is error
    finally:
        runtime.close()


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
