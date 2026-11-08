"""Bounded background proxy generation and its typed per-Asset status.

The scheduler owns the work queue, cancellation and status projection only; the
proxy artefact belongs to ``ProxyMediaOwner`` and the original/proxy decode
decision belongs to ``RuntimeDecodeSourceResolver``. Nothing here touches the
Project, history, dirty, revision, recovery or Export.
"""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path
from threading import Event

import pytest

from movix.app import (
    DecodeFallbackReason,
    DecodeSourceKind,
    DecodeStreamRequest,
    ProxyGenerationRequest,
    ProxyGenerationScheduler,
    ProxyWorkState,
    RuntimeDecodeSourceResolver,
)
from movix.media import (
    PROXY_GENERATION_ENCODE_FAILED,
    ProxyGenerationError,
    ProxyGenerationPlan,
    ProxyMediaFacts,
    ProxyMediaOwner,
    publish_proxy_metadata,
)

FOUR_K = (3840, 2160)


def _facts(*, width: int, height: int) -> ProxyMediaFacts:
    return ProxyMediaFacts(
        presentation_start=Fraction(0),
        duration=Fraction(10),
        frame_rate_mode="constant",
        declared_frame_rate=Fraction(25),
        frame_count=250,
        display_transform="rotate-0",
        pixel_aspect_ratio=Fraction(1),
        color_primaries="bt709",
        color_transfer="bt709",
        color_matrix="bt709",
        color_range="limited",
        coded_width=width,
        coded_height=height,
    )


class _Recorder:
    def __init__(self, *, fail: str | None = None) -> None:
        self.calls: list[ProxyGenerationPlan] = []
        self.fail = fail

    def __call__(self, plan: ProxyGenerationPlan, cancel: Event) -> None:
        self.calls.append(plan)
        if cancel.is_set():
            raise ProxyGenerationError("proxy_generation_cancelled")
        if self.fail is not None:
            raise ProxyGenerationError(self.fail)
        plan.target_path.parent.mkdir(parents=True, exist_ok=True)
        plan.target_path.write_bytes(b"proxy-bytes")
        publish_proxy_metadata(
            plan,
            facts=_facts(width=1280, height=720),
            original_facts=_facts(width=3840, height=2160),
        )


def _original(tmp_path: Path) -> Path:
    path = tmp_path / "clip_4k.mp4"
    path.write_bytes(b"original")
    return path


def _request(
    path: Path,
    *,
    asset_id: str = "asset-1",
    revision: str = "rev-a",
    raster: tuple[int, int] = FOUR_K,
    scope: str = "tab-1",
) -> ProxyGenerationRequest:
    return ProxyGenerationRequest(
        scope=scope,
        asset_id=asset_id,
        original_path=path,
        media_revision=revision,
        coded_width=raster[0],
        coded_height=raster[1],
    )


def _scheduler(
    tmp_path: Path,
    recorder: _Recorder,
    *,
    active: int = 1,
) -> ProxyGenerationScheduler:
    return ProxyGenerationScheduler(
        ProxyMediaOwner(tmp_path / "proxies"),
        max_active=active,
        encoder=recorder,
        spawn=lambda target: target(),
    )


def test_only_heavy_sources_are_proxied(tmp_path: Path) -> None:
    recorder = _Recorder()
    scheduler = _scheduler(tmp_path, recorder)
    status = scheduler.request(_request(_original(tmp_path), raster=(1920, 1080)))
    assert status.state is ProxyWorkState.NOT_PROXIED
    assert recorder.calls == []
    assert scheduler.status("asset-1").state is ProxyWorkState.NOT_PROXIED


def test_ready_proxy_is_published_and_usable(tmp_path: Path) -> None:
    recorder = _Recorder()
    scheduler = _scheduler(tmp_path, recorder)
    original = _original(tmp_path)
    status = scheduler.request(_request(original))
    assert len(recorder.calls) == 1
    ready = scheduler.status("asset-1")
    assert ready.state is ProxyWorkState.READY
    assert ready.proxy_revision is not None
    assert ready.byte_size == len(b"proxy-bytes")
    del status
    # The resolver now picks the proxy for the same original revision.
    resolver = RuntimeDecodeSourceResolver(scheduler.proxy_owner)
    binding = resolver.bind(
        DecodeStreamRequest(
            asset_id="asset-1",
            original_path=original,
            media_revision="rev-a",
            container_stream_index=0,
            format_stream_id=None,
            coded_width=3840,
            coded_height=2160,
            pixel_aspect_ratio=Fraction(1),
            color_primaries="bt709",
            color_transfer="bt709",
            color_matrix="bt709",
            color_range="limited",
        )
    )
    assert binding.source_kind is DecodeSourceKind.PROXY


def test_a_ready_proxy_is_not_generated_twice(tmp_path: Path) -> None:
    recorder = _Recorder()
    scheduler = _scheduler(tmp_path, recorder)
    original = _original(tmp_path)
    scheduler.request(_request(original))
    scheduler.request(_request(original))
    assert len(recorder.calls) == 1
    assert scheduler.diagnostics()["completed"] == 1


def test_failure_is_typed_and_keeps_the_original_in_use(tmp_path: Path) -> None:
    recorder = _Recorder(fail=PROXY_GENERATION_ENCODE_FAILED)
    scheduler = _scheduler(tmp_path, recorder)
    original = _original(tmp_path)
    scheduler.request(_request(original))
    status = scheduler.status("asset-1")
    assert status.state is ProxyWorkState.FAILED
    assert status.failure == PROXY_GENERATION_ENCODE_FAILED
    resolver = RuntimeDecodeSourceResolver(scheduler.proxy_owner)
    binding = resolver.bind(
        DecodeStreamRequest(
            asset_id="asset-1",
            original_path=original,
            media_revision="rev-a",
            container_stream_index=0,
            format_stream_id=None,
            coded_width=3840,
            coded_height=2160,
            pixel_aspect_ratio=Fraction(1),
        )
    )
    assert binding.source_kind is DecodeSourceKind.ORIGINAL
    assert binding.fallback_reason is DecodeFallbackReason.PROXY_FAILED
    assert binding.path == original


def test_closing_a_scope_cancels_its_work(tmp_path: Path) -> None:
    recorder = _Recorder()
    scheduler = ProxyGenerationScheduler(
        ProxyMediaOwner(tmp_path / "proxies"),
        encoder=recorder,
        # Queue the job without running it so the scope cancel can reach it.
        spawn=lambda target: None,
    )
    original = _original(tmp_path)
    scheduler.request(_request(original))
    # The spawn stub never runs the job, so it is in flight and cancellable.
    assert scheduler.diagnostics()["active"] == 1
    scheduler.cancel_scope("tab-1")
    status = scheduler.status("asset-1")
    assert status.state is ProxyWorkState.CANCELLED
    assert recorder.calls == []
    scheduler.close()


def test_a_changed_original_revision_invalidates_the_old_proxy(
    tmp_path: Path,
) -> None:
    recorder = _Recorder()
    scheduler = _scheduler(tmp_path, recorder)
    original = _original(tmp_path)
    scheduler.request(_request(original, revision="rev-a"))
    assert scheduler.status("asset-1").state is ProxyWorkState.READY
    scheduler.invalidate_original(original)
    assert scheduler.status("asset-1").state is ProxyWorkState.STALE
    scheduler.request(_request(original, revision="rev-b"))
    assert len(recorder.calls) == 2
    current = scheduler.status("asset-1")
    assert current.state is ProxyWorkState.READY


def test_generation_is_bounded_by_the_active_limit(tmp_path: Path) -> None:
    recorder = _Recorder()
    pending: list = []
    scheduler = ProxyGenerationScheduler(
        ProxyMediaOwner(tmp_path / "proxies"),
        max_active=1,
        encoder=recorder,
        spawn=lambda target: pending.append(target),
    )
    first = _original(tmp_path)
    second = tmp_path / "clip_2_4k.mp4"
    second.write_bytes(b"original")
    scheduler.request(_request(first, asset_id="asset-1"))
    scheduler.request(_request(second, asset_id="asset-2"))
    diagnostics = scheduler.diagnostics()
    assert diagnostics["active"] == 1
    assert diagnostics["queued"] == 1
    assert len(pending) == 1
    pending.pop()()
    assert scheduler.diagnostics()["active"] == 1
    assert scheduler.diagnostics()["queued"] == 0
    assert len(pending) == 1
    pending.pop()()
    assert scheduler.diagnostics()["completed"] == 2


def test_status_types_are_typed(tmp_path: Path) -> None:
    from movix.app import ProxyWorkStatus

    with pytest.raises(ValueError):
        ProxyWorkStatus("", ProxyWorkState.QUEUED)
    with pytest.raises(ValueError):
        ProxyWorkStatus("asset-1", ProxyWorkState.FAILED)
    status = ProxyWorkStatus("asset-1", ProxyWorkState.READY)
    assert status.is_terminal is True
    assert ProxyWorkStatus("asset-1", ProxyWorkState.GENERATING).is_terminal is False


def test_status_listeners_see_every_transition_and_can_leave(
    tmp_path: Path,
) -> None:
    recorder = _Recorder()
    scheduler = _scheduler(tmp_path, recorder)
    seen: list[ProxyWorkState] = []

    def listener(status) -> None:
        seen.append(status.state)

    scheduler.add_status_listener(listener)
    scheduler.request(_request(_original(tmp_path)))
    # Runnable spawn means one request walks queued -> generating -> ready.
    assert seen == [
        ProxyWorkState.QUEUED,
        ProxyWorkState.GENERATING,
        ProxyWorkState.READY,
    ]
    scheduler.remove_status_listener(listener)
    seen.clear()
    scheduler.invalidate_original(_original(tmp_path))
    # A removed listener is never called again for later transitions.
    assert seen == []


def test_a_failing_listener_never_breaks_generation(tmp_path: Path) -> None:
    recorder = _Recorder()
    scheduler = _scheduler(tmp_path, recorder)

    def listener(_status) -> None:
        raise RuntimeError("listener failure")

    scheduler.add_status_listener(listener)
    scheduler.request(_request(_original(tmp_path)))
    assert scheduler.status("asset-1").state is ProxyWorkState.READY
    assert len(recorder.calls) == 1
