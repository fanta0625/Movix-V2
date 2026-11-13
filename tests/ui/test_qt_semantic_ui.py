from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from threading import Event
import importlib.util

import pytest


pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None,
    reason="PySide6 is not installed",
)


_MEDIA_FIXTURES = Path(__file__).parents[1] / "fixtures" / "media"


def _fixture(name: str) -> Path:
    return (_MEDIA_FIXTURES / name).resolve()


def _track_name(observation: object, index: int = 0) -> str:
    return observation.project.timeline.tracks[index].name


def _track_name_by_id(observation: object, track_id: str) -> str:
    """Read one Track's name by identity, not by display or Core position."""

    return observation.project.timeline.get_track(track_id).name


def _current_session(window: object) -> object:
    state = window.workspace.observe()
    tab = next(tab for tab in state.tabs if tab.is_current)
    return window.workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )


def _dispose(window: object, application: object) -> None:
    window.hide()
    window.deleteLater()
    application.processEvents()


def test_semantic_wait_timeout_reports_condition_and_observation(
    qt_application: object,
) -> None:
    from tests.ui.support import SemanticUiTimeout, wait_for

    with pytest.raises(
        SemanticUiTimeout,
        match="thumbnail ready.*last observed: 'loading'",
    ):
        wait_for(
            lambda: False,
            description="thumbnail ready",
            observe=lambda: "loading",
            timeout_ms=10,
            application=qt_application,
        )


def test_semantic_timeline_rename_undo_redo_uses_real_pointer_flow(
    qt_application: object,
) -> None:
    from movix.ui.qt import WorkspaceWindow
    from tests.ui.support import WorkspaceDriver

    window = WorkspaceWindow()
    try:
        opened = window.open_project(_fixture("linked_av_project.movix.json"))
        assert opened is not None
        window.show()
        qt_application.processEvents()

        workspace = WorkspaceDriver(window, application=qt_application)
        timeline = workspace.timeline()
        session = _current_session(window)
        initial = session.observe()
        assert _track_name(initial) == "V1"
        # The driver addresses the rendered lane; every assertion below reads
        # the same Track identity so a presentation-only lane order change
        # cannot verify another Track.
        renamed_track_id = timeline.visible_track_ids()[0]

        timeline.rename_track(0, None, accept=False)
        cancelled = session.observe()
        assert cancelled.semantic_snapshot == initial.semantic_snapshot
        assert cancelled.state == initial.state
        assert cancelled.editing == initial.editing

        timeline.rename_track(0, "")
        blank = session.observe()
        assert blank.semantic_snapshot == initial.semantic_snapshot
        assert blank.state == initial.state
        assert blank.editing == initial.editing

        timeline.rename_track(
            0,
            initial.project.timeline.get_track(renamed_track_id).name,
        )
        same_name = session.observe()
        assert same_name.semantic_snapshot == initial.semantic_snapshot
        assert same_name.state == initial.state
        assert same_name.editing == initial.editing

        timeline.rename_track(0, "Renamed video")
        workspace.wait_for(
            lambda: _track_name_by_id(session.observe(), renamed_track_id)
            == "Renamed video",
            description="successful track rename to publish",
            observe=lambda: _track_name_by_id(
                session.observe(), renamed_track_id
            ),
        )
        renamed = session.observe()
        assert _track_name_by_id(renamed, renamed_track_id) == "Renamed video"
        assert renamed.editing.history.entry_count == 1
        assert renamed.editing.history.cursor == 1
        assert renamed.state.is_dirty

        original_name = initial.project.timeline.get_track(
            renamed_track_id
        ).name
        timeline.click_undo()
        workspace.wait_for(
            lambda: _track_name_by_id(session.observe(), renamed_track_id)
            == original_name,
            description="track rename Undo to restore the original name",
            observe=lambda: _track_name_by_id(
                session.observe(), renamed_track_id
            ),
        )
        assert not session.observe().state.is_dirty

        timeline.click_redo()
        workspace.wait_for(
            lambda: _track_name_by_id(session.observe(), renamed_track_id)
            == "Renamed video",
            description="track rename Redo to restore the new name",
            observe=lambda: _track_name_by_id(
                session.observe(), renamed_track_id
            ),
        )
        assert session.observe().state.is_dirty
    finally:
        _dispose(window, qt_application)


def test_semantic_preview_transport_survives_real_mouse_seek(
    qt_application: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.core import StreamKind, Time
    from movix.media import (
        AssetObservedMedia,
        ObservedVideoStreamColor,
        observe_video_color,
    )
    from movix.ui.qt import WorkspaceWindow
    from tests.preflight.expected_media_support import expected_media_baseline
    import movix.media.observation_owner as observation_owner
    from movix.ui.qt._workspace_preview import PyAVVideoDecoderAdapter
    from tests.ui.support import WorkspaceDriver

    baseline = expected_media_baseline()
    physical = replace(
        baseline.physical_streams[0],
        format_stream_id=1,
        duration=Time.seconds(2),
    )
    accepted_baseline = replace(baseline, physical_streams=(physical,))

    def observe_accepted_media(
        asset_id: str,
        _target: object,
        *,
        location: object,
        **_kwargs: object,
    ) -> AssetObservedMedia:
        media_facts = observe_video_color(
            _fixture("preview_25fps.mp4"), 0
        )
        video_color = tuple(
            ObservedVideoStreamColor(
                stream.container_stream_index,
                stream.format_stream_id,
                media_facts,
            )
            for stream in accepted_baseline.physical_streams
            if stream.kind is StreamKind.VIDEO
        )
        return AssetObservedMedia(
            asset_id,
            location,
            replace(
                accepted_baseline,
                size_bytes=media_facts.media_size_bytes,
                modified_time_ns=media_facts.media_modified_time_ns,
            ),
            video_color,
        )

    from movix.program import ProgramExecutionWindowVideoSample
    from movix.ui import PreviewRequest

    def _fake_video_request(
        _decoder: object,
        request: PreviewRequest,
    ) -> None:
        top = request.top_layer
        window_sample = top.window_sample
        assert isinstance(window_sample, ProgramExecutionWindowVideoSample)
        assert window_sample.video.clip_id == top.clip_id
        assert window_sample.program_time == request.timeline_time

    def _fake_video_prefetch(
        _decoder: object,
        request: PreviewRequest,
    ) -> None:
        top = request.top_layer
        assert isinstance(top.window_sample, ProgramExecutionWindowVideoSample)
        assert top.window_sample.video.clip_id == top.clip_id

    monkeypatch.setattr(
        PyAVVideoDecoderAdapter,
        "request",
        _fake_video_request,
    )
    monkeypatch.setattr(
        PyAVVideoDecoderAdapter,
        "prefetch",
        _fake_video_prefetch,
    )
    monkeypatch.setattr(
        observation_owner,
        "observe_media_target",
        observe_accepted_media,
    )

    window = WorkspaceWindow()
    try:
        opened = window.open_project(_fixture("preview_project.movix.json"))
        assert opened is not None
        window.show()
        qt_application.processEvents()
        runtime = window._current_runtime()
        assert runtime is not None and runtime.preview_runtime is not None
        preview_runtime = runtime.preview_runtime
        workspace = WorkspaceDriver(window, application=qt_application)
        preview = workspace.preview()
        workspace.wait_for(
            lambda: preview_runtime.coordinator is not None,
            description="Preview transport coordinator admission",
            observe=lambda: preview.transport_state(),
        )
        workspace.wait_for(
            lambda: preview.root.play_enabled,
            description="Preview Play control to become enabled",
        )

        preview.click_play()
        workspace.wait_for(
            lambda: preview.root.av_state is not None
            and preview.root.av_state.requested_playing,
            description="Preview to enter requested playing state",
            observe=preview.transport_state,
        )
        assert preview.root.pause_enabled

        preview.click_pause()
        workspace.wait_for(
            lambda: preview.root.av_state is not None
            and not preview.root.av_state.requested_playing,
            description="Preview to enter paused state",
            observe=preview.transport_state,
        )

        before_seek = preview.root.av_state
        assert before_seek is not None
        preview.drag_playhead_fraction(0.5)
        workspace.wait_for(
            lambda: preview.root.av_state is not None
            and preview.root.av_state.position > before_seek.position,
            description="Preview seek to publish a later position",
            observe=preview.transport_state,
        )
        assert not preview.root.av_state.requested_playing
        assert preview.root.play_enabled

        preview.click_play()
        workspace.wait_for(
            lambda: preview.root.av_state is not None
            and preview.root.av_state.requested_playing,
            description="Preview to play again after mouse seek",
            observe=preview.transport_state,
        )
        assert preview.root.pause_enabled
    finally:
        _dispose(window, qt_application)


@pytest.mark.skipif(
    importlib.util.find_spec("av") is None,
    reason="PyAV is required for the real thumbnail surface",
)
def test_semantic_media_ready_fallback_tab_close_and_late_delivery(
    qt_application: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.media import MediaSampleState
    from movix.ui.qt import WorkspaceWindow
    import movix.media.representative_thumbnail as thumbnail_owner_module
    from tests.ui.support import WorkspaceDriver

    started = Event()
    release = Event()
    window = WorkspaceWindow()
    try:
        opened = window.open_project(_fixture("preview_project.movix.json"))
        assert opened is not None
        window.show()
        qt_application.processEvents()
        workspace = WorkspaceDriver(window, application=qt_application)
        media_a = workspace.media_panel()
        ready = media_a.wait_for_thumbnail("asset-preview", "ready")
        assert ready.thumbnail_state == MediaSampleState.READY.value
        media_a.assert_thumbnail_visible("asset-preview")
        assert ready.thumbnail_artifact is not None
        assert any(ready.thumbnail_artifact.rgb_bytes)

        thumbnail_owner = window.workspace.media_thumbnail_owner
        thumbnail_owner.clear_cache()

        def delayed_thumbnail(
            _request: object,
            _cancel_event: object,
        ) -> object:
            started.set()
            assert release.wait(5)
            raise RuntimeError("late thumbnail delivery")

        monkeypatch.setattr(
            thumbnail_owner_module,
            "_decode_representative_thumbnail",
            delayed_thumbnail,
        )
        media_a.select_asset("asset-preview")
        media_a.click_recheck()
        workspace.wait_for(
            lambda: started.is_set(),
            description="delayed thumbnail decode to start",
        )
        media_a.wait_for_thumbnail("asset-preview", "loading")

        opened = window.open_project(
            _fixture("linked_av_unbound_project.movix.json")
        )
        assert opened is not None
        media_b = workspace.media_panel()
        fallback = media_b.wait_for_thumbnail("asset-main", "unbound")
        assert fallback.thumbnail_artifact is None
        assert fallback.thumbnail_state == "unbound"

        workspace.select_tab(0)
        runtime_a = next(
            runtime
            for runtime in window._tabs_by_id.values()
            if runtime.media_panel_runtime is not None
            and runtime.media_panel_runtime.selected_asset_id == "asset-preview"
        )
        workspace.close_tab(0)
        assert runtime_a.media_panel_runtime.is_closed
        media_b = workspace.media_panel()
        assert media_b.row("asset-main").thumbnail_state == "unbound"

        release.set()
        workspace.wait_for(
            lambda: thumbnail_owner.active_work_count == 0,
            description="closed thumbnail work to finish",
            observe=lambda: thumbnail_owner.active_work_count,
        )
        assert media_b.row("asset-main").thumbnail_artifact is None
        assert media_b.row("asset-main").thumbnail_state == "unbound"
    finally:
        release.set()
        _dispose(window, qt_application)
