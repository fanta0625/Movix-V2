import importlib
import json
import re
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest


def _entry_module():
    return importlib.import_module("movix.application_entry")


def _project_root() -> Path:
    return Path(__file__).parents[1]


class _TerminalStream:
    def __init__(self, *, writable: bool = True) -> None:
        self.close_calls = 0
        self.closed = False
        self._writable = writable
        self.writes = []

    def close(self) -> None:
        self.close_calls += 1
        self.closed = True

    def flush(self) -> None:
        return None

    def writable(self) -> bool:
        return self._writable

    def write(self, value: str) -> int:
        self.writes.append(value)
        return len(value)


class _DelegateCalls(list):
    """Keep handoff assertions while recording the private version scalar."""

    def __init__(self) -> None:
        super().__init__()
        self.application_versions: list[str] = []


def _capture_delegate(monkeypatch, module, result: int = 17):
    calls = _DelegateCalls()

    def delegate(argv, bootstrap_handoff, application_version):
        calls.append((list(argv), bootstrap_handoff))
        calls.application_versions.append(application_version)
        return result

    monkeypatch.setattr(module, "_delegate_to_qt", delegate)
    return calls


def _capture_headless(monkeypatch, module, result: int = 19):
    calls = []

    def delegate(argv):
        calls.append(list(argv))
        return result

    monkeypatch.setattr(module, "_delegate_to_cli", delegate)
    return calls


def _forbid_qt_import(monkeypatch, module) -> None:
    def fail_qt_import(name: str):
        raise AssertionError(f"Qt imported for {name}")

    monkeypatch.setattr(module.importlib, "import_module", fail_qt_import)


def test_bootstrap_import_does_not_load_qt() -> None:
    before = set(sys.modules)
    module = _entry_module()
    newly_loaded = set(sys.modules) - before

    assert module is not None
    assert not any(name == "PySide6" or name.startswith("PySide6.") for name in newly_loaded)
    assert "movix.ui.qt.application" not in newly_loaded


def test_invalid_argv_returns_two_without_importing_qt(monkeypatch) -> None:
    module = _entry_module()
    _forbid_qt_import(monkeypatch, module)

    assert module.main(["--unknown-option"]) == 2


def test_normal_mode_skips_terminal_effect_and_delegates_once_with_existing_argv(
    monkeypatch,
) -> None:
    module = _entry_module()
    calls = _capture_delegate(monkeypatch, module, result=23)

    monkeypatch.setattr(
        module,
        "_establish_debug_terminal",
        lambda: (_ for _ in ()).throw(AssertionError("terminal effect touched")),
    )

    assert module.main(["relative-project.movix"]) == 23
    assert calls == [(["relative-project.movix"], None)]
    assert calls.application_versions == [module.__version__]


def test_debug_reuses_the_launching_terminal_streams(monkeypatch) -> None:
    module = _entry_module()
    stdout = _TerminalStream()
    stderr = _TerminalStream()
    calls = _capture_delegate(monkeypatch, module)

    monkeypatch.setattr(module.sys, "platform", "win32")
    monkeypatch.setattr(module.sys, "stdout", stdout)
    monkeypatch.setattr(module.sys, "stderr", stderr)

    assert module.main(["--debug", "relative-project.movix"]) == 17
    assert calls[0][0] == ["relative-project.movix"]
    assert calls.application_versions == [module.__version__]
    capability = calls[0][1]._consume()
    assert capability._stdout is stdout
    assert capability._stderr is stderr


@pytest.mark.parametrize(
    "stdout",
    [_TerminalStream(writable=False), None],
)
def test_debug_without_writable_streams_fails_closed_before_qt(
    monkeypatch,
    stdout,
) -> None:
    module = _entry_module()
    _forbid_qt_import(monkeypatch, module)
    monkeypatch.setattr(module.sys, "platform", "win32")
    monkeypatch.setattr(module.sys, "stdout", stdout)
    monkeypatch.setattr(module.sys, "stderr", _TerminalStream())

    assert module.main(["--debug"]) == 1


def test_debug_without_writable_stderr_fails_closed_before_qt(monkeypatch) -> None:
    module = _entry_module()
    _forbid_qt_import(monkeypatch, module)
    monkeypatch.setattr(module.sys, "platform", "linux")
    monkeypatch.setattr(module.sys, "stdout", _TerminalStream())
    monkeypatch.setattr(module.sys, "stderr", _TerminalStream(writable=False))

    assert module.main(["--debug"]) == 1


def test_private_handoff_consumes_exactly_once() -> None:
    module = _entry_module()
    capability = module._TerminalCapability(_TerminalStream(), _TerminalStream())
    handoff = module._BootstrapHandoff(capability)

    assert handoff._consume() is capability
    with pytest.raises(module._BootstrapInvariantError):
        handoff._consume()


def test_debug_option_removal_preserves_project_after_double_dash(monkeypatch) -> None:
    module = _entry_module()
    calls = _capture_delegate(monkeypatch, module)
    capability = module._TerminalCapability(_TerminalStream(), _TerminalStream())

    monkeypatch.setattr(module, "_establish_debug_terminal", lambda: capability)

    assert module.main(["--debug", "--", "--debug"]) == 17
    assert calls == [(["--", "--debug"], calls[0][1])]
    assert calls[0][1]._consume() is capability


def test_headless_subcommand_is_dispatched_without_qt(monkeypatch) -> None:
    module = _entry_module()
    calls = _capture_headless(monkeypatch, module)
    _forbid_qt_import(monkeypatch, module)

    assert module.main(["inspect", "a.movix"]) == 19
    assert module.main(["--json", "validate", "a.movix"]) == 19
    assert module.main(["mcp", "serve"]) == 19
    assert calls == [
        ["inspect", "a.movix"],
        ["--json", "validate", "a.movix"],
        ["mcp", "serve"],
    ]


def test_explicit_separator_keeps_a_project_path_that_names_a_command(
    monkeypatch,
) -> None:
    module = _entry_module()
    calls = _capture_delegate(monkeypatch, module)
    headless: list[list[str]] = []

    monkeypatch.setattr(
        module,
        "_delegate_to_cli",
        lambda argv: headless.append(list(argv)) or 19,
    )

    assert module.main(["--", "inspect"]) == 17
    assert calls[0][0] == ["--", "inspect"]
    assert headless == []


def test_bootstrap_command_table_matches_the_cli_surface() -> None:
    module = _entry_module()
    from movix.cli.main import COMMANDS, GLOBAL_HEADLESS_OPTIONS

    assert module._CLI_COMMANDS == frozenset(COMMANDS)
    assert module._CLI_GLOBAL_OPTIONS == GLOBAL_HEADLESS_OPTIONS


def test_a_path_that_is_not_a_command_keeps_desktop_semantics(monkeypatch) -> None:
    module = _entry_module()
    calls = _capture_delegate(monkeypatch, module)

    assert module.main(["my project.movix"]) == 17
    assert calls[0][0] == ["my project.movix"]


class _ProjectionTextStream(_TerminalStream):
    def __init__(
        self,
        *,
        write_result: object = None,
        write_error: BaseException | None = None,
        flush_error: BaseException | None = None,
    ) -> None:
        super().__init__()
        self._flush_error = flush_error
        self._write_error = write_error
        self._write_result = write_result

    def flush(self) -> None:
        if self._flush_error is not None:
            raise self._flush_error

    def write(self, value: str) -> object:
        self.writes.append(value)
        if self._write_error is not None:
            raise self._write_error
        return self._write_result


class _ProjectionBytesBuffer:
    def __init__(
        self,
        *,
        write_result: object = None,
        write_error: BaseException | None = None,
        flush_error: BaseException | None = None,
    ) -> None:
        self.flush_error = flush_error
        self.write_error = write_error
        self.write_result = write_result
        self.writes = []

    def flush(self) -> None:
        if self.flush_error is not None:
            raise self.flush_error

    def write(self, value: bytes) -> object:
        self.writes.append(value)
        if self.write_error is not None:
            raise self.write_error
        return self.write_result


class _ProjectionBytesStream(_TerminalStream):
    def __init__(self, buffer: _ProjectionBytesBuffer) -> None:
        super().__init__()
        self.buffer = buffer


_LIFECYCLE_PROJECTION = (
    b"run=0123456789abcdef0123456789abcdef ordinal=1 "
    b"time=2026-08-14T00:00:00.000+00:00 source=application "
    b"event=runtime_started\n"
)

_FATAL_PROJECTION = (
    b"fatal run=0123456789abcdef0123456789abcdef ordinal=2 "
    b"time=2026-08-14T00:00:00.000+00:00 source=qt category=unknown "
    b"exception=RuntimeError\n"
    b"fatal-frame index=1 file=C:\\Users\\alice\\source.py function=callback line=12\n"
)

_MEDIA_PROJECTION = (
    b"media run=0123456789abcdef0123456789abcdef ordinal=3 "
    b"time=2026-08-17T00:00:00.000+00:00 source=media "
    b"category=media_worker_execution_failure phase=worker_execution "
    b"lifecycle=pending late_discarded=false origin=media_observation_owner "
    b"work=media-work-owned subscription=media-subscription-owned "
    b"batch=media-batch-owned revision=4 evidence=- tab=tab-owned "
    b"session=session-owned runtime=runtime-owned runtime_generation=2 "
    b"project=project-owned project_revision=8 source_context=source-owned "
    b"source_context_revision=3 exception=RuntimeError\n"
    b"media-chain index=1 relation=root exception=RuntimeError\n"
    b"media-frame index=1 file=C:\\Users\\alice\\source.py "
    b"function=callback line=12\n"
)

_MEDIA_IMPORT_PROJECTION = (
    b"media-import run=0123456789abcdef0123456789abcdef ordinal=6 "
    b"time=2026-08-17T00:00:00.000+00:00 source=media_import "
    b"category=media_import_review phase=probe lifecycle=failed "
    b"late_discarded=false origin=media_import_review_dialog "
    b"review=Review-owned item=Item-owned asset=- "
    b"code=media_decode_failed reason=decode_failed stream=-\n"
)

_MEDIA_IMPORT_DEBUG_PROJECTION = (
    b"media-import run=0123456789abcdef0123456789abcdef ordinal=6 "
    b"time=2026-08-17T00:00:00.000+00:00 source=media_import "
    b"category=media_import_review phase=probe lifecycle=failed "
    b"late_discarded=false origin=media_import_review_dialog "
    b"review=media-import-review-owned item=asset-owned asset=- "
    b"code=media_open_failed reason=container_open_failed stream=2\n"
    b"media-import-source file=C:\\Users\\alice\\bad.mp4\n"
    b"media-import-chain index=1 relation=root exception=MediaError "
    b"message=Unable to open media file C:\\Users\\alice\\bad.mp4: "
    b"Invalid data found when processing input\n"
    b"media-import-chain index=2 relation=cause exception=FFmpegError "
    b"message=Invalid data found when processing input\n"
    b"media-import-frame index=1 file=C:\\Users\\alice\\probe.py "
    b"function=probe_with_pyav line=120\n"
)

_MEDIA_DROP_PROJECTION = (
    b"media-drop run=0123456789abcdef0123456789abcdef ordinal=6 "
    b"time=2026-08-17T00:00:00.000+00:00 source=media_drop "
    b"category=media_drop_lifecycle phase=placement lifecycle=blocked "
    b"late_discarded=false origin=timeline_media_drop gesture=Gesture-owned "
    b"asset=Asset-owned code=media_drop_placement_blocked "
    b"reason=target_collision track=Track-owned at=50/25 "
    b"window=1280x720 scale=200\n"
)

_WORKSPACE_PROJECTION = (
    b"workspace run=0123456789abcdef0123456789abcdef ordinal=4 "
    b"time=2026-08-17T00:00:00.000+00:00 source=workspace "
    b"category=workspace_projection_degraded "
    b"code=program_settings_projection_refresh_failed "
    b"phase=program_settings_projection_refresh lifecycle=committed "
    b"origin=workspace_command_router operation=operation-owned "
    b"workspace=workspace-owned workspace_revision=7 "
    b"command=edit.apply_program_settings tab=tab-owned "
    b"session=session-owned runtime=runtime-owned runtime_generation=2 "
    b"project=project-owned project_revision=8 command_revision=11 "
    b"exception=RuntimeError\n"
    b"workspace-chain index=1 relation=root exception=RuntimeError\n"
    b"workspace-frame index=1 file=C:\\Users\\alice\\source.py "
    b"function=callback line=12\n"
)

_WORKSPACE_OPERATION_PROJECTION = (
    b"workspace run=0123456789abcdef0123456789abcdef ordinal=5 "
    b"time=2026-08-18T00:00:00.000+00:00 source=workspace "
    b"category=workspace_operation_failure owner=workspace "
    b"code=workspace_path_invalid phase=loading lifecycle=rejected "
    b"late_discarded=false origin=workspace_command_router "
    b"invocation=invocation-owned operation=operation-owned "
    b"workspace=workspace-owned workspace_revision=7 command=document.open "
    b"continuation=- reason=- tab=- tab_revision=- session=- session_revision=- "
    b"runtime=- runtime_revision=- runtime_generation=- project=- "
    b"project_revision=- command_revision=12\n"
)

_WORKSPACE_PATH_IDENTITY_PROJECTION = (
    _WORKSPACE_OPERATION_PROJECTION.replace(
        b"code=workspace_path_invalid phase=loading",
        b"code=workspace_path_identity_unavailable phase=preparing",
    ).replace(b"reason=-", b"reason=directory_case_rule_unavailable")
)

_WORKSPACE_CAUGHT_PROJECTION = (
    b"workspace run=0123456789abcdef0123456789abcdef ordinal=6 "
    b"time=2026-08-18T00:00:00.000+00:00 source=workspace "
    b"category=workspace_caught_exception "
    b"code=workspace_lifecycle_continue_failed phase=lifecycle_continue "
    b"lifecycle=failed late_discarded=false origin=workspace_lifecycle_driver "
    b"invocation=invocation-owned operation=operation-owned "
    b"workspace=workspace-owned workspace_revision=7 command=document.close "
    b"continuation=continuation-owned effect=- effect_kind=- "
    b"tab=tab-owned tab_revision=2 session=session-owned session_revision=3 "
    b"runtime=runtime-owned runtime_revision=4 runtime_generation=5 "
    b"project=project-owned project_revision=6 command_revision=12 "
    b"exception=RuntimeError\n"
    b"workspace-chain index=1 relation=root exception=RuntimeError\n"
    b"workspace-frame index=1 file=C:\\Users\\alice\\source.py "
    b"function=callback line=12\n"
)

_WORKSPACE_SHELL_EFFECT_PROJECTION = (
    b"workspace run=0123456789abcdef0123456789abcdef ordinal=7 "
    b"time=2026-08-18T00:00:00.000+00:00 source=workspace "
    b"category=workspace_caught_exception code=workspace_shell_effect_failed "
    b"phase=shell_effect lifecycle=terminal late_discarded=false "
    b"origin=workspace_shell_effect_executor invocation=invocation-owned "
    b"operation=- workspace=workspace-owned workspace_revision=7 "
    b"command=export.open_panel continuation=- effect=effect-owned "
    b"effect_kind=set_export_panel_visible tab=tab-owned tab_revision=2 "
    b"session=session-owned session_revision=3 runtime=runtime-owned "
    b"runtime_revision=4 runtime_generation=5 project=project-owned "
    b"project_revision=6 command_revision=12 exception=RuntimeError\n"
    b"workspace-chain index=1 relation=root exception=RuntimeError\n"
)

_PREVIEW_TYPED_PROJECTION = (
    b"preview run=0123456789abcdef0123456789abcdef ordinal=8 "
    b"time=2026-08-18T00:00:00.000+00:00 source=preview "
    b"category=preview_admission_failure origin=workspace_preview_runtime "
    b"code=core_graph_invalid phase=plan lifecycle=blocked "
    b"late_discarded=false tab=tab-owned session=session-owned "
    b"runtime=runtime-owned runtime_generation=2 project=project-owned "
    b"project_revision=8 source_context=source-owned source_context_revision=3 "
    b"request=request-owned request_revision=1 batch=- batch_revision=- "
    b"subscription=-\n"
)

_PREVIEW_CAUGHT_PROJECTION = (
    b"preview run=0123456789abcdef0123456789abcdef ordinal=9 "
    b"time=2026-08-18T00:00:00.000+00:00 source=preview "
    b"category=preview_admission_failure origin=workspace_preview_runtime "
    b"code=preview_preflight_exception phase=preflight lifecycle=failed "
    b"late_discarded=false tab=tab-owned session=session-owned "
    b"runtime=runtime-owned runtime_generation=2 project=project-owned "
    b"project_revision=8 source_context=source-owned source_context_revision=3 "
    b"request=request-owned request_revision=1 batch=batch-owned "
    b"batch_revision=4 subscription=subscription-owned exception=RuntimeError\n"
    b"preview-chain index=1 relation=root exception=RuntimeError\n"
    b"preview-frame index=1 file=C:\\Users\\alice\\source.py "
    b"function=callback line=12\n"
)

_EXPORT_TYPED_PROJECTION = (
    b"export run=0123456789abcdef0123456789abcdef ordinal=12 "
    b"time=2026-08-18T00:00:00.000+00:00 source=export "
    b"category=export_preflight_or_plan_failure origin=workspace_export_runtime "
    b"code=export_frame_rate_unsupported phase=plan lifecycle=blocked "
    b"late_discarded=false tab=tab-owned session=session-owned "
    b"runtime=runtime-owned runtime_generation=2 project=project-owned "
    b"project_revision=8 source_context=source-owned source_context_revision=3 "
    b"request=request-owned request_revision=1 batch=- batch_revision=- "
    b"subscription=- job=-\n"
)

_EXPORT_CAUGHT_PROJECTION = (
    b"export run=0123456789abcdef0123456789abcdef ordinal=13 "
    b"time=2026-08-18T00:00:00.000+00:00 source=export "
    b"category=export_preflight_or_plan_failure origin=workspace_export_runtime "
    b"code=export_preflight_exception phase=preflight lifecycle=failed "
    b"late_discarded=false tab=tab-owned session=session-owned "
    b"runtime=runtime-owned runtime_generation=2 project=project-owned "
    b"project_revision=8 source_context=source-owned source_context_revision=3 "
    b"request=request-owned request_revision=1 batch=batch-owned "
    b"batch_revision=4 subscription=subscription-owned job=- exception=RuntimeError\n"
    b"export-chain index=1 relation=root exception=RuntimeError\n"
    b"export-frame index=1 file=C:\\Users\\alice\\source.py "
    b"function=preflight line=12\n"
)

_EXPORT_BACKEND_TYPED_PROJECTION = (
    b"export-backend run=0123456789abcdef0123456789abcdef ordinal=14 "
    b"time=2026-08-18T00:00:00.000+00:00 source=export "
    b"category=export_backend_failure origin=workspace_export_runtime "
    b"code=export_backend_unexpected phase=render lifecycle=failed "
    b"late_discarded=false tab=tab-owned session=session-owned "
    b"runtime=runtime-owned runtime_generation=2 project=project-owned "
    b"project_revision=8 source_context=source-owned source_context_revision=3 "
    b"request=request-owned request_revision=1 job=job-owned lease=lease-owned\n"
)

_EXPORT_BACKEND_CAUGHT_PROJECTION = (
    b"export-backend run=0123456789abcdef0123456789abcdef ordinal=15 "
    b"time=2026-08-18T00:00:00.000+00:00 source=export "
    b"category=export_backend_failure origin=workspace_export_runtime "
    b"code=export_backend_exception phase=render lifecycle=failed "
    b"late_discarded=false tab=tab-owned session=session-owned "
    b"runtime=runtime-owned runtime_generation=2 project=project-owned "
    b"project_revision=8 source_context=source-owned source_context_revision=3 "
    b"request=request-owned request_revision=1 job=job-owned lease=lease-owned "
    b"exception=RuntimeError\n"
    b"export-backend-chain index=1 relation=root exception=RuntimeError\n"
    b"export-backend-frame index=1 file=C:\\Users\\alice\\source.py "
    b"function=backend line=12\n"
)

_PREVIEW_PLAYBACK_TYPED_PROJECTION = (
    b"preview run=0123456789abcdef0123456789abcdef ordinal=10 "
    b"time=2026-08-18T00:00:00.000+00:00 source=preview "
    b"category=preview_playback_failure origin=workspace_preview_runtime "
    b"kind=media code=media_decode_failed phase=audio_worker lifecycle=failed "
    b"late_discarded=false tab=tab-owned session=session-owned runtime=runtime-owned "
    b"runtime_generation=2 project=project-owned project_revision=8 "
    b"source_context=source-owned source_context_revision=3 "
    b"request=request-owned request_revision=1 generation=4 device_epoch=2 "
    b"request_identity=audio-4-2-7\n"
)

_PREVIEW_PLAYBACK_CAUGHT_PROJECTION = (
    b"preview run=0123456789abcdef0123456789abcdef ordinal=11 "
    b"time=2026-08-18T00:00:00.000+00:00 source=preview "
    b"category=preview_playback_failure origin=workspace_preview_runtime "
    b"kind=playback code=preview_playback_port_exception phase=port lifecycle=failed "
    b"late_discarded=false tab=tab-owned session=session-owned runtime=runtime-owned "
    b"runtime_generation=2 project=project-owned project_revision=8 "
    b"source_context=source-owned source_context_revision=3 "
    b"request=request-owned request_revision=1 generation=4 device_epoch=2 "
    b"request_identity=port-4-2 exception=RuntimeError\n"
    b"playback-chain index=1 relation=root exception=RuntimeError\n"
    b"playback-frame index=1 file=C:\\Program Files\\Movix\\preview source.py "
    b"function=callback line=12\n"
)

_QT_THEME_TYPED_PROJECTION = (
    b"qt-theme run=0123456789abcdef0123456789abcdef ordinal=16 "
    b"time=2026-08-18T00:00:00.000+00:00 source=qt "
    b"category=qt_theme_projection_failure origin=semantic_theme "
    b"sink=application code=qt_theme_application_apply_failed phase=apply "
    b"lifecycle=failed late_discarded=false\n"
)

_QT_THEME_CAUGHT_PROJECTION = (
    b"qt-theme run=0123456789abcdef0123456789abcdef ordinal=17 "
    b"time=2026-08-18T00:00:00.000+00:00 source=qt "
    b"category=qt_theme_projection_failure origin=semantic_theme "
    b"sink=private_sink code=qt_theme_sink_restore_failed phase=restore "
    b"lifecycle=failed late_discarded=false exception=RuntimeError\n"
    b"qt-theme-chain index=1 relation=root exception=RuntimeError\n"
    b"qt-theme-frame index=1 file=C:\\Program Files\\Movix\\semantic theme.py "
    b"function=restore_theme line=12\n"
)


@pytest.mark.parametrize(
    "stderr",
    [
        _ProjectionTextStream(write_result=1),
        _ProjectionTextStream(write_result=None),
        _ProjectionTextStream(write_error=OSError("write failed")),
        _ProjectionTextStream(write_error=RuntimeError("write failed")),
        _ProjectionTextStream(write_result=len(_LIFECYCLE_PROJECTION), flush_error=OSError("flush failed")),
        _ProjectionTextStream(
            write_result=len(_LIFECYCLE_PROJECTION),
            flush_error=RuntimeError("flush failed"),
        ),
        _ProjectionBytesStream(_ProjectionBytesBuffer(write_result=1)),
        _ProjectionBytesStream(_ProjectionBytesBuffer(write_result=None)),
        _ProjectionBytesStream(_ProjectionBytesBuffer(write_error=OSError("write failed"))),
        _ProjectionBytesStream(
            _ProjectionBytesBuffer(
                write_result=len(_LIFECYCLE_PROJECTION),
                flush_error=OSError("flush failed"),
            )
        ),
    ],
)
def test_terminal_projection_failures_force_exit_once(stderr) -> None:
    module = _entry_module()
    termination_codes = []

    class _TerminalExit(BaseException):
        pass

    def terminate(code: int) -> None:
        termination_codes.append(code)
        raise _TerminalExit()

    capability = module._TerminalCapability(
        _TerminalStream(),
        stderr,
        terminator=terminate,
    )
    capability._bind_runtime()

    with pytest.raises(_TerminalExit):
        capability._write_debug_projection(_LIFECYCLE_PROJECTION)
    assert termination_codes == [1]


@pytest.mark.parametrize("stream_name", ["stdout", "stderr"])
@pytest.mark.parametrize("failure", ["closed", "unwritable"])
def test_terminal_stream_loss_forces_exit_once_before_write(
    stream_name: str,
    failure: str,
) -> None:
    module = _entry_module()
    stdout = _TerminalStream()
    stderr = _TerminalStream()
    broken_stream = stdout if stream_name == "stdout" else stderr
    if failure == "closed":
        broken_stream.closed = True
    else:
        broken_stream._writable = False
    termination_codes = []

    class _TerminalExit(BaseException):
        pass

    def terminate(code: int) -> None:
        termination_codes.append(code)
        raise _TerminalExit()

    capability = module._TerminalCapability(stdout, stderr, terminator=terminate)
    capability._bind_runtime()

    with pytest.raises(_TerminalExit):
        capability._write_debug_projection(_LIFECYCLE_PROJECTION)
    assert termination_codes == [1]
    assert stderr.writes == []


def test_terminal_capability_accepts_only_private_debug_projections() -> None:
    module = _entry_module()
    stdout = _TerminalStream()
    stderr = _TerminalStream()
    capability = module._TerminalCapability(stdout, stderr)
    capability._bind_runtime()

    capability._write_debug_projection(_FATAL_PROJECTION)

    assert stdout.writes == []
    assert stderr.writes == [_FATAL_PROJECTION.decode("ascii")]
    with pytest.raises(module._BootstrapInvariantError):
        capability._write_debug_projection(b"unrestricted bytes\n")


def test_terminal_capability_accepts_only_runtime_filtered_media_projection() -> None:
    module = _entry_module()
    stdout = _TerminalStream()
    stderr = _TerminalStream()
    capability = module._TerminalCapability(stdout, stderr)
    capability._bind_runtime()

    capability._write_debug_projection(_MEDIA_PROJECTION)

    assert stderr.writes == [_MEDIA_PROJECTION.decode("ascii")]
    with pytest.raises(module._BootstrapInvariantError):
        capability._write_debug_projection(
            _MEDIA_PROJECTION.replace(
                b"media-chain index=1 relation=root exception=RuntimeError",
                b"media-chain index=1 relation=root message=RAW_ARGS",
            )
        )


def test_terminal_capability_accepts_filtered_media_import_projection() -> None:
    module = _entry_module()
    stdout = _TerminalStream()
    stderr = _TerminalStream()
    capability = module._TerminalCapability(stdout, stderr)
    capability._bind_runtime()

    capability._write_debug_projection(_MEDIA_IMPORT_PROJECTION)

    assert stderr.writes == [_MEDIA_IMPORT_PROJECTION.decode("ascii")]
    for forged in (
        _MEDIA_IMPORT_PROJECTION.replace(
            b"source=media_import",
            b"source=media",
        ),
        _MEDIA_IMPORT_PROJECTION.replace(
            b"category=media_import_review",
            b"category=media_worker_execution_failure",
        ),
        _MEDIA_IMPORT_PROJECTION.replace(
            b"reason=decode_failed",
            b"reason=RAW_REASON",
        ),
        _MEDIA_IMPORT_PROJECTION.replace(
            b"code=media_decode_failed",
            b"code=media_decode_failed exception=Raw",
        ),
        _MEDIA_IMPORT_PROJECTION.replace(
            b"late_discarded=false",
            b"late_discarded=maybe",
        ),
        _MEDIA_IMPORT_PROJECTION.replace(b" ordinal=6", b" ordinal=0"),
        _MEDIA_IMPORT_PROJECTION.replace(
            b"code=media_decode_failed",
            b"code=media_decode_failed extra=raw",
        ),
        _MEDIA_IMPORT_PROJECTION.replace(b"\n", b"\r\n"),
    ):
        with pytest.raises(module._BootstrapInvariantError):
            capability._write_debug_projection(forged)


def test_terminal_capability_accepts_filtered_media_drop_projection() -> None:
    module = _entry_module()
    stdout = _TerminalStream()
    stderr = _TerminalStream()
    capability = module._TerminalCapability(stdout, stderr)
    capability._bind_runtime()

    capability._write_debug_projection(_MEDIA_DROP_PROJECTION)

    assert stderr.writes == [_MEDIA_DROP_PROJECTION.decode("ascii")]
    for forged in (
        _MEDIA_DROP_PROJECTION.replace(b"source=media_drop", b"source=media"),
        _MEDIA_DROP_PROJECTION.replace(
            b"category=media_drop_lifecycle",
            b"category=media_drop_other",
        ),
        _MEDIA_DROP_PROJECTION.replace(
            b"origin=timeline_media_drop",
            b"origin=other",
        ),
        _MEDIA_DROP_PROJECTION.replace(
            b"phase=placement lifecycle=blocked",
            b"phase=dispatch lifecycle=blocked",
        ),
        _MEDIA_DROP_PROJECTION.replace(
            b"reason=target_collision",
            b"reason=RAW_REASON",
        ),
        _MEDIA_DROP_PROJECTION.replace(
            b"reason=target_collision",
            b"reason=-",
        ),
        _MEDIA_DROP_PROJECTION.replace(b"late_discarded=false", b"late_discarded=maybe"),
        _MEDIA_DROP_PROJECTION.replace(b" ordinal=6", b" ordinal=0"),
        _MEDIA_DROP_PROJECTION.replace(b"at=50/25", b"at=50"),
        _MEDIA_DROP_PROJECTION.replace(b"at=50/25", b"at=50/0"),
        _MEDIA_DROP_PROJECTION.replace(b"window=1280x720", b"window=1280x"),
        _MEDIA_DROP_PROJECTION.replace(b"scale=200", b"scale=0"),
        _MEDIA_DROP_PROJECTION.replace(b"asset=Asset-owned", b"asset=sp ace"),
        _MEDIA_DROP_PROJECTION.replace(
            b"code=media_drop_placement_blocked",
            b"code=media_drop_placement_blocked extra=raw",
        ),
        _MEDIA_DROP_PROJECTION.replace(
            b"asset=Asset-owned",
            b"extra=raw asset=Asset-owned",
        ),
        _MEDIA_DROP_PROJECTION.replace(b"\n", b"\r\n"),
    ):
        with pytest.raises(module._BootstrapInvariantError):
            capability._write_debug_projection(forged)


def test_terminal_capability_accepts_media_import_debug_body() -> None:
    module = _entry_module()
    stdout = _TerminalStream()
    stderr = _TerminalStream()
    capability = module._TerminalCapability(stdout, stderr)
    capability._bind_runtime()

    capability._write_debug_projection(_MEDIA_IMPORT_DEBUG_PROJECTION)

    assert stderr.writes == [_MEDIA_IMPORT_DEBUG_PROJECTION.decode("ascii")]
    source_line = b"media-import-source file=C:\\Users\\alice\\bad.mp4\n"
    source_moved = _MEDIA_IMPORT_DEBUG_PROJECTION.replace(source_line, b"")
    source_moved = source_moved[:-1] + source_line
    for forged in (
        source_moved,
        _MEDIA_IMPORT_DEBUG_PROJECTION.replace(
            b"media-import-chain index=2",
            b"media-import-chain index=3",
        ),
        _MEDIA_IMPORT_DEBUG_PROJECTION.replace(
            b"relation=root exception=MediaError",
            b"relation=cause exception=MediaError",
        ),
        _MEDIA_IMPORT_DEBUG_PROJECTION.replace(
            b"media-import-frame index=1",
            b"media-import-frame index=2",
        ),
        _MEDIA_IMPORT_DEBUG_PROJECTION.replace(
            b"media-import-source",
            b"media-import-raw",
        ),
        _MEDIA_IMPORT_DEBUG_PROJECTION.replace(
            b"reason=container_open_failed stream=2",
            b"reason=container_open_failed stream=-1",
        ),
    ):
        with pytest.raises(module._BootstrapInvariantError):
            capability._write_debug_projection(forged)


def test_terminal_capability_accepts_only_filtered_workspace_projection() -> None:
    module = _entry_module()
    stdout = _TerminalStream()
    stderr = _TerminalStream()
    capability = module._TerminalCapability(stdout, stderr)
    capability._bind_runtime()

    capability._write_debug_projection(_WORKSPACE_PROJECTION)

    assert stdout.writes == []
    assert stderr.writes == [_WORKSPACE_PROJECTION.decode("ascii")]


@pytest.mark.parametrize(
    "projection",
    (
        _WORKSPACE_OPERATION_PROJECTION,
        _WORKSPACE_PATH_IDENTITY_PROJECTION,
        _WORKSPACE_CAUGHT_PROJECTION,
        _WORKSPACE_SHELL_EFFECT_PROJECTION,
    ),
)
def test_terminal_capability_accepts_g2b_workspace_debug_projections(
    projection: bytes,
) -> None:
    module = _entry_module()
    stdout = _TerminalStream()
    stderr = _TerminalStream()
    capability = module._TerminalCapability(stdout, stderr)
    capability._bind_runtime()

    capability._write_debug_projection(projection)

    assert stdout.writes == []
    assert stderr.writes == [projection.decode("ascii")]


@pytest.mark.parametrize(
    "projection",
    (
        _WORKSPACE_OPERATION_PROJECTION.replace(
            b" command=document.open", b" command=document.open exception=RuntimeError"
        ),
        _WORKSPACE_OPERATION_PROJECTION.replace(
            b"tab=- tab_revision=-", b"tab=tab-owned tab_revision=-"
        ),
        _WORKSPACE_OPERATION_PROJECTION.replace(
            b"reason=-", b"reason=directory_case_rule_unavailable"
        ),
        _WORKSPACE_PATH_IDENTITY_PROJECTION.replace(
            b"reason=directory_case_rule_unavailable", b"reason=WinError5"
        ),
        _WORKSPACE_CAUGHT_PROJECTION.replace(
            b"workspace-chain index=1", b"workspace-chain index=2"
        ),
        _WORKSPACE_CAUGHT_PROJECTION.replace(
            b"effect=- effect_kind=-", b"effect=effect-owned effect_kind=-"
        ),
        _WORKSPACE_SHELL_EFFECT_PROJECTION.replace(
            b"command=export.open_panel", b"command=view.theme_light"
        ),
    ),
)
def test_workspace_g2b_validator_rejects_crossed_or_raw_projection(
    projection: bytes,
) -> None:
    module = _entry_module()

    assert not module._is_workspace_projection(projection)

    capability = module._TerminalCapability(_TerminalStream(), _TerminalStream())
    capability._bind_runtime()
    with pytest.raises(module._BootstrapInvariantError):
        capability._write_debug_projection(projection)


def test_terminal_capability_accepts_strict_preview_admission_debug_projections(
) -> None:
    module = _entry_module()
    stderr = _TerminalStream()
    capability = module._TerminalCapability(_TerminalStream(), stderr)
    capability._bind_runtime()

    capability._write_debug_projection(_PREVIEW_TYPED_PROJECTION)
    capability._write_debug_projection(_PREVIEW_CAUGHT_PROJECTION)

    assert stderr.writes == [
        _PREVIEW_TYPED_PROJECTION.decode("ascii"),
        _PREVIEW_CAUGHT_PROJECTION.decode("ascii"),
    ]


def test_terminal_capability_accepts_strict_preview_playback_debug_projections() -> None:
    module = _entry_module()
    stderr = _TerminalStream()
    capability = module._TerminalCapability(_TerminalStream(), stderr)
    capability._bind_runtime()

    capability._write_debug_projection(_PREVIEW_PLAYBACK_TYPED_PROJECTION)
    capability._write_debug_projection(_PREVIEW_PLAYBACK_CAUGHT_PROJECTION)

    assert stderr.writes == [
        _PREVIEW_PLAYBACK_TYPED_PROJECTION.decode("ascii"),
        _PREVIEW_PLAYBACK_CAUGHT_PROJECTION.decode("ascii"),
    ]


def test_preview_playback_validator_rejects_cross_family_and_structure_injection() -> None:
    module = _entry_module()
    capability = module._TerminalCapability(_TerminalStream(), _TerminalStream())
    capability._bind_runtime()
    invalid_projections = (
        _PREVIEW_PLAYBACK_TYPED_PROJECTION.replace(
            b"kind=media code=media_decode_failed",
            b"kind=core code=media_decode_failed",
        ),
        _PREVIEW_PLAYBACK_TYPED_PROJECTION.replace(
            b"request_identity=audio-4-2-7",
            b"request_identity=audio-4-2-7=inject",
        ),
        _PREVIEW_PLAYBACK_TYPED_PROJECTION.replace(
            b"request_identity=audio-4-2-7\n",
            b"request_identity=audio-4-2-7 batch=-\n",
        ),
        _PREVIEW_PLAYBACK_CAUGHT_PROJECTION.replace(
            b"playback-chain index=1",
            b"preview-chain index=1",
        ),
        _PREVIEW_PLAYBACK_CAUGHT_PROJECTION.replace(
            b"kind=playback code=preview_playback_port_exception",
            b"kind=media code=preview_playback_port_exception",
        ),
        _PREVIEW_PLAYBACK_CAUGHT_PROJECTION.replace(
            b"lifecycle=failed late_discarded=false",
            b"lifecycle=terminal late_discarded=true",
        ).replace(
            b"file=C:\\Program Files\\Movix\\preview source.py",
            b"file=C:\\Program Files\\Movix\\preview=source.py",
        ),
    )
    for projection in invalid_projections:
        assert not module._is_preview_playback_projection(projection)
        with pytest.raises(module._BootstrapInvariantError):
            capability._write_debug_projection(projection)


def test_preview_validator_accepts_terminal_late_and_ascii_space_frame_path() -> None:
    module = _entry_module()
    late_projection = _PREVIEW_CAUGHT_PROJECTION.replace(
        b"lifecycle=failed late_discarded=false",
        b"lifecycle=terminal late_discarded=true",
    ).replace(
        b"file=C:\\Users\\alice\\source.py",
        b"file=C:\\Program Files\\Movix\\preview source.py",
    )

    assert module._is_preview_projection(late_projection)
    assert module._is_debug_projection(late_projection)


def test_preview_validator_covers_registered_typed_codes_and_rejects_terminal_sets() -> None:
    module = _entry_module()
    from movix.media import MediaObservationFailureReason
    from movix.preflight import (
        ProgramPreflightBlockedCode,
        ProgramPreflightInvalidCode,
        ProgramPreflightStaleCode,
    )
    from movix.program import (
        ProgramInvalidCode,
        ProgramUnknownCode,
    )

    typed_rows = (
        (
            b"plan",
            b"blocked",
            tuple(
                code.value.encode("ascii")
                for code in (
                    *ProgramInvalidCode,
                    *ProgramUnknownCode,
                )
            ),
        ),
        (
            b"delivery",
            b"failed",
            tuple(
                code.value.encode("ascii")
                for code in MediaObservationFailureReason
                if code
                not in {
                    MediaObservationFailureReason.CANCELLED,
                    MediaObservationFailureReason.STALE,
                    MediaObservationFailureReason.CLOSED,
                }
            ),
        ),
        (
            b"preflight",
            b"blocked",
            tuple(
                code.value.encode("ascii")
                for code in (*ProgramPreflightBlockedCode, *ProgramPreflightInvalidCode)
            ),
        ),
    )
    for phase, lifecycle, codes in typed_rows:
        for code in codes:
            projection = _PREVIEW_TYPED_PROJECTION.replace(
                b"code=core_graph_invalid phase=plan lifecycle=blocked",
                b"code=" + code + b" phase=" + phase + b" lifecycle=" + lifecycle,
            )
            if phase in {b"delivery", b"preflight"}:
                projection = projection.replace(
                    b"batch=- batch_revision=- subscription=-",
                    b"batch=batch-owned batch_revision=4 subscription=subscription-owned",
                )
            assert module._is_preview_projection(projection), (phase, code)

    for stale_code in ProgramPreflightStaleCode:
        projection = _PREVIEW_TYPED_PROJECTION.replace(
            b"code=core_graph_invalid phase=plan lifecycle=blocked",
            b"code=" + stale_code.value.encode("ascii") + b" phase=preflight lifecycle=blocked",
        ).replace(
            b"batch=- batch_revision=- subscription=-",
            b"batch=batch-owned batch_revision=4 subscription=subscription-owned",
        )
        assert not module._is_preview_projection(projection)

    for terminal_reason in (
        MediaObservationFailureReason.CANCELLED,
        MediaObservationFailureReason.STALE,
        MediaObservationFailureReason.CLOSED,
    ):
        projection = _PREVIEW_TYPED_PROJECTION.replace(
            b"code=core_graph_invalid phase=plan lifecycle=blocked",
            b"code="
            + terminal_reason.value.encode("ascii")
            + b" phase=delivery lifecycle=failed",
        ).replace(
            b"batch=- batch_revision=- subscription=-",
            b"batch=batch-owned batch_revision=4 subscription=subscription-owned",
        )
        assert not module._is_preview_projection(projection)


def test_export_validator_accepts_typed_and_caught_debug_projections() -> None:
    module = _entry_module()
    delivery = _EXPORT_TYPED_PROJECTION.replace(
        b"code=export_frame_rate_unsupported phase=plan lifecycle=blocked",
        b"code=worker_failed phase=delivery lifecycle=failed",
    ).replace(
        b"batch=- batch_revision=- subscription=-",
        b"batch=batch-owned batch_revision=4 subscription=subscription-owned",
    )
    for projection in (_EXPORT_TYPED_PROJECTION, delivery, _EXPORT_CAUGHT_PROJECTION):
        assert module._is_export_projection(projection)
        assert module._is_debug_projection(projection)


def test_export_backend_validator_is_an_independent_strict_debug_family() -> None:
    module = _entry_module()

    for projection in (
        _EXPORT_BACKEND_TYPED_PROJECTION,
        _EXPORT_BACKEND_CAUGHT_PROJECTION,
    ):
        assert module._is_export_backend_projection(projection)
        assert module._is_debug_projection(projection)
        assert not module._is_export_projection(projection)

    for code in module._EXPORT_BACKEND_TYPED_CODES:
        projection = _EXPORT_BACKEND_TYPED_PROJECTION.replace(
            b"code=export_backend_unexpected",
            b"code=" + code,
        )
        assert module._is_export_backend_projection(projection), code

    invalid = (
        _EXPORT_BACKEND_TYPED_PROJECTION.replace(
            b"code=export_backend_unexpected",
            b"code=export_cancelled",
        ),
        _EXPORT_BACKEND_TYPED_PROJECTION.replace(
            b"job=job-owned lease=lease-owned\n",
            b"job=- lease=lease-owned\n",
        ),
        _EXPORT_BACKEND_TYPED_PROJECTION.replace(
            b"late_discarded=false",
            b"late_discarded=true",
        ),
        _EXPORT_BACKEND_CAUGHT_PROJECTION.replace(
            b"export-backend-chain index=1",
            b"export-chain index=1",
        ),
        _EXPORT_BACKEND_TYPED_PROJECTION.replace(
            b"request=request-owned request_revision=1",
            b"request=request-owned request_revision=1 message=RAW",
        ),
    )
    for projection in invalid:
        assert not module._is_export_backend_projection(projection)
        assert not module._is_debug_projection(projection)


def test_qt_theme_validator_is_an_independent_strict_debug_family() -> None:
    module = _entry_module()

    for projection in (_QT_THEME_TYPED_PROJECTION, _QT_THEME_CAUGHT_PROJECTION):
        assert module._is_qt_theme_projection(projection)
        assert module._is_debug_projection(projection)
        assert not module._is_export_projection(projection)
        assert not module._is_export_backend_projection(projection)

    for code, (sink_kind, phase) in module._QT_THEME_ROWS.items():
        sink = b"application" if sink_kind == b"application" else b"private_sink"
        projection = (
            _QT_THEME_TYPED_PROJECTION
            .replace(b"sink=application", b"sink=" + sink)
            .replace(b"code=qt_theme_application_apply_failed", b"code=" + code)
            .replace(b"phase=apply", b"phase=" + phase)
        )
        assert module._is_qt_theme_projection(projection), code

    invalid = (
        _QT_THEME_TYPED_PROJECTION.replace(
            b"category=qt_theme_projection_failure",
            b"category=export_backend_failure",
        ),
        _QT_THEME_TYPED_PROJECTION.replace(b"source=qt", b"source=export"),
        _QT_THEME_TYPED_PROJECTION.replace(
            b"sink=application code=qt_theme_application_apply_failed",
            b"sink=private_sink code=qt_theme_application_apply_failed",
        ),
        _QT_THEME_TYPED_PROJECTION.replace(
            b"phase=apply lifecycle=failed",
            b"phase=capture lifecycle=failed",
        ),
        _QT_THEME_TYPED_PROJECTION.replace(
            b"late_discarded=false",
            b"late_discarded=true",
        ),
        _QT_THEME_TYPED_PROJECTION.replace(
            b"late_discarded=false\n",
            b"late_discarded=false message=RAW\n",
        ),
        _QT_THEME_TYPED_PROJECTION.replace(
            b"sink=application",
            b"sink=application sink=private_sink",
        ),
        _QT_THEME_CAUGHT_PROJECTION.replace(
            b"qt-theme-chain index=1",
            b"export-chain index=1",
        ),
        _QT_THEME_CAUGHT_PROJECTION.replace(
            b"relation=root",
            b"relation=cause",
        ),
        _QT_THEME_CAUGHT_PROJECTION.replace(
            b"qt-theme-frame index=1",
            b"qt-theme-frame index=2",
        ),
        _QT_THEME_CAUGHT_PROJECTION.replace(
            b"qt-theme-frame index=1",
            b"truncated=unknown_reason\nqt-theme-frame index=1",
        ),
        _QT_THEME_CAUGHT_PROJECTION.replace(
            b"exception=RuntimeError\n",
            b"exception=RuntimeError=RAW\n",
            1,
        ),
        _QT_THEME_TYPED_PROJECTION.replace(
            b"code=qt_theme_application_apply_failed",
            b"code=future_theme_code",
        ),
        _QT_THEME_TYPED_PROJECTION.replace(
            b"source=qt",
            b"source=qt\xff",
        ),
    )
    for projection in invalid:
        assert not module._is_qt_theme_projection(projection)
        assert not module._is_debug_projection(projection)


@pytest.mark.parametrize(
    "projection",
    [
        _EXPORT_TYPED_PROJECTION.replace(
            b"category=export_preflight_or_plan_failure",
            b"category=preview_admission_failure",
        ),
        _EXPORT_TYPED_PROJECTION.replace(
            b"code=export_frame_rate_unsupported",
            b"code=future_export_code",
        ),
        _EXPORT_TYPED_PROJECTION.replace(
            b"subscription=- job=-\n",
            b"subscription=- job=- message=RAW\n",
        ),
        _EXPORT_TYPED_PROJECTION.replace(
            b"runtime=runtime-owned",
            b"runtime=runtime-owned\xff",
        ),
        _EXPORT_TYPED_PROJECTION.replace(
            b"phase=plan lifecycle=blocked",
            b"phase=plan lifecycle=failed",
        ),
        _EXPORT_CAUGHT_PROJECTION.replace(
            b"export-chain index=1",
            b"preview-chain index=1",
        ),
        _EXPORT_CAUGHT_PROJECTION.replace(
            b"exception=RuntimeError\n",
            b"exception=RuntimeError=RAW\n",
            1,
        ),
    ],
)
def test_export_validator_rejects_cross_family_raw_non_ascii_and_invalid_bytes(
    projection: bytes,
) -> None:
    module = _entry_module()
    assert not module._is_export_projection(projection)
    assert not module._is_debug_projection(projection)


@pytest.mark.parametrize(
    "projection",
    [
        _PREVIEW_TYPED_PROJECTION.replace(
            b"category=preview_admission_failure",
            b"category=preview_playback_failure",
        ),
        _PREVIEW_TYPED_PROJECTION.replace(
            b"code=core_graph_invalid",
            b"code=future_preview_code",
        ),
        _PREVIEW_TYPED_PROJECTION.replace(
            b"phase=plan lifecycle=blocked",
            b"phase=delivery lifecycle=blocked",
        ),
        _PREVIEW_TYPED_PROJECTION + b"preview-chain index=1 relation=root exception=RuntimeError\n",
        _PREVIEW_CAUGHT_PROJECTION.replace(
            b"preview-chain index=1 relation=root exception=RuntimeError\n",
            b"raw message=provider failure\n",
        ),
        _PREVIEW_CAUGHT_PROJECTION.replace(
            b"late_discarded=false",
            b"late_discarded=true",
        ),
    ],
)
def test_preview_validator_rejects_future_raw_or_invalid_projection(
    projection: bytes,
) -> None:
    module = _entry_module()
    assert not module._is_preview_projection(projection)
    assert not module._is_debug_projection(projection)


def test_workspace_validator_accepts_runtime_filtered_projection() -> None:
    entry_module = _entry_module()
    runtime_module = importlib.import_module("movix.app._local_diagnostics")
    try:
        raise RuntimeError("RAW_MESSAGE token=TOKEN_LEAK")
    except RuntimeError as error:
        record_input = runtime_module._validate_workspace_projection_degraded_input(
            source="workspace",
            category="workspace_projection_degraded",
            code="program_settings_projection_refresh_failed",
            phase="program_settings_projection_refresh",
            lifecycle="committed",
            origin="workspace_command_router",
            operation_id="operation-owned",
            workspace_id="workspace-owned",
            workspace_revision=7,
            command="edit.apply_program_settings",
            tab_id="tab-owned",
            session_id="session-owned",
            runtime_id="runtime-owned",
            runtime_generation=2,
            project_id="project-owned",
            project_revision=8,
            command_revision=11,
            exception=error,
        )
    assert record_input is not None
    observation = runtime_module._canonical_workspace_observation(
        run_id="0123456789abcdef0123456789abcdef",
        ordinal=4,
        timestamp="2026-08-17T00:00:00.000+00:00",
        record_input=record_input,
    )
    projection = runtime_module._project_canonical_observation(observation).debug

    assert entry_module._is_workspace_projection(projection)
    text = projection.decode("ascii")
    assert "workspace-chain index=1 relation=root exception=RuntimeError" in text
    assert "RAW_MESSAGE" not in text
    assert "TOKEN_LEAK" not in text


@pytest.mark.parametrize(
    "category",
    (
        b"workspace_operation_failure",
        b"workspace_caught_exception",
        b"preview_admission_failure",
        b"preview_playback_failure",
        b"export_preflight_or_plan_failure",
        b"export_backend_failure",
        b"qt_theme_projection_failure",
    ),
)
def test_workspace_projection_rejects_every_future_category(category: bytes) -> None:
    module = _entry_module()
    projection = _WORKSPACE_PROJECTION.replace(
        b"category=workspace_projection_degraded",
        b"category=" + category,
    )

    assert not module._is_workspace_projection(projection)


@pytest.mark.parametrize(
    "projection",
    (
        _WORKSPACE_PROJECTION.replace(
            b" exception=RuntimeError\n",
            b" message=RAW_MESSAGE exception=RuntimeError\n",
        ),
        _WORKSPACE_PROJECTION.replace(
            b" code=program_settings_projection_refresh_failed",
            b" unknown=forged code=program_settings_projection_refresh_failed",
        ),
        _WORKSPACE_PROJECTION.replace(
            b" code=program_settings_projection_refresh_failed",
            b"",
        ),
        _WORKSPACE_PROJECTION.replace(
            b" code=program_settings_projection_refresh_failed",
            b" code=program_settings_projection_refresh_failed"
            b" code=program_settings_projection_refresh_failed",
        ),
        _WORKSPACE_PROJECTION.replace(b"RuntimeError", b"Runtime\xffError", 1),
        _WORKSPACE_PROJECTION.replace(b"operation-owned", b"operation\towned"),
        _WORKSPACE_PROJECTION.replace(b"\n", b"\r\n", 1),
        _WORKSPACE_PROJECTION[:-1],
        _WORKSPACE_PROJECTION.replace(
            b"workspace-chain",
            b"\nworkspace-chain",
            1,
        ),
        _WORKSPACE_PROJECTION.replace(b"ordinal=4", b"ordinal=0"),
        _WORKSPACE_PROJECTION.replace(b"index=1 relation=root", b"index=2 relation=root"),
        _WORKSPACE_PROJECTION.replace(b"relation=root", b"relation=cause"),
        _WORKSPACE_PROJECTION.replace(
            b"command_revision=11 exception=RuntimeError",
            b"command_revision=11 exception=LookupError",
        ),
        _WORKSPACE_PROJECTION.replace(
            b"workspace-frame index=1",
            b"workspace-frame index=2",
        ),
        _WORKSPACE_PROJECTION.replace(b" function=callback", b" function="),
        _WORKSPACE_PROJECTION.replace(
            b"workspace-frame index=1",
            b"truncated=traceback_frames\nworkspace-frame index=1",
        ),
        _WORKSPACE_PROJECTION[:-1] + b"\ntruncated=unknown_reason\n",
        _WORKSPACE_PROJECTION[:-1]
        + b"\ntruncated=traceback_frames\ntruncated=traceback_frames\n",
        _WORKSPACE_PROJECTION[:-1] + (b"x" * 8192) + b"\n",
        _WORKSPACE_PROJECTION + (b"extra\n" * 40),
    ),
)
def test_workspace_projection_rejects_malformed_or_raw_bytes(projection: bytes) -> None:
    module = _entry_module()
    capability = module._TerminalCapability(_TerminalStream(), _TerminalStream())
    capability._bind_runtime()

    assert not module._is_workspace_projection(projection)
    with pytest.raises(module._BootstrapInvariantError):
        capability._write_debug_projection(projection)


def test_workspace_projection_rejects_chain_and_frame_overflow() -> None:
    module = _entry_module()
    header, _chain, frame, _empty = _WORKSPACE_PROJECTION.split(b"\n")
    chains = [
        b"workspace-chain index=1 relation=root exception=RuntimeError",
        *(
            b"workspace-chain index="
            + str(index).encode("ascii")
            + b" relation=cause exception=RuntimeError"
            for index in range(2, 14)
        ),
    ]
    chain_overflow = b"\n".join((header, *chains, frame, b""))
    frames = [
        b"workspace-frame index="
        + str(index).encode("ascii")
        + b" file=C:\\Users\\alice\\source.py function=callback line=12"
        for index in range(1, 14)
    ]
    frame_overflow = b"\n".join((header, chains[0], *frames, b""))

    assert not module._is_workspace_projection(chain_overflow)
    assert not module._is_workspace_projection(frame_overflow)


def test_installed_command_is_one_console_script_over_the_qt_free_bootstrap() -> None:
    module = _entry_module()
    project_root = Path(__file__).resolve().parents[1]
    with (project_root / "pyproject.toml").open("rb") as project_file:
        project = tomllib.load(project_file)
    source = Path(module.__file__).read_text(encoding="utf-8")

    assert project["project"]["scripts"] == {
        "movix": "movix.application_entry:main"
    }
    assert "gui-scripts" not in project["project"]
    assert source.count('import_module("movix.ui.qt.application")') == 1
    assert source.count('import_module("movix.cli.main")') == 1
    # The console script inherits the launching terminal, so the bootstrap owns
    # no console API at all: it never attaches, creates or hides a console.
    for forbidden in (
        "ctypes",
        "AttachConsole",
        "FreeConsole",
        "AllocConsole",
        "GetStdHandle",
        "SetStdHandle",
        "GetConsoleWindow",
        "Dwm",
        "winreg",
        "fallback",
    ):
        assert forbidden not in source


def test_headless_invocation_keeps_stdout_machine_readable(tmp_path) -> None:
    project_root = _project_root()
    sys.path.insert(0, str(project_root))
    try:
        from tests.cli import support
    finally:
        sys.path.remove(str(project_root))
    project = support.build_two_clip_project(tmp_path)
    completed = subprocess.run(
        [
            sys.executable,
            "-c",
            "from movix.application_entry import main; raise SystemExit(main())",
            "--json",
            "inspect",
            str(project),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        cwd=str(project_root),
        timeout=600,
    )

    assert completed.returncode == 0, completed.stderr
    payload = json.loads(completed.stdout)
    assert payload["ok"] is True
    assert payload["command"] == "inspect"
    assert payload["result"]["project"]["edit_rate"] == {
        "numerator": 25,
        "denominator": 1,
    }


def _timeline_renderer_projection(**overrides: bytes) -> bytes:
    fields = {
        b"run": b"0123456789abcdef0123456789abcdef",
        b"ordinal": b"7",
        b"time": b"2026-08-30T00:00:00.000+00:00",
        b"source": b"qt",
        b"category": b"timeline_renderer_runtime_observation",
        b"origin": b"timeline_quick_adapter",
        b"embedding": b"qquickview_window_container",
        b"backend": b"vulkan",
        b"device_state": b"present",
        b"generation": b"3",
        b"lifecycle": b"after_synchronizing",
        b"failure_code": b"-",
    }
    fields.update(
        {key.encode("ascii"): value for key, value in overrides.items()}
    )
    return (
        b"timeline-renderer "
        + b" ".join(key + b"=" + value for key, value in fields.items())
        + b"\n"
    )


def test_timeline_renderer_debug_projection_uses_fixed_ascii_grammar() -> None:
    module = _entry_module()
    projection = _timeline_renderer_projection()

    assert module._is_timeline_renderer_projection(projection)
    assert module._is_debug_projection(projection)
    for backend in (
        b"opengl",
        b"openvg",
        b"direct3d11",
        b"direct3d12",
        b"vulkan",
        b"metal",
        b"software",
        b"null",
        b"unavailable",
    ):
        assert module._is_timeline_renderer_projection(
            _timeline_renderer_projection(backend=backend)
        )
    for device_state in (b"present", b"null", b"unavailable"):
        assert module._is_timeline_renderer_projection(
            _timeline_renderer_projection(device_state=device_state)
        )
    for lifecycle in (
        b"initialization",
        b"scenegraph",
        b"after_synchronizing",
        b"after_frame_end",
        b"release",
    ):
        assert module._is_timeline_renderer_projection(
            _timeline_renderer_projection(lifecycle=lifecycle)
        )
    for failure_code in (
        b"qml_load",
        b"rhi",
        b"scenegraph",
        b"frame_lifecycle",
        b"projection_apply",
    ):
        assert module._is_timeline_renderer_projection(
            _timeline_renderer_projection(
                lifecycle=b"typed_failure",
                failure_code=failure_code,
            )
        )


@pytest.mark.parametrize(
    "projection",
    (
        _timeline_renderer_projection(backend=b"unknown"),
        _timeline_renderer_projection(device_state=b"false"),
        _timeline_renderer_projection(
            lifecycle=b"typed_failure",
            failure_code=b"-",
        ),
        _timeline_renderer_projection(
            lifecycle=b"after_frame_end",
            failure_code=b"rhi",
        ),
        _timeline_renderer_projection()[:-1] + b"\r\n",
        _timeline_renderer_projection() + b"raw=extra\n",
        _timeline_renderer_projection().replace(
            b"backend=vulkan",
            b"backend=vulkan exception=RuntimeError",
        ),
        _timeline_renderer_projection().replace(
            b"device_state=present",
            b"device_state=present vendor=NVIDIA",
        ),
    ),
)
def test_timeline_renderer_debug_projection_rejects_open_or_unbounded_fields(
    projection: bytes,
) -> None:
    module = _entry_module()

    assert not module._is_timeline_renderer_projection(projection)
    assert not module._is_debug_projection(projection)
