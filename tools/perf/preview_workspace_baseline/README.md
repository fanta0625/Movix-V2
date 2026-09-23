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
the formal `movix` manual acceptance.

## Scenarios

| Name | Path | Purpose |
| --- | --- | --- |
| `A_single_long_gop` | one 1080p Long-GOP clip, 6 s | Continuous single-source playback |
| `B_hard_cut_source_switch` | two adjacent clips from two files, 0.6 s each | Hard cut and physical source switch |
| `C_seek_scrub_pause_resume` | seek burst, one continuous scrub, pause/resume | Generation discontinuity, cancel, latest-wins |
| `D_filmstrip_waveform_playback` | committed audio+video fixture | Audio-master playback with Timeline visible |
| `E_audio_only_lifecycle` | committed audio-only fixture | Metric-attribution validation (no video session) |

`gap`/`EOS` are covered by the committed fixtures inside A/B/D. Transitions and
Effects are not implemented and are not simulated.

## Metric definitions

All durations are measured with `time.perf_counter_ns()` (process monotonic
clock) at the named production boundary, stored in nanoseconds, and reported
in milliseconds as per-occurrence samples (p50/p95/max). They are **interval
values**, not cumulative sums. Counters are **cumulative over the scenario
window** unless noted as a delta of an owner counter.

| Metric | Owner boundary | Start -> end |
| --- | --- | --- |
| `session_open` | `movix.media.open_preview_video_session` | call -> container/stream ready |
| `session_seek` | `PreviewVideoSession._seek` | explicit seek/flush call -> return |
| `decode_at` | `PreviewVideoSession.decode_at` | exact-frame request -> frame returned |
| `prefetch_decode` | `_PreviewVideoDecodeThread._process_prefetch` | bounded lookahead decode call -> return |
| `rgb_convert` | `movix.media._to_decoded_frame` | RGB24 reformat call -> payload ready |
| `qimage_convert` | `real_media._video_frame_to_qimage` | `QImage` conversion call -> return |
| `display_transform` | `real_media._apply_display_transform` | transform call -> return |
| `loading_gap` | app `AVPreviewState.visual_status` (`FRAME`->`LOADING`->`FRAME`) | panel-clear state entered -> fresh `FRAME` published |
| `submit_to_worker_start` | adapter request slot -> worker `_process` entry | main-thread submit -> worker pickup |
| `worker_start_to_decode_done` | worker `_process` -> `decode_at` success | worker start -> decode finished |
| `decode_done_to_accept` | `decode_at` success -> adapter `_accepts` accept | worker decode -> main-thread accept decision |
| `accept_to_panel` | adapter accept -> `ReferencePreviewPanel.set_av_preview_frame` | accept -> panel frame update |
| `submit_to_accept` | adapter request -> adapter accept | end-to-end request -> accepted |
| `submit_to_panel` | adapter request -> panel frame update | end-to-end request -> panel |
| `play_start_to_first_frame` | panel Play click -> first `FRAME` while `requested_playing` | user Play intent -> accepted frame shown |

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

## What is not measured

`gpu_upload`, physical present interval and frame pacing, audio-device physical
latency, sound, DPI/RHI/backend and filmstrip/waveform worker activity are not
observed. `loading_gap` and every latency above are application-callback
timings: they show that the panel is told to clear, not what the display
physically showed. Offscreen results never replace the formal `movix` manual
acceptance.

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
