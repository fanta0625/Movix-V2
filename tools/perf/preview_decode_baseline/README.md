# Preview decode baseline

This is an opt-in Windows-only diagnostic for the current production
single-frame Preview decoder boundary. It calls
`movix.ui.qt.real_media.decode_preview_frame()` and records the time spent in
container open, seek, decode iteration, QImage conversion, display transform
and close. It does not implement another frame-selection algorithm.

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
runtime, all samples, failures and p50/p95 summaries. Metadata inspection opens
the media before sampling, so the first sample is only the first measured
decode call. The tool does not claim a cold process, OS or filesystem cache.

This report is not formal Product or GUI performance evidence. It does not
measure the Workspace queue, video drops, hard rebuffering, audio underruns,
Qt/GPU presentation, sound, physical frame pacing, DPI or RHI. Those require
the formal `movix` Windows product path and the cumulative manual/performance
checklist. No threshold is encoded, and the tool must not be added to default
pytest.
