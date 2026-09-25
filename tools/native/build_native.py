"""Build and install the native Movix Program Preview video session.

The Rust crate lives in ``native/movix_native`` and is compiled to the
``movix._native`` extension.  This tool is intentionally a thin wrapper around
``cargo``: it does not vendor FFmpeg, it does not download a provider, and it
never falls back to a Python decoder.

Required environment
--------------------
``MOVIX_FFMPEG_DIR``
    An FFmpeg shared *development* provider directory containing ``include/``,
    ``lib/`` and (on Windows) ``bin/``.  The provider must be built for the
    same ABI the crate targets.  ``MOVIX_FFMPEG_DLL_DIR`` may override the
    runtime DLL directory; by default the ``bin/`` subdirectory is used.

Optional environment
--------------------
``CARGO``
    Path to the ``cargo`` executable (default: ``cargo`` on ``PATH``).
``LIBCLANG_PATH``
    Directory containing ``libclang``; required by ``ffmpeg-sys-next``'s
    bindgen build script.
``MOVIX_NATIVE_TARGET_DIR``
    Cargo target directory (default: ``native/movix_native/target``).

Usage
-----
``python tools/native/build_native.py [--release] [--bundle-dlls] [--check]``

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
    if sys.platform == "darwin":
        return ".so"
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


def _bundle_ffmpeg_dlls(provider: Path) -> None:
    if sys.platform != "win32":
        return
    configured = os.environ.get(_FFMPEG_DLL_DIR_ENV)
    dll_dir = Path(configured) if configured else provider / "bin"
    if not dll_dir.is_dir():
        raise SystemExit(f"FFmpeg runtime DLL directory not found: {dll_dir}")
    copied = 0
    for dll in sorted(dll_dir.glob("*.dll")):
        shutil.copy2(dll, PACKAGE_DIR / dll.name)
        copied += 1
    print(f"bundled {copied} FFmpeg DLLs from {dll_dir} into {PACKAGE_DIR}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--release",
        action="store_true",
        help="build the optimized cdylib (default: debug)",
    )
    parser.add_argument(
        "--bundle-dlls",
        action="store_true",
        help="copy the provider's Windows runtime DLLs next to the extension",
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
    # drives both the crate build and the DLL bundling step.
    os.environ.setdefault("FFMPEG_DIR", str(provider))
    os.environ.setdefault("LIBCLANG_PATH", str(DEFAULT_LIBCLANG_DIR))
    print(f"FFmpeg provider: {provider}")
    if not os.environ.get("LIBCLANG_PATH"):
        print(
            "warning: LIBCLANG_PATH is not set; ffmpeg-sys-next's bindgen "
            "build step will fail without libclang.",
            file=sys.stderr,
        )
    if args.check:
        return 0

    _run_cargo(args.release, [])
    _install_extension(args.release)
    if args.bundle_dlls:
        _bundle_ffmpeg_dlls(provider)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
