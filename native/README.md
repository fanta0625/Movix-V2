# Native Program Preview video session

`native/movix_native` is the local Rust execution boundary for the physical
Program Preview video decode session.  It is built as the `movix._native`
extension and consumed by the formal Workspace Program Preview through
`movix.media.PreviewVideoSession` and the `movix.ui.qt` worker.

It owns only physical decode: strict stream binding, exact PTS frame
selection, bounded sequential cursor/lookahead, seek/flush, cooperative
cancellation, and RGB24 conversion.  It never reads Track/Clip/Transition
semantics, owns no scheduler or demand acceptance, and does not modify the
Project, history, dirty, revision, or selection.

## Provider provenance (Windows, verified 2026-09-23)

| Item | Value |
| --- | --- |
| Provider | [BtbN/FFmpeg-Builds](https://github.com/BtbN/FFmpeg-Builds) `ffmpeg-n8.1-latest-win64-lgpl-shared-8.1.zip` |
| SHA-256 | `92fabe2238defb168c0a65f7850398f9dd5dd69cac82a78ab25fa5c5ceb45c97` |
| FFmpeg | 8.1 (LGPL, shared; headers + MSVC import libraries + runtime DLLs) |
| libavcodec / libavutil / libavformat | 62.28.103 / 60.26.103 / 62.12.103 |
| PyAV coexistence | PyAV 17.1.0 bundles FFmpeg 8.0 (libavcodec 62.28.101, libavutil 60.26.101); same major ABI, distinct hashed DLL names |
| Rust toolchain | stable-x86_64-pc-windows-msvc 1.98.1 |
| Crates | `ffmpeg-next` 8.1.0, `ffmpeg-sys-next` 8.1.0, `pyo3` 0.29.2 (`abi3-py311`) |

The provider is LGPL without GPL/nonfree components.  Windows finds the
runtime DLLs either next to the extension (bundled by the build tool) or via
`MOVIX_FFMPEG_DLL_DIR`, which `movix.media._native` adds with
`os.add_dll_directory` before importing the module.

## Building

The build needs an FFmpeg shared development provider, `libclang` for
`ffmpeg-sys-next`'s bindgen step, and an active MSVC toolchain on Windows.

```powershell
# from a shell where vcvars64.bat has run
$env:MOVIX_FFMPEG_DIR = "C:\ffmpeg-n8.1-latest-win64-lgpl-shared-8.1"
$env:LIBCLANG_PATH = "C:\llvm\bin"
python tools/native/build_native.py --release --bundle-dlls
```

`tools/native/build_native.py` copies the compiled cdylib to
`src/movix/_native.pyd` (Windows) and optionally bundles the provider runtime
DLLs next to it.  Both are build artifacts and are git-ignored.

Rust unit tests:

```powershell
cargo test --manifest-path native/movix_native/Cargo.toml
```

The `extension-module` feature is enabled only for the production cdylib; the
test build links the interpreter so `cargo test` can run.
