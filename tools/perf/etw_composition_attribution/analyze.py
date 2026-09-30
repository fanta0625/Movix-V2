"""Attribute a Windows raster window's updates to composition/present timing.

Opt-in diagnostic tooling under ``tools/perf/``. Nothing in ``src/`` imports it
and it is not part of the product path. It reads the XML that ``tracerpt``
produces from an ETW capture of the DesktopComposition provider family and
answers, with explicit measurement layers:

* which GDI dirty-rect updates a given ``HWND`` received (Win32k
  ``DirtyRectUpdate``: window handle + dirty rectangle), i.e. the raster
  (``QLabel``/backing-store) submission layer;
* which composition surface/present counters were produced (Win32k
  ``TokenStateChanged`` and friends, Dwm-Core token/channel events);
* which DxgKrnl ``Present``/``Blit``/``VSyncDPC`` events fired for that same
  ``HWND`` or ``VidPnSourceId``, i.e. the DWM/display layer.

The tool does **not** decide whether any cadence is fast enough and it does
**not** treat a capture as an external optical scanout measurement. ``tracerpt``
must be run by the operator first; this tool never captures or elevates.

Evidence boundary: the event/field vocabulary in ``README.md`` was read from a
**non-elevated** ETW capture of the built-in ``DesktopComposition`` provider set
on Windows 11 26200. A given build may add or rename events; the tool reports
exactly what it found and never invents a missing link.
"""

from __future__ import annotations

import argparse
import collections
import json
import math
import re
import xml.etree.ElementTree as ET
from pathlib import Path

_NS = "{http://schemas.microsoft.com/win/2004/08/events/event}"
_NS_TRACE = "{http://schemas.microsoft.com/win/2004/08/events/trace}"

# Providers of interest (GUIDs are informational; the tool keys on the name).
WIN32K = "Microsoft-Windows-Win32k"
DWM_CORE = "Microsoft-Windows-Dwm-Core"
DXGKRnl = "Microsoft-Windows-DxgKrnl"
DIRECT_COMPOSITION = "Microsoft-Windows-DirectComposition"

_TIME_RE = re.compile(
    r"(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})"
    r"(?:\.(\d+))?(Z|[+-]\d{2}:\d{2})?"
)


def parse_time_ns(text: str) -> int | None:
    """Parse a tracerpt ``SystemTime`` into integer nanoseconds (UTC)."""

    match = _TIME_RE.match(text.strip())
    if match is None:
        return None
    year, month, day, hour, minute, second = (
        int(match.group(index)) for index in range(1, 7)
    )
    fraction = (match.group(7) or "")[:9].ljust(9, "0")
    nanoseconds = int(fraction) if match.group(7) else 0
    zone = match.group(8)
    offset_seconds = 0
    if zone and zone != "Z":
        sign = 1 if zone[0] == "+" else -1
        offset_seconds = sign * (
            int(zone[1:3]) * 3600 + int(zone[4:6]) * 60
        )
    from datetime import datetime, timezone

    epoch = datetime(
        year, month, day, hour, minute, second, tzinfo=timezone.utc
    ).timestamp()
    return int(epoch) * 1_000_000_000 + nanoseconds - offset_seconds * 1_000_000_000


def _text(parent, tag: str) -> str:
    if parent is None:
        return ""
    for candidate in (parent.find(tag), parent.find(_NS + tag)):
        if candidate is not None and candidate.text:
            return candidate.text.strip()
    return ""


def _int(text: str) -> int | None:
    try:
        return int(text.strip(), 0)
    except (TypeError, ValueError):
        return None


def load_events(path: str | Path) -> list[dict]:
    """Parse a tracerpt XML dump into flat event records.

    Uses ``iterparse`` and clears each element so an 800 MB / ~700k-event dump
    does not have to be held as a DOM tree.
    """

    raw: list[dict] = []
    for _event, element in ET.iterparse(str(path), events=("end",)):
        if element.tag != _NS + "Event":
            continue
        system = element.find(_NS + "System")
        provider_el = system.find(_NS + "Provider") if system is not None else None
        provider = provider_el.get("Name", "") if provider_el is not None else ""
        rendering = element.find(_NS + "RenderingInfo")
        task = _text(rendering, _NS + "Task") or _text(rendering, "Task")
        if not task:
            task = _text(rendering, _NS_TRACE + "EventName")
        keywords_node = rendering.find(_NS + "Keywords") if rendering is not None else None
        keywords = []
        if keywords_node is not None:
            keywords = [
                (node.text or "").strip()
                for node in keywords_node
                if (node.text or "").strip()
            ]
        time_ns = None
        created = system.find(_NS + "TimeCreated") if system is not None else None
        if created is not None:
            time_ns = parse_time_ns(created.get("SystemTime", ""))
        execution = system.find(_NS + "Execution") if system is not None else None
        data: dict[str, str] = {}
        event_data = element.find(_NS + "EventData")
        if event_data is not None:
            for entry in event_data:
                data[entry.get("Name", "?")] = (entry.text or "").strip()
        raw.append(
            {
                "provider": provider,
                "event_id": system.findtext(_NS + "EventID") if system is not None else "",
                "task": task,
                "keywords": keywords,
                "time_ns": time_ns,
                "process_id": _int(execution.get("ProcessID", "")) if execution is not None else None,
                "thread_id": _int(execution.get("ThreadID", "")) if execution is not None else None,
                "data": data,
            }
        )
        element.clear()
    base = min((event["time_ns"] for event in raw if event["time_ns"] is not None), default=None)
    for event in raw:
        if event["time_ns"] is not None and base is not None:
            event["t_ms"] = (event["time_ns"] - base) / 1_000_000.0
        else:
            event["t_ms"] = None
    return raw


def interval_stats(values_ms: list[float]) -> dict:
    """Nearest-rank p50/p95 plus mean/min/max over sorted finite samples."""

    samples = sorted(
        value for value in values_ms if value is not None and math.isfinite(value)
    )
    count = len(samples)
    if count == 0:
        return {"count": 0}

    def rank(percent: float) -> float:
        index = max(1, math.ceil(percent / 100.0 * count))
        return samples[index - 1]

    return {
        "count": count,
        "mean_ms": round(sum(samples) / count, 4),
        "min_ms": round(samples[0], 4),
        "p50_ms": round(rank(50), 4),
        "p95_ms": round(rank(95), 4),
        "p99_ms": round(rank(99), 4),
        "max_ms": round(samples[-1], 4),
    }


def rect_from(data: dict, prefix: str) -> tuple[int, int, int, int] | None:
    """Read a ``<prefix>Left/Top/Right/Bottom`` rectangle if all four exist."""

    keys = [f"{prefix}{side}" for side in ("Left", "Top", "Right", "Bottom")]
    if not all(key in data for key in keys):
        return None
    values = [_int(data[key]) for key in keys]
    if any(value is None for value in values):
        return None
    return (values[0], values[1], values[2], values[3])


def _rects_intersect(a, b) -> bool:
    return not (a[2] <= b[0] or a[0] >= b[2] or a[3] <= b[1] or a[1] >= b[3])


def dirty_rect_updates(events: list[dict], hwnd: int | None = None) -> dict:
    """Win32k ``DirtyRectUpdate``: GDI dirty rectangles per window handle."""

    selected = [
        event
        for event in events
        if event["provider"] == WIN32K and event["task"] == "DirtyRectUpdate"
    ]
    by_hwnd: dict[int, list[dict]] = collections.defaultdict(list)
    for event in selected:
        handle = _int(event["data"].get("hwnd", ""))
        if handle is None:
            continue
        if hwnd is not None and handle != hwnd:
            continue
        rect = rect_from(event["data"], "Dirty")
        by_hwnd[handle].append({"t_ms": event["t_ms"], "rect": rect})
    result: dict = {"event": "Win32k DirtyRectUpdate", "total": len(selected), "hwnds": {}}
    for handle, entries in sorted(by_hwnd.items()):
        rects = [entry["rect"] for entry in entries if entry["rect"] is not None]
        union = None
        if rects:
            union = (
                min(r[0] for r in rects),
                min(r[1] for r in rects),
                max(r[2] for r in rects),
                max(r[3] for r in rects),
            )
        times = [entry["t_ms"] for entry in entries if entry["t_ms"] is not None]
        intervals = [b - a for a, b in zip(times, times[1:])]
        result["hwnds"][hex(handle)] = {
            "count": len(entries),
            "distinct_rects": len({rect for rect in rects}),
            "union_rect": list(union) if union else None,
            "interval_ms": interval_stats(intervals),
            "first_rects": [list(rect) for rect in rects[:5]],
        }
    return result


def dxgkrnl_present(events: list[dict], hwnd: int | None = None) -> dict:
    """DxgKrnl ``Present`` (has ``hWindow``) + ``Blit`` dest rects + VSync."""

    present = [
        event
        for event in events
        if event["provider"] == DXGKRnl and event["task"] == "Present"
    ]
    blits = [
        event
        for event in events
        if event["provider"] == DXGKRnl and event["task"] == "Blit"
    ]
    vsync = [
        event
        for event in events
        if event["provider"] == DXGKRnl and event["task"] == "VSyncDPC"
    ]
    by_window: dict[int, int] = collections.Counter()
    for event in present:
        handle = _int(event["data"].get("hWindow", ""))
        if handle is not None:
            by_window[handle] += 1
    target_presents = 0
    if hwnd is not None:
        target_presents = by_window.get(hwnd, 0)
    vsync_times = [
        event["t_ms"]
        for event in vsync
        if event["t_ms"] is not None
    ]
    return {
        "present": {
            "total": len(present),
            "by_hwnd": {hex(k): v for k, v in sorted(by_window.items())},
            "target_hwnd": hex(hwnd) if hwnd is not None else None,
            "target_count": target_presents,
        },
        "blit": {"total": len(blits)},
        "vsync_dpc": {"total": len(vsync), "interval_ms": interval_stats(
            [b - a for a, b in zip(vsync_times, vsync_times[1:])]
        )},
    }


def dwm_core_attribution(events: list[dict]) -> dict:
    """Dwm-Core process/channel attribution and present scheduling."""

    attribution = [
        event
        for event in events
        if event["provider"] == DWM_CORE
        and event["task"] in ("CHANNELBATCHES_PROCESSED", "CHANNELANIMATIONS_ACTIVE")
    ]
    channels: dict[int, set] = collections.defaultdict(set)
    for event in attribution:
        process_id = _int(event["data"].get("processId", ""))
        channel = _int(event["data"].get("channelHandle", ""))
        if process_id is not None and channel is not None:
            channels[process_id].add(channel)
    present_schedule = [
        event
        for event in events
        if event["provider"] == DWM_CORE and event["task"] == "SCHEDULE_PRESENT"
    ]
    blt_tokens = [
        event
        for event in events
        if event["provider"] == DWM_CORE
        and event["task"] == "SCHEDULE_PRESENTHISTORYTOKEN_BLT"
    ]
    return {
        "process_channels": {
            str(pid): sorted(channels[pid]) for pid in sorted(channels)
        },
        "schedule_present_count": len(present_schedule),
        "presenthistory_blt_tokens": len(blt_tokens),
    }


def summarize_groups(events: list[dict]) -> list[dict]:
    groups: dict[tuple, dict] = {}
    for event in events:
        key = (event["provider"], event["task"], event["event_id"])
        group = groups.setdefault(
            key,
            {
                "provider": event["provider"],
                "task": event["task"],
                "event_id": event["event_id"],
                "keywords": event["keywords"],
                "count": 0,
                "fields": set(),
            },
        )
        group["count"] += 1
        group["fields"].update(event["data"].keys())
    ordered = []
    for group in groups.values():
        group["fields"] = sorted(group["fields"])
        ordered.append(group)
    ordered.sort(key=lambda item: item["count"], reverse=True)
    return ordered


def analyze(
    path: str | Path,
    *,
    hwnd: int | None = None,
    pid: int | None = None,
    preview_rect=None,
) -> dict:
    events = load_events(path)
    providers = collections.Counter(event["provider"] or "?" for event in events)
    updates = dirty_rect_updates(events, hwnd)
    present = dxgkrnl_present(events, hwnd)
    attribution = dwm_core_attribution(events)
    result = {
        "source": str(path),
        "total_events": len(events),
        "providers": dict(providers.most_common()),
        "target": {"hwnd": hex(hwnd) if hwnd is not None else None, "pid": pid},
        "measurement_layers": {
            "gdi_window_update": updates,
            "composition_present_surface": {
                "dwm_core": attribution,
            },
            "display_present": present,
        },
        "groups": summarize_groups(events),
        "notes": [
            "DirtyRectUpdate is the GDI/raster window update layer (window handle "
            "+ dirty rectangle); it is not a DWM composition or display present.",
            "DxgKrnl Present.hWindow links a display present back to the same "
            "top-level window handle; the DWM composition surface is the whole "
            "top-level window, so a Preview sub-region can only be read from the "
            "dirty rectangle. In the 2026-09-29 movix capture the app dirtied the "
            "full client area, so the Preview region was not separable.",
            "tracerpt MsBetween... values are ETW estimates, not external optical "
            "scanout; a capture interval alone never proves playback continuity.",
        ],
    }
    if preview_rect is not None and hwnd is not None:
        result["preview_region"] = _preview_region(events, hwnd, preview_rect)
    if pid is not None:
        result["target"]["channels"] = attribution["process_channels"].get(str(pid), [])
    return result


def _preview_region(events: list[dict], hwnd: int, region) -> dict:
    rects = []
    for event in events:
        if event["provider"] != WIN32K or event["task"] != "DirtyRectUpdate":
            continue
        if _int(event["data"].get("hwnd", "")) != hwnd:
            continue
        rect = rect_from(event["data"], "Dirty")
        if rect is not None:
            rects.append(rect)
    intersecting = sum(1 for rect in rects if _rects_intersect(rect, region))
    return {
        "region": list(region),
        "target_rects": len(rects),
        "intersecting": intersecting,
        "fully_inside": sum(
            1
            for rect in rects
            if region[0] <= rect[0] and region[1] <= rect[1]
            and rect[2] <= region[2] and rect[3] <= region[3]
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("xml", help="tracerpt XML dump of the ETW capture")
    parser.add_argument("--hwnd", type=lambda value: int(value, 0), default=None)
    parser.add_argument("--pid", type=int, default=None)
    parser.add_argument(
        "--preview-rect",
        default=None,
        help="comma separated left,top,right,bottom screen rectangle",
    )
    parser.add_argument("--json-out", type=Path)
    parser.add_argument("--summary-only", action="store_true")
    args = parser.parse_args()
    preview_rect = None
    if args.preview_rect:
        preview_rect = tuple(int(part) for part in args.preview_rect.split(","))
        if len(preview_rect) != 4:
            raise SystemExit("--preview-rect needs left,top,right,bottom")
    report = analyze(
        args.xml, hwnd=args.hwnd, pid=args.pid, preview_rect=preview_rect
    )
    if args.summary_only:
        report.pop("groups", None)
    text = json.dumps(report, indent=2, ensure_ascii=False)
    print(text)
    if args.json_out:
        args.json_out.write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
