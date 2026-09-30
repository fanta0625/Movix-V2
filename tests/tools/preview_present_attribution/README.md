# Preview present attribution evidence (2026-09-28)

Durable, reviewable evidence for the focused repair of the 2026-09-28 Preview
physical-performance sampling. The narrative, the withdrawn claims and the
remaining gate gaps live in
[`test/人工smoke/2026-09-24-preview-hard-cut.md`](../../../test/人工smoke/2026-09-24-preview-hard-cut.md);
this directory holds the raw captures, the machine summary and the
reproduction method. The analysis tool is
[`tools/perf/presentmon_cadence/`](../../../tools/perf/presentmon_cadence/).
The 2026-09-29 Preview region visible-update proxy trial is distilled here too;
its durable tool is
[`tools/perf/preview_pixel_proxy/`](../../../tools/perf/preview_pixel_proxy/README.md).

## Files

| File | Contents |
| --- | --- |
| `attribution_summary.json` | Code state, tool/native/fixture hashes, environment, phases, swapchain identity, attribution result, withdrawn claims and limitations. |
| `playback_clean_present.csv` | Clean continuous-playback PresentMon capture (667 events, 28.43 s) used for the cadence numbers. |
| `timeline_select_present.csv` | Qt Quick-only stimulus capture (29 events) used to attribute the swapchain. |
| `window_enumeration.json` | `windows.py` output: the visible top-level window and the single visible native child (the Timeline QQuickView container). |
| `cadence_analysis.json` | `analyze.py` output for the two CSVs. Regenerated after the 2026-09-28 algorithm correction: intervals are grouped per surface and only each surface's first row is excluded, so long stalls are retained; the heuristic gap segmentation is informational only. |
| `gdi_dwm_attribution_2026-09-29.json` | Distilled non-elevated ETW result: the GDI update binds to the movix window logical/DX-shared surface, but the steady-state dirty region is the whole window, so the Preview sub-region is not separable and the `hLogicalSurface`↔`surfaceLuid` bridge is missing. Analysis tool: `tools/perf/etw_composition_attribution/`. |
| `preview_pixel_proxy_2026-09-29.json` | 2026-09-29 Preview region pixel-sampling proxy feasibility trial (four runs, 79–158 Hz); method feasibility evidence, not a current-HEAD gate closure. |
| `preview_pixel_proxy_reanalysis_2026-09-29.json` | Reanalysis of the four archived raw captures with `tools/perf/preview_pixel_proxy/analyze.py`; reproduces the trial within the strict adjacent-difference convention (the trial counted the first sample as one change). |
| `preview_pixel_proxy_formal_2026-09-29.json` | Formal-agent-executed short sampling (3 runs, HEAD `723028d`, formal `movix`, 1080p25 long-GOP): playing Preview 17.7–21.3 changes/s (p50 43–49 ms); paused Preview 0 changes; Media control 0 changes in the two control runs (run1/run2; run3 sampled Preview only). Distilled from raw captures retained in git-ignored `tests/.tmp/preview-windows-closeout/`. Accepted 2026-09-29 "option 1" minimal playback evidence; stage gate meaning in [ADR-0011 Stage qualification](../../../docs/adr/0011-independent-contribution-program-preview-engine.md#stage-qualification-of-the-physical-gate-2026-09-29); does not close the strict ADR-0011 present gate. Functional audiovisual evidence is reused from the operator's 2026-09-28 confirmation of the unchanged Preview path. |

`idle` and `raster_hover` produced **0** events, so PresentMon wrote no CSV for
them; the zero counts are recorded in `attribution_summary.json`.

## What was established

The 2026-09-28 sampling (PIDs `431808`, captures
`tests/.tmp/preview-present-validation/run2/` and `run3/`) captured a single
DXGI swapchain. The prior interpretation — that this was a shared
whole-top-level-window composition swapchain covering both the Timeline and
Preview — is **withdrawn**. A follow-up run on the same HEAD (`0c016d8`) shows:

* window enumeration: one visible native rendering child at the bottom panel,
  the Timeline `QQuickView` container (`0x391050`); the Preview is a raster
  `QLabel.setPixmap` widget with no native child;
* Qt Quick-only stimulus (Timeline clip selection while Preview is paused)
  produced 29 presents on the single address; raster-only stimulus (hovering
  the transport buttons while the Quick scene is static) and idle produced 0;
* no second `SwapChainAddress` appears in any phase that produced events; the
  two zero-event phases (`idle`, `raster_hover`) do not establish a surface at
  all.

Therefore the captured swapchain is the Timeline `QQuickView` child surface.
In this configuration no captured event could be attributed to Preview, and the
clean playback capture (presents p50 38.3 ms, mean 42.7 ms, >80 ms 6/666) is the
Timeline Quick scene-update cadence, not Preview video frame presentation. It is
**not** a Preview pass/fail number, and these data cannot evaluate Preview
cadence. Whether some other Windows presentation event can cover the current Qt
raster path is **unverified**; the official PresentMon `Composed: Copy with
{GPU,CPU} GDI` `PresentMode` values describe DXGI swapchain surfaces, not a pure
GDI window blit.

## Reproduction

```powershell
# 1. Launch the formal entry on an isolated project copy (never --debug).
movix tests/.tmp/preview-present-attribution/projects/long_playback.movix.json

# 2. Attribute/measure phases with the disposable task helper
#    (window enumeration + real Win32 input + PresentMon 2.6.0).
python tests/.tmp/preview-present-attribution/windows.py --pid <render-pid>
python tests/.tmp/preview-present-attribution/attribute_capture.py --help

# 3. Summarize the captures with the durable tool.
python tools/perf/presentmon_cadence/analyze.py <capture.csv> --json-out out.json
```

Reproduction re-measures the surface; it cannot recover this run's historical
observations. The raw captures are therefore retained for review, not deleted.

## Cleanup condition

These files may be reduced only after the final integration review has accepted
the attribution and the physical-gate accounting. Until then, keep the raw
CSV/JSON evidence. Do not commit the PresentMon binary or the whole
`tests/.tmp/` task directory.

## Boundary

* `MsBetweenDisplayChange` is PresentMon's ETW display estimate, not external
  optical scanout.
* The recorded operation log, not the interval spacing alone, establishes that
  the 28.43 s playback window was continuous.
* The 2026-09-28 `run2`/`run3` captures are retained as raw observations but
  their conclusions are corrected; they are not byte-comparable with this run.
