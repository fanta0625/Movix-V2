from __future__ import annotations

from movix.core import create_project_semantic_snapshot

import json
from copy import deepcopy
from pathlib import Path

import pytest

from movix.core import FrameRate, Project, Time, VideoDisplayTransform, VideoFrameRateMode
from movix.media import (
    CadenceProbeMode,
    IgnoredStream,
    MediaDiagnostic,
    MediaError,
    MediaProbe,
    ProbedAudioStream,
    ProbedVideoStream,
    import_probed_asset,
)

from tests.core.support import local_media_target, make_empty_project
from tests.media.support import color_facts


VECTOR_PATH = (
    Path(__file__).parents[1]
    / "vectors"
    / "media_import"
    / "v0_1"
    / "normalized_probe_import.json"
)


def test_normalized_probe_import_vectors() -> None:
    document = json.loads(VECTOR_PATH.read_text(encoding="utf-8"))
    assert document["vector_schema"] == "movix.media_import.vector.v0.2"

    for case in document["cases"]:
        project = make_empty_project(name="Vector", project_id="project-1")
        before = create_project_semantic_snapshot(project)
        probe = _probe(case["probe"])
        request = dict(case["request"])
        request["semantic_media_target"] = local_media_target(
            request.pop("semantic_media_path")
        )
        if "stream_ids" in request:
            request["stream_ids"] = {
                int(index): stream_id
                for index, stream_id in request["stream_ids"].items()
            }

        if "expected_error" in case:
            with pytest.raises(MediaError) as raised:
                import_probed_asset(project, probe, **request)
            assert raised.value.code == case["expected_error"]["code"], case["name"]
            assert create_project_semantic_snapshot(project) == before, case["name"]
            continue

        import_probed_asset(project, probe, **request)
        snapshot = create_project_semantic_snapshot(project)
        actual_asset = json.loads(snapshot.normalized_bytes)["assets"][0]
        expected_asset = deepcopy(case["expected_asset"])
        expected_target = local_media_target(
            expected_asset.pop("semantic_media_path")
        )
        expected_asset["semantic_media_target"] = {
            "kind": "local",
            "path_flavor": expected_target.path_flavor.value,
            "normalized_absolute_path": expected_target.normalized_absolute_path,
        }
        expected_asset["expected_media_baseline"] = None
        assert actual_asset == expected_asset, case["name"]


def _probe(value: dict[str, object]) -> MediaProbe:
    streams = []
    for stream in value["streams"]:  # type: ignore[union-attr]
        common = {
            "container_stream_index": stream["container_stream_index"],
            "format_stream_id": stream["format_stream_id"],
            "duration": _optional_time(stream["duration"]),
            "first_presentation_time": _time(stream["first_presentation_time"]),
            "presentation_offset": _time(stream["presentation_offset"]),
        }
        if stream["kind"] == "video":
            rate = stream["frame_rate"]
            streams.append(
                ProbedVideoStream(
                    **common,
                    frame_rate_mode=VideoFrameRateMode(stream["frame_rate_mode"]),
                    frame_rate=(
                        None
                        if rate is None
                        else FrameRate(rate["numerator"], rate["denominator"])
                    ),
                    display_transform=VideoDisplayTransform(
                        **stream["display_transform"]
                    ),
                    color=color_facts(),
                )
            )
        else:
            streams.append(
                ProbedAudioStream(
                    **common,
                    sample_rate=stream["sample_rate"],
                )
            )

    ignored_streams = tuple(
        IgnoredStream(**stream)
        for stream in value.get("ignored_streams", [])  # type: ignore[union-attr]
    )
    diagnostics = tuple(
        MediaDiagnostic(
            code=diagnostic["code"],
            message=diagnostic["message"],
            container_stream_index=diagnostic.get("container_stream_index"),
            details=tuple(diagnostic.get("details", {}).items()),
        )
        for diagnostic in value.get("diagnostics", [])  # type: ignore[union-attr]
    )
    return MediaProbe(
        cadence_probe_mode=CadenceProbeMode(value["cadence_probe_mode"]),
        streams=tuple(streams),
        ignored_streams=ignored_streams,
        diagnostics=diagnostics,
    )


def _time(value: dict[str, int]) -> Time:
    return Time(value["value"], value["timescale"])


def _optional_time(value: dict[str, int] | None) -> Time | None:
    return None if value is None else _time(value)
