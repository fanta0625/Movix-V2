"""One confirmed long-form task over real decoded media.

The provider is the only fake. Media decoding, the candidate validator, the
Program preview stack and the one editing transaction are production code. The
fixture's highlight is deliberately inside a window that the single coarse
sample does not cover, so the test proves the closer look really inspects the
chosen window instead of reusing the coarse frame.
"""

from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path
from typing import Callable

import pytest

pytestmark = pytest.mark.skipif(
    not (
        importlib.util.find_spec("PySide6") is not None
        and importlib.util.find_spec("av") is not None
    ),
    reason="PySide6 and PyAV are required for the decoded long-form path",
)

from movix.app._ai_provider import (  # noqa: E402
    AiChatRequest,
    AiChatRole,
    AiStreamEvent,
    AiStreamEventKind,
)
from tests.ui.support.semantic import WorkspaceDriver  # noqa: E402
from tests.ui.test_qt_workspace_assistant_candidate_media_semantic import (  # noqa: E402
    _ASSET_ID,
    _STREAM_ID,
    _open_workspace,
)
from tests.ui.test_qt_workspace_assistant_candidate_semantic import (  # noqa: F401
    _assistant_ai_scope,
    _project_baseline,
    _workspace_layout_preferences_scope,
)
from tests.ui.test_qt_workspace_assistant_edit_task_media_semantic import (  # noqa: E402
    _open_assistant,
)
from tests.ui.test_qt_workspace_window import _dispose_window  # noqa: E402

_WAIT_MS = 40_000
_WINDOW_START = "0"
_WINDOW_END = "0.4"


def _system_text(request: AiChatRequest) -> str:
    return "\n".join(
        message.content
        for message in request.messages
        if message.role is AiChatRole.SYSTEM
    )


def _images(request: AiChatRequest) -> list[object]:
    return [
        image
        for message in request.messages
        for image in message.images
    ]


def _frames(request: AiChatRequest) -> tuple[str, ...]:
    return tuple(
        re.findall(r'"frame_id": "([^"]+)"', _system_text(request))
    )


def _times(request: AiChatRequest) -> tuple[str, ...]:
    return tuple(
        re.findall(r'"source_seconds": "([^"]+)"', _system_text(request))
    )


def _fence(document: object) -> str:
    return "Here it is.\n\n```json\n" + json.dumps(document) + "\n```"


def _longform_reply(request: AiChatRequest, schema: str) -> str:
    frames = [
        {"frame_id": frame_id, "visible": "colour ramp evidence"}
        for frame_id in _frames(request)
    ]
    windows = [
        {
            "asset_id": _ASSET_ID,
            "stream_id": _STREAM_ID,
            "start_seconds": _WINDOW_START,
            "end_seconds": _WINDOW_END,
            "relevance": "the ramp is visible here",
            "uncertainty": "a still cannot prove motion or sound",
            "frame_ids": [_frames(request)[0]] if _frames(request) else [],
        }
    ]
    return _fence(
        {
            "schema": schema,
            "frames": frames,
            "windows": windows,
            "limits": ["sparse static samples"],
        }
    )


def _plan_reply() -> str:
    return _fence(
        {
            "schema": "movix.ai.rough-cut.v1",
            "segments": [
                {
                    "asset_id": _ASSET_ID,
                    "stream_id": _STREAM_ID,
                    "source_in_seconds": _WINDOW_START,
                    "source_out_seconds": _WINDOW_END,
                    "audio": "silent",
                    "note": "the window the closer look inspected",
                }
            ],
            "assumptions": [],
            "unsupported": [],
        }
    )


class _LongformProvider:
    def __init__(self, requests: list[AiChatRequest]) -> None:
        self._requests = requests

    def stream(
        self,
        request: AiChatRequest,
        *,
        emit: Callable[[AiStreamEvent], None],
        is_cancelled: Callable[[], bool],
    ) -> None:
        self._requests.append(request)
        system = _system_text(request)
        if "movix.ai.longform-coarse.v1" in system:
            text = _longform_reply(request, "movix.ai.longform-coarse.v1")
        elif "movix.ai.longform-detail.v1" in system:
            text = _longform_reply(request, "movix.ai.longform-detail.v1")
        else:
            text = _plan_reply()
        emit(
            AiStreamEvent(
                AiStreamEventKind.TEXT_DELTA,
                request.request_id,
                text=text,
            )
        )
        emit(
            AiStreamEvent(
                AiStreamEventKind.REQUEST_FINISHED,
                request.request_id,
                status="finished",
            )
        )

    def probe(self, *, timeout_seconds: float) -> None:
        raise AssertionError("the task never probes the gateway")


class _Providers:
    def __init__(self) -> None:
        self.requests: list[AiChatRequest] = []

    def factory(self, config, api_key):
        return _LongformProvider(self.requests)


def _gateway(tmp_path: Path):
    from tests.ui.support.assistant_ai_fakes import make_assistant_gateway

    providers = _Providers()
    gateway, _owner, keys = make_assistant_gateway(
        tmp_path, providers=providers, vision_model="vision-test"
    )
    return gateway, providers.requests, keys


def test_longform_review_scan_closer_look_and_single_write(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    gateway, requests, _keys = _gateway(tmp_path)
    app, window, source, driver, _preview = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway
    )
    session = window.workspace.get_project_session(
        tab_id=window._current_runtime().tab_id,
        session_id=window._current_runtime().session_id,
    )
    before = _project_baseline(window, source)
    try:
        _open_assistant(driver)
        driver.select_assistant_mode("edit")
        driver.select_assistant_asset_scope("project")
        driver.type_assistant_draft("Cut the visible ramp into a short clip.")
        driver.click_assistant_send()
        driver.wait_for(
            driver.assistant_edit_task_visible,
            description="the edit-task review",
            timeout_ms=_WAIT_MS,
        )
        assert requests == []
        assert _project_baseline(window, source) == before

        driver.click_assistant_edit_longform()
        assert driver.assistant_edit_longform_checked()
        summary = driver.assistant_edit_task_texts()[1]
        assert "Long-form scan" in summary
        assert "hard limits" in summary
        assert (
            "This request uploads low-resolution pictures"
            in driver.assistant_edit_task_text()
        )
        driver.click_assistant_edit_task("start")
        driver.wait_for(
            lambda: session.observe().editing.history.entry_count == 1,
            description="the written long-form cut",
            timeout_ms=_WAIT_MS,
        )
        assert len(requests) == 3
        coarse, detail, generation = requests
        assert "movix.ai.longform-coarse.v1" in _system_text(coarse)
        assert "movix.ai.longform-detail.v1" in _system_text(detail)
        assert "movix.ai.rough-cut.v1" in _system_text(generation)
        assert len(_images(coarse)) == 1
        assert len(_images(detail)) == 4
        assert _images(generation) == []
        # The coarse sample is the chunk tail; the closer look inspects the
        # chosen 0..0.4 s window instead, including times the coarse step did
        # not send. The written Cut uses that same window.
        assert "1.96" in _times(coarse)
        assert "0" in _times(detail)
        assert "0.12" in _times(detail)
        assert not set(_times(coarse)) & set(_times(detail))
        texts = driver.assistant_edit_task_text()
        assert "one undo" in texts.lower() or "one Undo" in texts
        history = session.observe().editing.history
        assert history.entry_count == 1
        assert history.next_undo is not None
        driver.timeline().click_undo()
        driver.wait_for(
            lambda: session.observe().editing.history.cursor == 0,
            description="one Undo removing the whole batch",
            timeout_ms=_WAIT_MS,
        )
        driver.timeline().click_redo()
        driver.wait_for(
            lambda: session.observe().editing.history.cursor == 1,
            description="one Redo restoring the whole batch",
            timeout_ms=_WAIT_MS,
        )
    finally:
        _dispose_window(window, app)


class _HoldingProvider:
    """A provider that deliberately never finishes the coarse request."""

    def __init__(self, holders: list[tuple[object, object]]) -> None:
        self.holders = holders

    def stream(self, request, *, emit, is_cancelled) -> None:
        self.holders.append((request, emit))

    def probe(self, *, timeout_seconds: float) -> None:
        raise AssertionError("the task never probes the gateway")


class _HoldingProviders:
    def __init__(self) -> None:
        self.holders: list[tuple[object, object]] = []

    def factory(self, config, api_key):
        return _HoldingProvider(self.holders)


def test_stop_withdraws_the_scan_and_a_late_answer_writes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from tests.ui.support.assistant_ai_fakes import make_assistant_gateway

    providers = _HoldingProviders()
    gateway, _owner, _keys = make_assistant_gateway(
        tmp_path, providers=providers, vision_model="vision-test"
    )
    app, window, source, driver, _preview = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway
    )
    session = window.workspace.get_project_session(
        tab_id=window._current_runtime().tab_id,
        session_id=window._current_runtime().session_id,
    )
    try:
        _open_assistant(driver)
        driver.select_assistant_mode("edit")
        driver.select_assistant_asset_scope("project")
        driver.type_assistant_draft("Cut the visible ramp.")
        driver.click_assistant_send()
        driver.wait_for(
            driver.assistant_edit_task_visible,
            description="the edit-task review",
            timeout_ms=_WAIT_MS,
        )
        driver.click_assistant_edit_longform()
        driver.click_assistant_edit_task("start")
        driver.wait_for(
            lambda: len(providers.holders) == 1,
            description="the coarse request in flight",
            timeout_ms=_WAIT_MS,
        )
        driver.click_assistant_edit_task("cancel")
        driver.wait_for(
            lambda: "cancelled" in driver.assistant_edit_task_text().lower(),
            description="the withdrawn task",
            timeout_ms=_WAIT_MS,
        )
        assert session.observe().editing.history.entry_count == 0
        request, emit = providers.holders[0]
        emit(
            AiStreamEvent(
                AiStreamEventKind.TEXT_DELTA,
                request.request_id,
                text=_longform_reply(request, "movix.ai.longform-coarse.v1"),
            )
        )
        emit(
            AiStreamEvent(
                AiStreamEventKind.REQUEST_FINISHED,
                request.request_id,
                status="finished",
            )
        )
        driver.process_events()
        driver.process_events()
        assert session.observe().editing.history.entry_count == 0
        assert len(providers.holders) == 1
    finally:
        _dispose_window(window, app)


class _RejectingCandidateProvider(_LongformProvider):
    """Coarse and detail succeed, but the final cut is outside the window."""

    def stream(self, request, *, emit, is_cancelled) -> None:
        self._requests.append(request)
        system = _system_text(request)
        if "movix.ai.longform-coarse.v1" in system:
            text = _longform_reply(request, "movix.ai.longform-coarse.v1")
        elif "movix.ai.longform-detail.v1" in system:
            text = _longform_reply(request, "movix.ai.longform-detail.v1")
        else:
            text = _fence(
                {
                    "schema": "movix.ai.rough-cut.v1",
                    "segments": [
                        {
                            "asset_id": _ASSET_ID,
                            "stream_id": _STREAM_ID,
                            "source_in_seconds": "1",
                            "source_out_seconds": "1.4",
                            "audio": "silent",
                        }
                    ],
                    "assumptions": [],
                    "unsupported": [],
                }
            )
        emit(
            AiStreamEvent(
                AiStreamEventKind.TEXT_DELTA,
                request.request_id,
                text=text,
            )
        )
        emit(
            AiStreamEvent(
                AiStreamEventKind.REQUEST_FINISHED,
                request.request_id,
                status="finished",
            )
        )


class _RejectingProviders:
    def __init__(self) -> None:
        self.requests: list[AiChatRequest] = []

    def factory(self, config, api_key):
        return _RejectingCandidateProvider(self.requests)


def test_uninspected_cut_is_rejected_before_apply_with_zero_side_effects(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from tests.ui.support.assistant_ai_fakes import make_assistant_gateway

    providers = _RejectingProviders()
    gateway, _owner, _keys = make_assistant_gateway(
        tmp_path, providers=providers, vision_model="vision-test"
    )
    app, window, source, driver, _preview = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway
    )
    session = window.workspace.get_project_session(
        tab_id=window._current_runtime().tab_id,
        session_id=window._current_runtime().session_id,
    )
    before = _project_baseline(window, source)
    try:
        _open_assistant(driver)
        driver.select_assistant_mode("edit")
        driver.select_assistant_asset_scope("project")
        driver.type_assistant_draft("Cut the visible ramp.")
        driver.click_assistant_send()
        driver.wait_for(
            driver.assistant_edit_task_visible,
            description="the edit-task review",
            timeout_ms=_WAIT_MS,
        )
        driver.click_assistant_edit_longform()
        driver.click_assistant_edit_task("start")
        driver.wait_for(
            lambda: len(providers.requests) == 3,
            description="the final generation request",
            timeout_ms=_WAIT_MS,
        )
        driver.wait_for(
            lambda: "outside the inspected windows"
            in driver.assistant_edit_task_text(),
            description="the local inspection refusal",
            timeout_ms=_WAIT_MS,
        )
        assert session.observe().editing.history.entry_count == 0
        assert _project_baseline(window, source) == before
        assert len(providers.requests) == 3
    finally:
        _dispose_window(window, app)
