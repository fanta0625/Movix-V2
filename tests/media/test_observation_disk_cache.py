"""On-disk verified observation cache: format, freshness and bounds."""

from __future__ import annotations

from dataclasses import replace
from fractions import Fraction
from pathlib import Path
import json
import os

import pytest

from movix.core import LocalSemanticMediaTarget, MediaPathFlavor
from movix.media import MediaLocationObservation, MediaObservationRequest
from movix.media import MediaObservationScope, MediaUriKind
from movix.media._observation_disk_cache import (
    MediaObservationDiskCache,
    default_media_observation_cache_root,
    observation_cache_key,
)
from movix.media.color import VideoColorFacts

from tests.media.test_expected_media_observation import _baseline, _observed


def _target(
    tmp_path: Path, *, name: str = "source.mp4"
) -> LocalSemanticMediaTarget:
    media = tmp_path / name
    media.write_bytes(b"0123456789")
    flavor = (
        MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX
    )
    return LocalSemanticMediaTarget(flavor, media.as_posix())


def _request(
    tmp_path: Path,
    *,
    asset_id: str = "asset-1",
    value: str = "one",
) -> MediaObservationRequest:
    target = _target(tmp_path, name=f"source-{value}.mp4")
    return MediaObservationRequest(
        asset_id=asset_id,
        target=target,
        location=MediaLocationObservation(
            "source.mp4",
            MediaUriKind.PROJECT_RELATIVE,
            target.resolved_location_key,
        ),
        scope=MediaObservationScope(
            tab_id=f"tab-{value}",
            session_id=f"session-{value}",
            runtime_id=f"runtime-{value}",
            runtime_generation=0,
            project_id=f"project-{value}",
            project_revision=0,
            source_context_id=f"source-{value}",
            source_context_revision=0,
        ),
    )


def _observation_with_color():
    """One observation carrying every persisted fact, including color/decode."""

    from movix.media.color import ColorFieldState

    state = ColorFieldState.UNSPECIFIED
    base = _observed(_baseline())
    color = VideoColorFacts(
        primaries="bt709",
        transfer="bt709",
        matrix="bt709",
        range=None,
        primaries_state=state,
        transfer_state=state,
        matrix_state=state,
        range_state=state,
        bit_depth=8,
        pixel_format="yuv420p",
        coded_width_pixels=1_920,
        coded_height_pixels=1_080,
        raw_primaries=1,
        raw_transfer=1,
        raw_matrix=1,
        raw_range=1,
        media_size_bytes=123,
        media_modified_time_ns=456,
    )
    from movix.media._expected_media_observation import (
        ObservedVideoStreamColor,
        ObservedVideoStreamDecodeFacts,
    )

    return replace(
        base,
        video_color=(ObservedVideoStreamColor(0, 1, color),),
        video_decode_facts=(
            ObservedVideoStreamDecodeFacts(
                0,
                1,
                codec="h264",
                bit_depth=8,
                chroma_subsampling="420",
                declared_frame_rate=Fraction(30, 1),
            ),
        ),
    )


def test_round_trip_preserves_the_verified_observation(tmp_path: Path) -> None:
    cache = MediaObservationDiskCache(tmp_path / "cache")
    request = _request(tmp_path)
    observation = _observation_with_color()

    assert cache.store(request.work_key, observation) is True
    loaded = cache.load(request.work_key)

    assert loaded is not None
    assert loaded.revision_signature == observation.revision_signature
    assert loaded.location == observation.location
    assert loaded.video_color == observation.video_color
    assert loaded.video_decode_facts == observation.video_decode_facts
    assert loaded.video_decode_facts[0].declared_frame_rate == Fraction(30, 1)


def test_asset_identity_is_retargeted_not_part_of_the_cache_key(
    tmp_path: Path,
) -> None:
    cache = MediaObservationDiskCache(tmp_path / "cache")
    first = _request(tmp_path, asset_id="asset-1")
    second = replace(
        _request(tmp_path, asset_id="asset-2"), asset_id="asset-2"
    )

    assert first.work_key == second.work_key
    cache.store(first.work_key, _observed(_baseline()))
    loaded = cache.load(second.work_key)

    assert loaded is not None
    assert loaded.asset_id == "asset-1"


def test_cadence_mode_is_part_of_the_cache_key(tmp_path: Path) -> None:
    from movix.media import CadenceProbeMode

    cache = MediaObservationDiskCache(tmp_path / "cache")
    full = _request(tmp_path)
    quick = replace(full, cadence_probe_mode=CadenceProbeMode.NONE)

    cache.store(full.work_key, _observed(_baseline()))

    assert full.work_key != quick.work_key
    assert cache.load(quick.work_key) is None
    assert cache.load(full.work_key) is not None
    assert observation_cache_key(full.work_key) != observation_cache_key(
        quick.work_key
    )


@pytest.mark.parametrize(
    "mutate",
    (
        lambda document: document.update({"format": "other.format.v9"}),
        lambda document: document.update({"digest": "0" * 64}),
        lambda document: document.update({"payload": "{not json"}),
        lambda document: document.pop("payload"),
        lambda document: document.update({"unexpected": 1}),
    ),
)
def test_unverifiable_record_is_a_miss_and_is_removed(
    tmp_path: Path,
    mutate,
) -> None:
    cache = MediaObservationDiskCache(tmp_path / "cache")
    request = _request(tmp_path)
    assert cache.store(request.work_key, _observed(_baseline())) is True
    path = next(iter(sorted((tmp_path / "cache").glob("*.json"))))
    document = json.loads(path.read_text(encoding="utf-8"))
    mutate(document)
    path.write_text(json.dumps(document), encoding="utf-8")

    assert cache.load(request.work_key) is None
    assert not path.exists()


def test_truncated_record_is_a_miss(tmp_path: Path) -> None:
    cache = MediaObservationDiskCache(tmp_path / "cache")
    request = _request(tmp_path)
    cache.store(request.work_key, _observed(_baseline()))
    path = next(iter((tmp_path / "cache").glob("*.json")))
    path.write_bytes(path.read_bytes()[:40])

    assert cache.load(request.work_key) is None
    assert not path.exists()


def test_missing_directory_is_a_miss_not_an_error(tmp_path: Path) -> None:
    cache = MediaObservationDiskCache(tmp_path / "absent")

    assert cache.load(_request(tmp_path).work_key) is None
    assert cache.usage() == (0, 0)


def test_entry_and_byte_bounds_evict_the_oldest_records(
    tmp_path: Path,
) -> None:
    cache = MediaObservationDiskCache(tmp_path / "cache", max_entries=2)
    requests = [
        _request(tmp_path, asset_id=f"asset-{index}", value=str(index))
        for index in range(3)
    ]
    for index, request in enumerate(requests):
        before = set(cache.directory.glob("*.json"))
        assert cache.store(request.work_key, _observed(_baseline())) is True
        # Stamp only the record just written, so the eviction order of the
        # following store is deterministic instead of a scandir tie.
        for path in set(cache.directory.glob("*.json")) - before:
            os.utime(path, ns=(1_000_000 + index * 1_000_000,) * 2)

    entries, _bytes = cache.usage()
    assert entries == 2
    assert cache.load(requests[0].work_key) is None
    assert cache.load(requests[2].work_key) is not None

    byte_cache = MediaObservationDiskCache(tmp_path / "bytes", max_bytes=1)
    byte_cache.store(requests[0].work_key, _observed(_baseline()))
    assert byte_cache.usage()[0] == 0


def test_discard_and_clear_remove_only_derived_records(tmp_path: Path) -> None:
    cache = MediaObservationDiskCache(tmp_path / "cache")
    request = _request(tmp_path)
    cache.store(request.work_key, _observed(_baseline()))
    assert cache.discard(request.work_key) is True
    assert cache.discard(request.work_key) is False

    cache.store(request.work_key, _observed(_baseline()))
    cache.clear()
    assert cache.usage() == (0, 0)


def test_default_root_prefers_the_explicit_override(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setenv(
        "MOVIX_MEDIA_OBSERVATION_CACHE_DIR", str(tmp_path / "override")
    )
    assert default_media_observation_cache_root() == tmp_path / "override"

    monkeypatch.delenv("MOVIX_MEDIA_OBSERVATION_CACHE_DIR")
    resolved = default_media_observation_cache_root()
    assert resolved is not None
    assert resolved.name == "observations"
