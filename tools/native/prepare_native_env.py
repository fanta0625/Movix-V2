"""Provision the local Rust Program Preview build environment (idempotent).

The script prepares the resources a native build needs without touching the
machine/user environment permanently.

Windows (``windows-x64``):

* a standard ``rustup`` installation under ``%USERPROFILE%\\.rustup`` and
  ``%USERPROFILE%\\.cargo`` (copied from a cache or installed via
  ``rustup-init``),
* the BtbN FFmpeg 8.1 LGPL shared development provider under the git-ignored
  ``.native-deps/ffmpeg``,
* ``libclang`` 18.1.1 under ``.native-deps/llvm/bin`` for the bindgen steps.

Linux (``linux-x64``):

* the Rust toolchain, C/C++ toolchain and libclang are the distribution's
  responsibility; the script verifies them instead of installing system
  packages,
* the pinned BtbN FFmpeg 8.1.3 LGPL shared development provider is downloaded
  and verified like the Windows one.

Run ``python tools/native/prepare_native_env.py --from <cache>`` to copy from an
existing cache (e.g. a previous task's toolchain directory) or
``--download`` to fetch the pinned artifacts from their canonical URLs.  Both
paths verify the SHA-256 recorded in ``native/env_manifest.json``.

Use ``--print-env bash|cmd`` to emit process-level environment variables for an
interactive build shell, or ``--activate`` to run a command with them applied.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from native_env import (  # noqa: E402  (path inserted above)
    CARGO_TARGET_DIR,
    FFMPEG_ARCHIVE,
    FFMPEG_ARCHIVE_NAME,
    FFMPEG_BUILD,
    FFMPEG_DIR,
    FFMPEG_PROVIDER_DIRNAME,
    FFMPEG_SHA256,
    FFMPEG_SOURCE_BUILD,
    FFMPEG_URL,
    LIBCLANG_DIR,
    LIBCLANG_LIBRARY,
    LIBCLANG_SHA256,
    LIBCLANG_PACKAGE,
    NATIVE_DEPS,
    RUSTUP_INIT_SHA256,
    RUSTUP_INIT_URL,
    cargo_executable,
    cargo_home,
    clang_include_dir,
    current_platform,
    environment,
    installed_rustc,
    libclang_dir,
    rustup_home,
)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _verify(path: Path, expected: str, label: str) -> None:
    actual = _sha256(path)
    if actual != expected:
        raise SystemExit(
            f"{label} SHA-256 mismatch:\n  expected {expected}\n  actual   {actual}\n"
            f"  file     {path}"
        )
    print(f"verified {label}: {actual}")


def _download(url: str, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    print(f"downloading {url}")
    import urllib.request

    with urllib.request.urlopen(url) as response, destination.open("wb") as handle:
        shutil.copyfileobj(response, handle)


def _copy_tree(source: Path, destination: Path) -> None:
    if destination.exists():
        shutil.rmtree(destination)
    shutil.copytree(source, destination)
    print(f"copied {source} -> {destination}")


def _provision_rust(cache: Path | None, download: bool, force: bool) -> None:
    if installed_rustc().exists() and not force:
        print(f"rust toolchain already present: {installed_rustc()}")
        return
    if current_platform() != "windows-x64":
        cargo = shutil.which("cargo")
        if cargo is None:
            raise SystemExit(
                "cargo is not on PATH. Install a stable Rust toolchain with "
                "rustup (https://rustup.rs) and re-run this command."
            )
        print(f"using the distribution Rust toolchain: {cargo}")
        return
    rustup_source_root = cache / "rustup" if cache is not None else None
    cargo_source_root = cache / "cargo" if cache is not None else None
    if (
        rustup_source_root is not None
        and (rustup_source_root / "toolchains").is_dir()
        and cargo_source_root is not None
        and (cargo_source_root / "bin").is_dir()
    ):
        _copy_tree(rustup_source_root, rustup_home())
        _copy_tree(cargo_source_root, cargo_home())
        print(f"installed rust toolchain into {rustup_home()}")
        return
    if not download:
        raise SystemExit(
            "Rust toolchain is missing and no usable cache was provided. Pass "
            "--from <cache-dir> or --download."
        )
    with tempfile.TemporaryDirectory(prefix="movix-rustup-") as tmp:
        init = Path(tmp) / "rustup-init.exe"
        _download(RUSTUP_INIT_URL, init)
        _verify(init, RUSTUP_INIT_SHA256, "rustup-init.exe")
        subprocess.run(
            [
                str(init),
                "-y",
                "--default-toolchain",
                "stable",
                "--profile",
                "minimal",
                "--no-modify-path",
            ],
            check=True,
        )
    if not installed_rustc().exists():
        raise SystemExit(f"rustup did not install {installed_rustc()}")


def _extract_provider(archive_path: Path) -> None:
    FFMPEG_DIR.parent.mkdir(parents=True, exist_ok=True)
    if FFMPEG_DIR.exists():
        shutil.rmtree(FFMPEG_DIR)
    if archive_path.suffix == ".zip":
        with zipfile.ZipFile(archive_path) as archive:
            archive.extractall(FFMPEG_DIR.parent)
        return
    with tarfile.open(archive_path) as archive:
        archive.extractall(FFMPEG_DIR.parent, filter="data")


def _provision_ffmpeg_source(force: bool) -> None:
    """Build the provider from the pinned release tarball.

    Used by platform records whose ``ffmpeg.build.mode`` is ``source``: no
    published shared development provider exists for that platform, so the
    official release tarball is compiled here with the recorded configure
    flags.  The tarball hash is verified before anything is built, and the
    provider is installed into the manifest's ``install_dir``.
    """

    assert FFMPEG_BUILD is not None
    provider_ready = (FFMPEG_DIR / "include").is_dir() and (FFMPEG_DIR / "lib").is_dir()
    if provider_ready and not force:
        print(f"ffmpeg provider already present: {FFMPEG_DIR}")
        return
    if not FFMPEG_ARCHIVE.is_file():
        raise SystemExit(
            f"{FFMPEG_ARCHIVE} is missing. Pass --download to fetch the pinned "
            "release tarball."
        )
    _verify(FFMPEG_ARCHIVE, FFMPEG_SHA256, FFMPEG_ARCHIVE_NAME)
    options = [str(option) for option in FFMPEG_BUILD.get("configure", [])]
    if not options:
        raise SystemExit(
            f"{FFMPEG_ARCHIVE_NAME} is built from source but the platform record "
            "has no 'ffmpeg.build.configure' list"
        )
    source_parent = NATIVE_DEPS / "source"
    source_parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(FFMPEG_ARCHIVE) as archive:
        archive.extractall(source_parent, filter="data")
    extracted = source_parent / FFMPEG_ARCHIVE_NAME
    for suffix in (".tar.xz", ".tar.gz", ".tar.bz2"):
        if FFMPEG_ARCHIVE_NAME.endswith(suffix):
            extracted = source_parent / FFMPEG_ARCHIVE_NAME[: -len(suffix)]
            break
    if not (extracted / "configure").is_file():
        raise SystemExit(f"unexpected FFmpeg source layout, missing {extracted}/configure")
    build_dir = extracted / "movix-build"
    build_dir.mkdir(parents=True, exist_ok=True)
    print(f"configuring ffmpeg {extracted.name} into {FFMPEG_DIR}")
    subprocess.run(
        [str(extracted / "configure"), f"--prefix={FFMPEG_DIR}", *options],
        cwd=build_dir,
        check=True,
    )
    jobs = str(max(os.cpu_count() or 1, 1))
    print(f"building ffmpeg with make -j{jobs}")
    subprocess.run(["make", f"-j{jobs}"], cwd=build_dir, check=True)
    subprocess.run(["make", "install"], cwd=build_dir, check=True)
    if not (FFMPEG_DIR / "include").is_dir():
        raise SystemExit(f"ffmpeg source build did not install a provider into {FFMPEG_DIR}")
    print(f"installed ffmpeg provider into {FFMPEG_DIR} (source build)")


def _provision_ffmpeg(cache: Path | None, download: bool, force: bool) -> None:
    if FFMPEG_SOURCE_BUILD:
        if not FFMPEG_ARCHIVE.is_file() and cache is not None:
            cached_archive = cache / FFMPEG_ARCHIVE_NAME
            if cached_archive.is_file():
                FFMPEG_ARCHIVE.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(cached_archive, FFMPEG_ARCHIVE)
                print(f"copied {cached_archive} -> {FFMPEG_ARCHIVE}")
        if not FFMPEG_ARCHIVE.is_file() and download:
            _download(FFMPEG_URL, FFMPEG_ARCHIVE)
        _provision_ffmpeg_source(force)
        return
    provider_ready = (FFMPEG_DIR / "include").is_dir() and (FFMPEG_DIR / "lib").is_dir()
    if provider_ready and not force:
        print(f"ffmpeg provider already present: {FFMPEG_DIR}")
        return
    if not FFMPEG_ARCHIVE.exists() and cache is not None:
        cached_archive = cache / FFMPEG_ARCHIVE_NAME
        if cached_archive.is_file():
            FFMPEG_ARCHIVE.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(cached_archive, FFMPEG_ARCHIVE)
            print(f"copied {cached_archive} -> {FFMPEG_ARCHIVE}")
    if not FFMPEG_ARCHIVE.exists():
        if not download:
            raise SystemExit(
                f"{FFMPEG_ARCHIVE} is missing. Pass --from <cache-dir> or --download."
            )
        _download(FFMPEG_URL, FFMPEG_ARCHIVE)
    _verify(FFMPEG_ARCHIVE, FFMPEG_SHA256, FFMPEG_ARCHIVE_NAME)
    _extract_provider(FFMPEG_ARCHIVE)
    if not (FFMPEG_DIR / "include").is_dir():
        raise SystemExit(f"unexpected FFmpeg archive layout, missing {FFMPEG_DIR}")
    print(f"installed ffmpeg provider into {FFMPEG_DIR} ({FFMPEG_PROVIDER_DIRNAME})")


def _provision_libclang(cache: Path | None, download: bool, force: bool) -> None:
    if os.name == "nt" and LIBCLANG_LIBRARY.is_file() and not force:
        print(f"libclang already present: {LIBCLANG_LIBRARY}")
        return
    if current_platform() != "windows-x64":
        directory = libclang_dir()
        library_missing = not (
            (directory / "libclang.so").is_file()
            or list(directory.glob("libclang-*.so*"))
        )
        include = clang_include_dir()
        if library_missing or include is None:
            raise SystemExit(
                "libclang with its C builtin headers is required by the bindgen "
                "build scripts. Install the distribution's Clang development "
                "packages (Debian/Ubuntu: 'sudo apt install clang libclang-dev'), "
                "or point MOVIX_LIBCLANG_DIR at a directory containing libclang.so "
                "and MOVIX_CLANG_INCLUDE_DIR at the Clang resource include "
                "directory."
            )
        print(f"using the distribution libclang: {directory}")
        print(f"using the Clang builtin headers: {include}")
        return
    LIBCLANG_DIR.mkdir(parents=True, exist_ok=True)
    cached = cache / "pylibs" / "clang" / "native" / "libclang.dll" if cache else None
    if cached is not None and cached.is_file():
        shutil.copy2(cached, LIBCLANG_LIBRARY)
    elif download:
        with tempfile.TemporaryDirectory(prefix="movix-libclang-") as tmp:
            subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "pip",
                    "download",
                    LIBCLANG_PACKAGE,
                    "--only-binary=:all:",
                    "--no-deps",
                    "-d",
                    tmp,
                ],
                check=True,
            )
            wheels = list(Path(tmp).glob("libclang-*.whl"))
            if not wheels:
                raise SystemExit("pip download produced no libclang wheel")
            with zipfile.ZipFile(wheels[0]) as archive:
                member = "clang/native/libclang.dll"
                with archive.open(member) as source, LIBCLANG_LIBRARY.open("wb") as target:
                    shutil.copyfileobj(source, target)
    else:
        raise SystemExit(
            "libclang is missing and no usable cache was provided. Pass "
            "--from <cache-dir> or --download."
        )
    _verify(LIBCLANG_LIBRARY, LIBCLANG_SHA256, "libclang.dll")
    print(f"installed libclang into {LIBCLANG_LIBRARY}")


def _print_environment(style: str) -> None:
    for key, value in environment().items():
        if style == "bash":
            print(f'export {key}="{value}"')
        else:
            print(f'set "{key}={value}"')


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--from",
        dest="cache",
        type=Path,
        default=None,
        help="read-only cache directory containing rustup/, cargo/, the FFmpeg archive and pylibs/clang",
    )
    parser.add_argument(
        "--download",
        action="store_true",
        help="fetch pinned artifacts from their canonical URLs when no cache is available",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="reinstall resources even when they already exist",
    )
    parser.add_argument(
        "--print-env",
        choices=("none", "bash", "cmd"),
        default="none",
        help="print process-level environment variables for a build shell",
    )
    args = parser.parse_args(argv)

    NATIVE_DEPS.mkdir(parents=True, exist_ok=True)
    CARGO_TARGET_DIR.mkdir(parents=True, exist_ok=True)
    _provision_rust(args.cache, args.download, args.force)
    _provision_ffmpeg(args.cache, args.download, args.force)
    _provision_libclang(args.cache, args.download, args.force)
    cargo = cargo_executable()
    print(f"cargo: {cargo}")
    if args.print_env != "none":
        _print_environment(args.print_env)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
