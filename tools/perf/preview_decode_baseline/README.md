# Preview decode baseline

This is an opt-in Windows-only diagnostic for the current production Preview
decoder boundary. It opens one `movix.media.open_preview_video_session()` per
pattern, decodes each sample through `PreviewVideoSession.decode_at()` and
reuses `movix.ui.qt.real_media` conversion/transform helpers. It records the
time spent in container open, seek, decode iteration, QImage conversion,
display transform and close, plus the single-session open/close and
seek/decode counts. It does not implement another frame-selection algorithm.

Production video decode now runs inside the Rust `NativeVideoExecutor`, so the
Python `av.open`/`seek`/`decode` wrappers this tool installs no longer
intercept the live path. Those stages are therefore reported as **not
captured** (`coverage.not_captured`, and `captured: false` with null
percentiles per stage); the zero call count is never a zero-duration
measurement. The Python boundary, total decode-call cost and conversion stages
still fire and remain measured; session `seek_count`/`decoded_frame_count` are
the Rust session's own counters.

Generate the private deterministic workload from the repository root:

```powershell
python tools/perf/preview_decode_baseline/generate_fixture.py
```

The generated file is 1920x1080, 25 fps, six seconds, H.264 with a 50-frame
GOP and two B-frames. Its synthetic flat frames are deliberately low
complexity: the workload exposes structural open/seek/decode/conversion cost,
but it does not represent typical camera-detail decode cost. It is disposable
task data under `tests/.tmp/`; it is not a committed media fixture or
codec-quality sample.

Run the baseline:

```powershell
python tools/perf/preview_decode_baseline/main.py --samples 32 --pattern both
```

An explicit local media file and video stream can also be measured:

```powershell
python tools/perf/preview_decode_baseline/main.py `
  --media D:/media/example.mp4 `
  --stream-index 0 `
  --samples 32 `
  --output tests/.tmp/preview-decode-baseline/artifacts/example.json
```

The JSON report records the media hash, stream properties, Python/PyAV/FFmpeg
runtime, all samples, failures and p50/p95 summaries. The `sequential` pattern
keeps one session open across every sample, so `open`/`close` are measured
once per session instead of once per frame; the `seek` pattern jumps between
anchors on that same session and only pays the explicit seek/flush cost. Metadata inspection opens
the media before sampling, so the first sample is only the first measured
decode call. The tool does not claim a cold process, OS or filesystem cache.

This report is not formal Product or GUI performance evidence. It does not
measure the Workspace queue, video drops, hard rebuffering, audio underruns,
Qt/GPU presentation, sound, physical frame pacing, DPI or RHI. Those require
the formal `movix` Windows product path and the cumulative manual/performance
checklist. No threshold is encoded, and the tool must not be added to default
pytest.
