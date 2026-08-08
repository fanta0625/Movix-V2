"""Private Win32 adapter for native maximize and restore commands."""

from __future__ import annotations

from collections.abc import Callable
import ctypes
from ctypes import wintypes
import sys
from typing import Any


_SW_MAXIMIZE = 3
_SW_RESTORE = 9


def _load_user32() -> Any:
    win_dll = getattr(ctypes, "WinDLL")
    return win_dll("user32", use_last_error=True)


class _WindowsShowStateAdapter:
    """Dispatch native show-state commands without owning window state."""

    def __init__(
        self,
        *,
        platform: str | None = None,
        library_loader: Callable[[], Any] = _load_user32,
    ) -> None:
        self._platform = sys.platform if platform is None else platform
        self._library_loader = library_loader
        self._load_attempted = False
        self._library: Any | None = None
        self._is_window: Any | None = None
        self._show_window: Any | None = None

    def maximize(self, hwnd: int) -> bool:
        return self._dispatch(hwnd, _SW_MAXIMIZE)

    def restore(self, hwnd: int) -> bool:
        return self._dispatch(hwnd, _SW_RESTORE)

    def _dispatch(self, hwnd: int, command: int) -> bool:
        try:
            native_hwnd = int(hwnd)
            if self._platform != "win32" or native_hwnd <= 0:
                return False
            callbacks = self._resolve_callbacks()
            if callbacks is None:
                return False
            is_window, show_window = callbacks
            if not bool(is_window(native_hwnd)):
                return False
            # ShowWindow reports prior visibility, not dispatch success.
            show_window(native_hwnd, command)
            return True
        except Exception:
            return False

    def _resolve_callbacks(self) -> tuple[Any, Any] | None:
        if self._load_attempted:
            if self._is_window is None or self._show_window is None:
                return None
            return self._is_window, self._show_window
        self._load_attempted = True
        self._library = self._library_loader()
        is_window = self._library.IsWindow
        is_window.argtypes = (wintypes.HWND,)
        is_window.restype = wintypes.BOOL
        show_window = self._library.ShowWindow
        show_window.argtypes = (wintypes.HWND, ctypes.c_int)
        show_window.restype = wintypes.BOOL
        self._is_window = is_window
        self._show_window = show_window
        return is_window, show_window
