# Preview workspace baseline

Opt-in Windows diagnostic for the **formal Workspace Program Preview playback
chain**. It drives the real `WorkspaceWindow` composition (project open, real
Program Play/Pause controls, production seek/scrub entry points), records a
bounded set of monotonic samples at the existing production owner boundaries,
and writes a JSON report under `tests/.tmp/`. It also observes the bounded
same-source lookahead (`VideoDecoderPort.prefetch`) and the app accepted-frame
buffer peak.

It is an observation harness, not a product path and not Product/GUI
acceptance. Nothing in `src/` imports it; the default product path carries no
sampling, no timer and no disk logging. No performance threshold is encoded,
and the tool must not be added to default pytest.

The tool also samples the owning process (CPU/RSS/threads via `psutil`), the
real preview label's source-pixmap/scale/paint steps, and a one-shot Windows
PDH `GPU Engine` counter-instance query for this PID (a presence query, not a
GPU utilization or present measurement). A separate isolated microbenchmark
replays only the RGB24 -> `QImage` -> pixmap copies on a synthetic 1080p frame.
All of these are opt-in and analysis-only.

## Run

From the repository root, on Windows:

```powershell
python tools/perf/preview_workspace_baseline/main.py --scenario all
```

Single scenario (scenario names are listed below):

```powershell
python tools/perf/preview_workspace_baseline/main.py --scenario A_single_long_gop
```

The 1080p Long-GOP workload is generated on first run by the existing
`tools/perf/preview_decode_baseline/generate_fixture.py` generator, so it does
not commit a new binary. Projects are built through the public Core API and
land under `tests/.tmp/preview-workspace-baseline/` as disposable task data.
The default report is
`tests/.tmp/preview-workspace-baseline/artifacts/latest.json`; the tool
artifacts directory is also allowed. `--native` opens a native window instead
of the offscreen platform, but even a visible window is not a substitute for
the formal `movix` manual acceptance. Process resource sampling needs the
optional `psutil`; when it is absent the report records
`resources.available = false` instead of failing. On Windows, querying the
process thread count every 100 ms can contend with playback. Use
`--no-resource-sampling` for latency and buffering comparisons; this disables
CPU/RSS/thread sampling for the playback window and records the omission in
`configuration`, `resources`, and `coverage`. Compare runs only with the same
sampling setting.

## Scenarios

| Name | Path | Purpose |
| --- | --- | --- |
| `A_single_long_gop` | one 1080p Long-GOP clip, 6 s | Continuous single-source playback |
| `B_hard_cut_source_switch` | two adjacent clips from two files, 0.6 s each | Hard cut and physical source switch |
| `C_seek_scrub_pause_resume` | seek burst, one continuous scrub, pause/resume | Generation discontinuity, cancel, latest-wins |
| `D_filmstrip_waveform_playback` | committed audio+video fixture | Audio-master playback with Timeline visible |
| `E_audio_only_lifecycle` | committed audio-only fixture | Metric-attribution validation (no video session) |
| `F_multi_audio_master` | committed `multi_audio_project.movix.json` | A1+A2 audio-only independent audio contributions |
| `G_committed_two_file_hard_cut` | committed `preview_hard_cut_project.movix.json` | Session switch across two distinct committed files |

`gap`/`EOS` are covered by the committed fixtures inside A/B/D/G. Transitions
and Effects are not implemented and are not simulated.

## Frame attribution trace (opt-in)

`frame_trace.py` is a separate, opt-in companion that wraps the app owner's
existing decision points (`_sync_visual`, `_select_video_frame`,
`accept_video_frame`, `_issue_video_request`) and records, per selection and
delivery, the program position, demand time, buffered frame times, displayed
frame and resulting visual state. It classifies every `dropped_video_frames`
increment as a drop of the already-displayed stable frame, of a newer
candidate, or of an older candidate, and it counts any displayed frame whose
clip does not match the current demand (a wrong-side frame). It is
analysis-only, imports nothing into `src/`, and is not part of the baseline
report.

```powershell
python tools/perf/preview_workspace_baseline/frame_trace.py --scenario A_single_long_gop --repeats 3
```

Its purpose is attribution, not scoring: it separates a state-policy drop (a
displayed frame reclassified as late while its successor demand is still in
flight) from a genuine transport/decode late delivery and from a demand that
never arrived before the hard threshold.

## Scrub coalescing attribution (opt-in)

`scrub_coalescing.py` drives a fast forward/reverse Program scrub through the
production scrub entry points and reports how many pointer intents became how
many authoritative seeks, generations, worker cancels, accepted deliveries and
applied panel frames. It is analysis-only and is not part of the baseline
report or default pytest; offscreen results are not physical GUI evidence.

```powershell
python tools/perf/preview_workspace_baseline/scrub_coalescing.py --updates 90 --repeats 3
python tools/perf/preview_workspace_baseline/scrub_coalescing.py --updates 90 --no-coalesce
```

`--no-coalesce` is an analysis-only A/B reproduction that issues one seek per
pointer sample (the pre-coalescing behavior); it restores no product path. The
report lands under `tests/.tmp/preview-workspace-baseline/artifacts/`
(`--output`); the `tests/.tmp/` cleanup rule still applies. Rust-internal
session/seek/decode timings are `NOT-MEASURED` here and stay visible only
through the owner-boundary stages above.

## Metric definitions

All durations are measured with `time.perf_counter_ns()` (process monotonic
clock) at the named production boundary, stored in nanoseconds, and reported
in milliseconds as per-occurrence samples (p50/p95/max). They are **interval
values**, not cumulative sums. Counters are **cumulative over the scenario
window** unless noted as a delta of an owner counter.

Decode now runs inside the Rust video executor, so the Python instrumentation
only observes the app/bridge boundaries: request submission, delivery
acceptance, RGB24 -> QImage conversion, and panel presentation.  Rust-internal
session/decode timings are not sampled here; use the native diagnostic
getters (`sessions_opened`) for coarse resource observation.

| Metric | Owner boundary | Start -> end |
| --- | --- | --- |
| `qimage_convert` | `real_media._build_qt_frame` | delivery -> `QImage` ready |
| `panel_source_pixmap` | `ReferencePreviewPanel._create_preview_source_pixmap` | `QPixmap.fromImage` call -> return |
| `panel_scale` | `ReferencePreviewPanel._scale_preview_pixmap` | smooth-scale call -> return |
| `panel_apply_frame` | `ReferencePreviewPanel.set_av_preview_frame` | accepted frame -> label pixmap set |
| `loading_gap` | app `AVPreviewState.visual_status` (`FRAME`->`LOADING`->`FRAME`) | panel-clear state entered -> fresh `FRAME` published |
| `accept_to_panel` | adapter accept -> `ReferencePreviewPanel.set_av_preview_frame` | accept -> panel frame update |
| `submit_to_accept` | adapter request -> adapter accept | end-to-end request -> accepted |
| `submit_to_panel` | adapter request -> panel frame update | end-to-end request -> panel |
| `play_start_to_first_frame` | panel Play click -> first `FRAME` while `requested_playing` | user Play intent -> accepted frame shown |

Streams (interval summaries, not durations):

- `panel_paint` — Qt paint events on the real preview label. This is an
  **application-level paint cadence proxy**, never physical scanout.

Resource and microbench fields (per scenario unless noted):

- `resources` — process `cpu_percent_peak` (sum over threads; also normalized),
  `rss_peak_bytes`, `vms_peak_bytes`, `threads_peak`, sampled from a daemon
  thread every 100 ms.
- `gpu` — a one-shot PDH `GPU Engine` **counter-instance query** for this
  PID (`measurement`, `query_succeeded`, `instances`,
  `utilization_measured=False`, `present_measured=False`). An empty list
  means no matching instance existed at query time; it says nothing about GPU
  use or the presentation path.
- `microbench` (once per report) — isolated `bytes`/`QImage.copy`,
  `QPixmap.fromImage` and smooth-scale timings on a synthetic frame scaled to
  the largest panel target observed during the run.
- `peaks` — scenario maxima such as `panel_target_physical_width/height`.

Counters:

- `video_requests` — new request slots submitted to the video adapter.
- `video_prefetches` — bounded same-source lookahead demands submitted to the
  video adapter. A lookahead never establishes or extends the authoritative
  request lifecycle.
- `video_requests_deduplicated` — repeated live requests the adapter coalesced.
- `video_request_replaced` / `requests_replaced` — a newer serial superseded a
  live request (latest-wins). **Request replaced.**
- `decode_cancelled` / `requests_cancelled` — cooperative
  `PreviewVideoDecodeCancelled`. **Cooperative cancel.**
- `stale_delivery_rejected` — a delivery whose serial was no longer the live
  serial. **Stale rejection.**
- `accepted_deliveries` — deliveries accepted for the live serial.
- `sessions_opened` — physical source sessions opened (source switch cost).
- `late_video_drop` — interval delta of `AVPreviewState.dropped_video_frames`.
  **App late-video drop.**
- `buffering_entries` — transitions into `BUFFERING` (hard rebuffer / seek).
- `frame_to_loading` / `loading_to_frame` — visual-state transitions. A repeated
  pump that only refreshes the same frame is not counted.
- `diagnostics` — interval counts of new `AVPreviewState.diagnostics` codes:
  `video_worker_finished`, `audio_worker_finished`, `hard_video_rebuffer`,
  `audio_output_underrun`, `audio_clock_epoch_discontinuity`.
- `peak_buffered_video_frames` — scenario peak of the app accepted-frame
  buffer (`_video_frames`), which holds the current frame and its bounded
  lookahead.
- `peak_prefetch_frames` — scenario peak of completed lookahead frames
  retained by the decode worker (bounded to one).
- `panel_cleared_stable_frame` — how many times the **real panel**
  (`ReferencePreviewPanel.set_av_preview_state`) dropped an image that exactly
  matched the frame the app still reports as `state.frame`, i.e. the retained
  same-contribution stable frame was cleared while its successor demand was in
  flight. This is a panel-render observation, not an app counter. It is zero
  when the panel keeps the stable frame and only replaces it on a new accepted
  frame.
- `panel_frames_applied` — accepted frames the real panel actually rendered
  (`set_av_preview_frame` returned True). It shows the visible image advances
  even when the coordinator retains the previous one.
- `panel_frame_state_samples` — `set_av_preview_state` calls with
  `visual_status == FRAME` and a non-null `state.frame`; the denominator that
  shows how much of the run was in a frame state.

## What is not measured

`gpu_upload`, physical present interval, physical frame pacing, DPI/RHI
backend, audio-device physical latency, sound and filmstrip/waveform worker
activity are not observed. The `panel_paint` stream is an application paint
cadence proxy: it shows that the label repainted, not what the display
physically scanned out. `loading_gap` and every latency above are
application-callback timings. Offscreen results never replace the formal
`movix` manual acceptance. No GPU utilization percentage or present timing is
reported: the `gpu` field is only a counter-instance presence query.

## Measured baseline (2026-09-25)

Single-machine, warm-cache observation on the physical Windows console. It is
evidence, not a threshold or a Product guarantee. The raw reports live under
`tests/.tmp/preview-perf-physical-baseline/` (disposable; regenerate with the
commands below).

| Item | Value |
| --- | --- |
| Branch / HEAD | `integration/preview-engine` @ `3aaca4f` (集成未完成，不得合并或发布) |
| OS / CPU | Windows 11 10.0.26200, AMD64 Family 25 Model 33, 12 logical CPUs |
| Display | P275MV, 1920x1080 logical, DPR 2.0 (3840x2160 physical), 160 Hz |
| Audio out (default) | `扬声器 (USB2.0 Device)` |
| PyAV / FFmpeg | PyAV 17.1.0, FFmpeg 8.0 libs (libavcodec 62.28.101) |
| Native provider | BtbN FFmpeg 8.1 LGPL shared + `ffmpeg-next` 8.1.0 (`native/README.md`) |
| Cache | warm; OS filesystem cache was not flushed (no elevation) |

```
python tools/perf/preview_workspace_baseline/main.py --native --repeats 3
python tools/perf/preview_workspace_baseline/main.py --native --repeats 1 --scenario <NAME>   # x3 each
python tools/perf/preview_decode_baseline/main.py --media <long_gop> --samples 64 --pattern both
```

All durations are ms; ranges are min-max across 3 isolated repeats. `A`/`B`/`C`
use the generated 1920x1080 25 fps Long-GOP fixture
(`e38a223be255be9661f4ff5b443013e29521f7513da2f88fb4d023b58d5076a2`). `D`, `G`
use 160x96 committed fixtures; `E`/`F` carry no video.

| Scenario | qimage_convert | panel_source_pixmap | panel_scale | panel_apply_frame | submit_to_accept p50 | submit_to_accept p95 | loading_gap p50 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `A_single_long_gop` | 1.16-1.55 | 0.59-0.62 | 0.68-0.75 | 1.36-1.44 | 11.8-13.3 | 32.7-39.5 | 7.9-10.1 |
| `B_hard_cut_source_switch` | 1.25-2.08 | 0.66-0.78 | 0.68-0.72 | 1.50-1.57 | 10.7-13.6 | 42.3-44.8 | 5.0-7.6 |
| `C_seek_scrub_pause_resume` | 1.39-2.17 | 0.61-0.77 | 0.74-0.75 | 1.45-1.54 | 22.0-28.7 | 87.5-106.5 | 23.8-28.4 |
| `D_filmstrip_waveform_playback` | 0.07 | 0.011-0.012 | 1.20-1.22 | 1.25-1.28 | 2.5-3.0 | 41.6-122.2 | 2.4-8.2 |
| `G_committed_two_file_hard_cut` | 0.07 | 0.012-0.013 | 1.20-1.25 | 1.28-1.34 | 2.0-8.6 | 25.6-43.4 | 1.5-7.9 |

| Scenario | late_video_drop | buffering_entries | sessions_opened | panel_paint p50 | panel_paint p95 | CPU peak % | RSS peak MB | clock |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `A_single_long_gop` | 111-115 | 0 | 1 | 35.8-36.0 | 57.0-59.9 | 225-427 | 406-417 | monotonic |
| `B_hard_cut_source_switch` | 21-24 | 0 | 2 | 35.3-38.8 | 53.6-59.5 | 200-357 | 450-461 | monotonic |
| `C_seek_scrub_pause_resume` | 8-10 | 10-11 | 1 | 33.0-33.4 | 93.9-111.5 | 244-446 | 400-413 | monotonic |
| `D_filmstrip_waveform_playback` | 29-37 | 1-3 | 1 | 29.8-31.4 | 131.7-147.5 | 144-160 | 321-322 | audio_device |
| `E_audio_only_lifecycle` | 0 | 1 | - | 23.2-23.4 | 48.2-50.5 | 132-184 | 297-305 | audio_device |
| `F_multi_audio_master` | 0 | 1 | - | 24.0-24.2 | 54.4-54.9 | 147-167 | 306-307 | audio_device |
| `G_committed_two_file_hard_cut` | 17-19 | 0 | 2 | 25.2-26.3 | 46.4-47.1 | 128-149 | 308-309 | monotonic |

Hard-cut details: `B` opened 2 sessions and promoted the cut prewarm once on
every repeat; `G` opened 2 sessions and promoted once on 2 of 3 repeats.
Audio underruns: `0` for `E`/`F`, `2/1/0` for `D`. `frame_to_loading` tracks
`late_video_drop` exactly on the video scenarios.

Isolated microbenchmark (once per report; `A` target 896x696 physical):
`bytes_copy` p50 ~0.001 (no copy: `bytes(bytes)` returns the same object),
`qimage_wrap_copy` p50 0.29 / p95 0.83, `qpixmap_from_image` p50 0.53 / p95
1.28, `pixmap_smooth_scale` (1920x1080 -> 896x696) p50 ~0.65 / p95 0.83-0.92.

Decode floor (`preview_decode_baseline`, 1080p Long-GOP, 64 samples/run):
sequential `decode_at` total p50 4.09/4.34/4.60, p95 5.89/6.45/6.43; seek
`decode_at` total p50 37.99/33.17/34.76, p95 80.78/73.01/73.54.

Attribution:

- Per-frame request->accept for 1080p is p50 ~12 ms (p95 33-40 ms). Isolated
  `decode_at` ~4.3 ms plus `qimage_convert` ~1.2-1.5 ms account for ~5.6 ms;
  the remaining ~6 ms is request/worker scheduling and the worker->GUI handoff
  and is not separately instrumented. This is the dominant p50 cost.
- The RGB24->`QImage` copy itself is ~0.3 ms (one 6.2 MB memcpy). Qt image
  preparation (`QPixmap.fromImage` ~0.5 ms + smooth scale ~0.65 ms) is
  ~1.2-1.4 ms on the GUI thread. Together ~1.5-1.7 ms, about 12% of the p50
  frame latency. It is real but secondary at 25 fps 1080p.
- Seek/scrub is latency-bound: `submit_to_accept` p50 22-29 ms, p95 up to
  107 ms, with 10-11 buffering entries, matching the ~35 ms isolated seek.
- Steady 1080p marks nearly every displayed frame late (`late_video_drop` ==
  `frame_to_loading`, 111-115 of ~132 requests) and publishes a LOADING state
  of ~8-10 ms between frames. `panel_paint` p50 stays ~36 ms (~one repaint per
  source frame), so this is an app-level late-drop/loading classification from
  the soft-sync tolerance equalling the 25 fps frame interval; the data do not
  by themselves prove visible flicker.
- The one-shot PDH `GPU Engine` query matched no instance for this PID at
  query time; no GPU utilization or present measurement is claimed, and the
  result does not identify the presentation path.
- Audio prefill is not the current bottleneck at these loads (underruns 0 for
  `E`/`F`), but the fixtures are short and low-contribution.

Next-step priority: (1) task contention/scheduling between authoritative and
speculative decode on the single worker plus the worker->GUI handoff;
(2) decode, especially the ~35 ms seek/scrub path; (3) decide the intended
late-drop/loading tolerance instead of treating it as throughput;
(4) Qt image preparation / possible zero-copy upload (real but ~1.5 ms/frame);
(5) audio prefill, only after a heavier multi-contribution load shows
underrun; (6) physical present interval stays unmeasured (this tool has no
physical-present path and did not probe host present tooling) and must not
drive a rendering-path choice by guesswork.

Caveats: running every scenario in one process is order-sensitive (later
repeats drifted upward); the ranges above come from isolated processes, and
one `A` repeat reached 427% CPU (~4.3 of 12 logical cores). The 1080p fixture
is a low-complexity synthetic workload. No physical present, DPI/RHI backend or
sound measurement is included.

### Post-fix steady-state observation (2026-09-25, current branch)

The attribution trace showed that on 3aaca4f every `A_single_long_gop` drop
was a drop of the **already-displayed** stable frame: the frame's lag crossed
the one-frame soft tolerance at the instant the next demand was submitted,
before the successor (typically delivered 5-20 ms later, well inside the 40 ms
frame budget) arrived. `_select_video_frame` therefore cleared a fresh,
correct-side frame on every boundary. After the app-owner fix (retain the
displayed stable frame while a successor is pending; still drop a genuinely
late delivery and still rebuffer at the hard threshold), the same fixture,
machine and offscreen configuration gave `late_video_drop = 0`,
`frame_to_loading = 0` and unchanged frame advance for `A` and `B` (3 repeats
each), with `submit_to_accept` p50 unchanged (8.4-11.2 ms). CPU/RSS peaks
remained noisy across in-process repeats and are not claimed as an
improvement. The table above is preserved as the pre-fix historical baseline.

### Post-fix panel observation (2026-09-26, current branch)

With the app owner retaining the stable frame, the real panel still cleared it,
because `_qt_av_frame_matches_state` required the Qt frame's stored request to
equal the *current* demand. The panel now keeps the exact previously accepted
frame while the current demand belongs to the same contribution (generation,
Clip, asset, stream, media target, binding, observation revision, display
transform) and still replaces it with the new authoritative frame. Same
fixture/machine/offscreen, 3 repeats, `--scenario
A_single_long_gop,B_hard_cut_source_switch`:

| Scenario | `late_video_drop` | `panel_cleared_stable_frame` | `panel_frames_applied` | `frame_to_loading` |
| --- | --- | --- | --- | --- |
| A, retained only (pre-fix panel) | 0/0/0 | 133/105/119 | 134/106/120 | 0/0/0 |
| A, panel fix | 0/0/0 | 0/0/0 | 128/133/137 | 0/0/0 |
| B, retained only (pre-fix panel) | 0/0/0 | 24/13/26 | 26/14/28 | 1/1/1 |
| B, panel fix | 0/0/0 | 0/0/0 | 25/21/27 | 1/1/1 |

The pre-fix-panel rows were produced with the previous matcher injected by a
throwaway wrapper (analysis only); `src/` never contained two matchers. The
app `late_video_drop` is already 0 in both rows because the coordinator fix
from the previous batch is in the working tree; the panel metric is what this
observation separates. Offscreen only: these are callback renders, not physical
scanout, sound or DPI/RHI evidence.

## Limits and honesty

- The tool's only timer paces scenario intents and ends the sampling window;
  the product's own 5 ms pump timer remains the single playback scheduler.
- Measurements wrap existing production callables and restore them on exit;
  no wrapper is bound into a Qt signal connection, so stopping sampling during
  a live runtime cannot break the product.
- `close()` clears every sample and reference; late worker callbacks are
  no-ops. The stage and request lists are capacity-bounded and mark
  `truncated` when a bound is hit.
- The run does not claim a cold OS filesystem cache, and the offscreen event
  loop can delay the worker->Qt handoff; compare scenarios within one machine
  and report the environment from the artifact.
- The 1080p Long-GOP fixture is a low-complexity generated workload: it exposes
  structural per-frame cost, not typical camera-detail decode cost.
