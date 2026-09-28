# PresentMon cadence analysis

Opt-in Windows diagnostic for reading **PresentMon 2.6.0** CSV captures and
attributing the captured DXGI swapchain to a concrete window surface. Nothing
in `src/` imports it; the product path carries no sampling and no logging, and
this tool is not part of any default test run or product-acceptance evidence.

## Run

From the repository root:

```powershell
python tools/perf/presentmon_cadence/analyze.py tests/.tmp/<task>/present.csv `
    --gap-threshold-ms 1500 --json-out tests/.tmp/<task>/analysis.json
```

The tool reads a PresentMon CSV (as written by `--write_display_metadata`) and
reports, per presenting surface (`ProcessID` + `SwapChainAddress`), the
swapchain/runtime/present-mode identity, `MsBetweenPresents` and
`MsBetweenDisplayChange` distributions, and a heuristic gap segmentation.

Method rules (the numbers are cited as evidence, so they are explicit):

* Intervals are grouped by surface and never merged across surfaces. Pass
  `--require-single-surface` to reject a multi-surface capture outright.
* Only a surface's **first** row is excluded from that surface's interval
  statistics. Every other interval value, however long, stays in the
  distribution — a real stall is not deleted.
* `gap_segments` (`--gap-threshold-ms`, default 1500 ms) is a reading aid. It
  never removes rows from the interval distributions and is **not** evidence of
  playback continuity. Continuity comes from the recorded operation log.
* `--window-ms START END` selects an explicit interval; the operator must
  derive it from that operation log.
* `MsBetweenDisplayChange` is PresentMon's ETW display estimate, not external
  optical scanout. `NA`/non-finite values are skipped and counted. Quantiles
  use nearest-rank. `>80ms` is descriptive only and is **never** a pass/fail
  threshold.

## Which surface does a DXGI capture measure?

PresentMon observes **DXGI/D3D `Present()` calls only**. It does not report an
HWND. To attribute a capture, the run must be paired with window introspection
and controlled, single-variable stimuli:

* `presentmon_cadence` never claims a surface from CSV columns alone.
* The formal `movix` Workspace embeds exactly one RHI-backed surface, the
  Timeline `QQuickView` native child window created by
  `QWidget.createWindowContainer()` (`src/movix/ui/qt/_timeline_quick_adapter.py`).
  The Program Preview renders through `QLabel.setPixmap` on a raster QWidget
  (`src/movix/ui/qt/preview_panel.py`), and the Qt Windows platform plugin
  flushes that backing store with GDI `BitBlt`
  (`qwindowsbackingstore.cpp`, `QWindowsBackingStore::flush`), not a DXGI
  `Present()`.
* A Qt Quick-only stimulus (selecting a Timeline clip while the Preview is
  paused) must produce presents on one address, while a raster-only stimulus
  (hovering the transport buttons while the Quick scene is static) and idle
  must produce none. If both hold, the single captured swapchain is the
  Timeline `QQuickView` child, not the top-level window and not Preview.
* An extra DXGI swapchain would appear as a second `SwapChainAddress`; its
  absence in the captured phases is relevant but does not prove that no other
  Windows presentation event exists for the raster window.

### What was actually established (narrowed)

In the recorded configuration the captured events are consistent with the
Timeline `QQuickView` swapchain and **no event could be attributed to Preview**,
so these data cannot evaluate Preview cadence. Whether some other Windows
presentation event can cover the current Qt raster path is **not verified**
here.

The official PresentMon CSV documentation lists `Composed: Copy with GPU GDI`
and `Composed: Copy with CPU GDI` as `PresentMode` values
([`README-ConsoleApplication.md` v2.6.0](https://github.com/GameTechDev/PresentMon/blob/v2.6.0/README-ConsoleApplication.md)).
Those modes describe how a **DXGI swapchain** surface is copied/composed with
GDI — they do not establish that PresentMon records a pure GDI window blit. The
existence of these mode names therefore cannot be used to claim that the raster
Preview is observable, and this capture's zero events cannot be used to claim
that no Windows event of any kind exists for that path.

A zero-event phase does not establish an observed `SwapChainAddress`; the
address belongs only to a phase that actually produced events.

The empirical attribution, the withdrawn "whole-window composition cadence"
claim and the remaining Preview-presentation gap are recorded in
[`test/人工smoke/2026-09-24-preview-hard-cut.md`](../../../test/人工smoke/2026-09-24-preview-hard-cut.md)
and archived under
[`tests/tools/preview_present_attribution/`](../../../tests/tools/preview_present_attribution/).

## Evidence boundary

* PresentMon's `MsBetweenDisplayChange` is an ETW display estimate, not an
  external optical scanout measurement.
* A clean playback window is only "continuous" relative to the recorded
  operation log; gaps alone do not prove playback versus pause/seek.
* The application-level `preview_workspace_baseline` `panel_paint` cadence is
  an app-boundary proxy for Preview repaint, not a physical present.
* The Preview-presentation physical gate is still open; see the smoke's
  observability investigation for what was and was not found this round.
