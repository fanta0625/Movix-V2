# Native Program Preview execution boundary

`native/movix_native` is the local Rust execution boundary for the physical
Program Preview work.  It is built as the `movix._native` extension and
consumed by the formal Workspace Program Preview through the
`movix.ui.qt.real_media` video bridge and the `movix.ui.qt.audio_playback`
audio bridge.

The video executor (`native/movix_native/src/executor.rs`) owns the video
execution: source-session reuse with an explicit budget (`MAX_SESSIONS = 2`),
the latest-wins authoritative task, the bounded same-source/cross-source
speculative cache with exact-demand promotion, cancellation, and bounded
deliveries.  It also owns the final CPU Program frame: each decoded RGB24 frame
is passed through the Core `VideoDisplayTransform` (horizontal mirror first,
then clockwise rotation) and then composed onto the Core `ProgramCanvasIntent`
(uniform fit, centered, black background, exact source and canvas pixel aspect)
before it is cached or delivered, so the returned payload is already the
canvas-oriented Program picture at the canvas display raster and the Qt bridge
only converts it to a `QImage`.  Every canvas dimension conversion and byte
budget is checked before allocation: an unrepresentable or oversized canvas
returns the existing typed `media_image_conversion_failed` instead of a
truncated value or an unbounded allocation, and the composition pixel loops
poll the same supersede/close predicate as the decode so a large canvas cannot
monopolise the worker.  The working-set model follows the real ownership: each
`finalize_frame`/`compose_canvas_frame` stage counts the still-live input
payload (including stride padding), the tight copy, the resampled content and
the canvas output, and asserts the checked stage peak against
`MAX_CANVAS_WORKING_BYTES` before the next allocation.  A stride-tight input is
moved into the tight buffer and consumed buffers are dropped explicitly, so the
peak is not a naive sum; this per-operation peak is separate from the decoder's
own buffers and from the `MAX_SPECULATIVE_*` retained-frame/cache budget.  The
underlying session owns strict stream
binding,
exact PTS frame selection, bounded sequential cursor/lookahead, seek/flush,
cooperative cancellation, and RGB24 conversion.  Neither layer reads
Track/Clip/Transition semantics, chooses contributions or source mapping, owns
UI demand acceptance, or modifies the Project, history, dirty, revision, or
selection.  The canonical conform/frame-selection rule stays in `movix.program`;
Rust only decodes the exact sample time it is given.  Multiple visual contributions, transitions/effects, the Clip-owned basic color
grade, the Clip-owned creative 3D LUT (trilinear, after the grade and before the
effect stack), the Clip-owned horizontal mirror (inside `Clip Transform`, after
the effect stack and before scale and rotation), Opacity and
Normal/Multiply/Screen/Overlay blending are executed by the single shared
`compositor.rs` implementation; decode input color normalization and strict
physical presentation remain outside this boundary.

The creative LUT kernel receives the already parsed grid as packed little-endian
`f32` RGB triples in `.cube` order plus the exact intensity. `NativeLut`
validates the edge (2..65), the payload length and that every value is finite and
inside `[0, 1]` once, so the per-pixel stage never re-checks the table. A zero
intensity is the documented identity and is not sent at all, which keeps the
pre-LUT raster byte-exact.

### Shared caption layout and rasterization

`native/movix_native/src/caption.rs` owns the single physical Caption stage.
Both Program Preview and Export reach it through the same
`caption::paint_rgb24` implementation: `compose_canvas_layers` paints an
optional caption after the ordered video layers, and the standalone
`paint_caption_rgb24` / `movix.media.paint_caption_on_canvas` entry uses the
same call. The stage accepts the already-resolved Core `CaptionStyle` values
and cue text; it never reads Project/Timeline semantics and never owns a second
text layout.

Layout and rasterization use [cosmic-text](https://crates.io/crates/cosmic-text)
0.19.0 with fontdb system font discovery (Windows Fonts plus the per-user font
directories), HarfRust shaping, unicode-linebreak UAX#14 opportunities and swash
glyph masks. Fonts are discovered from the system; no font is bundled or
embedded. The module is a mandatory runtime dependency of the native extension
(not a Python `movix.media` dependency and not part of `movix.core`).

Documented caption contract facts:

* explicit `\n` breaks are preserved and automatic wrapping never exceeds
  `max_width_fraction * canvas_width`;
* the line advance is exactly `1.2 * font_size_pixels` and the reported block
  height is `round(line_count * line_advance)`, where
  `font_size_pixels = round(size_fraction * canvas_height)` (at least one
  pixel);
* alignment is resolved inside the tight block, and `position` is the block
  anchor (x = alignment edge, y = vertical centre);
* background is a padded solid rectangle drawn first; shadow is a hard-offset
  glyph-mask copy with no blur; outline is a separable max-filter dilation of
  the glyph mask drawn under the glyphs;
* glyphs are 8-bit alpha coverage masks, composited as straight-alpha
  source-over and rounded once when the caption region is written back to
  RGB24; the result is byte-deterministic;
* a missing family is a typed `caption_font_missing` failure. Missing glyphs
  are always reported from the selected face; `allow_fallback=False` skips
  them, while `allow_fallback=True` may use the system fallback face and sets
  `used_fallback` (restricted preview only);
* text is capped at 2048 characters. Every region allocation is checked
  against `MAX_CANVAS_DIMENSION` and `MAX_CANVAS_WORKING_BYTES` before use,
  and a block outside the canvas is clipped without panicking.

### Controlled Lottie (animation sticker) rasterizer

`native/movix_native/src/lottie.rs` owns the single controlled Lottie raster
primitive (`inspect` + `render_frame`) on top of the vendored ThorVG 1.1.2
(`thorvg-sys`, features `vendored` + `lottie` only, statically linked, MIT).
It is the production renderer behind the `movix.media` animation entry that
Program Preview, Export and the Workspace animation sticker panel share
([Titles / Graphics Contract §12](../docs/titles/TITLES_GRAPHICS_CONTRACT_V0_1.md)).
The Python surface is `lottie_inspect` / `lottie_render_frame` plus
`NativeGraphicsRaster`; no second renderer or runtime fallback exists.

Two rules make the stage controllable rather than best-effort:

* **The document validator owns the supported subset, not the engine.** `inspect`
  rejects oversized documents, unusable metadata (size, exact frame rate parsed
  from the decimal text, `op > ip`, frame count), unsupported features with a
  named token (fonts, text/image/audio layers, external or embedded assets,
  expressions, effects, time remapping, track mattes, 3D layers, time stretch or
  offset, unknown layer/shape types) and structures above the limits (512 layers,
  pre-composition depth 4, no cycles). This is not optional hardening: a measured
  probe showed ThorVG *loads successfully and silently mis-renders* an image layer
  whose file is missing, a text layer without fonts, a string expression, an
  effect, a time remap, a track matte and a non-normal blend mode, so a subset that
  relied on engine errors would render an incomplete or mis-timed sticker. Two
  measured exceptions bound what the engine can guarantee on its own: path-based
  loading is compiled out here (`file-io` feature off, `tvg_picture_load` returns
  `NOT_SUPPORTED`), and the rejected-subset list is ours to maintain (`bm != 0`
  is now rejected as `blend_mode`,
  [Contract §12.6](../docs/titles/TITLES_GRAPHICS_CONTRACT_V0_1.md#126-校验限额与-typed-拒绝我方-owner)).
* **Engine access is serialised.** ThorVG is initialised once per process with
  `tvg_engine_init(0)` (single-threaded, deterministic) and never terminated.
  Rendering into two canvases from two threads at once is not safe in 1.1.2: the
  module's parallel test runs hit `STATUS_ACCESS_VIOLATION` twice in ten runs,
  while single-threaded runs were clean. One process mutex serialises every
  engine-touching section (~1.7 ms per 512x512 frame including validation and
  load), so callers may call from any thread and frames are queued, not
  interleaved.

`render_frame(data, width, height, frame)` returns tightly packed straight-alpha
RGBA at the requested raster size. It owns no time policy: Program time mapping,
looping, speed, placement, opacity and Fade belong to Core, and the returned RGBA
is composited by the shared graphics stage. Version pins, engine policy, limits
and the license classification live in `native/env_manifest.json`
(`lottie_renderer`).

The audio executor (`native/movix_native/src/audio_executor.rs`) owns the
Preview audio work management: the bounded work queue, the latest-wins
authoritative task selection, generation cancellation and the result acceptance
identity.  It directly consumes `NativeAudioDemand` values derived from the
Program execution window, which carry the consumer `AudioOutputSpec`, the exact
Timeline range and the independently ordered 0..N exact `NativeAudioContribution`
values.  It never re-scans Track/Clip, never re-derives contribution order and
never touches the audio device.

The shared Preview/Export decode/resample/mix DSP lives once in
`native/movix_native/src/audio.rs` and is exposed as
`movix._native.NativeAudioMixer`.  `decode_segment` performs the strict-binding
exact-Audio-Stream demux/decode, the frozen first-PTS/sample-rate checks, the
absolute `Q_R(t) = ceil(t * R)` output grid, the section-7 phase rebase (with
`swr_next_pts` delay compensation matching libavfilter's `aresample`) and
bounded contiguous blocks; `mix_pcm_payloads` is the single float64 sum and
one-shot quantize kernel.  The Qt thread bridge executes the work item the
executor selected through the thin `movix.media` adapters; that bridge has no
queue, no latest-wins rule and no acceptance decision of its own.  The Qt
`QAudioSink` device and its processed-duration master observation remain the
only device owner.

`native/movix_native/src/ffmpeg_error.rs` holds the single open-failure
classification shared by the video and audio decoders: a refused open
(`EACCES`/`EPERM`) maps to the distinct `media_access_denied` code that section
23.2 of the AV Preview contract lists for both the `video_worker` and
`audio_worker`, while every other open failure keeps `media_open_failed`.  The
video session (`session.rs`) uses the same predicate as the audio decoder, so
the classification is not duplicated per owner.

Cancellation has two cooperative layers.  The owning Qt worker polls a Python
predicate between decode steps, and it can also flip a cross-thread
`NativeCancelToken` (a shared atomic flag) from the UI thread.  When a session
is opened with a token, the session installs that flag as the real FFmpeg
format context's `AVIOInterruptCB`.  The callback only loads the atomic value
and never acquires the GIL; an FFmpeg I/O failure observed while the flag is
set maps to the distinct `PreviewVideoDecodeCancelled` result, not to a media
failure, and clearing the flag leaves the session usable at exact PTS.

### Cancellation evidence boundary

| Action exercised by tests | Checkpoint that actually fires | Claim it supports |
| --- | --- | --- |
| `token.cancel()` before `decode_at` (seek path) | Rust `seek()` entry `is_interrupted()` guard | pre-set token maps to cancellation; exact-PTS recovery |
| `token.cancel()` before a forward `decode_at` | Rust `read_next_raw()` loop guard | pre-set token aborts a forward read at the next checkpoint |
| executor cancel/supersede/close during a 1080p long-GOP scan | the executor's Rust validity predicate inside the native scan | real scan aborts at a scan checkpoint; stale serial delivers nothing; worker reclaimed within the join bound |
| close of a stuck (never-returning) session | none (join times out) | bounded detach and later reclaim; not a claim that blocking I/O always ends in time |
| direct callback invocation | `interrupt_on_cancel` unit test | callback returns 1 iff the flag is set and is null-safe |

`avformat_open_input`/`avformat_find_stream_info` run inside
`ffmpeg::format::input` before the callback is installed, so a blocking open is
not interruptible.  The tests cannot deterministically prove that a cancel
flipped while `av_read_frame`/`av_seek_frame` is already blocked in OS I/O is
observed by the callback rather than by the next cooperative checkpoint; that
in-flight blocking-I/O interrupt latency is a design intent backed by FFmpeg's
contract and by unit tests of the callback, not a directly measured result.
`close()` therefore keeps its timeout-detach path and does not guarantee
reclamation within the join bound for every blocking case.

### Bounded FFmpeg log boundary

`native/movix_native/src/ffmpeg_log.rs` installs one process-wide FFmpeg log
callback from `ensure_ffmpeg_initialized`, before any container can be opened.
The mov demuxer emits a benign `UDTA parsing failed retrying raw` warning once
per malformed metadata string while opening an MP4; the same physical source is
legitimately opened by more than one Preview consumer and reopened on session
invalidation, so the identical warning would otherwise repeat on the terminal
for every open.  The callback forwards every other message through FFmpeg's own
`av_log_default_callback` unchanged (the global log level is never lowered), so
real open/decode errors and all other warnings keep flowing to stderr.  Only
the exact benign format string is deduplicated: its first occurrence is printed
verbatim and later occurrences are collapsed into bounded aggregate lines at
widening milestones (`1, 4, 16, 64, 256, 1024, 4096, ...`).  This affects only
the native module's FFmpeg DLLs; PyAV's separate provider is untouched.

## Provider provenance (Windows, verified 2026-09-24)

The pinned versions, download sources and SHA-256 hashes below are owned by
[`native/env_manifest.json`](env_manifest.json); the table mirrors it for
readers.  `tools/native/prepare_native_env.py` provisions the resources and
verifies every hash, and `tools/native/check_native_env.py` re-verifies them.

| Item | Value |
| --- | --- |
| Provider | [BtbN/FFmpeg-Builds](https://github.com/BtbN/FFmpeg-Builds) `ffmpeg-n8.1-latest-win64-lgpl-shared-8.1.zip` |
| SHA-256 | `92fabe2238defb168c0a65f7850398f9dd5dd69cac82a78ab25fa5c5ceb45c97` |
| FFmpeg | 8.1 (LGPL, shared; headers + MSVC import libraries + runtime DLLs) |
| libavcodec / libavutil / libavformat | 62.28.103 / 60.26.103 / 62.12.103 |
| `libclang` (bindgen) | PyPI `libclang` 18.1.1; `libclang.dll` SHA-256 `b13ec96d9a036d6c6c36dd09e00415ead7acc7fcfd40e721bf33ea86b3490f9d` |
| Rust toolchain | stable-x86_64-pc-windows-msvc, `rustc`/`cargo` 1.98.1 |
| PyAV coexistence | PyAV 17.1.0 bundles FFmpeg 8.0 (libavcodec 62.28.101, libavutil 60.26.101); same major ABI, distinct hashed DLL names |
| Crates | `ffmpeg-next` 8.1.0, `ffmpeg-sys-next` 8.1.0, `pyo3` 0.29.2 (`abi3-py311`), `cosmic-text` 0.19.0, `fontdb` 0.23.0, `swash` 0.2.10, `harfrust` 0.5.2, `unicode-linebreak` 0.1.5 |

The provider is LGPL without GPL/nonfree components.  Windows finds the
runtime DLLs either next to the extension (bundled by the build tool) or via
`MOVIX_FFMPEG_DLL_DIR`, which `movix.media._native` adds with
`os.add_dll_directory` before importing the module.

### Provider provenance (Linux, verified 2026-11-02)

| Item | Value |
| --- | --- |
| Provider | [BtbN/FFmpeg-Builds](https://github.com/BtbN/FFmpeg-Builds) tag `autobuild-2026-11-01-12-49`, asset `ffmpeg-n8.1.3-29-gad3b795b72-linux64-lgpl-shared-8.1.tar.xz` |
| SHA-256 | `bcf24617e957f296e763e9f5d208065f27483f07aba433bc09d573f4d483c7fe` |
| FFmpeg | 8.1.3 (LGPL, shared; headers, `.so` and runtime libraries) |
| libavcodec / libavutil / libavformat | 62.28.103 / 60.26.103 / 62.12.103 |
| Runtime linking | provider `lib/*.so*` copied next to `movix/_native.so`; the extension carries `RUNPATH $ORIGIN` (`native/movix_native/build.rs`) |
| PyAV coexistence | PyAV 17.1.0 bundles FFmpeg 8.0 (libavcodec 62.28.101); same major ABI, distinct file names |
| Toolchain | Debian GNU/Linux 13 (trixie) x86_64, GCC 14.2.0, Rust 1.99.1, Python 3.13.5, libclang 19.1.7 |

The Linux provider is pinned by release tag and checksum instead of the upstream
`latest` URL, so the same artifact is reproducible.  The record lives in
`native/env_manifest.json` (`platforms.linux-x64`).

## Reproducible build environment

The build needs an FFmpeg shared development provider, `libclang` for
`ffmpeg-sys-next`'s bindgen step, and an MSVC toolchain.  Downloaded tools and
providers live under the git-ignored `.native-deps/`; the Rust toolchain lives
in the standard per-user `rustup` locations.  No downloaded tool or provider is
shipped in a user install.

```powershell
# One-time provisioning.  Copy from an existing read-only cache (preferred,
# no network) or fetch the pinned artifacts with --download.
python tools/native/prepare_native_env.py --from <cache-dir>

# Re-verify the prepared environment (exits non-zero on any gap).
python tools/native/check_native_env.py

# Build and install the extension, bundling the provider runtime libraries.
python tools/native/build_native.py --release --bundle-runtime

# Rust unit tests (activates vcvars64 and the prepared environment).
python tools/native/run_cargo.py test --manifest-path native/movix_native/Cargo.toml
```

`prepare_native_env.py` copies a valid `rustup`/`cargo` install into
`%USERPROFILE%\.rustup` and `%USERPROFILE%\.cargo`, the FFmpeg provider into
`.native-deps/ffmpeg/`, and `libclang.dll` into `.native-deps/llvm/bin`.  The
three tools apply their environment per process (never mutating the machine
environment); pass `--print-env bash|cmd` to ``prepare_native_env.py`` to emit
the variables for an interactive shell.

`tools/native/build_native.py` copies the compiled cdylib to
`src/movix/_native.pyd` (Windows) or `src/movix/_native.so` (Linux) and
optionally bundles the provider runtime libraries next to it (`bin/*.dll` or
`lib/*.so*`).  Both are build artifacts and are git-ignored.  The wrapper
defaults `MOVIX_FFMPEG_DIR`/`LIBCLANG_PATH` to the prepared `.native-deps`
locations and bridges `MOVIX_FFMPEG_DIR` to the crate build script's
`FFMPEG_DIR` so one configured value drives both the build and the bundling
step.  It builds into the git-ignored `.native-deps/target` via
`CARGO_TARGET_DIR` to keep the working tree clean.

### Linux build

The same three commands work on the verified Linux environment (the
`platforms.linux-x64` record in `native/env_manifest.json`):

```bash
# Distribution toolchain prerequisites (verified on Debian 13):
#   stable Rust with cargo on PATH, build-essential, clang + libclang-dev
python tools/native/prepare_native_env.py --download   # pinned FFmpeg provider
python tools/native/check_native_env.py
python tools/native/build_native.py --release --bundle-runtime
python tools/native/run_cargo.py test --manifest-path native/movix_native/Cargo.toml
```

Differences from the Windows path, all platform facts rather than second routes:

* Rust, the C/C++ toolchain and libclang come from the distribution;
  `prepare_native_env.py` verifies them and fails with the exact missing piece
  instead of installing system packages.
* The `ffmpeg-sys-next`/`thorvg-sys` bindgen steps need libclang **and** the
  Clang C builtin headers (`stddef.h`/`stdbool.h`/`stdint.h`).  The tools pass
  `BINDGEN_EXTRA_CLANG_ARGS=-isystem <include>` and resolve the directory from
  `MOVIX_CLANG_INCLUDE_DIR`, the Clang resource directory next to libclang,
  `clang -print-resource-dir`, or the compiler's own include directory.
* `--bundle-runtime` copies the provider's `.so` files next to
  `movix/_native.so` preserving the SONAME symlink chain; the extension's
  `RUNPATH $ORIGIN` makes them resolvable without `LD_LIBRARY_PATH`.
* `movix.media._native` therefore has nothing to configure on Linux: the DLL
  directory step is Windows-only.

### Linux LoongArch64 build

LoongArch64 has no published LGPL shared FFmpeg provider (BtbN/FFmpeg-Builds
publishes x86_64 and aarch64 only), so its platform record
(`platforms["linux-loong64"]`) describes a **source build** instead of a
downloaded archive:

```bash
# rustup 1.99.1 for the loongarch64-unknown-linux-gnu host (Rust publishes host
# tools for this target); Debian/Ubuntu also need build-essential, libclang and
# its C builtin headers (clang/libclang-dev).
python tools/native/prepare_native_env.py --download   # downloads + verifies + builds FFmpeg 8.1.3
python tools/native/check_native_env.py
python tools/native/build_native.py --release --bundle-runtime
python tools/native/run_cargo.py test --manifest-path native/movix_native/Cargo.toml
```

How this differs from the prebuilt-provider platforms:

* `ffmpeg.build.mode = "source"` makes `prepare_native_env.py` verify the
  pinned `ffmpeg-8.1.3.tar.xz` SHA-256, extract it under `.native-deps/source/`,
  then run the recorded `configure` flags (into `.native-deps/ffmpeg/ffmpeg-8.1.3`)
  and `make`/`make install`.  No artefact is fetched that this repository does
  not pin by hash.
* The recorded flags include `--optflags=-O2` for a measured reason: GCC 14.2.0
  on loongarch64 hits an internal compiler error in the GIMPLE dom/VRP pass on
  `libavfilter/vf_deband.c` at the default `-O3`.
* `native/movix_native/src/ffmpeg_log.rs` selects the `va_list` spelling that
  bindgen emitted for the target ABI: `ffi::va_list` on MSVC and on LoongArch64
  (`__builtin_va_list` is `void *` there), `*mut ffi::__va_list_tag` on the
  x86-64/aarch64 SysV ABIs.
* The extension links against the local provider only; PyAV remains a separate
  provider (on LoongArch64 take the `manylinux_2_38_loongarch64` wheel or build
  PyAV from source against the same FFmpeg).

The `extension-module` feature is enabled only for the production cdylib; the
test build links the interpreter so `cargo test` can run.
