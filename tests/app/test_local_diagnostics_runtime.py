import importlib
import ctypes
import errno
import logging
import os
from dataclasses import replace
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


_FROZEN_DIAGNOSTICS_NOW = datetime(2026, 1, 1, tzinfo=UTC)


@pytest.fixture(autouse=True)
def _freeze_diagnostics_clock(monkeypatch) -> None:
    """Pin the diagnostics clock so second-precision projections compare stably.

    ``_product_snapshot`` and ``_copy_summary_payload`` embed the current
    second-precision ``observed_at`` time, and many tests assert that an
    unrelated diagnostic observation leaves the product projections unchanged.
    Comparing two live projections is flaky when the wall clock crosses a
    second boundary mid-test, so pin the clock for this module.
    """

    monkeypatch.setattr(
        _runtime_module(),
        "_utc_now",
        lambda: _FROZEN_DIAGNOSTICS_NOW,
    )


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
    runtime = module.create_local_diagnostics_runtime(
        _application_version="test-application-version",
    )
    try:
        def fail_observation(**_kwargs):
            raise error

        monkeypatch.setattr(runtime, "_log_directory_observation", fail_observation)
        snapshot = runtime._product_snapshot()
        details = runtime._details_projection()
        assert snapshot.application_version == "test-application-version"
        assert snapshot.build == snapshot.application_version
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

        def _write_debug_projection(self, projection: bytes) -> None:
            if projection.startswith(b"fatal "):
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

        def _write_debug_projection(self, projection: bytes) -> None:
            if projection.startswith(b"fatal "):
                self.fatal_projections.append(projection)

    controls = "\t\x1b\x00\x85"
    exception_type = type("Callback\t\x1b\x85Failure", (RuntimeError,), {})
    monkeypatch.setattr(
        module,
        "_traceback_metadata_frames",
        lambda traceback, **_kwargs: [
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


def test_canonical_fatal_projection_keeps_debug_chain_and_path_out_of_other_profiles(
    monkeypatch,
    tmp_path: Path,
) -> None:
    module, _ = _configure_local_app_data(monkeypatch, tmp_path)

    class _Terminal:
        def __init__(self) -> None:
            self.projections = []

        def _bind_runtime(self) -> None:
            return None

        def _write_debug_projection(self, projection: bytes) -> None:
            self.projections.append(projection)

    terminal = _Terminal()
    runtime = module.create_local_diagnostics_runtime(_terminal_capability=terminal)
    source_line = "SOURCE_LINE_TOKEN_LEAK MEDIA_BYTES PROJECT_JSON AI_RAW"
    try:
        exec(
            compile(
                "try:\n"
                "    raise ValueError('TOKEN_LEAK credential=SECRET_LEAK')\n"
                "except ValueError as cause:\n"
                "    cause.add_note('NOTE_TOKEN_LEAK')\n"
                f"    {source_line!r}\n"
                "    raise RuntimeError('ARGS_TOKEN_LEAK') from cause\n",
                r"C:\Users\alice\private\fatal_callback.py",
                "exec",
            ),
            {},
        )
    except RuntimeError as error:
        fatal_input = module._FatalExceptionInput(type(error), error.__traceback__, error)
        observation = module._canonical_fatal_observation(
            run_id="d" * 32,
            ordinal=1,
            timestamp="2026-08-17T00:00:00.000+00:00",
            fatal_input=fatal_input,
        )
        profiles = module._project_canonical_observation(observation)
        assert profiles.view is None
        assert profiles.copy is None
        runtime._record_fatal_exception(fatal_input)
    else:
        raise AssertionError("fatal fixture did not raise")

    file_text = runtime.active_log_path.read_text(encoding="ascii")
    debug_text = terminal.projections[-1].decode("ascii")
    assert "fatal-chain index=1 relation=root exception=RuntimeError" in debug_text
    assert "fatal-chain index=2 relation=cause exception=ValueError" in debug_text
    assert r"C:\Users\alice\private\fatal_callback.py" in debug_text
    assert r"C:\Users\alice" not in file_text
    assert "fatal-chain" not in file_text
    for forbidden in (
        "TOKEN_LEAK",
        "SECRET_LEAK",
        "NOTE_TOKEN_LEAK",
        "ARGS_TOKEN_LEAK",
        "SOURCE_LINE_TOKEN_LEAK",
        "MEDIA_BYTES",
        "PROJECT_JSON",
        "AI_RAW",
    ):
        assert forbidden not in file_text
        assert forbidden not in debug_text

    runtime.close()


def test_canonical_lifecycle_profiles_do_not_deliver_to_view_or_copy() -> None:
    module = _runtime_module()
    observation = module._canonical_lifecycle_observation(
        run_id="e" * 32,
        ordinal=1,
        timestamp="2026-08-17T00:00:00.000+00:00",
        event=module._LifecycleEvent.RUNTIME_STARTED,
    )

    profiles = module._project_canonical_observation(observation)

    assert profiles.view is None
    assert profiles.copy is None
    assert b"event=runtime_started" in profiles.file
    assert b"event=runtime_started" in profiles.debug


def _media_record_extra(module):
    return {
        "media_category": "media_worker_execution_failure",
        "media_phase": "worker_execution",
        "media_lifecycle": "pending",
        "media_late_discarded": False,
        "media_work_correlation": "media-work-owned",
        "media_subscription_correlation": "media-subscription-owned",
        "media_batch_correlation": "media-batch-owned",
        "media_origin": "media_observation_owner",
        "media_revision": 4,
        "media_evidence_id": None,
        "media_tab_id": "tab-owned",
        "media_session_id": "session-owned",
        "media_runtime_id": "runtime-owned",
        "media_runtime_generation": 2,
        "media_project_id": "project-owned",
        "media_project_revision": 8,
        "media_source_context_id": "source-owned",
        "media_source_context_revision": 3,
    }


def _workspace_observation_fields(exception: BaseException) -> dict[str, object]:
    return {
        "source": "workspace",
        "category": "workspace_projection_degraded",
        "code": "program_settings_projection_refresh_failed",
        "phase": "program_settings_projection_refresh",
        "lifecycle": "committed",
        "origin": "workspace_command_router",
        "operation_id": "operation-owned",
        "workspace_id": "workspace-owned",
        "workspace_revision": 7,
        "command": "edit.apply_program_settings",
        "tab_id": "tab-owned",
        "session_id": "session-owned",
        "runtime_id": "runtime-owned",
        "runtime_generation": 2,
        "project_id": "project-owned",
        "project_revision": 8,
        "command_revision": 11,
        "exception": exception,
    }


def _workspace_g2b_caught_fields(exception: BaseException) -> dict[str, object]:
    return {
        "source": "workspace",
        "category": "workspace_caught_exception",
        "code": "workspace_shell_effect_failed",
        "phase": "shell_effect",
        "lifecycle": "terminal",
        "late_discarded": False,
        "origin": "workspace_shell_effect_executor",
        "invocation_id": "invocation-owned",
        "operation_id": None,
        "workspace_id": "workspace-owned",
        "workspace_revision": 7,
        "command": "export.open_panel",
        "continuation_id": None,
        "effect_id": "effect-owned",
        "effect_kind": "set_export_panel_visible",
        "tab_id": "tab-owned",
        "tab_revision": 2,
        "session_id": "session-owned",
        "session_revision": 3,
        "runtime_id": "runtime-owned",
        "runtime_revision": 4,
        "runtime_generation": 5,
        "project_id": "project-owned",
        "project_revision": 6,
        "command_revision": 12,
        "exception": exception,
    }


def _preview_admission_fields(
    *,
    code: str,
    phase: str,
    lifecycle: str,
    late_discarded: bool = False,
    batch: str | None = "batch-owned",
    batch_revision: int | None = 4,
    subscription: str | None = "subscription-owned",
) -> dict[str, object]:
    return {
        "source": "preview",
        "category": "preview_admission_failure",
        "code": code,
        "phase": phase,
        "lifecycle": lifecycle,
        "late_discarded": late_discarded,
        "origin": "workspace_preview_runtime",
        "tab_id": "tab-owned",
        "session_id": "session-owned",
        "runtime_id": "runtime-owned",
        "runtime_generation": 2,
        "project_id": "project-owned",
        "project_revision": 8,
        "source_context_id": "source-owned",
        "source_context_revision": 3,
        "request_id": "request-owned",
        "request_revision": 1,
        "batch": batch,
        "batch_revision": batch_revision,
        "subscription": subscription,
    }


def _export_admission_fields(
    *,
    code: str,
    phase: str,
    lifecycle: str,
    late_discarded: bool = False,
    batch: str | None = "batch-owned",
    batch_revision: int | None = 4,
    subscription: str | None = "subscription-owned",
    job: str | None = "job-owned",
) -> dict[str, object]:
    return {
        "source": "export",
        "category": "export_preflight_or_plan_failure",
        "code": code,
        "phase": phase,
        "lifecycle": lifecycle,
        "late_discarded": late_discarded,
        "origin": "workspace_export_runtime",
        "tab_id": "tab-owned",
        "session_id": "session-owned",
        "runtime_id": "runtime-owned",
        "runtime_generation": 2,
        "project_id": "project-owned",
        "project_revision": 8,
        "source_context_id": "source-owned",
        "source_context_revision": 3,
        "request_id": "request-owned",
        "request_revision": 1,
        "batch": batch,
        "batch_revision": batch_revision,
        "subscription": subscription,
        "job": job,
    }


def _export_backend_fields(
    *,
    code: str,
    phase: str,
    lifecycle: str,
    late_discarded: bool = False,
    job: str = "job-owned",
    lease: str = "lease-owned",
) -> dict[str, object]:
    return {
        "source": "export",
        "category": "export_backend_failure",
        "code": code,
        "phase": phase,
        "lifecycle": lifecycle,
        "late_discarded": late_discarded,
        "origin": "workspace_export_runtime",
        "tab_id": "tab-owned",
        "session_id": "session-owned",
        "runtime_id": "runtime-owned",
        "runtime_generation": 2,
        "project_id": "project-owned",
        "project_revision": 8,
        "source_context_id": "source-owned",
        "source_context_revision": 3,
        "request_id": "request-owned",
        "request_revision": 1,
        "job": job,
        "lease": lease,
    }


def _qt_theme_fields(
    *,
    code: str,
    phase: str,
    sink: str = "private_sink",
    lifecycle: str = "failed",
    late_discarded: bool = False,
    exception: BaseException | None = None,
) -> dict[str, object]:
    return {
        "source": "qt",
        "category": "qt_theme_projection_failure",
        "origin": "semantic_theme",
        "sink": sink,
        "code": code,
        "phase": phase,
        "lifecycle": lifecycle,
        "late_discarded": late_discarded,
        "exception": exception,
    }


def _preview_playback_fields(
    *,
    kind: str,
    code: str,
    phase: str,
    lifecycle: str = "failed",
    late_discarded: bool = False,
    generation: int = 4,
    device_epoch: int = 2,
    request_identity: str = "audio-4-2-7",
) -> dict[str, object]:
    return {
        "source": "preview",
        "category": "preview_playback_failure",
        "kind": kind,
        "code": code,
        "phase": phase,
        "lifecycle": lifecycle,
        "late_discarded": late_discarded,
        "origin": "workspace_preview_runtime",
        "tab_id": "tab-owned",
        "session_id": "session-owned",
        "runtime_id": "runtime-owned",
        "runtime_generation": 2,
        "project_id": "project-owned",
        "project_revision": 8,
        "source_context_id": "source-owned",
        "source_context_revision": 3,
        "request_id": "request-owned",
        "request_revision": 1,
        "generation": generation,
        "device_epoch": device_epoch,
        "request_identity": request_identity,
    }


def test_runtime_owned_preview_playback_intake_has_four_profile_redaction(
    monkeypatch,
    tmp_path: Path,
) -> None:
    module, _ = _configure_local_app_data(monkeypatch, tmp_path)

    class _Terminal:
        def __init__(self) -> None:
            self.projections = []

        def _bind_runtime(self) -> None:
            return None

        def _write_debug_projection(self, projection: bytes) -> None:
            self.projections.append(projection)

    monkeypatch.setattr(
        module,
        "_traceback_metadata_frames",
        lambda _traceback: [
            FrameSummary(
                r"C:\Program Files\Movix\preview source.py",
                42,
                "decode_preview",
            )
        ],
    )
    terminal = _Terminal()
    runtime = module.create_local_diagnostics_runtime(_terminal_capability=terminal)
    observer = runtime._workspace_observer()
    try:
        typed = _preview_playback_fields(
            kind="media",
            code="media_decode_failed",
            phase="audio_worker",
        )
        assert observer._observe_preview_playback_failure(**typed)
        typed_file = runtime.active_log_path.read_text(encoding="ascii")
        typed_debug = terminal.projections[-1].decode("ascii")
        assert "category=preview_playback_failure" in typed_file
        assert "code=media_decode_failed" in typed_file
        assert "kind=" not in typed_file
        assert "generation=4" not in typed_file
        assert "kind=media" in typed_debug
        assert "generation=4" in typed_debug
        assert "batch=" not in typed_debug

        try:
            raise LookupError("CAUSE_RAW token=CAUSE_TOKEN")
        except LookupError as cause:
            try:
                raise RuntimeError("ROOT_RAW token=ROOT_TOKEN") from cause
            except RuntimeError as error:
                caught = _preview_playback_fields(
                    kind="playback",
                    code="preview_playback_port_exception",
                    phase="port",
                    request_identity="port-4-2",
                )
                caught["exception"] = error
                assert observer._observe_preview_playback_caught_exception(**caught)

        caught_file = runtime.active_log_path.read_text(encoding="ascii")
        caught_debug = terminal.projections[-1].decode("ascii")
        assert "playback-chain" not in caught_file
        assert "exception=" not in caught_file
        assert "playback-chain index=1 relation=root exception=RuntimeError" in caught_debug
        assert r"file=C:\Program Files\Movix\preview source.py" in caught_debug
        for value in (
            caught_file,
            runtime._product_snapshot().errors[0],
            runtime._copy_summary_payload().text,
            str(runtime._details_projection().items),
        ):
            assert "ROOT_RAW" not in value
            assert "CAUSE_RAW" not in value
            assert "token=" not in value

        before_file = runtime.active_log_path.read_bytes()
        before_summary = runtime._product_snapshot()
        late = _preview_playback_fields(
            kind="playback",
            code="preview_playback_port_exception",
            phase="port",
            lifecycle="terminal",
            late_discarded=True,
            request_identity="port-4-2",
        )
        late["exception"] = RuntimeError("LATE_RAW")
        assert observer._observe_preview_playback_caught_exception(**late)
        assert runtime.active_log_path.read_bytes() == before_file
        assert runtime._product_snapshot() == before_summary
        assert "late_discarded=true" in terminal.projections[-1].decode("ascii")
        assert "LATE_RAW" not in terminal.projections[-1].decode("ascii")
    finally:
        runtime.close()


def test_preview_playback_intake_covers_every_registered_typed_and_caught_row(
    monkeypatch,
    tmp_path: Path,
) -> None:
    module, _ = _configure_local_app_data(monkeypatch, tmp_path)
    runtime = module.create_local_diagnostics_runtime()
    observer = runtime._workspace_observer()
    try:
        index = 0
        for (phase, kind), codes in module._PREVIEW_PLAYBACK_PHASE_CODES.items():
            for code in sorted(codes):
                index += 1
                fields = _preview_playback_fields(
                    kind=kind,
                    code=code,
                    phase=phase,
                    request_identity=f"request-{index}",
                )
                assert observer._observe_preview_playback_failure(**fields)
        for index, (code, phase) in enumerate(
            module._PREVIEW_PLAYBACK_CAUGHT_ROWS.items(),
            start=100,
        ):
            fields = _preview_playback_fields(
                kind=module._PREVIEW_PLAYBACK_CAUGHT_KIND[phase],
                code=code,
                phase=phase,
                request_identity=f"request-{index}",
            )
            fields["exception"] = RuntimeError("RAW caught message")
            assert observer._observe_preview_playback_caught_exception(**fields)
    finally:
        runtime.close()


def test_runtime_owned_media_logrecord_adapter_filters_and_lifecycles(
    monkeypatch,
    tmp_path: Path,
) -> None:
    module, _ = _configure_local_app_data(monkeypatch, tmp_path)

    class _Terminal:
        def __init__(self) -> None:
            self.projections = []

        def _bind_runtime(self) -> None:
            return None

        def _write_debug_projection(self, projection: bytes) -> None:
            self.projections.append(projection)

    terminal = _Terminal()
    runtime = module.create_local_diagnostics_runtime(_terminal_capability=terminal)
    logger = logging.getLogger(module._MEDIA_LOGGER_NAME)
    owned_handlers = [
        handler
        for handler in logger.handlers
        if isinstance(handler, module._MediaDiagnosticsLogHandler)
    ]
    assert len(owned_handlers) == 1

    try:
        try:
            raise RuntimeError(
                "RAW_MESSAGE token=TOKEN_LEAK "
                r"path=C:\Users\alice\private\media.py"
            )
        except RuntimeError as error:
            logger.error(
                module._MEDIA_LOG_MESSAGE,
                extra=_media_record_extra(module),
                exc_info=(type(error), error, error.__traceback__),
            )

        before_invalid = runtime.active_log_path.read_bytes()
        invalid_extra = _media_record_extra(module)
        invalid_extra["unexpected"] = "forged"
        try:
            raise ValueError("invalid source")
        except ValueError as error:
            logger.error(
                module._MEDIA_LOG_MESSAGE,
                "ARGS_RAW",
                extra=_media_record_extra(module),
                exc_info=(type(error), error, error.__traceback__),
            )
            logger.error(
                module._MEDIA_LOG_MESSAGE,
                extra=_media_record_extra(module),
                stack_info=True,
                exc_info=(type(error), error, error.__traceback__),
            )
            logger.error(
                module._MEDIA_LOG_MESSAGE,
                extra=invalid_extra,
                exc_info=(type(error), error, error.__traceback__),
            )
            logger.error(
                "free form raw message",
                extra=_media_record_extra(module),
                exc_info=(type(error), error, error.__traceback__),
            )
        assert runtime.active_log_path.read_bytes() == before_invalid

        file_text = runtime.active_log_path.read_text(encoding="ascii")
        debug_text = terminal.projections[-1].decode("ascii")
        assert "category=media_worker_execution_failure" in file_text
        assert "category=media_worker_execution_failure" in debug_text
        assert "media-chain index=1" in debug_text
        assert "RAW_MESSAGE" not in file_text
        assert "RAW_MESSAGE" not in debug_text
        assert "TOKEN_LEAK" not in file_text
        assert "TOKEN_LEAK" not in debug_text
        assert r"C:\Users\alice\private" not in file_text
        assert runtime._product_snapshot().errors[0].startswith(
            "Media diagnostics: category=media_worker_execution_failure"
        )
        payload = runtime._copy_summary_payload()
        assert "media_worker_execution_failure" in payload.text
        assert "Category: media_worker_execution_failure" in payload.text
        assert "Media diagnostics: category=" not in payload.text
        assert "media-work-owned" not in payload.text
        assert "TOKEN_LEAK" not in payload.text
    finally:
        runtime.close()
        runtime.close()

    assert not any(
        isinstance(handler, module._MediaDiagnosticsLogHandler)
        for handler in logger.handlers
    )


def test_workspace_observer_projects_one_filtered_canonical_observation(
    monkeypatch,
    tmp_path: Path,
) -> None:
    module, _ = _configure_local_app_data(monkeypatch, tmp_path)

    class _Terminal:
        def __init__(self) -> None:
            self.projections = []

        def _bind_runtime(self) -> None:
            return None

        def _write_debug_projection(self, projection: bytes) -> None:
            self.projections.append(projection)

    monkeypatch.setattr(
        module,
        "_traceback_metadata_frames",
        lambda _traceback: [
            FrameSummary(
                r"C:\Users\alice\private\program_settings.py",
                42,
                "refresh_projection",
            )
        ],
    )
    terminal = _Terminal()
    runtime = module.create_local_diagnostics_runtime(_terminal_capability=terminal)
    observer = runtime._workspace_observer()
    assert observer is runtime._workspace_observer()
    observations = []
    dispatch = runtime._dispatch_canonical_observation

    def capture(observation) -> None:
        observations.append(observation)
        dispatch(observation)

    monkeypatch.setattr(runtime, "_dispatch_canonical_observation", capture)
    try:
        try:
            raise LookupError("CAUSE_MESSAGE token=CAUSE_TOKEN")
        except LookupError as cause:
            raise RuntimeError("RAW_MESSAGE token=ROOT_TOKEN") from cause
    except RuntimeError as error:
        assert observer._observe_workspace_projection_degraded(
            **_workspace_observation_fields(error)
        )
    else:
        raise AssertionError("Workspace diagnostics fixture did not raise")

    observation = observations[-1]
    assert observation.source == "workspace"
    assert observation.workspace_context is not None
    assert "exception" not in observation.__dataclass_fields__
    assert not any(
        isinstance(getattr(observation, name), BaseException)
        for name in observation.__dataclass_fields__
    )

    file_text = runtime.active_log_path.read_text(encoding="ascii")
    debug_text = terminal.projections[-1].decode("ascii")
    view_text = runtime._product_snapshot().errors[0]
    copy_text = runtime._copy_summary_payload().text
    details = dict(runtime._details_projection().items)
    operation_alias = runtime._diagnostics_alias("operation", "operation-owned")

    assert "source=workspace" in file_text
    assert "category=workspace_projection_degraded" in file_text
    assert "code=program_settings_projection_refresh_failed" in file_text
    assert f"operation={operation_alias}" in file_text
    assert "operation-owned" not in file_text
    assert "exception=RuntimeError" not in file_text
    assert r"C:\Users\alice\private" not in file_text

    assert "source=workspace" in debug_text
    assert "lifecycle=committed" in debug_text
    assert "origin=workspace_command_router" in debug_text
    assert "operation=operation-owned" in debug_text
    assert "workspace=workspace-owned workspace_revision=7" in debug_text
    assert "command=edit.apply_program_settings" in debug_text
    assert "tab=tab-owned session=session-owned runtime=runtime-owned" in debug_text
    assert "runtime_generation=2" in debug_text
    assert "project=project-owned project_revision=8 command_revision=11" in debug_text
    assert "workspace-chain index=1 relation=root exception=RuntimeError" in debug_text
    assert "workspace-chain index=2 relation=cause exception=LookupError" in debug_text
    assert r"file=C:\Users\alice\private\program_settings.py" in debug_text

    assert view_text.startswith(
        "Workspace diagnostics: code=program_settings_projection_refresh_failed"
    )
    assert operation_alias in view_text
    assert "operation-owned" not in view_text
    assert "Code: program_settings_projection_refresh_failed" in copy_text
    assert f"Operation: {operation_alias}" in copy_text
    assert details["Code"] == "program_settings_projection_refresh_failed"
    assert details["Operation"] == operation_alias
    for projection in (file_text, debug_text, view_text, copy_text, str(details)):
        assert "RAW_MESSAGE" not in projection
        assert "CAUSE_MESSAGE" not in projection
        assert "ROOT_TOKEN" not in projection
        assert "CAUSE_TOKEN" not in projection
    for product_projection in (view_text, copy_text, str(details)):
        assert "RuntimeError" not in product_projection
        assert "program_settings.py" not in product_projection
    runtime.close()


def test_workspace_g2b_operation_and_caught_profiles_are_filtered_and_late_is_debug_only(
    monkeypatch,
    tmp_path: Path,
) -> None:
    module, _ = _configure_local_app_data(monkeypatch, tmp_path)

    class _Terminal:
        def __init__(self) -> None:
            self.projections = []

        def _bind_runtime(self) -> None:
            return None

        def _write_debug_projection(self, projection: bytes) -> None:
            self.projections.append(projection)

    monkeypatch.setattr(
        module,
        "_traceback_metadata_frames",
        lambda _traceback: [
            FrameSummary(
                r"C:\Users\alice\private\workspace.py",
                42,
                "dispatch",
            )
        ],
    )
    terminal = _Terminal()
    runtime = module.create_local_diagnostics_runtime(_terminal_capability=terminal)
    observer = runtime._workspace_observer()
    try:
        assert observer._observe_workspace_operation_failure(
            source="workspace",
            category="workspace_operation_failure",
            owner="workspace",
            code="workspace_path_identity_unavailable",
            reason="directory_case_rule_unavailable",
            phase="preparing",
            lifecycle="rejected",
            late_discarded=False,
            origin="workspace_command_router",
            invocation_id="invocation-open",
            operation_id="operation-open",
            workspace_id="workspace-owned",
            workspace_revision=7,
            command="document.open",
            continuation_id=None,
            tab_id=None,
            tab_revision=None,
            session_id=None,
            session_revision=None,
            runtime_id=None,
            runtime_revision=None,
            runtime_generation=None,
            project_id=None,
            project_revision=None,
            command_revision=12,
        )
        operation_file = runtime.active_log_path.read_text(encoding="ascii")
        operation_debug = terminal.projections[-1].decode("ascii")
        assert "category=workspace_operation_failure" in operation_file
        assert "owner=workspace" in operation_file
        assert "reason=" not in operation_file
        assert "exception=" not in operation_file
        assert "workspace-chain" not in operation_file
        assert "operation-open" not in operation_file
        assert "category=workspace_operation_failure" in operation_debug
        assert "operation=operation-open" in operation_debug
        assert "reason=directory_case_rule_unavailable" in operation_debug
        assert "exception=" not in operation_debug

        try:
            raise LookupError("CAUSE_MESSAGE token=CAUSE_TOKEN")
        except LookupError as cause:
            try:
                raise RuntimeError("RAW_MESSAGE token=ROOT_TOKEN") from cause
            except RuntimeError as error:
                assert observer._observe_workspace_caught_exception(
                    **_workspace_g2b_caught_fields(error)
                )

        caught_file = runtime.active_log_path.read_text(encoding="ascii")
        caught_debug = terminal.projections[-1].decode("ascii")
        caught_view = runtime._product_snapshot().errors[0]
        caught_copy = runtime._copy_summary_payload().text
        caught_details = dict(runtime._details_projection().items)
        assert "category=workspace_caught_exception" in caught_file
        assert "workspace-chain" not in caught_file
        assert "RuntimeError" not in caught_file
        assert "RAW_MESSAGE" not in caught_file
        assert "CAUSE_MESSAGE" not in caught_file
        assert "workspace-chain index=1" in caught_debug
        assert r"file=C:\Users\alice\private\workspace.py" in caught_debug
        assert "RAW_MESSAGE" not in caught_debug
        assert "CAUSE_MESSAGE" not in caught_debug
        for projection in (caught_view, caught_copy, str(caught_details)):
            assert "workspace_shell_effect_failed" in projection
            assert "RuntimeError" not in projection
            assert "workspace-chain" not in projection
            assert "effect-owned" not in projection
            assert "RAW_MESSAGE" not in projection
            assert "CAUSE_MESSAGE" not in projection

        before_late_file = runtime.active_log_path.read_bytes()
        before_late_view = runtime._product_snapshot()
        before_late_copy = runtime._copy_summary_payload()
        before_late_details = runtime._details_projection()
        late_error = RuntimeError("LATE_RAW_MESSAGE")
        late_fields = _workspace_g2b_caught_fields(late_error)
        late_fields["late_discarded"] = True
        assert observer._observe_workspace_caught_exception(**late_fields)
        assert runtime.active_log_path.read_bytes() == before_late_file
        assert runtime._product_snapshot() == before_late_view
        assert runtime._copy_summary_payload() == before_late_copy
        assert runtime._details_projection() == before_late_details
        late_debug = terminal.projections[-1].decode("ascii")
        assert "late_discarded=true" in late_debug
        assert "LATE_RAW_MESSAGE" not in late_debug
    finally:
        runtime.close()


def test_diagnostics_aliases_are_run_stable_kind_isolated_and_history_free(
    monkeypatch,
    tmp_path: Path,
) -> None:
    module, _ = _configure_local_app_data(monkeypatch, tmp_path)
    runtime = module.create_local_diagnostics_runtime()
    observer = runtime._workspace_observer()
    try:
        tab_alias = runtime._diagnostics_alias("tab", "identity-with-private-data")
        assert tab_alias == runtime._diagnostics_alias(
            "tab",
            "identity-with-private-data",
        )
        assert tab_alias != runtime._diagnostics_alias(
            "runtime",
            "identity-with-private-data",
        )
        assert tab_alias != runtime._diagnostics_alias("tab", "another-identity")
        assert tab_alias.isascii()
        assert "identity-with-private-data" not in tab_alias
        assert "_diagnostics_aliases" not in vars(runtime)

        for index in range(128):
            runtime._diagnostics_alias("tab", f"historical-identity-{index}")
        assert "_diagnostics_aliases" not in vars(runtime)

        assert observer._observe_preview_admission_failure(
            **_preview_admission_fields(
                code="worker_failed",
                phase="delivery",
                lifecycle="failed",
            )
        )
        file_text = runtime.active_log_path.read_text(encoding="ascii")
        view_text = runtime._product_snapshot().errors[0]
        copy_text = runtime._copy_summary_payload().text
        details_text = str(runtime._details_projection().items)
        for projection in (file_text, view_text, copy_text, details_text):
            assert "tab-owned" not in projection
            assert "session-owned" not in projection
            assert "runtime-owned" not in projection
            assert "project-owned" not in projection
            assert "request-owned" not in projection
            assert "batch-owned" not in projection
            assert "subscription-owned" not in projection
    finally:
        runtime.close()


def test_preview_admission_profiles_filter_caught_fields_and_discard_late_product_profiles(
    monkeypatch,
    tmp_path: Path,
) -> None:
    module, _ = _configure_local_app_data(monkeypatch, tmp_path)

    class _Terminal:
        def __init__(self) -> None:
            self.projections = []

        def _bind_runtime(self) -> None:
            return None

        def _write_debug_projection(self, projection: bytes) -> None:
            self.projections.append(projection)

    monkeypatch.setattr(
        module,
        "_traceback_metadata_frames",
        lambda _traceback: [
            FrameSummary(
                r"C:\Users\alice\private\preview.py",
                42,
                "admit_preview",
            )
        ],
    )
    terminal = _Terminal()
    runtime = module.create_local_diagnostics_runtime(_terminal_capability=terminal)
    observer = runtime._workspace_observer()
    try:
        typed = _preview_admission_fields(
            code="worker_failed",
            phase="delivery",
            lifecycle="failed",
        )
        assert observer._observe_preview_admission_failure(**typed)
        typed_file = runtime.active_log_path.read_text(encoding="ascii")
        typed_debug = terminal.projections[-1].decode("ascii")
        batch_alias = runtime._diagnostics_alias("batch", "batch-owned")
        assert "category=preview_admission_failure" in typed_file
        assert "code=worker_failed" in typed_file
        assert f"batch={batch_alias}" in typed_file
        assert "batch-owned" not in typed_file
        assert "exception=" not in typed_file
        assert "exception=" not in typed_debug
        assert runtime._product_snapshot().errors[0].startswith(
            "Preview admission diagnostics: code=worker_failed"
        )

        try:
            raise LookupError("CAUSE_RAW token=CAUSE_TOKEN")
        except LookupError as cause:
            try:
                raise RuntimeError("ROOT_RAW token=ROOT_TOKEN") from cause
            except RuntimeError as error:
                caught = _preview_admission_fields(
                    code="preview_preflight_exception",
                    phase="preflight",
                    lifecycle="failed",
                )
                caught["exception"] = error
                assert observer._observe_preview_caught_exception(**caught)

        caught_file = runtime.active_log_path.read_text(encoding="ascii")
        caught_debug = terminal.projections[-1].decode("ascii")
        caught_view = runtime._product_snapshot().errors[0]
        caught_copy = runtime._copy_summary_payload().text
        caught_details = str(runtime._details_projection().items)
        assert "code=preview_preflight_exception" in caught_file
        assert "preview-chain" not in caught_file
        assert "RuntimeError" not in caught_file
        assert "preview-chain index=1 relation=root exception=RuntimeError" in caught_debug
        assert r"file=C:\Users\alice\private\preview.py" in caught_debug
        for projection in (caught_view, caught_copy, caught_details):
            assert "preview_preflight_exception" in projection
            assert "RuntimeError" not in projection
            assert "ROOT_RAW" not in projection
            assert "CAUSE_RAW" not in projection
            assert "preview.py" not in projection

        before_file = runtime.active_log_path.read_bytes()
        before_view = runtime._product_snapshot()
        before_copy = runtime._copy_summary_payload()
        before_details = runtime._details_projection()
        late = _preview_admission_fields(
            code="preview_delivery_exception",
            phase="delivery",
            lifecycle="terminal",
            late_discarded=True,
        )
        late["exception"] = RuntimeError("LATE_RAW")
        assert observer._observe_preview_caught_exception(**late)
        assert runtime.active_log_path.read_bytes() == before_file
        assert runtime._product_snapshot() == before_view
        assert runtime._copy_summary_payload() == before_copy
        assert runtime._details_projection() == before_details
        assert "late_discarded=true" in terminal.projections[-1].decode("ascii")
        assert "LATE_RAW" not in terminal.projections[-1].decode("ascii")
    finally:
        runtime.close()


def test_export_admission_profiles_filter_caught_fields_and_discard_late_product_profiles(
    monkeypatch,
    tmp_path: Path,
) -> None:
    module, _ = _configure_local_app_data(monkeypatch, tmp_path)

    class _Terminal:
        def __init__(self) -> None:
            self.projections = []

        def _bind_runtime(self) -> None:
            return None

        def _write_debug_projection(self, projection: bytes) -> None:
            self.projections.append(projection)

    monkeypatch.setattr(
        module,
        "_traceback_metadata_frames",
        lambda _traceback: [
            FrameSummary(
                r"C:\Users\alice\private\export.py",
                42,
                "admit_export",
            )
        ],
    )
    terminal = _Terminal()
    runtime = module.create_local_diagnostics_runtime(_terminal_capability=terminal)
    observer = runtime._workspace_observer()
    try:
        typed = _export_admission_fields(
            code="worker_failed",
            phase="delivery",
            lifecycle="failed",
        )
        assert observer._observe_export_preflight_or_plan_failure(**typed)
        typed_file = runtime.active_log_path.read_text(encoding="ascii")
        typed_debug = terminal.projections[-1].decode("ascii")
        batch_alias = runtime._diagnostics_alias("batch", "batch-owned")
        job_alias = runtime._diagnostics_alias("job", "job-owned")
        assert "category=export_preflight_or_plan_failure" in typed_file
        assert "code=worker_failed" in typed_file
        assert f"batch={batch_alias}" in typed_file
        assert f"job={job_alias}" in typed_file
        assert "batch-owned" not in typed_file
        assert "job-owned" not in typed_file
        assert "exception=" not in typed_file
        assert "exception=" not in typed_debug
        assert runtime._product_snapshot().errors[0].startswith(
            "Export admission diagnostics: code=worker_failed"
        )

        try:
            raise LookupError("EXPORT_CAUSE_RAW token=CAUSE_TOKEN")
        except LookupError as cause:
            try:
                raise RuntimeError("EXPORT_ROOT_RAW token=ROOT_TOKEN") from cause
            except RuntimeError as error:
                caught = _export_admission_fields(
                    code="export_preflight_exception",
                    phase="preflight",
                    lifecycle="failed",
                    job=None,
                )
                caught["exception"] = error
                assert observer._observe_export_caught_exception(**caught)

        caught_file = runtime.active_log_path.read_text(encoding="ascii")
        caught_debug = terminal.projections[-1].decode("ascii")
        caught_view = runtime._product_snapshot().errors[0]
        caught_copy = runtime._copy_summary_payload().text
        caught_details = str(runtime._details_projection().items)
        assert "code=export_preflight_exception" in caught_file
        assert "export-chain" not in caught_file
        assert "RuntimeError" not in caught_file
        assert "export-chain index=1 relation=root exception=RuntimeError" in caught_debug
        assert r"file=C:\Users\alice\private\export.py" in caught_debug
        for projection in (caught_view, caught_copy, caught_details):
            assert "export_preflight_exception" in projection
            assert "RuntimeError" not in projection
            assert "EXPORT_ROOT_RAW" not in projection
            assert "EXPORT_CAUSE_RAW" not in projection
            assert "export.py" not in projection

        before_file = runtime.active_log_path.read_bytes()
        before_view = runtime._product_snapshot()
        before_copy = runtime._copy_summary_payload()
        before_details = runtime._details_projection()
        late = _export_admission_fields(
            code="export_delivery_exception",
            phase="delivery",
            lifecycle="terminal",
            late_discarded=True,
        )
        late["exception"] = RuntimeError("EXPORT_LATE_RAW")
        assert observer._observe_export_caught_exception(**late)
        assert runtime.active_log_path.read_bytes() == before_file
        assert runtime._product_snapshot() == before_view
        assert runtime._copy_summary_payload() == before_copy
        assert runtime._details_projection() == before_details
        assert "late_discarded=true" in terminal.projections[-1].decode("ascii")
        assert "EXPORT_LATE_RAW" not in terminal.projections[-1].decode("ascii")
    finally:
        runtime.close()


def test_export_backend_profiles_keep_typed_and_caught_details_debug_only(
    monkeypatch,
    tmp_path: Path,
) -> None:
    module, _ = _configure_local_app_data(monkeypatch, tmp_path)

    class _Terminal:
        def __init__(self) -> None:
            self.projections = []

        def _bind_runtime(self) -> None:
            return None

        def _write_debug_projection(self, projection: bytes) -> None:
            self.projections.append(projection)

    monkeypatch.setattr(
        module,
        "_traceback_metadata_frames",
        lambda _traceback: [
            FrameSummary(
                r"C:\Program Files\Movix\export backend.py",
                42,
                "run_backend",
            )
        ],
    )
    terminal = _Terminal()
    runtime = module.create_local_diagnostics_runtime(_terminal_capability=terminal)
    observer = runtime._workspace_observer()
    try:
        typed = _export_backend_fields(
            code="export_backend_unexpected",
            phase="render",
            lifecycle="failed",
        )
        assert observer._observe_export_backend_failure(**typed)
        typed_file = runtime.active_log_path.read_text(encoding="ascii")
        typed_debug = terminal.projections[-1].decode("ascii")
        assert "category=export_backend_failure" in typed_file
        assert "code=export_backend_unexpected" in typed_file
        assert "job-owned" not in typed_file
        assert "lease-owned" not in typed_file
        assert "job=job-owned" in typed_debug
        assert "lease=lease-owned" in typed_debug
        assert "exception=" not in typed_file
        assert "exception=" not in typed_debug

        try:
            raise LookupError("BACKEND_CAUSE_RAW token=CAUSE_TOKEN")
        except LookupError as cause:
            try:
                raise RuntimeError("BACKEND_ROOT_RAW token=ROOT_TOKEN") from cause
            except RuntimeError as error:
                caught = _export_backend_fields(
                    code="export_backend_exception",
                    phase="render",
                    lifecycle="failed",
                )
                caught["exception"] = error
                assert observer._observe_export_backend_caught_exception(**caught)

        caught_file = runtime.active_log_path.read_text(encoding="ascii")
        caught_debug = terminal.projections[-1].decode("ascii")
        caught_view = runtime._product_snapshot().errors[0]
        caught_copy = runtime._copy_summary_payload().text
        caught_details = str(runtime._details_projection().items)
        assert "export-backend-chain" not in caught_file
        assert "RuntimeError" not in caught_file
        assert "export-backend-chain index=1 relation=root exception=RuntimeError" in caught_debug
        assert r"file=C:\Program Files\Movix\export backend.py" in caught_debug
        for projection in (caught_view, caught_copy, caught_details):
            assert "export_backend_exception" in projection
            assert "RuntimeError" not in projection
            assert "BACKEND_ROOT_RAW" not in projection
            assert "BACKEND_CAUSE_RAW" not in projection
            assert "ROOT_TOKEN" not in projection
            assert "CAUSE_TOKEN" not in projection
            assert "export backend.py" not in projection

        before_file = runtime.active_log_path.read_bytes()
        before_view = runtime._product_snapshot()
        before_copy = runtime._copy_summary_payload()
        before_details = runtime._details_projection()
        late = _export_backend_fields(
            code="export_backend_exception",
            phase="render",
            lifecycle="terminal",
            late_discarded=True,
        )
        late["exception"] = RuntimeError("BACKEND_LATE_RAW")
        assert observer._observe_export_backend_caught_exception(**late)
        assert runtime.active_log_path.read_bytes() == before_file
        assert runtime._product_snapshot() == before_view
        assert runtime._copy_summary_payload() == before_copy
        assert runtime._details_projection() == before_details
        late_debug = terminal.projections[-1].decode("ascii")
        assert "late_discarded=true" in late_debug
        assert "BACKEND_LATE_RAW" not in late_debug
    finally:
        runtime.close()


def test_qt_theme_profiles_keep_stable_product_fields_and_filtered_debug_chain(
    monkeypatch,
    tmp_path: Path,
) -> None:
    module, _ = _configure_local_app_data(monkeypatch, tmp_path)

    class _Terminal:
        def __init__(self) -> None:
            self.projections = []

        def _bind_runtime(self) -> None:
            return None

        def _write_debug_projection(self, projection: bytes) -> None:
            self.projections.append(projection)

    monkeypatch.setattr(
        module,
        "_traceback_metadata_frames",
        lambda _traceback: [
            FrameSummary(
                r"C:\Program Files\Movix\semantic theme.py",
                42,
                "apply_theme",
            )
        ],
    )
    terminal = _Terminal()
    runtime = module.create_local_diagnostics_runtime(_terminal_capability=terminal)
    observer = runtime._workspace_observer()
    entry_module = importlib.import_module("movix.application_entry")
    try:
        typed = _qt_theme_fields(
            code="qt_theme_sink_apply_failed",
            phase="apply",
        )
        assert observer._observe_qt_theme_projection_failure(**typed)
        typed_file = runtime.active_log_path.read_text(encoding="ascii")
        typed_debug = terminal.projections[-1].decode("ascii")
        assert entry_module._is_qt_theme_projection(terminal.projections[-1])
        assert "category=qt_theme_projection_failure" in typed_file
        assert "code=qt_theme_sink_apply_failed" in typed_file
        assert "phase=apply" in typed_file
        assert "exception=" not in typed_file
        assert "exception=" not in typed_debug
        assert "sink=private_sink" in typed_debug

        try:
            raise LookupError("THEME_CAUSE_RAW token=CAUSE_TOKEN")
        except LookupError as cause:
            try:
                raise RuntimeError("THEME_ROOT_RAW token=ROOT_TOKEN") from cause
            except RuntimeError as error:
                caught = _qt_theme_fields(
                    code="qt_theme_application_apply_failed",
                    phase="apply",
                    sink="application",
                    exception=error,
                )
                assert observer._observe_qt_theme_projection_failure(**caught)

        caught_file = runtime.active_log_path.read_text(encoding="ascii")
        caught_debug = terminal.projections[-1].decode("ascii")
        assert entry_module._is_qt_theme_projection(terminal.projections[-1])
        caught_view = runtime._product_snapshot().errors[0]
        caught_copy = runtime._copy_summary_payload().text
        caught_details = str(runtime._details_projection().items)
        assert "qt-theme-chain" not in caught_file
        assert "RuntimeError" not in caught_file
        assert "qt-theme-chain index=1 relation=root exception=RuntimeError" in caught_debug
        assert r"file=C:\Program Files\Movix\semantic theme.py" in caught_debug
        assert "sink=application" in caught_debug
        for projection in (caught_view, caught_copy, caught_details):
            assert "qt_theme_application_apply_failed" in projection
            assert "RuntimeError" not in projection
            assert "THEME_ROOT_RAW" not in projection
            assert "THEME_CAUSE_RAW" not in projection
            assert "semantic theme.py" not in projection

        before_file = runtime.active_log_path.read_bytes()
        before_view = runtime._product_snapshot()
        before_copy = runtime._copy_summary_payload()
        before_details = runtime._details_projection()
        late = _qt_theme_fields(
            code="qt_theme_application_restore_failed",
            phase="restore",
            sink="application",
            lifecycle="terminal",
            late_discarded=True,
            exception=RuntimeError("THEME_LATE_RAW"),
        )
        assert observer._observe_qt_theme_projection_failure(**late)
        assert runtime.active_log_path.read_bytes() == before_file
        assert runtime._product_snapshot() == before_view
        assert runtime._copy_summary_payload() == before_copy
        assert runtime._details_projection() == before_details
        late_debug = terminal.projections[-1].decode("ascii")
        assert "late_discarded=true" in late_debug
        assert "THEME_LATE_RAW" not in late_debug
    finally:
        runtime.close()


def test_qt_theme_intake_rejects_cross_family_before_exception_access(
    monkeypatch,
    tmp_path: Path,
) -> None:
    module, _ = _configure_local_app_data(monkeypatch, tmp_path)
    runtime = module.create_local_diagnostics_runtime()
    observer = runtime._workspace_observer()
    reads = []

    class _UnreadException(RuntimeError):
        def __getattribute__(self, name):
            if name in {"__traceback__", "__cause__", "__context__", "args", "__notes__"}:
                reads.append(name)
                raise AssertionError("exception details were read before Theme validation")
            return super().__getattribute__(name)

    error = _UnreadException("THEME_RAW")
    try:
        invalid = _qt_theme_fields(
            code="qt_theme_sink_apply_failed",
            phase="apply",
            exception=error,
        )
        invalid["category"] = "export_backend_failure"
        assert not observer._observe_qt_theme_projection_failure(**invalid)
        assert reads == []

        invalid = _qt_theme_fields(
            code="qt_theme_sink_apply_failed",
            phase="apply",
            exception=error,
        )
        invalid["sink"] = "C:\\raw\\provider"
        assert not observer._observe_qt_theme_projection_failure(**invalid)
        assert reads == []
    finally:
        runtime.close()


def test_workspace_g2b_intake_rejects_invalid_target_and_effect_before_exception_access(
    monkeypatch,
    tmp_path: Path,
) -> None:
    module, _ = _configure_local_app_data(monkeypatch, tmp_path)
    runtime = module.create_local_diagnostics_runtime()
    observer = runtime._workspace_observer()
    reads = []

    class _UnreadException(RuntimeError):
        def __getattribute__(self, name):
            if name in {
                "__traceback__",
                "__cause__",
                "__context__",
                "__suppress_context__",
                "args",
                "__notes__",
            }:
                reads.append(name)
                raise AssertionError("exception text was read before G2B validation")
            return super().__getattribute__(name)

    error = _UnreadException("RAW_MESSAGE")
    try:
        invalid = _workspace_g2b_caught_fields(error)
        invalid["effect_kind"] = "activate_dark_theme"
        assert not observer._observe_workspace_caught_exception(**invalid)
        assert reads == []

        invalid = _workspace_g2b_caught_fields(error)
        invalid["tab_id"] = None
        assert not observer._observe_workspace_caught_exception(**invalid)
        assert reads == []

        invalid_operation = {
            "source": "workspace",
            "category": "workspace_operation_failure",
            "owner": "workspace",
            "code": "workspace_path_invalid",
            "reason": "-",
            "phase": "loading",
            "lifecycle": "rejected",
            "late_discarded": False,
            "origin": "workspace_command_router",
            "invocation_id": "invocation-open",
            "operation_id": "operation-open",
            "workspace_id": "workspace-owned",
            "workspace_revision": 7,
            "command": "document.open",
            "continuation_id": None,
            "tab_id": "tab-owned",
            "tab_revision": 2,
            "session_id": "session-owned",
            "session_revision": 3,
            "runtime_id": "runtime-owned",
            "runtime_revision": 4,
            "runtime_generation": 5,
            "project_id": "project-owned",
            "project_revision": 6,
            "command_revision": 12,
        }
        assert not observer._observe_workspace_operation_failure(**invalid_operation)
        assert reads == []

        for field in (
            "tab_id",
            "tab_revision",
            "session_id",
            "session_revision",
            "runtime_id",
            "runtime_revision",
            "runtime_generation",
            "project_id",
            "project_revision",
        ):
            invalid_operation[field] = None
        assert observer._observe_workspace_operation_failure(**invalid_operation)

        invalid_operation["origin"] = "workspace_lifecycle_driver"
        assert not observer._observe_workspace_operation_failure(**invalid_operation)
        assert reads == []
    finally:
        runtime.close()


def test_workspace_intake_rejects_malformed_fields_before_exception_access(
    monkeypatch,
    tmp_path: Path,
) -> None:
    module, _ = _configure_local_app_data(monkeypatch, tmp_path)
    runtime = module.create_local_diagnostics_runtime()
    observer = runtime._workspace_observer()
    reads = []

    class _UnreadException(RuntimeError):
        def __getattribute__(self, name):
            if name in {
                "__traceback__",
                "__cause__",
                "__context__",
                "__suppress_context__",
                "args",
                "__notes__",
            }:
                reads.append(name)
                raise AssertionError("exception text was read before intake validation")
            return super().__getattribute__(name)

    error = _UnreadException("RAW_MESSAGE token=TOKEN_LEAK")
    before_file = runtime.active_log_path.read_bytes()
    invalid_values = (
        ("source", "preview"),
        ("category", "workspace_operation_failure"),
        ("code", "unknown"),
        ("phase", "other"),
        ("lifecycle", "failed"),
        ("origin", "other_owner"),
        ("command", "edit.undo"),
        ("operation_id", "contains whitespace"),
        ("workspace_id", "non-ascii-\u00e9"),
        ("tab_id", ""),
        ("session_id", object()),
        ("runtime_generation", True),
        ("project_revision", -1),
        ("command_revision", "11"),
    )
    for field, value in invalid_values:
        fields = _workspace_observation_fields(error)
        fields[field] = value
        assert not observer._observe_workspace_projection_degraded(**fields)
        assert reads == []

    for forbidden in ("message", "raw_message", "args", "notes", "unknown"):
        fields = _workspace_observation_fields(error)
        fields[forbidden] = "RAW_FIELD"
        with pytest.raises(TypeError):
            observer._observe_workspace_projection_degraded(**fields)
        assert reads == []

    missing = _workspace_observation_fields(error)
    missing.pop("project_id")
    with pytest.raises(TypeError):
        observer._observe_workspace_projection_degraded(**missing)
    assert reads == []
    assert runtime.active_log_path.read_bytes() == before_file
    runtime.close()


def test_canonical_projection_marks_chain_frame_and_total_output_truncation(
    monkeypatch,
    tmp_path: Path,
) -> None:
    module, _ = _configure_local_app_data(monkeypatch, tmp_path)
    monkeypatch.setattr(module, "_MAX_EXCEPTION_CHAIN_NODES", 1)
    monkeypatch.setattr(module, "_MAX_FATAL_STACK_FRAMES", 1)
    monkeypatch.setattr(
        module,
        "_traceback_metadata_frames",
        lambda traceback, **_kwargs: [
            FrameSummary(r"C:\Users\alice\one.py", 10, "first"),
            FrameSummary(r"C:\Users\alice\two.py", 20, "second"),
        ],
    )

    try:
        try:
            raise ValueError("one")
        except ValueError as cause:
            raise RuntimeError("two") from cause
    except RuntimeError as error:
        observation = module._canonical_fatal_observation(
            run_id="a" * 32,
            ordinal=1,
            timestamp="2026-08-17T00:00:00.000+00:00",
            fatal_input=module._FatalExceptionInput(type(error), error.__traceback__, error),
        )
    else:
        raise AssertionError("fatal fixture did not raise")

    profiles = module._project_canonical_observation(observation)
    assert b"truncated=exception_chain" in profiles.file
    assert b"truncated=traceback_frames" in profiles.debug

    monkeypatch.setattr(module, "_MAX_PROFILE_BYTES", 80)
    assert module._encode_profile(["x" * 120]) == b"truncated=profile_bytes\n"


def test_canonical_fatal_projection_captures_context_without_exception_text() -> None:
    module = _runtime_module()
    try:
        try:
            raise LookupError("CONTEXT_TOKEN_LEAK")
        except LookupError:
            raise RuntimeError("ROOT_ARGS_TOKEN_LEAK")
    except RuntimeError as error:
        observation = module._canonical_fatal_observation(
            run_id="b" * 32,
            ordinal=1,
            timestamp="2026-08-17T00:00:00.000+00:00",
            fatal_input=module._FatalExceptionInput(type(error), error.__traceback__, error),
        )
    else:
        raise AssertionError("fatal fixture did not raise")

    assert [(node.relation, node.exception_type) for node in observation.exception_chain] == [
        ("root", "RuntimeError"),
        ("context", "LookupError"),
    ]
    debug = module._project_canonical_observation(observation).debug.decode("ascii")
    assert "CONTEXT_TOKEN_LEAK" not in debug
    assert "ROOT_ARGS_TOKEN_LEAK" not in debug


def test_canonical_projection_marks_field_length_truncation() -> None:
    module = _runtime_module()
    long_type = type("T" * (module._MAX_FATAL_VALUE_CHARACTERS + 20), (RuntimeError,), {})
    observation = module._canonical_fatal_observation(
        run_id="c" * 32,
        ordinal=1,
        timestamp="2026-08-17T00:00:00.000+00:00",
        fatal_input=module._FatalExceptionInput(long_type, None),
    )

    debug = module._project_canonical_observation(observation).debug.decode("ascii")
    assert "truncated=exception_type" in debug
    assert "[truncated=field_length]" in debug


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
    try:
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
    finally:
        stderr.broken = False
        runtime.close()


def _timeline_renderer_fields(
    *,
    generation: int = 0,
    lifecycle: str = "initialization",
    backend: str = "vulkan",
    device_state: str = "present",
    failure_code: str = "-",
) -> dict[str, object]:
    return {
        "source": "qt",
        "category": "timeline_renderer_runtime_observation",
        "origin": "timeline_quick_adapter",
        "embedding": "qquickview_window_container",
        "backend": backend,
        "device_state": device_state,
        "generation": generation,
        "lifecycle": lifecycle,
        "failure_code": failure_code,
    }


def test_product_projection_time_is_the_only_second_boundary_delta(
    monkeypatch,
    tmp_path: Path,
) -> None:
    """Regression: a second boundary must not make stable projections differ."""

    module, _ = _configure_local_app_data(monkeypatch, tmp_path)
    runtime = module.create_local_diagnostics_runtime()
    try:
        start = datetime(2026, 1, 1, tzinfo=UTC)
        monkeypatch.setattr(module, "_utc_now", lambda: start)
        before = runtime._product_snapshot()
        before_copy = runtime._copy_summary_payload()
        monkeypatch.setattr(
            module,
            "_utc_now",
            lambda: start + timedelta(seconds=1),
        )
        after = runtime._product_snapshot()
        after_copy = runtime._copy_summary_payload()
        assert after != before
        assert replace(after, observed_at=before.observed_at) == before
        assert after_copy.text.replace(
            after.observed_at,
            before.observed_at,
        ) == before_copy.text
    finally:
        runtime.close()


def test_timeline_renderer_file_debug_profiles_are_isolated(
    monkeypatch,
    tmp_path: Path,
) -> None:
    module, _ = _configure_local_app_data(monkeypatch, tmp_path)

    class _Terminal:
        def __init__(self) -> None:
            self.projections: list[bytes] = []

        def _bind_runtime(self) -> None:
            return None

        def _write_debug_projection(self, projection: bytes) -> None:
            self.projections.append(projection)

    terminal = _Terminal()
    runtime = module.create_local_diagnostics_runtime(
        _terminal_capability=terminal,
    )
    observer = runtime._workspace_observer()
    entry_module = importlib.import_module("movix.application_entry")
    try:
        before_view = runtime._product_snapshot()
        before_copy = runtime._copy_summary_payload()
        before_details = runtime._details_projection()

        assert observer._observe_timeline_renderer_runtime_observation(
            **_timeline_renderer_fields()
        )
        file_lines = runtime.active_log_path.read_bytes().splitlines()
        file_projection = file_lines[-1] + b"\n"
        debug_projection = terminal.projections[-1]
        assert file_projection == debug_projection
        assert entry_module._is_timeline_renderer_projection(debug_projection)
        assert b"source=qt" in file_projection
        assert (
            b"category=timeline_renderer_runtime_observation" in file_projection
        )
        assert b"embedding=qquickview_window_container" in file_projection
        assert b"backend=vulkan" in file_projection
        assert b"device_state=present" in file_projection
        assert b"generation=0" in file_projection
        assert b"lifecycle=initialization" in file_projection
        assert b"failure_code=-" in file_projection
        for forbidden in (
            b"exception=",
            b"path=",
            b"project=",
            b"tab=",
            b"vendor=",
            b"driver=",
            b"native",
        ):
            assert forbidden not in file_projection
        assert runtime._product_snapshot() == before_view
        assert runtime._copy_summary_payload() == before_copy
        assert runtime._details_projection() == before_details

        before_file = runtime.active_log_path.read_bytes()
        assert not observer._observe_timeline_renderer_runtime_observation(
            **_timeline_renderer_fields(backend="vendor")
        )
        assert not observer._observe_timeline_renderer_runtime_observation(
            **_timeline_renderer_fields(generation=True)
        )
        assert runtime.active_log_path.read_bytes() == before_file

        assert observer._observe_timeline_renderer_runtime_observation(
            **_timeline_renderer_fields(
                lifecycle="typed_failure",
                failure_code="rhi",
                backend="unavailable",
                device_state="null",
            )
        )
        assert entry_module._is_timeline_renderer_projection(
            terminal.projections[-1]
        )
    finally:
        runtime.close()


def test_timeline_renderer_runtime_family_stops_at_192_rows(
    monkeypatch,
    tmp_path: Path,
) -> None:
    module, _ = _configure_local_app_data(monkeypatch, tmp_path)
    runtime = module.create_local_diagnostics_runtime()
    observer = runtime._workspace_observer()
    lifecycles = (
        "initialization",
        "scenegraph",
        "after_synchronizing",
        "after_frame_end",
        "typed_failure",
        "release",
    )
    try:
        for generation in range(32):
            for lifecycle in lifecycles:
                fields = _timeline_renderer_fields(
                    generation=generation,
                    lifecycle=lifecycle,
                    failure_code=(
                        "rhi" if lifecycle == "typed_failure" else "-"
                    ),
                )
                assert observer._observe_timeline_renderer_runtime_observation(
                    **fields
                )

        before_file = runtime.active_log_path.read_bytes()
        assert runtime._timeline_observation_count == 192
        assert not observer._observe_timeline_renderer_runtime_observation(
            **_timeline_renderer_fields(generation=32)
        )
        assert runtime.active_log_path.read_bytes() == before_file
    finally:
        runtime.close()


def _media_import_fields(**overrides: object) -> dict[str, object]:
    fields: dict[str, object] = {
        "source": "media_import",
        "category": "media_import_review",
        "origin": "media_import_review_dialog",
        "review_id": "media-import-review-owned",
        "item_id": "asset-owned",
        "asset_id": None,
        "code": "media_decode_failed",
        "late_discarded": False,
    }
    fields.update(overrides)
    return fields


def test_media_import_review_family_projects_closed_rows_and_rejects_forgery(
    monkeypatch,
    tmp_path: Path,
) -> None:
    module, _ = _configure_local_app_data(monkeypatch, tmp_path)
    entry_module = importlib.import_module("movix.application_entry")

    class _Terminal:
        def __init__(self) -> None:
            self.projections = []

        def _bind_runtime(self) -> None:
            return None

        def _write_debug_projection(self, projection: bytes) -> None:
            self.projections.append(projection)

    terminal = _Terminal()
    runtime = module.create_local_diagnostics_runtime(_terminal_capability=terminal)
    observer = runtime._workspace_observer()
    try:
        assert observer._observe_media_import_review(**_media_import_fields())
        file_text = runtime.active_log_path.read_text(encoding="ascii")
        debug_text = terminal.projections[-1].decode("ascii")
        for token in (
            "category=media_import_review",
            "phase=probe",
            "lifecycle=failed",
            "code=media_decode_failed",
            "reason=decode_failed",
        ):
            assert token in file_text
            assert token in debug_text
        assert "review=" in file_text and "item=" in file_text
        assert "media-import-review-owned" not in file_text
        assert "asset-owned" not in file_text
        assert "media-import-review-owned" in debug_text
        assert "asset-owned" in debug_text
        assert entry_module._is_debug_projection(terminal.projections[-1])

        # Every closed row keeps its matrix-fixed phase, reason and lifecycle.
        for code in sorted(module._MEDIA_IMPORT_ROWS):
            assert observer._observe_media_import_review(
                **_media_import_fields(code=code)
            )
        assert entry_module._is_debug_projection(terminal.projections[-1])

        before = runtime.active_log_path.read_bytes()
        for forged in (
            _media_import_fields(code="forged_code"),
            _media_import_fields(source="media"),
            _media_import_fields(category="media_import_other"),
            _media_import_fields(origin="other_dialog"),
            _media_import_fields(review_id=""),
            _media_import_fields(item_id="-"),
            _media_import_fields(item_id="sp ace"),
            _media_import_fields(asset_id="bad asset"),
            _media_import_fields(late_discarded="false"),
        ):
            assert not observer._observe_media_import_review(**forged)
        assert runtime.active_log_path.read_bytes() == before

        # A sensitive path-shaped identity is filtered by the one redactor.
        assert observer._observe_media_import_review(
            **_media_import_fields(item_id=r"C:\Users\alice\private\evil.mp4")
        )
        assert r"C:\Users\alice" not in runtime.active_log_path.read_text(
            encoding="ascii"
        )
        assert r"C:\Users\alice" not in terminal.projections[-1].decode("ascii")
    finally:
        runtime.close()


def test_media_import_review_late_discarded_is_debug_only(
    monkeypatch,
    tmp_path: Path,
) -> None:
    module, _ = _configure_local_app_data(monkeypatch, tmp_path)

    class _Terminal:
        def __init__(self) -> None:
            self.projections = []

        def _bind_runtime(self) -> None:
            return None

        def _write_debug_projection(self, projection: bytes) -> None:
            self.projections.append(projection)

    terminal = _Terminal()
    runtime = module.create_local_diagnostics_runtime(_terminal_capability=terminal)
    observer = runtime._workspace_observer()
    try:
        before = runtime.active_log_path.read_bytes()
        assert observer._observe_media_import_review(
            **_media_import_fields(late_discarded=True)
        )
        assert runtime.active_log_path.read_bytes() == before
        debug_text = terminal.projections[-1].decode("ascii")
        assert "late_discarded=true" in debug_text
        assert runtime._product_snapshot().errors[0] == (
            "No current error recorded."
        )
    finally:
        runtime.close()


def test_media_import_review_debug_stack_keeps_path_and_cause_debug_only(
    monkeypatch,
    tmp_path: Path,
) -> None:
    module, _ = _configure_local_app_data(monkeypatch, tmp_path)
    entry_module = importlib.import_module("movix.application_entry")
    from movix.media import MediaError

    class _Terminal:
        def __init__(self) -> None:
            self.projections: list[bytes] = []

        def _bind_runtime(self) -> None:
            return None

        def _write_debug_projection(self, projection: bytes) -> None:
            self.projections.append(projection)

    terminal = _Terminal()
    runtime = module.create_local_diagnostics_runtime(_terminal_capability=terminal)
    observer = runtime._workspace_observer()

    def _build() -> None:
        try:
            raise FileNotFoundError(2, "No such file or directory")
        except FileNotFoundError as cause:
            raise MediaError(
                "media_open_failed",
                r"Unable to open media file C:\Users\alice\private\bad.mp4: "
                "Invalid data found when processing input",
                container_stream_index=2,
            ) from cause

    caught: MediaError | None = None
    try:
        _build()
    except MediaError as error:
        caught = error
    assert caught is not None
    try:
        assert observer._observe_media_import_review(
            **_media_import_fields(
                code="media_open_failed",
                media_path=r"C:\Users\alice\private\bad.mp4",
                container_stream_index=2,
                exception=caught,
            )
        )
        debug_text = terminal.projections[-1].decode("ascii")
        file_text = runtime.active_log_path.read_text(encoding="ascii")
        assert (
            "media-import-source file=" + r"C:\Users\alice\private\bad.mp4"
            in debug_text
        )
        assert "stream=2" in debug_text
        assert (
            "media-import-chain index=1 relation=root exception=MediaError"
            in debug_text
        )
        assert (
            "media-import-chain index=2 relation=cause "
            "exception=FileNotFoundError" in debug_text
        )
        assert "Invalid data found when processing input" in debug_text
        assert "No such file or directory" in debug_text
        assert "media-import-frame index=1" in debug_text
        assert entry_module._is_debug_projection(terminal.projections[-1])

        assert "media-import-source" not in file_text
        assert "media-import-frame" not in file_text
        assert "media-import-chain" not in file_text
        assert "Invalid data found" not in file_text
        assert "No such file or directory" not in file_text
        assert r"C:\Users\alice" not in file_text
        summary = runtime._product_snapshot().errors[0]
        assert r"C:\Users\alice" not in summary
        assert "Invalid data found" not in summary

        # A late result keeps the same full debug stack but stays Debug-only.
        before = runtime.active_log_path.read_bytes()
        assert observer._observe_media_import_review(
            **_media_import_fields(
                code="media_open_failed",
                media_path=r"C:\Users\alice\private\bad.mp4",
                container_stream_index=2,
                exception=caught,
                late_discarded=True,
            )
        )
        assert runtime.active_log_path.read_bytes() == before
        late_debug = terminal.projections[-1].decode("ascii")
        assert "late_discarded=true" in late_debug
        assert "media-import-chain index=1" in late_debug
    finally:
        runtime.close()


def _media_drop_fields(**overrides: object) -> dict[str, object]:
    fields: dict[str, object] = {
        "source": "media_drop",
        "category": "media_drop_lifecycle",
        "origin": "timeline_media_drop",
        "gesture_id": "drop-000001",
        "asset_id": "sync-asset",
        "code": "media_drop_pressed",
        "reason": "-",
        "late_discarded": False,
        "track_id": "v1",
        "at_value": 50,
        "at_timescale": 25,
        "window_width": 1280,
        "window_height": 720,
        "scale_percent": 200,
    }
    fields.update(overrides)
    return fields


def test_media_drop_lifecycle_projects_closed_rows_and_rejects_forgery(
    monkeypatch,
    tmp_path: Path,
) -> None:
    module, _ = _configure_local_app_data(monkeypatch, tmp_path)
    entry_module = importlib.import_module("movix.application_entry")

    class _Terminal:
        def __init__(self) -> None:
            self.projections = []

        def _bind_runtime(self) -> None:
            return None

        def _write_debug_projection(self, projection: bytes) -> None:
            self.projections.append(projection)

    terminal = _Terminal()
    runtime = module.create_local_diagnostics_runtime(_terminal_capability=terminal)
    observer = runtime._workspace_observer()
    try:
        # Every closed row keeps its matrix-fixed phase and lifecycle, and the
        # Application Entry accepts the exact runtime-filtered bytes.
        for code, (phase, lifecycle) in sorted(module._MEDIA_DROP_ROWS.items()):
            allowed = module._MEDIA_DROP_REASONS_BY_CODE[code]
            reason = "-" if "-" in allowed else sorted(allowed)[0]
            late = code == "media_drop_admission_late"
            assert observer._observe_media_drop_lifecycle(
                **_media_drop_fields(
                    code=code,
                    reason=reason,
                    late_discarded=late,
                )
            ), code
            debug_text = terminal.projections[-1].decode("ascii")
            for token in (
                "source=media_drop",
                "category=media_drop_lifecycle",
                "origin=timeline_media_drop",
                "phase=" + phase,
                "lifecycle=" + lifecycle,
                "code=" + code,
                "reason=" + reason,
            ):
                assert token in debug_text, (code, token)
            assert entry_module._is_debug_projection(terminal.projections[-1])

        # File/View alias the gesture, asset and track; Debug keeps the full
        # runtime-filtered values.
        assert observer._observe_media_drop_lifecycle(
            **_media_drop_fields(code="media_drop_placement_blocked", reason="target_collision")
        )
        file_text = runtime.active_log_path.read_text(encoding="ascii")
        debug_text = terminal.projections[-1].decode("ascii")
        for raw in ("drop-000001", "sync-asset", "v1"):
            assert raw not in file_text
            assert raw in debug_text
        assert "window=1280x720" in file_text
        assert "scale=200" in file_text
        assert "at=50/25" in file_text

        # A dispatch failure keeps the concrete stable editing/Core code instead
        # of a generic placeholder, and the mirrored Application Entry grammar
        # accepts the same identities.
        for stable_code in ("conform_required", "frame_misaligned", "clip_overlap"):
            assert observer._observe_media_drop_lifecycle(
                **_media_drop_fields(
                    code="media_drop_dispatch_failed",
                    reason=stable_code,
                )
            ), stable_code
            assert entry_module._is_debug_projection(terminal.projections[-1])

        before = runtime.active_log_path.read_bytes()
        for forged in (
            _media_drop_fields(code="forged_code"),
            _media_drop_fields(source="media"),
            _media_drop_fields(category="media_drop_other"),
            _media_drop_fields(origin="other"),
            _media_drop_fields(gesture_id=""),
            _media_drop_fields(gesture_id="-"),
            _media_drop_fields(asset_id="bad asset"),
            _media_drop_fields(track_id="sp ace"),
            _media_drop_fields(late_discarded="false"),
            _media_drop_fields(reason="escape"),
            _media_drop_fields(code="media_drop_placement_blocked", reason="-"),
            _media_drop_fields(
                code="media_drop_dispatch_failed",
                reason=r"C:\Users\alice\private\evil.mp4",
            ),
            _media_drop_fields(
                code="media_drop_dispatch_failed",
                reason="unexpected free text",
            ),
            _media_drop_fields(at_value=None),
            _media_drop_fields(at_timescale=0),
            _media_drop_fields(scale_percent=0),
            _media_drop_fields(window_width=None),
        ):
            assert not observer._observe_media_drop_lifecycle(**forged)
        assert runtime.active_log_path.read_bytes() == before

        # A sensitive path-shaped asset identity is filtered by the one
        # redactor even in the Debug profile.
        assert observer._observe_media_drop_lifecycle(
            **_media_drop_fields(
                code="media_drop_placement_blocked",
                reason="target_collision",
                asset_id=r"C:\Users\alice\private\evil.mp4",
            )
        )
        assert r"C:\Users\alice" not in runtime.active_log_path.read_text(
            encoding="ascii"
        )
        assert r"C:\Users\alice" not in terminal.projections[-1].decode("ascii")
    finally:
        runtime.close()


def test_media_drop_lifecycle_late_result_is_debug_only(
    monkeypatch,
    tmp_path: Path,
) -> None:
    module, _ = _configure_local_app_data(monkeypatch, tmp_path)

    class _Terminal:
        def __init__(self) -> None:
            self.projections = []

        def _bind_runtime(self) -> None:
            return None

        def _write_debug_projection(self, projection: bytes) -> None:
            self.projections.append(projection)

    terminal = _Terminal()
    runtime = module.create_local_diagnostics_runtime(_terminal_capability=terminal)
    observer = runtime._workspace_observer()
    try:
        assert observer._observe_media_drop_lifecycle(
            **_media_drop_fields(code="media_drop_admission_pending")
        )
        before = runtime.active_log_path.read_bytes()
        assert observer._observe_media_drop_lifecycle(
            **_media_drop_fields(
                code="media_drop_admission_late",
                late_discarded=True,
            )
        )
        assert runtime.active_log_path.read_bytes() == before
        late_debug = terminal.projections[-1].decode("ascii")
        assert "late_discarded=true" in late_debug
        assert "lifecycle=discarded" in late_debug
        # The late row is Debug-only: it never becomes the current View summary.
        assert "media_drop_admission_pending" in runtime._product_snapshot().errors[0]
    finally:
        runtime.close()
