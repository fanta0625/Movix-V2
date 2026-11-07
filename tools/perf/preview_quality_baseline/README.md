# Preview quality baseline

Opt-in Windows diagnostic for the **preview raster tiers** and the automatic
quality policy. It measures the production Preview frame path for every tier:
the real Rust `NativeVideoExecutor` (decode, YUV→RGB color conversion at the
tier raster, RGB24 copy, shared compositor), the real Qt bridge
(`movix.ui.qt.real_media._build_qt_frame`) and the real monitor paint step into
a viewport-sized RGB raster.

It is an observation harness, not a product path and not Product/GUI
acceptance: nothing in `src/` imports it, no threshold is encoded and it must
not be added to default pytest. Offscreen results are not physical present,
DPI, RHI or audio evidence.

## Run

From the repository root, on Windows:

```powershell
python tools/perf/preview_quality_baseline/main.py `
  --media "C:\Users\me\Videos\clip.mp4" --frames 90 --seek-frames 30
```

Defaults: the local 4K screen recording the previous Preview baselines use,
`1920x1080` and `3840x2088` canvases, 30 fps pacing, 90 playback frames and 30
seek frames per tier. The report is written to
`tests/.tmp/preview-quality-baseline/report.json` (disposable task data).

## What is measured

| Stage | Source of truth |
| --- | --- |
| `decode` | executor `stage_decode_nanos` |
| `io` | executor `stage_io_nanos` |
| `color_conversion` | executor `stage_convert_nanos` (YUV→RGB at the tier raster) |
| `rgb24_copy` | executor `stage_pack_nanos` |
| `compositor` | executor `stage_compose_nanos` |
| Qt bridge | wall time of the real `_build_qt_frame` |
| monitor paint | wall time of scaling the delivered image into the viewport raster |

Reported per tier: delivered raster and bytes, per-frame stage split, wall
p50/p95/p99/max, submit interval, over-budget count and ratio against the
Program edit-rate budget, sustained throughput, and the process RSS peak. The
`seek` section adds generation-bumping seek latency and whether the executor
delivered the new generation asynchronously (i.e. it had to cancel in-flight
work); the `pause_restore` section times one clear-tier demand at the same
Program time.

Software decoding itself does not shrink with the tier: a reduced tier converts
and composes fewer pixels, it does not decode fewer. Do not read the
`color_conversion`/`compositor`/bridge improvements as "lower decode
resolution".

## Comparing runs

Compare only the same machine, the same media file, the same canvas list, the
same `--frames`/`--seek-frames` and the same background load. The optional
`psutil` dependency is used for RSS; without it `rss_peak_mb` is `null` rather
than zero.
