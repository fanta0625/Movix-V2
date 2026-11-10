# Preview frame-copy audit

Opt-in, read-only audit of the formal Program Preview frame path:

```text
native decode
  -> native compositor output
  -> Rust/PyO3 delivery
  -> Python frame object
  -> QImage
  -> QPixmap
  -> monitor paint
```

It answers, with measurements instead of assumptions, which of those stages
really copy or allocate pixel memory, how many bytes they move per frame and per
second, how long they take, and what the product still retains afterwards.

## What it runs

`main.py` builds the **formal Workspace composition** (`WorkspaceWindow`, the
same composition the `movix` entry point creates), opens a Project that
references the given real media file, and drives the real Program Monitor
controls through the existing semantic Driver:

| Phase (`--phases`) | Real user action |
| --- | --- |
| `playback` | Play/Pause on the transport, continuous playback |
| `seek` | discrete seeks through the playhead control, first frame of each |
| `scrub` | continuous playhead drags |
| `half`, `quarter`, `full` | the real preview-quality combo, then playback |
| `maximized` | `showMaximized()` / `showNormal()`, then playback |
| `proxy` | playback until the READY proxy answers the same demands |

Every phase drains one window of the production
`movix.app.PreviewFrameLedger` (`src/movix/app/preview_frame_ledger.py`). The
ledger is a diagnostic owner: it is disabled by default, records nothing then,
never reads media, never touches Project/history/revision, and its records are
bounded. Each measured stage is a real call site in the product path
(`real_media._build_qt_frame`, `real_media.build_program_canvas_frame`,
`preview_panel`), not a re-implementation in this tool.

## Run

From the repository root, on Windows:

```powershell
python tests/tools/preview_frame_copy_audit/main.py `
  --media "C:/Users/me/Videos/clip.mp4" --window 1920x1080
```

| Option | Meaning |
| --- | --- |
| `--media PATH` | Local video file to measure (required to exist). |
| `--seconds S` | Length of the Clip placed on the Timeline (default 20). |
| `--window WxH` | Workspace window size (default `1920x1080`). |
| `--phases LIST` | Comma-separated phase selection. |
| `--proxy-timeout S` | Bound on waiting for a READY proxy (default 240). |
| `--report PATH` | JSON report (default `tests/.tmp/frame-ownership-audit/audit.json`). |

The tool redirects `TMP`, `TEMP`, `TMPDIR`, `PYTHONPYCACHEPREFIX` and
`MOVIX_PROXY_DIR` into `tests/.tmp/frame-ownership-audit/` so a run writes
nothing outside the task directory. The report is disposable task data: it is
never a fixture and never Product evidence on its own.

## What the numbers mean

Per phase the report contains:

* `stages`: copies, bytes, total ms and ms/frame per stage. A stage that never
  ran is reported `measured: false`; it is never reported as free.
* `copies_per_frame`, `copy_bytes_per_frame`, `copy_bytes_per_second`,
  `allocations_per_second`, `copied_ms_per_frame`: the copy chain only. The
  `qimage_wrap` stage is recorded with zero bytes *on purpose* — that is what
  turns "the QImage wraps the delivery buffer" into a measurement instead of a
  claim.
* `retained` and `peak_retained_bytes`: what the monitor pixmap caches and the
  coordinator frame buffer still hold after the phase.
* `events`: `accepted` / `dropped` / `replaced` / `released` counts.
* `monitor`: canvas rect, device pixel ratio, raster tier and window size, so a
  comparison between windows or tiers is attributable.
* `accepted_cadence`, `first_frame_latency_ms`, `seek_first_frame_ms`: sampled
  from the real accepted frame identity while the phase ran.

## Evidence boundary

* Offscreen `QGuiApplication` + the formal Workspace widgets, not a physical
  window: physical present/swap interval, DPI scaling, RHI/GPU behaviour and
  audio device timing are **not** measured here.
* Cadence and first-frame latency are sampled by this harness and include the
  harness's own event-loop pumping; they are not a physical presentation proof.
* Copy bytes and stage times are direct measurements of the production call
  sites, independent of cadence.
* Single machine, single decode backend (software), no GPU renderer, no second
  decoder.
