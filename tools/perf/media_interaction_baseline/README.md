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
`media_panel_card`, `timeline_filmstrip`, `environment` and `comparison`.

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
