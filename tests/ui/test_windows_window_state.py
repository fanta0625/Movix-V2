from __future__ import annotations

import ctypes
from ctypes import wintypes
from types import SimpleNamespace

import pytest

from movix.ui.qt._windows_window_state import (
    _SW_MAXIMIZE,
    _SW_RESTORE,
    _WindowsShowStateAdapter,
)


class _FakeCallback:
    def __init__(self, callback) -> None:
        self._callback = callback
        self.argtypes = None
        self.restype = None

    def __call__(self, *args):
        return self._callback(*args)


class _NativeState:
    def __init__(self, *, valid: bool = True, show_result: int = 1) -> None:
        self.valid = valid
        self.show_result = show_result
        self.is_window_calls: list[int] = []
        self.show_calls: list[tuple[int, int]] = []
        self.is_window = _FakeCallback(self._is_window)
        self.show_window = _FakeCallback(self._show_window)

    def _is_window(self, hwnd: int) -> int:
        self.is_window_calls.append(int(hwnd))
        return int(self.valid)

    def _show_window(self, hwnd: int, command: int) -> int:
        self.show_calls.append((int(hwnd), int(command)))
        return self.show_result

    def library(self):
        return SimpleNamespace(
            IsWindow=self.is_window,
            ShowWindow=self.show_window,
        )


def _adapter(state: _NativeState) -> _WindowsShowStateAdapter:
    return _WindowsShowStateAdapter(
        platform="win32",
        library_loader=state.library,
    )


def test_maximize_and_restore_dispatch_only_the_approved_commands() -> None:
    state = _NativeState()
    adapter = _adapter(state)

    assert adapter.maximize(101) is True
    assert adapter.restore(101) is True
    assert state.show_calls == [(101, 3), (101, 9)]
    assert _SW_MAXIMIZE == 3
    assert _SW_RESTORE == 9
    assert state.is_window.argtypes == (wintypes.HWND,)
    assert state.is_window.restype is wintypes.BOOL
    assert state.show_window.argtypes == (wintypes.HWND, ctypes.c_int)
    assert state.show_window.restype is wintypes.BOOL


def test_zero_show_window_return_still_means_dispatched() -> None:
    state = _NativeState(show_result=0)

    assert _adapter(state).maximize(101) is True
    assert state.show_calls == [(101, _SW_MAXIMIZE)]


def test_each_independent_intent_dispatches_exactly_once() -> None:
    state = _NativeState()
    adapter = _adapter(state)

    assert adapter.maximize(101) is True
    assert adapter.maximize(101) is True
    assert adapter.restore(101) is True
    assert state.show_calls == [
        (101, _SW_MAXIMIZE),
        (101, _SW_MAXIMIZE),
        (101, _SW_RESTORE),
    ]


@pytest.mark.parametrize("hwnd", [0, -1])
def test_invalid_numeric_hwnd_and_non_windows_do_not_load_user32(hwnd: int) -> None:
    loads: list[bool] = []
    invalid = _WindowsShowStateAdapter(
        platform="win32",
        library_loader=lambda: loads.append(True),
    )
    assert invalid.maximize(hwnd) is False

    non_windows = _WindowsShowStateAdapter(
        platform="linux",
        library_loader=lambda: loads.append(True),
    )
    assert non_windows.restore(101) is False
    assert loads == []


def test_non_window_handle_does_not_dispatch() -> None:
    state = _NativeState(valid=False)

    assert _adapter(state).maximize(101) is False
    assert state.is_window_calls == [101]
    assert state.show_calls == []


@pytest.mark.parametrize("failure", [OSError("missing"), RuntimeError("load")])
def test_loader_failure_is_a_safe_noop(failure: Exception) -> None:
    adapter = _WindowsShowStateAdapter(
        platform="win32",
        library_loader=lambda: (_ for _ in ()).throw(failure),
    )

    assert adapter.maximize(101) is False
    assert adapter.restore(101) is False


def test_missing_or_raising_callbacks_are_safe_noops() -> None:
    missing = _WindowsShowStateAdapter(
        platform="win32",
        library_loader=lambda: SimpleNamespace(IsWindow=_FakeCallback(lambda _hwnd: 1)),
    )
    assert missing.maximize(101) is False

    state = _NativeState()
    state.show_window._callback = lambda _hwnd, _command: (_ for _ in ()).throw(
        RuntimeError("dispatch failed")
    )
    assert _adapter(state).restore(101) is False

    invalid_state = _NativeState()
    invalid_state.is_window._callback = lambda _hwnd: (_ for _ in ()).throw(
        RuntimeError("validation failed")
    )
    assert _adapter(invalid_state).maximize(101) is False
