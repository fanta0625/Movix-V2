"""Build and install the native Movix Program Preview video session.

The Rust crate lives in ``native/movix_native`` and is compiled to the
``movix._native`` extension.  This tool is intentionally a thin wrapper around
``cargo``: it does not vendor FFmpeg, it does not download a provider, and it
never falls back to a Python decoder.

Required environment
--------------------
``MOVIX_FFMPEG_DIR``
    An FFmpeg shared *development* provider directory containing ``include/``
    and ``lib/`` (plus ``bin/`` on Windows).  The provider must be built for the
    same ABI the crate targets.

Optional environment
--------------------
``CARGO``
    Path to the ``cargo`` executable (default: ``cargo`` on ``PATH``).
``LIBCLANG_PATH``
    Directory containing ``libclang``; required by the bindgen build scripts.
``MOVIX_NATIVE_TARGET_DIR``
    Cargo target directory (default: the manifest's ``.native-deps/target``).

Runtime libraries
-----------------
``--bundle-runtime`` copies the provider's runtime libraries next to the built
extension: the Windows DLLs (``bin/*.dll``) or the Linux shared libraries
(``lib/*.so*``).  The Linux extension carries ``RUNPATH $ORIGIN``
(``native/movix_native/build.rs``), so the bundled copies are what the packaged
module loads; Windows resolves the same directory through the package loader.

Usage
-----
``python tools/native/build_native.py [--release] [--bundle-runtime] [--check]``

On Windows, run this from a shell where the MSVC toolchain (``vcvars64.bat``)
is active so ``link.exe`` is on ``PATH``.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from native_env import (  # noqa: E402
    CARGO_TARGET_DIR as DEFAULT_CARGO_TARGET_DIR,
    FFMPEG_DIR as DEFAULT_FFMPEG_DIR,
    LIBCLANG_DIR as DEFAULT_LIBCLANG_DIR,
    cargo_executable,
    clang_include_dir,
    environment,
    msvc_environment,
)


REPO_ROOT = Path(__file__).resolve().parents[2]
CRATE_DIR = REPO_ROOT / "native" / "movix_native"
PACKAGE_DIR = REPO_ROOT / "src" / "movix"
_FFMPEG_DIR_ENV = "MOVIX_FFMPEG_DIR"
_FFMPEG_DLL_DIR_ENV = "MOVIX_FFMPEG_DLL_DIR"


def _extension_suffix() -> str:
    if sys.platform == "win32":
        return ".pyd"
    return ".so"


def _library_name(release: bool) -> str:
    prefix = "movix_native"
    if sys.platform == "win32":
        return f"{prefix}.dll"
    if sys.platform == "darwin":
        return f"lib{prefix}.dylib"
    return f"lib{prefix}.so"


def _cargo_command() -> str:
    configured = os.environ.get("CARGO")
    if configured:
        return configured
    return str(cargo_executable())


def _ffmpeg_dir() -> Path:
    configured = os.environ.get(_FFMPEG_DIR_ENV)
    provider = Path(configured) if configured else DEFAULT_FFMPEG_DIR
    if not (provider / "include").is_dir() or not (provider / "lib").is_dir():
        raise SystemExit(
            f"{_FFMPEG_DIR_ENV}={provider} does not look like an FFmpeg "
            "development provider (include/ and lib/ are required). Run "
            "'python tools/native/prepare_native_env.py --from <cache>' first."
        )
    return provider


def _run_cargo(release: bool, extra: list[str]) -> None:
    command = [
        _cargo_command(),
        "build",
        "--features",
        "extension-module",
    ]
    if release:
        command.append("--release")
    command.extend(extra)
    print("running:", " ".join(command))
    subprocess.run(command, cwd=CRATE_DIR, check=True, env=msvc_environment())


def _target_dir(release: bool) -> Path:
    configured = os.environ.get("MOVIX_NATIVE_TARGET_DIR")
    target = Path(configured) if configured else DEFAULT_CARGO_TARGET_DIR
    return target / ("release" if release else "debug")


def _install_extension(release: bool) -> Path:
    built = _target_dir(release) / _library_name(release)
    if not built.exists():
        raise SystemExit(f"cargo did not produce {built}")
    installed = PACKAGE_DIR / f"_native{_extension_suffix()}"
    shutil.copy2(built, installed)
    print("installed:", installed)
    return installed


def _bundle_windows_dlls(provider: Path) -> None:
    configured = os.environ.get(_FFMPEG_DLL_DIR_ENV)
    dll_dir = Path(configured) if configured else provider / "bin"
    if not dll_dir.is_dir():
        raise SystemExit(f"FFmpeg runtime DLL directory not found: {dll_dir}")
    copied = 0
    for dll in sorted(dll_dir.glob("*.dll")):
        shutil.copy2(dll, PACKAGE_DIR / dll.name)
        copied += 1
    print(f"bundled {copied} FFmpeg DLLs from {dll_dir} into {PACKAGE_DIR}")


def _bundle_linux_shared_libraries(provider: Path) -> None:
    library_dir = provider / "lib"
    if not library_dir.is_dir():
        raise SystemExit(f"FFmpeg runtime library directory not found: {library_dir}")
    copied = 0
    for library in sorted(library_dir.glob("*.so*")):
        target = PACKAGE_DIR / library.name
        if target.exists() or target.is_symlink():
            target.unlink()
        if library.is_symlink():
            # Keep the SONAME chain intact instead of copying file contents.
            os.symlink(os.readlink(library), target)
        else:
            shutil.copy2(library, target)
        copied += 1
    print(
        f"bundled {copied} FFmpeg shared libraries from {library_dir} into "
        f"{PACKAGE_DIR}"
    )


def _bundle_runtime(provider: Path) -> None:
    if sys.platform == "win32":
        _bundle_windows_dlls(provider)
        return
    if sys.platform.startswith("linux"):
        _bundle_linux_shared_libraries(provider)
        return
    raise SystemExit(f"--bundle-runtime is not supported on {sys.platform!r}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--release",
        action="store_true",
        help="build the optimized cdylib (default: debug)",
    )
    parser.add_argument(
        "--bundle-runtime",
        action="store_true",
        help=(
            "copy the provider's runtime libraries next to the extension "
            "(Windows DLLs or Linux shared libraries)"
        ),
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="only verify the provider/toolchain environment",
    )
    args = parser.parse_args(argv)

    provider = _ffmpeg_dir()
    # `ffmpeg-sys-next` locates a prebuilt provider through `FFMPEG_DIR`;
    # bridge the documented `MOVIX_FFMPEG_DIR` name so one configured value
    # drives both the crate build and the runtime bundling step.
    os.environ.setdefault("FFMPEG_DIR", str(provider))
    if sys.platform == "win32":
        # The pinned PyPI libclang lives in the prepared tree on Windows; on
        # Linux the distribution's libclang is discovered by
        # ``native_env.libclang_dir`` instead of being forced to the
        # Windows-only ``.native-deps/llvm/bin`` location.
        os.environ.setdefault("LIBCLANG_PATH", str(DEFAULT_LIBCLANG_DIR))
    print(f"FFmpeg provider: {provider}")
    if sys.platform == "win32" and not os.environ.get("LIBCLANG_PATH"):
        print(
            "warning: LIBCLANG_PATH is not set; the bindgen build steps will "
            "fail without libclang.",
            file=sys.stderr,
        )
    if sys.platform != "win32" and clang_include_dir() is None:
        print(
            "warning: the Clang builtin headers were not found; the bindgen "
            "build steps will fail. Install the distribution's clang packages "
            "or set MOVIX_CLANG_INCLUDE_DIR.",
            file=sys.stderr,
        )
    if args.check:
        for key in (
            "MOVIX_FFMPEG_DIR",
            "LIBCLANG_PATH",
            "BINDGEN_EXTRA_CLANG_ARGS",
            "CARGO_TARGET_DIR",
        ):
            print(f"{key}={environment().get(key, '')}")
        return 0

    _run_cargo(args.release, [])
    _install_extension(args.release)
    if args.bundle_runtime:
        _bundle_runtime(provider)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
