# ETW composition attribution (2026-09-28)

Opt-in diagnostic tooling under `tools/perf/`. Nothing in `src/` imports it and
it is not part of the product path. It answers a specific question left open by
the PresentMon work: **can Windows ETW events associate the raster (GDI) window
update that carries the Preview pixels with DWM composition and display/present
timing, and distinguish the Preview region from other controls in the same
window?**

The earlier PresentMon capture only saw the Timeline `QQuickView` DXGI
swapchain; the Qt Widgets Preview is a `QLabel.setPixmap` raster widget that
reaches the screen through GDI `BitBlt` → DWM composition, not through the
application's DXGI `Present()`. This directory holds the tool and the method
for the GDI/DWM side. The narrative, the withdrawn claims and the gate account
live in
[`test/人工smoke/2026-09-24-preview-hard-cut.md`](../../../test/人工smoke/2026-09-24-preview-hard-cut.md).

## Method

1. Non-elevated capture with `logman` and a provider list file:

   ```powershell
   # providers.txt, one "provider [keywords] [level]" per line:
   # Microsoft-Windows-Win32k 0x42e3000 5
   # Microsoft-Windows-Dwm-Core 0x1ffff 6
   # Microsoft-Windows-DxgKrnl 0x8000001 5
   # Microsoft-Windows-DirectComposition 0x101 5
   logman start <task-session> -o <task>.etl -pf providers.txt -ets
   # ... formal movix playback ...
   logman stop <task-session> -ets
   ```

   `logman start` accepts only one `-p`, so use `-pf <file>` for the provider
   set. The built-in WPR `DesktopComposition` profile itself requires
   elevation (its SystemCollector is a privileged system logger); the event
   providers used here do **not**.

2. Dump to XML (field names come from the provider manifests):

   ```powershell
   tracerpt <task>.etl -o <task>.xml -of XML -y
   ```

3. Analyze:

   ```powershell
   python tools/perf/etw_composition_attribution/analyze.py <task>.xml `
       --hwnd 0x00120ABC --pid 12345 --preview-rect 900,120,2900,1700 `
       --json-out report.json
   ```

`analyze.py` never captures and never elevates. Capture and `tracerpt` are the
operator's steps.

## Measurement layers (do not collapse these)

| Layer | Event (provider / name) | Correlation fields | Meaning |
| --- | --- | --- | --- |
| GDI/raster window update | Win32k `DirtyRectUpdate` | `hwnd`, `DirtyLeft/Top/Right/Bottom` | The window's dirty rectangle as the app (Qt backing store) submits it. This is the only layer that *can* report a sub-window region, but it does not guarantee one (see the live result below). |
| Logical-surface region | Win32k `ModifyRgn` | `hLogicalSurface`, `NumRects`, `RgnType`, `rcData` | Region notification on a logical surface (GDI windows often reuse the HWND value as the logical-surface handle). |
| Composition surface token | Win32k `TokenCompositionSurfaceObject`, `TokenStateChanged`, `TokenIndependentFlipSkipComplete` | `CompositionSurfaceLuid`, `PresentCount`, `FlipInterval`, `IndependentFlip`, `BindId`, `pToken` | Per-composition-surface present counters. No HWND. |
| DWM GDI present-history token | Dwm-Core `SCHEDULE_PRESENTHISTORYTOKEN_GDI` (and `_BLT`/`_GDISYSMEM`) | `hLogicalSurface`, `hDxSharedSurface`, `DirtyRegions`, `NumRects` | The compositor consuming a GDI/blt token for a logical surface. For a GDI window this is `_GDI`. |
| DWM process/channel | Dwm-Core `CHANNELBATCHES_PROCESSED`, `CHANNELANIMATIONS_ACTIVE`, `PROCESS_ATTRIBUTION` | `processId`, `channelHandle` | Process → composition-channel attribution. |
| DWM present schedule | Dwm-Core `SCHEDULE_PRESENT`, `CurrentFrameId` | `tCurrent`, `tPresent`, `FrameId` | Compositor frame/present scheduling. |
| Overlay/swapchain candidate | Dwm-Core `DISPLAYSURFACE_SWAPCHAINCANDIDATE`, `DISPLAYSURFACE_CANDIDATEATTRIBUTES` | `surfaceLuid`, `SrcRect*`, `DstRect*`, `ClipRect*`, `SurfaceWidth/Height` | Composition surface geometry on screen. |
| Display present | DxgKrnl `Present`, `Blit`, `PresentHistoryDetailed` | `hWindow`, `Dest.*`, `DirtyRectCount`, `VidPnSourceId`, `FlipInterval` | `Present.hWindow` links a display present back to the top-level window handle. |
| Display scanout estimate | DxgKrnl `VSyncDPC`, `VSyncDPCMultiPlane`, `MMIOFlipMultiPlaneOverlay*` | `FrameQPCTime`, `FrameNumber`, `VidPnSourceId`, dirty rects | Display refresh/flip timing. Not an external optical scanout. |

Key structural fact: the DWM composition surface is the **whole top-level
window** (one GDI backing store). The Preview is not a separate surface, so it
can only be separated from the Media panel / transport / other raster widgets
by the dirty rectangle (`DirtyRectUpdate`), not by surface identity. The
Timeline is a different native child window (Qt `QQuickView`) and therefore a
different surface, so it does not share the top-level window's GDI present.

## Live movix result (2026-09-29, non-elevated)

One bounded capture of the formal `movix` 1080p25 playback
(`integration/preview-engine` @ `4e0d9f7`) produced 676,637 events. Recorded
numbers (distilled evidence in
[`tests/tools/preview_present_attribution/gdi_dwm_attribution_2026-09-29.json`](../../../tests/tools/preview_present_attribution/gdi_dwm_attribution_2026-09-29.json)):

* The movix renderer PID's `DirtyRectUpdate` (1,179 events) and `ModifyRgn`
  (2,358) all reference one `hLogicalSurface` (`0xFFFFFFFFE11210B9`), and
  Dwm-Core `SCHEDULE_PRESENTHISTORYTOKEN_GDI` (1,176) references the same
  handle plus `hDxSharedSurface 0x80000382`. So the GDI update *is* tied to a
  logical / DX-shared surface and its region count.
* **Region separation failed in this configuration**: 1,156 / 1,179 (98.0%)
  dirty rects are the full client area `(0, 80, 2400, 1600)`. The raster
  Preview shares the top-level GDI backing store, so the Preview sub-region is
  not isolatable per frame.
* **No composition-surface bridge**: no captured event carries both the Win32k
  `hLogicalSurface`/`hDxSharedSurface` and a Dwm-Core/DxgKrnl
  `surfaceLuid`/`CompositionSurfaceLuid`/`bindId`, so the GDI surface cannot be
  deterministically bound to a composition surface or overlay flip.
* The movix DxgKrnl `Present` events (`hWindow 0x0`, dest `0,0,2400,600`) are
  the Timeline `QQuickView` child, not the Preview. `VSyncDPC` p50 6.2503 ms
  (~160 Hz) is the display estimate.
* Therefore `DirtyRectUpdate` p50 18.98 ms (~50/s) is the **whole-window GDI
  update/consumption cadence**, not a Preview frame rate.

The tool correctly reports what it found; it does not infer the missing link.

## Event/field evidence

The vocabulary above was read from real ETW captures, not from documentation:
the tool was run against non-elevated captures of the four providers on
Windows 11 26200 (2026-09-28). The captured `VSyncDPC` interval p50 was
6.2502 ms, consistent with the 160 Hz display in use, which sanity-checks the
display-layer parsing. Raw captures are git-ignored task data; only this tool
and its focused tests are durable.

## Output

`analyze.py` prints/writes JSON with `providers`, `measurement_layers`,
`target`, optional `preview_region`, and a per-event `groups` summary. Interval
statistics use nearest rank over finite samples (no gap heuristic, no dropped
stalls). The tool reports exactly the events it found and never infers a
missing link.

## Evidence boundary

* The Preview-attributed live capture is taken (2026-09-29); it establishes the
  window-level GDI surface chain and the **negative** result that the Preview
  sub-region is not separable because the app dirties the full client area.
* Cadence numbers are ETW/event spacing, never external optical scanout; a
  capture interval alone does not prove playback continuity (that comes from
  the recorded operation log).
* `DirtyRectUpdate` for a given window proves a GDI dirty rectangle was
  submitted; it does not by itself prove the pixels were composited and
  displayed. The chain must be read layer by layer.
* This tool does not change, and cannot satisfy on its own, the ADR-0011
  physical gate; it supplies a measurement layer and a documented negative
  result.

The next candidate is a region pixel capture restricted to the Preview rect
(GDI BitBlt / PrintWindow or WinRT Graphics Capture) as an explicitly bounded
visible-update sampling proxy; it needs Product/Accepted sign-off before it can
stand in for a present-interval requirement.
