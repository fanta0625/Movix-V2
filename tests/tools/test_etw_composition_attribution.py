"""Focused tests for the opt-in ETW composition attribution analysis tool."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

_TOOL_ROOT = (
    Path(__file__).resolve().parents[2] / "tools" / "perf" / "etw_composition_attribution"
)


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


_ANALYZE = _load_module(
    "movix_etw_composition_attribution_analyze",
    _TOOL_ROOT / "analyze.py",
)

_HEADER = '<Events>\n'
_FOOTER = "</Events>\n"

_TIME_BASE = "2026-09-28T23:02:14"


def _event(
    provider: str,
    event_id: int,
    task: str,
    seconds: float,
    fields: list[tuple[str, str]],
    *,
    keywords: str = "Updates",
    process_id: int = 4242,
) -> str:
    whole = int(seconds)
    fraction = f"{seconds - whole:.7f}"[2:]  # 7 fractional digits
    system_time = (
        f"{_TIME_BASE}.{fraction}+07:59"
    )
    data = "".join(
        f'\t\t<Data Name="{name}">{value}</Data>\n' for name, value in fields
    )
    return (
        '<Event xmlns="http://schemas.microsoft.com/win/2004/08/events/event">\n'
        "\t<System>\n"
        f'\t\t<Provider Name="{provider}" Guid="{{00000000-0000-0000-0000-000000000000}}" />\n'
        f"\t\t<EventID>{event_id}</EventID>\n"
        "\t\t<Version>0</Version>\n"
        "\t\t<Level>4</Level>\n"
        "\t\t<Task>0</Task>\n"
        "\t\t<Opcode>0</Opcode>\n"
        f"\t\t<Keywords>{keywords}</Keywords>\n"
        f'\t\t<TimeCreated SystemTime="{system_time}" />\n'
        f'\t\t<Execution ProcessID="{process_id}" ThreadID="1" />\n'
        "\t</System>\n"
        "\t<EventData>\n"
        f"{data}"
        "\t</EventData>\n"
        "\t<RenderingInfo Culture=\"en-US\">\n"
        f"\t\t<Task>{task}</Task>\n"
        f"\t\t<Keywords><Keyword>{keywords}</Keyword></Keywords>\n"
        "\t</RenderingInfo>\n"
        "</Event>\n"
    )


def _write(tmp_path: Path, events: list[str]) -> Path:
    path = tmp_path / "capture.xml"
    path.write_text(_HEADER + "".join(events) + _FOOTER, encoding="utf-8")
    return path


def _dirty(seconds: float, hwnd: str, rect: tuple[int, int, int, int]) -> str:
    left, top, right, bottom = rect
    return _event(
        "Microsoft-Windows-Win32k",
        181,
        "DirtyRectUpdate",
        seconds,
        [
            ("hwnd", hwnd),
            ("DirtyLeft", str(left)),
            ("DirtyTop", str(top)),
            ("DirtyRight", str(right)),
            ("DirtyBottom", str(bottom)),
        ],
    )


def test_parse_time_ns_keeps_sub_microsecond_precision() -> None:
    earlier = _ANALYZE.parse_time_ns("2026-09-28T23:02:14.100000000+00:00")
    later = _ANALYZE.parse_time_ns("2026-09-28T23:02:14.100000100+00:00")
    assert later - earlier == 100


def test_interval_stats_nearest_rank() -> None:
    stats = _ANALYZE.interval_stats([1.0, 2.0, 3.0, 4.0, 5.0])
    assert stats["count"] == 5
    assert stats["p50_ms"] == 3.0
    assert stats["max_ms"] == 5.0


def test_dirty_rect_updates_group_by_hwnd(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        [
            _dirty(0.000, "0x100", (10, 10, 110, 60)),
            _dirty(0.040, "0x100", (10, 10, 110, 60)),
            _dirty(0.080, "0x100", (12, 12, 108, 58)),
            _dirty(0.020, "0x200", (0, 0, 20, 20)),
        ],
    )
    events = _ANALYZE.load_events(path)
    updates = _ANALYZE.dirty_rect_updates(events)
    assert updates["total"] == 4
    target = updates["hwnds"]["0x100"]
    assert target["count"] == 3
    assert target["distinct_rects"] == 2
    assert target["union_rect"] == [10, 10, 110, 60]
    assert target["interval_ms"]["count"] == 2
    assert target["interval_ms"]["p50_ms"] == pytest.approx(40.0, abs=0.01)


def test_dirty_rect_updates_filter_by_hwnd(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        [_dirty(0.0, "0x100", (0, 0, 10, 10)), _dirty(0.1, "0x200", (0, 0, 10, 10))],
    )
    events = _ANALYZE.load_events(path)
    updates = _ANALYZE.dirty_rect_updates(events, hwnd=0x200)
    assert list(updates["hwnds"]) == ["0x200"]


def test_preview_region_counts_rects(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        [
            _dirty(0.0, "0x100", (100, 100, 500, 400)),  # fully inside
            _dirty(0.1, "0x100", (90, 90, 510, 410)),  # intersects
            _dirty(0.2, "0x100", (0, 0, 10, 10)),  # outside
        ],
    )
    report = _ANALYZE.analyze(
        path, hwnd=0x100, preview_rect=(100, 100, 500, 400)
    )
    region = report["preview_region"]
    assert region["target_rects"] == 3
    assert region["intersecting"] == 2
    assert region["fully_inside"] == 1


def test_dxgkrnl_present_target_hwnd(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        [
            _event(
                "Microsoft-Windows-DxgKrnl",
                184,
                "Present",
                0.0,
                [("hWindow", "0x100"), ("VidPnSourceId", "0"), ("FlipInterval", "1")],
                keywords="Present",
            ),
            _event(
                "Microsoft-Windows-DxgKrnl",
                184,
                "Present",
                0.1,
                [("hWindow", "0x100"), ("VidPnSourceId", "0"), ("FlipInterval", "1")],
                keywords="Present",
            ),
            _event(
                "Microsoft-Windows-DxgKrnl",
                184,
                "Present",
                0.2,
                [("hWindow", "0x200"), ("VidPnSourceId", "0"), ("FlipInterval", "1")],
                keywords="Present",
            ),
        ],
    )
    report = _ANALYZE.analyze(path, hwnd=0x100)
    present = report["measurement_layers"]["display_present"]["present"]
    assert present["total"] == 3
    assert present["target_count"] == 2
    assert present["by_hwnd"] == {"0x100": 2, "0x200": 1}


def test_dwm_core_process_channel_attribution(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        [
            _event(
                "Microsoft-Windows-Dwm-Core",
                323,
                "CHANNELBATCHES_PROCESSED",
                0.0,
                [("channelHandle", "56"), ("processId", "4242"), ("numberOfBatchesProcessed", "1")],
                keywords="ProcessAttribution",
            ),
            _event(
                "Microsoft-Windows-Dwm-Core",
                322,
                "CHANNELANIMATIONS_ACTIVE",
                0.05,
                [("channelHandle", "57"), ("processId", "4242")],
                keywords="ProcessAttribution",
            ),
        ],
    )
    report = _ANALYZE.analyze(path, pid=4242)
    assert report["target"]["channels"] == [56, 57]


def test_summarize_groups_counts_and_fields(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        [_dirty(0.0, "0x100", (0, 0, 10, 10)), _dirty(0.1, "0x100", (0, 0, 10, 10))],
    )
    events = _ANALYZE.load_events(path)
    groups = {group["task"]: group for group in _ANALYZE.summarize_groups(events)}
    assert groups["DirtyRectUpdate"]["count"] == 2
    assert "DirtyLeft" in groups["DirtyRectUpdate"]["fields"]
