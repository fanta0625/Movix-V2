from __future__ import annotations

import ctypes
from types import SimpleNamespace

import pytest

from movix.ui.qt._windows_window_style import (
    _FRAME_REFRESH_FLAGS,
    _GWL_STYLE,
    _WS_THICKFRAME,
    _WindowsResizableStyleAdapter,
)


_WS_POPUP = 0x80000000
_WS_SYSMENU = 0x00080000
_WS_MAXIMIZEBOX = 0x00010000
_WS_MINIMIZEBOX = 0x00020000


class _NativeState:
    def __init__(self, style: int) -> None:
        self.style = style
        self.last_error = 0
        self.get_calls: list[tuple[int, int]] = []
        self.set_calls: list[tuple[int, int, int]] = []
        self.frame_calls: list[tuple[int, int, int, int, int, int, int]] = []
        self.fail_set_calls: set[int] = set()
        self.frame_results: list[object] = []

        self.get_style = _FakeCallback(self._get_style)
        self.set_style = _FakeCallback(self._set_style)
        self.set_window_pos = _FakeCallback(self._set_window_pos)

    def _get_style(self, hwnd: int, index: int) -> int:
        self.get_calls.append((int(hwnd), int(index)))
        return self.style

    def _set_style(self, hwnd: int, index: int, style: int) -> int:
        call_number = len(self.set_calls) + 1
        native_style = int(style) & 0xFFFFFFFF
        self.set_calls.append((int(hwnd), int(index), native_style))
        if call_number in self.fail_set_calls:
            self.last_error = 5
            return 0
        previous = self.style
        self.style = native_style
        return previous

    def _set_window_pos(self, *args: int) -> int:
        native_args = tuple(int(value) for value in args)
        self.frame_calls.append(native_args)
        if not self.frame_results:
            return 1
        result = self.frame_results.pop(0)
        if isinstance(result, BaseException):
            raise result
        return int(result)

    def library(self):
        callbacks = {
            "SetWindowPos": self.set_window_pos,
        }
        if ctypes.sizeof(ctypes.c_void_p) > ctypes.sizeof(ctypes.c_long):
            callbacks["GetWindowLongPtrW"] = self.get_style
            callbacks["SetWindowLongPtrW"] = self.set_style
        else:
            callbacks["GetWindowLongW"] = self.get_style
            callbacks["SetWindowLongW"] = self.set_style
        return SimpleNamespace(**callbacks)


class _FakeCallback:
    def __init__(self, callback) -> None:
        self._callback = callback
        self.argtypes = None
        self.restype = None

    def __call__(self, *args):
        return self._callback(*args)


def _adapter(
    state: _NativeState,
    *,
    platform: str = "win32",
) -> _WindowsResizableStyleAdapter:
    return _WindowsResizableStyleAdapter(
        platform=platform,
        library_loader=state.library,
        last_error_getter=lambda: state.last_error,
        last_error_setter=lambda value: setattr(state, "last_error", value),
    )


def test_missing_resize_style_is_only_orred_into_the_existing_style() -> None:
    original = _WS_POPUP | _WS_SYSMENU | _WS_MAXIMIZEBOX | _WS_MINIMIZEBOX | 0x20
    state = _NativeState(original)

    assert _adapter(state).apply(101) is True
    assert state.get_calls == [(101, _GWL_STYLE)]
    assert state.set_calls == [(101, _GWL_STYLE, original | _WS_THICKFRAME)]
    assert state.style == original | _WS_THICKFRAME
    assert state.style & original == original
    assert state.frame_calls == [(101, 0, 0, 0, 0, 0, _FRAME_REFRESH_FLAGS)]


def test_existing_resize_style_does_not_write_or_refresh_frame() -> None:
    original = _WS_POPUP | _WS_SYSMENU | _WS_THICKFRAME
    state = _NativeState(original)

    assert _adapter(state).apply(101) is False
    assert state.set_calls == []
    assert state.frame_calls == []


def test_zero_previous_style_with_zero_last_error_is_a_success() -> None:
    state = _NativeState(0)

    assert _adapter(state).apply(101) is True
    assert state.style == _WS_THICKFRAME


def test_read_zero_with_nonzero_last_error_is_a_safe_noop() -> None:
    state = _NativeState(0)

    def fail_read(hwnd: int, index: int) -> int:
        state.get_calls.append((int(hwnd), int(index)))
        state.last_error = 5
        return 0

    state.get_style._callback = fail_read

    assert _adapter(state).apply(101) is False
    assert state.set_calls == []


def test_style_write_failure_attempts_original_style_restore() -> None:
    original = _WS_POPUP | _WS_SYSMENU
    state = _NativeState(original)
    state.fail_set_calls.add(1)

    assert _adapter(state).apply(101) is False
    assert state.set_calls == [
        (101, _GWL_STYLE, original | _WS_THICKFRAME),
        (101, _GWL_STYLE, original),
    ]
    assert state.style == original
    assert state.frame_calls == [(101, 0, 0, 0, 0, 0, _FRAME_REFRESH_FLAGS)]


def test_style_write_exception_attempts_original_style_restore() -> None:
    original = _WS_POPUP | _WS_SYSMENU
    state = _NativeState(original)
    successful_set = state.set_style._callback
    calls = 0

    def raise_once(hwnd: int, index: int, style: int) -> int:
        nonlocal calls
        calls += 1
        if calls == 1:
            native_style = int(style) & 0xFFFFFFFF
            state.set_calls.append((int(hwnd), int(index), native_style))
            raise RuntimeError("write failed")
        return successful_set(hwnd, index, style)

    state.set_style._callback = raise_once

    assert _adapter(state).apply(101) is False
    assert state.set_calls == [
        (101, _GWL_STYLE, original | _WS_THICKFRAME),
        (101, _GWL_STYLE, original),
    ]
    assert state.style == original


@pytest.mark.parametrize("failure", [0, RuntimeError("refresh failed")])
def test_frame_refresh_failure_restores_original_style(failure: object) -> None:
    original = _WS_POPUP | _WS_SYSMENU
    state = _NativeState(original)
    state.frame_results = [failure, 1]

    assert _adapter(state).apply(101) is False
    assert state.set_calls == [
        (101, _GWL_STYLE, original | _WS_THICKFRAME),
        (101, _GWL_STYLE, original),
    ]
    assert state.style == original
    assert len(state.frame_calls) == 2


def test_same_hwnd_is_once_and_a_new_hwnd_is_reapplied() -> None:
    original = _WS_POPUP | _WS_SYSMENU
    state = _NativeState(original)
    adapter = _adapter(state)

    assert adapter.apply(101) is True
    state.style = original
    assert adapter.apply(101) is False
    assert adapter.apply(202) is True
    assert [call[0] for call in state.set_calls] == [101, 202]


def test_non_windows_and_loader_failures_are_safe_noops() -> None:
    state = _NativeState(_WS_POPUP)
    loads: list[bool] = []
    adapter = _WindowsResizableStyleAdapter(
        platform="linux",
        library_loader=lambda: loads.append(True),
    )
    assert adapter.apply(101) is False
    assert loads == []

    failing = _WindowsResizableStyleAdapter(
        platform="win32",
        library_loader=lambda: (_ for _ in ()).throw(OSError("missing")),
        last_error_getter=lambda: 0,
        last_error_setter=lambda _value: None,
    )
    assert failing.apply(101) is False
    assert failing.apply(101) is False
