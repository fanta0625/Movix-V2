"""Image-input requests on the provider boundary and in the conversation runtime.

These tests pin three things that must not drift:

* the vision model is a separate, explicit setting of the same configuration
  owner, and a request carrying images names it (never a silent model swap);
* the adapter sends images as protocol image content parts with a ``data:`` URL
  and the application label next to each one, never as ordinary chat text;
* the conversation runtime attaches the authorized frames to the request's own
  user turn only, so conversation history cannot re-send pixels.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from movix.app._ai_conversation import AiConversationOwner
from movix.app._ai_provider import (
    AiAuthMode,
    AiChatMessage,
    AiChatRequest,
    AiChatRole,
    AiFailureCode,
    AiImageContent,
    AiProviderConfig,
    AiProviderConfigError,
    AiProviderConfigErrorCode,
    AiProviderGateway,
    AiProviderKind,
    AiProviderSettingsStore,
    AiStreamEvent,
    AiStreamEventKind,
    ApiKeyChatProvider,
    parse_provider_config,
    provider_config_payload,
)
from movix.app._ai_provider_fakes import (
    FakeChatScript,
    FakeHttpResponse,
    FakeHttpTransport,
    sse_delta,
    sse_done,
)
from movix.app._ai_visual_analysis import (
    AiVisualContext,
    build_visual_context,
)

from tests.app.test_ai_visual_analysis import (  # noqa: F401 - reuse fixtures
    _FakeObserver,
    _collect,
    _plan,
    _samples,
    _snapshot,
)
from tests.ui.support.assistant_ai_fakes import (
    MemoryApiKeyStore,
    assistant_config,
)

_SECRET = "sk-live-0123456789abcdef"


def _config(**kwargs) -> AiProviderConfig:
    values = {
        "provider": AiProviderKind.API_KEY,
        "auth_mode": AiAuthMode.API_KEY,
        "model": "chat-model",
        "endpoint": "https://api.example.com/v1",
    }
    values.update(kwargs)
    return AiProviderConfig(**values)


def _image() -> AiImageContent:
    return AiImageContent(
        label="frame a1f1 | asset asset-1 | stream stream-v | source_seconds 1",
        media_type="image/png",
        data_base64="aGVsbG8=",
        detail="low",
    )


def test_config_validates_and_persists_the_image_model(tmp_path: Path) -> None:
    config = _config(vision_model=" vision-model ")
    assert config.validated().vision_model == "vision-model"
    with pytest.raises(AiProviderConfigError) as error:
        _config(vision_model="two words").validated()
    assert error.value.code is AiProviderConfigErrorCode.INVALID_VISION_MODEL
    # The credential target does not move when only the image model changes.
    store = AiProviderSettingsStore(tmp_path / "ai")
    validated = config.validated()
    store.save(validated)
    assert store.load() == validated
    document = json.loads(
        (tmp_path / "ai" / "provider.json").read_text(encoding="utf-8")
    )
    assert document["vision_model"] == "vision-model"
    assert provider_config_payload(validated)["vision_model"] == "vision-model"
    assert parse_provider_config({**document, "vision_model": 5}) is None


def _status(tmp_path: Path, **kwargs):
    gateway = AiProviderGateway(
        settings_store=AiProviderSettingsStore(tmp_path / "ai"),
        api_key_store=MemoryApiKeyStore(),
    )
    config = assistant_config(**kwargs)
    gateway.save_settings(config, api_key=_SECRET)
    return gateway.status()


def test_status_reports_whether_image_input_is_configured(
    tmp_path: Path,
) -> None:
    without = _status(tmp_path / "a", vision_model="")
    assert without.ready is True
    assert without.vision_ready is False
    assert without.vision_problem is AiFailureCode.VISION_NOT_CONFIGURED
    with_vision = _status(tmp_path / "b", vision_model="vision-model")
    assert with_vision.vision_ready is True
    assert with_vision.vision_problem is None


def test_adapter_sends_images_as_protocol_content_parts() -> None:
    transport = FakeHttpTransport(
        (FakeHttpResponse(lines=(sse_delta("ok"), sse_done())),)
    )
    provider = ApiKeyChatProvider(
        _config(vision_model="vision-model"),
        _SECRET,
        transport=transport,
    )
    request = AiChatRequest(
        request_id="r1",
        messages=(
            AiChatMessage(AiChatRole.SYSTEM, "instructions"),
            AiChatMessage(AiChatRole.USER, "describe", images=(_image(),)),
        ),
        model="vision-model",
    )
    events: list[AiStreamEvent] = []
    provider.stream(
        request, emit=events.append, is_cancelled=lambda: False
    )
    assert events[-1].kind is AiStreamEventKind.REQUEST_FINISHED
    body = json.loads(transport.requests[0].body.decode("utf-8"))
    # The image request names the configured image model, not the chat model.
    assert body["model"] == "vision-model"
    system, user = body["messages"]
    assert system["content"] == "instructions"
    blocks = user["content"]
    assert blocks[0] == {"type": "text", "text": "describe"}
    assert blocks[1] == {"type": "text", "text": _image().label}
    assert blocks[2]["type"] == "image_url"
    assert blocks[2]["image_url"]["url"] == "data:image/png;base64,aGVsbG8="
    assert blocks[2]["image_url"]["detail"] == "low"


def test_adapter_keeps_text_only_turns_as_plain_strings() -> None:
    transport = FakeHttpTransport(
        (FakeHttpResponse(lines=(sse_delta("ok"), sse_done())),)
    )
    provider = ApiKeyChatProvider(_config(), _SECRET, transport=transport)
    provider.stream(
        AiChatRequest(
            request_id="r1",
            messages=(AiChatMessage(AiChatRole.USER, "hello"),),
        ),
        emit=lambda _event: None,
        is_cancelled=lambda: False,
    )
    body = json.loads(transport.requests[0].body.decode("utf-8"))
    assert body["messages"] == [{"content": "hello", "role": "user"}]
    assert body["model"] == "chat-model"


def test_a_request_with_images_must_name_its_model() -> None:
    with pytest.raises(ValueError):
        AiChatRequest(
            request_id="r1",
            messages=(AiChatMessage(AiChatRole.USER, "", images=(_image(),)),),
        )
    with pytest.raises(ValueError):
        AiChatMessage(AiChatRole.ASSISTANT, "", images=(_image(),))
    with pytest.raises(ValueError):
        AiImageContent(label="x", media_type="image/tiff", data_base64="aa")


def _visual_context() -> AiVisualContext:
    plan = _plan()
    return build_visual_context(_samples(plan))


def _gateway(tmp_path: Path, script: FakeChatScript):
    providers: list[FakeChatScript] = [script]
    requests: list[AiChatRequest] = []

    class _Provider:
        def __init__(self, script: FakeChatScript) -> None:
            self._script = script

        def stream(self, request, *, emit, is_cancelled):
            requests.append(request)
            emit(
                AiStreamEvent(
                    AiStreamEventKind.REQUEST_STARTED, request.request_id
                )
            )
            if self._script.failure is not None:
                emit(
                    AiStreamEvent(
                        AiStreamEventKind.REQUEST_FAILED,
                        request.request_id,
                        failure=self._script.failure,
                    )
                )
                return
            for text in self._script.deltas:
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
                )
            )

        def probe(self, *, timeout_seconds: float) -> None:
            return None

    gateway = AiProviderGateway(
        settings_store=AiProviderSettingsStore(tmp_path / "ai"),
        api_key_store=MemoryApiKeyStore(),
        provider_factory=lambda _config, _key: _Provider(providers[0]),
    )
    gateway.save_settings(
        assistant_config(vision_model="vision-model"),
        api_key=_SECRET,
    )
    return gateway, requests


def test_visual_context_sends_images_on_its_own_user_turn(
    tmp_path: Path,
) -> None:
    gateway, requests = _gateway(
        tmp_path, FakeChatScript(deltas=("analysis",))
    )
    owner = AiConversationOwner(
        provider_factory=gateway.create_provider,
        emit=lambda _event: None,
        launcher=lambda run: run(),
    )
    context = _visual_context()
    owner.send(context.user_text, asset_context=context)
    assert len(requests) == 1
    request = requests[0]
    assert request.model == context.model
    system = request.messages[0]
    assert system.role is AiChatRole.SYSTEM
    with_images = [message for message in request.messages if message.images]
    assert len(with_images) == 1
    assert with_images[0].role is AiChatRole.USER
    assert len(with_images[0].images) == context.frame_count
    assert with_images[0].content == context.user_text
    assert context.prompt in system.content
    owner.close()


def test_visual_history_does_not_carry_pixels_into_a_new_request(
    tmp_path: Path,
) -> None:
    gateway, requests = _gateway(tmp_path, FakeChatScript(deltas=("ok",)))
    owner = AiConversationOwner(
        provider_factory=gateway.create_provider,
        emit=lambda _event: None,
        launcher=lambda run: run(),
    )
    context = _visual_context()
    owner.send(context.user_text, asset_context=context)
    # A plain chat message belongs to the empty epoch: it neither carries frames
    # nor inherits the image turn from the analysis epoch.
    owner.send("now chat", asset_context=None)
    plain = requests[1]
    assert plain.model == ""
    assert all(not message.images for message in plain.messages)
    assert all(
        context.prompt not in message.content for message in plain.messages
    )
    owner.close()


def test_visual_retry_resends_the_frozen_frames(tmp_path: Path) -> None:
    gateway, requests = _gateway(
        tmp_path,
        FakeChatScript(
            deltas=(), failure=__import__(
                "movix.app._ai_provider", fromlist=["AiFailure"]
            ).AiFailure(AiFailureCode.NETWORK, "offline"),
        ),
    )
    owner = AiConversationOwner(
        provider_factory=gateway.create_provider,
        emit=lambda _event: None,
        launcher=lambda run: run(),
    )
    context = _visual_context()
    owner.send(context.user_text, asset_context=context)
    assert owner.can_retry is True
    retry_id = owner.retry()
    assert retry_id
    retried = requests[-1]
    assert retried.model == context.model
    with_images = [message for message in retried.messages if message.images]
    assert len(with_images) == 1
    assert [image.data_base64 for image in with_images[0].images] == [
        image.data_base64 for image in context.images
    ]
    owner.close()


def test_sampler_output_is_what_the_visual_context_sends() -> None:
    plan = _plan()
    observer = _FakeObserver()
    emitted = _collect(observer, plan)
    context = build_visual_context(emitted[0])
    assert len(context.images) == len(emitted[0].frames)
    assert all(image.media_type == "image/png" for image in context.images)


def _local_context() -> AiVisualContext:
    """One frozen local re-analysis context of the shared test project."""

    from movix.app._ai_visual_analysis import (
        AiVisualRangeChoice,
        build_local_visual_sampling_plan,
    )
    from movix.core import Time, TimeRange

    plan = _plan()
    local = build_local_visual_sampling_plan(
        parent=plan,
        snapshot=_snapshot(),
        choice=AiVisualRangeChoice(
            asset_id="asset-1",
            asset_name="Camera",
            stream_id="stream-v",
            source_range=TimeRange(Time.seconds(2), Time.seconds(3)),
        ),
    )
    return build_visual_context(_samples(local))


def test_local_request_sends_only_its_own_frozen_frames(tmp_path: Path) -> None:
    gateway, requests = _gateway(tmp_path, FakeChatScript(deltas=("ok",)))
    owner = AiConversationOwner(
        provider_factory=gateway.create_provider,
        emit=lambda _event: None,
        launcher=lambda run: run(),
    )
    base = _visual_context()
    local = _local_context()
    assert local.plan.is_local
    assert local.frame_count < base.frame_count
    owner.send(base.user_text, asset_context=base)
    owner.send(local.user_text, asset_context=local)
    assert len(requests) == 2
    # The local request is a separate epoch: it carries only its own images and
    # none of the base request's frames or prompt.
    request = requests[1]
    assert request.model == local.model
    with_images = [message for message in request.messages if message.images]
    assert len(with_images) == 1
    assert [image.label for image in with_images[0].images] == [
        image.label for image in local.images
    ]
    assert {image.data_base64 for image in with_images[0].images} == {
        image.data_base64 for image in local.images
    }
    # Every sent frame belongs to this request; no base frame is resent.
    assert not (
        {image.label for image in with_images[0].images}
        & {image.label for image in base.images}
    )
    assert "local re-examination" in local.prompt
    owner.close()


def test_local_retry_resends_the_identical_frozen_frames(tmp_path: Path) -> None:
    from movix.app._ai_provider import AiFailure, AiFailureCode

    gateway, requests = _gateway(
        tmp_path,
        FakeChatScript(
            deltas=(), failure=AiFailure(AiFailureCode.NETWORK, "offline")
        ),
    )
    owner = AiConversationOwner(
        provider_factory=gateway.create_provider,
        emit=lambda _event: None,
        launcher=lambda run: run(),
    )
    local = _local_context()
    owner.send(local.user_text, asset_context=local)
    assert owner.can_retry is True
    owner.retry()
    first = [m for m in requests[0].messages if m.images]
    retried = [m for m in requests[1].messages if m.images]
    assert [image.data_base64 for image in retried[0].images] == [
        image.data_base64 for image in first[0].images
    ]
    assert retried[0].content == first[0].content
    owner.close()
