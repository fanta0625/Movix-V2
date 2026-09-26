"""Explicitly regenerate candidate audio execution vectors.

This generator never runs as part of the test suite and refuses to write into
the frozen vector directory. It validates ``--out`` before any generation and
writes candidate documents there so a maintainer can review and freeze them by
hand. See ``README.md`` in this directory.

``--only mix_execution`` builds only the contract-exact mixer candidates: it
does not import PyAV, does not decode media and does not require any fixture.
``--only decode_reference`` requires PyAV. Without ``--only`` both families are
attempted and ``decode_reference`` is skipped with a warning when PyAV is
absent.

Two candidate families are produced:

``mix_execution``
    Contract-exact vectors for the shared ``mix_pcm_payloads()`` kernel. The
    expected payload is derived from an independent reference implementation of
    the documented §14.3 rounding/saturation policy, not from the production
    mixer, so the vectors do not simply echo the current owner.

``decode_reference``
    Provider/build reference vectors for the exact-Audio-Stream decoder. Each
    case separates provider-independent ``expected`` (canonical window and
    payload byte length) from ``reference`` (PCM digest, phase time base and
    first rebased input time), which is only meaningful for the recorded
    environment fingerprint. It is explicitly not a cross-provider or normative
    PCM oracle.

Usage::

    python tests/vectors/audio_playback/generate_audio_execution_candidates.py \\
        --out tests/.tmp/audio-exec-vectors-rust-r1r3/candidates
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import platform
import sys
from array import array
from dataclasses import dataclass
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
from typing import Any

_HERE = Path(__file__).resolve().parent
_REPO_ROOT = _HERE.parents[2]
_MEDIA_ROOT = _REPO_ROOT / "tests" / "fixtures" / "media"
_VECTOR_SCHEMA = "movix.audio_playback.vector.v0.1"
_AUDIO_CONTRACT = "docs/media/AUDIO_PLAYBACK_RESOLUTION_V0_1.md#143-求和headroom与量化政策"
_FROZEN_VECTOR_DIR = (_HERE / "v0_1").resolve()


# ---------------------------------------------------------------------------
# Independent reference implementation of the §14.3 mixing policy.
# ---------------------------------------------------------------------------

_INT16_MIN = -32_768
_INT16_MAX = 32_767
_INT32_MIN = -2_147_483_648
_INT32_MAX = 2_147_483_647
_UINT8_SILENCE = 128


def _round_half_away(value: float) -> int:
    if value >= 0:
        return int(value + 0.5)
    return int(value - 0.5)


def _saturate(value: int, minimum: int, maximum: int) -> int:
    if value < minimum:
        return minimum
    if value > maximum:
        return maximum
    return value


def _reference_mix(
    payloads: list[list[float]],
    *,
    frame_count: int,
    sample_format: str,
    channel_count: int,
) -> list[Any]:
    """Return the documented mixed sample sequence for a chosen format."""
    totals = [0.0] * (frame_count * channel_count)
    for payload in payloads:
        assert len(payload) == frame_count * channel_count
        for index, value in enumerate(payload):
            # float32 inputs are accumulated in float64.
            totals[index] += float(array("f", [value])[0])
    if sample_format == "float32":
        return [
            -1.0 if total < -1.0 else 1.0 if total > 1.0 else float(array("f", [total])[0])
            for total in totals
        ]
    if sample_format == "int16":
        return [
            _saturate(_round_half_away(total * 32_768.0), _INT16_MIN, _INT16_MAX)
            for total in totals
        ]
    if sample_format == "int32":
        return [
            _saturate(
                _round_half_away(total * 2_147_483_648.0),
                _INT32_MIN,
                _INT32_MAX,
            )
            for total in totals
        ]
    if sample_format == "uint8":
        return [
            _saturate(
                _round_half_away(total * _UINT8_SILENCE) + _UINT8_SILENCE,
                0,
                255,
            )
            for total in totals
        ]
    raise AssertionError(sample_format)


def _float32_bytes(values: list[float]) -> bytes:
    return array("f", values).tobytes()


# ---------------------------------------------------------------------------
# mix_execution candidates
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _MixCase:
    name: str
    sample_format: str
    channel_count: int
    frame_count: int
    payloads: tuple[tuple[float, ...], ...]


_MIX_CASES: tuple[_MixCase, ...] = (
    _MixCase("zero_contributions_is_canonical_silence", "int16", 2, 3, ()),
    _MixCase(
        "single_contribution_quantizes_once",
        "int16",
        1,
        4,
        ((-0.5, 0.25, 1.0, -1.5),),
    ),
    _MixCase(
        "two_ordered_contributions_sum_not_average_or_first",
        "int16",
        2,
        2,
        ((0.5, -1.0, 0.25, -0.125), (0.25, -0.5, -0.125, 0.5)),
    ),
    _MixCase(
        "three_contributions_sum_in_order_not_duplicated",
        "int16",
        2,
        1,
        ((0.5, 0.25), (0.25, 0.125), (0.125, 0.0625)),
    ),
    _MixCase(
        "above_full_scale_headroom_preserved_before_float32_quantization",
        "float32",
        1,
        1,
        ((1.5,), (-0.75,)),
    ),
    _MixCase(
        "above_full_scale_headroom_preserved_before_int16_quantization",
        "int16",
        1,
        1,
        ((1.5,), (-0.75,)),
    ),
    _MixCase(
        "inverted_contributions_cancel_to_exact_zero",
        "int16",
        1,
        2,
        ((1.5, 0.6), (-1.5, -0.6)),
    ),
    _MixCase(
        "int16_saturation_never_wraps",
        "int16",
        2,
        2,
        ((1.5, 0.5, -1.5, -0.5), (1.5, -0.5, -1.5, 0.5)),
    ),
    _MixCase(
        "int32_saturation_never_wraps",
        "int32",
        1,
        2,
        ((1.5, -1.5), (1.5, -1.5)),
    ),
    _MixCase(
        "uint8_keeps_unsigned_center_and_saturates",
        "uint8",
        1,
        3,
        ((0.5625, 0.0, -1.0), (0.5625, 0.5625, -1.0)),
    ),
    _MixCase(
        "float32_clamps_after_summing",
        "float32",
        1,
        3,
        ((0.5, -0.75, 0.9), (0.25, -0.5, 0.5)),
    ),
    _MixCase(
        "stereo_interleaving_is_per_channel",
        "int16",
        2,
        1,
        ((0.25, -0.25), (0.25, 0.25)),
    ),
)


def _build_mix_execution() -> dict[str, Any]:
    cases: list[dict[str, Any]] = []
    for case in _MIX_CASES:
        values = _reference_mix(
            [list(payload) for payload in case.payloads],
            frame_count=case.frame_count,
            sample_format=case.sample_format,
            channel_count=case.channel_count,
        )
        payload_hex = _payload_hex(values, case.sample_format)
        cases.append(
            {
                "name": case.name,
                "operation": "mix_pcm",
                "input": {
                    "output_spec": {
                        "sample_rate": 48_000,
                        "channel_count": case.channel_count,
                        "sample_format": case.sample_format,
                    },
                    "frame_count": case.frame_count,
                    "contributions": [
                        {"float32_le_hex": _float32_bytes(list(payload)).hex()}
                        for payload in case.payloads
                    ],
                },
                "expected": {
                    "kind": "mixed_pcm",
                    "payload_hex": payload_hex,
                    "values": values,
                },
            }
        )
    cases.append(
        {
            "name": "payload_length_mismatch_is_rejected",
            "operation": "mix_pcm",
            "input": {
                "output_spec": {
                    "sample_rate": 48_000,
                    "channel_count": 2,
                    "sample_format": "int16",
                },
                "frame_count": 2,
                "contributions": [
                    {"float32_le_hex": _float32_bytes([0.0]).hex()},
                ],
            },
            "expected": {"kind": "error", "code": "media_audio_mix_invalid"},
        }
    )
    cases.append(
        {
            "name": "mix_output_spec_rejects_more_than_stereo",
            "operation": "mix_pcm",
            "input": {
                "output_spec": {
                    "sample_rate": 48_000,
                    "channel_count": 6,
                    "sample_format": "int16",
                },
                "frame_count": 1,
                "contributions": [
                    {"float32_le_hex": _float32_bytes([0.0]).hex()},
                ],
            },
            "expected": {
                "kind": "error",
                "code": "media_audio_output_spec_invalid",
            },
        }
    )
    return {
        "vector_schema": _VECTOR_SCHEMA,
        "evidence": "contract_exact",
        "authority": _AUDIO_CONTRACT,
        "generated_by": "tests/vectors/audio_playback/generate_audio_execution_candidates.py",
        "cases": cases,
    }


def _payload_hex(values: list[Any], sample_format: str) -> str:
    if sample_format == "float32":
        return _float32_bytes([float(value) for value in values]).hex()
    typecode = {"int16": "h", "int32": "i", "uint8": "B"}[sample_format]
    return array(typecode, values).tobytes().hex()


# ---------------------------------------------------------------------------
# decode_reference candidates
# ---------------------------------------------------------------------------


def _environment_fingerprint() -> dict[str, Any]:
    import av

    return {
        "pyav": av.__version__,
        "platform": sys.platform,
        "machine": platform.machine(),
        **{key: list(value) for key, value in av.library_versions.items()},
    }


def _media_provenance(names: list[str]) -> list[dict[str, Any]]:
    digests: dict[str, str] = {}
    for line in (_MEDIA_ROOT / "SHA256SUMS").read_text(encoding="utf-8").splitlines():
        digest, filename = line.split(maxsplit=1)
        digests[filename] = digest
    provenance = []
    for name in names:
        path = _MEDIA_ROOT / name
        actual = sha256(path.read_bytes()).hexdigest()
        recorded = digests[name]
        assert actual == recorded, f"{name} does not match SHA256SUMS"
        provenance.append({"file": name, "sha256": recorded})
    return provenance


@dataclass(frozen=True)
class _DecodeCase:
    name: str
    media: str
    container_stream_index: int
    kind: str
    format_stream_id: int | None
    source_sample_rate: int
    timeline_start: Fraction
    source_start: Fraction
    duration: Fraction
    physical_first_presentation_time: Fraction
    output_rate: int
    channel_count: int
    sample_format: str
    expected_error: str | None = None


_DECODE_CASES: tuple[_DecodeCase, ...] = (
    _DecodeCase(
        "absolute_grid_48k_stereo_contiguous_blocks",
        "av_multistream.mp4",
        1,
        "audio",
        2,
        48_000,
        Fraction(0),
        Fraction(0),
        Fraction(1, 4),
        Fraction(0),
        48_000,
        2,
        "int16",
    ),
    _DecodeCase(
        "fractional_phase_44100_to_48000",
        "av_multistream.mp4",
        3,
        "audio",
        4,
        44_100,
        Fraction(1, 30_000),
        Fraction(1, 88_200),
        Fraction(1, 5),
        Fraction(0),
        48_000,
        2,
        "int16",
    ),
    _DecodeCase(
        "nonzero_first_pts_48000_to_44100_mono",
        "av_cfr_offset.mp4",
        1,
        "audio",
        2,
        48_000,
        Fraction(1, 30_000),
        Fraction(1, 88_200),
        Fraction(1, 5),
        Fraction(1, 4),
        44_100,
        1,
        "float32",
    ),
    _DecodeCase(
        "trimmed_nonzero_source_and_timeline_windows",
        "av_sync_preview.mp4",
        1,
        "audio",
        2,
        48_000,
        Fraction(1, 2),
        Fraction(3, 2),
        Fraction(1, 10),
        Fraction(0),
        48_000,
        2,
        "int16",
    ),
    _DecodeCase(
        "sub_sample_boundaries_44_1k_output",
        "av_multistream.mp4",
        1,
        "audio",
        2,
        48_000,
        Fraction(1, 7),
        Fraction(1, 7),
        Fraction(1, 5),
        Fraction(0),
        44_100,
        1,
        "float32",
    ),
    _DecodeCase(
        "binding_id_mismatch_is_structural",
        "av_multistream.mp4",
        3,
        "audio",
        999,
        48_000,
        Fraction(0),
        Fraction(0),
        Fraction(1, 10),
        Fraction(0),
        48_000,
        2,
        "int16",
        expected_error="media_binding_id_mismatch",
    ),
    _DecodeCase(
        "binding_kind_mismatch_is_structural",
        "av_multistream.mp4",
        2,
        "audio",
        3,
        48_000,
        Fraction(0),
        Fraction(0),
        Fraction(1, 10),
        Fraction(0),
        48_000,
        2,
        "int16",
        expected_error="media_binding_kind_mismatch",
    ),
    _DecodeCase(
        "rate_mismatch_is_structural",
        "av_multistream.mp4",
        1,
        "audio",
        2,
        44_100,
        Fraction(0),
        Fraction(0),
        Fraction(1, 10),
        Fraction(0),
        48_000,
        2,
        "int16",
        expected_error="media_audio_sample_rate_mismatch",
    ),
    _DecodeCase(
        "first_pts_mismatch_is_structural",
        "av_multistream.mp4",
        1,
        "audio",
        2,
        48_000,
        Fraction(0),
        Fraction(0),
        Fraction(1, 10),
        Fraction(1, 4),
        48_000,
        2,
        "int16",
        expected_error="media_audio_timing_unavailable",
    ),
    _DecodeCase(
        "source_range_beyond_media_reports_short_output",
        "av_multistream.mp4",
        1,
        "audio",
        2,
        48_000,
        Fraction(0),
        Fraction(0),
        Fraction(2),
        Fraction(0),
        48_000,
        2,
        "int16",
        expected_error="media_resample_output_short",
    ),
    _DecodeCase(
        "missing_media_is_structural",
        "missing-audio-reference.mp4",
        1,
        "audio",
        2,
        48_000,
        Fraction(0),
        Fraction(0),
        Fraction(1, 10),
        Fraction(0),
        48_000,
        2,
        "int16",
        expected_error="media_file_missing",
    ),
)


def _time(value: Fraction) -> dict[str, int]:
    return {"value": value.numerator, "timescale": value.denominator}


def _build_decode_reference() -> dict[str, Any]:
    from movix.core import ContainerStreamBinding, StreamKind, Time, TimeRange
    from movix.media import (
        AudioOutputSpec,
        AudioSampleFormat,
        MediaError,
        PyAVAudioDecodeRequest,
        decode_audio_with_pyav,
    )

    kind_map = {"audio": StreamKind.AUDIO, "video": StreamKind.VIDEO}
    cases: list[dict[str, Any]] = []
    for case in _DECODE_CASES:
        request = PyAVAudioDecodeRequest(
            media_path=_MEDIA_ROOT / case.media,
            timeline_range=TimeRange(
                Time.seconds(case.timeline_start),
                Time.seconds(case.duration),
            ),
            source_range=TimeRange(
                Time.seconds(case.source_start),
                Time.seconds(case.duration),
            ),
            binding=ContainerStreamBinding(
                case.container_stream_index,
                kind_map[case.kind],
                case.format_stream_id,
            ),
            physical_first_presentation_time=Time.seconds(
                case.physical_first_presentation_time
            ),
            source_sample_rate=case.source_sample_rate,
            output_spec=AudioOutputSpec(
                case.output_rate,
                case.channel_count,
                AudioSampleFormat(case.sample_format),
            ),
        )
        input_json = {
            "media_file": case.media,
            "binding": {
                "container_stream_index": case.container_stream_index,
                "kind": case.kind,
                "format_stream_id": case.format_stream_id,
            },
            "source_sample_rate": case.source_sample_rate,
            "timeline_range": {
                "start": _time(case.timeline_start),
                "duration": _time(case.duration),
            },
            "source_range": {
                "start": _time(case.source_start),
                "duration": _time(case.duration),
            },
            "physical_first_presentation_time": _time(
                case.physical_first_presentation_time
            ),
            "output_spec": {
                "sample_rate": case.output_rate,
                "channel_count": case.channel_count,
                "sample_format": case.sample_format,
            },
        }
        if case.expected_error is not None:
            try:
                decode_audio_with_pyav(request)
            except MediaError as error:
                assert error.code == case.expected_error, error.code
            else:  # pragma: no cover - generator assertion
                raise AssertionError(f"{case.name} unexpectedly succeeded")
            cases.append(
                {
                    "name": case.name,
                    "operation": "decode_exact_audio_stream",
                    "input": input_json,
                    "expected": {"kind": "error", "code": case.expected_error},
                }
            )
            continue
        segment = decode_audio_with_pyav(request)
        payload = b"".join(block.payload for block in segment.blocks)
        cases.append(
            {
                "name": case.name,
                "operation": "decode_exact_audio_stream",
                "input": input_json,
                "expected": {
                    "kind": "decoded_segment",
                    "window": {
                        "source_sample_range": {
                            "start": segment.window.source_start_sample,
                            "end": segment.window.source_end_sample,
                            "count": segment.window.source_sample_count,
                        },
                        "output_frame_range": {
                            "start": segment.window.output_start_frame,
                            "end": segment.window.output_end_frame,
                            "count": segment.window.output_frame_count,
                        },
                    },
                    "payload_bytes": len(payload),
                },
                "reference": {
                    "payload_sha256": sha256(payload).hexdigest(),
                    "phase_time_base": _time(segment.phase_time_base),
                    "first_rebased_input_time": (
                        None
                        if segment.first_rebased_input_time is None
                        else _time(segment.first_rebased_input_time.to_fraction())
                    ),
                },
            }
        )
    media = sorted({case.media for case in _DECODE_CASES if not case.media.startswith("missing")})
    return {
        "vector_schema": _VECTOR_SCHEMA,
        "evidence": "provider_reference",
        "authority": "docs/media/AUDIO_PLAYBACK_RESOLUTION_V0_1.md#13-accepted后继source-independent-audio-stream-decode",
        "generated_by": "tests/vectors/audio_playback/generate_audio_execution_candidates.py",
        "reference_kind": "provider_build_pcm_reference",
        "captured_from": "movix.media.decode_audio_with_pyav",
        "environment": _environment_fingerprint(),
        "media_provenance": _media_provenance(media),
        "cases": cases,
    }


def _write(path: Path, document: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(document, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"wrote {path}")


def _validate_out_path(out: Path) -> Path:
    """Reject any output path that resolves into the frozen vector directory."""
    resolved = Path(out).expanduser().resolve()
    if resolved == _FROZEN_VECTOR_DIR or _FROZEN_VECTOR_DIR in resolved.parents:
        raise SystemExit(
            "refusing to write candidates inside the frozen vector directory: "
            f"{resolved}"
        )
    return resolved


def _pyav_available() -> bool:
    return importlib.util.find_spec("av") is not None


_BUILDERS = {
    "mix_execution": _build_mix_execution,
    "decode_reference": _build_decode_reference,
}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out",
        type=Path,
        required=True,
        help="candidate output directory (never a frozen golden path)",
    )
    parser.add_argument(
        "--only",
        choices=("mix_execution", "decode_reference"),
        default=None,
    )
    arguments = parser.parse_args(argv)
    out = _validate_out_path(arguments.out)

    if arguments.only is not None:
        targets = [arguments.only]
    else:
        targets = ["mix_execution", "decode_reference"]

    for name in targets:
        if name == "decode_reference" and not _pyav_available():
            if arguments.only == "decode_reference":
                print(
                    "PyAV is not installed; cannot generate decode_reference",
                    file=sys.stderr,
                )
                return 2
            print(
                "PyAV is not installed; skipping decode_reference",
                file=sys.stderr,
            )
            continue
        _write(out / f"{name}.json", _BUILDERS[name]())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
