# Media interaction baseline

Opt-in diagnostic for the **import / Media Panel card / Timeline filmstrip /
Preview-gate** timing chain of `movix.media`. It drives the real production
owners without Qt:

| Phase | Owner / entry | What it measures |
| --- | --- | --- |
| `quick_index` | `probe_local_media(CadenceProbeMode.NONE)` | container index latency that gates "asset card visible" |
| `full_verification` | `probe_local_media(FULL_SCAN)` | physical full verification ("playable after complete evidence") |
| `observation_reuse` | `MediaObservationOwner` | cold full observation vs retained observation reuse, physical scan count, hits/misses/bypasses |
| `media_panel_card` | `RepresentativeThumbnailOwner` | first-frame card thumbnail latency (cold and cached) |
| `timeline_filmstrip` | `TimelineFilmstripOwner` | P0 single sample, visible-set completion, warm decoder reuse, decoder opens, scroll cancel-and-fill, cancelled subscriptions |
| `timeline_progressive_filmstrip` | fresh `TimelineFilmstripOwner` | cell-centre sampling with P0/P1; first image, all visible cells filled (temporary pixels allowed), and all accurate images completed, including resize and delivery |
| `preview_playback` | `NativeVideoExecutor` + `movix.ui.qt.real_media._build_qt_frame` + monitor paint | the production Preview frame path end to end, with the executor's per-stage split (decode / I/O / color conversion / RGB24 copy / compositor), the Qt bridge and the display step (`--preview-frames`, default 60; 0 disables) |
| `*_with_scan` (opt-in) | the same owners beside a live `MediaObservationOwner` FULL_SCAN | whether background verification still distorts Preview or Timeline interaction (`--concurrent-scan`) |

It is an observation harness, not a product path: nothing in `src/` imports it,
the default product path carries no sampling, no timer and no disk logging. No
threshold is encoded and the tool must not be added to default pytest.

## Run

From the repository root, on Windows:

```powershell
python tools/perf/media_interaction_baseline/measure_media_interaction.py
```

Options:

- `--media PATH` — 4K H.264 material (defaults to the user's screen recording).
- `--report PATH` — JSON output (defaults to
  `tests/.tmp/media-interaction-baseline/report.json`, disposable task data).
- `--repeats N` — quick-index repetitions (default 5).
- `--filmstrip-samples N` — visible cells in the simulated viewport (default 10).
- `--visible-seconds S` — visible source window used to place those cells
  (default 6.0).
- `--scroll-seconds S` — source offset of the simulated scrolled viewport
  (default 12.0).
- `--skip-full-scan` — skip the physical full verification (it takes ~50 s on
  the 1 GB 4K fixture).
- `--timeout S` — per phase delivery timeout (default 900).

Reports are JSON with `quick_index`, `full_verification`, `observation_reuse`,
`media_panel_card`, `timeline_filmstrip`, `timeline_progressive_filmstrip`,
`preview_playback`, the optional `*_scan_competition` entries, `environment`
and `comparison`.

`preview_playback` reports wall time for the executor delivery, the Qt bridge
(`payload` handoff + `QImage` build) and the monitor paint separately, plus the
executor's `stage_decode/io/convert/pack/compose` counters divided by the frames
it composed. Treat `wall_ms.rust.p50` as the production per-frame cost on this
machine; the stage counters do not attribute `avcodec_send_packet`/queue waits,
so their sum is lower than `rust`. Run it in its own process when a p95 is
needed: phases that ran earlier in the same process still influence later
samples.

For a two-minute viewport like the reported slow case, use
`--visible-seconds 120 --filmstrip-samples 10`. The progressive measurement
requests centres (6, 18, …, 114 seconds), keeps temporary previews separate from
accurate completion, and starts with a fresh owner/cache. It does not reset the
OS file cache. A six-second window cannot establish wide-viewport performance.

## Evidence boundary

Numbers from this tool are same-machine diagnostics. They never prove physical
window/DPI behaviour, strict present timing, GPU/RHI behaviour or codec quality,
and they are not a Product performance gate.

FilmCraft (`E:\projects\filmcraft`) is **not** started by this tool: it is a
separate egui desktop application that needs its own `cargo` build and a manual
GUI session. A FilmCraft comparison therefore needs a runnable local build plus
the same material, visible source range and thumbnail size, with cold/warm
repetitions; without it the report records the comparison gap instead of an
estimate.
