"""Private at-rest storage for AI provider API keys.

Owner: ``movix.app``. This module owns *where* an API key lives and is the only
code allowed to read or write the secret bytes. It is not Project state: a key
never enters Project JSON, a Workspace session, conversation history, recovery
candidates, Diagnostics or a log record.

Storage policy (Windows, the current release gate):

* the secret is encrypted with the platform user-scope DPAPI
  (``CryptProtectData`` with an application entropy value and no UI prompt), so
  the ciphertext is bound to the signed-in Windows user;
* the ciphertext is written atomically to a per-user application-data directory,
  one file per provider kind, and is never written next to a Project;
* a platform without a secure store reports ``api_key_storage_unavailable``
  instead of falling back to a plain-text file.

Each record also carries a **binding token** inside the same authenticated
ciphertext. The binding names the sending target the key was saved for (the
provider kind plus the normalized endpoint, produced by the gateway). A record
whose binding does not match the caller's current target is never returned:
``load`` raises ``api_key_binding_mismatch`` instead. That makes "key belongs
to a different endpoint" a property of the stored record itself, not something
a failed compensation delete or a disabled button has to enforce, and it
survives process restarts and reconstructed gateways.

Every failure is typed. No message, detail or ``__repr__`` of this module
contains the secret, and the plaintext key never leaves ``load``/``save``
arguments.
"""

from __future__ import annotations

import ctypes
import errno
import json
import os
import re
import sys
import tempfile
from enum import Enum
from pathlib import Path
from typing import Protocol

__all__ = ()


#: Current record format: ``DPAPI({"binding": ..., "key": ...})``. The retired
#: v1 record carried a bare key and has no binding, so it is never usable.
_CREDENTIAL_FILE_MAGIC = b"MOVIX-AI-APIKEY-2\n"
_RETIRED_CREDENTIAL_FILE_MAGIC = b"MOVIX-AI-APIKEY-1\n"
_CREDENTIAL_ENTROPY = b"movix.ai.api-key.v1"
_CRYPTPROTECT_UI_FORBIDDEN = 0x01
_MAX_API_KEY_LENGTH = 8_192
_MAX_BINDING_LENGTH = 1_024
_PROVIDER_ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,31}$")
_ENVIRONMENT_ROOT_VARIABLE = "MOVIX_AI_CREDENTIAL_DIR"


class ApiKeyFailureCode(str, Enum):
    """Closed failure codes of the credential store."""

    STORAGE_UNAVAILABLE = "api_key_storage_unavailable"
    MISSING = "api_key_missing"
    INVALID_KEY = "api_key_invalid"
    READ_FAILED = "api_key_read_failed"
    WRITE_FAILED = "api_key_write_failed"
    DELETE_FAILED = "api_key_delete_failed"
    #: The stored key was saved for a different sending target.
    BINDING_MISMATCH = "api_key_binding_mismatch"
    #: The stored record predates binding and cannot be trusted for any target.
    UNBOUND = "api_key_unbound"


class ApiKeyFailure(Exception):
    """Typed credential failure that never carries the secret itself."""

    def __init__(
        self,
        code: ApiKeyFailureCode,
        message: str,
        **details: object,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = dict(details)

    def __repr__(self) -> str:
        return (
            f"ApiKeyFailure(code={self.code.value!r}, "
            f"message={self.message!r})"
        )


def _require_provider_id(provider_id: object) -> str:
    if not isinstance(provider_id, str) or not _PROVIDER_ID_PATTERN.match(
        provider_id
    ):
        raise ApiKeyFailure(
            ApiKeyFailureCode.INVALID_KEY,
            "The provider identifier cannot address a stored key.",
            provider_id=repr(provider_id),
        )
    return provider_id


def _require_binding(binding: object) -> str:
    if not isinstance(binding, str) or not binding:
        raise ApiKeyFailure(
            ApiKeyFailureCode.INVALID_KEY,
            "A credential binding token is required.",
        )
    if len(binding) > _MAX_BINDING_LENGTH:
        raise ApiKeyFailure(
            ApiKeyFailureCode.INVALID_KEY,
            "The credential binding token is too long.",
        )
    if any(character < " " or character == "\x7f" for character in binding):
        raise ApiKeyFailure(
            ApiKeyFailureCode.INVALID_KEY,
            "The credential binding token has control characters.",
        )
    return binding


def _require_api_key(api_key: object) -> str:
    if not isinstance(api_key, str):
        raise ApiKeyFailure(
            ApiKeyFailureCode.INVALID_KEY,
            "The API key must be text.",
        )
    value = api_key.strip()
    if not value:
        raise ApiKeyFailure(
            ApiKeyFailureCode.INVALID_KEY,
            "The API key is empty.",
        )
    if len(value) > _MAX_API_KEY_LENGTH:
        raise ApiKeyFailure(
            ApiKeyFailureCode.INVALID_KEY,
            "The API key is longer than any provider accepts.",
        )
    if any(character.isspace() for character in value):
        raise ApiKeyFailure(
            ApiKeyFailureCode.INVALID_KEY,
            "The API key contains whitespace.",
        )
    return value


def default_api_key_root() -> Path | None:
    """Return the per-user credential directory, or ``None`` when unknown.

    ``MOVIX_AI_CREDENTIAL_DIR`` overrides it for tests and packaging harnesses;
    an unresolvable home directory disables storage instead of writing
    somewhere unexpected.
    """

    override = os.environ.get(_ENVIRONMENT_ROOT_VARIABLE)
    if override:
        return Path(override)
    try:
        home = Path.home()
    except (RuntimeError, KeyError):
        return None
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA", home / "AppData" / "Local"))
        return base / "Movix" / "ai" / "credentials"
    return home / ".local" / "share" / "movix" / "ai" / "credentials"


class _SecretProtector(Protocol):
    """Minimal protect/unprotect surface of the platform cipher."""

    def protect(self, data: bytes) -> bytes:
        ...

    def unprotect(self, data: bytes) -> bytes:
        ...


class ApiKeyStore:
    """Port of the one credential store used by the AI provider gateway."""

    def present(self, provider_id: str) -> bool:
        """Return whether a stored key exists, without decrypting it."""

        raise NotImplementedError

    def load(self, provider_id: str, *, binding: str) -> str:
        """Return the stored key for this binding or raise ``ApiKeyFailure``.

        A record saved for another sending target raises
        ``api_key_binding_mismatch``; its secret is never returned.
        """

        raise NotImplementedError

    def save(self, provider_id: str, api_key: str, *, binding: str) -> None:
        """Store one key for this binding, replacing the previous record."""

        raise NotImplementedError

    def delete(self, provider_id: str) -> None:
        """Remove the stored key; deleting an absent key is not a failure."""

        raise NotImplementedError


class UnavailableApiKeyStore(ApiKeyStore):
    """Store used when this platform has no accepted secure backend.

    It never degrades to plain text: every operation reports the same typed
    failure so the Assistant settings page can explain the limitation.
    """

    def __init__(
        self,
        reason: str = "No secure credential store here.",
    ) -> None:
        self.reason = reason

    def present(self, provider_id: str) -> bool:
        return False

    def load(self, provider_id: str, *, binding: str) -> str:
        raise self._unavailable()

    def save(self, provider_id: str, api_key: str, *, binding: str) -> None:
        raise self._unavailable()

    def delete(self, provider_id: str) -> None:
        raise self._unavailable()

    def _unavailable(self) -> ApiKeyFailure:
        return ApiKeyFailure(
            ApiKeyFailureCode.STORAGE_UNAVAILABLE,
            self.reason,
        )


class _DataBlob(ctypes.Structure):
    """``DATA_BLOB`` used by the DPAPI entry points."""

    _fields_ = (
        ("cbData", ctypes.c_uint32),
        ("pbData", ctypes.POINTER(ctypes.c_char)),
    )


class _WindowsDpapiProtector:
    """Bind one byte string to the current Windows user with DPAPI."""

    def __init__(self, entropy: bytes = _CREDENTIAL_ENTROPY) -> None:
        self._entropy = entropy

    def protect(self, data: bytes) -> bytes:
        return self._crypt(data, protect=True)

    def unprotect(self, data: bytes) -> bytes:
        return self._crypt(data, protect=False)

    def _crypt(self, data: bytes, *, protect: bool) -> bytes:
        crypt32 = getattr(ctypes.windll, "crypt32", None)
        kernel32 = getattr(ctypes.windll, "kernel32", None)
        if crypt32 is None or kernel32 is None:
            raise OSError(errno.ENOSYS, "DPAPI is unavailable")
        in_buffer = ctypes.create_string_buffer(bytes(data), len(data))
        entropy_buffer = ctypes.create_string_buffer(
            self._entropy,
            len(self._entropy),
        )
        in_blob = _DataBlob(
            len(data),
            ctypes.cast(in_buffer, ctypes.POINTER(ctypes.c_char)),
        )
        entropy_blob = _DataBlob(
            len(self._entropy),
            ctypes.cast(entropy_buffer, ctypes.POINTER(ctypes.c_char)),
        )
        out_blob = _DataBlob()
        entry = (
            crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
        )
        entry.argtypes = [
            ctypes.POINTER(_DataBlob),
            ctypes.c_void_p,
            ctypes.POINTER(_DataBlob),
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_uint32,
            ctypes.POINTER(_DataBlob),
        ]
        entry.restype = ctypes.c_int
        arguments = (
            ctypes.byref(in_blob),
            None,
            ctypes.byref(entropy_blob),
            None,
            None,
            _CRYPTPROTECT_UI_FORBIDDEN,
            ctypes.byref(out_blob),
        )
        if not entry(*arguments):
            raise ctypes.WinError()
        try:
            return ctypes.string_at(out_blob.pbData, out_blob.cbData)
        finally:
            kernel32.LocalFree(
                ctypes.cast(out_blob.pbData, ctypes.c_void_p)
            )


class WindowsDpapiApiKeyStore(ApiKeyStore):
    """Per-user DPAPI store under one application-data directory."""

    def __init__(
        self,
        root: Path | None,
        *,
        protector: _SecretProtector | None = None,
    ) -> None:
        self.root = root
        self._protector = (
            _WindowsDpapiProtector() if protector is None else protector
        )

    def present(self, provider_id: str) -> bool:
        provider_id = _require_provider_id(provider_id)
        path = self._path(provider_id)
        return path is not None and path.is_file()

    def load(self, provider_id: str, *, binding: str) -> str:
        provider_id = _require_provider_id(provider_id)
        expected = _require_binding(binding)
        path = self._path(provider_id)
        if path is None:
            raise ApiKeyFailure(
                ApiKeyFailureCode.STORAGE_UNAVAILABLE,
                "No secure credential directory is available.",
            )
        try:
            payload = path.read_bytes()
        except FileNotFoundError:
            raise ApiKeyFailure(
                ApiKeyFailureCode.MISSING,
                "No API key is stored for this provider.",
                provider=provider_id,
            ) from None
        except OSError as error:
            raise ApiKeyFailure(
                ApiKeyFailureCode.READ_FAILED,
                "The stored API key could not be read.",
                error=error.__class__.__name__,
            ) from None
        if payload.startswith(_RETIRED_CREDENTIAL_FILE_MAGIC):
            raise ApiKeyFailure(
                ApiKeyFailureCode.UNBOUND,
                "The stored API key predates configuration binding.",
                provider=provider_id,
            )
        if not payload.startswith(_CREDENTIAL_FILE_MAGIC):
            raise ApiKeyFailure(
                ApiKeyFailureCode.READ_FAILED,
                "The stored API key file is not one this build wrote.",
                provider=provider_id,
            )
        try:
            plain = self._protector.unprotect(
                payload[len(_CREDENTIAL_FILE_MAGIC):]
            )
        except OSError as error:
            raise ApiKeyFailure(
                ApiKeyFailureCode.READ_FAILED,
                "The stored API key could not be decrypted for this user.",
                error=error.__class__.__name__,
            ) from None
        try:
            record = json.loads(plain.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise ApiKeyFailure(
                ApiKeyFailureCode.READ_FAILED,
                "The stored API key record is not readable text.",
                provider=provider_id,
            ) from None
        if (
            not isinstance(record, dict)
            or set(record) != {"binding", "key"}
            or not isinstance(record.get("binding"), str)
            or not isinstance(record.get("key"), str)
        ):
            raise ApiKeyFailure(
                ApiKeyFailureCode.READ_FAILED,
                "The stored API key record has no readable shape.",
                provider=provider_id,
            )
        if record["binding"] != expected:
            raise ApiKeyFailure(
                ApiKeyFailureCode.BINDING_MISMATCH,
                "The stored API key belongs to a different endpoint.",
                provider=provider_id,
            )
        return _require_api_key(record["key"])

    def save(self, provider_id: str, api_key: str, *, binding: str) -> None:
        provider_id = _require_provider_id(provider_id)
        value = _require_api_key(api_key)
        expected = _require_binding(binding)
        path = self._path(provider_id, create=True)
        if path is None:
            raise ApiKeyFailure(
                ApiKeyFailureCode.STORAGE_UNAVAILABLE,
                "No secure credential directory is available.",
            )
        try:
            blob = self._protector.protect(
                json.dumps(
                    {"binding": expected, "key": value},
                    ensure_ascii=True,
                    sort_keys=True,
                    separators=(",", ":"),
                ).encode("utf-8")
            )
        except OSError as error:
            raise ApiKeyFailure(
                ApiKeyFailureCode.WRITE_FAILED,
                "The API key could not be encrypted for this user.",
                error=error.__class__.__name__,
            ) from None
        payload = _CREDENTIAL_FILE_MAGIC + blob
        temporary: str | None = None
        try:
            handle, temporary = tempfile.mkstemp(
                prefix=".movix-ai-key-",
                dir=str(path.parent),
            )
            with os.fdopen(handle, "wb") as stream:
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
            temporary = None
        except OSError as error:
            raise ApiKeyFailure(
                ApiKeyFailureCode.WRITE_FAILED,
                "The API key could not be written to the secure store.",
                error=error.__class__.__name__,
            ) from None
        finally:
            if temporary is not None:
                try:
                    os.unlink(temporary)
                except OSError:
                    pass

    def delete(self, provider_id: str) -> None:
        provider_id = _require_provider_id(provider_id)
        path = self._path(provider_id)
        if path is None:
            raise ApiKeyFailure(
                ApiKeyFailureCode.STORAGE_UNAVAILABLE,
                "No secure credential directory is available.",
            )
        try:
            path.unlink()
        except FileNotFoundError:
            return
        except OSError as error:
            raise ApiKeyFailure(
                ApiKeyFailureCode.DELETE_FAILED,
                "The stored API key could not be removed.",
                error=error.__class__.__name__,
            ) from None

    def _path(self, provider_id: str, *, create: bool = False) -> Path | None:
        root = self.root
        if root is None:
            return None
        if create:
            try:
                root.mkdir(parents=True, exist_ok=True)
            except OSError as error:
                raise ApiKeyFailure(
                    ApiKeyFailureCode.WRITE_FAILED,
                    "The secure credential directory could not be created.",
                    error=error.__class__.__name__,
                ) from None
        return root / f"{provider_id}.credential"


def default_api_key_store(root: Path | None = None) -> ApiKeyStore:
    """Return the store for the current platform.

    Only Windows has an accepted secure backend in this build; every other
    platform reports ``api_key_storage_unavailable`` rather than writing the
    secret in a form another user or process could read.
    """

    directory = default_api_key_root() if root is None else root
    if sys.platform != "win32":
        return UnavailableApiKeyStore(
            "This platform has no accepted secure credential store yet."
        )
    if directory is None:
        return UnavailableApiKeyStore(
            "No per-user application data directory is available."
        )
    return WindowsDpapiApiKeyStore(directory)
