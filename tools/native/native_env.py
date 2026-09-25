"""Shared provisioning values for the local Rust Program Preview build.

This module is the single source of truth for where the native toolchain and
downloaded providers live.  It is intentionally import-only: nothing here
downloads, writes, or mutates the environment on import.  ``prepare_native_env``
provisions the resources, ``check_native_env`` verifies them, and
``build_native``/``run_cargo`` consume :func:`environment` to build and test.

Environment variables are applied per-process by callers (``subprocess``
``env=``) instead of mutating the machine or user environment.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
NATIVE_DEPS = REPO_ROOT / ".native-deps"
MANIFEST_PATH = REPO_ROOT / "native" / "env_manifest.json"

FFMPEG_PROVIDER_DIRNAME = "ffmpeg-n8.1-latest-win64-lgpl-shared-8.1"
FFMPEG_DIR = NATIVE_DEPS / "ffmpeg" / FFMPEG_PROVIDER_DIRNAME
FFMPEG_ARCHIVE_NAME = "ffmpeg-n8.1.zip"
FFMPEG_ARCHIVE = NATIVE_DEPS / FFMPEG_ARCHIVE_NAME
FFMPEG_URL = (
    "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/"
    "ffmpeg-n8.1-latest-win64-lgpl-shared-8.1.zip"
)
FFMPEG_SHA256 = "92fabe2238defb168c0a65f7850398f9dd5dd69cac82a78ab25fa5c5ceb45c97"

LIBCLANG_DIR = NATIVE_DEPS / "llvm" / "bin"
LIBCLANG_DLL = LIBCLANG_DIR / "libclang.dll"
LIBCLANG_PACKAGE = "libclang==18.1.1"
LIBCLANG_DLL_SHA256 = (
    "b13ec96d9a036d6c6c36dd09e00415ead7acc7fcfd40e721bf33ea86b3490f9d"
)

RUST_CHANNEL = "stable-x86_64-pc-windows-msvc"
RUSTUP_INIT_URL = (
    "https://static.rust-lang.org/rustup/dist/x86_64-pc-windows-msvc/"
    "rustup-init.exe"
)
RUSTUP_INIT_SHA256 = (
    "6f4bef66261261fcb43131be8720bab817d403a09edec7455c371974b90bdb7e"
)

CARGO_TARGET_DIR = NATIVE_DEPS / "target"

_MSVC_VCVARS = Path(
    r"C:\Program Files (x86)\Microsoft Visual Studio\2019\BuildTools"
    r"\VC\Auxiliary\Build\vcvars64.bat"
)

_MSVC_ENV_CACHE: dict[str, str] | None = None


@dataclass(frozen=True, slots=True)
class NativeEnvStatus:
    """A single verification result for the native build environment."""

    name: str
    ok: bool
    detail: str


def load_manifest() -> dict[str, object]:
    """Return the machine-readable native environment manifest."""

    with MANIFEST_PATH.open(encoding="utf-8") as handle:
        return json.load(handle)


def rustup_home() -> Path:
    configured = os.environ.get("RUSTUP_HOME")
    if configured:
        return Path(configured)
    return Path.home() / ".rustup"


def cargo_home() -> Path:
    configured = os.environ.get("CARGO_HOME")
    if configured:
        return Path(configured)
    return Path.home() / ".cargo"


def installed_rustc() -> Path:
    return (
        rustup_home()
        / "toolchains"
        / RUST_CHANNEL
        / "bin"
        / ("rustc.exe" if os.name == "nt" else "rustc")
    )


def cargo_executable() -> Path:
    name = "cargo.exe" if os.name == "nt" else "cargo"
    candidate = cargo_home() / "bin" / name
    if candidate.exists():
        return candidate
    return Path("cargo")


def msvc_vcvars() -> Path | None:
    configured = os.environ.get("MOVIX_MSVC_VCVARS")
    if configured:
        return Path(configured)
    if _MSVC_VCVARS.exists():
        return _MSVC_VCVARS
    return None


def _with_ffmpeg_on_path(env: dict[str, str]) -> dict[str, str]:
    dll_dir = str(FFMPEG_DIR / "bin")
    entries = [entry for entry in env.get("PATH", "").split(os.pathsep) if entry]
    if dll_dir not in entries:
        entries.insert(0, dll_dir)
    env["PATH"] = os.pathsep.join(entries)
    return env


def environment() -> dict[str, str]:
    """Return the process-level environment for a native build or test run."""

    env = dict(os.environ)
    env.update(
        {
            "RUSTUP_HOME": str(rustup_home()),
            "CARGO_HOME": str(cargo_home()),
            "CARGO_TARGET_DIR": str(CARGO_TARGET_DIR),
            "MOVIX_FFMPEG_DIR": str(FFMPEG_DIR),
            "MOVIX_FFMPEG_DLL_DIR": str(FFMPEG_DIR / "bin"),
            "FFMPEG_DIR": str(FFMPEG_DIR),
            "LIBCLANG_PATH": str(LIBCLANG_DIR),
            "PYO3_PYTHON": sys.executable,
        }
    )
    return _with_ffmpeg_on_path(env)


def msvc_environment() -> dict[str, str]:
    """Return :func:`environment` merged with the MSVC ``vcvars64`` variables.

    On Windows the crate needs ``link.exe`` (and the SDK headers) on ``PATH``.
    The variables are read once from ``vcvars64.bat`` and cached for the
    process; the machine/user environment is never modified.
    """

    global _MSVC_ENV_CACHE
    if _MSVC_ENV_CACHE is not None:
        return dict(_MSVC_ENV_CACHE)
    env = environment()
    if os.name != "nt":
        _MSVC_ENV_CACHE = env
        return dict(env)
    vcvars = msvc_vcvars()
    if vcvars is None:
        _MSVC_ENV_CACHE = env
        return dict(env)
    output = subprocess.run(
        ["cmd", "/c", f'call "{vcvars}" >nul && set'],
        capture_output=True,
        check=False,
    ).stdout
    parsed: dict[str, str] = {}
    for line in output.decode("mbcs", errors="ignore").splitlines():
        key, separator, value = line.partition("=")
        if separator and key and not key.startswith("="):
            parsed[key] = value
    env.update(parsed)
    env = _with_ffmpeg_on_path(env)
    _MSVC_ENV_CACHE = env
    return dict(env)


def check_environment() -> list[NativeEnvStatus]:
    """Return the list of native build environment checks."""

    checks: list[NativeEnvStatus] = []
    manifest = load_manifest()
    rust = manifest.get("rust", {})
    assert isinstance(rust, dict)

    rustc = installed_rustc()
    checks.append(
        NativeEnvStatus(
            "rust-toolchain",
            rustc.exists(),
            f"{rustc}" if rustc.exists() else f"missing toolchain at {rustc}",
        )
    )
    cargo = cargo_executable()
    checks.append(
        NativeEnvStatus(
            "cargo",
            cargo.exists(),
            str(cargo) if cargo.exists() else "cargo not found",
        )
    )
    vcvars = msvc_vcvars()
    checks.append(
        NativeEnvStatus(
            "msvc-vcvars",
            vcvars is not None,
            str(vcvars) if vcvars is not None else "vcvars64.bat not found",
        )
    )
    provider_ok = (FFMPEG_DIR / "include").is_dir() and (FFMPEG_DIR / "lib").is_dir()
    checks.append(
        NativeEnvStatus(
            "ffmpeg-provider",
            provider_ok,
            str(FFMPEG_DIR) if provider_ok else f"missing provider at {FFMPEG_DIR}",
        )
    )
    libclang_ok = LIBCLANG_DLL.is_file()
    checks.append(
        NativeEnvStatus(
            "libclang",
            libclang_ok,
            str(LIBCLANG_DLL) if libclang_ok else f"missing {LIBCLANG_DLL}",
        )
    )
    return checks


if __name__ == "__main__":
    for status in check_environment():
        marker = "ok" if status.ok else "FAIL"
        print(f"[{marker}] {status.name}: {status.detail}")
