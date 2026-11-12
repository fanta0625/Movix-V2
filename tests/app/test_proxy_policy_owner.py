"""Session proxy policy: auto/force/off, prediction, feedback and sharing.

The policy owner is the one composition of the session mode, the import
prediction, the real playback feedback and the existing scheduler. It never
writes the Project and never owns a second queue.
"""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path
from threading import Event

import pytest

from movix.app import (
    ProxyFeedbackTuning,
    ProxyGenerationScheduler,
    ProxyPlaybackSample,
    ProxyPolicyOwner,
    ProxySourceContext,
    ProxyWorkState,
)
from movix.core import Time
from movix.media import (
    ProxyGenerationPlan,
    ProxyMode,
    ProxyMediaFacts,
    ProxyMediaOwner,
    ProxyTriggerReason,
    publish_proxy_metadata,
)


def _facts(width: int, height: int) -> ProxyMediaFacts:
    return ProxyMediaFacts(
        presentation_start=Fraction(0),
        duration=Fraction(4),
        frame_rate_mode="constant",
        declared_frame_rate=Fraction(30),
        frame_count=120,
        display_transform="rotate-0",
        pixel_aspect_ratio=Fraction(1),
        color_primaries="bt709",
        color_transfer="bt709",
        color_matrix="bt709",
        color_range="limited",
        coded_width=width,
        coded_height=height,
    )


class _Encoder:
    def __init__(self) -> None:
        self.calls: list[ProxyGenerationPlan] = []

    def __call__(self, plan: ProxyGenerationPlan, cancel: Event) -> None:
        self.calls.append(plan)
        if cancel.is_set():
            raise AssertionError("unexpected cancel")
        plan.target_path.parent.mkdir(parents=True, exist_ok=True)
        plan.target_path.write_bytes(b"proxy")
        publish_proxy_metadata(
            plan,
            facts=_facts(1280, 720),
            original_facts=_facts(3840, 2088),
        )


def _context(
    tmp_path: Path,
    *,
    scope: str = "tab-1",
    asset_id: str = "asset-1",
    width: int = 3840,
    height: int = 2088,
    revision: str = "rev-a",
    codec: str | None = "h264",
    bit_depth: int | None = 8,
    chroma: str | None = "4:2:0",
    fps: Fraction | None = Fraction(30),
    filename: str | None = None,
) -> ProxySourceContext:
    path = tmp_path / (filename or f"{asset_id}.mp4")
    if not path.exists():
        path.write_bytes(b"original")
    return ProxySourceContext(
        scope=scope,
        asset_id=asset_id,
        original_path=path,
        media_revision=revision,
        coded_width=width,
        coded_height=height,
        declared_frame_rate=fps,
        frame_rate_proven=True,
        codec=codec,
        bit_depth=bit_depth,
        chroma_subsampling=chroma,
    )


def _policy(
    tmp_path: Path,
    *,
    encoder: _Encoder | None = None,
    spawn=None,
) -> tuple[ProxyPolicyOwner, _Encoder]:
    proxy_enc = encoder or _Encoder()
    scheduler = ProxyGenerationScheduler(
        ProxyMediaOwner(tmp_path / "proxies"),
        encoder=proxy_enc,
        spawn=spawn or (lambda target: target()),
    )
    return (
        ProxyPolicyOwner(
            scheduler.proxy_owner,
            scheduler,
            feedback_tuning=ProxyFeedbackTuning(),
        ),
        proxy_enc,
    )


def test_default_mode_is_auto_and_is_per_label_and_asset(tmp_path: Path) -> None:
    policy, _encoder = _policy(tmp_path)
    assert policy.mode_for("tab-1", "asset-1").value == "auto"
    policy.set_mode("tab-1", "asset-1", ProxyMode.FORCE)
    assert policy.mode_for("tab-1", "asset-1").value == "force"
    # Another label keeps its own default; nothing is Project state.
    assert policy.mode_for("tab-2", "asset-1").value == "auto"


def test_the_non_standard_recording_is_predicted_and_requested(
    tmp_path: Path,
) -> None:
    policy, encoder = _policy(tmp_path)
    decision = policy.note_source(_context(tmp_path))
    assert decision.generate is True
    assert ProxyTriggerReason.SPATIAL_LOAD in decision.reasons
    assert len(encoder.calls) == 1
    assert policy.snapshot("tab-1", "asset-1").requested_reason == (
        "spatial_load"
    )


def test_a_lightweight_source_is_not_requested(tmp_path: Path) -> None:
    policy, encoder = _policy(tmp_path)
    decision = policy.note_source(
        _context(tmp_path, width=1920, height=1080)
    )
    assert decision.generate is False
    assert encoder.calls == []


def test_force_overrides_the_prediction(tmp_path: Path) -> None:
    policy, encoder = _policy(tmp_path)
    context = _context(tmp_path, width=640, height=480)
    policy.set_mode("tab-1", "asset-1", ProxyMode.FORCE, context=context)
    assert len(encoder.calls) == 1
    assert policy.snapshot("tab-1", "asset-1").requested_reason == "user_force"


def test_off_withdraws_the_request_and_never_uses_the_proxy(
    tmp_path: Path,
) -> None:
    pending: list = []
    policy, encoder = _policy(tmp_path, spawn=lambda target: pending.append(target))
    context = _context(tmp_path)
    policy.note_source(context)
    assert policy.scheduler.status("asset-1").state is ProxyWorkState.GENERATING
    policy.set_mode("tab-1", "asset-1", ProxyMode.OFF, context=context)
    assert encoder.calls == []
    assert policy.scheduler.status("asset-1").state is ProxyWorkState.CANCELLED
    decision = policy.note_source(context)
    assert decision.generate is False
    assert decision.reasons == (ProxyTriggerReason.USER_OFF,)
    assert policy.request_for(
        context, reason=ProxyTriggerReason.USER_FORCE
    ) is None


def test_shared_work_is_not_cancelled_by_one_label_turning_off(
    tmp_path: Path,
) -> None:
    pending: list = []
    policy, encoder = _policy(tmp_path, spawn=lambda target: pending.append(target))
    first = _context(tmp_path, scope="tab-1", asset_id="asset-1")
    # The same original file observed by a second label: same path and revision,
    # a different Asset id. This is the shared-work case.
    second = _context(
        tmp_path, scope="tab-2", asset_id="asset-9", filename="asset-1.mp4"
    )
    policy.note_source(first)
    policy.note_source(second)
    assert policy.scheduler.diagnostics()["shared_requests"] == 1
    policy.set_mode("tab-1", "asset-1", ProxyMode.OFF, context=first)
    assert policy.scheduler.status("asset-9").state is ProxyWorkState.GENERATING
    pending.pop()()
    assert policy.scheduler.status("asset-9").state is ProxyWorkState.READY
    assert len(encoder.calls) == 1


def test_sustained_playback_feedback_requests_a_proxy_the_prediction_missed(
    tmp_path: Path,
) -> None:
    policy, encoder = _policy(tmp_path)
    context = _context(tmp_path, width=1920, height=1080)
    decision = policy.note_source(context)
    assert decision.generate is False
    budget = Time(1, 30)
    trigger = None
    for index in range(20):
        trigger = policy.note_playback_sample(
            ProxyPlaybackSample(
                asset_id=context.asset_id,
                media_revision=context.media_revision,
                observed_at=Time(index, 30),
                demand_time=Time(index, 30),
                latency=Time(2, 30),
                budget=budget,
                playing=True,
            ),
            context,
        ) or trigger
    assert trigger is not None
    assert trigger.reason is ProxyTriggerReason.SUSTAINED_OVER_BUDGET
    assert len(encoder.calls) == 1
    assert policy.snapshot("tab-1", "asset-1").requested_reason == (
        "sustained_over_budget"
    )


def test_feedback_never_requests_for_a_proxy_delivery_or_another_mode(
    tmp_path: Path,
) -> None:
    policy, encoder = _policy(tmp_path)
    context = _context(tmp_path, width=1920, height=1080)
    sample = ProxyPlaybackSample(
        asset_id=context.asset_id,
        media_revision=context.media_revision,
        observed_at=Time(0, 30),
        demand_time=Time(0, 30),
        latency=Time(2, 30),
        budget=Time(1, 30),
        playing=True,
    )
    policy.set_mode("tab-1", "asset-1", ProxyMode.OFF)
    for index in range(20):
        assert policy.note_playback_sample(sample, context) is None
    assert encoder.calls == []


def test_a_revision_change_is_a_new_source(tmp_path: Path) -> None:
    policy, encoder = _policy(tmp_path)
    old = _context(tmp_path, revision="rev-a")
    policy.note_source(old)
    new = _context(tmp_path, revision="rev-b")
    policy.note_source(new)
    assert len(encoder.calls) == 2


def test_releasing_a_label_scope_drops_its_policy(tmp_path: Path) -> None:
    policy, _encoder = _policy(tmp_path)
    context = _context(tmp_path)
    policy.note_source(context)
    policy.release_scope("tab-1")
    assert policy.mode_for("tab-1", "asset-1").value == "auto"
    assert policy.scheduler.status("asset-1").state is ProxyWorkState.READY
    assert policy.diagnostics()["entries"] == 0


def test_a_source_that_cannot_be_encoded_keeps_a_typed_rejection(
    tmp_path: Path,
) -> None:
    policy, encoder = _policy(tmp_path)
    context = ProxySourceContext(
        scope="tab-1",
        asset_id="asset-1",
        original_path=_context(tmp_path).original_path,
        media_revision="rev-a",
        coded_width=1,
        coded_height=1,
        codec="h264",
        bit_depth=8,
        chroma_subsampling="4:2:0",
    )
    change = policy.set_mode(
        "tab-1", "asset-1", ProxyMode.FORCE, context=context
    )
    assert change.mode is ProxyMode.FORCE
    assert encoder.calls == []
    assert policy.snapshot("tab-1", "asset-1").rejection == (
        "proxy_source_raster_invalid"
    )


def test_policy_types_are_typed(tmp_path: Path) -> None:
    policy, _encoder = _policy(tmp_path)
    with pytest.raises(ValueError):
        policy.mode_for("", "asset-1")
    with pytest.raises(TypeError):
        policy.set_mode("tab-1", "asset-1", "auto")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        policy.set_mode(
            "tab-2",
            "asset-1",
            ProxyMode.FORCE,
            context=_context(tmp_path, scope="tab-1"),
        )
    assert policy.epoch >= 0


def test_a_failed_generation_is_retried_with_its_own_typed_reason(
    tmp_path: Path,
) -> None:
    """A failure is terminal for that attempt, never for the Asset.

    The Media Panel retry re-asks the same source through the same policy entry,
    so the second attempt must be a new request with its own typed reason while
    the artefact stays failed until it really verifies.
    """

    from movix.media import PROXY_GENERATION_ENCODE_FAILED, ProxyGenerationError

    class _FlakyEncoder(_Encoder):
        def __init__(self) -> None:
            super().__init__()
            self.failures = 1

        def __call__(self, plan: ProxyGenerationPlan, cancel: Event) -> None:
            if self.failures:
                self.failures -= 1
                self.calls.append(plan)
                raise ProxyGenerationError(PROXY_GENERATION_ENCODE_FAILED)
            super().__call__(plan, cancel)

    policy, encoder = _policy(tmp_path, encoder=_FlakyEncoder())
    context = _context(tmp_path)
    policy.note_source(context)
    failed = policy.scheduler.status("asset-1")
    assert failed.state is ProxyWorkState.FAILED
    assert failed.failure == PROXY_GENERATION_ENCODE_FAILED
    assert policy.snapshot("tab-1", "asset-1").requested_reason == (
        "spatial_load"
    )

    status = policy.request_for(context, reason=ProxyTriggerReason.USER_RETRY)
    assert status is not None
    # The retry is a new attempt of the same binding, not a replayed failure.
    assert status.state in (
        ProxyWorkState.QUEUED,
        ProxyWorkState.GENERATING,
    )
    assert status.trigger == "user_retry"
    assert policy.scheduler.status("asset-1").state is ProxyWorkState.READY
    assert len(encoder.calls) == 2
    assert policy.snapshot("tab-1", "asset-1").requested_reason == "user_retry"


def test_retry_is_refused_when_the_policy_is_off(tmp_path: Path) -> None:
    """``off`` keeps the original media; it is never a hidden retry route."""

    policy, encoder = _policy(tmp_path)
    context = _context(tmp_path)
    policy.set_mode("tab-1", "asset-1", ProxyMode.OFF, context=context)
    assert (
        policy.request_for(context, reason=ProxyTriggerReason.USER_RETRY)
        is None
    )
    assert encoder.calls == []
