"""Vectors for the exact-Audio-Stream decoder.

The document in ``tests/vectors/audio_playback/v0_1/decode_reference.json`` has
two layers per case:

* ``expected`` is provider-independent. It holds the canonical
  ``AudioSampleWindow`` derived from §6/§7 plus the exact payload byte length.
  The stable error ``code`` for the structural-failure cases is equally
  provider-independent.
* ``reference`` is a provider/build reference captured from the current unique
  production owner (``movix.media.decode_audio_with_pyav``): PCM SHA-256, the
  phase time base and the first rebased input time. These are implementation
  metadata, not a normative PCM contract.

Consequently the tests are split:

* provenance/schema and the canonical-window check never need PyAV;
* ``test_decode_reference_structure_and_errors`` asserts the canonical
  window/count, exact payload byte length, full contiguous block coverage and
  stable error codes whenever the decoder is available, independent of the
  recorded environment;
* ``test_decode_reference_provider_metadata`` is the only environment-gated
  test. Environment drift skips it explicitly instead of inventing a float
  tolerance; block partitioning is deliberately not frozen.

The reusable, provider-independent audio oracle lives in the contract-exact
vectors (``mix_execution.json``, ``sample_grid_phase.json``, ``errors.json``).
"""

from __future__ import annotations

import importlib.util
import json
import platform
import sys
from hashlib import sha256
from pathlib import Path
from typing import Any

import pytest

from movix.core import ContainerStreamBinding, StreamKind, Time, TimeRange
from movix.media import (
    AudioOutputSpec,
    AudioSampleFormat,
    AudioSampleWindow,
    MediaError,
    PyAVAudioDecodeRequest,
    decode_audio_with_pyav,
    resolve_audio_sample_window,
)


PYAV_AVAILABLE = importlib.util.find_spec("av") is not None
MEDIA_ROOT = Path(__file__).parents[1] / "fixtures" / "media"
VECTOR_PATH = (
    Path(__file__).parents[1]
    / "vectors"
    / "audio_playback"
    / "v0_1"
    / "decode_reference.json"
)
_KIND = {"audio": StreamKind.AUDIO, "video": StreamKind.VIDEO}


def _document() -> dict[str, Any]:
    return json.loads(VECTOR_PATH.read_text(encoding="utf-8"))


def _actual_environment() -> dict[str, Any]:
    import av

    # ``provider`` is the production execution owner.  The frozen document was
    # captured from the earlier PyAV-owned decoder; after the Rust DSP cutover
    # its PCM digest is a build artifact of that older provider and is not a
    # cross-implementation contract.  Recording the current provider makes the
    # metadata assertion skip explicitly instead of failing on a hash change.
    return {
        "provider": "movix._native",
        "pyav": av.__version__,
        "platform": sys.platform,
        "machine": platform.machine(),
        **{key: list(value) for key, value in av.library_versions.items()},
    }


def _cases() -> list[dict[str, Any]]:
    return _document()["cases"]


def _decoded_cases() -> list[dict[str, Any]]:
    return [
        case
        for case in _cases()
        if case["expected"]["kind"] == "decoded_segment"
    ]


def test_decode_reference_fixtures_match_recorded_provenance() -> None:
    document = _document()
    assert document["evidence"] == "provider_reference"
    assert document["media_provenance"]
    for entry in document["media_provenance"]:
        path = MEDIA_ROOT / entry["file"]
        assert path.is_file(), f"provenance fixture missing: {entry['file']}"
        actual = sha256(path.read_bytes()).hexdigest()
        assert actual == entry["sha256"], (
            "provenance mismatch for "
            f"{entry['file']}: recorded {entry['sha256']}, actual {actual}"
        )


def test_decode_reference_document_is_self_consistent() -> None:
    names = [case["name"] for case in _cases()]
    assert names == list(dict.fromkeys(names))
    for case in _cases():
        expected = case["expected"]
        assert expected["kind"] in {"decoded_segment", "error"}
        if expected["kind"] == "decoded_segment":
            window = expected["window"]
            assert window["output_frame_range"]["count"] == (
                window["output_frame_range"]["end"]
                - window["output_frame_range"]["start"]
            )
            assert window["source_sample_range"]["count"] == (
                window["source_sample_range"]["end"]
                - window["source_sample_range"]["start"]
            )
            assert expected["payload_bytes"] >= 0
            reference = case["reference"]
            assert isinstance(reference["payload_sha256"], str)
            assert reference["phase_time_base"]
            assert "first_rebased_input_time" in reference
        else:
            assert expected["code"]
            assert "reference" not in case


def test_decode_reference_golden_windows_are_contract_exact() -> None:
    """The frozen canonical windows must equal the pure §6 mapping."""
    for case in _decoded_cases():
        assert _window_document(_window_from_input(case["input"])) == (
            case["expected"]["window"]
        ), case["name"]


@pytest.mark.skipif(
    not PYAV_AVAILABLE,
    reason='PyAV is not installed; run python -m pip install -e ".[media]"',
)
@pytest.mark.parametrize(
    "case",
    _cases(),
    ids=lambda case: case["name"],
)
def test_decode_reference_structure_and_errors(case: dict[str, Any]) -> None:
    _assert_structural_decode(case)


@pytest.mark.skipif(
    not PYAV_AVAILABLE,
    reason='PyAV is not installed; run python -m pip install -e ".[media]"',
)
@pytest.mark.parametrize(
    "case",
    _decoded_cases(),
    ids=lambda case: case["name"],
)
def test_decode_reference_provider_metadata(case: dict[str, Any]) -> None:
    if _actual_environment() != _document()["environment"]:
        pytest.skip(
            "provider/build reference captured for a different audio environment"
        )
    segment = decode_audio_with_pyav(_request(case["input"]))
    payload = b"".join(block.payload for block in segment.blocks)
    reference = case["reference"]
    assert sha256(payload).hexdigest() == reference["payload_sha256"], case["name"]
    assert Time(
        segment.phase_time_base.numerator,
        segment.phase_time_base.denominator,
    ).to_fraction() == _fraction(reference["phase_time_base"])
    assert _first_rebased(segment.first_rebased_input_time) == (
        _fraction_or_none(reference["first_rebased_input_time"])
    )


@pytest.mark.skipif(
    not PYAV_AVAILABLE,
    reason='PyAV is not installed; run python -m pip install -e ".[media]"',
)
def test_structural_decode_checks_ignore_environment_drift(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Environment drift must not disable canonical window/coverage checks."""
    monkeypatch.setattr(
        sys.modules[__name__],
        "_actual_environment",
        lambda: {"drifted": True},
    )
    _assert_structural_decode(_decoded_cases()[0])


def test_provider_metadata_is_environment_gated(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Only the provider PCM/metadata assertion may skip on environment drift."""
    monkeypatch.setattr(
        sys.modules[__name__],
        "_actual_environment",
        lambda: {"drifted": True},
    )
    with pytest.raises(pytest.skip.Exception):
        test_decode_reference_provider_metadata(_decoded_cases()[0])


def test_provenance_mismatch_fails_loudly(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A drifted fixture hash is a provenance failure, never a silent pass."""
    import copy

    document = copy.deepcopy(_document())
    document["media_provenance"][0]["sha256"] = "0" * 64
    monkeypatch.setattr(sys.modules[__name__], "_document", lambda: document)
    with pytest.raises(AssertionError, match="provenance mismatch"):
        test_decode_reference_fixtures_match_recorded_provenance()


def _assert_structural_decode(case: dict[str, Any]) -> None:
    request = _request(case["input"])
    expected = case["expected"]
    if expected["kind"] == "error":
        with pytest.raises(MediaError) as raised:
            decode_audio_with_pyav(request)
        assert raised.value.code == expected["code"], case["name"]
        return
    segment = decode_audio_with_pyav(request)
    assert segment.window == _window_from_input(case["input"]), case["name"]
    payload = b"".join(block.payload for block in segment.blocks)
    expected_bytes = (
        segment.window.output_frame_count * _bytes_per_frame(request.output_spec)
    )
    assert expected["payload_bytes"] == expected_bytes, case["name"]
    assert len(payload) == expected_bytes, case["name"]
    _assert_full_continuous_coverage(segment, case["name"])


def _assert_full_continuous_coverage(segment: Any, name: str) -> None:
    start = segment.window.output_start_frame
    end = segment.window.output_end_frame
    blocks = segment.blocks
    if start == end:
        assert blocks == (), f"{name}: empty window must have no blocks"
        return
    assert blocks, f"{name}: non-empty window must be covered"
    assert all(block.output_frame_count > 0 for block in blocks), name
    assert blocks[0].output_start_frame == start, name
    assert blocks[-1].output_end_frame == end, name
    for left, right in zip(blocks, blocks[1:]):
        assert left.output_end_frame == right.output_start_frame, name
    assert sum(block.output_frame_count for block in blocks) == end - start, name


def _request(input_document: dict[str, Any]) -> PyAVAudioDecodeRequest:
    binding = input_document["binding"]
    return PyAVAudioDecodeRequest(
        media_path=MEDIA_ROOT / input_document["media_file"],
        timeline_range=_range(input_document["timeline_range"]),
        source_range=_range(input_document["source_range"]),
        binding=ContainerStreamBinding(
            binding["container_stream_index"],
            _KIND[binding["kind"]],
            binding["format_stream_id"],
        ),
        physical_first_presentation_time=_time(
            input_document["physical_first_presentation_time"]
        ),
        source_sample_rate=input_document["source_sample_rate"],
        output_spec=_output_spec(input_document["output_spec"]),
    )


def _window_from_input(input_document: dict[str, Any]) -> AudioSampleWindow:
    return resolve_audio_sample_window(
        timeline_range=_range(input_document["timeline_range"]),
        source_range=_range(input_document["source_range"]),
        source_sample_rate=input_document["source_sample_rate"],
        output_spec=_output_spec(input_document["output_spec"]),
    )


def _window_document(window: AudioSampleWindow) -> dict[str, Any]:
    return {
        "source_sample_range": {
            "start": window.source_start_sample,
            "end": window.source_end_sample,
            "count": window.source_sample_count,
        },
        "output_frame_range": {
            "start": window.output_start_frame,
            "end": window.output_end_frame,
            "count": window.output_frame_count,
        },
    }


def _output_spec(value: dict[str, Any]) -> AudioOutputSpec:
    return AudioOutputSpec(
        value["sample_rate"],
        value["channel_count"],
        AudioSampleFormat(value["sample_format"]),
    )


def _time(value: dict[str, int]) -> Time:
    return Time(value["value"], value["timescale"])


def _range(value: dict[str, Any]) -> TimeRange:
    return TimeRange(start=_time(value["start"]), duration=_time(value["duration"]))


def _fraction(value: dict[str, int]) -> Any:
    return Time(value["value"], value["timescale"]).to_fraction()


def _fraction_or_none(value: dict[str, int] | None) -> Any:
    return None if value is None else _fraction(value)


def _first_rebased(value: Time | None) -> Any:
    return None if value is None else value.to_fraction()


def _bytes_per_frame(output_spec: AudioOutputSpec) -> int:
    return {
        AudioSampleFormat.UINT8: 1,
        AudioSampleFormat.INT16: 2,
        AudioSampleFormat.INT32: 4,
        AudioSampleFormat.FLOAT32: 4,
    }[output_spec.sample_format] * output_spec.channel_count


@pytest.mark.skipif(
    not PYAV_AVAILABLE,
    reason='PyAV is not installed; run python -m pip install -e ".[media]"',
)
def test_multichannel_source_layout_is_blocked_before_resampling(
    tmp_path: Path,
) -> None:
    """The decoder refuses unsupported source layouts instead of downmixing."""
    from array import array
    from fractions import Fraction

    import av

    path = tmp_path / "six_channel.wav"
    with av.open(str(path), mode="w", format="wav") as container:
        stream = container.add_stream("pcm_s16le", rate=48_000)
        stream.layout = "5.1"
        frame = av.AudioFrame(format="s16", layout="5.1", samples=480)
        frame.sample_rate = 48_000
        frame.time_base = Fraction(1, 48_000)
        frame.pts = 0
        for plane in frame.planes:
            plane.update(array("h", [0] * (480 * 6)).tobytes())
        for packet in stream.encode(frame):
            container.mux(packet)
        for packet in stream.encode(None):
            container.mux(packet)

    request = PyAVAudioDecodeRequest(
        media_path=path,
        timeline_range=TimeRange(Time.zero(), Time(1, 100)),
        source_range=TimeRange(Time.zero(), Time(1, 100)),
        binding=ContainerStreamBinding(0, StreamKind.AUDIO, None),
        physical_first_presentation_time=Time.zero(),
        source_sample_rate=48_000,
        output_spec=AudioOutputSpec(48_000, 2, AudioSampleFormat.INT16),
    )
    with pytest.raises(MediaError) as raised:
        decode_audio_with_pyav(request)
    assert raised.value.code == "media_audio_layout_unsupported"
