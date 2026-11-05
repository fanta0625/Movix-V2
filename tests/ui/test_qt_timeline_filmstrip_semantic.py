"""Semantic Workspace tests for continuous, incremental Timeline filmstrip.

These tests drive the formal ``movix`` Workspace through the existing semantic
``WorkspaceDriver``/``TimelineDriver`` and observe the private filmstrip runtime
*while* a user operation is happening, never only after it settles.
"""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path

import pytest


pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None
    or importlib.util.find_spec("av") is None,
    reason="PySide6 and PyAV are required for the Timeline filmstrip leaf",
)


MEDIA_ROOT = Path(__file__).parents[1] / "fixtures" / "media"


def _import_video_asset(
    project,
    *,
    media_name: str,
    asset_id: str,
):
    from movix.core import (
        LocalSemanticMediaTarget,
        MediaPathFlavor,
        StreamKind,
        VideoStream,
    )
    from movix.media import (
        CadenceProbeMode,
        import_probed_asset,
        probe_local_media,
    )

    media_path = (MEDIA_ROOT / media_name).resolve()
    flavor = (
        MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX
    )
    target = LocalSemanticMediaTarget(
        flavor,
        str(media_path).replace("\\", "/"),
    )
    probe = probe_local_media(
        media_path,
        cadence_probe_mode=CadenceProbeMode.FULL_SCAN,
    )
    confirmed = tuple(
        f"video-stream-{stream.container_stream_index}"
        for stream in probe.streams
        if stream.kind is StreamKind.VIDEO
    )
    asset = import_probed_asset(
        project,
        probe,
        asset_id=asset_id,
        name=asset_id,
        semantic_media_target=target,
        confirmed_stream_ids=confirmed,
    )
    return next(
        value
        for value in asset.streams
        if isinstance(value, VideoStream) and value.binding is not None
    )


def _filmstrip_workspace_project(
    tmp_path: Path,
    *,
    short_asset: bool = False,
    secondary_clip: bool = False,
    extra_video_tracks: int = 0,
) -> Path:
    from movix.core import (
        FrameRate,
        Time,
        TimeRange,
        TrackKind,
    )
    from tests.core.support import make_empty_project
    from tests.ui.support.composite import video_clip

    project = make_empty_project(
        name="Filmstrip workspace",
        project_id="filmstrip-workspace",
        edit_rate=FrameRate(25, 1),
    )
    stream = _import_video_asset(
        project,
        media_name="av_sync_preview.mp4",
        asset_id="asset-scroll",
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(track_id="v1", name="V1", kind=TrackKind.MEDIA)
    editor.insert_clip(
        "v1",
        video_clip(
            "clip-scroll",
            "asset-scroll",
            stream.id,
            duration=Time.seconds(20),
            timeline_start=Time.seconds(2),
        ),
    )
    if secondary_clip:
        editor.add_track(
            track_id="v2", name="V2", kind=TrackKind.MEDIA
        )
        editor.insert_clip(
            "v2",
            video_clip(
                "clip-secondary",
                "asset-scroll",
                stream.id,
                duration=Time.seconds(2),
                timeline_start=Time.seconds(2),
            ),
        )
    for index in range(extra_video_tracks):
        editor.add_track(
            track_id=f"pad-{index}",
            name=f"PAD{index}",
            kind=TrackKind.MEDIA,
        )
    if short_asset:
        _import_video_asset(
            project,
            media_name="video_only.mp4",
            asset_id="asset-short",
        )
    path = tmp_path / "filmstrip-workspace.movix"
    project.save_json(path)
    return path


def test_visible_previews_render_while_exact_decode_is_blocked_then_replace(
    qt_application, tmp_path, monkeypatch,
) -> None:
    from threading import Event

    from movix.core import create_project_semantic_snapshot
    import movix.media.timeline_filmstrip as implementation

    release = Event()
    entered = Event()
    original = implementation.VideoSampleDecoder

    class GatedDecoder(original):
        def decode_at(self, source_time):
            from movix.media._frame_sampling import SampleDecodeCancelled

            entered.set()
            while not release.wait(0.01):
                if self.cancel_event.is_set():
                    raise SampleDecodeCancelled()
            return super().decode_at(source_time)

    monkeypatch.setattr(implementation, "VideoSampleDecoder", GatedDecoder)
    window, driver, timeline = _open_workspace(
        qt_application, _filmstrip_workspace_project(tmp_path)
    )
    try:
        resource = _runtime_for(window)

        def previews_filled():
            samples = [sample for visual in resource.filmstrip_visuals
                       for sample in visual.samples]
            return len(samples) >= 2 and all(
                sample.state == "preview" for sample in samples
            )

        driver.wait_for(
            previews_filled, description="visible keyframe previews",
            observe=resource.filmstrip_snapshot, timeout_ms=10_000,
        )
        assert entered.is_set()
        driver.wait_for(
            lambda: len(timeline.filmstrip_image_states()) >= 2 and all(
                visible and status == 1 and source.endswith("-preview")
                for source, status, visible in timeline.filmstrip_image_states()
            ),
            description="QML preview images loaded",
            observe=timeline.filmstrip_image_states,
        )
        serials = _sample_delegate_serials(timeline)
        snapshot = create_project_semantic_snapshot(
            _session(window).observe().project
        )
        release.set()
        driver.wait_for(
            lambda: all(state == "ready"
                        for _token, state in resource.filmstrip_snapshot())
                    and not resource._filmstrip_subscriptions,
            description="accurate refinement completed", timeout_ms=15_000,
        )
        driver.wait_for(
            lambda: all(status == 1 and not source.endswith("-preview")
                        for source, status, _visible
                        in timeline.filmstrip_image_states()),
            description="QML image URLs replaced with accurate samples",
        )
        assert _sample_delegate_serials(timeline) == serials
        assert create_project_semantic_snapshot(
            _session(window).observe().project
        ) == snapshot
    finally:
        release.set()
        window.close()
        qt_application.processEvents()


def _runtime_for(window: object) -> object:
    runtime = window._current_runtime()
    assert runtime is not None
    resource = runtime.timeline_resource_runtime
    assert resource is not None
    return resource


def _wait_for_filmstrip(
    driver: object,
    window: object,
    *,
    minimum: int = 2,
) -> object:
    resource = _runtime_for(window)
    driver.wait_for(
        lambda: resource.accepted_evidence is not None,
        description="accepted Timeline media observation",
    )
    driver.wait_for(
        lambda: len(resource.filmstrip_snapshot()) >= minimum,
        description="resident filmstrip samples",
        timeout_ms=30_000,
    )
    driver.wait_for(
        lambda: len(_ready_tokens(resource)) >= minimum,
        description="ready samples in the current filmstrip plan",
        timeout_ms=30_000,
    )
    timeline = driver.timeline()
    driver.wait_for(
        lambda: bool(_sample_delegate_serials(timeline)),
        description="rendered filmstrip sample delegates",
    )
    return resource


def _ready_tokens(resource: object) -> set[str]:
    return {
        sample.token
        for visual in resource.filmstrip_visuals
        for sample in visual.samples
        if sample.state == "ready"
    }


def _qml_map(value: object) -> dict[str, int]:
    if hasattr(value, "toVariant"):
        value = value.toVariant()
    return dict(value)


def _sample_delegate_serials(timeline: object) -> dict[str, int]:
    root = timeline.root._quick_view.rootObject()
    assert root is not None
    return _qml_map(root.property("renderedSampleDelegateSerials"))


def _planned_sample_keys(timeline: object, card_key: str) -> set[str]:
    model = timeline.root._filmstrip_models.get(card_key)
    if model is None:
        return set()
    return {model.sampleKey(row) for row in range(model.count())}


def _dispose(window: object, application: object) -> None:
    window.hide()
    window.deleteLater()
    application.processEvents()


def _open_workspace(qt_application: object, project_path: Path):
    from fractions import Fraction
    from movix.ui.qt import WorkspaceWindow
    from tests.ui.support import WorkspaceDriver

    window = WorkspaceWindow()
    # Six zoom steps must still leave the fixture's start visible. Library
    # width is deliberately independent of this filmstrip continuity test.
    window.resize(1920, 1080)
    assert window.open_project(project_path) is not None
    window.show()
    qt_application.processEvents()
    driver = WorkspaceDriver(window, application=qt_application)
    timeline = driver.timeline()
    driver.wait_for(
        lambda: timeline.visible_track_count() >= 1,
        description="rendered tracks to appear",
    )
    if timeline.root._input_envelope().viewport.horizontal_scale != Fraction(1, 1):
        timeline.root._propose_horizontal_scale(Fraction(1, 1))
        driver.wait_for(
            lambda: timeline.root._input_envelope().viewport.horizontal_scale == Fraction(1, 1),
            description="1x horizontal scale",
            timeout_ms=5_000,
        )
    return window, driver, timeline


def _session(window: object):
    state = window.workspace.observe()
    tab = next(tab for tab in state.tabs if tab.is_current)
    return window.workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )


def _zoom_until_scrollable(timeline: object, *, steps: int = 6) -> None:
    for _ in range(steps):
        timeline.click_zoom_in()


def _settle_viewport(
    driver: object,
    timeline: object,
    *,
    stable_reads: int = 8,
) -> None:
    """Pump events until the accepted zoom stops changing.

    Zoom changes the filmstrip sample grid, so a baseline of sample delegate
    identities is only meaningful once the viewport has settled. The adapter
    coalesces viewport proposals on a zero-delay timer, so the settle must
    span real wall time, not just a few ``processEvents`` calls.
    """

    import time as _time

    previous = None
    stable = 0
    for _ in range(600):
        driver.process_events()
        _time.sleep(0.02)
        driver.process_events()
        current = timeline.viewport_scale()
        if current == previous:
            stable += 1
            if stable >= stable_reads:
                return
        else:
            stable = 0
            previous = current
    raise AssertionError("Timeline viewport did not settle")


def _prepare_scrollable_filmstrip(
    driver: object, window: object, timeline: object
):
    """Wait for filmstrip readiness, then zoom in and wait again.

    Zooming before the first observation can queue viewport proposals that land
    later, so the zoom is applied only after the first accepted filmstrip.
    """

    resource = _wait_for_filmstrip(driver, window, minimum=2)
    _zoom_until_scrollable(timeline)
    _settle_viewport(driver, timeline)
    resource = _wait_for_filmstrip(driver, window, minimum=2)
    _settle_viewport(driver, timeline)
    return resource


class _SampleContinuity:
    """Track sample keys planned in *every* observed model state.

    A cell that scrolls out of the window and later returns is honestly
    re-created; only a key that stayed planned throughout the operation must
    keep its delegate.
    """

    def __init__(
        self,
        timeline: object,
        card_key: str,
        baseline: dict[str, int],
        *,
        resource: object | None = None,
    ) -> None:
        self._card_key = card_key
        self._baseline = dict(baseline)
        self._resource = resource
        model = timeline.root._filmstrip_models[card_key]
        self._model = model
        self._snapshots: list[set[str]] = [self._keys()]
        self._token_snapshots: list[set[str]] = [
            set(resource._filmstrip_requests) if resource is not None else set()
        ]
        model.contentChanged.connect(self._record)

    def _keys(self) -> set[str]:
        model = self._model
        return {model.sampleKey(row) for row in range(model.count())}

    def _record(self) -> None:
        self._snapshots.append(self._keys())
        if self._resource is not None:
            self._token_snapshots.append(
                set(self._resource._filmstrip_requests)
            )

    def _intersection(self, snapshots: list[set[str]]) -> set[str]:
        if not snapshots:
            return set()
        continuous = set(snapshots[0])
        for snapshot in snapshots[1:]:
            continuous &= snapshot
        return continuous

    def _continuous(self) -> set[str]:
        return self._intersection(self._snapshots)

    def continuous_tokens(self) -> set[str]:
        """Media tokens that stayed in the accepted request set throughout."""

        return self._intersection(self._token_snapshots)

    def assert_stable(self, timeline: object) -> str:
        continuous = self._continuous()
        serials = _sample_delegate_serials(timeline)
        for key in continuous:
            if key in self._baseline:
                assert serials.get(key) == self._baseline[key], (
                    f"sample delegate for {key!r} was recreated"
                )
        return (
            f"{self._card_key}:observed={len(self._snapshots)}"
            f":continuous={len(continuous)}"
        )


def _visible_filmstrip_image_count(timeline: object) -> int:
    """Count instantiated, visible QML filmstrip images."""

    root = timeline.qml_root
    count = 0
    stack = list(root.childItems())
    while stack:
        item = stack.pop()
        if item.objectName() == "timelineFilmstripImage" and item.isVisible():
            count += 1
        stack.extend(item.childItems())
    return count

def test_formal_workspace_scroll_keeps_samples_and_delegates(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """``TE-REQ-121``/``TE-REQ-122``: scrolling never blanks loaded samples."""

    window, driver, timeline = _open_workspace(
        qt_application,
        _filmstrip_workspace_project(tmp_path),
    )
    try:
        # Zoom in so the Timeline really overflows the viewport and the
        # horizontal scrollbar is a live user control.
        resource = _prepare_scrollable_filmstrip(driver, window, timeline)
        driver.wait_for(
            lambda: _visible_filmstrip_image_count(timeline) > 0,
            description="visible QML filmstrip image",
            timeout_ms=5_000,
        )

        root = timeline.root._quick_view.rootObject()
        assert root is not None
        before_cards = _qml_map(
            root.property("renderedCardDelegateSerials")
        )
        assert before_cards

        baseline_serials = _sample_delegate_serials(timeline)
        baseline_images = dict(resource._filmstrip_images)
        assert baseline_serials and baseline_images

        reports: list[str] = []
        ready_counts: list[int] = []
        tracker = _SampleContinuity(
            timeline,
            "clip-00000000",
            baseline_serials,
            resource=resource,
        )

        def observe() -> None:
            # Called while the scrollbar button is still held.
            ready_now = _ready_tokens(resource)
            assert ready_now, "scrolling blanked every loaded sample"
            ready_counts.append(len(ready_now))
            reports.append(tracker.assert_stable(timeline))
            # Every continuously-desired ready token is served by the exact
            # same decoded image object - no re-request and no re-decode.
            for token in tracker.continuous_tokens() & set(baseline_images):
                assert resource._filmstrip_images.get(token) is (
                    baseline_images[token]
                )

        timeline.drag_horizontal_scrollbar(60.0, steps=6, observe=observe)
        assert ready_counts and reports
        assert min(ready_counts) >= 1

        # The card set is stable and existing card delegates were never reset.
        after_cards = _qml_map(
            root.property("renderedCardDelegateSerials")
        )
        assert after_cards["clip-00000000"] == before_cards["clip-00000000"]
    finally:
        _dispose(window, qt_application)


def test_formal_workspace_vertical_scroll_keeps_visible_cards(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """Multi-track vertical scrolling must not blank still-visible cards."""

    window, driver, timeline = _open_workspace(
        qt_application,
        _filmstrip_workspace_project(
            tmp_path,
            secondary_clip=True,
            extra_video_tracks=8,
        ),
    )
    try:
        resource = _wait_for_filmstrip(driver, window, minimum=2)
        _settle_viewport(driver, timeline)
        baseline = {
            card_key: _sample_delegate_serials(timeline)
            for card_key in ("clip-00000000", "clip-00000001")
        }
        before_images = dict(resource._filmstrip_images)
        ready_counts: list[int] = []
        retained_maps: list[dict[str, int]] = []

        def observe() -> None:
            ready_counts.append(len(_ready_tokens(resource)))
            retained_maps.append(_sample_delegate_serials(timeline))

        timeline.drag_vertical_scrollbar(120.0, steps=6, observe=observe)

        assert ready_counts
        assert max(ready_counts) >= 1
        desired = set(resource._filmstrip_requests)
        for token, image in before_images.items():
            if token in desired:
                assert resource._filmstrip_images[token] is image
        # No planned sample key ever lost its delegate while it stayed planned.
        for card_key, baseline_serials in baseline.items():
            current = _sample_delegate_serials(timeline)
            for key in _planned_sample_keys(timeline, card_key):
                if key in baseline_serials:
                    assert current.get(key) == baseline_serials[key]
    finally:
        _dispose(window, qt_application)


def test_formal_workspace_trim_and_selection_keep_images(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """``TE-REQ-080``/``TE-REQ-121``: an edit keeps still-valid pixels."""

    window, driver, timeline = _open_workspace(
        qt_application,
        _filmstrip_workspace_project(tmp_path),
    )
    try:
        resource = _prepare_scrollable_filmstrip(driver, window, timeline)
        retained_before = _ready_tokens(resource)
        assert retained_before
        images_before = dict(resource._filmstrip_images)
        serials_before = _sample_delegate_serials(timeline)
        tracker = _SampleContinuity(
            timeline,
            "clip-00000000",
            serials_before,
            resource=resource,
        )

        # Selection is a real user click and must never touch retained pixels.
        timeline.select_clip("clip-scroll")
        assert _ready_tokens(resource) & retained_before
        assert timeline.root._filmstrip_image_token_count >= 1

        held_reports: list[str] = []

        def observe() -> None:
            # Called while the trim handle is still held.
            held_reports.append(tracker.assert_stable(timeline))
            for token in tracker.continuous_tokens() & retained_before:
                assert resource._filmstrip_images[token] is images_before[token]

        timeline.trim_clip_end("clip-scroll", -120.0, observe=observe)
        driver.wait_for(
            lambda: timeline.root.has_active_drag is False,
            description="trim gesture to finish",
        )
        assert held_reports

        trimmed = _ready_tokens(resource)
        assert trimmed
        carried = (
            trimmed & retained_before & tracker.continuous_tokens()
        )
        assert carried, "trim blanked still-in-range samples"
        for token in carried:
            assert resource._filmstrip_images[token] is images_before[token]
        assert timeline.root._filmstrip_provider.token_count() >= len(carried)
    finally:
        _dispose(window, qt_application)


def _clip_id_for_asset(session: object, asset_id: str) -> str:
    for track in session.observe().project.timeline.tracks:
        for item in track.items:
            elements = getattr(item, "elements", None)
            if elements is not None and any(
                getattr(element, "asset_id", None) == asset_id
                for element in elements
            ):
                return item.id
            if getattr(item, "asset_id", None) == asset_id:
                return item.id
    raise AssertionError(f"no clip for asset {asset_id!r}")


def _asset_is_placed(session: object, asset_id: str) -> bool:
    try:
        _clip_id_for_asset(session, asset_id)
    except AssertionError:
        return False
    return True


def test_formal_workspace_front_drop_delete_and_undo_keep_identities(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """Front insert / delete / Undo must never rebind an existing Clip."""

    from movix.core import Time

    window, driver, timeline = _open_workspace(
        qt_application,
        _filmstrip_workspace_project(
            tmp_path,
            short_asset=True,
            extra_video_tracks=2,
        ),
    )
    try:
        resource = _wait_for_filmstrip(driver, window, minimum=2)
        _settle_viewport(driver, timeline)
        session = _session(window)
        before_keys = dict(
            timeline.root._render_owner.projection._visual_keys_by_clip_id
        )
        before_serials = _sample_delegate_serials(timeline)
        before_images = dict(resource._filmstrip_images)
        assert before_images
        tracker = _SampleContinuity(
            timeline, "clip-00000000", before_serials, resource=resource
        )

        # Real Media Panel drag of a short Asset into the free space ahead of
        # the existing Clip, so the new card is inserted before it.
        media = driver.media_panel()
        media.scroll_asset_grid_to_bottom()
        driver.process_events()
        target = timeline.lane_global_point(0, Time.seconds(1))
        driver.drag_media_asset_to_timeline("asset-short", target)
        driver.wait_for(
            lambda: _asset_is_placed(session, "asset-short"),
            description="front Clip to be placed",
        )

        after_keys = dict(
            timeline.root._render_owner.projection._visual_keys_by_clip_id
        )
        front_clip_id = _clip_id_for_asset(session, "asset-short")
        assert after_keys["clip-scroll"] == before_keys["clip-scroll"]
        assert front_clip_id not in before_keys
        assert after_keys[front_clip_id] not in before_keys.values()
        # The pre-existing card's samples and provider images are untouched.
        tracker.assert_stable(timeline)
        for token in tracker.continuous_tokens() & set(before_images):
            assert resource._filmstrip_images.get(token) is before_images[token]

        # Delete the front Clip, then Undo it: both edits keep the original
        # Clip's identity and its resident filmstrip.
        timeline.select_clip(front_clip_id)
        timeline.press_delete_key()
        driver.wait_for(
            lambda: _clip_id_for_asset_absent(session, "asset-short"),
            description="front Clip to be deleted",
        )
        assert (
            timeline.root._render_owner.projection._visual_keys_by_clip_id[
                "clip-scroll"
            ]
            == before_keys["clip-scroll"]
        )
        tracker.assert_stable(timeline)

        timeline.click_undo()
        driver.wait_for(
            lambda: not _clip_id_for_asset_absent(session, "asset-short"),
            description="front Clip to be restored",
        )
        restored_keys = dict(
            timeline.root._render_owner.projection._visual_keys_by_clip_id
        )
        assert restored_keys["clip-scroll"] == before_keys["clip-scroll"]
        tracker.assert_stable(timeline)
    finally:
        _dispose(window, qt_application)


def _clip_id_for_asset_absent(session: object, asset_id: str) -> bool:
    try:
        _clip_id_for_asset(session, asset_id)
    except AssertionError:
        return True
    return False


def _force_1x(driver: object, timeline: object) -> None:
    from fractions import Fraction

    if timeline.root._input_envelope().viewport.horizontal_scale == Fraction(1, 1):
        return
    timeline.root._propose_horizontal_scale(Fraction(1, 1))
    driver.wait_for(
        lambda: timeline.root._input_envelope().viewport.horizontal_scale
        == Fraction(1, 1),
        description="1x horizontal scale",
        timeout_ms=5_000,
    )


def _assert_no_stale_ready_samples(resource: object) -> None:
    """Every resident ready token must still belong to the current plan."""

    desired = set(resource._filmstrip_requests)
    assert set(resource._filmstrip_images) <= desired
    assert set(resource._filmstrip_states) <= desired
    for visual in resource.filmstrip_visuals:
        for sample in visual.samples:
            if sample.state == "ready":
                assert sample.token in desired


def test_formal_workspace_save_close_reopen_and_tab_switch_regenerate_filmstrip(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """Cold open, Save/Close/Reopen and tab switch re-derive fresh samples.

    ``TE-REQ-085``/``TE-REQ-123``/``PPC-REQ-063``: there is no disk cache, so a
    reopened tab must show an operable card and then progressively fetch the
    visible frames again, and a late delivery from a closed tab must never be
    accepted by the new one.
    """

    from movix.core import FrameRate
    from tests.core.support import make_empty_project
    from tests.ui.support import WorkspaceDriver

    project_file = _filmstrip_workspace_project(tmp_path)
    window, driver, timeline = _open_workspace(qt_application, project_file)
    try:
        resource = _wait_for_filmstrip(driver, window, minimum=2)
        _force_1x(driver, timeline)
        resource = _wait_for_filmstrip(driver, window, minimum=2)
        cold_ready = _ready_tokens(resource)
        assert cold_ready
        _assert_no_stale_ready_samples(resource)

        # Save, close the real tab, and reopen the same file.
        window._actions["save"].trigger()
        qt_application.processEvents()
        driver.close_tab(0)
        qt_application.processEvents()

        assert window.open_project(project_file) is not None
        window.show()
        qt_application.processEvents()
        driver2 = WorkspaceDriver(window, application=qt_application)
        timeline2 = driver2.timeline()
        driver2.wait_for(
            lambda: timeline2.visible_track_count() >= 1,
            description="reopened tracks to render",
        )
        _force_1x(driver2, timeline2)
        reopened = _wait_for_filmstrip(driver2, window, minimum=2)
        assert _ready_tokens(reopened)
        # The reopened runtime owns its own plan and no stale token survives.
        _assert_no_stale_ready_samples(reopened)

        # Open a second tab, switch away and back: the filmstrip is re-derived
        # for the foreground tab and the background tab's late results cannot
        # leak into it.
        other = tmp_path / "other.movix"
        make_empty_project(
            name="Other",
            project_id="other-project",
            edit_rate=FrameRate(25, 1),
        ).save_json(other)
        assert window.open_project(other) is not None
        qt_application.processEvents()
        driver2.select_tab(1)
        driver2.select_tab(0)
        timeline3 = driver2.timeline()
        _force_1x(driver2, timeline3)
        returned = _wait_for_filmstrip(driver2, window, minimum=2)
        assert _ready_tokens(returned)
        _assert_no_stale_ready_samples(returned)
        assert timeline3.root._filmstrip_image_token_count >= 1
    finally:
        _dispose(window, qt_application)
