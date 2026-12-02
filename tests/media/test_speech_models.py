"""The speech model store: pinned catalogue, verification, publication.

No test downloads a real model. The catalogue itself is asserted (every entry is
pinned to one revision with per-file size and SHA-256), and the store's real
download/verify/publish logic runs against a tiny synthetic model and a fake
HTTP layer, so interruption, corruption and cancellation are exercised exactly
where the production code decides them.
"""

from __future__ import annotations

import hashlib
import json
import urllib.request
from collections.abc import Iterator
from pathlib import Path

import pytest

from movix.media import MediaError
from movix.media._speech_models import (
    DEFAULT_SPEECH_MODEL_ID,
    SPEECH_MODEL_MANIFEST,
    SPEECH_MODEL_STORE_SCHEMA,
    SPEECH_MODELS,
    SpeechModel,
    SpeechModelDownloadCancelled,
    SpeechModelDownloadProgress,
    SpeechModelErrorCode,
    SpeechModelFile,
    SpeechModelState,
    default_speech_model,
    default_speech_model_root,
    inspect_speech_model,
    install_speech_model,
    speech_model,
    speech_model_directory,
)


def _tiny_model(*, files: int = 2, size: int = 64) -> SpeechModel:
    """One synthetic pinned model: the same shape, a few hundred bytes."""

    entries = []
    for index in range(files):
        payload = bytes([index + 1]) * size
        entries.append(
            SpeechModelFile(
                name=f"part-{index}.bin",
                url=f"https://example.invalid/model/part-{index}.bin",
                size_bytes=size,
                sha256=hashlib.sha256(payload).hexdigest(),
            )
        )
    return SpeechModel(
        model_id="whisper-test-tiny",
        display_name="Tiny test model",
        repository="example/tiny",
        revision="0123456789abcdef0123456789abcdef01234567",
        description="One synthetic model",
        licence="test",
        licence_url="https://example.invalid/licence",
        author="tests",
        source_page="https://example.invalid/model",
        multilingual=True,
        files=tuple(entries),
    )


class _FakeBody:
    """The subset of an HTTP response the store uses."""

    def __init__(self, payload: bytes, *, truncate: bool = False) -> None:
        self._payload = payload if not truncate else payload[: len(payload) // 2]
        self._offset = 0

    def read(self, size: int) -> bytes:
        chunk = self._payload[self._offset : self._offset + size]
        self._offset += len(chunk)
        return chunk

    def __enter__(self) -> "_FakeBody":
        return self

    def __exit__(self, *_args: object) -> None:
        return None


class _FakeNetwork:
    """Serve the pinned bytes of one model, optionally damaged."""

    def __init__(
        self,
        model: SpeechModel,
        *,
        corrupt: str | None = None,
        truncate: str | None = None,
        fail: bool = False,
    ) -> None:
        self.model = model
        self.corrupt = corrupt
        self.truncate = truncate
        self.fail = fail
        self.requests: list[str] = []

    def payload(self, name: str) -> bytes:
        index = int(name.removeprefix("part-").removesuffix(".bin"))
        payload = bytes([index + 1]) * self.model.files[0].size_bytes
        if self.corrupt == name:
            return bytes([index + 9]) * len(payload)
        return payload

    def __call__(self, request: object, timeout: float = 0) -> _FakeBody:
        url = request.full_url if hasattr(request, "full_url") else str(request)
        self.requests.append(url)
        if self.fail:
            raise urllib.error.URLError("no network")
        name = url.rsplit("/", 1)[-1]
        return _FakeBody(self.payload(name), truncate=self.truncate == name)


@pytest.fixture()
def network(monkeypatch: pytest.MonkeyPatch) -> Iterator[object]:
    """Install a fake HTTP layer and return a factory for it."""

    installed: dict[str, _FakeNetwork] = {}

    def factory(model: SpeechModel, **kwargs: object) -> _FakeNetwork:
        fake = _FakeNetwork(model, **kwargs)
        installed["current"] = fake
        monkeypatch.setattr(urllib.request, "urlopen", fake)
        return fake

    yield factory
    monkeypatch.undo()
    installed.clear()


def _write_published(
    root: Path,
    model: SpeechModel,
    *,
    manifest: dict[str, object] | None = None,
    missing: str | None = None,
    size_delta: int = 0,
) -> Path:
    directory = speech_model_directory(root, model)
    directory.mkdir(parents=True)
    for item in model.files:
        if item.name == missing:
            continue
        (directory / item.name).write_bytes(
            b"x" * (item.size_bytes + size_delta)
        )
    document = manifest or {
        "schema": SPEECH_MODEL_STORE_SCHEMA,
        "model_id": model.model_id,
        "revision": model.revision,
        "files": [
            {"name": item.name, "sha256": item.sha256}
            for item in model.files
        ],
    }
    (directory / SPEECH_MODEL_MANIFEST).write_text(
        json.dumps(document), encoding="utf-8"
    )
    return directory


# -- the closed catalogue -------------------------------------------------


def test_the_catalogue_is_pinned_closed_and_licensed() -> None:
    assert SPEECH_MODELS
    identities = [model.model_id for model in SPEECH_MODELS]
    assert len(set(identities)) == len(identities)
    assert DEFAULT_SPEECH_MODEL_ID in identities
    for model in SPEECH_MODELS:
        assert len(model.revision) == 40
        assert model.multilingual is True
        assert model.licence and model.licence_url.startswith("https://")
        assert model.files
        for item in model.files:
            assert model.revision in item.url
            assert len(item.sha256) == 64
            assert item.size_bytes > 0
        assert model.download_size_bytes == sum(
            item.size_bytes for item in model.files
        )


def test_an_unknown_model_id_is_a_typed_refusal() -> None:
    with pytest.raises(MediaError) as error:
        speech_model("whisper-nope")
    assert error.value.code == SpeechModelErrorCode.UNKNOWN_MODEL.value
    with pytest.raises(TypeError):
        speech_model("")
    assert default_speech_model().model_id == DEFAULT_SPEECH_MODEL_ID
    assert speech_model(
        DEFAULT_SPEECH_MODEL_ID
    ) is default_speech_model()


def test_the_default_model_directory_is_derived_and_overridable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MOVIX_SPEECH_MODEL_DIR", str(tmp_path / "models"))
    assert default_speech_model_root() == tmp_path / "models"
    monkeypatch.delenv("MOVIX_SPEECH_MODEL_DIR")
    root = default_speech_model_root()
    assert root is not None
    assert root.name == "speech"
    assert "models" in root.parts


def test_the_directory_identity_includes_the_pinned_revision() -> None:
    model = _tiny_model()
    root = Path("root")
    directory = speech_model_directory(root, model)
    assert directory.name == f"{model.model_id}-{model.revision[:12]}"


# -- install state --------------------------------------------------------


def test_a_missing_model_is_missing_not_ready(tmp_path: Path) -> None:
    model = _tiny_model()
    status = inspect_speech_model(model, tmp_path)
    assert status.state is SpeechModelState.MISSING
    assert not status.ready
    assert status.download_size_bytes == model.download_size_bytes


def test_a_published_verified_model_is_ready(tmp_path: Path) -> None:
    model = _tiny_model()
    directory = _write_published(tmp_path, model)
    status = inspect_speech_model(model, tmp_path)
    assert status.state is SpeechModelState.READY
    assert status.ready
    assert status.directory == directory
    assert status.installed_bytes == model.download_size_bytes


@pytest.mark.parametrize(
    "kwargs",
    (
        {"missing": "part-1.bin"},
        {"size_delta": 1},
        {"manifest": {"schema": "another-schema"}},
        {"manifest": {"schema": SPEECH_MODEL_STORE_SCHEMA}},
    ),
)
def test_an_unpublished_incomplete_model_is_never_ready(
    tmp_path: Path,
    kwargs: dict[str, object],
) -> None:
    model = _tiny_model()
    _write_published(tmp_path, model, **kwargs)
    status = inspect_speech_model(model, tmp_path)
    assert status.state is SpeechModelState.INCOMPLETE
    assert not status.ready


def test_a_manifest_of_another_revision_is_not_ready(tmp_path: Path) -> None:
    model = _tiny_model()
    document = {
        "schema": SPEECH_MODEL_STORE_SCHEMA,
        "model_id": model.model_id,
        "revision": "f" * 40,
        "files": [
            {"name": item.name, "sha256": item.sha256}
            for item in model.files
        ],
    }
    _write_published(tmp_path, model, manifest=document)
    assert not inspect_speech_model(model, tmp_path).ready


# -- download, verification and publication -------------------------------


def test_an_install_publishes_only_after_every_file_verified(
    tmp_path: Path,
    network: object,
) -> None:
    model = _tiny_model(files=3)
    fake = network(model)
    progress: list[SpeechModelDownloadProgress] = []

    directory = install_speech_model(
        model, tmp_path, on_progress=progress.append
    )

    assert directory == speech_model_directory(tmp_path, model)
    assert sorted(path.name for path in directory.iterdir()) == sorted(
        ["part-0.bin", "part-1.bin", "part-2.bin", SPEECH_MODEL_MANIFEST]
    )
    assert len(fake.requests) == 3
    assert progress and progress[-1].fraction <= 1.0
    assert progress[-1].downloaded_bytes == model.download_size_bytes
    assert [step.file_index for step in progress] == sorted(
        step.file_index for step in progress
    )
    assert inspect_speech_model(model, tmp_path).ready
    # No staging directory survives a successful publication.
    assert not any(
        path.name.startswith(".staging-") for path in tmp_path.iterdir()
    )


def test_an_already_published_model_never_touches_the_network(
    tmp_path: Path,
    network: object,
) -> None:
    model = _tiny_model()
    published = _write_published(tmp_path, model)
    fake = network(model)
    assert install_speech_model(model, tmp_path) == published
    assert fake.requests == []


@pytest.mark.parametrize(
    "kwargs",
    ({"corrupt": "part-0.bin"}, {"truncate": "part-1.bin"}),
)
def test_a_corrupt_or_interrupted_download_is_refused_and_cleaned(
    tmp_path: Path,
    network: object,
    kwargs: dict[str, object],
) -> None:
    model = _tiny_model()
    network(model, **kwargs)

    with pytest.raises(MediaError) as error:
        install_speech_model(model, tmp_path)

    assert error.value.code == SpeechModelErrorCode.VERIFY_FAILED.value
    assert not speech_model_directory(tmp_path, model).exists()
    assert not any(
        path.name.startswith(".staging-") for path in tmp_path.iterdir()
    )
    assert not inspect_speech_model(model, tmp_path).ready


def test_a_network_failure_is_typed_and_leaves_nothing_behind(
    tmp_path: Path,
    network: object,
) -> None:
    model = _tiny_model()
    network(model, fail=True)

    with pytest.raises(MediaError) as error:
        install_speech_model(model, tmp_path)

    assert error.value.code == SpeechModelErrorCode.DOWNLOAD_FAILED.value
    assert list(tmp_path.iterdir()) == []


def test_a_cancelled_install_publishes_nothing(
    tmp_path: Path,
    network: object,
) -> None:
    model = _tiny_model(files=3)
    network(model)
    calls = {"count": 0}

    def cancelled() -> bool:
        calls["count"] += 1
        return calls["count"] > 1

    with pytest.raises(SpeechModelDownloadCancelled):
        install_speech_model(model, tmp_path, cancelled=cancelled)

    assert not speech_model_directory(tmp_path, model).exists()
    assert not any(
        path.name.startswith(".staging-") for path in tmp_path.iterdir()
    )


def test_a_replaced_incomplete_directory_is_repaired_by_reinstalling(
    tmp_path: Path,
    network: object,
) -> None:
    model = _tiny_model()
    stale = _write_published(tmp_path, model, missing="part-0.bin")
    assert inspect_speech_model(model, tmp_path).state is (
        SpeechModelState.INCOMPLETE
    )
    network(model)

    published = install_speech_model(model, tmp_path)

    assert published == stale
    assert inspect_speech_model(model, tmp_path).ready


def test_a_model_without_a_data_directory_is_a_typed_refusal() -> None:
    model = _tiny_model()
    with pytest.raises(MediaError) as error:
        install_speech_model(model, None)
    assert error.value.code == SpeechModelErrorCode.STORE_UNAVAILABLE.value
