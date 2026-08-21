# Timeline Qt Quick private spike

This directory is a Windows-only private rendering spike. It is not a Movix
product renderer, does not import Movix modules, and does not read a Project or
media file. The QML scene receives a fixed synthetic projection of colored
blocks and labels; it intentionally does not measure filmstrip or waveform
rendering.

Run from the repository root:

```powershell
python tools/perf/timeline_qtquick_spike/main.py --mode all --iterations 32
```

The two candidates can also be run independently:

```powershell
python tools/perf/timeline_qtquick_spike/main.py --mode qquickwidget --iterations 32
python tools/perf/timeline_qtquick_spike/main.py --mode qquickview-container --iterations 32
```

The script opens a real top-level Windows window for each mode, records the
runtime Qt/PySide/RHI information, exercises zoom/scroll, four-track/multi-item
projection hit identity, hover, drag proposal, keyboard focus, DPI, resize and
release, and writes one JSON report plus one PNG per mode under `artifacts/`.
The QML scene only consumes the structured Python projection; it does not
recompute Clip geometry. Every frame sample records a Python-side target
generation, then requires the ordered lifecycle `projection_update` <
`QQuickWindow.afterSynchronizing` < `QQuickWindow.afterFrameEnd`. The sync and
frame signals are the only confirmations; no QML property is read back and no
generation echo is used as a rendered proof. `processEvents()` only pumps the
event loop and is never the timing endpoint. Cold/warm p50, p95 and
longest-freeze values are emitted only when all requested samples have a
complete three-event match. In `--mode all`, the values and candidate
comparison are retained only when both embeddings also PASS their non-empty
screenshots; otherwise the aggregate report is `PRIVATE_SPIKE = BLOCKED` and
the performance fields are suppressed. The screenshot displays the final
target generation and is a synthetic projection check, not a Product
performance claim.

No `QT_QPA_PLATFORM`, `QT_QUICK_BACKEND` or `QSG_RHI_BACKEND` override is set by
the script. The selected backend therefore remains a real Qt/Windows runtime
choice and is recorded rather than assumed to be OpenGL.

Only one candidate is created at a time. Measuring both modes does not create a
production dual-renderer or a QGraphics fallback. JSON artifact references are
repository-relative paths; an output directory outside the repository is
rejected. A renderer failure stops only renderer-owned projection updates,
renderer-derived requests, texture resources and QSG scenegraph resources.
Preview decoder/playback, Export, audio device, export backend and output I/O
remain independent owners and paths.
