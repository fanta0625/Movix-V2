# Workspace open baseline

Opt-in diagnostic for the chain a user waits on when they **open or reopen one
real Project** in the real Qt Workspace composition. It drives the production
`WorkspaceWindow` and the production `Workspace.open_project` intent, then
records one monotonic clock until every readiness point below has happened:

| Milestone | Observable |
| --- | --- |
| `open_returned` | the Workspace lifecycle call returned (Project JSON read, codec, tab commit) |
| `media_card` | every Asset tile shows its representative thumbnail |
| `filmstrip_first` / `filmstrip_full` | the active Timeline has its first / all planned visible filmstrip images |
| `waveform_ready` | every planned waveform cell of the active Timeline has peaks |
| `preview_frame` | the Program Monitor accepted its first real video frame |

Every value is read from public owner projections; no product code carries a
sampling hook, timer or flag for this tool.

Alongside the milestone clock it reports:

- `av.open` container opens and their wall time grouped by the Movix call site
  that opened them (the observation scan, filmstrip sampling, waveform, ...);
- `movix.media` probe calls split by cadence mode (`full_scan` vs quick);
- Timeline waveform chunk decodes and their wall time;
- an optional main-thread sampling profile, so a slow milestone is attributed
  to call sites instead of guessed;
- `cold` mode (first open in a fresh process) and `warm` mode (close the tab
  through the real tab-close button, reopen in the same process). With
  `--observation-cache` the verified-observation cache tier is injected, which
  is how the product entry runs; `--fresh-observation-cache` empties it first to
  reproduce "first open after the media changed".

It is a diagnostic, not a product path: nothing in `src/` imports it, no
threshold is encoded and it must not be added to default pytest. Offscreen
results are automatic regression evidence only — never physical window, DPI,
present, audio or strict performance evidence.

## Run

From the repository root, on Windows:

```powershell
python tools/perf/workspace_open_baseline/main.py `
    --project "C:\Users\me\Videos\project.movix" --mode both --repeats 2
```

Options:

- `--project PATH` — the real Project to open.
- `--report PATH` — JSON output (defaults to
  `tests/.tmp/workspace-open-baseline/report.json`, disposable task data).
- `--mode cold|warm|both` — which reopen condition to measure (default `both`).
- `--repeats N` — repetitions per mode (default 2). Repeats after the first are
  never process-cold, which the report records per run.
- `--observation-cache PATH` — inject a verified-observation cache directory.
  Omit it to measure the pre-cache behaviour.
- `--fresh-observation-cache` — empty that directory before every run.
- `--profile` — sample the main thread while the tab becomes usable.
- `--platform offscreen|windows|...` — Qt platform plugin (default `offscreen`).
- `--scale-factor 1.5` — `QT_SCALE_FACTOR` for the run.
- `--timeout S` — per-run readiness timeout (default 180).

The report keeps every run (`runs[]`) plus a per-mode median/max summary, so a
comparison never hides the slowest sample. Run it with nothing else heavy on the
machine: the milestones include real 4K decode and are load-sensitive.
