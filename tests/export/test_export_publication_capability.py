"""Real Win32 filesystem evidence for raw publication primitives.

These tests do not monkeypatch Movix code. They exercise raw Windows file
primitives on real files so the platform capability conclusion is backed by
the filesystem rather than by an idealized order. They record primitive
behavior only; they do not select or implement any Movix publication route.
The current Export contract fail-closes an existing target and uses a
provable no-clobber primitive for a new target (see Export Backend §8); no
capture/tombstone and no ReplaceFileW restore path is used in production. On
non-Windows these tests are skipped, and the equivalent Linux physical race
evidence stays DEFERRED.
"""

from __future__ import annotations

import ctypes
import os
from ctypes import wintypes
from pathlib import Path
from sys import platform

import pytest


if platform != "win32":
    # The Win32 primitives below are resolved at import time, so the platform
    # gate has to happen before them instead of in a per-test marker.
    pytest.skip(
        "Windows publication primitives are only available on win32",
        allow_module_level=True,
    )

_GENERIC_READ = 0x80000000
_DELETE = 0x00010000
_FILE_SHARE_READ = 0x1
_FILE_SHARE_WRITE = 0x2
_FILE_SHARE_DELETE = 0x4
_OPEN_EXISTING = 3
_MOVEFILE_REPLACE_EXISTING = 0x1
_REPLACEFILE_WRITE_THROUGH = 0x1
_FILE_RENAME_INFO = 3
_INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_kernel32.CreateFileW.restype = wintypes.HANDLE
_kernel32.CreateFileW.argtypes = (
    wintypes.LPCWSTR,
    wintypes.DWORD,
    wintypes.DWORD,
    wintypes.LPVOID,
    wintypes.DWORD,
    wintypes.DWORD,
    wintypes.HANDLE,
)
_kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
_kernel32.ReplaceFileW.restype = wintypes.BOOL
_kernel32.ReplaceFileW.argtypes = (
    wintypes.LPCWSTR,
    wintypes.LPCWSTR,
    wintypes.LPCWSTR,
    wintypes.DWORD,
    wintypes.LPVOID,
    wintypes.LPVOID,
)
_kernel32.MoveFileExW.restype = wintypes.BOOL
_kernel32.MoveFileExW.argtypes = (wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD)
_kernel32.DeleteFileW.restype = wintypes.BOOL
_kernel32.DeleteFileW.argtypes = (wintypes.LPCWSTR,)
_kernel32.SetFileInformationByHandle.restype = wintypes.BOOL
_kernel32.SetFileInformationByHandle.argtypes = (
    wintypes.HANDLE,
    ctypes.c_int,
    wintypes.LPVOID,
    wintypes.DWORD,
)


class _FileRenameInfo(ctypes.Structure):
    _fields_ = (
        ("ReplaceIfExists", wintypes.BOOLEAN),
        ("RootDirectory", wintypes.HANDLE),
        ("FileNameLength", wintypes.DWORD),
        ("FileName", wintypes.WCHAR * 1),
    )


def _write(path: Path, payload: bytes) -> None:
    path.write_bytes(payload)


def _open(target: Path, access: int, share: int) -> int:
    handle = _kernel32.CreateFileW(
        str(target), access, share, None, _OPEN_EXISTING, 0, None
    )
    return int(handle or 0)


def _rename_via_handle(handle: int, new_name: Path) -> bool:
    name = str(new_name)
    length = len(name) * 2
    buffer = ctypes.create_string_buffer(ctypes.sizeof(_FileRenameInfo) + length + 2)
    info = ctypes.cast(buffer, ctypes.POINTER(_FileRenameInfo))
    info.contents.ReplaceIfExists = False
    info.contents.RootDirectory = None
    info.contents.FileNameLength = length
    ctypes.memmove(
        ctypes.addressof(buffer) + _FileRenameInfo.FileName.offset,
        name,
        length,
    )
    return bool(
        _kernel32.SetFileInformationByHandle(
            handle, _FILE_RENAME_INFO, buffer, ctypes.sizeof(buffer)
        )
    )


def test_movefile_replace_is_blocked_while_target_handle_is_open(
    tmp_path: Path,
) -> None:
    target = tmp_path / "movefile.mp4"
    replacement = tmp_path / "movefile.new"
    _write(target, b"OLD")
    _write(replacement, b"NEW")
    handle = _open(
        target,
        _GENERIC_READ,
        _FILE_SHARE_READ | _FILE_SHARE_WRITE | _FILE_SHARE_DELETE,
    )
    assert handle

    moved = _kernel32.MoveFileExW(
        str(replacement), str(target), _MOVEFILE_REPLACE_EXISTING
    )
    try:
        assert not moved
        assert target.read_bytes() == b"OLD"
    finally:
        _kernel32.CloseHandle(handle)


def test_replace_file_w_swap_is_unconditional_on_target_identity(
    tmp_path: Path,
) -> None:
    target = tmp_path / "replace.mp4"
    temp = tmp_path / "replace.tmp.mp4"
    displaced = tmp_path / "replace.displaced.mp4"
    _write(target, b"CONFIRMED-OBJECT")
    _write(temp, b"MOVIX-OUTPUT")

    swapped = _kernel32.ReplaceFileW(
        str(target), str(temp), str(displaced), _REPLACEFILE_WRITE_THROUGH, None, None
    )

    assert swapped
    # The swap always moves whatever currently occupies the target name.
    assert target.read_bytes() == b"MOVIX-OUTPUT"
    assert displaced.read_bytes() == b"CONFIRMED-OBJECT"


def test_replaced_object_audit_cannot_condition_a_later_restore(
    tmp_path: Path,
) -> None:
    target = tmp_path / "restore.mp4"
    temp = tmp_path / "restore.tmp.mp4"
    displaced = tmp_path / "restore.displaced.mp4"
    _write(target, b"CONFIRMED-OBJECT")
    _write(temp, b"MOVIX-OUTPUT")
    assert _kernel32.ReplaceFileW(
        str(target), str(temp), str(displaced), _REPLACEFILE_WRITE_THROUGH, None, None
    )

    # An external program replaces the target after the swap but before restore.
    newer = tmp_path / "restore.newer.mp4"
    _write(newer, b"NEWER-EXTERNAL-OBJECT")
    os.replace(newer, target)
    assert target.read_bytes() == b"NEWER-EXTERNAL-OBJECT"

    # The restore is a second unconditional ReplaceFileW, so it destroys the
    # newer external object instead of preserving it.
    restored = _kernel32.ReplaceFileW(
        str(target), str(displaced), None, _REPLACEFILE_WRITE_THROUGH, None, None
    )
    assert restored
    assert target.read_bytes() == b"CONFIRMED-OBJECT"
    assert not newer.exists()
    assert target.read_bytes() != b"NEWER-EXTERNAL-OBJECT"


def test_single_file_swap_while_holding_handle_does_not_block_delete(
    tmp_path: Path,
) -> None:
    target = tmp_path / "delete.mp4"
    temp = tmp_path / "delete.tmp.mp4"
    displaced = tmp_path / "delete.displaced.mp4"
    _write(target, b"CONFIRMED-OBJECT")
    _write(temp, b"MOVIX-OUTPUT")
    handle = _open(
        target, _GENERIC_READ, _FILE_SHARE_READ | _FILE_SHARE_DELETE
    )
    assert handle
    try:
        assert _kernel32.ReplaceFileW(
            str(target),
            str(temp),
            str(displaced),
            _REPLACEFILE_WRITE_THROUGH,
            None,
            None,
        )
        # FILE_SHARE_DELETE was required for ReplaceFileW, so an external
        # delete is also permitted while the handle is held.
        deleted = _kernel32.DeleteFileW(str(target))
        assert deleted
        assert not target.exists()
    finally:
        _kernel32.CloseHandle(handle)


def test_handle_scoped_rename_works_while_delete_is_denied(tmp_path: Path) -> None:
    # Candidate capture/tombstone building block only: Movix does not use this
    # primitive, because the accepted route never overwrites an existing
    # target.
    target = tmp_path / "capture.mp4"
    tombstone = tmp_path / "capture.movix-replaced.mp4"
    _write(target, b"CONFIRMED-OBJECT")
    handle = _open(target, _GENERIC_READ | _DELETE, _FILE_SHARE_READ)
    assert handle
    try:
        assert _rename_via_handle(handle, tombstone)
        assert not target.exists()
    finally:
        _kernel32.CloseHandle(handle)
    assert tombstone.read_bytes() == b"CONFIRMED-OBJECT"


def test_os_rename_is_no_clobber_on_windows(tmp_path: Path) -> None:
    source = tmp_path / "staging.tmp"
    external = tmp_path / "external.mp4"
    _write(source, b"MOVIX-OUTPUT")
    _write(external, b"EXTERNAL-OBJECT")

    with pytest.raises(FileExistsError):
        os.rename(source, external)

    assert external.read_bytes() == b"EXTERNAL-OBJECT"
    assert source.read_bytes() == b"MOVIX-OUTPUT"
