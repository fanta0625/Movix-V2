"""Loader for the optional local native Program Preview execution boundary.

The Rust extension is built as ``movix._native`` by
``tools/native/build_native.py``. It owns the physical video decode session and
the Preview audio work scheduler.  On Windows its FFmpeg provider DLLs must be
discoverable; this loader adds the package directory and any explicitly
configured provider directory with ``os.add_dll_directory`` before importing.
On Linux the provider's shared libraries are installed next to the extension and
the extension carries ``RUNPATH $ORIGIN``, so the dynamic loader needs no
environment variable and this loader has nothing to configure.  It never falls
back to a second decoder: a missing module is a typed media dependency failure.
"""

from __future__ import annotations

import os
from importlib import import_module
from importlib.util import find_spec
from types import ModuleType

from .errors import _media_error

_FFMPEG_DLL_DIR_ENV = "MOVIX_FFMPEG_DLL_DIR"
"""Optional ``os.pathsep``-separated FFmpeg provider DLL directories."""

_DLL_DIRECTORY_HANDLES: list[object] = []
"""Kept alive for the process lifetime so the DLL search path stays valid."""

_LOADED_MODULE: ModuleType | None = None


def native_module_available() -> bool:
    """True when the native extension module can be found for import."""

    if _LOADED_MODULE is not None:
        return True
    return find_spec("movix._native") is not None


def load_native_module() -> ModuleType:
    """Import and cache ``movix._native`` or raise a typed media failure."""

    global _LOADED_MODULE
    if _LOADED_MODULE is not None:
        return _LOADED_MODULE
    _configure_dll_directories()
    try:
        module = import_module("movix._native")
    except ImportError as error:
        raise _media_error(
            "media_dependency_missing",
            "The native Program Preview video session is not built. Run "
            "python tools/native/build_native.py with the FFmpeg provider "
            "configured.",
        ) from error
    _LOADED_MODULE = module
    return module


def _configure_dll_directories() -> None:
    if os.name != "nt":
        return
    add_dll_directory = getattr(os, "add_dll_directory", None)
    if add_dll_directory is None:
        return
    candidates = [
        os.path.dirname(os.path.abspath(__file__)),
    ]
    configured = os.environ.get(_FFMPEG_DLL_DIR_ENV)
    if configured:
        candidates.extend(
            entry for entry in configured.split(os.pathsep) if entry
        )
    for candidate in candidates:
        if not candidate or not os.path.isdir(candidate):
            continue
        try:
            _DLL_DIRECTORY_HANDLES.append(add_dll_directory(candidate))
        except OSError:
            continue


__all__ = ["load_native_module", "native_module_available"]
