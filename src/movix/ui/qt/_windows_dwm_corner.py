"""Private Windows DWM round-corner capability adapter."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import sys
from collections.abc import Callable
from typing import Any


_DWMWA_WINDOW_CORNER_PREFERENCE = 33
_DWMWCP_DONOTROUND = 1
_DWMWCP_ROUND = 2
_MINIMUM_WINDOWS_BUILD = 22_000


def _windows_build() -> int:
    return int(sys.getwindowsversion().build)


def _load_dwmapi() -> Any:
    win_dll = getattr(ctypes, "WinDLL")
    return win_dll("dwmapi", use_last_error=True)


class _WindowsDwmRoundCornerAdapter:
    """Project the approved DWM corner preferences onto a native HWND."""

    def __init__(
        self,
        *,
        platform: str | None = None,
        build_getter: Callable[[], int] = _windows_build,
        library_loader: Callable[[], Any] = _load_dwmapi,
    ) -> None:
        self._platform = sys.platform if platform is None else platform
        self._build_getter = build_getter
        self._library_loader = library_loader
        self._last_attempted_key: tuple[int, int] | None = None
        self._load_attempted = False
        self._library: Any | None = None
        self._set_window_attribute: Any | None = None

    def apply(self, hwnd: int, preference: int = _DWMWCP_ROUND) -> bool:
        """Best-effort application; native failures never escape to Qt."""
        try:
            native_hwnd = int(hwnd)
            native_preference = int(preference)
            if native_preference not in {_DWMWCP_DONOTROUND, _DWMWCP_ROUND}:
                return False
            key = (native_hwnd, native_preference)
            if native_hwnd <= 0 or key == self._last_attempted_key:
                return False
            self._last_attempted_key = key
            if (
                self._platform != "win32"
                or int(self._build_getter()) < _MINIMUM_WINDOWS_BUILD
            ):
                return False
            callback = self._resolve_callback()
            if callback is None:
                return False
            preference_value = ctypes.c_int(native_preference)
            hresult = callback(
                native_hwnd,
                _DWMWA_WINDOW_CORNER_PREFERENCE,
                ctypes.byref(preference_value),
                ctypes.sizeof(preference_value),
            )
            return int(hresult) >= 0
        except Exception:
            return False

    def _resolve_callback(self) -> Any | None:
        if self._load_attempted:
            return self._set_window_attribute
        self._load_attempted = True
        self._library = self._library_loader()
        callback = self._library.DwmSetWindowAttribute
        callback.argtypes = (
            wintypes.HWND,
            wintypes.DWORD,
            ctypes.c_void_p,
            wintypes.DWORD,
        )
        callback.restype = ctypes.c_long
        self._set_window_attribute = callback
        return callback
