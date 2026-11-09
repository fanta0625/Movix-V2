# Preview A/V cadence probe

Opt-in measurement of the Program Preview cadence under each master clock, and
of the GUI cost that decides how often the master clock can be observed.

```powershell
python tools/perf/preview_av_cadence/main.py --tag steady-120 --start 120
python tools/perf/preview_av_cadence/main.py --tag video-120 --start 120 --no-audio
python tools/perf/preview_av_cadence/main.py --tag steady-220 --start 220 --seconds 20
python tools/perf/preview_av_cadence/main.py --tag phases --start 120 --phases
python tools/perf/preview_av_cadence/main.py --tag native --start 120 --native
python tools/perf/preview_av_cadence/main.py --tag turns --start 120 --turns
python tools/perf/preview_av_cadence/main.py --tag follow --start 120 --follow
python tools/perf/preview_av_cadence/main.py --tag zoomed --start 120 --zoom-in 8
python tools/perf/preview_av_cadence/main.py --tag no-panel --start 120 --cut panel
```

The tool builds one Project from the real 3840×2088 / 30 fps screen recording
through the public `movix.media` API, opens it through the formal
`WorkspaceWindow`, drives the formal Program transport with the semantic
`WorkspaceDriver`, fixes one manual raster tier for the measured window
(`--quality`, default `full`), and writes `tests/.tmp/preview-av-cadence/
cadence-<tag>.json`.

It needs the real material and a verified proxy cache for it (default
`tests/.tmp/proxy-policy/perf/proxies`, the same cache the real-media Qt tests
use). Nothing in `src/` imports this tool; the default product path carries no
sampling, timer or disk logging, and the tool is not part of pytest.

`cadence_metrics.py` holds the pure metrics (currently the no-new-frame delivery
gaps) so they can be verified deterministically in
`tests/tools/test_preview_av_cadence_metrics.py` without Qt or real media.

## Scenarios

Four scenarios need to be told apart, because they have different owners:

| Scenario | How to arrange it |
| --- | --- |
| Playing inside a stable viewport (no follow) | default; `--start` keeps the playhead inside the canvas |
| Playhead crosses the trigger, follow auto-pans | `--follow` (or `--zoom-in N`) zooms with real `Ctrl`+wheel events first, so playback reaches the `TE-REQ-039A` 75% trigger inside the measured window |
| Timeline/waveform resources still arriving | measure from a cold project (no warm-up seek) and read `resources.window_start` |
| Steady state after the resources are ready | warm-up seek plus `resources.window_start` already `ready` |

`--zoom-in` / `--zoom-out` are real `Ctrl`+wheel steps over the Timeline canvas,
never a direct viewport assignment, so the ruler density, the visible window and
the follow trigger all come from the product path.

## What it measures

All timestamps are `time.monotonic()` / `time.perf_counter()` samples at
existing production boundaries; intervals are per-occurrence values, never
cumulative sums.

| Field | Meaning |
| --- | --- |
| `frames_shown` / `shown_cadence_fps` / `frame_interval_ms` | distinct accepted Program frames that reached the monitor state, and their wall interval percentiles |
| `frame_gap_over_66_7ms` / `frame_gap_over_33_3ms` | how many adjacent displayed-frame intervals exceeded one or two 30 fps frame budgets |
| `no_frame_delivery` | application-level intervals without a new accepted frame: `first_frame_gap_ms` (window start → first frame), `internal_gap_max_ms` (adjacent frames), `last_frame_gap_ms` (final frame → window end) and `longest_gap_without_new_frame_ms` (the largest of them). A window without any frame reports the whole window; one with a single frame reports both edges. This is new-frame *delivery* into the monitor state, not the physical present interval of the display |
| `pumps` / `pump_interval_ms` / `pump_cost_ms` | scheduler wakeups of `AVPreviewCoordinator.pump`, their spacing and their own cost |
| `heartbeat_interval_ms` | a 1 ms probe timer: how responsive the GUI event loop was |
| `main_thread_cpu_ratio` | main-thread CPU share inside the measured window |
| `audio_observations` / `processed_step_ms` | raw device `processed_duration` readings and their granularity |
| `video_time_step_histogram` | how many Program frames the accepted position crossed per wakeup (`0`, `1`, `2`…) |
| `resolve_visual_calls` / `resolve_visual_same_identity` | Program projections per wakeup, and how many reproduced the previous demand |
| `demands_issued` / `skipped_video_demands` / `late_video_frames` / `dropped_video_frames` / `device_epoch` | issued demands versus decimated, late and rejected deliveries, and audio-clock rebuilds |
| `gui_ms_per_s` / `gui_calls` / `gui_max_ms` | per-owner GUI cost, call count and worst call inside the window |
| `gui_nesting` | which reported owner contains which; the per-owner costs are inclusive, so they must never be summed |
| `resources.window_start` / `resources.window_end` | Timeline resource visuals, filmstrip sample states, waveform ready/total cells, plan presence and the actual proxy mode per Asset |
| `follow` | started pans, accepted viewport proposals and where the accepted playhead sat inside the visible canvas |
| `turns` | `--turns`: GUI event-loop turn intervals, how many turns exceeded one/two frame budgets, and which receiver/event owned each turn |

`turns.turn_owner_ms_per_s` is the wall interval that elapsed *after* one event
delivery and *before* the next one, keyed by the previous receiver and event
type. It says who owned that turn; it is **not** that handler's own computation,
because waiting, re-entrancy, layout flushes and rendering boundaries are all
inside the interval. (The earlier field name `event_handler_*` invited exactly
that misreading.)

`--cut` (and its aliases `--no-transport` / `--no-panel`) removes one GUI
consumer **after** the warm-up so its share of the turn cost stays visible. It
is attribution only and never describes a product configuration; earlier
versions replaced the callback before the runtime captured it, which silently
did nothing.

`--phases` adds one playing seek and one pause/seek/resume window after the
measured start window, and reports the phase boundaries in `phase_marks` so the
same event log can be split per phase.

## Evidence boundary

`--native` only switches the Qt platform plugin. Neither mode is physical
present, swap interval, DPI, RHI, GPU or sound evidence, and neither is the
formal `movix` acceptance. Offscreen adds the software Qt Quick/paint cost of
the whole Workspace and therefore reports a lower cadence than the Windows
platform plugin for the same code; compare runs only within the same plugin.

When a cadence number is used for a conclusion, define the run acceptance
condition **before** running, and make it independent of this tool: record the
OS-reported total CPU of the machine in a separate process before and after each
run, interleave A/B pairs, and keep every sample (qualified and rejected) in the
report. Do not select samples with a probe metric such as `pump_interval_ms`:
that metric is itself what these changes move.
