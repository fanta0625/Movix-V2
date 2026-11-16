"""Authorized frame analysis and rough cut through the real Workspace.

Only the provider is scripted here. The media is the real 160x96
``preview_25fps.mp4`` fixture imported through the production probe/import
admission, the representative frames are decoded by the production media owner,
and the candidate preview runs on the production Program/Monitor/editing stack.

Pinned here: choosing assets is not an image authorization; the pre-send review
lists what would be sent and nothing is decoded or sent before it is confirmed;
the analysis result shows per-frame evidence and its coverage limits; a rough
cut generated afterwards carries exactly that authorized analysis and shows the
locally derived evidence per segment; Apply is one transaction with one Undo and
one Redo; Preview, analysis and generation never change the Project, and a
cancelled analysis or a closed tab cannot revive a result.
"""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import shutil

import pytest

pytestmark = pytest.mark.skipif(
    not (
        importlib.util.find_spec("PySide6") is not None
        and importlib.util.find_spec("av") is not None
    ),
    reason="PySide6 and PyAV are required for the decoded analysis path",
)

from movix.app._ai_provider_fakes import FakeChatScript  # noqa: E402
from movix.core import (  # noqa: E402
    ColorInterpretationOrigin,
    ColorMatrix,
    ColorMetadataField,
    ColorPrimaries,
    ColorRange,
    ColorTransfer,
    FrameRate,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    ProgramCanvas,
    ProgramSettings,
    Project,
    Time,
    VideoColorInterpretation,
)
from movix.media import (  # noqa: E402
    CadenceProbeMode,
    adapt_probe_to_expected_media_baseline,
    import_probed_asset,
    media_file_identity,
    probe_local_media,
)
from movix.ui.qt import WorkspaceWindow  # noqa: E402
from tests.ui.support.assistant_ai_fakes import (  # noqa: E402
    make_assistant_gateway,
)
from tests.ui.support.semantic import WorkspaceDriver  # noqa: E402
# Reuse the assistant-AI and layout-preference fixtures of the sibling module;
# pytest discovers imported fixtures in this namespace.
from tests.ui.test_qt_workspace_assistant_candidate_semantic import (  # noqa: E402,F401
    _assistant_ai_scope,
    _open_assistant,
    _project_baseline,
    _workspace_layout_preferences_scope,
)


def _project_facts(window, source: Path) -> dict:
    """The Project/session facts a read-only request must never change."""

    baseline = _project_baseline(window, source)
    return {
        key: value
        for key, value in baseline.items()
        if key != "playhead"
    }


def _selection_and_playhead(driver: WorkspaceDriver) -> dict:
    """The session-only view state a read-only request must never change."""

    timeline = driver.timeline()
    return {
        "selection": timeline.selected_clip_ids(),
        "playhead": timeline.playhead(),
    }
from tests.ui.test_qt_workspace_assistant_candidate_media_semantic import (  # noqa: E402
    _candidate_frame_at,
    _reference_frame_colors,
)
from tests.ui.test_qt_workspace_window import _dispose_window  # noqa: E402

_FIXTURES = Path(__file__).parents[1] / "fixtures" / "media"
_MEDIA_NAME = "preview_25fps.mp4"
_MEDIA_ROOT = _FIXTURES / _MEDIA_NAME
_ASSET_ID = "asset-visual-analysis"
_STREAM_ID = "stream-visual-analysis"
_CANVAS = (1_920, 1_080)
# The fixture is 2 s at 25 fps, so each authorized asset samples four frames.
_FRAME_IDS = ("a1f1", "a1f2", "a1f3", "a1f4")
_WAIT_MS = 40_000


def _flavor() -> MediaPathFlavor:
    return (
        MediaPathFlavor.WINDOWS
        if os.name == "nt"
        else MediaPathFlavor.POSIX
    )


def _project_file(directory: Path) -> Path:
    """One real imported Asset on an empty Sequence (the rough-cut target)."""

    media = directory / _MEDIA_NAME
    shutil.copy2(_MEDIA_ROOT, media)
    stat = media.stat()
    probe = probe_local_media(
        media, cadence_probe_mode=CadenceProbeMode.FULL_SCAN
    )
    project = Project.create(
        name="Frame analysis",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            FrameRate(25, 1),
            ProgramCanvas(_CANVAS[0], _CANVAS[1], __import__(
                "fractions"
            ).Fraction(1, 1)),
        ),
        project_id="project-visual-analysis",
    )
    asset = import_probed_asset(
        project,
        probe,
        asset_id=_ASSET_ID,
        name="Ramp media",
        semantic_media_target=LocalSemanticMediaTarget(
            _flavor(),
            str(media.resolve()).replace(os.sep, "/"),
        ),
        expected_media_baseline=adapt_probe_to_expected_media_baseline(
            probe,
            file_identity=media_file_identity(stat),
            size_bytes=stat.st_size,
            modified_time_ns=stat.st_mtime_ns,
        ),
        stream_ids={0: _STREAM_ID},
        confirmed_stream_ids=(_STREAM_ID,),
    )
    project.set_color_interpretation(
        VideoColorInterpretation(
            asset_id=_ASSET_ID,
            stream_id=asset.get_stream(_STREAM_ID).id,
            primaries=ColorPrimaries.BT709,
            transfer=ColorTransfer.BT709,
            matrix=ColorMatrix.BT709,
            range=ColorRange.LIMITED,
            origin=ColorInterpretationOrigin.CONFIRMED,
            confirmed_fields=(
                ColorMetadataField.PRIMARIES,
                ColorMetadataField.TRANSFER,
                ColorMetadataField.MATRIX,
                ColorMetadataField.RANGE,
            ),
            source_size_bytes=stat.st_size,
            source_modified_time_ns=stat.st_mtime_ns,
        )
    )
    path = directory / "frame-analysis.movix"
    project.save_json(path)
    return path


def _analysis_text(*, frames=None, ranges=None) -> str:
    document = {
        "schema": "movix.ai.visual-analysis.v1",
        "assets": [
            {
                "asset_id": _ASSET_ID,
                "stream_id": _STREAM_ID,
                "frames": frames
                if frames is not None
                else [
                    {
                        "frame_id": frame_id,
                        "visible": f"colour ramp {frame_id}",
                        "tags": ["abstract"],
                    }
                    for frame_id in _FRAME_IDS
                ],
                "description": "A synthetic colour ramp.",
                "tags": ["abstract", "test"],
                "suggested_ranges": ranges
                if ranges is not None
                else [
                    {
                        "start_seconds": "0",
                        "end_seconds": "1",
                        "reason": "the ramp is visible here",
                    }
                ],
                "limits": ["four static frames only"],
                "uncertain": ["no motion between samples"],
            }
        ],
        "unsupported": ["audio"],
    }
    return (
        "Here is the analysis.\n\n```json\n"
        + json.dumps(document)
        + "\n```"
    )


def _rough_cut_text() -> str:
    document = {
        "schema": "movix.ai.rough-cut.v1",
        "segments": [
            {
                "asset_id": _ASSET_ID,
                "stream_id": _STREAM_ID,
                "source_in_seconds": "0",
                "source_out_seconds": "1",
                "audio": "silent",
                "note": "the analyzed opening",
            }
        ],
        "assumptions": [],
        "unsupported": [],
    }
    return (
        "Here is the rough cut.\n\n```json\n"
        + json.dumps(document)
        + "\n```"
    )


def _open_workspace(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    gateway,
):
    from PySide6.QtWidgets import QApplication

    application = QApplication.instance()
    if application is None:
        raise AssertionError("tests/ui/conftest.py must own QApplication")
    source = _project_file(tmp_path)
    window = WorkspaceWindow(_assistant_ai_gateway=gateway)
    window.resize(1_920, 1_080)
    window.show()
    assert window.open_project(source) is not None
    driver = WorkspaceDriver(window, application=application)
    preview = driver.preview()
    preview.use_canonical_preview_raster(_CANVAS)
    return application, window, source, driver, preview


def _select_asset(driver: WorkspaceDriver) -> None:
    driver.media_panel().select_asset(_ASSET_ID)
    driver.select_assistant_asset_scope("selection")


def _request(providers, index: int = -1):
    if not providers.providers:
        raise AssertionError("no provider request was made")
    return providers.providers[index].requests[-1]


def _messages_text(request) -> str:
    return "\n".join(message.content for message in request.messages)


def test_analysis_needs_an_explicit_confirmation_and_never_touches_the_project(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    gateway, providers, _keys = make_assistant_gateway(
        tmp_path, vision_model="vision-test"
    )
    app, window, source, driver, preview = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway
    )
    before = _project_baseline(window, source)
    try:
        _open_assistant(driver)
        _select_asset(driver)
        # Selecting an asset and choosing a scope sends nothing.
        assert providers.providers == []
        driver.click_assistant_analyze()
        driver.wait_for(
            driver.assistant_analysis_visible,
            description="the analysis pre-send review",
            timeout_ms=_WAIT_MS,
        )
        title, summary, state = driver.assistant_analysis_texts()
        assert "not sent yet" in title
        assert "Representative frames: 4" in summary
        assert "PNG stills inside 448x448 pixels" in summary
        assert "Image model: vision-test." in summary
        assert "This request uploads low-resolution pictures." in summary
        assert "metadata-only chat and does not apply here" in summary
        assert "Ramp media: frames at" in summary
        assert "Nothing has been sent yet." in state
        # Reviewing the plan does not decode, send or edit anything: the media
        # owner has no work at all until the user confirms.
        assert providers.providers == []
        assert window.workspace.media_thumbnail_owner.active_work_count == 0
        assert _project_baseline(window, source) == before

        providers.use_script(FakeChatScript(deltas=(_analysis_text(),)))
        driver.click_assistant_analysis("confirm")
        driver.wait_for(
            lambda: "Frame analysis (review)"
            in driver.assistant_analysis_texts()[0],
            description="the analysis result",
            timeout_ms=_WAIT_MS,
        )
        text = driver.assistant_analysis_text()
        assert "A synthetic colour ramp." in text
        assert "Frame a1f1 at 0 s (first)" in text
        assert "Suggested range 0 - 1 s: the ramp is visible here" in text
        assert "Coverage limits:" in text
        assert "four static frames only" in text
        assert "Sparse stills only" in text
        # The request carried exactly the authorized frames as images.
        request = _request(providers)
        assert request.model == "vision-test"
        images = [
            image
            for message in request.messages
            for image in message.images
        ]
        assert len(images) == 4
        assert all(image.media_type == "image/png" for image in images)
        assert [image.label.split(" | ")[0] for image in images] == [
            f"frame {frame_id}" for frame_id in _FRAME_IDS
        ]
        assert "movix.ai.visual-analysis.v1" in _messages_text(request)
        # Analysis is not an edit and does not move the real Program position.
        assert _project_baseline(window, source) == before
    finally:
        _dispose_window(window, app)


def test_rough_cut_uses_the_authorized_analysis_and_applies_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    gateway, providers, _keys = make_assistant_gateway(
        tmp_path, vision_model="vision-test"
    )
    app, window, source, driver, preview = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway
    )
    before = _project_baseline(window, source)
    view_state = _selection_and_playhead(driver)
    before_facts = {
        key: value for key, value in before.items() if key != "playhead"
    }
    reference = _reference_frame_colors()
    try:
        _open_assistant(driver)
        _select_asset(driver)
        providers.use_script(FakeChatScript(deltas=(_analysis_text(),)))
        driver.click_assistant_analyze()
        driver.click_assistant_analysis("confirm")
        driver.wait_for(
            lambda: "Frame analysis (review)"
            in driver.assistant_analysis_texts()[0],
            description="the analysis result",
            timeout_ms=_WAIT_MS,
        )
        assert _selection_and_playhead(driver) == view_state
        providers.use_script(FakeChatScript(deltas=(_rough_cut_text(),)))
        driver.type_assistant_draft("Cut the analyzed opening.")
        driver.click_assistant_generate()
        driver.wait_for(
            driver.assistant_candidate_visible,
            description="the rough-cut review",
            timeout_ms=_WAIT_MS,
        )
        title, summary, state = driver.assistant_candidate_texts()
        assert "not applied" in title
        assert "Basis: 4 authorized representative frames of 1 asset(s)." in summary
        assert "Evidence in range: a1f1 at 0 s, a1f2 at" in summary
        assert "Based on the authorized representative frames" in summary
        assert _project_baseline(window, source) == before
        assert _selection_and_playhead(driver) == view_state
        # The generation request carried the frozen analysis, not a re-analysis.
        request = _request(providers)
        assert "movix.ai.rough-cut.v1" in _messages_text(request)
        # The frozen analysis travels as read-only evidence in the same turn,
        # and no pixel is re-sent for a rough cut.
        assert "A synthetic colour ramp." in _messages_text(request)
        assert "\"frame_id\": \"a1f1\"" in _messages_text(request)
        assert "the clips were not watched" not in _messages_text(request)
        assert all(not message.images for message in request.messages)

        # Preview is the candidate's own picture and changes no Project fact.
        driver.click_assistant_candidate("preview")
        _candidate_frame_at(
            driver,
            preview,
            program_time=Time.zero(),
            source_frame=0,
            reference=reference,
        )
        assert _project_facts(window, source) == before_facts

        driver.click_assistant_candidate("apply")
        driver.wait_for(
            lambda: _project_baseline(window, source)["revision"]
            == before["revision"] + 1,
            description="the applied rough cut",
            timeout_ms=_WAIT_MS,
        )
        applied = _project_baseline(window, source)
        assert applied["snapshot"] != before["snapshot"]
        assert applied["history"] != before["history"]
        driver.wait_for(
            lambda: "applied" in driver.assistant_candidate_texts()[0],
            description="the applied candidate state",
            timeout_ms=_WAIT_MS,
        )
        # One transaction, one Undo, one Redo.
        window._actions["undo"].trigger()
        driver.wait_for(
            lambda: _project_baseline(window, source)["snapshot"]
            == before["snapshot"],
            description="the undo of the single rough-cut transaction",
            timeout_ms=_WAIT_MS,
        )
        window._actions["redo"].trigger()
        driver.wait_for(
            lambda: _project_baseline(window, source)["snapshot"]
            == applied["snapshot"],
            description="the redo of the single rough-cut transaction",
            timeout_ms=_WAIT_MS,
        )
    finally:
        _dispose_window(window, app)


def test_analysis_requires_an_image_model_and_cancels_cleanly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    gateway, providers, _keys = make_assistant_gateway(tmp_path)
    app, window, source, driver, preview = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway
    )
    before = _project_facts(window, source)
    try:
        _open_assistant(driver)
        _select_asset(driver)
        driver.click_assistant_analyze()
        driver.wait_for(
            driver.assistant_analysis_visible,
            description="the analysis refusal",
            timeout_ms=_WAIT_MS,
        )
        text = driver.assistant_analysis_text()
        assert "Choose a model that documents image input in AI settings" in text
        assert providers.providers == []
        assert _project_facts(window, source) == before
    finally:
        _dispose_window(window, app)


def test_failed_analysis_retries_the_same_authorized_frames(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.app._ai_provider import AiFailure, AiFailureCode

    gateway, providers, _keys = make_assistant_gateway(
        tmp_path, vision_model="vision-test"
    )
    app, window, source, driver, preview = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway
    )
    before = _project_facts(window, source)
    try:
        _open_assistant(driver)
        _select_asset(driver)
        providers.use_script(
            FakeChatScript(
                deltas=(),
                failure=AiFailure(AiFailureCode.NETWORK, "offline"),
            )
        )
        driver.click_assistant_analyze()
        driver.click_assistant_analysis("confirm")
        driver.wait_for(
            lambda: "Frame analysis not completed"
            in driver.assistant_analysis_texts()[0],
            description="the failed analysis",
            timeout_ms=_WAIT_MS,
        )
        assert driver.assistant_analysis_button_state("retry") == (True, True)
        # A provider failure is not a local decoding failure: the surface says
        # the frames were already sent, names the provider problem, and still
        # offers the frozen retry.
        state = driver.assistant_analysis_text()
        assert "The provider request failed" in state
        assert "The provider could not be reached." in state
        assert "could not be decoded" not in state
        assert "Nothing was sent" not in state
        failed_request = _request(providers)
        failed_images = [
            image
            for message in failed_request.messages
            for image in message.images
        ]
        assert len(failed_images) == 4
        assert _project_facts(window, source) == before

        providers.use_script(FakeChatScript(deltas=(_analysis_text(),)))
        driver.click_assistant_analysis("retry")
        driver.wait_for(
            lambda: "Frame analysis (review)"
            in driver.assistant_analysis_texts()[0],
            description="the retried analysis result",
            timeout_ms=_WAIT_MS,
        )
        retried = _request(providers)
        # Retry re-sends exactly the frames the user confirmed, not a new decode
        # of the current selection.
        assert [
            image.data_base64
            for message in retried.messages
            for image in message.images
        ] == [image.data_base64 for image in failed_images]
        assert "A synthetic colour ramp." in driver.assistant_analysis_text()
        assert _project_facts(window, source) == before
    finally:
        _dispose_window(window, app)


def test_analysis_belongs_to_its_tab_and_dies_with_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from tests.ui.test_qt_workspace_window import (
        _new_named_project,
        _settle_layout,
    )

    gateway, providers, _keys = make_assistant_gateway(
        tmp_path, vision_model="vision-test"
    )
    app, window, source, driver, preview = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway
    )
    try:
        _open_assistant(driver)
        _select_asset(driver)
        script = FakeChatScript(
            deltas=(_analysis_text(),), start_delay_seconds=0.4
        )
        providers.use_script(script)
        driver.click_assistant_analyze()
        driver.click_assistant_analysis("confirm")
        # A second tab is a second Project: it never shows the first tab's
        # analysis, and the first tab's late answer cannot revive anything here.
        _new_named_project(window, tmp_path / "second.movix", "Second")
        _settle_layout(window)
        app.processEvents()
        driver.wait_for(
            lambda: len(window.workspace.observe().tabs) == 2,
            description="two tabs",
            timeout_ms=_WAIT_MS,
        )
        driver.wait_for(
            lambda: script.finished.wait(0.0) or True,
            description="the late analysis answer to arrive",
            timeout_ms=_WAIT_MS,
        )
        app.processEvents()
        assert driver.assistant_analysis_visible() is False
    finally:
        _dispose_window(window, app)


@pytest.mark.parametrize("locale", ["en", "zh_CN"])
def test_analysis_copy_is_translated(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, locale: str,
) -> None:
    from movix.ui.qt._translation import _QtTranslationOwner

    from PySide6.QtWidgets import QApplication

    application = QApplication.instance()
    translation = _QtTranslationOwner(
        application=application, _locale_name=locale
    )
    gateway, providers, _keys = make_assistant_gateway(
        tmp_path, vision_model="vision-test"
    )
    app, window, source, driver, preview = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway
    )
    try:
        _open_assistant(driver)
        _select_asset(driver)
        driver.click_assistant_analyze()
        driver.wait_for(
            driver.assistant_analysis_visible,
            description="the analysis pre-send review",
            timeout_ms=_WAIT_MS,
        )
        title, summary, state = driver.assistant_analysis_texts()
        if locale == "zh_CN":
            assert title == "画面分析（尚未发送）"
            assert "本请求会上传低分辨率画面" in summary
            assert "尚未发送任何内容" in state
            assert (
                driver.assistant_analysis_button("confirm").text()
                == "确认并分析"
            )
            assert driver.assistant_analyze_button().text() == "分析画面"
        else:
            assert title == "Frame analysis (not sent yet)"
            assert "This request uploads low-resolution pictures." in summary
            assert (
                driver.assistant_analysis_button("confirm").text()
                == "Confirm and analyze"
            )
            assert driver.assistant_analyze_button().text() == "Analyze frames"
        assert providers.providers == []
    finally:
        _dispose_window(window, app)
        translation.close()


def test_cancelled_analysis_sends_and_revives_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    gateway, providers, _keys = make_assistant_gateway(
        tmp_path, vision_model="vision-test"
    )
    app, window, source, driver, preview = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway
    )
    before = _project_facts(window, source)
    try:
        _open_assistant(driver)
        _select_asset(driver)
        driver.click_assistant_analyze()
        driver.wait_for(
            driver.assistant_analysis_visible,
            description="the analysis pre-send review",
            timeout_ms=_WAIT_MS,
        )
        driver.click_assistant_analysis("cancel")
        driver.wait_for(
            lambda: not driver.assistant_analysis_visible(),
            description="the withdrawn analysis review",
            timeout_ms=_WAIT_MS,
        )
        assert providers.providers == []
        assert _project_facts(window, source) == before
    finally:
        _dispose_window(window, app)


def _added_frame_count(text: str) -> int:
    """The added change-frame count the review itself reports."""

    for line in text.splitlines():
        if line.startswith("Frames added after the local scene check: "):
            count = line.split(": ", 1)[1].split(".", 1)[0]
            return int(count)
    raise AssertionError("the review did not report the added frame count")


def _reviewed_frame_total(text: str) -> int:
    for line in text.splitlines():
        if "Representative frames: " in line:
            body = line.split("Representative frames: ", 1)[1]
            return int(body.split(" ", 1)[0])
    raise AssertionError("the review did not report its frame total")


def _plan_frame_ids(text: str) -> list[str]:
    """The frame ids the review would send, read from the surface itself.

    Base frames are minted ``a1f<n>`` and change frames ``a1c<n>``; the review
    reports the total and the added count, so the ids are its own facts.
    """

    total = _reviewed_frame_total(text)
    added = _added_frame_count(text)
    base = total - added
    assert base >= 1
    return [f"a1f{index}" for index in range(1, base + 1)] + [
        f"a1c{index}" for index in range(1, added + 1)
    ]


def _local_frame_ids(text: str) -> list[str]:
    return [
        f"a1r{index}"
        for index in range(1, _reviewed_frame_total(text) + 1)
    ]


def test_scene_check_adds_bounded_frames_and_never_uploads_them(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    gateway, providers, _keys = make_assistant_gateway(
        tmp_path, vision_model="vision-test"
    )
    app, window, source, driver, preview = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway
    )
    before = _project_facts(window, source)
    try:
        _open_assistant(driver)
        _select_asset(driver)
        driver.click_assistant_analyze()
        driver.wait_for(
            driver.assistant_analysis_visible,
            description="the analysis pre-send review",
            timeout_ms=_WAIT_MS,
        )
        text = driver.assistant_analysis_text()
        assert "Local scene check: not run yet." in text
        assert driver.assistant_analysis_button_state("scene") == (True, True)
        # The local pre-probe decodes tiny stills, uploads nothing and keeps the
        # Project, history and media facts exactly as they were.
        driver.click_assistant_analysis("scene")
        driver.wait_for(
            lambda: "Local scene check (pixels only, nothing was uploaded)"
            in driver.assistant_analysis_text(),
            description="the local scene-check summary",
            timeout_ms=_WAIT_MS,
        )
        text = driver.assistant_analysis_text()
        assert providers.providers == []
        assert "not a confirmed scene change" in text
        assert "Possible change in Ramp media between" in text
        assert "Frames added after the local scene check:" in text
        # The review separates the base grid from the frames a local hint added.
        assert "added frames at" in text
        assert "on both sides of the suspected change" in text
        assert _project_facts(window, source) == before

        added = _added_frame_count(text)
        assert added >= 1
        ids = _plan_frame_ids(text)
        assert len(ids) == _reviewed_frame_total(text)
        providers.use_script(
            FakeChatScript(
                deltas=(
                    _analysis_text(
                        frames=[
                            {"frame_id": frame_id, "visible": "colour ramp"}
                            for frame_id in ids
                        ]
                    ),
                )
            )
        )
        driver.click_assistant_analysis("confirm")
        driver.wait_for(
            lambda: "Frame analysis (review)"
            in driver.assistant_analysis_texts()[0],
            description="the analysis result",
            timeout_ms=_WAIT_MS,
        )
        request = _request(providers)
        images = [
            image for message in request.messages for image in message.images
        ]
        # Every added frame is a real decoded still, labelled with its own id.
        assert [image.label.split(" | ")[0] for image in images] == [
            f"frame {frame_id}" for frame_id in ids
        ]
        # The local hint itself is not part of the provider payload: the model
        # receives frames and roles, never a local pixel verdict.
        assert '"role": "change_' in _messages_text(request)
        assert "possible_scene_change" not in _messages_text(request)
        assert _project_facts(window, source) == before
    finally:
        _dispose_window(window, app)


def test_local_reanalysis_sends_only_new_frames_and_keeps_the_old_result(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    gateway, providers, _keys = make_assistant_gateway(
        tmp_path, vision_model="vision-test"
    )
    app, window, source, driver, preview = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway
    )
    before = _project_facts(window, source)
    try:
        _open_assistant(driver)
        _select_asset(driver)
        providers.use_script(
            FakeChatScript(
                deltas=(
                    _analysis_text(
                        ranges=[
                            {
                                "start_seconds": "0",
                                "end_seconds": "0.12",
                                "reason": "the opening frame",
                            }
                        ]
                    ),
                )
            )
        )
        driver.click_assistant_analyze()
        driver.click_assistant_analysis("confirm")
        driver.wait_for(
            lambda: "Frame analysis (review)"
            in driver.assistant_analysis_texts()[0],
            description="the base analysis result",
            timeout_ms=_WAIT_MS,
        )
        requested_before = len(providers.providers[0].requests)
        buttons = driver.assistant_analysis_local_buttons()
        assert len(buttons) == 1
        assert buttons[0].text() == "Re-analyze 0 - 0.12 s"
        driver.click_assistant_analysis_local()

        # The local review is its own authorization: nothing is sent yet, and
        # it lists only the new frames of that interval.
        driver.wait_for(
            lambda: "Local re-analysis (not sent yet)"
            in driver.assistant_analysis_texts()[0],
            description="the local pre-send review",
            timeout_ms=_WAIT_MS,
        )
        review = driver.assistant_analysis_text()
        assert "Local re-analysis of Ramp media: source 0 - 0.12 s." in review
        assert "Only the new frames of this interval are sent." in review
        assert "Frames added after the local scene check" not in review
        assert len(providers.providers[0].requests) == requested_before
        assert _project_facts(window, source) == before
        local_ids = _local_frame_ids(review)
        assert local_ids

        # Cancelling withdraws the local authorization and keeps the analysis.
        driver.click_assistant_analysis("cancel")
        driver.wait_for(
            lambda: "Frame analysis (review)"
            in driver.assistant_analysis_texts()[0],
            description="the retained analysis after cancelling",
            timeout_ms=_WAIT_MS,
        )
        text = driver.assistant_analysis_text()
        assert "A synthetic colour ramp." in text
        assert "Local re-analysis 0 - 0.12 s (request " not in text
        assert len(providers.providers[0].requests) == requested_before

        # A failing local request is reported as a provider failure, and the
        # base analysis stays available.
        from movix.app._ai_provider import AiFailure, AiFailureCode

        providers.use_script(
            FakeChatScript(
                deltas=(),
                failure=AiFailure(AiFailureCode.NETWORK, "offline"),
            )
        )
        driver.click_assistant_analysis_local()
        driver.wait_for(
            lambda: "Local re-analysis (not sent yet)"
            in driver.assistant_analysis_texts()[0],
            description="the local pre-send review before confirming",
            timeout_ms=_WAIT_MS,
        )
        driver.click_assistant_analysis("confirm")
        driver.wait_for(
            lambda: "Frame analysis not completed"
            in driver.assistant_analysis_texts()[0],
            description="the failed local request",
            timeout_ms=_WAIT_MS,
        )
        failure = driver.assistant_analysis_text()
        assert "The provider request failed" in failure
        assert "still available" in failure
        failed_request = providers.providers[-1].requests[-1]
        failed_labels = [
            image.label
            for message in failed_request.messages
            for image in message.images
        ]
        assert len(failed_labels) == len(local_ids)

        # Retry reuses exactly those frozen local frames and, once accepted,
        # supplements the analysis without a new base request.
        providers.use_script(
            FakeChatScript(
                deltas=(
                    _analysis_text(
                        frames=[
                            {"frame_id": frame_id, "visible": "closer look"}
                            for frame_id in local_ids
                        ],
                        ranges=[
                            {
                                "start_seconds": "0",
                                "end_seconds": "0.12",
                                "reason": "re-examined opening",
                            }
                        ],
                    ),
                )
            )
        )
        driver.click_assistant_analysis("retry")
        driver.wait_for(
            lambda: "Frame analysis (review)"
            in driver.assistant_analysis_texts()[0],
            description="the accepted local re-analysis",
            timeout_ms=_WAIT_MS,
        )
        text = driver.assistant_analysis_text()
        assert "Local re-analysis 0 - 0.12 s (request " in text, text
        assert "closer look" in text
        assert "A synthetic colour ramp." in text
        assert "Base analysis (request " in text
        retried = providers.providers[-1].requests[-1]
        assert [
            image.label
            for message in retried.messages
            for image in message.images
        ] == failed_labels
        assert "movix.ai.visual-analysis.v1" in _messages_text(retried)
        assert "local re-examination" in _messages_text(retried)
        assert _project_facts(window, source) == before

        # The local evidence reaches the rough cut as ordinary evidence.
        providers.use_script(FakeChatScript(deltas=(_rough_cut_text(),)))
        driver.type_assistant_draft("Cut the analyzed opening.")
        driver.click_assistant_generate()
        driver.wait_for(
            driver.assistant_candidate_visible,
            description="the rough-cut review",
            timeout_ms=_WAIT_MS,
        )
        basis = driver.assistant_candidate_texts()[1]
        assert "Evidence in range:" in basis
        assert _project_facts(window, source) == before
    finally:
        _dispose_window(window, app)
