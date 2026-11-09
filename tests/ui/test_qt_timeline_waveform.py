"""Real-media Qt tests for the Timeline waveform leaf."""

from __future__ import annotations

from fractions import Fraction
import importlib.util
import os
from pathlib import Path
import time
from types import SimpleNamespace

import pytest

from tests.core.support import insert_media_clip


pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None
    or importlib.util.find_spec("av") is None,
    reason="PySide6 and PyAV are required for the Timeline waveform leaf",
)


MEDIA_ROOT = Path(__file__).parents[1] / "fixtures" / "media"


def _target(path: Path):
    from movix.core import LocalSemanticMediaTarget, MediaPathFlavor

    flavor = MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX
    return LocalSemanticMediaTarget(flavor, str(path).replace("\\", "/"))


def _import_av(project, asset_id: str, path: Path):
    from movix.media import (
        CadenceProbeMode,
        import_probed_asset,
        probe_local_media,
    )

    probe = probe_local_media(path, cadence_probe_mode=CadenceProbeMode.FULL_SCAN)
    target = _target(path)
    confirmed = tuple(
        f"{stream.kind.value}-stream-{stream.container_stream_index}"
        for stream in probe.streams
    )
    asset = import_probed_asset(
        project,
        probe,
        asset_id=asset_id,
        name="Program A/V",
        semantic_media_target=target,
        confirmed_stream_ids=confirmed,
    )
    return asset, target


def _linked_project():
    from movix.core import FrameRate, Time, TimeRange, TrackKind
    from tests.core.support import make_empty_project, insert_av_clip, insert_media_clip

    project = make_empty_project(
        name="Waveform leaf",
        project_id="waveform-leaf",
        edit_rate=FrameRate(25, 1),
    )
    media_path = (MEDIA_ROOT / "av_sync_preview.mp4").resolve()
    _asset, _target = _import_av(project, "asset-wave", media_path)
    editor = project.edit_timeline(project.timeline.id)
    video = editor.add_track(track_id="track-v1", name="V1", kind=TrackKind.MEDIA)
    audio = editor.add_track(track_id="track-a1", name="A1", kind=TrackKind.MEDIA)
    insert_av_clip(editor,
        video_track_id=video.id,
        audio_track_id=audio.id,
        asset_id="asset-wave",
        video_stream_id="video-stream-0",
        audio_stream_id="audio-stream-1",
        at=Time.zero(),
        asset_source_range=TimeRange(Time.zero(), Time.seconds(3)),
        video_clip_id="clip-linked-v",
        audio_clip_id="clip-linked-v",
        link_id="link-wave",
    )
    return project


def _audio_only_project():
    from movix.core import FrameRate, Time, TimeRange, TrackKind
    from tests.core.support import make_empty_project

    project = make_empty_project(
        name="Waveform leaf",
        project_id="waveform-leaf",
        edit_rate=FrameRate(25, 1),
    )
    media_path = (MEDIA_ROOT / "av_sync_preview.mp4").resolve()
    _import_av(project, "asset-wave", media_path)
    editor = project.edit_timeline(project.timeline.id)
    audio = editor.add_track(track_id="track-a1", name="A1", kind=TrackKind.MEDIA)
    insert_media_clip(editor, editor.project,
        clip_id="clip-audio",
        track_id=audio.id,
        asset_id="asset-wave",
        stream_id="audio-stream-1",
        at=Time.zero(),
        source_range=TimeRange(Time.zero(), Time.seconds(3)),
    )
    return project


def _session(project):
    revision = {"value": 0}
    context = SimpleNamespace(
        session_id="session-wave",
        source_context_id="source-wave",
        source_context_revision=1,
    )

    def observe():
        return SimpleNamespace(
            project=project,
            state=SimpleNamespace(
                session_id="session-wave",
                project_id=project.id,
                sequence_id=project.sequence.id,
                project_revision=revision["value"],
            ),
        )

    return SimpleNamespace(
        _observe_source_context=lambda: context,
        observe=observe,
        revision=revision,
    )


def _publish_project(owner, adapter, project, *, revision: int = 0):
    from movix.core import Time, TimeRange
    from movix.ui.viewmodel import TimelineViewModel
    from movix.ui.viewmodel._timeline_render_projection import (
        _TimelineViewportPayload,
    )

    view_model = TimelineViewModel.from_timeline(
        project.timeline,
        edit_rate=project.sequence.program_settings.edit_rate,
        pixels_per_second=500,
    )
    envelope = owner.publish_view_model(
        view_model,
        tab_id="tab-wave",
        session_id="session-wave",
        runtime_id="runtime-wave",
        runtime_generation=1,
        tab_revision=0,
        session_revision=0,
        project_revision=revision,
        runtime_revision=revision,
        selection_correlation=f"selection-wave-{revision}",
        selected_clip_ids=(),
        primary_clip_id=None,
        expected_renderer_epoch=owner.renderer_epoch,
        expected_render_generation=owner.render_generation,
    )
    assert envelope is not None, "view model publication failed"
    envelope = owner.publish_viewport(
        _TimelineViewportPayload(
            horizontal_scale=Fraction(1, 1),
            offset=(Fraction(0, 1), Fraction(0, 1)),
            logical_viewport_size=(Fraction(900, 1), Fraction(360, 1)),
            normalized_dpr=Fraction(1, 1),
            visible_time_range=TimeRange(Time.zero(), Time.seconds(3)),
        ),
        tab_id="tab-wave",
        session_id="session-wave",
        runtime_id="runtime-wave",
        runtime_generation=1,
        current_tab_id="tab-wave",
        base_viewport_revision=envelope.viewport_revision,
        expected_renderer_epoch=owner.renderer_epoch,
        expected_render_generation=owner.render_generation,
    )
    assert envelope is not None
    assert adapter._set_render_envelope(envelope)
    return envelope


def _rendered_timeline(project):
    from movix.ui.qt._timeline_quick_adapter import _TimelineQuickAdapter
    from movix.ui.viewmodel._timeline_render_projection import (
        _TimelineRenderProjectionOwner,
    )
    from PySide6.QtWidgets import QApplication

    owner = _TimelineRenderProjectionOwner(
        tab_id="tab-wave",
        session_id="session-wave",
        runtime_id="runtime-wave",
        runtime_generation=1,
    )
    adapter = _TimelineQuickAdapter(owner)
    adapter.resize(900, 360)
    adapter.show()
    _publish_project(owner, adapter, project)
    application = QApplication.instance()
    assert application is not None
    application.processEvents()
    return owner, adapter


def _runtime(project, render_owner, adapter, *, waveform_owner=None, session=None):
    from movix.media import MediaObservationOwner, TimelineFilmstripOwner
    from movix.ui.qt._workspace_timeline_resource import (
        _WorkspaceTimelineResourceRuntime,
    )

    return _WorkspaceTimelineResourceRuntime(
        tab_id="tab-wave",
        session_id="session-wave",
        runtime_id="runtime-wave",
        runtime_generation=1,
        project=project,
        project_revision=0,
        session=session or _session(project),
        render_owner=render_owner,
        render_view=adapter,
        observation_owner=MediaObservationOwner(max_workers=2),
        filmstrip_owner=TimelineFilmstripOwner(),
        waveform_owner=waveform_owner,
        parent=adapter,
    )


def _wait(application, predicate, *, timeout=20.0, description="state"):
    deadline = time.monotonic() + timeout
    while not predicate():
        application.processEvents()
        if time.monotonic() >= deadline:
            raise AssertionError(f"timed out waiting for {description}")
        time.sleep(0.005)
    application.processEvents()


def _waveform_summary(adapter):
    root = adapter._quick_view.rootObject()
    assert root is not None
    return (
        str(root.property("renderedWaveformModeSummary")),
        int(root.property("renderedWaveformSampleCount")),
    )


def test_real_waveform_reaches_the_qml_leaf(
    qt_application: object, monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = _audio_only_project()
    render_owner, adapter = _rendered_timeline(project)
    runtime = _runtime(project, render_owner, adapter)
    try:
        _wait(
            qt_application,
            lambda: runtime.accepted_evidence is not None,
            description="accepted media evidence",
        )
        runtime.on_viewport_changed()
        _wait(
            qt_application,
            lambda: all(
                sample.state == "ready"
                for visual in runtime.waveform_visuals
                for sample in visual.samples
            )
            and bool(runtime.waveform_visuals),
            description="ready waveform cells",
        )
        summary, count = _waveform_summary(adapter)
        assert count > 0
        # An independent Audio Clip draws the two-sided envelope.
        assert ":double:" in summary
        ready = [
            sample
            for visual in runtime.waveform_visuals
            for sample in visual.samples
            if sample.state == "ready"
        ]
        assert ready
        assert all(sample.minimum <= sample.maximum for sample in ready)
        # A real signal is not a flat silent line.
        assert any(
            sample.maximum - sample.minimum > 0.01 for sample in ready
        )
        # Replanning an unchanged ready horizon must not reduce its peaks again.
        def unexpected_reduction(*args, **kwargs):
            raise AssertionError("unchanged ready cells were recomputed")

        reduction = runtime._waveform_cell_envelope
        monkeypatch.setattr(
            runtime, "_waveform_cell_envelope", unexpected_reduction
        )
        before = runtime.waveform_visuals
        runtime.on_viewport_changed()
        assert runtime.waveform_visuals == before
        calls = []

        def record_reduction(*args, **kwargs):
            calls.append(args[1].sample_key)
            return reduction(*args, **kwargs)

        monkeypatch.setattr(
            runtime, "_waveform_cell_envelope", record_reduction
        )
        # Keeping decoded chunks across cancellation must not keep stale
        # generation-scoped reductions or their subscription requests.
        runtime._cancel_waveform(stale=True, keep_data=True)
        visuals, unresolved = runtime._reconcile_waveform()
        assert calls
        assert not unresolved
        assert visuals == before
    finally:
        runtime.close()


def test_changed_media_drops_accepted_waveform_evidence(
    qt_application: object, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Waveform shares accepted media, so a changed Asset drops its peaks."""

    import movix.ui.qt._workspace_timeline_resource as runtime_module

    project = _audio_only_project()
    render_owner, adapter = _rendered_timeline(project)
    runtime = _runtime(project, render_owner, adapter)
    try:
        _wait(
            qt_application,
            lambda: runtime.accepted_evidence is not None,
            description="accepted media evidence",
        )
        runtime.on_viewport_changed()
        _wait(
            qt_application,
            lambda: any(
                sample.state == "ready"
                for visual in runtime.waveform_visuals
                for sample in visual.samples
            ),
            description="ready waveform cells",
        )
        stale_tokens = set(runtime._waveform_requests)
        assert stale_tokens
        assert runtime.waveform_artifact_count > 0

        monkeypatch.setattr(
            runtime_module,
            "_classify_timeline_media_against_asset",
            lambda **_kwargs: SimpleNamespace(
                token="changed",
                status_text="Media changed",
            ),
        )
        runtime._plan_waveform()

        assert not runtime._accepted_media
        assert not (stale_tokens & set(runtime._waveform_requests))
        assert not (stale_tokens & set(runtime._waveform_artifacts))
        assert runtime.waveform_artifact_count == 0
        assert not any(
            sample.state == "ready"
            for visual in runtime.waveform_visuals
            for sample in visual.samples
        )
    finally:
        runtime.close()


def test_linked_card_is_single_sided_and_audio_card_two_sided(
    qt_application: object,
) -> None:
    project = _linked_project()
    render_owner, adapter = _rendered_timeline(project)
    runtime = _runtime(project, render_owner, adapter)
    try:
        _wait(
            qt_application,
            lambda: runtime.accepted_evidence is not None,
        )
        runtime.on_viewport_changed()
        _wait(
            qt_application,
            lambda: any(
                sample.state == "ready"
                for visual in runtime.waveform_visuals
                for sample in visual.samples
            ),
        )
        summary, _count = _waveform_summary(adapter)
        assert ":single:" in summary
        assert ":double:" not in summary
        # The linked composite card keeps its Video role; the waveform is the
        # linked Audio companion's peaks.
        linked_plan = next(
            plan for plan in render_owner.projection._waveform_plans.values()
            if plan.linked
        )
        assert linked_plan.audio_clip_id == "clip-linked-v"
    finally:
        runtime.close()


def test_detach_reuses_peaks_without_redecoding(
    qt_application: object, monkeypatch: pytest.MonkeyPatch
) -> None:
    from movix.media.timeline_waveform import WaveformPeakDecoder

    calls = {"count": 0}
    original = WaveformPeakDecoder.decode_chunk

    def counting(self, identity):
        calls["count"] += 1
        return original(self, identity)

    monkeypatch.setattr(WaveformPeakDecoder, "decode_chunk", counting)
    project = _linked_project()
    render_owner, adapter = _rendered_timeline(project)
    session = _session(project)
    runtime = _runtime(project, render_owner, adapter, session=session)
    try:
        _wait(
            qt_application,
            lambda: runtime.accepted_evidence is not None,
        )
        runtime.on_viewport_changed()
        _wait(
            qt_application,
            lambda: all(
                sample.state != "pending"
                for visual in runtime.waveform_visuals
                for sample in visual.samples
            )
            and bool(runtime.waveform_visuals),
        )
        decode_calls = calls["count"]
        assert decode_calls > 0
        assert runtime.waveform_artifact_count == 2
        summary, _count = _waveform_summary(adapter)
        assert ":single:" in summary

        # Detach the Audio Element: it becomes its own audio-only Clip with a
        # two-sided waveform, but the underlying peaks are the same source data
        # and must not be decoded again.
        editor = project.edit_timeline(project.timeline.id)
        editor.detach_clip(
            "clip-linked-v",
            ("clip-linked-v-element-a",),
            new_clip_ids=("clip-linked-audio",),
            new_track_ids=("track-a2",),
            new_track_names=("A2",),
        )
        session.revision["value"] = 1
        _publish_project(render_owner, adapter, project, revision=1)
        runtime.refresh_project(project, 1)
        _wait(
            qt_application,
            lambda: ":double:" in _waveform_summary(adapter)[0]
            and "single" not in _waveform_summary(adapter)[0],
        )
        detached_summary, _ = _waveform_summary(adapter)
        assert ":double:" in detached_summary
        assert "single" not in detached_summary
        assert calls["count"] == decode_calls
    finally:
        runtime.close()


def _missing_audio_project():
    from movix.core import (
        AudioStream,
        FrameRate,
        Time,
        TimeRange,
        TrackKind,
    )
    from tests.core.support import make_empty_project

    project = make_empty_project(
        name="Waveform leaf",
        project_id="waveform-leaf",
        edit_rate=FrameRate(25, 1),
    )
    target = _target(MEDIA_ROOT / "does-not-exist.mp4")
    project.add_asset(
        asset_id="asset-wave",
        name="Missing",
        semantic_media_target=target,
        streams=(
            AudioStream(
                id="audio-stream-1",
                duration=Time.seconds(3),
                sample_rate=48_000,
            ),
        ),
    )
    editor = project.edit_timeline(project.timeline.id)
    audio = editor.add_track(track_id="track-a1", name="A1", kind=TrackKind.MEDIA)
    insert_media_clip(editor, editor.project,
        clip_id="clip-audio",
        track_id=audio.id,
        asset_id="asset-wave",
        stream_id="audio-stream-1",
        at=Time.zero(),
        source_range=TimeRange(Time.zero(), Time.seconds(3)),
    )
    return project


def test_unavailable_media_never_reports_ready_waveform(
    qt_application: object,
) -> None:
    # A missing media file must stay an honest pending/failed placeholder rather
    # than a flat "silent" line.
    project = _missing_audio_project()
    render_owner, adapter = _rendered_timeline(project)
    runtime = _runtime(project, render_owner, adapter)
    try:
        _wait(
            qt_application,
            lambda: runtime.accepted_evidence is not None,
        )
        runtime.on_viewport_changed()
        for _ in range(50):
            qt_application.processEvents()
            time.sleep(0.01)
        assert all(
            sample.state != "ready"
            for visual in runtime.waveform_visuals
            for sample in visual.samples
        )
        assert runtime.waveform_artifact_count == 0
    finally:
        runtime.close()


def test_selection_change_keeps_waveform_models(
    qt_application: object,
) -> None:

    project = _audio_only_project()
    render_owner, adapter = _rendered_timeline(project)
    runtime = _runtime(project, render_owner, adapter)
    try:
        _wait(
            qt_application,
            lambda: runtime.accepted_evidence is not None,
        )
        runtime.on_viewport_changed()
        _wait(
            qt_application,
            lambda: any(
                sample.state == "ready"
                for visual in runtime.waveform_visuals
                for sample in visual.samples
            ),
        )
        models = dict(adapter._waveform_models)
        assert models
        envelope = render_owner.publish_selection(
            tab_id="tab-wave",
            session_id="session-wave",
            runtime_id="runtime-wave",
            runtime_generation=1,
            tab_revision=0,
            session_revision=0,
            project_revision=0,
            runtime_revision=1,
            selection_correlation="selection-wave-select",
            selected_clip_ids=("clip-audio",),
            primary_clip_id="clip-audio",
            expected_renderer_epoch=render_owner.renderer_epoch,
            expected_render_generation=render_owner.render_generation,
        )
        assert envelope is not None
        adapter._set_render_envelope(envelope)
        qt_application.processEvents()
        # Selection must not recreate the per-card waveform sample model.
        assert adapter._waveform_models == models
    finally:
        runtime.close()


def _synthetic_visuals(projection, *, minimum, maximum, states=None):
    from movix.ui.viewmodel._timeline_render_projection import (
        _TimelineWaveformSample,
        _TimelineWaveformVisual,
    )

    resolved = states or {}
    visuals = []
    for card_key, plan in sorted(projection._waveform_plans.items()):
        samples = []
        for lane in plan.lanes:
            for index, cell in enumerate(lane.cells):
                state = resolved.get(index, "ready")
                if state == "ready":
                    low, high = minimum, maximum
                else:
                    low = high = 0.0
                samples.append(
                    _TimelineWaveformSample(
                        state=state,
                        local_x=cell.local_x,
                        local_width=cell.local_width,
                        minimum=low,
                        maximum=high,
                        sample_key=cell.sample_key,
                        lane_index=lane.lane_index,
                        lane_count=plan.lane_count,
                    )
                )
        visuals.append(
            _TimelineWaveformVisual(
                card_visual_key=card_key,
                samples=tuple(samples),
                layout=plan.layout,
                mode=plan.mode,
                lane_count=plan.lane_count,
            )
        )
    return tuple(visuals)


def _publish_synthetic_waveform(render_owner, adapter, visuals):
    published = render_owner.publish_waveform(
        visuals,
        expected_renderer_epoch=render_owner.renderer_epoch,
        expected_render_generation=render_owner.render_generation,
    )
    assert published is not None, "synthetic waveform publication failed"
    assert adapter._set_render_envelope(published)
    return published


def _card_and_plan(envelope, projection):
    card_key = sorted(projection._waveform_plans)[0]
    card = next(
        value
        for value in envelope.snapshot.cards
        if value.visual_key == card_key
    )
    return card, projection._waveform_plans[card_key]


def _sample_cell_pixel(
    qt_application,
    adapter,
    envelope,
    card,
    cell,
    y_offset,
):
    left, top, _width, _height = adapter._card_window_geometry(card, envelope)
    scale = envelope.viewport_visual.scale_x
    x = int(left + (cell.local_x + cell.local_width / 2) * scale)
    y = int(top + y_offset)
    image = None
    for _ in range(80):
        qt_application.processEvents()
        image = adapter._quick_view.grabWindow()
        if image.width() > x >= 0 and image.height() > y >= 0:
            break
        time.sleep(0.005)
    assert image is not None
    return image.pixelColor(x, y)


def _wait_for_pixel(
    qt_application,
    adapter,
    envelope,
    card,
    cell,
    y_offset,
    predicate,
    *,
    description,
):
    candidate = None
    for _ in range(80):
        candidate = _sample_cell_pixel(
            qt_application,
            adapter,
            envelope,
            card,
            cell,
            y_offset,
        )
        if predicate(candidate):
            return candidate
        time.sleep(0.005)
    raise AssertionError(
        f"{description} not observed; last pixel "
        f"{candidate.name() if candidate is not None else None}"
    )


def _waveform_like(pixel) -> bool:
    return pixel.green() > 170 and pixel.green() > pixel.red() + 40


def _waveform_line_like(pixel) -> bool:
    # The single-sided silence/baseline is drawn at a lower opacity over the
    # Card background, so it is lighter than the background but not as bright
    # as a full peak fill.
    return (
        pixel.green() > 140
        and pixel.blue() > 140
        and pixel.green() > pixel.red()
    )


def test_linked_negative_transient_and_silence_baseline_stay_visible(
    qt_application: object,
) -> None:
    project = _linked_project()
    render_owner, adapter = _rendered_timeline(project)
    projection = render_owner.projection
    assert projection is not None
    envelope = render_owner.envelope
    assert envelope is not None
    card, plan = _card_and_plan(envelope, projection)
    assert plan.linked is True
    assert plan.cells
    height = float(card.geometry.height)
    region = height - round(height * 0.65)
    baseline_offset = round(height * 0.65) + region - 2.0

    # A negative-only transient must still draw above the linked baseline.
    transient = _publish_synthetic_waveform(
        render_owner,
        adapter,
        _synthetic_visuals(projection, minimum=-0.8, maximum=0.0),
    )
    card, plan = _card_and_plan(transient, projection)
    cell = plan.cells[len(plan.cells) // 2]
    fill = _wait_for_pixel(
        qt_application,
        adapter,
        transient,
        card,
        cell,
        baseline_offset - 4.0,
        _waveform_like,
        description="linked negative transient fill",
    )
    assert fill.green() > 170 and fill.green() > fill.red() + 40

    # A genuine silence peak must still draw a visible line inside the card,
    # not on the clipped/border-covered bottom edge.
    silence = _publish_synthetic_waveform(
        render_owner,
        adapter,
        _synthetic_visuals(projection, minimum=0.0, maximum=0.0),
    )
    card, plan = _card_and_plan(silence, projection)
    cell = plan.cells[len(plan.cells) // 2]
    line = _wait_for_pixel(
        qt_application,
        adapter,
        silence,
        card,
        cell,
        baseline_offset,
        _waveform_line_like,
        description="linked silence baseline",
    )
    assert line.green() > 140 and line.green() > line.red()


def test_independent_audio_asymmetric_envelope_contrasts_with_background(
    qt_application: object,
) -> None:
    project = _audio_only_project()
    render_owner, adapter = _rendered_timeline(project)
    projection = render_owner.projection
    assert projection is not None
    envelope = render_owner.envelope
    assert envelope is not None
    card, plan = _card_and_plan(envelope, projection)
    assert plan.linked is False
    assert plan.cells
    height = float(card.geometry.height)
    baseline = height / 2.0

    published = _publish_synthetic_waveform(
        render_owner,
        adapter,
        _synthetic_visuals(projection, minimum=-0.3, maximum=0.6),
    )
    card, plan = _card_and_plan(published, projection)
    cell = plan.cells[len(plan.cells) // 2]
    upward = _wait_for_pixel(
        qt_application,
        adapter,
        published,
        card,
        cell,
        baseline - 0.2 * height,
        _waveform_like,
        description="two-sided upward fill",
    )
    downward = _wait_for_pixel(
        qt_application,
        adapter,
        published,
        card,
        cell,
        baseline + 0.1 * height,
        _waveform_like,
        description="two-sided downward fill",
    )
    background = _sample_cell_pixel(
        qt_application,
        adapter,
        published,
        card,
        cell,
        baseline - 0.4 * height,
    )
    assert upward.green() - upward.red() > 60
    assert downward.green() - downward.red() > 60
    # The waveform must clearly contrast with its own audio card background.
    assert (
        upward.red() + upward.green() + upward.blue()
        > background.red() + background.green() + background.blue() + 150
    )
    # Real min/max are preserved rather than mirrored: the positive extent
    # (0.6) reaches far above the midline, while the negative extent (0.3) does
    # not. The sample stays clear of the Clip volume line, which draws the
    # Element level (unity sits at 0.26 of the lane above the midline).
    above_deep = _wait_for_pixel(
        qt_application,
        adapter,
        published,
        card,
        cell,
        baseline - 0.18 * height,
        _waveform_like,
        description="two-sided positive extent",
    )
    below_deep = _sample_cell_pixel(
        qt_application,
        adapter,
        published,
        card,
        cell,
        baseline + 0.25 * height,
    )
    assert _waveform_like(above_deep)
    assert not _waveform_like(below_deep)


def test_pending_and_failed_cells_are_visible_but_not_silence(
    qt_application: object,
) -> None:
    project = _audio_only_project()
    render_owner, adapter = _rendered_timeline(project)
    projection = render_owner.projection
    assert projection is not None
    envelope = render_owner.envelope
    assert envelope is not None
    card, plan = _card_and_plan(envelope, projection)
    assert len(plan.cells) >= 4
    height = float(card.geometry.height)
    baseline = height / 2.0
    middle = len(plan.cells) // 2

    published = _publish_synthetic_waveform(
        render_owner,
        adapter,
        _synthetic_visuals(
            projection,
            minimum=0.0,
            maximum=0.0,
            states={middle: "pending", middle + 1: "failed"},
        ),
    )
    card, plan = _card_and_plan(published, projection)
    pending_cell = plan.cells[middle]
    failed_cell = plan.cells[middle + 1]
    silence_cell = plan.cells[middle + 2]
    pending = _sample_cell_pixel(
        qt_application,
        adapter,
        published,
        card,
        pending_cell,
        baseline - 1.0,
    )
    failed = _sample_cell_pixel(
        qt_application,
        adapter,
        published,
        card,
        failed_cell,
        baseline - 1.0,
    )
    background = _sample_cell_pixel(
        qt_application,
        adapter,
        published,
        card,
        silence_cell,
        baseline - 1.0,
    )
    silence = _wait_for_pixel(
        qt_application,
        adapter,
        published,
        card,
        silence_cell,
        baseline,
        _waveform_like,
        description="ready silence line",
    )
    # Pending is a visible neutral marker, not the flat ready silence line.
    assert pending.red() + pending.green() + pending.blue() > (
        background.red() + background.green() + background.blue() + 60
    )
    # Failed is clearly the error colour, not silence and not pending.
    assert failed.red() > failed.green() + 40
    assert failed.red() > pending.red() + 30
    # Ready silence stays the waveform colour.
    assert silence.green() - silence.red() > 60


def test_waveform_coexists_with_filmstrip_and_selection_border(
    qt_application: object,
) -> None:
    from PySide6.QtGui import QColor, QImage

    from movix.ui.viewmodel._timeline_render_projection import (
        _TimelineFilmstripSample,
        _TimelineFilmstripVisual,
    )

    project = _linked_project()
    render_owner, adapter = _rendered_timeline(project)
    projection = render_owner.projection
    assert projection is not None
    envelope = render_owner.envelope
    assert envelope is not None

    red = QImage(80, 64, QImage.Format.Format_RGB888)
    red.fill(QColor(255, 0, 0))
    token = "wf-filmstrip-red"
    adapter._set_filmstrip_images({token: red})
    filmstrip_visuals = tuple(
        _TimelineFilmstripVisual(
            card_visual_key=card_key,
            samples=tuple(
                _TimelineFilmstripSample(
                    token=token,
                    state="ready",
                    local_x=cell.local_x,
                    local_width=cell.local_width,
                    sample_key=cell.sample_key,
                )
                for cell in plan.cells
            ),
        )
        for card_key, plan in sorted(projection._filmstrip_plans.items())
    )
    filmstrip = render_owner.publish_filmstrip(
        filmstrip_visuals,
        expected_renderer_epoch=render_owner.renderer_epoch,
        expected_render_generation=render_owner.render_generation,
    )
    assert filmstrip is not None
    assert adapter._set_render_envelope(filmstrip)

    published = render_owner.publish_waveform(
        _synthetic_visuals(projection, minimum=-0.6, maximum=0.0),
        expected_renderer_epoch=filmstrip.renderer_epoch,
        expected_render_generation=filmstrip.render_generation,
    )
    assert published is not None
    assert adapter._set_render_envelope(published)

    selected = render_owner.publish_selection(
        tab_id="tab-wave",
        session_id="session-wave",
        runtime_id="runtime-wave",
        runtime_generation=1,
        tab_revision=0,
        session_revision=0,
        project_revision=0,
        runtime_revision=1,
        selection_correlation="selection-wave-border",
        selected_clip_ids=("clip-linked-v",),
        primary_clip_id="clip-linked-v",
        expected_renderer_epoch=published.renderer_epoch,
        expected_render_generation=published.render_generation,
    )
    assert selected is not None
    assert adapter._set_render_envelope(selected)

    card, plan = _card_and_plan(selected, projection)
    assert plan.cells
    cell = plan.cells[len(plan.cells) // 2]
    height = float(card.geometry.height)
    left, top, _width, _height = adapter._card_window_geometry(card, selected)
    scale = selected.viewport_visual.scale_x
    x = int(left + (cell.local_x + cell.local_width / 2) * scale)

    filmstrip_pixel = None
    waveform_pixel = None
    border_pixel = None
    for _ in range(80):
        qt_application.processEvents()
        image = adapter._quick_view.grabWindow()
        filmstrip_pixel = image.pixelColor(x, int(top + 0.2 * height))
        waveform_pixel = image.pixelColor(x, int(top + height - 4))
        border_pixel = image.pixelColor(x, int(top + 1))
        if (
            filmstrip_pixel.red() > 180
            and filmstrip_pixel.green() < 90
            and border_pixel.red() > 150
            and border_pixel.blue() > 150
        ):
            break
        time.sleep(0.005)
    assert filmstrip_pixel is not None
    # Filmstrip pixels stay visible above the waveform region.
    assert filmstrip_pixel.red() > 180
    assert filmstrip_pixel.green() < 90
    assert filmstrip_pixel.blue() < 90
    # The waveform is drawn over real frames in the linked bottom quarter: the
    # red frame pixel picks up the waveform's green/blue instead of staying a
    # pure red filmstrip pixel.
    assert waveform_pixel.green() > 100
    assert waveform_pixel.blue() > 100
    # The selection border overlay still wins over both layers.
    assert border_pixel.red() > 150
    assert border_pixel.blue() > 150


def test_linked_card_waveform_geometry_pixel_prominence_and_overlays(
    qt_application: object,
) -> None:
    """Linked waveform uses the fixed lower band with >=20px peak height."""

    from PySide6.QtCore import QObject
    from PySide6.QtQuick import QQuickItem

    project = _linked_project()
    render_owner, adapter = _rendered_timeline(project)
    try:
        projection = render_owner.projection
        assert projection is not None
        envelope = render_owner.envelope
        assert envelope is not None
        card, plan = _card_and_plan(envelope, projection)
        assert plan.linked is True
        assert plan.cells

        height = float(card.geometry.height)
        assert height == 64.0

        # Publish full amplitude waveform (+1.0 / -1.0)
        full_wave = _publish_synthetic_waveform(
            render_owner,
            adapter,
            _synthetic_visuals(projection, minimum=-1.0, maximum=1.0),
        )
        assert full_wave is not None

        for _ in range(30):
            qt_application.processEvents()
            adapter._quick_view.grabWindow()

        root = adapter._quick_view.rootObject()
        assert root is not None
        layer = root.findChild(QQuickItem, "timelineLayer")
        assert layer is not None
        card_item = next(
            (c for c in layer.childItems() if c.objectName() == "timelineCard-" + card.visual_key),
            None,
        )
        assert card_item is not None

        def _find_item_by_name(parent_item, name):
            if parent_item.objectName() == name:
                return parent_item
            for child in parent_item.childItems():
                found = _find_item_by_name(child, name)
                if found is not None:
                    return found
            return None

        waveform_layer = _find_item_by_name(card_item, "timelineWaveformLayer")
        assert waveform_layer is not None

        # Verify QML properties on 64px card
        two_sided = bool(waveform_layer.property("twoSided"))
        assert two_sided is False
        wave_height = float(waveform_layer.property("waveRegionHeight"))
        baseline_y = float(waveform_layer.property("baselineY"))
        wave_region_y = float(waveform_layer.property("waveRegionY"))

        # Peak usable height must be >= 20 logical px
        assert wave_height >= 20.0
        # The fixed audio band is the lower ~35% of the 64px card (22px).
        assert wave_height == pytest.approx(22.0, abs=1.0)
        # Baseline and peak top must stay inside card [0, 64]
        assert 0.0 < baseline_y < height
        # The band starts below the filmstrip region (65% => 42px).
        assert wave_region_y == pytest.approx(42.0, abs=1.0)
        assert baseline_y - wave_height >= 0.0
        # Baseline sits inside the 1-2px border overlay
        assert baseline_y == pytest.approx(62.0, abs=1.0)

        card, plan = _card_and_plan(full_wave, projection)
        cell = plan.cells[len(plan.cells) // 2]

        # Pixel evidence: a near-top pixel of the peak must be filled. The
        # geometry assertion above already proves the full >=20px peak height;
        # the exact top boundary row is antialiased against the filmstrip.
        pixel_20px_above = _wait_for_pixel(
            qt_application,
            adapter,
            full_wave,
            card,
            cell,
            wave_region_y + 2.0,
            _waveform_like,
            description="waveform pixel near the peak top",
        )
        assert pixel_20px_above.green() > 140

        # Silence line evidence: at baseline_y, a genuine zero peak draws silence line
        silence = _publish_synthetic_waveform(
            render_owner,
            adapter,
            _synthetic_visuals(projection, minimum=0.0, maximum=0.0),
        )
        line = _wait_for_pixel(
            qt_application,
            adapter,
            silence,
            card,
            cell,
            baseline_y,
            _waveform_line_like,
            description="linked silence line",
        )
        assert line.green() > 140

        # Independent Audio card continues full-card two-sided
        audio_project = _audio_only_project()
        audio_owner, audio_adapter = _rendered_timeline(audio_project)
        try:
            audio_proj = audio_owner.projection
            assert audio_proj is not None
            _publish_synthetic_waveform(
                audio_owner,
                audio_adapter,
                _synthetic_visuals(audio_proj, minimum=-0.8, maximum=0.8),
            )
            for _ in range(30):
                qt_application.processEvents()
                audio_adapter._quick_view.grabWindow()
            audio_root = audio_adapter._quick_view.rootObject()
            audio_layer_item = audio_root.findChild(QQuickItem, "timelineLayer")
            assert audio_layer_item is not None
            audio_card, _ = _card_and_plan(audio_owner.envelope, audio_proj)
            audio_card_item = next(
                (
                    c
                    for c in audio_layer_item.childItems()
                    if c.objectName() == "timelineCard-" + audio_card.visual_key
                ),
                None,
            )
            assert audio_card_item is not None
            audio_layer = _find_item_by_name(audio_card_item, "timelineWaveformLayer")
            assert audio_layer is not None
            assert bool(audio_layer.property("twoSided")) is True
            # An audio-only secondary Media Track is 56px tall; the two-sided
            # envelope uses the whole card with its baseline at the midline.
            assert float(audio_layer.property("waveRegionHeight")) == 56.0
            assert float(audio_layer.property("baselineY")) == 28.0
        finally:
            audio_adapter._close_renderer()
    finally:
        adapter._close_renderer()


def test_chunk_availability_only_recomputes_cells_that_cover_it(
    qt_application: object, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A peak chunk changes exactly the cells whose window contains it.

    Aggregation is keyed by the exact source window and the availability of
    every chunk that covers it, so dropping one accepted chunk must invalidate
    only its own cells; every other cell keeps its accepted aggregate object and
    is neither re-walked nor re-published. That is what keeps a playing or
    scrubbing playhead from re-aggregating the whole visible waveform for one
    delivered chunk.
    """

    project = _audio_only_project()
    render_owner, adapter = _rendered_timeline(project)
    runtime = _runtime(project, render_owner, adapter)
    try:
        _wait(
            qt_application,
            lambda: runtime.accepted_evidence is not None,
            description="accepted media evidence",
        )
        runtime.on_viewport_changed()
        _wait(
            qt_application,
            lambda: bool(runtime.waveform_visuals)
            and all(
                sample.state == "ready"
                for visual in runtime.waveform_visuals
                for sample in visual.samples
            ),
            description="ready waveform cells",
        )
        ready = {
            key: entry
            for key, entry in runtime._waveform_cell_results.items()
            if entry[1][0] == "ready"
        }
        assert len(ready) > 8
        token, artifact = next(iter(runtime._waveform_artifacts.items()))
        covering = {
            key
            for key, entry in ready.items()
            if token in entry[2]
        }
        unaffected = set(ready) - covering
        assert covering
        assert unaffected

        recomputed: list[str] = []
        reduction = runtime._waveform_cell_envelope

        def record(lane, cell, *args, **kwargs):
            recomputed.append(cell.sample_key)
            return reduction(lane, cell, *args, **kwargs)

        monkeypatch.setattr(runtime, "_waveform_cell_envelope", record)
        runtime._waveform_artifacts.pop(token)
        runtime._bump_waveform_chunk_epoch(token)
        visuals, _unresolved = runtime._reconcile_waveform()
        assert 0 < len(recomputed) <= len(covering)
        assert all(
            runtime._waveform_cell_results[key][1][0] != "ready"
            for key in covering
        )
        assert any(
            sample.state != "ready"
            for visual in visuals
            for sample in visual.samples
        )
        # Every unaffected cell kept its exact accepted aggregate object.
        for key in unaffected:
            assert runtime._waveform_cell_results[key][0] is (
                ready[key][0]
            )
            assert runtime._waveform_cell_results[key][1] == ready[key][1]

        # Re-accepting the same chunk restores exactly the previous aggregate.
        recomputed.clear()
        runtime._waveform_artifacts[token] = artifact
        runtime._bump_waveform_chunk_epoch(token)
        runtime._reconcile_waveform()
        assert len(recomputed) <= len(covering)
        for key, entry in runtime._waveform_cell_results.items():
            assert key in ready
            assert entry[1] == ready[key][1]
    finally:
        runtime.close()


def test_unchanged_waveform_visuals_are_not_republished_to_the_leaf(
    qt_application: object, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Re-planning an unchanged waveform must not re-apply an envelope.

    The derived-resource pass runs on a coalesced viewport timer and after every
    accepted chunk. When neither the plans nor the accepted peaks changed, the
    leaf already holds the envelope, so re-applying it would re-run the whole
    Quick projection for an identical picture.
    """

    project = _audio_only_project()
    render_owner, adapter = _rendered_timeline(project)
    runtime = _runtime(project, render_owner, adapter)
    applied: list[object] = []
    original_set = adapter._set_render_envelope

    def counted(envelope):
        applied.append(envelope)
        return original_set(envelope)

    try:
        _wait(
            qt_application,
            lambda: runtime.accepted_evidence is not None,
            description="accepted media evidence",
        )
        runtime.on_viewport_changed()
        _wait(
            qt_application,
            lambda: bool(runtime.waveform_visuals)
            and all(
                sample.state == "ready"
                for visual in runtime.waveform_visuals
                for sample in visual.samples
            ),
            description="ready waveform cells",
        )
        monkeypatch.setattr(adapter, "_set_render_envelope", counted)
        before = adapter._accepted_render_envelope
        runtime._plan_waveform()
        assert adapter._accepted_render_envelope is before
        assert applied == []
        # A real change still reaches the leaf exactly once.
        runtime._cancel_waveform(stale=False, keep_data=False)
        runtime._plan_waveform()
        assert applied
        assert adapter._accepted_render_envelope is not before
    finally:
        runtime.close()
