"""R2/R3 regressions for the candidate audio-vector generator.

R2: the generator must validate ``--out`` before any generation or write and
refuse the frozen vector directory (including paths that resolve into it). The
regressions below prove the refusal by replacing the builders with a tripwire
that raises, so a validation regression fails the test without ever writing a
candidate over a real golden file. The frozen directory is additionally
hash-snapshotted around every call.

R3: ``--only mix_execution`` is lazy. It must not import PyAV, decode media or
call the decode builder. ``--only decode_reference`` reports a missing PyAV
dependency without writing.
"""

from __future__ import annotations

import importlib.util
import sys
from hashlib import sha256
from pathlib import Path
from typing import Any

import pytest


_GENERATOR_PATH = Path(__file__).with_name("generate_audio_execution_candidates.py")
_FROZEN_DIR = Path(__file__).with_name("v0_1")


def _load_generator() -> Any:
    spec = importlib.util.spec_from_file_location(
        "_movix_audio_execution_candidates",
        _GENERATOR_PATH,
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    # Register before exec so @dataclass can resolve the defining module.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


generator = _load_generator()


def _frozen_snapshot() -> dict[str, str]:
    return {
        path.name: sha256(path.read_bytes()).hexdigest()
        for path in sorted(_FROZEN_DIR.glob("*.json"))
    }


def _install_refusing_builders(monkeypatch: pytest.MonkeyPatch) -> None:
    def tripwire() -> dict[str, Any]:
        raise AssertionError("builder ran before the output path was validated")

    monkeypatch.setattr(
        generator,
        "_BUILDERS",
        {"mix_execution": tripwire, "decode_reference": tripwire},
    )


def test_generator_refuses_frozen_vector_directory(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _install_refusing_builders(monkeypatch)
    before = _frozen_snapshot()
    with pytest.raises(SystemExit):
        generator.main(["--out", str(_FROZEN_DIR)])
    assert _frozen_snapshot() == before


@pytest.mark.parametrize(
    "candidate",
    ["v0_1", "v0_1/../v0_1", "v0_1/candidate.json", "v0_1/nested/candidate.json"],
)
def test_generator_refuses_paths_resolving_into_frozen_directory(
    monkeypatch: pytest.MonkeyPatch,
    candidate: str,
) -> None:
    _install_refusing_builders(monkeypatch)
    before = _frozen_snapshot()
    with pytest.raises(SystemExit):
        generator.main(["--out", str(_FROZEN_DIR.parent / candidate)])
    assert _frozen_snapshot() == before


def test_generator_refuses_symlink_to_frozen_directory(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    link = tmp_path / "frozen-link"
    try:
        link.symlink_to(_FROZEN_DIR, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("symlink creation is not permitted in this environment")
    _install_refusing_builders(monkeypatch)
    before = _frozen_snapshot()
    with pytest.raises(SystemExit):
        generator.main(["--out", str(link)])
    assert _frozen_snapshot() == before


def test_pure_only_writes_outside_frozen_directory_without_pyav(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setattr(generator, "_pyav_available", lambda: False)
    out = tmp_path / "candidates"
    assert generator.main(["--out", str(out), "--only", "mix_execution"]) == 0
    assert (out / "mix_execution.json").is_file()
    assert not (out / "decode_reference.json").exists()


def test_pure_only_never_calls_decode_builder(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    def fail_decode_builder() -> dict[str, Any]:
        raise AssertionError("decode builder ran for --only mix_execution")

    builders = dict(generator._BUILDERS)
    builders["decode_reference"] = fail_decode_builder
    monkeypatch.setattr(generator, "_BUILDERS", builders)
    monkeypatch.setattr(generator, "_pyav_available", lambda: False)
    out = tmp_path / "pure"
    assert generator.main(["--out", str(out), "--only", "mix_execution"]) == 0
    assert (out / "mix_execution.json").is_file()


def test_decode_only_without_pyav_is_refused_without_writing(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setattr(generator, "_pyav_available", lambda: False)
    out = tmp_path / "decode"
    assert generator.main(["--out", str(out), "--only", "decode_reference"]) == 2
    assert not (out / "decode_reference.json").exists()


def test_default_without_pyav_skips_decode_reference(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setattr(generator, "_pyav_available", lambda: False)
    out = tmp_path / "default"
    assert generator.main(["--out", str(out)]) == 0
    assert (out / "mix_execution.json").is_file()
    assert not (out / "decode_reference.json").exists()
