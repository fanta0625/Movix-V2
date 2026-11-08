# 4K Preview / Seek / Timeline interaction baseline

Opt-in evidence for the 2026-11-08 interaction round. It measures the real
production owners in `movix.media` (no Qt, no thresholds, no product imports):

* quick import index and the first Preview frame;
* cold long-GOP seeks versus revisiting an already decoded region through
  `PreviewFrameCache` (hit rate, bytes, frames);
* that a live `BackgroundDecodePause` stops the physical `FULL_SCAN` and that
  releasing it resumes the same scan;
* Timeline filmstrip first image and visible-window fill;
* the Timeline filmstrip's ORIGINAL and verified-PROXY decode paths through the
  production `RuntimeDecodeSourceResolver` adapter: cold fills, refinement,
  disk/memory cache hits, proxy generating, proxy invalidated, concurrent
  `FULL_SCAN`, returning to an already loaded region, decoder opens and
  cache hit/miss/eviction counters (`timeline_decode_sources` in the report);
* proxy generation time and original-vs-proxy decode cost;
* software versus `d3d11va` decode including the RGB24 readback Preview needs;
* the process peak working set across the Preview loop.

Run it from the repository root:

```powershell
python tools/perf/preview_4k_interaction/main.py `
    --media tests/.tmp/preview-seek-perf-4k/fixture/large_4k_long_gop.mp4
```

The Timeline rows assert that the proxy rows really decoded from the proxy
(`provenance: ["proxy"]`); a wiring mistake aborts instead of reporting
original-path numbers under a proxy label.

Generate the 4K long-GOP material first if it is missing (task-temporary, never a
fixture):

```powershell
python tests/.tmp/preview-seek-perf-4k/gen_fixture.py `
    tests/.tmp/preview-seek-perf-4k/fixture/large_4k_long_gop.mp4 12
```

The report is written to `tests/.tmp/preview-seek-perf-4k/report.json`
(disposable task data). Nothing here is physical present, DPI, RHI, audio or a
release gate, and this harness must not be added to default pytest.
