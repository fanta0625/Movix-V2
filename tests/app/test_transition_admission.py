"""Cancellable background handle proof and its request identity."""

from __future__ import annotations

from dataclasses import replace
from fractions import Fraction
from pathlib import Path
from threading import Event
from time import monotonic, sleep

import pytest

from movix.app._transition_admission import (
    TransitionHandleFailure,
    TransitionHandleLifecycle,
    TransitionHandleOwner,
    TransitionHandleRequest,
    TransitionMediaRevision,
    transition_handle_samples,
)
from movix.core import (
    Clip,
    ClipCompositing,
    FrameRate,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    ProgramCanvas,
    ProgramSettings,
    Project,
    Time,
    TimeRange,
    Timeline,
    TrackKind,
    Transition,
    TransitionAlignment,
    TransitionColor,
    TransitionKind,
    VideoElement,
    VideoStream,
    create_project_semantic_snapshot,
)
from movix.editing import ProjectEditVersion
from movix.media import PreviewVideoDecodeCancelled
from tests.app.test_transition_inspection import _cut_project
from tests.app.test_transition_media_inspection import _bound_project, _scope
from tests.preflight.expected_media_support import expected_media_baseline


def _transition() -> Transition:
    return Transition(
        "transition",
        TransitionKind.CROSS_DISSOLVE,
        "track",
        "clip-0",
        5,
        TransitionAlignment.CENTER,
        right_clip_id="clip-1",
    )


def _with_transition(project, transition=None):
    transition = transition or _transition()
    timeline = project.timeline
    project._replace_timeline(Timeline(
        timeline.id,
        timeline.name,
        timeline.tracks,
        timeline.metadata,
        transitions=(transition,),
    ))
    return project


def _expected(project) -> ProjectEditVersion:
    return ProjectEditVersion(
        "session-1",
        project.id,
        project.sequence.id,
        project.timeline.id,
        0,
    )


def _request(project, transition=None):
    transition = transition or _transition()
    media = tuple(
        TransitionMediaRevision(
            asset.id,
            0,
            f"evidence-{asset.id}",
            "evidence-set",
            expected_media_baseline(),
        )
        for asset in project.assets
    )
    return TransitionHandleRequest(
        _scope(project),
        _expected(project),
        transition,
        project,
        media,
    )


def _wait(callback, timeout=5.0):
    done = Event()
    results = []

    def continuation(delivery):
        results.append(delivery)
        done.set()

    callback(continuation)
    assert done.wait(timeout)
    return results[-1]


def test_handle_samples_follow_cut_and_alignment() -> None:
    project = _cut_project()
    rate = FrameRate(25)
    samples = transition_handle_samples(project, _transition())
    assert [sample.side for sample in samples] == ["left", "right"]
    assert samples[0].source_time == Time.frames(62, rate)
    assert samples[1].source_time == Time.frames(18, rate)


def _speed_fade_project() -> tuple[Project, Transition]:
    """One 120-frame source Clip at 2x with a centered fade-to-color."""

    rate = FrameRate(25)
    project = Project.create(
        name="Transition admission",
        timeline_name="Timeline",
        sequence_name="Sequence",
        program_settings=ProgramSettings(
            edit_rate=rate,
            canvas=ProgramCanvas(1_920, 1_080, Fraction(1)),
        ),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(track_id="track", name="V1", kind=TrackKind.MEDIA)
    project.add_asset(
        asset_id="asset-0",
        name="asset-0",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX, "/transition/asset-0.mov"
        ),
        streams=(
            VideoStream(
                id="video",
                frame_rate=rate,
                duration=Time.frames(120, rate),
            ),
        ),
    )
    element = VideoElement(
        "video-0",
        "asset-0",
        "video",
        TimeRange(Time.zero(), Time.frames(120, rate)),
        TimeRange(Time.zero(), Time.frames(120, rate)),
    )
    editor.insert_clip(
        "track",
        Clip(
            id="clip-0",
            name="<Clip 0>",
            timeline_range=TimeRange(Time.zero(), Time.frames(120, rate)),
            elements=(element,),
            primary_element_id=element.id,
            compositing=ClipCompositing(),
        ),
    )
    editor.set_clip_speed("clip-0", Fraction(2))
    timeline = project.timeline
    transition = Transition(
        "fade",
        TransitionKind.FADE_TO_COLOR,
        "track",
        "clip-0",
        10,
        TransitionAlignment.CENTER,
        color=TransitionColor(10, 20, 30),
    )
    project._replace_timeline(
        Timeline(
            timeline.id,
            timeline.name,
            timeline.tracks,
            timeline.metadata,
            transitions=(transition,),
        )
    )
    return project, transition


def test_handle_samples_use_the_clip_time_map() -> None:
    """The proved handle frame is the time-mapped frame, not the 1x frame."""

    project, transition = _speed_fade_project()
    samples = transition_handle_samples(project, transition)
    # 120 source frames at 2x play 60 Program frames; the fade covers
    # Program frames 50..59, so the last frame maps to source frame 118.
    assert samples[0].source_time == Time.frames(118, FrameRate(25))


def test_missing_media_is_typed_async_failure_without_mutation() -> None:
    project = _with_transition(_bound_project())
    before = create_project_semantic_snapshot(project)
    request = _request(project)
    assert request.identity.media == tuple(
        sorted(request.media, key=lambda value: value.asset_id)
    )
    assert request.identity.digest
    owner = TransitionHandleOwner()
    try:
        delivery = _wait(
            lambda callback: owner.submit(request, callback)
        )
    finally:
        owner.close()
    assert delivery.lifecycle is TransitionHandleLifecycle.FAILED
    assert delivery.failure is TransitionHandleFailure.MEDIA_MISSING
    assert project.timeline.transitions == (_transition(),)
    assert create_project_semantic_snapshot(project) == before


def test_cancel_during_decode_is_terminal_and_never_ready(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from tests.ui.test_transition_edit_semantic import _real_cut_project

    project = _with_transition(_real_cut_project())
    asset = project.get_asset("camera")
    path = Path(asset.semantic_media_target.normalized_absolute_path)
    stat = path.stat()
    baseline = replace(
        expected_media_baseline(),
        size_bytes=stat.st_size,
        modified_time_ns=stat.st_mtime_ns,
    )
    media = (
        TransitionMediaRevision(
            asset.id, 0, "evidence-camera", "evidence-set", baseline,
        ),
    )
    request = TransitionHandleRequest(
        _scope(project),
        _expected(project),
        _transition(),
        project,
        media,
    )
    started = Event()
    release = Event()

    class FakeSession:
        def decode_at(
            self, source_time, *, generation, cancelled=None,
        ):
            started.set()
            while not release.wait(0.01):
                if cancelled is not None and cancelled():
                    raise PreviewVideoDecodeCancelled()
            raise PreviewVideoDecodeCancelled()

        def close(self) -> None:
            return

    captured: dict[str, object] = {}

    def fake_open(source, *, cancel_token=None, **_kwargs):
        captured["token"] = cancel_token
        assert cancel_token is not None
        return FakeSession()

    monkeypatch.setattr(
        "movix.app._transition_admission.open_preview_video_session",
        fake_open,
    )
    owner = TransitionHandleOwner()
    results = []
    try:
        subscription = owner.submit(request, results.append)
        assert started.wait(5.0)
        assert owner.cancel(subscription)
        deadline = monotonic() + 5.0
        while not results and monotonic() < deadline:
            sleep(0.01)
        assert results and results[-1].lifecycle is (
            TransitionHandleLifecycle.CANCELLED
        )
        assert results[-1].failure is TransitionHandleFailure.CANCELLED
        assert owner.active_count == 0
        token = captured["token"]
        assert token is not None and token.cancelled
        assert owner.wait_until_idle(5.0)
        assert owner.running_count == 0
        assert len(results) == 1
    finally:
        release.set()
        owner.close()






def test_payload_rejects_admission_from_another_revision() -> None:
    from movix.app.workspace_commands import AddTimelineTransitionCommandPayload

    project = _with_transition(_cut_project())
    request = _request(project)
    stale = replace(request.identity, project_revision=999)
    with pytest.raises(ValueError):
        AddTimelineTransitionCommandPayload(
            request.transition, request.expected, stale
        )

def test_identity_media_recheck_detects_file_revision_change() -> None:
    from tests.ui.test_transition_edit_semantic import _real_cut_project
    from movix.app._transition_admission import transition_admission_is_current

    project = _with_transition(_real_cut_project())
    asset = project.get_asset("camera")
    stat = Path(asset.semantic_media_target.normalized_absolute_path).stat()
    baseline = replace(
        expected_media_baseline(),
        size_bytes=stat.st_size,
        modified_time_ns=stat.st_mtime_ns,
    )
    media = (
        TransitionMediaRevision("camera", 0, None, "set", baseline),
    )
    identity = TransitionHandleRequest(
        _scope(project),
        _expected(project),
        _transition(),
        project,
        media,
    ).identity
    assert transition_admission_is_current(project, identity)
    changed = replace(
        identity,
        media=(replace(media[0], baseline=replace(
            baseline, modified_time_ns=baseline.modified_time_ns + 1,
        )),),
    )
    assert not transition_admission_is_current(project, changed)



def test_cancel_before_worker_start_releases_running_count(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from tests.ui.test_transition_edit_semantic import _real_cut_project

    project = _with_transition(_real_cut_project())
    asset = project.get_asset("camera")
    stat = Path(asset.semantic_media_target.normalized_absolute_path).stat()
    baseline = replace(
        expected_media_baseline(),
        size_bytes=stat.st_size,
        modified_time_ns=stat.st_mtime_ns,
    )
    request = TransitionHandleRequest(
        _scope(project),
        _expected(project),
        _transition(),
        project,
        (TransitionMediaRevision("camera", 0, None, "set", baseline),),
    )
    started = Event()
    release = Event()

    class FakeSession:
        def decode_at(
            self, source_time, *, generation, cancelled=None,
        ):
            started.set()
            while not release.wait(0.01):
                if cancelled is not None and cancelled():
                    raise PreviewVideoDecodeCancelled()
            raise PreviewVideoDecodeCancelled()

        def close(self) -> None:
            return

    monkeypatch.setattr(
        "movix.app._transition_admission.open_preview_video_session",
        lambda source, *, cancel_token=None, **_kwargs: FakeSession(),
    )
    owner = TransitionHandleOwner(max_workers=1)
    results = []
    try:
        first = owner.submit(request, results.append)
        assert started.wait(5.0)
        second = owner.submit(request, results.append)
        assert owner.cancel(second)
        assert owner.running_count == 1
        assert owner.active_count == 1
        release.set()
        assert owner.cancel(first)
        assert owner.wait_until_idle(5.0)
        assert owner.running_count == 0
        assert len(results) == 2
    finally:
        release.set()
        owner.close()



def test_cancel_token_init_failure_is_terminal_without_decode(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.app import _transition_admission as module

    project = _with_transition(_bound_project())
    before = create_project_semantic_snapshot(project)
    request = _request(project)
    opens: list[object] = []

    def fail_token():
        raise RuntimeError("native cancel token unavailable")

    def fail_open(*args, **kwargs):
        opens.append((args, kwargs))
        raise AssertionError("decode session must not open")

    monkeypatch.setattr(module, "PreviewVideoCancelToken", fail_token)
    monkeypatch.setattr(module, "open_preview_video_session", fail_open)
    owner = TransitionHandleOwner()
    deliveries = []
    try:
        subscription = owner.submit(request, deliveries.append)
        assert len(deliveries) == 1
        delivery = deliveries[0]
        assert delivery.lifecycle is TransitionHandleLifecycle.FAILED
        assert delivery.failure is TransitionHandleFailure.WORKER_FAILED
        assert "cancel token" in (delivery.failure_message or "")
        assert opens == []
        assert owner.active_count == 0
        assert owner.running_count == 0
        assert owner.wait_until_idle(1.0)
        assert owner.cancel(subscription) is False
        assert len(deliveries) == 1
        assert create_project_semantic_snapshot(project) == before
    finally:
        owner.close()

def test_request_identity_changes_with_media_revision() -> None:
    project = _with_transition(_cut_project())
    request = _request(project)
    changed = replace(
        request,
        media=(
            replace(request.media[0], observation_revision=1),
            *request.media[1:],
        ),
    )
    assert request.identity.digest != changed.identity.digest
