# Preview A/V cadence probe

Opt-in measurement of the Program Preview cadence under each master clock, and
of the GUI cost that decides how often the master clock can be observed.

```powershell
python tools/perf/preview_av_cadence/main.py --tag steady-120 --start 120
python tools/perf/preview_av_cadence/main.py --tag video-120 --start 120 --no-audio
python tools/perf/preview_av_cadence/main.py --tag steady-220 --start 220 --seconds 20
python tools/perf/preview_av_cadence/main.py --tag phases --start 120 --phases
python tools/perf/preview_av_cadence/main.py --tag native --start 120 --native
python tools/perf/preview_av_cadence/main.py --tag no-panel --start 120 --no-panel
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

## What it measures

All timestamps are `time.monotonic()` / `time.perf_counter()` samples at
existing production boundaries; intervals are per-occurrence values, never
cumulative sums.

| Field | Meaning |
| --- | --- |
| `frames_shown` / `shown_cadence_fps` / `frame_interval_ms` | distinct accepted Program frames that reached the monitor state, and their wall interval percentiles |
| `pumps` / `pump_interval_ms` / `pump_cost_ms` | scheduler wakeups of `AVPreviewCoordinator.pump`, their spacing and their own cost |
| `heartbeat_interval_ms` | a 1 ms probe timer: how responsive the GUI event loop was |
| `main_thread_cpu_ratio` | main-thread CPU share inside the measured window |
| `audio_observations` / `processed_step_ms` | raw device `processed_duration` readings and their granularity |
| `video_time_step_histogram` | how many Program frames the accepted position crossed per wakeup (`0`, `1`, `2`…) |
| `resolve_visual_calls` / `resolve_visual_same_identity` | Program projections per wakeup, and how many reproduced the previous demand |
| `demands_issued` / `skipped_video_demands` / `late_video_frames` / `dropped_video_frames` | issued demands versus decimated, late and rejected deliveries |
| `gui_ms_per_s` / `gui_calls` / `gui_max_ms` | per-owner GUI cost, call count and worst call inside the window |

`--no-transport` and `--no-panel` are attribution-only cut-offs: they remove one
GUI consumer to show how much of the cadence limit that consumer owns. They
never describe a product configuration.

`--phases` adds one playing seek and one pause/seek/resume window after the
measured start window, and reports the phase boundaries in `phase_marks` so the
same event log can be split per phase.

## Evidence boundary

`--native` only switches the Qt platform plugin. Neither mode is physical
present, swap interval, DPI, RHI, GPU or sound evidence, and neither is the
formal `movix` acceptance. Offscreen adds the software Qt Quick/paint cost of
the whole Workspace and therefore reports a lower cadence than the Windows
platform plugin for the same code; compare runs only within the same plugin.
