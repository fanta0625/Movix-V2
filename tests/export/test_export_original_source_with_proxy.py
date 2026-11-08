"""Export always reads the original media, never a runtime proxy.

A proxy is Preview/Timeline runtime media. These assertions pin the two rules
that keep exported pixels and timing unchanged:

* the plan's media targets and source-revision requests are the original Asset
  targets, even when a verified proxy exists for the same revision and the
  Preview resolver would pick it;
* no Export module reads a proxy owner, proxy binding or decode-source resolver,
  so a missing, stale or failed proxy can never change or fail an Export.
"""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path

import pytest

from movix.app import DecodeStreamRequest, RuntimeDecodeSourceResolver
from movix.core import MediaPathFlavor
from movix.export import ExportPresetId
from movix.media import (
    ProxyBinding,
    ProxyMediaFacts,
    ProxyMediaOwner,
    ProxySpec,
    publish_proxy_metadata,
)

from .support import build_test_export_plan, make_export_scenario

FIXTURE = Path(__file__).parents[1] / "fixtures" / "media" / "preview_25fps.mp4"


def _facts(*, width: int, height: int) -> ProxyMediaFacts:
    return ProxyMediaFacts(
        presentation_start=Fraction(0),
        duration=Fraction(2),
        frame_rate_mode="constant",
        declared_frame_rate=Fraction(25),
        frame_count=50,
        display_transform="rotate-0",
        pixel_aspect_ratio=Fraction(1),
        color_primaries=None,
        color_transfer=None,
        color_matrix=None,
        color_range=None,
        coded_width=width,
        coded_height=height,
    )


def test_export_plan_keeps_original_targets_with_a_ready_proxy(
    tmp_path: Path,
) -> None:
    scenario = make_export_scenario()
    project = scenario.project
    timeline_id = project.timeline.id
    plan = build_test_export_plan(
        project,
        timeline_id,
        ExportPresetId.LANDSCAPE_1080P_V0_1,
    )
    planned_targets = {
        request.media_target.resolved_location_key
        for request in plan.source_revision_requests
    }
    asset_targets = {
        asset.semantic_media_target.resolved_location_key
        for asset in project.assets
    }
    assert planned_targets == asset_targets

    # Publish a verified proxy for that exact asset revision and prove the
    # Preview resolver would pick it.  The Export plan must still name the
    # original target: it never consults this decision.
    revision = "rev-export"
    owner = ProxyMediaOwner(tmp_path / "proxies")
    binding = ProxyBinding(FIXTURE, revision, ProxySpec(720))
    generation = owner.plan(binding)
    assert generation is not None
    generation.target_path.parent.mkdir(parents=True, exist_ok=True)
    generation.target_path.write_bytes(b"proxy-payload")
    publish_proxy_metadata(
        generation,
        facts=_facts(width=160, height=96),
        original_facts=_facts(width=3840, height=2160),
    )
    resolver = RuntimeDecodeSourceResolver(owner)
    decision = resolver.bind(
        DecodeStreamRequest(
            asset_id="asset-export",
            original_path=FIXTURE,
            media_revision=revision,
            container_stream_index=0,
            format_stream_id=None,
            coded_width=3840,
            coded_height=2160,
            pixel_aspect_ratio=Fraction(1),
        )
    )
    assert decision.is_proxy

    replanned = build_test_export_plan(
        project,
        timeline_id,
        ExportPresetId.LANDSCAPE_1080P_V0_1,
    )
    assert {
        request.media_target.resolved_location_key
        for request in replanned.source_revision_requests
    } == asset_targets

    # A failed or stale proxy is equally invisible to Export.
    owner.invalidate(FIXTURE)
    failed = resolver.bind(
        DecodeStreamRequest(
            asset_id="asset-export",
            original_path=FIXTURE,
            media_revision=revision,
            container_stream_index=0,
            format_stream_id=None,
            coded_width=3840,
            coded_height=2160,
            pixel_aspect_ratio=Fraction(1),
        )
    )
    assert failed.is_proxy is False
    assert failed.path == FIXTURE
    assert {
        request.media_target.resolved_location_key
        for request in build_test_export_plan(
            project,
            timeline_id,
            ExportPresetId.LANDSCAPE_1080P_V0_1,
        ).source_revision_requests
    } == asset_targets


def test_export_package_never_reads_proxy_or_decode_source_state() -> None:
    root = Path(__file__).parents[2] / "src" / "movix" / "export"
    forbidden = (
        "movix.media.proxy",
        "ProxyMediaOwner",
        "proxy_binding",
        "RuntimeDecodeSourceResolver",
        "decode_source_resolver",
        "decode_source_kind",
    )
    for path in sorted(root.rglob("*.py")):
        source = path.read_text(encoding="utf-8")
        for token in forbidden:
            assert token not in source, f"{path.name} reads {token}"


def test_media_path_flavor_stays_a_project_fact() -> None:
    # The frozen media target is a Project/observation identity; a proxy is
    # runtime media with no Project representation at all.
    assert MediaPathFlavor.POSIX.value == "posix"
    assert MediaPathFlavor.WINDOWS.value == "windows"


@pytest.mark.parametrize("state", ["missing", "stale", "failed"])
def test_proxy_state_never_changes_the_planned_original(
    tmp_path: Path,
    state: str,
) -> None:
    scenario = make_export_scenario()
    project = scenario.project
    timeline_id = project.timeline.id
    owner = ProxyMediaOwner(tmp_path / "proxies")
    binding = ProxyBinding(FIXTURE, "rev-export", ProxySpec(720))
    if state == "stale":
        generation = owner.plan(binding)
        assert generation is not None
        generation.target_path.parent.mkdir(parents=True, exist_ok=True)
        generation.target_path.write_bytes(b"proxy-payload")
        publish_proxy_metadata(
            generation,
            facts=_facts(width=160, height=96),
            original_facts=_facts(width=3840, height=2160),
        )
        generation.target_path.write_bytes(b"x")
    elif state == "failed":
        owner.mark_failed(binding, "proxy_generation_encode_failed")
    plan = build_test_export_plan(
        project,
        timeline_id,
        ExportPresetId.LANDSCAPE_1080P_V0_1,
    )
    assert {
        request.media_target.resolved_location_key
        for request in plan.source_revision_requests
    } == {
        asset.semantic_media_target.resolved_location_key
        for asset in project.assets
    }
