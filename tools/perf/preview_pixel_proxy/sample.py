"""Formal Windows console short-sampling of the Preview region pixel proxy.

Opt-in diagnostic tooling under ``tools/perf/``. The product path carries no
sampling and nothing in ``src/`` imports this. Run it on a Windows console
against the **formal** ``movix`` window; see ``README.md`` for the runbook.

The sampler reads a fixed screen rectangle from the desktop DC
(``GetDC(NULL)`` + ``StretchBlt`` into a small DIB section) as fast as a
bounded loop allows, and stores a cheap signature per sample so visible
changes can be timestamped. It measures the post-composition visible pixels of
that rectangle and nothing deeper:

* It is **not** a DXGI/DWM present interval, an app-internal frame counter or
  an external optical scanout.
* Two adjacent identical signatures mean the sampled pixels did not change;
  they do not mean no frame was presented.
* The change count is not a video frame count.

It never elevates, never injects into the target process, and never writes to
the repository unless asked. The pure statistics live in ``analyze.py``; this
module only owns the Win32 platform boundary.
"""

from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
import datetime as _datetime
import hashlib
import json
import sys
import time
from pathlib import Path

import analyze

user32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)

SRCCOPY = 0x00CC0020
COLORONCOLOR = 3
DIB_RGB_COLORS = 0
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004

# DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2
_PER_MONITOR_AWARE_V2 = ctypes.c_void_p(-4)


class RECT(ctypes.Structure):
    _fields_ = [
        ("left", wintypes.LONG),
        ("top", wintypes.LONG),
        ("right", wintypes.LONG),
        ("bottom", wintypes.LONG),
    ]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD),
        ("biWidth", wintypes.LONG),
        ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG),
        ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [
        ("bmiHeader", BITMAPINFOHEADER),
        ("bmiColors", wintypes.DWORD * 3),
    ]


def _bind() -> None:
    user32.GetDC.argtypes = [wintypes.HWND]
    user32.GetDC.restype = wintypes.HDC
    user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsIconic.argtypes = [wintypes.HWND]
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(RECT)]
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
    user32.mouse_event.argtypes = [
        wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD,
        ctypes.c_void_p,
    ]
    gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
    gdi32.CreateCompatibleDC.restype = wintypes.HDC
    gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
    gdi32.SelectObject.restype = wintypes.HGDIOBJ
    gdi32.SetStretchBltMode.argtypes = [wintypes.HDC, ctypes.c_int]
    gdi32.StretchBlt.argtypes = [
        wintypes.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        wintypes.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        wintypes.DWORD,
    ]
    gdi32.StretchBlt.restype = wintypes.BOOL
    gdi32.CreateDIBSection.argtypes = [
        wintypes.HDC, ctypes.POINTER(BITMAPINFO), wintypes.UINT,
        ctypes.POINTER(ctypes.c_void_p), wintypes.HANDLE, wintypes.DWORD,
    ]
    gdi32.CreateDIBSection.restype = wintypes.HBITMAP
    gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
    gdi32.DeleteDC.argtypes = [wintypes.HDC]


def _set_dpi_awareness(mode: str) -> str:
    """Best-effort process DPI awareness; returns the requested mode."""

    try:
        if mode == "per-monitor" and hasattr(
            user32, "SetProcessDpiAwarenessContext"
        ):
            if user32.SetProcessDpiAwarenessContext(_PER_MONITOR_AWARE_V2):
                return "per-monitor"
        shcore = ctypes.WinDLL("shcore", use_last_error=True)
        # 1 = system aware, 2 = per-monitor aware
        if shcore.SetProcessDpiAwareness(2 if mode == "per-monitor" else 1) == 0:
            return mode
    except OSError:
        pass
    return "unchanged"


def _window_state(hwnd: int) -> dict:
    rect = RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    dpi = None
    if hasattr(user32, "GetDpiForWindow"):
        dpi = int(user32.GetDpiForWindow(hwnd)) or None
    return {
        "main_hwnd": hex(hwnd),
        "window_rect": [rect.left, rect.top, rect.right, rect.bottom],
        "dpi": dpi,
        "dpr": round(dpi / 96.0, 4) if dpi else None,
        "visible": bool(user32.IsWindowVisible(hwnd)),
        "minimized": bool(user32.IsIconic(hwnd)),
        "foreground": bool(user32.GetForegroundWindow() == hwnd),
    }


class _ScreenSampler:
    """One fixed screen rectangle sampled through a shared desktop DC."""

    def __init__(self, screen_dc, rect, match_height: int):
        self.rect = rect
        left, top, right, bottom = rect
        width = right - left
        height = bottom - top
        self.small_w = max(8, int(round(width * match_height / height)))
        self.small_h = match_height
        header = BITMAPINFOHEADER()
        header.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        header.biWidth = self.small_w
        header.biHeight = -self.small_h
        header.biPlanes = 1
        header.biBitCount = 32
        self.info = BITMAPINFO()
        self.info.bmiHeader = header
        self.bits = ctypes.c_void_p()
        self.mem_dc = gdi32.CreateCompatibleDC(screen_dc)
        self.bitmap = gdi32.CreateDIBSection(
            screen_dc, ctypes.byref(self.info), DIB_RGB_COLORS,
            ctypes.byref(self.bits), None, 0,
        )
        self.old = gdi32.SelectObject(self.mem_dc, self.bitmap)
        gdi32.SetStretchBltMode(self.mem_dc, COLORONCOLOR)
        self.size = self.small_w * self.small_h * 4

    def sample(self, screen_dc) -> str | None:
        left, top, right, bottom = self.rect
        ok = gdi32.StretchBlt(
            self.mem_dc, 0, 0, self.small_w, self.small_h,
            screen_dc, left, top, right - left, bottom - top, SRCCOPY,
        )
        if not ok:
            return None
        return hashlib.blake2b(
            ctypes.string_at(self.bits, self.size), digest_size=8
        ).hexdigest()

    def close(self) -> None:
        gdi32.SelectObject(self.mem_dc, self.old)
        gdi32.DeleteObject(self.bitmap)
        gdi32.DeleteDC(self.mem_dc)


def _click(x: int, y: int) -> None:
    user32.SetCursorPos(x, y)
    time.sleep(0.05)
    user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
    time.sleep(0.03)
    user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)


def _run_phase(screen_dc, samplers, seconds: float, target_hz: float) -> dict:
    interval = 1.0 / target_hz if target_hz > 0 else 0.0
    series = {name: [] for name in samplers}
    start = time.perf_counter()
    next_at = start
    count = 0
    while True:
        now = time.perf_counter()
        elapsed = now - start
        if elapsed >= seconds:
            break
        for name, sampler in samplers.items():
            series[name].append(
                [round(elapsed * 1000.0, 4), sampler.sample(screen_dc)]
            )
        count += 1
        if interval > 0:
            next_at += interval
            sleep_for = next_at - time.perf_counter()
            if sleep_for > 0:
                if sleep_for > 0.003:
                    time.sleep(sleep_for - 0.002)
                while time.perf_counter() < next_at:
                    pass
    elapsed = time.perf_counter() - start
    return {
        "seconds": round(elapsed, 4),
        "samples": count,
        "effective_hz": round(count / elapsed, 2) if elapsed else 0.0,
        "series": series,
    }


def _utc_now() -> str:
    return _datetime.datetime.now(_datetime.timezone.utc).isoformat(
        timespec="milliseconds"
    )


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--main-hwnd", type=lambda v: int(v, 0), required=True)
    parser.add_argument("--pid", type=int, default=None)
    parser.add_argument("--preview-rect", type=analyze.parse_rect, required=True)
    parser.add_argument("--control-rect", type=analyze.parse_rect, default=None)
    parser.add_argument(
        "--preview-region-source",
        default="operator-derived from the formal movix window",
    )
    parser.add_argument("--play-x", type=int, required=True)
    parser.add_argument("--play-y", type=int, required=True)
    parser.add_argument("--park-x", type=int, default=None)
    parser.add_argument("--park-y", type=int, default=None)
    parser.add_argument("--paused-seconds", type=float, default=3.0)
    parser.add_argument("--playing-seconds", type=float, default=22.0)
    parser.add_argument("--target-hz", type=float, default=200.0)
    parser.add_argument("--match-height", type=int, default=36)
    parser.add_argument(
        "--dpi-awareness",
        choices=("per-monitor", "system", "none"),
        default="per-monitor",
    )
    parser.add_argument("--code-state", default=None)
    parser.add_argument("--raw-out", type=Path, required=True)
    parser.add_argument("--report-out", type=Path, default=None)
    args = parser.parse_args(argv)

    _bind()
    if args.dpi_awareness != "none":
        _set_dpi_awareness(args.dpi_awareness)

    errors: list[str] = []
    windows = _window_state(args.main_hwnd)
    windows["pid"] = args.pid
    if not windows["visible"] or windows["minimized"]:
        errors.append(
            "target window is not visible or is minimized; refusing to sample"
        )
    window_left, window_top, window_right, window_bottom = windows["window_rect"]

    regions = {
        "preview": {
            "screen_rect": list(args.preview_rect),
            "region_source": args.preview_region_source,
        }
    }
    if args.control_rect is not None:
        regions["control"] = {
            "screen_rect": list(args.control_rect),
            "region_source": "static control rectangle (operator-derived)",
        }

    preview = args.preview_rect
    if not (
        window_left <= preview[0]
        and window_top <= preview[1]
        and preview[2] <= window_right
        and preview[3] <= window_bottom
    ):
        errors.append(
            "preview rect is not fully inside the recorded window rect"
        )

    raw = {
        "tool": analyze.TOOL_NAME,
        "tool_version": analyze.TOOL_VERSION,
        "code_state": args.code_state,
        "sampling_start_utc": _utc_now(),
        "sampling_end_utc": None,
        "dpi_awareness": args.dpi_awareness,
        "windows": windows,
        "regions": regions,
        "target_hz": args.target_hz,
        "match_height": args.match_height,
        "click": {"x": args.play_x, "y": args.play_y},
        "errors": errors,
        "phases": [],
    }

    if errors:
        args.raw_out.parent.mkdir(parents=True, exist_ok=True)
        args.raw_out.write_text(
            json.dumps(raw, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        print(json.dumps({"errors": errors}, indent=2))
        return 2

    args.raw_out.parent.mkdir(parents=True, exist_ok=True)
    screen_dc = user32.GetDC(None)
    if not screen_dc:
        raw["errors"].append("GetDC(NULL) failed (permission or session)")
        raw["sampling_end_utc"] = _utc_now()
        args.raw_out.write_text(
            json.dumps(raw, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        print(json.dumps({"errors": raw["errors"]}, indent=2))
        return 3

    samplers = {
        "preview": _ScreenSampler(
            screen_dc, args.preview_rect, args.match_height
        )
    }
    if args.control_rect is not None:
        samplers["control"] = _ScreenSampler(
            screen_dc, args.control_rect, args.match_height
        )
    for name, sampler in samplers.items():
        regions[name]["downsample"] = [sampler.small_w, sampler.small_h]

    try:
        user32.SetForegroundWindow(args.main_hwnd)
        time.sleep(0.5)
        raw["phases"].append(
            {
                "name": "paused",
                **_run_phase(
                    screen_dc, samplers, args.paused_seconds, args.target_hz
                ),
            }
        )
        click_wall = _utc_now()
        _click(args.play_x, args.play_y)
        if args.park_x is not None and args.park_y is not None:
            user32.SetCursorPos(args.park_x, args.park_y)
        raw["play_click_utc"] = click_wall
        raw["phases"].append(
            {
                "name": "playing",
                **_run_phase(
                    screen_dc, samplers, args.playing_seconds, args.target_hz
                ),
            }
        )
    finally:
        for sampler in samplers.values():
            sampler.close()
        user32.ReleaseDC(None, screen_dc)

    raw["sampling_end_utc"] = _utc_now()
    args.raw_out.write_text(
        json.dumps(raw, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    if args.report_out is not None:
        report = analyze.build_report(raw)
        args.report_out.parent.mkdir(parents=True, exist_ok=True)
        args.report_out.write_text(
            json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
        )
    summary = {
        phase["name"]: {
            region: {
                "samples": len(series),
                "change_events": len(analyze.change_indices(series)),
            }
            for region, series in phase["series"].items()
        }
        for phase in raw["phases"]
    }
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
