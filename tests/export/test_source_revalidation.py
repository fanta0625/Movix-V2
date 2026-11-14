"""Focused regressions for the render-time source revision revalidation.

The behaviour under test is the split described by [Export Backend §6.2]:
every consumption checkpoint re-proves the cheap identity/size/mtime fact, the
container-level stream observation runs at the first checkpoint that finds the
configured interval elapsed for that source, and PUBLISH still re-observes
every source unconditionally.

These tests use a **controllable clock** and the real
``PyAVSourceRevisionObserver`` as the fact boundary (a counting wrapper around
it), so no test sleeps and no test replaces the revision comparison itself.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from time import monotonic

import pytest

import movix.export._pyav_backend as implementation
from movix.core import Time
from movix.export import (
    ExportBackendError,
    ExportBackendErrorCode,
    ExportPhase,
    SourceMediaRevision,
    export_with_pyav,
)
from movix.export._pyav_backend import PyAVSourceRevisionObserver

from tests.export.backend_support import make_backend_project, make_backend_request


class _Clock:
    """Monotonic stand-in the test advances explicitly."""

    def __init__(self, start: float = 100.0) -> None:
        self.value = start

    def __call__(self) -> float:
        return self.value

    def advance(self, seconds: float) -> None:
        self.value += seconds


class _CountingObserver:
    """Delegate to the real observer and count both observation kinds."""

    def __init__(
        self,
        inner: PyAVSourceRevisionObserver,
        clock: _Clock,
        *,
        facts_per_call: float = 0.0,
    ) -> None:
        self._inner = inner
        self._clock = clock
        self._facts_per_call = facts_per_call
        self.fact_calls = 0
        self.stream_calls = 0
        self.fact_ticks: list[float] = []
        self.stream_ticks: list[float] = []

    def observe_file_facts(self, request):
        self.fact_calls += 1
        self.fact_ticks.append(self._clock())
        self._clock.advance(self._facts_per_call)
        return self._inner.observe_file_facts(request)

    def observe(self, request):
        self.stream_calls += 1
        self.stream_ticks.append(self._clock())
        return self._inner.observe(request)


def _video_only_request(tmp_path: Path, *, duration: Time = Time.seconds(1)):
    project, timeline_id = make_backend_project(
        duration=duration,
        audio_index=None,
    )
    return make_backend_request(project, timeline_id, tmp_path / "out.mp4")


def _baselines(request, observer):
    return {
        item.media_target: observer.observe(item)
        for item in request.plan.source_revision_requests
    }


def _iter_frames(request, revalidation) -> int:
    seen = 0
    for frame in implementation._iter_video_frames(
        request,
        revalidation,
        lambda: False,
        lambda assumption: None,
    ):
        assert frame.descriptor.frame_index == seen
        seen += 1
    return seen


def test_every_video_frame_is_a_consumption_checkpoint(tmp_path: Path) -> None:
    """A long video-only render checks the source on every frame.

    The decode session is created once, so a checkpoint that only happened at
    session creation would show exactly one check here instead of one per
    output frame.
    """

    request = _video_only_request(tmp_path)
    assert request.plan.has_audio_stream is False
    clock = _Clock()
    observer = _CountingObserver(
        PyAVSourceRevisionObserver(request.job_id), clock
    )
    baselines = _baselines(request, PyAVSourceRevisionObserver(request.job_id))
    revalidation = implementation._SourceRevalidation(
        request, observer, baselines, now=clock
    )

    frames = _iter_frames(request, revalidation)

    assert frames == request.plan.video_frame_count > 1
    assert observer.fact_calls == frames
    # The whole default range stays inside one interval: one initial
    # container-level observation, no extra ones from the frame checkpoints.
    assert observer.stream_calls == 1


def test_long_video_only_render_reobserves_streams_at_the_interval(
    tmp_path: Path,
) -> None:
    """Checkpoint spacing is honoured on the video path alone (no audio)."""

    request = _video_only_request(tmp_path, duration=Time.seconds(2))
    clock = _Clock()
    per_frame = implementation._SOURCE_REVALIDATION_INTERVAL_SECONDS / 2
    observer = _CountingObserver(
        PyAVSourceRevisionObserver(request.job_id),
        clock,
        facts_per_call=per_frame,
    )
    baselines = _baselines(request, PyAVSourceRevisionObserver(request.job_id))
    revalidation = implementation._SourceRevalidation(
        request, observer, baselines, now=clock
    )

    frames = _iter_frames(request, revalidation)

    assert frames == request.plan.video_frame_count
    assert observer.fact_calls == frames
    expected = 1 + int((frames - 1) * per_frame
                       // implementation._SOURCE_REVALIDATION_INTERVAL_SECONDS)
    assert observer.stream_calls == expected > 1
    # Consecutive container-level observations are at least the interval apart.
    gaps = [
        later - earlier
        for earlier, later in zip(observer.stream_ticks, observer.stream_ticks[1:])
    ]
    assert gaps
    assert min(gaps) >= implementation._SOURCE_REVALIDATION_INTERVAL_SECONDS


def test_checkpoint_reuses_the_observation_inside_the_interval(
    tmp_path: Path,
) -> None:
    """Inside the interval the cheap fact is still proved, without reopening."""

    request = _video_only_request(tmp_path)
    clock = _Clock()
    observer = _CountingObserver(
        PyAVSourceRevisionObserver(request.job_id), clock
    )
    baselines = _baselines(request, PyAVSourceRevisionObserver(request.job_id))
    revalidation = implementation._SourceRevalidation(
        request, observer, baselines, now=clock
    )
    media_target = request.plan.source_revision_requests[0].media_target

    revalidation.check(media_target, phase=ExportPhase.RENDER)
    assert (observer.fact_calls, observer.stream_calls) == (1, 1)

    clock.advance(implementation._SOURCE_REVALIDATION_INTERVAL_SECONDS - 0.001)
    revalidation.check(media_target, phase=ExportPhase.RENDER)
    assert (observer.fact_calls, observer.stream_calls) == (2, 1)

    clock.advance(0.001)
    revalidation.check(media_target, phase=ExportPhase.RENDER)
    assert (observer.fact_calls, observer.stream_calls) == (3, 2)


def test_lightweight_fact_change_fails_typed_and_keeps_no_output(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A changed size is caught by the cheap checkpoint, not by a replay."""

    clock = _Clock()
    observers: list[_CountingObserver] = []
    mutate_at = 3
    real_observer = implementation.PyAVSourceRevisionObserver

    class _MutatingObserver(_CountingObserver):
        def observe_file_facts(self, request):
            result = super().observe_file_facts(request)
            if self.fact_calls >= mutate_at:
                # The file was replaced by a different-size file: only the
                # cheap fact can see it at this checkpoint.
                return (result[0], result[1], result[2] + 1, result[3])
            return result

    def factory(job_id: str) -> _CountingObserver:
        observer = _MutatingObserver(real_observer(job_id), clock)
        observers.append(observer)
        return observer

    monkeypatch.setattr(
        implementation, "PyAVSourceRevisionObserver", factory
    )
    request = _video_only_request(tmp_path, duration=Time.seconds(2))
    target = Path(request.target_path)

    with pytest.raises(ExportBackendError) as failure:
        export_with_pyav(request)

    assert failure.value.code is ExportBackendErrorCode.MEDIA_CHANGED
    assert failure.value.phase is ExportPhase.RENDER
    assert failure.value.publication is not None
    assert not target.exists()
    assert not tuple(tmp_path.glob(".*.tmp.mp4"))
    assert observers
    # The failure happened at the exact cheap checkpoint that first reported the
    # different size, before any further container-level observation.
    assert observers[0].fact_calls == mutate_at
    assert observers[0].stream_calls >= 1


def test_publish_reobserves_sources_and_blocks_publication(
    tmp_path: Path,
) -> None:
    """PUBLISH still re-observes every source, unconditionally."""

    project, timeline_id = make_backend_project(
        duration=Time.seconds(1), audio_index=None
    )
    target = tmp_path / "publish.mp4"
    request = make_backend_request(project, timeline_id, target)
    mutated = False
    observed_phases: list[ExportPhase] = []

    class _MutatingOnceObserver(PyAVSourceRevisionObserver):
        def observe(self, revision_request):
            nonlocal mutated
            revision = super().observe(revision_request)
            if mutated:
                return replace(
                    revision,
                    size_bytes=revision.size_bytes + 1,
                    observed_at_ns=0,
                )
            return revision

    def install(job_id: str):
        return _MutatingOnceObserver(job_id)

    original = implementation.PyAVSourceRevisionObserver
    implementation.PyAVSourceRevisionObserver = install
    try:
        def on_phase(phase: ExportPhase) -> None:
            nonlocal mutated
            observed_phases.append(phase)
            # The source changes after the render finished and before PUBLISH
            # re-observes it.
            if phase is ExportPhase.VERIFY:
                mutated = True

        with pytest.raises(ExportBackendError) as failure:
            export_with_pyav(request, phase_changed=on_phase)
    finally:
        implementation.PyAVSourceRevisionObserver = original

    assert failure.value.code is ExportBackendErrorCode.MEDIA_CHANGED
    assert failure.value.phase is ExportPhase.PUBLISH
    assert ExportPhase.PUBLISH in observed_phases
    assert not target.exists()
    assert not tuple(tmp_path.glob(".*.tmp.mp4"))


def test_revalidation_ignores_a_source_outside_the_plan(tmp_path: Path) -> None:
    """A target the plan never froze is not silently accepted as checked."""

    request = _video_only_request(tmp_path)
    clock = _Clock()
    observer = _CountingObserver(
        PyAVSourceRevisionObserver(request.job_id), clock
    )
    baselines = _baselines(request, PyAVSourceRevisionObserver(request.job_id))
    revalidation = implementation._SourceRevalidation(
        request, observer, baselines, now=clock
    )
    other_project, other_timeline = make_backend_project(
        media_name="export_bt709_asymmetric.mp4",
        duration=Time.seconds(1),
        audio_index=None,
    )
    foreign = make_backend_request(
        other_project, other_timeline, tmp_path / "foreign.mp4"
    ).plan.source_revision_requests[0].media_target

    revalidation.check(foreign, phase=ExportPhase.RENDER)

    assert (observer.fact_calls, observer.stream_calls) == (0, 0)


def test_default_clock_is_the_monotonic_read() -> None:
    """The interval is measured on the process monotonic clock by default."""

    request = _video_only_request(Path("."))
    baselines = _baselines(request, PyAVSourceRevisionObserver(request.job_id))
    revalidation = implementation._SourceRevalidation(
        request,
        PyAVSourceRevisionObserver(request.job_id),
        baselines,
    )
    assert revalidation._now is monotonic
    media_target = request.plan.source_revision_requests[0].media_target
    assert isinstance(baselines[media_target], SourceMediaRevision)
    assert revalidation.baseline(media_target) is baselines[media_target]
