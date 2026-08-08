from __future__ import annotations

import ctypes
from ctypes import wintypes
from types import SimpleNamespace

import pytest

from movix.ui.qt._windows_dwm_corner import (
    _DWMWCP_DONOTROUND,
    _DWMWCP_ROUND,
    _WindowsDwmRoundCornerAdapter,
)


class _FakeDwmSetWindowAttribute:
    def __init__(self, result: int = 0) -> None:
        self.result = result
        self.calls: list[tuple[int, int, int, int]] = []
        self.argtypes = None
        self.restype = None

    def __call__(self, hwnd, attribute, value, size) -> int:
        preference = ctypes.cast(value, ctypes.POINTER(ctypes.c_int)).contents.value
        self.calls.append((int(hwnd), int(attribute), preference, int(size)))
        return self.result


def _adapter(
    callback: _FakeDwmSetWindowAttribute,
    *,
    platform: str = "win32",
    build: int = 26_200,
) -> _WindowsDwmRoundCornerAdapter:
    return _WindowsDwmRoundCornerAdapter(
        platform=platform,
        build_getter=lambda: build,
        library_loader=lambda: SimpleNamespace(DwmSetWindowAttribute=callback),
    )


def test_supported_windows_uses_only_approved_round_corner_parameters() -> None:
    callback = _FakeDwmSetWindowAttribute()
    adapter = _adapter(callback)

    assert adapter.apply(101) is True
    assert callback.calls == [(101, 33, 2, ctypes.sizeof(ctypes.c_int))]
    assert callback.argtypes == (
        wintypes.HWND,
        wintypes.DWORD,
        ctypes.c_void_p,
        wintypes.DWORD,
    )
    assert callback.restype is ctypes.c_long


@pytest.mark.parametrize(
    ("platform", "build"),
    (("linux", 26_200), ("darwin", 26_200), ("win32", 21_999)),
)
def test_unsupported_platform_or_build_does_not_load_dwmapi(
    platform: str,
    build: int,
) -> None:
    loads: list[bool] = []
    adapter = _WindowsDwmRoundCornerAdapter(
        platform=platform,
        build_getter=lambda: build,
        library_loader=lambda: loads.append(True),
    )

    assert adapter.apply(101) is False
    assert loads == []


@pytest.mark.parametrize("failure", [OSError("missing"), RuntimeError("load")])
def test_dwmapi_loading_failure_is_a_safe_noop(failure: Exception) -> None:
    def fail_load():
        raise failure

    adapter = _WindowsDwmRoundCornerAdapter(
        platform="win32",
        build_getter=lambda: 26_200,
        library_loader=fail_load,
    )

    assert adapter.apply(101) is False
    assert adapter.apply(101) is False


def test_missing_dwm_callback_is_a_safe_noop() -> None:
    adapter = _WindowsDwmRoundCornerAdapter(
        platform="win32",
        build_getter=lambda: 26_200,
        library_loader=lambda: SimpleNamespace(),
    )

    assert adapter.apply(101) is False


def test_windows_build_lookup_failure_is_a_safe_noop() -> None:
    def fail_build() -> int:
        raise OSError("version unavailable")

    loads: list[bool] = []
    adapter = _WindowsDwmRoundCornerAdapter(
        platform="win32",
        build_getter=fail_build,
        library_loader=lambda: loads.append(True),
    )

    assert adapter.apply(101) is False
    assert loads == []


def test_hresult_failure_does_not_escape_or_retry_same_hwnd() -> None:
    callback = _FakeDwmSetWindowAttribute(result=-1)
    adapter = _adapter(callback)

    assert adapter.apply(101) is False
    assert adapter.apply(101) is False
    assert callback.calls == [(101, 33, 2, ctypes.sizeof(ctypes.c_int))]


def test_callback_exception_does_not_escape_and_new_hwnd_can_apply() -> None:
    calls: list[int] = []

    class _RaisingCallback(_FakeDwmSetWindowAttribute):
        def __call__(self, hwnd, attribute, value, size) -> int:
            calls.append(int(hwnd))
            if int(hwnd) == 101:
                raise RuntimeError("callback failure")
            return super().__call__(hwnd, attribute, value, size)

    callback = _RaisingCallback()
    adapter = _adapter(callback)

    assert adapter.apply(101) is False
    assert adapter.apply(101) is False
    assert adapter.apply(202) is True
    assert calls == [101, 202]
    assert callback.calls == [(202, 33, 2, ctypes.sizeof(ctypes.c_int))]


def test_same_hwnd_is_exactly_once_and_new_hwnd_is_applied_once() -> None:
    callback = _FakeDwmSetWindowAttribute()
    adapter = _adapter(callback)

    assert adapter.apply(101) is True
    assert adapter.apply(101) is False
    assert adapter.apply(202) is True
    assert adapter.apply(202) is False
    assert callback.calls == [
        (101, 33, 2, ctypes.sizeof(ctypes.c_int)),
        (202, 33, 2, ctypes.sizeof(ctypes.c_int)),
    ]


def test_corner_preference_tracks_maximize_and_restore_for_same_hwnd() -> None:
    callback = _FakeDwmSetWindowAttribute()
    adapter = _adapter(callback)

    assert adapter.apply(101, _DWMWCP_ROUND) is True
    assert adapter.apply(101, _DWMWCP_DONOTROUND) is True
    assert adapter.apply(101, _DWMWCP_DONOTROUND) is False
    assert adapter.apply(101, _DWMWCP_ROUND) is True
    assert [call[2] for call in callback.calls] == [2, 1, 2]


def test_only_round_and_do_not_round_preferences_are_accepted() -> None:
    callback = _FakeDwmSetWindowAttribute()
    adapter = _adapter(callback)

    assert adapter.apply(101, 0) is False
    assert adapter.apply(101, 3) is False
    assert callback.calls == []


def test_reused_numeric_handle_after_rebuild_is_treated_as_new() -> None:
    callback = _FakeDwmSetWindowAttribute()
    adapter = _adapter(callback)

    assert adapter.apply(101) is True
    assert adapter.apply(202) is True
    assert adapter.apply(101) is True
    assert [call[0] for call in callback.calls] == [101, 202, 101]
