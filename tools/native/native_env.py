"""Shared provisioning values for the local Rust Program Preview build.

This module is the single source of truth for where the native toolchain and
downloaded providers live.  It is intentionally import-only: nothing here
downloads, writes, or mutates the environment on import.  ``prepare_native_env``
provisions the resources, ``check_native_env`` verifies them, and
``build_native``/``run_cargo`` consume :func:`environment` to build and test.

Three platforms are described by ``native/env_manifest.json``: ``windows-x64``
(MSVC toolchain, BtbN shared DLL provider, PyPI ``libclang``), ``linux-x64``
(system Rust/GCC/libclang plus the BtbN shared-library provider) and
``linux-loong64`` (rustup ``loongarch64-unknown-linux-gnu`` toolchain, system
GCC/libclang, and an FFmpeg provider built from the official release tarball
because no LoongArch64 shared build is published).  The module selects the
current platform's record; a platform without a record is a hard failure, never
a guess.

Environment variables are applied per-process by callers (``subprocess``
``env=``) instead of mutating the machine or user environment.
"""

from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
NATIVE_DEPS = REPO_ROOT / ".native-deps"
MANIFEST_PATH = REPO_ROOT / "native" / "env_manifest.json"

WINDOWS_PLATFORM = "windows-x64"
LINUX_PLATFORM = "linux-x64"
LINUX_LOONG64_PLATFORM = "linux-loong64"

_LINUX_MACHINES = {
    "x86_64": LINUX_PLATFORM,
    "amd64": LINUX_PLATFORM,
    "loongarch64": LINUX_LOONG64_PLATFORM,
    "loong64": LINUX_LOONG64_PLATFORM,
}


def current_platform() -> str:
    """Return the manifest platform key for this interpreter's platform."""

    if sys.platform == "win32":
        return WINDOWS_PLATFORM
    if sys.platform.startswith("linux"):
        record = _LINUX_MACHINES.get(platform.machine().lower())
        if record is not None:
            return record
        raise SystemExit(
            "The native Program Preview build has no record for Linux "
            f"machine {platform.machine()!r}. Supported platforms are "
            f"{WINDOWS_PLATFORM}, {LINUX_PLATFORM} and "
            f"{LINUX_LOONG64_PLATFORM}."
        )
    raise SystemExit(
        f"The native Program Preview build has no provider for {sys.platform!r}. "
        f"It is built for {WINDOWS_PLATFORM}, {LINUX_PLATFORM} and "
        f"{LINUX_LOONG64_PLATFORM}."
    )


def _load_manifest() -> dict[str, object]:
    with MANIFEST_PATH.open(encoding="utf-8") as handle:
        return json.load(handle)


def _platform_manifest() -> dict[str, object]:
    manifest = _load_manifest()
    platforms = manifest.get("platforms")
    if not isinstance(platforms, dict):
        raise SystemExit(f"{MANIFEST_PATH} has no 'platforms' section")
    entry = platforms.get(current_platform())
    if not isinstance(entry, dict):
        raise SystemExit(
            f"{MANIFEST_PATH} has no record for platform {current_platform()!r}"
        )
    return entry


def load_manifest() -> dict[str, object]:
    """Return the machine-readable native environment manifest."""

    return _load_manifest()


_PLATFORM = _platform_manifest()

_FFMPEG = _PLATFORM.get("ffmpeg")
assert isinstance(_FFMPEG, dict)
_RUST = _PLATFORM.get("rust")
assert isinstance(_RUST, dict)
_LIBCLANG = _PLATFORM.get("libclang")
assert isinstance(_LIBCLANG, dict)

FFMPEG_PROVIDER_DIRNAME = Path(str(_FFMPEG["install_dir"])).name
FFMPEG_DIR = REPO_ROOT / str(_FFMPEG["install_dir"])
FFMPEG_ARCHIVE_NAME = str(_FFMPEG["asset"])
FFMPEG_ARCHIVE = NATIVE_DEPS / FFMPEG_ARCHIVE_NAME
FFMPEG_URL = str(_FFMPEG["url"])
FFMPEG_SHA256 = str(_FFMPEG["sha256"])

#: Provider build record for platforms without a published shared provider.
#: ``None`` means the pinned archive already contains the development provider.
_FFMPEG_BUILD = _FFMPEG.get("build")
FFMPEG_BUILD: dict[str, object] | None = (
    _FFMPEG_BUILD if isinstance(_FFMPEG_BUILD, dict) else None
)
FFMPEG_SOURCE_BUILD = (
    FFMPEG_BUILD is not None and FFMPEG_BUILD.get("mode") == "source"
)

LIBCLANG_DIR = NATIVE_DEPS / "llvm" / "bin"
LIBCLANG_LIBRARY = LIBCLANG_DIR / (
    "libclang.dll" if sys.platform == "win32" else "libclang.so"
)
LIBCLANG_PACKAGE = f"libclang=={_LIBCLANG.get('version', '18.1.1')}"
LIBCLANG_SHA256 = str(_LIBCLANG.get("sha256", ""))

RUST_CHANNEL = str(_RUST["channel"])
RUSTUP_INIT_URL = str(_RUST.get("rustup_init_url", ""))
RUSTUP_INIT_SHA256 = str(_RUST.get("rustup_init_sha256", ""))

CARGO_TARGET_DIR = NATIVE_DEPS / "target"

_MSVC_VCVARS = Path(str(_PLATFORM.get("msvc", {}).get("vcvars", "")))

_MSVC_ENV_CACHE: dict[str, str] | None = None


@dataclass(frozen=True, slots=True)
class NativeEnvStatus:
    """A single verification result for the native build environment."""

    name: str
    ok: bool
    detail: str


def platform_manifest() -> dict[str, object]:
    """Return this platform's manifest record."""

    return _PLATFORM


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
    found = shutil.which(name)
    return Path(found) if found else Path("cargo")


def msvc_vcvars() -> Path | None:
    configured = os.environ.get("MOVIX_MSVC_VCVARS")
    if configured:
        return Path(configured)
    if str(_MSVC_VCVARS) and _MSVC_VCVARS.is_file():
        return _MSVC_VCVARS
    return None


def _with_provider_on_path(env: dict[str, str]) -> dict[str, str]:
    # Windows keeps the runtime DLLs in bin/, the Linux provider in lib/.
    provider_runtime = FFMPEG_DIR / ("bin" if os.name == "nt" else "lib")
    if not provider_runtime.is_dir():
        return env
    key = "PATH" if os.name == "nt" else "LD_LIBRARY_PATH"
    entries = [entry for entry in env.get(key, "").split(os.pathsep) if entry]
    value = str(provider_runtime)
    if value not in entries:
        entries.insert(0, value)
    env[key] = os.pathsep.join(entries)
    return env


def clang_include_dir() -> Path | None:
    """Return the Clang C builtin-header directory used by bindgen.

    ``ffmpeg-sys-next`` and ``thorvg-sys`` generate their bindings with libclang,
    which needs the compiler's builtin headers (``stddef.h``/``stdbool.h``/
    ``stdint.h``).  On Windows the pinned PyPI ``libclang`` package is used with
    MSVC headers already on the include path, so no extra argument is needed.
    On Linux the headers live in the Clang resource directory; when only a
    shared ``libclang`` is installed, the compiler's own include directory is
    used instead.
    """

    if sys.platform == "win32":
        return None
    configured = os.environ.get("MOVIX_CLANG_INCLUDE_DIR")
    if configured:
        candidate = Path(configured)
        return candidate if candidate.is_dir() else None
    for candidate in sorted(LIBCLANG_DIR.glob("../lib/clang/*/include")):
        if (candidate / "stdbool.h").is_file():
            return candidate.resolve()
    clang = shutil.which("clang")
    if clang:
        result = subprocess.run(
            [clang, "-print-resource-dir"],
            capture_output=True,
            check=False,
            text=True,
        )
        if result.returncode == 0:
            resource = Path(result.stdout.strip()) / "include"
            if (resource / "stdbool.h").is_file():
                return resource
    for pattern in ("/usr/lib/llvm-*/lib/clang/*/include",):
        for candidate in sorted(Path("/").glob(pattern.lstrip("/"))):
            if (candidate / "stdbool.h").is_file():
                return candidate
    compiler = os.environ.get("CC") or "cc"
    result = subprocess.run(
        [compiler, "-print-file-name=include"],
        capture_output=True,
        check=False,
        text=True,
    )
    if result.returncode == 0:
        candidate = Path(result.stdout.strip())
        if (candidate / "stdbool.h").is_file():
            return candidate
    return None


def libclang_dir() -> Path:
    """Return the directory bindgen searches for ``libclang``."""

    configured = os.environ.get("MOVIX_LIBCLANG_DIR") or os.environ.get(
        "LIBCLANG_PATH"
    )
    if configured:
        return Path(configured)
    if sys.platform != "win32":
        # The Debian multiarch directory name carries the architecture, so the
        # search is not x86-specific.  The historical x86_64 path is checked
        # first to keep the verified linux-x64 result stable.
        candidates = [Path("/usr/lib/x86_64-linux-gnu")]
        candidates.extend(
            sorted(path for path in Path("/usr/lib").glob("*-linux-gnu*"))
        )
        for library in candidates:
            if (library / "libclang.so").exists() or list(
                library.glob("libclang-*.so.*")
            ):
                return library
    return LIBCLANG_DIR


def environment() -> dict[str, str]:
    """Return the process-level environment for a native build or test run."""

    env = dict(os.environ)
    env.update(
        {
            "RUSTUP_HOME": str(rustup_home()),
            "CARGO_HOME": str(cargo_home()),
            "CARGO_TARGET_DIR": str(CARGO_TARGET_DIR),
            "MOVIX_FFMPEG_DIR": str(FFMPEG_DIR),
            "FFMPEG_DIR": str(FFMPEG_DIR),
            "LIBCLANG_PATH": str(libclang_dir()),
            "PYO3_PYTHON": sys.executable,
        }
    )
    if os.name == "nt":
        env["MOVIX_FFMPEG_DLL_DIR"] = str(FFMPEG_DIR / "bin")
    include = clang_include_dir()
    if include is not None:
        env["BINDGEN_EXTRA_CLANG_ARGS"] = f"-isystem {include}"
    return _with_provider_on_path(env)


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
    env = _with_provider_on_path(env)
    _MSVC_ENV_CACHE = env
    return dict(env)


def check_environment() -> list[NativeEnvStatus]:
    """Return the list of native build environment checks."""

    checks: list[NativeEnvStatus] = []
    rustc = installed_rustc()
    cargo = cargo_executable()
    system_rust = shutil.which("rustc" if os.name != "nt" else "rustc.exe")
    toolchain_ok = rustc.exists() or system_rust is not None
    checks.append(
        NativeEnvStatus(
            "rust-toolchain",
            toolchain_ok,
            str(rustc) if rustc.exists() else (system_rust or "rustc not found"),
        )
    )
    checks.append(
        NativeEnvStatus(
            "cargo",
            cargo.exists(),
            str(cargo) if cargo.exists() else "cargo not found",
        )
    )
    if os.name == "nt":
        vcvars = msvc_vcvars()
        checks.append(
            NativeEnvStatus(
                "msvc-vcvars",
                vcvars is not None,
                str(vcvars) if vcvars is not None else "vcvars64.bat not found",
            )
        )
    provider_ok = (FFMPEG_DIR / "include").is_dir() and (
        FFMPEG_DIR / "lib"
    ).is_dir()
    checks.append(
        NativeEnvStatus(
            "ffmpeg-provider",
            provider_ok,
            str(FFMPEG_DIR) if provider_ok else f"missing provider at {FFMPEG_DIR}",
        )
    )
    directory = libclang_dir()
    libclang_ok = (directory / LIBCLANG_LIBRARY.name).is_file() or bool(
        list(directory.glob("libclang-*.*"))
    )
    checks.append(
        NativeEnvStatus(
            "libclang",
            libclang_ok,
            str(directory) if libclang_ok else f"missing libclang in {directory}",
        )
    )
    if os.name != "nt":
        # The Windows build uses the pinned PyPI libclang with the MSVC
        # headers already on the include path.
        include = clang_include_dir()
        checks.append(
            NativeEnvStatus(
                "clang-include",
                include is not None,
                str(include)
                if include is not None
                else "clang builtin headers not found",
            )
        )
    return checks


if __name__ == "__main__":
    for status in check_environment():
        marker = "ok" if status.ok else "FAIL"
        print(f"[{marker}] {status.name}: {status.detail}")
