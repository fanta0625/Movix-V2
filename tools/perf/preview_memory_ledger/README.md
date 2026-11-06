# Preview memory ledger

Opt-in Windows diagnostic for the **formal Workspace Program Preview memory
profile**. It drives the real `WorkspaceWindow` composition (project open, real
Play/Pause, Preview playhead seeks, Timeline zoom and scroll, project tab close,
repeated open/play/close cycles), samples this process and its children, and
writes one JSON report per run.

It is an observation harness, not a product path: nothing in `src/` imports it,
the product carries no sampling, no timer and no disk logging, and no memory
threshold is encoded. A run is regression and diagnostic evidence only — never
physical-window, DPI, present, sound or GPU-occupancy acceptance — and this tool
must not be added to default pytest.

A memory window is only evidence when the product was really playing inside it.
Every steady window therefore has to start in a verified playing state, keep
`requested_playing` true, avoid playback errors and EOS, advance the program
position at a real rate, and keep accepting new frames. A paused, ended,
stalled or frame-starved window is reported as invalid and the run fails instead
of printing a flat "plateau". When the requested observation is longer than the
Clip, the Clip is replayed explicitly and the report labels the result
**repeated playback**, never one uninterrupted pass.

## Run

From the repository root, on Windows:

```powershell
python tools/perf/preview_memory_ledger/main.py `
  --media "C:/Users/me/Videos/recording.mp4" --canvas 1920x1080
```

The default report is
`tests/.tmp/preview-memory-ledger/artifacts/latest.json`. By default the tool
re-executes itself as a child process, so the parent can confirm the process and
its children are gone after exit (`process_exit.exit`).

Options:

| Option | Meaning |
| --- | --- |
| `--media PATH` | Local video file to measure (required). |
| `--canvas WxH` | Program canvas (default `1920x1080`). |
| `--window WxH` | Workspace window size (default `1920x1080`). |
| `--play-seconds S` | Length of each verified playback window (default 30); it must fit inside the Clip. |
| `--steady-windows N` | Verified playback windows measured separately, so warm-up, allocator retention and sustained growth are separable (default 3). |
| `--play-margin-seconds S` | Distance from the Clip end at which a playback pass stops, so scheduling jitter cannot reach EOS (default 2). |
| `--stall-seconds S` | Longest tolerated window without a position or frame advance before the window is invalid (default 5). |
| `--min-progress-ratio R` | Minimum program seconds advanced per wall second for a valid window; below-realtime playback is reported, not hidden (default 0.25). |
| `--seek-rounds N` | Seek + scroll + zoom rounds in the interaction phase (default 2); each round records its own owner counters so growth with the seek count is visible. |
| `--idle-seconds S` | Length of each bounded idle window (default 8). |
| `--scan-timeout S` | Bound on waiting for the background `FULL_SCAN` (default 600). |
| `--cycles N` | Open/play/close cycles in the repeat phase (default 3). |
| `--interval S` | Sampling interval (default 0.2). |
| `--source-seconds S` | Clip length placed on the Timeline (default 60). |
| `--gpu` | Query one PDH `GPU Process Memory` counter set per phase. |
| `--native-window` | Use the platform window instead of offscreen. |
| `--no-components` | Skip the isolated per-layer component measurements. |
| `--no-memory-sampling` | Owner ledger only, no process sampling. |
| `--in-process` | Run the worker in this process (debugging only). |
| `--output PATH` | Report path. |

## Metrics (never added together)

| Report key | Windows counter | Meaning |
| --- | --- | --- |
| `ws` | Working Set (`psutil.rss`) | resident pages, shared included |
| `pws` | Private Working Set (`psutil.memory_full_info().uss`) | resident pages only this process owns |
| `priv` | Private Bytes / commit (`psutil.memory_info().private`) | private committed address space, resident or not |
| `gpu` | PDH `GPU Process Memory` | dedicated/shared GPU memory, reported separately; `measured: false` when the host has no instance for this PID |

A phase reports `peak_mb`, `first_mb`, `steady_mb` (mean of the last five
samples) and `slope_mb_per_minute` for each metric.

## Phases

| Key | What it observes |
| --- | --- |
| `1_empty_project` | application started with a real empty Project, no media |
| `2_imported_not_playing` | the 4K asset and Clip opened, first frame accepted, paused |
| `3_full_scan_playing` | continuous playback while the background `FULL_SCAN` runs |
| `4_verified_playback` | verified playback after `FULL_SCAN_READY`, split into `--steady-windows` windows with per-window memory, owner counters, actual playback progress and replay/pause time; the pass is bounded to the Clip and replayed explicitly when needed |
| `5_seek_scroll_zoom` | `--seek-rounds` rounds of twelve Preview playhead seeks, Timeline zoom in/out and horizontal scrolling, with per-round owner counters |
| `6_paused_settle` | bounded idle window after the last intent |
| `7_tab_closed` | the measured tab closed and answered Discard |
| `8_reopen_cycle_N` | open, play, close the same Project again (must not accumulate) |
| `process_exit` | final samples plus the parent's check that the process and children ended |

Each phase also records an owner ledger: live PyAV `VideoFrame` count and payload
estimate, live accepted Preview frames and raster bytes, live `QImage` count and
bytes, Preview decode-bridge counters (sessions opened, retained speculative
frames), the app accepted-frame buffer, the Timeline filmstrip caches and warm
decoders, and the shared interactive/background decode priority counters
(including `expired_leases`).

The owner ledger and the process metrics answer different questions, so they are
reported separately: a Python object census cannot attribute FFmpeg thread-frame
pools, `swscale` context or Qt raster backing stores, and those are never
asserted to be the whole difference.

## Playback continuity evidence

`4_verified_playback` does not just wait next to the Preview. Before a window is
sampled, the tool pauses, seeks to a defined position, waits for the accepted
frame at that position, clicks the real Play control, and requires the published
transport to show `requested_playing`, advancing position and a *new* frame.
While the window is sampled it polls the transport every 10 ms and records the
position, the accepted frame time, the playback status and any error. The window
is invalid — and the run fails — on:

- a paused or non-playing window start;
- an unexpected pause (`requested_playing` false), playback error or EOS;
- a stall longer than `--stall-seconds`;
- program progress below `--min-progress-ratio` of wall time;
- fewer than two accepted frames, or frame delivery below `--min-frame-ratio` of
the edit-rate frames for the advanced program time;
- a window that would reach the Clip end.

Each window reports `peak_mb`, `steady_mb`, `slope_mb_per_minute`, the owner
counters, and its `playback` facts: start/end/max position, advanced seconds,
progress ratio, distinct accepted frames, frame ratio, maximum stall, paused
seconds, transport states and first/last frame time. `notes.playback_totals`
adds the startup and explicit replay seconds, the actual programme-seconds per
wall-second rate, and how many replays actually happened. `notes.plan` is the
pre-flight estimate at realtime (`passes_at_realtime`,
`expected_replays_at_realtime`); the pass boundaries themselves are decided from
the observed position and are listed in `notes.replay_boundaries`, together with
the position and remaining Clip time at every restart.

A flat memory curve next to a paused Preview is **paused-state evidence**, not a
playback plateau: the old `after-steady-3x120s` report is kept for that purpose
(all three windows show `paused` at position ≈0.032 s, because the 120 s windows
did not fit the 60 s Clip and the previous phase had already ended it).

## Isolated components

`components.py` measures one physical decode layer per short-lived process and
reports the same three metrics as a delta from its own baseline:

```powershell
python tools/perf/preview_memory_ledger/components.py preview_session --media PATH --frames 60
python tools/perf/preview_memory_ledger/components.py full_scan --media PATH
python tools/perf/preview_memory_ledger/components.py filmstrip_decoder --media PATH --samples 2
```

`preview_session` is the production native Preview session, `full_scan` is one
background verification decode of the whole file, and `filmstrip_decoder` is one
warm Timeline sample decoder plus its samples. Components run in their own
processes so their allocations cannot pollute the phase measurements.

## Comparing two code states

Run the same command line on both states and compare the same phase keys:
the tool writes one JSON per run, so `--output` should differ. `main.py`
tolerates a working tree whose production code does not yet have a newer owner
API (for example a missing filmstrip warm-decoder bookkeeping attribute), so the
same report shape can be produced before and after a change.
