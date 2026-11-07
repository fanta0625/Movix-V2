"""Workspace editing closure: real controls over the single Core Project.

Owner: tests/ui. These tests drive the formal Workspace surface (Media Import,
Source Monitor Insert/Overwrite, Timeline edits, the Inspector effect/keyframe/
caption/graphics pages, Save, Export) through the semantic drivers and assert
the observable results of ``E2E-001``: one Project, one history, one dirty flag,
and Preview/Export consuming the same edited Project.

Each test also pins one closure regression found by the end-to-end acceptance
run:

* a Caption/Graphics Track must never break the Source Monitor patch projection;
* an explicit Source In/Out that cannot land on program edit frames is rejected
  with an actionable message and zero side effects;
* an Overwrite that replaces the selected Clip must leave the property editors
  and the audio mixer consistent (no stale-selection crash);
* a newly created Title/Lower Third/Graphic becomes the Inspector selection;
* a pending fresh media admission reads as loading, not as a playback failure.
"""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path
import time

import pytest

from movix.core import (
    AudioElement,
    AudioStream,
    Clip,
    ClipCompositing,
    ConformPolicy,
    FrameRate,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    StreamKind,
    Time,
    TimeRange,
    TrackKind,
    VideoElement,
    VideoStream,
    create_project_semantic_snapshot,
)
from movix.core._project_codec import project_to_bytes
from movix.media import (
    CadenceProbeMode,
    MediaLocationObservation,
    MediaUriKind,
    import_probed_asset,
    observe_media_target,
    probe_local_media,
)

from tests.core.support import make_empty_project, project_document_context
from tests.ui.support import WorkspaceDriver
import tests.ui.support.preview_caption_project as caption_support
from tests.ui.test_transition_edit_semantic import _real_cut_project, _write


pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None
    or importlib.util.find_spec("av") is None,
    reason="PySide6 and PyAV are required for the Workspace closure",
)

_EDIT_RATE = FrameRate(25)
_MEDIA_ROOT = Path(__file__).parents[1] / "fixtures" / "media"
# 30000/1001 fps media inside a 25 fps Sequence: one source frame is not a whole
# program frame, so an explicit one-frame Source range cannot be placed.
_MISALIGNED_MEDIA = "av_cfr_offset.mp4"


def _session(window):
    state = window.workspace.observe()
    tab = next(tab for tab in state.tabs if tab.is_current)
    return window.workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )


def _clips(session) -> list:
    return [
        clip
        for track in session.observe().project.timeline.tracks
        for clip in track.items
    ]


def _graphics_objects(session) -> list:
    return [
        obj
        for track in session.observe().project.timeline.tracks
        for obj in (() if track.graphics is None else track.graphics.objects)
    ]


def _open(window, application, path: Path):
    assert window.open_project(path) is not None
    window.resize(1_600, 900)
    window.show()
    application.processEvents()
    driver = WorkspaceDriver(window, application=application)
    driver.wait_for(
        lambda: len(driver.media_panel().visible_asset_ids()) >= 1,
        description="Media Panel Asset card to appear",
    )
    # One-second Clips are only a few pixels wide at the default five-minute
    # view, so a body press would resolve to an edge handle. A real user zooms
    # in before clicking such a Clip.
    driver.timeline().zoom_in_until_scale_at_least(2)
    return driver


def _real_media_project(tmp_path: Path) -> Path:
    """One 1 s Clip of real fixture media with a real media baseline.

    The baseline matters twice: the Preview can decode the physical stream, and
    the Inspector compositing/effect editors resolve the Clip's source extent
    from the observed physical geometry.
    """

    copied = tmp_path / "closure_media.mp4"
    copied.write_bytes((_MEDIA_ROOT / "av_sync_preview.mp4").read_bytes())
    flavor = (
        MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX
    )
    target = LocalSemanticMediaTarget(
        flavor, str(copied.resolve()).replace("\\", "/")
    )
    probe = probe_local_media(
        copied, cadence_probe_mode=CadenceProbeMode.FULL_SCAN
    )
    project = make_empty_project(
        name="Closure", project_id="closure-media", edit_rate=_EDIT_RATE,
    )
    confirmed = tuple(
        f"video-stream-{stream.container_stream_index}"
        for stream in probe.streams
        if stream.kind is StreamKind.VIDEO
    )
    asset = import_probed_asset(
        project,
        probe,
        asset_id="closure-asset",
        name="Closure media",
        semantic_media_target=target,
        confirmed_stream_ids=confirmed,
    )
    # Bind the exact owner-issued media baseline of the copied file. Only a
    # fresh observation produces it; a hand-built signature would report the
    # media as changed and block the Preview.
    observation = observe_media_target(
        asset.id,
        target,
        location=MediaLocationObservation(
            target.normalized_absolute_path,
            MediaUriKind.ABSOLUTE_LOCAL,
            target.resolved_location_key,
        ),
        cadence_probe_mode=CadenceProbeMode.FULL_SCAN,
    )
    project.remove_asset(asset.id)
    asset = project.add_asset(
        asset_id=asset.id,
        name=asset.name,
        semantic_media_target=target,
        streams=asset.streams,
        expected_media_baseline=observation.revision_signature,
        confirmed_stream_ids=asset.confirmed_stream_ids,
    )
    stream = next(
        value
        for value in asset.streams
        if isinstance(value, VideoStream) and value.binding is not None
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(track_id="v1", name="V1", kind=TrackKind.MEDIA)
    editor.set_main_media_track("v1")
    local = TimeRange(Time.zero(), Time.seconds(1))
    element = VideoElement(
        "clip-1-video",
        asset.id,
        stream.id,
        TimeRange(Time.zero(), Time.seconds(1)),
        local,
    )
    elements: tuple = (element,)
    audio_stream = next(
        (
            value
            for value in asset.streams
            if isinstance(value, AudioStream) and value.binding is not None
        ),
        None,
    )
    if audio_stream is not None:
        elements = (
            element,
            AudioElement(
                "clip-1-audio",
                asset.id,
                audio_stream.id,
                TimeRange(Time.zero(), Time.seconds(1)),
                local,
            ),
        )
    editor.insert_clip(
        "v1",
        Clip(
            id="clip-1",
            name="clip-1",
            timeline_range=local,
            elements=elements,
            primary_element_id=element.id,
            compositing=ClipCompositing(),
        ),
    )
    path = tmp_path / "closure.movix"
    path.write_bytes(
        project_to_bytes(
            project, target_context=project_document_context(path),
        )
    )
    return path


def _activate_source(
    driver, window, asset_id: str | None = None, *, ready=True
):
    media = driver.media_panel()
    if asset_id is None:
        asset_id = media.root.projections[0].asset_id
    media.double_click_asset(asset_id)
    source = driver.source_monitor()
    source.wait_for_media_settled()
    if not ready:
        return source
    driver.wait_for(
        lambda: source.patch_is_ready(),
        description="Source Monitor patch to become ready",
        observe=lambda: (source.patch_blocker_codes(), source.media_status()),
    )
    return source


def _dispose(window, application) -> None:
    window.hide()
    window.deleteLater()
    application.processEvents()


def _single_clip_project(tmp_path: Path, media_name: str) -> Path:
    """One 1 s Media Clip of the given fixture media at a 25 fps Sequence."""

    copied = tmp_path / media_name
    copied.write_bytes((_MEDIA_ROOT / media_name).read_bytes())
    flavor = (
        MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX
    )
    target = LocalSemanticMediaTarget(
        flavor, str(copied.resolve()).replace("\\", "/")
    )
    probe = probe_local_media(
        copied, cadence_probe_mode=CadenceProbeMode.FULL_SCAN
    )
    project = make_empty_project(
        name="Closure", project_id="closure", edit_rate=_EDIT_RATE,
    )
    confirmed = tuple(
        f"video-stream-{stream.container_stream_index}"
        for stream in probe.streams
        if stream.kind is StreamKind.VIDEO
    )
    asset = import_probed_asset(
        project,
        probe,
        asset_id="closure-asset",
        name="Closure media",
        semantic_media_target=target,
        confirmed_stream_ids=confirmed,
    )
    stream = next(
        value
        for value in asset.streams
        if isinstance(value, VideoStream) and value.binding is not None
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(track_id="v1", name="V1", kind=TrackKind.MEDIA)
    editor.set_main_media_track("v1")
    local = TimeRange(Time.zero(), Time.seconds(1))
    element = VideoElement(
        "clip-1-video",
        asset.id,
        stream.id,
        TimeRange(Time.zero(), Time.seconds(1)),
        local,
        conform=ConformPolicy.NEAREST_FRAME,
    )
    editor.insert_clip(
        "v1",
        Clip(
            id="clip-1",
            name="clip-1",
            timeline_range=local,
            elements=(element,),
            primary_element_id=element.id,
            compositing=ClipCompositing(),
        ),
    )
    path = tmp_path / "closure.movix"
    path.write_bytes(
        project_to_bytes(
            project, target_context=project_document_context(path),
        )
    )
    return path


def test_source_patch_projection_ignores_non_media_tracks(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """A Caption Track must not break the Source Monitor patch projection."""

    from movix.ui.qt import WorkspaceWindow

    _control, caption_project = caption_support.preview_caption_projects(
        tmp_path, family="Segoe UI",
    )
    window = WorkspaceWindow()
    try:
        driver = _open(window, qt_application, caption_project)
        source = _activate_source(driver, window, ready=False)
        driver.wait_for(
            lambda: source.patch_projection() is not None,
            description="a Source patch projection",
        )
        projection = source.patch_projection()
        assert projection is not None
        assert projection.track_options
        assert {option.kind for option in projection.track_options} == {"media"}
        # Two unlocked Media Tracks do not auto-pick; an explicit target makes
        # the patch ready and keeps the Caption Track out of the choice.
        target = projection.track_options[0].track_id
        for component in ("video", "audio"):
            if source.patch_enabled(component):
                source.select_patch_target(component, target)
        driver.process_events()
        assert source.patch_is_ready() is True
        assert source.patch_target_track("video") == target
    finally:
        _dispose(window, qt_application)


def test_misaligned_explicit_source_range_is_rejected_with_actionable_text(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """An unusable explicit Source In/Out is explained and changes nothing."""

    from movix.ui.qt import WorkspaceWindow

    path = _single_clip_project(tmp_path, _MISALIGNED_MEDIA)
    window = WorkspaceWindow()
    try:
        driver = _open(window, qt_application, path)
        source = _activate_source(driver, window)
        session = _session(window)
        timeline = driver.timeline()
        cards_before = len(timeline.rendered_card_keys())
        revision_before = session.observe().state.project_revision
        history_before = session.observe().editing.history.entry_count

        # Exactly one source frame of a 30000/1001 fps stream.
        source.step_next_frame()
        source.mark_in()
        source.step_next_frame()
        source.mark_out()
        driver.process_events()
        marked = source.source_range()
        assert marked is not None and marked.is_set
        source.click_insert()
        driver.wait_for(
            lambda: (
                "sequence edit rate" in window.statusBar().currentMessage()
                or "整帧" in window.statusBar().currentMessage()
            ),
            description="the unusable placement to be explained to the user",
            observe=lambda: window.statusBar().currentMessage(),
        )
        after = session.observe()
        assert after.state.project_revision == revision_before
        assert after.editing.history.entry_count == history_before
        assert after.state.is_dirty is False
        assert len(timeline.rendered_card_keys()) == cards_before
    finally:
        _dispose(window, qt_application)


def test_overwrite_that_replaces_the_selection_keeps_editors_consistent(
    qt_application: object,
    tmp_path: Path,
    fails_on_slot_exception: None,
) -> None:
    """Overwrite may replace the selected Clip; the editors must stay honest."""

    from movix.ui.qt import WorkspaceWindow

    path = _write(tmp_path / "overwrite.movix", _real_cut_project())
    window = WorkspaceWindow()
    try:
        driver = _open(window, qt_application, path)
        session = _session(window)
        timeline = driver.timeline()
        first = _clips(session)[0]
        timeline.click_clip_frame(first.id, 0.5)
        driver.process_events()
        source = _activate_source(driver, window)
        source.click_overwrite()
        driver.wait_for(
            lambda: session.observe().state.project_revision > 0,
            description="Overwrite to commit against the selected Clip",
            observe=lambda: (
                session.observe().state.project_revision,
                window.statusBar().currentMessage(),
            ),
        )
        driver.process_events()
        after = session.observe()
        assert after.state.is_dirty is True
        assert after.editing.history.entry_count == 1
        live_ids = {clip.id for clip in _clips(session)}
        assert set(timeline.selected_clip_ids()) <= live_ids
        assert len(timeline.rendered_card_keys()) >= 1
    finally:
        _dispose(window, qt_application)


def test_created_graphics_object_is_the_inspector_selection(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """Creating a graphics object selects it, so Apply edits that object."""

    from movix.ui.qt import WorkspaceWindow

    _control, caption_project = caption_support.preview_caption_projects(
        tmp_path, family="Segoe UI",
    )
    window = WorkspaceWindow()
    try:
        driver = _open(window, qt_application, caption_project)
        session = _session(window)
        driver.open_titles()
        driver.add_graphics_track()
        driver.wait_for(
            lambda: any(
                track.kind.value == "graphics"
                for track in session.observe().project.timeline.tracks
            ),
            description="Graphics Track to be created",
        )
        driver.add_graphics_title()
        driver.set_graphics_title_text("First title")
        driver.apply_graphics()
        driver.wait_for(
            lambda: _graphics_objects(session)[0].text.text == "First title",
            description="the first Title to commit its text",
            observe=lambda: [
                obj.text.text if obj.kind.value == "title" else None
                for obj in _graphics_objects(session)
            ],
        )
        first_id = _graphics_objects(session)[0].id

        driver.add_graphics_track()
        driver.add_graphics_lower_third()
        driver.wait_for(
            lambda: driver.graphics_object_count() == 2,
            description="the Lower Third to be listed",
            observe=driver.graphics_object_count,
        )
        panel = window._current_runtime().graphics_panel
        assert panel.selected_object_id() != first_id
        driver.set_graphics_primary_text("Lower third text")
        driver.apply_graphics()
        driver.wait_for(
            lambda: any(
                obj.kind.value == "lower_third"
                and obj.primary.text == "Lower third text"
                for obj in _graphics_objects(session)
            ),
            description="the Apply to edit the newly created object",
            observe=lambda: [
                (
                    obj.kind.value,
                    (
                        obj.primary.text
                        if obj.kind.value == "lower_third"
                        else None
                    ),
                )
                for obj in _graphics_objects(session)
            ],
        )

        # A Shape created afterwards must become the Apply target too. It needs
        # its own empty Graphics Track: the previous ones already hold an
        # object over the playhead position.
        driver.add_graphics_track()
        driver.add_graphics_shape()
        driver.wait_for(
            lambda: driver.graphics_object_count() == 3,
            description="the Shape to be listed",
            observe=driver.graphics_object_count,
        )
        driver.set_graphics_background_color("FF0000FF")
        driver.apply_graphics()
        driver.wait_for(
            lambda: any(
                obj.kind.value == "graphic"
                and (
                    obj.shape.color.red,
                    obj.shape.color.green,
                    obj.shape.color.blue,
                    obj.shape.color.alpha,
                )
                == (255, 0, 0, 255)
                for obj in _graphics_objects(session)
            ),
            description="the Apply to edit the newly created Shape",
            observe=lambda: [
                (
                    obj.kind.value,
                    obj.shape.color
                    if obj.kind.value == "graphic"
                    else None,
                )
                for obj in _graphics_objects(session)
            ],
        )
        title = next(
            obj for obj in _graphics_objects(session) if obj.id == first_id
        )
        assert title.text.text == "First title"
        lower_third = next(
            obj
            for obj in _graphics_objects(session)
            if obj.kind.value == "lower_third"
        )
        assert lower_third.primary.text == "Lower third text"
    finally:
        _dispose(window, qt_application)


def test_pending_preview_admission_reads_as_loading(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """A fresh admission wait is a loading state, never a playback failure."""

    from movix.ui.qt import WorkspaceWindow

    path = _real_media_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = _open(window, qt_application, path)
        session = _session(window)
        preview = driver.preview()
        preview.wait_for_transport()
        timeline = driver.timeline()
        clip = _clips(session)[0]
        timeline.click_clip_frame(clip.id, 0.5)
        preview.seek_to_time(clip.timeline_range.start)
        driver.wait_for(
            lambda: preview.displayed_frame_size() is not None,
            description="an accepted frame before the edit",
            timeout_ms=30_000,
        )
        driver.open_library_tool("effects", "blur")
        stages: list[tuple[str, str]] = []
        preview.click_effect_add("blur")
        for _ in range(120):
            driver.process_events()
            stage = (preview.stage_text(), preview.stage_state())
            if not stages or stages[-1] != stage:
                stages.append(stage)
            if preview.displayed_frame_size() is not None:
                break
            time.sleep(0.02)
        assert not any("PLAYBACK FAILURE" in text for text, _ in stages), stages
        assert not any(state == "error" for _, state in stages), stages
        driver.wait_for(
            lambda: preview.displayed_frame_size() is not None,
            description="the frame after the effect edit",
            observe=preview.stage_text,
            timeout_ms=30_000,
        )
        assert preview.error_code() is None
    finally:
        _dispose(window, qt_application)


def test_save_reopen_round_trip_keeps_semantics(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """Save keeps the edited Project; reopen restores it without UI state."""

    from movix.ui.qt import WorkspaceWindow

    path = _real_media_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = _open(window, qt_application, path)
        session = _session(window)
        preview = driver.preview()
        preview.wait_for_transport()
        timeline = driver.timeline()
        clip = _clips(session)[0]
        timeline.click_clip_frame(clip.id, 0.5)
        preview.seek_to_time(clip.timeline_range.start)
        driver.wait_for(
            lambda: preview.displayed_frame_size() is not None,
            description="an accepted frame",
            timeout_ms=30_000,
        )
        driver.open_library_tool("effects", "blur")
        preview.click_effect_add("blur")
        driver.wait_for(
            lambda: len(
                session.observe().project.timeline.get_clip(clip.id).effects
            )
            == 1,
            description="Blur to commit",
        )
        driver.open_inspector_page("keyframes")
        preview.click_keyframe_control("movix-keyframe-add")
        driver.wait_for(
            lambda: session.observe().project.timeline.get_clip(
                clip.id
            ).compositing.animation
            is not None,
            description="a keyframe to commit",
        )
        driver.open_captions()
        driver.add_caption_track(name="C1", language="en-US")
        driver.add_caption_cue(text="Saved caption", start=0, end=10)
        driver.click_caption("captionMainSet")
        driver.open_titles()
        driver.add_graphics_track()
        driver.add_graphics_title()
        driver.set_graphics_title_text("Saved title")
        driver.apply_graphics()
        driver.wait_for(
            lambda: bool(_graphics_objects(session)),
            description="a Title to commit",
            observe=lambda: [
                obj.kind.value for obj in _graphics_objects(session)
            ],
        )

        before = session.observe()
        assert before.state.is_dirty is True
        snapshot = create_project_semantic_snapshot(before.project)
        entries = before.editing.history.entry_count
        assert entries > 0
        driver.save_current_project()
        driver.wait_for(
            lambda: session.observe().state.is_dirty is False,
            description="Save to clear dirty",
        )
        assert session.observe().editing.history.entry_count == entries
    finally:
        _dispose(window, qt_application)

    reopened_window = WorkspaceWindow()
    try:
        reopened = _open(reopened_window, qt_application, path)
        reopened_session = _session(reopened_window)
        state = reopened_session.observe()
        assert state.state.is_dirty is False
        assert state.editing.history.entry_count == 0
        assert create_project_semantic_snapshot(state.project) == snapshot
        assert reopened.timeline().selected_clip_ids() == ()
    finally:
        _dispose(reopened_window, qt_application)


def test_export_writes_a_verified_short_program(
    qt_application: object,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The formal Export entry publishes a verified MP4 of the edited Program.

    The save picker is stubbed so the run is unattended; a native
    ``QFileDialog`` is therefore not covered. Everything after the picker - the
    Export runtime, the real PyAV backend, the encode and the published file -
    is the production path.
    """

    import av

    import movix.ui.qt.product_shell as product_shell
    from movix.ui.qt import WorkspaceWindow

    path = _real_media_project(tmp_path)
    target = tmp_path / "closure-export.mp4"
    window = WorkspaceWindow()
    try:
        driver = _open(window, qt_application, path)
        session = _session(window)
        preview = driver.preview()
        preview.wait_for_transport()
        driver.set_program_canvas(width=640, height=360)
        driver.wait_for(
            lambda: session.observe()
            .project.sequence.program_settings.canvas.width_pixels
            == 640,
            description="canvas to be applied",
        )
        sample_time = Time.frames(5, _EDIT_RATE)
        preview.use_canonical_preview_raster((640, 360))
        preview.seek_to_time(sample_time)
        driver.wait_for(
            lambda: preview.displayed_frame_size() == (640, 360),
            description="an accepted Program frame at the new canvas",
            observe=preview.displayed_frame_size,
            timeout_ms=30_000,
        )
        points = ((160, 90), (320, 180), (480, 270))
        expected_pixels = [preview.displayed_pixel_rgb(x, y) for x, y in points]
        assert all(pixel is not None for pixel in expected_pixels)

        monkeypatch.setattr(
            product_shell.QFileDialog,
            "getSaveFileName",
            staticmethod(lambda *args, **kwargs: (str(target), "")),
        )
        export = driver.export_task()
        export.click_start()
        export.wait_for_status(
            lambda text: "完成" in text or "verified" in text.lower(),
            description="Export to complete",
        )
        assert export.error_text() == ""
        assert "Verified output:" in export.receipt_text()
        assert target.is_file()
        with av.open(str(target)) as container:
            video = [
                stream for stream in container.streams if stream.type == "video"
            ]
            audio = [
                stream for stream in container.streams if stream.type == "audio"
            ]
            assert len(video) == 1 and len(audio) == 1
            assert (video[0].width, video[0].height) == (640, 360)
            frames = [frame for frame in container.decode(video=0)]
        duration_frames = round(
            float(preview.program_duration().to_fraction())
            * (_EDIT_RATE.numerator / _EDIT_RATE.denominator)
        )
        assert len(frames) == duration_frames
        image = frames[5].to_image()
        for (x, y), expected in zip(points, expected_pixels):
            actual = image.getpixel((x, y))
            assert all(
                abs(int(a) - int(b)) <= 24
                for a, b in zip(actual[:3], expected)
            ), (x, y, actual, expected)
    finally:
        _dispose(window, qt_application)
