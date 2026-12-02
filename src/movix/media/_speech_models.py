"""On-demand speech model store for local transcription.

Owner: ``movix.media``. This module is the only place that knows which speech
models Movix may run, where they are stored and how a download becomes usable:

* the **catalogue** is closed. Every model is pinned to one repository revision
  and every file carries its exact byte size and SHA-256, so a changed file is a
  refusal instead of a silently different transcription;
* weights are **never** bundled with Movix and never committed. They are
  downloaded only after the user explicitly asks for them, straight over HTTPS
  from the pinned revision;
* a download is written into a staging directory next to the final one, hashed
  while it is written, and only *published* by renaming that directory once
  every file verified. An interrupted or corrupt download therefore never looks
  installed, and the published directory is what offline transcription reads;
* nothing here touches the Project, history, dirty state, revision or any
  persisted document, and nothing is ever uploaded.

The model directory is derived data that can be deleted and rebuilt; it lives
under the per-user application data directory (``MOVIX_SPEECH_MODEL_DIR``
overrides it). No third-party import happens here: the recogniser module loads
``faster_whisper`` lazily, so importing this store works in a build without the
optional dependency.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import socket
import urllib.error
import urllib.request
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Callable

from .errors import MediaError, _media_error

__all__ = ()

#: Identity of the model store layout (the manifest written on publication).
SPEECH_MODEL_STORE_SCHEMA = "movix.media.speech-model-store.v1"

#: The manifest file that marks one published, fully verified model directory.
SPEECH_MODEL_MANIFEST = "movix-model.json"

#: Staging directory prefix; a leftover one is always incomplete by definition.
_STAGING_PREFIX = ".staging-"

#: Network read size. One chunk is the only network buffer this module holds.
_DOWNLOAD_CHUNK = 1 << 20

#: Whole-request network timeout, in seconds.
_DOWNLOAD_TIMEOUT = 60.0


class SpeechModelErrorCode(str, Enum):
    """Closed failure vocabulary of the model store."""

    UNKNOWN_MODEL = "speech_model_unknown"
    STORE_UNAVAILABLE = "speech_model_store_unavailable"
    DOWNLOAD_FAILED = "speech_model_download_failed"
    VERIFY_FAILED = "speech_model_verify_failed"
    WRITE_FAILED = "speech_model_write_failed"


class SpeechModelDownloadCancelled(Exception):
    """Cooperative cancellation marker; never reported as a store failure."""


@dataclass(frozen=True, slots=True)
class SpeechModelFile:
    """One pinned file of one model."""

    name: str
    url: str
    size_bytes: int
    sha256: str

    def __post_init__(self) -> None:
        for name in ("name", "url", "sha256"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value:
                raise TypeError(f"{name} must be a non-empty string")
        if (
            isinstance(self.size_bytes, bool)
            or not isinstance(self.size_bytes, int)
            or self.size_bytes <= 0
        ):
            raise TypeError("size_bytes must be a positive int")
        if len(self.sha256) != 64 or any(
            character not in "0123456789abcdef" for character in self.sha256
        ):
            raise ValueError("sha256 must be 64 lowercase hex characters")


@dataclass(frozen=True, slots=True)
class SpeechModel:
    """One downloadable speech model, pinned to a single repository revision.

    ``display_name``, ``download_size_bytes`` and ``licence`` are what the first
    use must show before any byte is fetched; ``model_id`` plus ``revision`` is
    the local directory identity, so a re-pinned model never reuses an older
    directory.
    """

    model_id: str
    display_name: str
    repository: str
    revision: str
    description: str
    licence: str
    licence_url: str
    author: str
    source_page: str
    multilingual: bool
    files: tuple[SpeechModelFile, ...]

    def __post_init__(self) -> None:
        for name in (
            "model_id",
            "display_name",
            "repository",
            "revision",
            "description",
            "licence",
            "licence_url",
            "author",
            "source_page",
        ):
            value = getattr(self, name)
            if not isinstance(value, str) or not value:
                raise TypeError(f"{name} must be a non-empty string")
        if not isinstance(self.multilingual, bool):
            raise TypeError("multilingual must be a bool")
        if not isinstance(self.files, tuple) or not self.files:
            raise ValueError("files must be a non-empty tuple")
        if len(self.revision) < 12:
            raise ValueError("revision must be a pinned commit identity")
        if any(not isinstance(item, SpeechModelFile) for item in self.files):
            raise TypeError("files must contain SpeechModelFile values")
        names = [item.name for item in self.files]
        if len(set(names)) != len(names):
            raise ValueError("file names must be unique")

    @property
    def download_size_bytes(self) -> int:
        return sum(item.size_bytes for item in self.files)


def _pinned_file(
    repository: str,
    revision: str,
    name: str,
    sha256: str,
    size_bytes: int,
) -> SpeechModelFile:
    """One file URL of a pinned ``faster-whisper`` conversion repository.

    ``faster-whisper`` runs CTranslate2 models, so the pinned files are the
    CTranslate2 conversion of the OpenAI weights (``model.bin`` plus the
    tokenizer and vocabulary of that same revision), not the ``safetensors``
    originals, which that runtime cannot execute.
    """

    return SpeechModelFile(
        name=name,
        url=(
            f"https://huggingface.co/{repository}/resolve/{revision}/{name}"
        ),
        size_bytes=size_bytes,
        sha256=sha256,
    )


_MULTILINGUAL_LICENCE = (
    "MIT (OpenAI Whisper weights); CTranslate2 conversion: Apache-2.0"
)
_MULTILINGUAL_LICENCE_URL = "https://github.com/openai/whisper/blob/main/LICENSE"

_TOKENIZER_SHA256 = (
    "fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab"
)
_TOKENIZER_SIZE = 2_203_239
_VOCABULARY_SHA256 = (
    "34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913"
)
_VOCABULARY_SIZE = 459_861

_BASE_REPOSITORY = "Systran/faster-whisper-base"
_BASE_REVISION = "ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66"
_SMALL_REPOSITORY = "Systran/faster-whisper-small"
_SMALL_REVISION = "536b0662742c02347bc0e980a01041f333bce120"

#: The closed catalogue. Adding a model is a source change with fresh SHA-256
#: values, never a runtime download of "whatever the hub serves today".
SPEECH_MODELS: tuple[SpeechModel, ...] = (
    SpeechModel(
        model_id="whisper-base-multilingual",
        display_name="Whisper base (multilingual)",
        repository=_BASE_REPOSITORY,
        revision=_BASE_REVISION,
        description=(
            "74 M parameters. About three times faster than the default on a "
            "CPU; keep it when a short take only needs the gist."
        ),
        licence=_MULTILINGUAL_LICENCE,
        licence_url=_MULTILINGUAL_LICENCE_URL,
        author="OpenAI",
        source_page=f"https://huggingface.co/{_BASE_REPOSITORY}",
        multilingual=True,
        files=(
            _pinned_file(
                _BASE_REPOSITORY,
                _BASE_REVISION,
                "config.json",
                "56a6d8110d311f19c8f0471e562832c7527f146b567275bfca59fcf7c184da9a",
                2_309,
            ),
            _pinned_file(
                _BASE_REPOSITORY,
                _BASE_REVISION,
                "model.bin",
                "d01c3014881c9c6f3133c182f3d2887eb6ca1c789a7538c5c007196857a0a6a9",
                145_217_532,
            ),
            _pinned_file(
                _BASE_REPOSITORY,
                _BASE_REVISION,
                "tokenizer.json",
                _TOKENIZER_SHA256,
                _TOKENIZER_SIZE,
            ),
            _pinned_file(
                _BASE_REPOSITORY,
                _BASE_REVISION,
                "vocabulary.txt",
                _VOCABULARY_SHA256,
                _VOCABULARY_SIZE,
            ),
        ),
    ),
    SpeechModel(
        model_id="whisper-small-multilingual",
        display_name="Whisper small (multilingual)",
        repository=_SMALL_REPOSITORY,
        revision=_SMALL_REVISION,
        description=(
            "244 M parameters. The default: better Chinese wording, proper "
            "nouns and numbers than base, at roughly three times the CPU time."
        ),
        licence=_MULTILINGUAL_LICENCE,
        licence_url=_MULTILINGUAL_LICENCE_URL,
        author="OpenAI",
        source_page=f"https://huggingface.co/{_SMALL_REPOSITORY}",
        multilingual=True,
        files=(
            _pinned_file(
                _SMALL_REPOSITORY,
                _SMALL_REVISION,
                "config.json",
                "b55496ac7940a7ae47d2c01eab40edfd8701feec1229d9cce3b40014383fb828",
                2_370,
            ),
            _pinned_file(
                _SMALL_REPOSITORY,
                _SMALL_REVISION,
                "model.bin",
                "3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671",
                483_546_902,
            ),
            _pinned_file(
                _SMALL_REPOSITORY,
                _SMALL_REVISION,
                "tokenizer.json",
                _TOKENIZER_SHA256,
                _TOKENIZER_SIZE,
            ),
            _pinned_file(
                _SMALL_REPOSITORY,
                _SMALL_REVISION,
                "vocabulary.txt",
                _VOCABULARY_SHA256,
                _VOCABULARY_SIZE,
            ),
        ),
    ),
)

#: The model a fine cut offers first. Chinese speech is the first target, so the
#: default is the multilingual model that measured usable accuracy and CPU cost
#: on this repository's own measurement (see the local transcription contract).
DEFAULT_SPEECH_MODEL_ID = "whisper-small-multilingual"


class SpeechModelState(str, Enum):
    """Three states a model directory can be in."""

    MISSING = "missing"
    READY = "ready"
    #: A directory exists but is not a published, fully verified model.
    INCOMPLETE = "incomplete"


@dataclass(frozen=True, slots=True)
class SpeechModelStatus:
    """What the review may say about one model, without trusting a directory."""

    model: SpeechModel
    state: SpeechModelState
    directory: Path
    installed_bytes: int = 0

    def __post_init__(self) -> None:
        if not isinstance(self.model, SpeechModel):
            raise TypeError("model must be a SpeechModel")
        if not isinstance(self.state, SpeechModelState):
            raise TypeError("state must be a SpeechModelState")
        if not isinstance(self.directory, Path):
            raise TypeError("directory must be a Path")
        if (
            isinstance(self.installed_bytes, bool)
            or not isinstance(self.installed_bytes, int)
            or self.installed_bytes < 0
        ):
            raise TypeError("installed_bytes must be a non-negative int")

    @property
    def ready(self) -> bool:
        return self.state is SpeechModelState.READY

    @property
    def download_size_bytes(self) -> int:
        return self.model.download_size_bytes


@dataclass(frozen=True, slots=True)
class SpeechModelDownloadProgress:
    """One bounded progress report of a running download.

    ``completed_bytes`` is the total size of the files already finished, so the
    fraction of the whole model that is on disk is well defined while one file
    is still streaming.
    """

    file_name: str
    file_index: int
    file_count: int
    received_bytes: int
    completed_bytes: int
    total_bytes: int

    def __post_init__(self) -> None:
        if not isinstance(self.file_name, str) or not self.file_name:
            raise TypeError("file_name must be a non-empty string")
        for name in (
            "file_index",
            "file_count",
            "received_bytes",
            "completed_bytes",
            "total_bytes",
        ):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int):
                raise TypeError(f"{name} must be an int")
            if value < 0:
                raise TypeError(f"{name} must not be negative")

    @property
    def downloaded_bytes(self) -> int:
        return self.completed_bytes + self.received_bytes

    @property
    def fraction(self) -> float:
        """How much of the whole model is already on disk, in [0, 1]."""

        if self.total_bytes <= 0:
            return 0.0
        ratio = self.downloaded_bytes / self.total_bytes
        return max(0.0, min(1.0, ratio))


def default_speech_model_root() -> Path | None:
    """Per-user model directory, or ``None`` when no data directory exists."""

    override = os.environ.get("MOVIX_SPEECH_MODEL_DIR")
    if override:
        return Path(override)
    try:
        home = Path.home()
    except (RuntimeError, KeyError):  # pragma: no cover - defensive
        return None
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA", home / "AppData" / "Local"))
        return base / "Movix" / "models" / "speech"
    return home / ".local" / "share" / "movix" / "models" / "speech"


def speech_model(
    model_id: str,
    catalogue: tuple[SpeechModel, ...] = SPEECH_MODELS,
) -> SpeechModel:
    """The catalogue entry of ``model_id``; an unknown id is a typed refusal.

    ``catalogue`` is only ever replaced by a test that wants the real store,
    verification and publication logic with tiny pinned files instead of a
    486 MB download; production always resolves the closed catalogue above.
    """

    if not isinstance(model_id, str) or not model_id:
        raise TypeError("model_id must be a non-empty string")
    if not isinstance(catalogue, tuple) or any(
        not isinstance(entry, SpeechModel) for entry in catalogue
    ):
        raise TypeError("catalogue must be a tuple of SpeechModel values")
    for candidate in catalogue:
        if candidate.model_id == model_id:
            return candidate
    raise _media_error(
        SpeechModelErrorCode.UNKNOWN_MODEL.value,
        "The requested speech model is not in Movix's catalogue",
        details={"model_id": model_id},
    )


def default_speech_model(
    catalogue: tuple[SpeechModel, ...] = SPEECH_MODELS,
    default_model_id: str = DEFAULT_SPEECH_MODEL_ID,
) -> SpeechModel:
    return speech_model(default_model_id, catalogue)


def speech_model_directory(root: Path, model: SpeechModel) -> Path:
    """The published directory of one pinned model.

    The revision is part of the directory name, so re-pinning a model can never
    silently reuse bytes that were verified against an older revision.
    """

    if not isinstance(model, SpeechModel):
        raise TypeError("model must be a SpeechModel")
    return Path(root) / f"{model.model_id}-{model.revision[:12]}"


def inspect_speech_model(
    model: SpeechModel,
    root: Path,
) -> SpeechModelStatus:
    """Report whether one model is published and complete.

    Readiness is decided by the published manifest plus every pinned file being
    present with its exact size: the manifest only appears after the whole
    download was hashed and verified, so a partially written file cannot be
    mistaken for a usable model. The hash itself is not recomputed here (a
    145 MB file per review would cost more than it proves); a *changed* file is
    caught when the recogniser loads it, and an unusable directory is repaired
    by re-installing.
    """

    if not isinstance(model, SpeechModel):
        raise TypeError("model must be a SpeechModel")
    directory = speech_model_directory(root, model)
    if not directory.is_dir():
        return SpeechModelStatus(
            model=model,
            state=SpeechModelState.MISSING,
            directory=directory,
        )
    installed = 0
    complete = True
    for item in model.files:
        path = directory / item.name
        try:
            size = path.stat().st_size
        except OSError:
            complete = False
            continue
        installed += size
        if size != item.size_bytes:
            complete = False
    if complete and _manifest_matches(directory, model):
        return SpeechModelStatus(
            model=model,
            state=SpeechModelState.READY,
            directory=directory,
            installed_bytes=installed,
        )
    return SpeechModelStatus(
        model=model,
        state=SpeechModelState.INCOMPLETE,
        directory=directory,
        installed_bytes=installed,
    )


def _manifest_matches(directory: Path, model: SpeechModel) -> bool:
    """Whether the published manifest names exactly this pinned model."""

    try:
        raw = (directory / SPEECH_MODEL_MANIFEST).read_text(encoding="utf-8")
    except OSError:
        return False
    try:
        document = json.loads(raw)
    except (ValueError, TypeError):
        return False
    if not isinstance(document, dict):
        return False
    if document.get("schema") != SPEECH_MODEL_STORE_SCHEMA:
        return False
    if document.get("model_id") != model.model_id:
        return False
    if document.get("revision") != model.revision:
        return False
    files = document.get("files")
    if not isinstance(files, list):
        return False
    recorded = {
        item.get("name"): item.get("sha256")
        for item in files
        if isinstance(item, dict)
    }
    return recorded == {item.name: item.sha256 for item in model.files}


def install_speech_model(
    model: SpeechModel,
    root: Path | None,
    *,
    on_progress: Callable[[SpeechModelDownloadProgress], None] | None = None,
    cancelled: Callable[[], bool] | None = None,
) -> Path:
    """Download, verify and publish one model; return its published directory.

    Every byte is hashed while it is written into a staging directory under
    ``root``. That directory is renamed into place only after every file has its
    exact size and SHA-256 and the manifest was written, so a crash, a network
    failure or a corrupt mirror leaves no half-installed model. An already
    published model is returned without touching the network.
    """

    if not isinstance(model, SpeechModel):
        raise TypeError("model must be a SpeechModel")
    if on_progress is not None and not callable(on_progress):
        raise TypeError("on_progress must be callable or None")
    if cancelled is not None and not callable(cancelled):
        raise TypeError("cancelled must be callable or None")
    stop = cancelled if cancelled is not None else _never_cancelled
    if root is None:
        raise _media_error(
            SpeechModelErrorCode.STORE_UNAVAILABLE.value,
            "No local application data directory is available for models",
        )
    root = Path(root)
    status = inspect_speech_model(model, root)
    if status.ready:
        return status.directory
    try:
        root.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        raise _media_error(
            SpeechModelErrorCode.WRITE_FAILED.value,
            "The speech model directory cannot be created",
            details={"reason": error.strerror or type(error).__name__},
        ) from error
    target = speech_model_directory(root, model)
    staging = target.with_name(_STAGING_PREFIX + target.name)
    _remove_tree(staging)
    total = model.download_size_bytes
    completed = 0
    try:
        staging.mkdir(parents=True)
        for index, item in enumerate(model.files):
            if stop():
                raise SpeechModelDownloadCancelled()
            _download_file(
                item,
                staging / item.name,
                index=index,
                file_count=len(model.files),
                completed_bytes=completed,
                total_bytes=total,
                on_progress=on_progress,
                stop=stop,
            )
            completed += item.size_bytes
        _write_manifest(staging, model)
        # A stale incomplete directory is removed first so publication is one
        # rename and a reader never sees a mixture of two attempts.
        _remove_tree(target)
        staging.rename(target)
    except SpeechModelDownloadCancelled:
        _remove_tree(staging)
        raise
    except BaseException:
        _remove_tree(staging)
        raise
    return target


def _never_cancelled() -> bool:
    return False


def _remove_tree(directory: Path) -> None:
    if directory.is_dir():
        shutil.rmtree(directory, ignore_errors=True)


def _download_file(
    item: SpeechModelFile,
    destination: Path,
    *,
    index: int,
    file_count: int,
    completed_bytes: int,
    total_bytes: int,
    on_progress: Callable[[SpeechModelDownloadProgress], None] | None,
    stop: Callable[[], bool],
) -> None:
    """Fetch one pinned file into ``destination`` and verify it exactly."""

    digest = hashlib.sha256()
    received = 0
    try:
        request = urllib.request.Request(
            item.url,
            headers={"User-Agent": "Movix/2 speech-model-download"},
        )
        with urllib.request.urlopen(request, timeout=_DOWNLOAD_TIMEOUT) as body:
            with destination.open("wb") as handle:
                while True:
                    if stop():
                        raise SpeechModelDownloadCancelled()
                    chunk = body.read(_DOWNLOAD_CHUNK)
                    if not chunk:
                        break
                    received += len(chunk)
                    if received > item.size_bytes:
                        raise _media_error(
                            SpeechModelErrorCode.VERIFY_FAILED.value,
                            "A downloaded model file is larger than pinned",
                            details={"file": item.name},
                        )
                    digest.update(chunk)
                    handle.write(chunk)
                    if on_progress is not None:
                        on_progress(
                            SpeechModelDownloadProgress(
                                file_name=item.name,
                                file_index=index,
                                file_count=file_count,
                                received_bytes=received,
                                completed_bytes=completed_bytes,
                                total_bytes=total_bytes,
                            )
                        )
    except SpeechModelDownloadCancelled:
        raise
    except MediaError:
        raise
    except (urllib.error.URLError, socket.timeout, OSError) as error:
        raise _media_error(
            SpeechModelErrorCode.DOWNLOAD_FAILED.value,
            "The speech model could not be downloaded",
            details={"file": item.name, "reason": _reason(error)},
        ) from error
    if received != item.size_bytes:
        raise _media_error(
            SpeechModelErrorCode.VERIFY_FAILED.value,
            "A downloaded model file has the wrong size",
            details={"file": item.name, "bytes": received},
        )
    if digest.hexdigest() != item.sha256:
        raise _media_error(
            SpeechModelErrorCode.VERIFY_FAILED.value,
            "A downloaded model file does not match its pinned SHA-256",
            details={"file": item.name},
        )


def _reason(error: BaseException) -> str:
    reason = getattr(error, "reason", None)
    if isinstance(reason, str) and reason:
        return reason
    if isinstance(reason, BaseException):
        return type(reason).__name__
    return type(error).__name__


def _write_manifest(directory: Path, model: SpeechModel) -> None:
    """Write the publication marker; only a verified directory ever gets one."""

    document = {
        "schema": SPEECH_MODEL_STORE_SCHEMA,
        "model_id": model.model_id,
        "revision": model.revision,
        "repository": model.repository,
        "files": [
            {
                "name": item.name,
                "size_bytes": item.size_bytes,
                "sha256": item.sha256,
            }
            for item in model.files
        ],
    }
    path = directory / SPEECH_MODEL_MANIFEST
    try:
        path.write_text(
            json.dumps(document, ensure_ascii=False, indent=2, sort_keys=True),
            encoding="utf-8",
        )
    except OSError as error:
        raise _media_error(
            SpeechModelErrorCode.WRITE_FAILED.value,
            "The verified speech model manifest could not be written",
            details={"reason": error.strerror or type(error).__name__},
        ) from error
