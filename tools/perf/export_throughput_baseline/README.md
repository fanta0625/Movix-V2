# Export throughput baseline

Opt-in diagnostic for the **real Export render** of one real Project. It opens
the Project through the production Workspace reader, plans the range with the
delivery planning chain the Export panel uses (`build_export_plan` +
`resolve_encoding_spec` with the product profile family and provider variant),
and runs the real PyAV backend into a task-local target.

Reported per run:

| Field | Meaning |
| --- | --- |
| `planning_seconds` | Program evaluation, plan build and spec resolution |
| `phase_marks` / `phase_seconds` | when each `ExportPhase` was entered and how long it lasted (`resolve`, `preflight`, `render`, `flush`, `verify`, `publish`) |
| `total_seconds`, `frames_per_second`, `realtime_ratio` | wall clock and throughput against the encoded duration |
| `output_bytes`, `validation` | the backend's own output verification facts |
| `progress_samples` | how many progress callbacks the render produced |

It is a diagnostic, not a product path: nothing in `src/` imports it, no
threshold is encoded and it must not be added to default pytest. The default
target path is disposable task data under `tests/.tmp/`, and the tool refuses to
overwrite an existing file.

## Run

```powershell
python tools/perf/export_throughput_baseline/main.py `
    --project "C:\Users\me\Videos\project.movix" --seconds 20 --label after
```

Options:

- `--project PATH` — the real Project to export.
- `--seconds S` — export an explicit range from 0; omit it for the whole
  Sequence (the user-visible default export).
- `--label TEXT` — recorded in the report and used in the output file name.
- `--work DIR` — task-local directory for the disposable output file.
- `--report PATH` — JSON output (defaults to
  `tests/.tmp/export-throughput-baseline/report.json`).

## Comparing two code states

Do not compare against a guess. Export a pristine checkout of the other code
state and point `PYTHONPATH` at it, so the tool runs its own script with the
other `movix` package:

```powershell
git archive HEAD src | tar -x -C tests/.tmp/export-throughput-baseline/head
$env:PYTHONPATH = "tests/.tmp/export-throughput-baseline/head/src"
python tools/perf/export_throughput_baseline/main.py --seconds 20 --label before
```

Copy the untracked native extension (`src/movix/_native.pyd` plus the FFmpeg
DLLs) into that snapshot when the native module itself is unchanged; otherwise
build it there. Interleave the two sides (`before`, `after`, `before`, `after`)
and report every sample: this workload is load-sensitive on a shared desktop.
A byte-identical output file (same size and SHA-256) is the strongest evidence
that an optimization did not change what is exported.
