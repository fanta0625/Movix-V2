"""Private atomic publication for one frozen Export target.

The public :class:`~movix.export.ExportTargetObservation` binds the exact
target the user confirmed to a filesystem object identity. This module turns
that observation into the strongest publication the platform can offer:

- the ``replace`` intent first re-checks the observation while holding a
  share-mode handle that denies external writers on Windows, then performs an
  atomic ``ReplaceFileW`` swap that also captures the displaced object;
- the displaced object is audited against the observation, so the commit is
  decided by what was actually replaced rather than by a pre-check guess;
- when the displaced object is an external replacement, its bytes are restored
  to the target and a structured ``export_target_stale`` error is raised.

No file-system I/O happens after this module returns, and the no-clobber intent
keeps its atomic rename/hard-link race protection unchanged.
"""

from __future__ import annotations

import ctypes
import os
from ctypes import wintypes
from pathlib import Path
from uuid import uuid4

from .backend import ExportTargetObservation
from .errors import (
    ExportBackendErrorCode,
    ExportPhase,
    _export_backend_error,
)

_IS_WINDOWS = os.name == "nt"

_GENERIC_READ = 0x80000000
_FILE_SHARE_READ = 0x1
_FILE_SHARE_DELETE = 0x4
_OPEN_EXISTING = 3
_REPLACEFILE_WRITE_THROUGH = 0x1
_INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

_ERROR_FILE_NOT_FOUND = 2
_ERROR_PATH_NOT_FOUND = 3
_ERROR_ACCESS_DENIED = 5
_ERROR_SHARING_VIOLATION = 32
_ERROR_LOCK_VIOLATION = 33

_kernel32: object | None = None


def _windows_kernel32() -> object:
    global _kernel32
    if _kernel32 is None:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateFileW.restype = wintypes.HANDLE
        kernel32.CreateFileW.argtypes = (
            wintypes.LPCWSTR,
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.LPVOID,
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.HANDLE,
        )
        kernel32.CloseHandle.restype = wintypes.BOOL
        kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
        kernel32.ReplaceFileW.restype = wintypes.BOOL
        kernel32.ReplaceFileW.argtypes = (
            wintypes.LPCWSTR,
            wintypes.LPCWSTR,
            wintypes.LPCWSTR,
            wintypes.DWORD,
            wintypes.LPVOID,
            wintypes.LPVOID,
        )
        _kernel32 = kernel32
    return _kernel32


def _stale_error(
    target: Path,
    observation: ExportTargetObservation,
    reason: str,
    *,
    phase: ExportPhase,
) -> Exception:
    return _export_backend_error(
        ExportBackendErrorCode.TARGET_STALE,
        "Export target changed after the overwrite confirmation",
        phase,
        path=str(target),
        details={
            "reason": reason,
            "confirmed_existed": observation.existed,
        },
    )


def verify_target_observation(
    target: Path,
    observation: ExportTargetObservation,
    *,
    phase: ExportPhase,
) -> None:
    """Fail with a structured stale error when the target no longer matches."""
    if observation.target_path != str(target):
        raise _stale_error(
            target,
            observation,
            "observation_path_mismatch",
            phase=phase,
        )
    reason = observation.stale_reason()
    if reason is not None:
        raise _stale_error(target, observation, reason, phase=phase)


def publish_target(
    temp: Path,
    target: Path,
    *,
    replace_existing: bool,
    observation: ExportTargetObservation,
) -> None:
    """Publish the verified temporary output at the frozen target."""
    if replace_existing:
        _publish_replace(temp, target, observation)
    else:
        _publish_no_clobber(temp, target)


def _publish_no_clobber(temp: Path, target: Path) -> None:
    try:
        if _IS_WINDOWS:
            temp.rename(target)
        else:
            os.link(temp, target)
    except FileExistsError as error:
        raise _export_backend_error(
            ExportBackendErrorCode.TARGET_EXISTS,
            "Export target appeared before atomic publication",
            ExportPhase.PUBLISH,
            path=str(target),
        ) from error
    except PermissionError as error:
        raise _export_backend_error(
            ExportBackendErrorCode.PERMISSION_DENIED,
            "Atomic export publication was denied",
            ExportPhase.PUBLISH,
            path=str(target),
        ) from error
    except OSError as error:
        raise _export_backend_error(
            ExportBackendErrorCode.ATOMIC_PUBLISH_UNSUPPORTED,
            "Filesystem cannot provide the requested atomic publication",
            ExportPhase.PUBLISH,
            path=str(target),
            diagnostics=(str(error),),
        ) from error
    if not _IS_WINDOWS:
        try:
            temp.unlink()
        except OSError:
            # The hard link is already the complete published target. Cleanup
            # cannot turn that committed success into a caller-visible failure.
            pass


def _publish_replace(
    temp: Path,
    target: Path,
    observation: ExportTargetObservation,
) -> None:
    if _IS_WINDOWS:
        _windows_conditional_replace(temp, target, observation)
        return
    verify_target_observation(target, observation, phase=ExportPhase.PUBLISH)
    try:
        temp.replace(target)
    except FileExistsError as error:
        raise _export_backend_error(
            ExportBackendErrorCode.TARGET_EXISTS,
            "Export target appeared before atomic publication",
            ExportPhase.PUBLISH,
            path=str(target),
        ) from error
    except PermissionError as error:
        raise _export_backend_error(
            ExportBackendErrorCode.PERMISSION_DENIED,
            "Atomic export publication was denied",
            ExportPhase.PUBLISH,
            path=str(target),
        ) from error
    except OSError as error:
        raise _export_backend_error(
            ExportBackendErrorCode.ATOMIC_PUBLISH_UNSUPPORTED,
            "Filesystem cannot provide the requested atomic publication",
            ExportPhase.PUBLISH,
            path=str(target),
            diagnostics=(str(error),),
        ) from error


def _windows_conditional_replace(
    temp: Path,
    target: Path,
    observation: ExportTargetObservation,
) -> None:
    kernel32 = _windows_kernel32()
    handle = _open_deny_write_handle(kernel32, target, observation)
    try:
        verify_target_observation(target, observation, phase=ExportPhase.PUBLISH)
        displaced = target.with_name(
            f".{target.name}.movix-displaced-{uuid4().hex}.tmp"
        )
        _replace_file_with_backup(kernel32, target, temp, displaced, observation)
    finally:
        kernel32.CloseHandle(handle)
    if _displaced_matches(displaced, observation):
        _unlink_quietly(displaced)
        return
    _restore_displaced(kernel32, target, displaced)
    raise _stale_error(
        target,
        observation,
        "replaced_external_object",
        phase=ExportPhase.PUBLISH,
    )


def _open_deny_write_handle(
    kernel32: object,
    target: Path,
    observation: ExportTargetObservation,
) -> int:
    handle = kernel32.CreateFileW(
        str(target),
        _GENERIC_READ,
        _FILE_SHARE_READ | _FILE_SHARE_DELETE,
        None,
        _OPEN_EXISTING,
        0,
        None,
    )
    if handle == _INVALID_HANDLE_VALUE:
        error = ctypes.get_last_error()
        if error in (_ERROR_FILE_NOT_FOUND, _ERROR_PATH_NOT_FOUND):
            raise _stale_error(
                target,
                observation,
                "missing",
                phase=ExportPhase.PUBLISH,
            )
        if error in (_ERROR_SHARING_VIOLATION, _ERROR_LOCK_VIOLATION):
            raise _stale_error(
                target,
                observation,
                "in_use",
                phase=ExportPhase.PUBLISH,
            )
        if error == _ERROR_ACCESS_DENIED:
            raise _export_backend_error(
                ExportBackendErrorCode.PERMISSION_DENIED,
                "Export target could not be opened for conditional publication",
                ExportPhase.PUBLISH,
                path=str(target),
                diagnostics=(str(ctypes.WinError(error)),),
            )
        raise _export_backend_error(
            ExportBackendErrorCode.ATOMIC_PUBLISH_UNSUPPORTED,
            "Filesystem cannot provide the requested conditional publication",
            ExportPhase.PUBLISH,
            path=str(target),
            diagnostics=(str(ctypes.WinError(error)),),
        )
    return handle


def _replace_file_with_backup(
    kernel32: object,
    target: Path,
    temp: Path,
    displaced: Path,
    observation: ExportTargetObservation,
) -> None:
    if displaced.exists():
        raise _export_backend_error(
            ExportBackendErrorCode.ATOMIC_PUBLISH_UNSUPPORTED,
            "Export displaced artifact path already exists",
            ExportPhase.PUBLISH,
            path=str(displaced),
        )
    if kernel32.ReplaceFileW(
        str(target),
        str(temp),
        str(displaced),
        _REPLACEFILE_WRITE_THROUGH,
        None,
        None,
    ):
        return
    error = ctypes.get_last_error()
    if error in (_ERROR_FILE_NOT_FOUND, _ERROR_PATH_NOT_FOUND):
        raise _stale_error(
            target,
            observation,
            "missing",
            phase=ExportPhase.PUBLISH,
        )
    if error in (_ERROR_SHARING_VIOLATION, _ERROR_LOCK_VIOLATION):
        raise _stale_error(
            target,
            observation,
            "in_use",
            phase=ExportPhase.PUBLISH,
        )
    if error == _ERROR_ACCESS_DENIED:
        raise _export_backend_error(
            ExportBackendErrorCode.PERMISSION_DENIED,
            "Atomic export publication was denied",
            ExportPhase.PUBLISH,
            path=str(target),
            diagnostics=(str(ctypes.WinError(error)),),
        )
    raise _export_backend_error(
        ExportBackendErrorCode.ATOMIC_PUBLISH_UNSUPPORTED,
        "Filesystem cannot provide the requested atomic publication",
        ExportPhase.PUBLISH,
        path=str(target),
        diagnostics=(str(ctypes.WinError(error)),),
    )


def _displaced_matches(
    displaced: Path,
    observation: ExportTargetObservation,
) -> bool:
    try:
        status = os.stat(displaced)
    except OSError:
        return False
    return (
        observation.existed
        and observation.device == status.st_dev
        and observation.file_id == status.st_ino
    )


def _restore_displaced(kernel32: object, target: Path, displaced: Path) -> None:
    if kernel32.ReplaceFileW(
        str(target),
        str(displaced),
        None,
        _REPLACEFILE_WRITE_THROUGH,
        None,
        None,
    ):
        return
    error = ctypes.get_last_error()
    raise _export_backend_error(
        ExportBackendErrorCode.TARGET_STALE,
        "Export target changed after the overwrite confirmation and the "
        "external object could not be restored",
        ExportPhase.PUBLISH,
        path=str(target),
        details={"preserved_at": str(displaced)},
        diagnostics=(str(ctypes.WinError(error)),),
    )


def _unlink_quietly(path: Path) -> None:
    try:
        path.unlink()
    except OSError:
        pass


__all__ = ["publish_target", "verify_target_observation"]
