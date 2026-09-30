# Preview region pixel-proxy (visible-update sampling cadence)

Opt-in Windows diagnostic under `tools/perf/`. Nothing in `src/` imports it,
the product path carries no sampling, and it is not part of the default test
run. It produces the **first-product-prototype minimal Preview physical
playback evidence** accepted on 2026-09-29: the *region-level visible update
cadence* of a fixed Preview screen rectangle. The accepted meaning, scope and
the strict follow-up items are recorded in
[`docs/app/AV_PREVIEW_COORDINATION_V0_1.md` §27.5](../../../docs/app/AV_PREVIEW_COORDINATION_V0_1.md#275-首个生产闭环集成未完成不得合并或发布).

## What it measures — and what it does not

It samples a **fixed screen rectangle** from the desktop DC
(`GetDC(NULL)` + `StretchBlt` into a small DIB section) as fast as a bounded
loop allows, stores a cheap signature per sample, and reports the rate at
which the rectangle's **post-composition visible pixels** change between
adjacent samples.

It measures the rate at which the Preview region's visible pixels change.
It does **not** measure and must not be named:

* Preview present interval / Preview FPS;
* DWM cadence or a DWM surface-specific present interval;
* application-internal frame count or a video frame count;
* external optical scanout, absolute refresh rate, or end-to-end latency;
* a strict per-frame delivery guarantee.

Two adjacent identical signatures mean the sampled pixels did not change; they
do **not** mean that no frame was submitted or presented. A frame redrawn with
identical pixels is not counted. Temporal resolution is the achieved sample
interval (e.g. ±6.3 ms at 158 Hz, ±12.6 ms at 79 Hz).

## Method

1. The operator derives the Preview stage's screen rectangle, records its
   window-relative origin and the DPI/scaling condition, and keeps the window
   fixed for the whole capture.
2. `sample.py` takes a baseline "paused" phase, drives one real Play click,
   then takes a "playing" phase, sampling both the Preview rectangle and an
   optional static control rectangle (e.g. the Media panel).
3. `analyze.py` turns the raw capture into a report with the sampling facts,
   the per-region change statistics and the explicit measurement boundaries.

## Formal Windows console short-sampling runbook

Run this on a local Windows desktop console (not SSH/offscreen). The visible
window and the real picture/sound are the human evidence; this tool is the
bounded measurement.

### Before sampling

1. Prepare an **independent, task-local project copy**. Do not touch a user
   project with unsaved work, and do not overwrite the protected files
   `movix-debug.log` or `test/测试用/test02.movix`.
2. Launch the **formal** entry (never `tests/`/`examples/`/a harness, never
   `--debug`):

   ```powershell
   movix <task-local-project-copy>
   ```

3. Fix the display/window: do **not** move, resize, minimize or occlude the
   window, and keep the display and DPI/scaling fixed for the whole capture.
4. Record the target identity: the renderer PID and the top-level HWND.
5. Derive the Preview stage screen rectangle `L,T,R,B` at the current DPI, and
   write down where it came from (window rect + window-relative Preview rect).
   Confirm from a full-resolution screenshot that it bounds the video plus its
   pillarbox bars.
6. Confirm the window is visible, not minimized, and not covered.

### Sampling

```powershell
python tools/perf/preview_pixel_proxy/sample.py ^
    --main-hwnd 0x00120ABC ^
    --pid 12345 ^
    --preview-rect 1516,504,2956,798 ^
    --control-rect 760,470,1400,860 ^
    --preview-region-source "window(720,212)+window-rect(796,292,2236,586)" ^
    --play-x 1502 --play-y 1020 ^
    --park-x 120 --park-y 1000 ^
    --paused-seconds 3 --playing-seconds 22 ^
    --code-state <git rev-parse HEAD> ^
    --raw-out <task>/pixel_raw.json --report-out <task>/pixel_report.json
```

The script takes the paused baseline, clicks Play once, optionally parks the
cursor away from the window, and takes the playing phase. It refuses to sample
a hidden/minimized window and records that refusal.

Re-analyze an existing raw capture without re-sampling:

```powershell
python tools/perf/preview_pixel_proxy/analyze.py <task>/pixel_raw.json `
    --code-state <git rev-parse HEAD> --json-out <task>/pixel_report.json
```

### After sampling

* Record: sampling start/end UTC, actual sample counts and effective Hz,
  Preview change count and rate, change-interval count/p50/p95/max, the
  static-phase statistics, and the control-region statistics.
* Ask the user to confirm what they saw and heard: the real picture, playback
  completeness, sound, and subjective A/V sync.
* Close only this task's `movix` instance. Do not stop other ETW sessions and
  do not change services, user groups, persistent environment or production
  configuration.

### Reporting template

Separate, and do not merge:

1. the tool ran and sampled successfully (counts/Hz/rects/DPI);
2. region changes were observed, with the cadence statistics;
3. whether the control region stayed stable;
4. the user's confirmation of real picture/sound/A-V sync;
5. what the agent did **not** independently see or hear.

Report the numbers as a bounded visible-update cadence and never as a
present interval or a pass/fail SLA.

## Output

`sample.py` writes the raw capture (`--raw-out`) and, if asked, the report
(`--report-out`). `analyze.py` writes the same report from a raw capture. The
report contains:

* `tool`, `tool_version`, `code_state`;
* `sampling_start_utc`, `sampling_end_utc`;
* `windows` (HWND, window rect, DPI/DPR, visible/minimized/foreground) and
  `dpi_condition` (DPI, DPR, display scaling);
* `regions` (screen rect, region source, downsample target size);
* `target_hz` and, per phase, `samples`, `effective_hz`, `span_ms`,
  `valid_samples`, `sample_failures`, `distinct_signatures`, `change_events`,
  `change_hz`, the adjacent-sample `sample_interval` stats and the
  change-to-change `interval` stats (count/mean/min/p50/p95/p99/max);
* `semantics`, `measurement_boundaries` and `known_perturbations`;
* `errors` (sampling failure, window not visible, invalid region, permission).

Interval quantiles use nearest rank over finite samples; `None` samples are
counted as failures and never compared. The `sample_interval` stats describe
the achieved sampling cadence (its resolution bound and jitter); the `interval`
stats describe the spacing between consecutive visible changes.

## Evidence

The 2026-09-29 non-elevated feasibility trial (four rounds, 79–158 Hz) is
distilled in
[`tests/tools/preview_present_attribution/preview_pixel_proxy_2026-09-29.json`](../../../tests/tools/preview_present_attribution/preview_pixel_proxy_2026-09-29.json).
Running this tool over those archived raw captures reproduces them within the
strict adjacent-difference convention (the trial counted the first sample as
one change; this tool does not), archived as
[`preview_pixel_proxy_reanalysis_2026-09-29.json`](../../../tests/tools/preview_present_attribution/preview_pixel_proxy_reanalysis_2026-09-29.json):

| Run | Playing Preview | Static Preview | Media control |
| --- | --- | --- | --- |
| run/run2/run3 (79 Hz) | 521–532 changes ≈ 23.7–24.2/s, p50 ≈ 37.85 ms | 0 changes | 0 changes (single signature) |
| run4 (158 Hz) | 512 changes ≈ 23.3/s, p50 43.18 ms, p95 62.42 ms, max 149.32 ms | 3 changes in 3 s | not sampled |

The four rounds are **method feasibility evidence**, not a current-HEAD gate
closure. The trial's window-level ETW `DirtyRectUpdate` cadence (~50/s,
[`tools/perf/etw_composition_attribution/`](../etw_composition_attribution/README.md))
overstates the Preview region's visible update rate by about 2×; the two are
different measurement layers and must not be conflated.

## Formal Windows console short sampling (2026-09-29, HEAD `723028d`)

This tool (not the disposable trial script) was run three times on the
**formal** `movix` entry on a local Windows console (console session 1, not
SSH; 1920×1080 logical / DPI 192, 200%; native `.pyd` SHA-256 `725574…`
rebuilt 2026-09-28, native source unchanged since), against a task-local copy
of the 1080p25 long-GOP fixture (media SHA-256 `e38a223b…`, 36 s, 25 fps),
window `2400×1640 @ (720,212)`. The sampled Preview rectangle contained 100%
of the fixture's video pixels (the rest is the panel background). Distilled
evidence:
[`tests/tools/preview_present_attribution/preview_pixel_proxy_formal_2026-09-29.json`](../../../tests/tools/preview_present_attribution/preview_pixel_proxy_formal_2026-09-29.json).

| Run | Preview + control | target/achieved Hz | Preview changes / 22 s | Preview rate | interval p50 / p95 / max | Paused Preview | Control |
| --- | --- | --- | --- | --- | --- | --- | --- |
| run1 | yes | 200 / 71.4 | 390 | 17.7 /s | 49.0 / 106.8 / 294.1 ms | 0 | 0 |
| run2 | yes | 200 / 76.7 | 445 | 20.2 /s | 48.6 / 81.6 / 192.9 ms | 0 | 0 |
| run3 | preview only | 200 / 153.8 | 469 | 21.3 /s | 43.4 / 80.7 / 225.1 ms | 0 | not sampled |

Every run recorded **0** changes in the paused Preview phase; the runs that
sampled the Media control rectangle (run1 and run2) recorded **0** changes
there through playback, and run3 sampled the Preview rectangle only. No sample
failures. This is the accepted 2026-09-29 "option 1" minimal Preview playback
evidence
([`docs/app/AV_PREVIEW_COORDINATION_V0_1.md` §27.5](../../../docs/app/AV_PREVIEW_COORDINATION_V0_1.md#275-首个生产闭环集成未完成不得合并或发布));
it does not close the strict ADR-0011 present-interval gate. The stage-scoped
gate meaning (what is discharged, what is deferred, the reopen condition and
the first-milestone-vs-merge distinction) is owned by
[ADR-0011 `Stage qualification`](../../../docs/adr/0011-independent-contribution-program-preview-engine.md#stage-qualification-of-the-physical-gate-2026-09-29).

The formal cadence (17.7–21.3/s, p50 43–49 ms) is somewhat lower and
longer-tailed than the `4e0d9f7` feasibility trial (23.3–24.2/s, p50
37.9–43.2 ms) while the median interval is close. The proxy is content- and
condition-sensitive; this is **not** sufficient to attribute a product frame
drop, and ~24/s was never a 25 fps SLA. The agent launched the formal entry,
drove one real Play click and read the sampled pixels; the agent did **not**
independently see the picture or hear the sound, but the functional audiovisual
evidence is **reused** from the operator's 2026-09-28 confirmation of the
unchanged Preview path (no Preview code or native change since `0c016d8`, the
same native `.pyd` SHA-256 and the same machine/display/DPI/audio device). This
round's fixture is video-only, so no new sound/A-V-sync claim is made.

## Boundaries

* This is a bounded sampling proxy; it cannot resolve changes faster than the
  sample interval and cannot stand in for a present interval.
* The rectangle is fixed in screen coordinates; window move, resize, DPI or
  layout change, or occlusion invalidates it.
* GDI screen readback captures post-composition pixels; it cannot separate the
  app's GDI submission from DWM composition.
* GDI screen readback consumes ordinary CPU and can perturb the observed app;
  the achieved sample rate is reported per phase.
* It never elevates and never injects into the target process.
* The strict surface/present/scanout research and the ADR-0011 physical gate
  remain open; this proxy does not close or replace them.
