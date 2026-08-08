"""Private Win32 adapter for the native resizable window style."""

from __future__ import annotations

from collections.abc import Callable
import ctypes
from ctypes import wintypes
import sys
from typing import Any


_GWL_STYLE = -16
_WS_THICKFRAME = 0x00040000

_SWP_NOSIZE = 0x0001
_SWP_NOMOVE = 0x0002
_SWP_NOZORDER = 0x0004
_SWP_NOACTIVATE = 0x0010
_SWP_FRAMECHANGED = 0x0020
_FRAME_REFRESH_FLAGS = (
    _SWP_NOMOVE
    | _SWP_NOSIZE
    | _SWP_NOZORDER
    | _SWP_NOACTIVATE
    | _SWP_FRAMECHANGED
)


def _load_user32() -> Any:
    win_dll = getattr(ctypes, "WinDLL")
    return win_dll("user32", use_last_error=True)


def _get_last_error() -> int:
    return int(getattr(ctypes, "get_last_error")())


def _set_last_error(value: int) -> None:
    getattr(ctypes, "set_last_error")(value)


class _WindowsResizableStyleAdapter:
    """Best-effort addition of ``WS_THICKFRAME`` to each native HWND."""

    def __init__(
        self,
        *,
        platform: str | None = None,
        library_loader: Callable[[], Any] = _load_user32,
        last_error_getter: Callable[[], int] = _get_last_error,
        last_error_setter: Callable[[int], None] = _set_last_error,
    ) -> None:
        self._platform = sys.platform if platform is None else platform
        self._library_loader = library_loader
        self._last_error_getter = last_error_getter
        self._last_error_setter = last_error_setter
        self._last_attempted_hwnd: int | None = None
        self._load_attempted = False
        self._library: Any | None = None
        self._get_window_style: Any | None = None
        self._set_window_style: Any | None = None
        self._set_window_pos: Any | None = None

    def apply(self, hwnd: int) -> bool:
        """Add the resize style once per current HWND; failures are safe no-ops."""
        try:
            native_hwnd = int(hwnd)
            if native_hwnd <= 0 or native_hwnd == self._last_attempted_hwnd:
                return False
            self._last_attempted_hwnd = native_hwnd
            if self._platform != "win32":
                return False
            callbacks = self._resolve_callbacks()
            if callbacks is None:
                return False
            get_style, set_style, set_window_pos = callbacks
            original_style = self._read_style(get_style, native_hwnd)
            if original_style is None:
                return False
            if original_style & _WS_THICKFRAME:
                return False

            updated_style = original_style | _WS_THICKFRAME
            if not self._write_style(set_style, native_hwnd, updated_style):
                self._restore_style(
                    set_style,
                    set_window_pos,
                    native_hwnd,
                    original_style,
                )
                return False
            if not self._refresh_frame(set_window_pos, native_hwnd):
                self._restore_style(
                    set_style,
                    set_window_pos,
                    native_hwnd,
                    original_style,
                )
                return False
            return True
        except Exception:
            return False

    def _resolve_callbacks(self) -> tuple[Any, Any, Any] | None:
        if self._load_attempted:
            if (
                self._get_window_style is None
                or self._set_window_style is None
                or self._set_window_pos is None
            ):
                return None
            return (
                self._get_window_style,
                self._set_window_style,
                self._set_window_pos,
            )
        self._load_attempted = True
        self._library = self._library_loader()
        pointer_sized = ctypes.sizeof(ctypes.c_void_p) > ctypes.sizeof(ctypes.c_long)
        get_style = getattr(
            self._library,
            "GetWindowLongPtrW" if pointer_sized else "GetWindowLongW",
        )
        set_style = getattr(
            self._library,
            "SetWindowLongPtrW" if pointer_sized else "SetWindowLongW",
        )
        long_ptr = ctypes.c_ssize_t if pointer_sized else ctypes.c_long
        get_style.argtypes = (wintypes.HWND, ctypes.c_int)
        get_style.restype = long_ptr
        set_style.argtypes = (wintypes.HWND, ctypes.c_int, long_ptr)
        set_style.restype = long_ptr
        set_window_pos = self._library.SetWindowPos
        set_window_pos.argtypes = (
            wintypes.HWND,
            wintypes.HWND,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            wintypes.UINT,
        )
        set_window_pos.restype = wintypes.BOOL
        self._get_window_style = get_style
        self._set_window_style = set_style
        self._set_window_pos = set_window_pos
        return get_style, set_style, set_window_pos

    def _read_style(self, callback: Any, hwnd: int) -> int | None:
        self._last_error_setter(0)
        style = int(callback(hwnd, _GWL_STYLE))
        if style == 0 and self._last_error_getter() != 0:
            return None
        return style & 0xFFFFFFFF

    def _write_style(self, callback: Any, hwnd: int, style: int) -> bool:
        try:
            self._last_error_setter(0)
            native_style = (
                ctypes.c_int32(style).value
                if ctypes.sizeof(ctypes.c_void_p) == 4
                else style
            )
            previous = int(callback(hwnd, _GWL_STYLE, native_style))
            return previous != 0 or self._last_error_getter() == 0
        except Exception:
            return False

    def _refresh_frame(self, callback: Any, hwnd: int) -> bool:
        try:
            return bool(
                callback(
                    hwnd,
                    0,
                    0,
                    0,
                    0,
                    0,
                    _FRAME_REFRESH_FLAGS,
                )
            )
        except Exception:
            return False

    def _restore_style(
        self,
        set_style: Any,
        set_window_pos: Any,
        hwnd: int,
        original_style: int,
    ) -> None:
        try:
            self._write_style(set_style, hwnd, original_style)
            self._refresh_frame(set_window_pos, hwnd)
        except Exception:
            return
