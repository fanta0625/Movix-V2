"""Private AI provider boundary: configuration, adapter and credential seam."""

from __future__ import annotations

import http.server
import json
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from movix.app._ai_credentials import (
    ApiKeyFailure,
    ApiKeyFailureCode,
    ApiKeyStore,
    UnavailableApiKeyStore,
    WindowsDpapiApiKeyStore,
    default_api_key_store,
)
from movix.app._ai_provider import (
    AiAuthMode,
    AiHttpRequest,
    AiChatMessage,
    AiChatRequest,
    AiChatRole,
    AiFailure,
    AiFailureCode,
    AiProviderConfig,
    AiProviderConfigError,
    AiProviderConfigErrorCode,
    AiProviderFailure,
    AiProviderGateway,
    AiProviderKind,
    AiProviderSettingsFailure,
    AiProviderSettingsFailureCode,
    AiProviderSettingsStore,
    AiStreamEvent,
    AiStreamEventKind,
    ApiKeyChatProvider,
    chat_completions_url,
    credential_binding_for,
    parse_provider_config,
    provider_config_payload,
)
from movix.app._ai_provider_fakes import (
    FakeChatProvider,
    FakeChatScript,
    FakeHttpResponse,
    FakeHttpTransport,
    chat_completion_payload,
    provider_failure,
    sse_delta,
    sse_done,
    sse_raw,
    sse_usage,
)


_CONFIG = AiProviderConfig(
    provider=AiProviderKind.API_KEY,
    auth_mode=AiAuthMode.API_KEY,
    model="gpt-test",
    endpoint="https://api.example.com/v1",
)
_SECRET = "sk-live-0123456789abcdef"


class _MemoryApiKeyStore(ApiKeyStore):
    """Test double for the secure store, not a product fallback.

    It mirrors the real record semantics: a stored key is bound to the target
    it was saved for and cannot be loaded for a different one.
    """

    def __init__(self) -> None:
        self.values: dict[str, str] = {}
        self.bindings: dict[str, str] = {}

    def present(self, provider_id: str) -> bool:
        return provider_id in self.values

    def load(self, provider_id: str, *, binding: str) -> str:
        try:
            stored = self.values[provider_id]
        except KeyError:
            raise ApiKeyFailure(
                ApiKeyFailureCode.MISSING,
                "No API key is stored for this provider.",
            ) from None
        if self.bindings.get(provider_id) != binding:
            raise ApiKeyFailure(
                ApiKeyFailureCode.BINDING_MISMATCH,
                "The stored API key belongs to a different endpoint.",
            )
        return stored

    def save(self, provider_id: str, api_key: str, *, binding: str) -> None:
        self.values[provider_id] = api_key
        self.bindings[provider_id] = binding

    def delete(self, provider_id: str) -> None:
        self.values.pop(provider_id, None)
        self.bindings.pop(provider_id, None)


def _request(*messages: AiChatMessage) -> AiChatRequest:
    return AiChatRequest(
        request_id="ai-request-test",
        messages=messages or (AiChatMessage(AiChatRole.USER, "hello"),),
        timeout_seconds=1.0,
    )


def _collect(
    provider: ApiKeyChatProvider,
    request: AiChatRequest,
    *,
    cancelled: list[bool] | None = None,
) -> list[AiStreamEvent]:
    events: list[AiStreamEvent] = []

    def is_cancelled() -> bool:
        return bool(cancelled and cancelled[0])

    provider.stream(request, emit=events.append, is_cancelled=is_cancelled)
    return events


def _gateway(
    tmp_path: Path,
    *,
    keys: ApiKeyStore | None = None,
    fake_factory=None,
) -> AiProviderGateway:
    return AiProviderGateway(
        settings_store=AiProviderSettingsStore(tmp_path / "ai"),
        api_key_store=_MemoryApiKeyStore() if keys is None else keys,
        provider_factory=fake_factory,
    )


# -- configuration ---------------------------------------------------------


def test_provider_config_normalizes_and_rejects_invalid_values() -> None:
    config = AiProviderConfig(
        provider=AiProviderKind.API_KEY,
        auth_mode=AiAuthMode.API_KEY,
        model="  gpt-test  ",
        endpoint=" https://api.example.com/v1/ ",
    )
    validated = config.validated()
    assert validated.model == "gpt-test"
    assert validated.endpoint == "https://api.example.com/v1"
    assert validated.is_complete() is True

    with pytest.raises(AiProviderConfigError) as empty_model:
        AiProviderConfig(
            model="",
            endpoint="https://api.example.com/v1",
        ).validated()
    assert empty_model.value.code is AiProviderConfigErrorCode.INVALID_MODEL

    with pytest.raises(AiProviderConfigError) as spaced_model:
        AiProviderConfig(
            model="two words",
            endpoint="https://api.example.com/v1",
        ).validated()
    assert spaced_model.value.code is AiProviderConfigErrorCode.INVALID_MODEL

    with pytest.raises(AiProviderConfigError) as bad_endpoint:
        AiProviderConfig(
            model="gpt-test",
            endpoint="api.example.com/v1",
        ).validated()
    assert bad_endpoint.value.code is AiProviderConfigErrorCode.INVALID_ENDPOINT

    assert AiProviderConfig().is_complete() is False


def test_provider_config_payload_round_trips_and_is_strict() -> None:
    payload = provider_config_payload(_CONFIG)
    assert payload == {
        "auth_mode": "api_key",
        "endpoint": "https://api.example.com/v1",
        "model": "gpt-test",
        "provider": "api_key",
        "version": 2,
        "vision_model": "",
    }
    assert parse_provider_config(payload) == _CONFIG
    # No secret can be encoded: the payload is built from the closed fields.
    assert set(payload) == {
        "auth_mode",
        "endpoint",
        "model",
        "provider",
        "version",
        "vision_model",
    }
    assert "sk-" not in json.dumps(payload)
    assert parse_provider_config({**payload, "version": 1}) is None
    assert parse_provider_config(
        {
            key: value
            for key, value in payload.items()
            if key != "vision_model"
        }
    ) is None
    assert parse_provider_config({**payload, "api_key": "sk-leak"}) is None
    assert parse_provider_config({**payload, "provider": "codex"}) is None
    assert parse_provider_config("not a document") is None


def test_settings_document_round_trips_and_damaged_documents_read_as_empty(
    tmp_path: Path,
) -> None:
    store = AiProviderSettingsStore(tmp_path / "ai")
    assert store.load() == AiProviderConfig()
    store.save(_CONFIG)
    assert store.load() == _CONFIG
    assert store.path is not None
    document = json.loads(store.path.read_text(encoding="utf-8"))
    assert document == provider_config_payload(_CONFIG)

    store.path.write_text("{not json", encoding="utf-8")
    assert store.load() == AiProviderConfig()
    store.path.write_text(
        json.dumps({**provider_config_payload(_CONFIG), "api_key": "sk"}),
        encoding="utf-8",
    )
    assert store.load() == AiProviderConfig()


def test_settings_store_reports_a_typed_failure_without_a_directory() -> None:
    store = AiProviderSettingsStore(None)
    with pytest.raises(AiProviderSettingsFailure):
        store.save(_CONFIG)


# -- gateway ---------------------------------------------------------------


def test_gateway_status_reports_configuration_and_key_gaps(
    tmp_path: Path,
) -> None:
    keys = _MemoryApiKeyStore()
    gateway = _gateway(tmp_path, keys=keys)
    empty = gateway.status()
    assert empty.ready is False
    assert empty.has_api_key is False
    assert empty.problem is AiFailureCode.NOT_CONFIGURED

    gateway.save_config(_CONFIG)
    missing_key = gateway.status()
    assert missing_key.ready is False
    assert missing_key.problem is AiFailureCode.MISSING_API_KEY

    gateway.save_api_key(_SECRET)
    ready = gateway.status()
    assert ready.ready is True
    assert ready.has_api_key is True
    assert ready.problem is None
    # The key never leaves the store through any projection.
    assert _SECRET not in repr(ready)

    assert gateway.delete_api_key().has_api_key is False
    assert gateway.status().problem is AiFailureCode.MISSING_API_KEY


def test_gateway_creates_the_api_key_adapter_and_never_exposes_the_secret(
    tmp_path: Path,
) -> None:
    keys = _MemoryApiKeyStore()
    transport = FakeHttpTransport()
    gateway = AiProviderGateway(
        settings_store=AiProviderSettingsStore(tmp_path / "ai"),
        api_key_store=keys,
        transport=transport,
    )
    gateway.save_config(_CONFIG)
    with pytest.raises(AiProviderFailure) as missing:
        gateway.create_provider()
    assert missing.value.failure.code is AiFailureCode.MISSING_API_KEY

    gateway.save_api_key(_SECRET)
    provider = gateway.create_provider()
    assert isinstance(provider, ApiKeyChatProvider)
    assert _SECRET not in repr(provider)


def test_gateway_rejects_the_fake_provider_when_it_is_not_installed(
    tmp_path: Path,
) -> None:
    gateway = _gateway(tmp_path)
    gateway.save_config(
        AiProviderConfig(
            provider=AiProviderKind.FAKE,
            model="fake-model",
            endpoint="https://api.example.com/v1",
        )
    )
    with pytest.raises(AiProviderFailure) as unsupported:
        gateway.create_provider()
    assert unsupported.value.failure.code is AiFailureCode.UNSUPPORTED


def test_gateway_uses_the_installed_fake_provider_factory(
    tmp_path: Path,
) -> None:
    gateway = _gateway(
        tmp_path,
        fake_factory=lambda _config, _key: FakeChatProvider(
            FakeChatScript(deltas=("hi",))
        ),
    )
    gateway.save_config(
        AiProviderConfig(
            provider=AiProviderKind.FAKE,
            model="fake-model",
            endpoint="https://api.example.com/v1",
        )
    )
    provider = gateway.create_provider()
    assert isinstance(provider, FakeChatProvider)


def test_gateway_connection_test_maps_success_and_failure(
    tmp_path: Path,
) -> None:
    transport = FakeHttpTransport(
        (
            FakeHttpResponse(lines=(chat_completion_payload(),)),
            FakeHttpResponse(status_code=401, lines=(b'{"error":"bad key"}',)),
            TimeoutError("slow"),
        )
    )
    gateway = AiProviderGateway(
        settings_store=AiProviderSettingsStore(tmp_path / "ai"),
        api_key_store=_MemoryApiKeyStore(),
        transport=transport,
    )
    assert gateway.test_connection() is not None

    gateway.save_config(_CONFIG)
    gateway.save_api_key(_SECRET)
    assert gateway.test_connection() is None
    rejected = gateway.test_connection()
    assert rejected is not None
    assert rejected.code is AiFailureCode.AUTHENTICATION
    timed_out = gateway.test_connection()
    assert timed_out is not None
    assert timed_out.code is AiFailureCode.TIMEOUT


# -- API key adapter -------------------------------------------------------


def test_go_requests_identify_movix_and_keep_a_conversation_session() -> None:
    """Use the service's session header without impersonating a coding client."""

    from movix.app._ai_provider import AI_PROVIDER_PRESETS

    go = next(p for p in AI_PROVIDER_PRESETS if p.identity == "opencode_go")
    config = AiProviderConfig(endpoint=go.endpoint, model=go.models[0])
    transport = FakeHttpTransport((
        FakeHttpResponse(lines=(sse_delta("hello"), sse_done())),
        FakeHttpResponse(lines=(chat_completion_payload(),)),
    ))
    request = AiChatRequest(
        request_id="request-one",
        messages=(AiChatMessage(AiChatRole.USER, "hello"),),
        conversation_id="session-one",
    )
    provider = ApiKeyChatProvider(config, _SECRET, transport=transport)
    _collect(provider, request)
    provider.probe(timeout_seconds=1)
    assert transport.requests[0].url == go.endpoint + "/chat/completions"
    headers = dict(transport.requests[0].headers)
    assert headers["User-Agent"] == "Movix/0.1"
    assert headers["x-opencode-session"] == "session-one"
    assert dict(transport.requests[1].headers)["x-opencode-session"]


def test_api_key_adapter_streams_neutral_events_and_finishes_once() -> None:
    transport = FakeHttpTransport(
        (
            FakeHttpResponse(
                lines=(
                    sse_delta("Hel"),
                    b": keep-alive\n",
                    b"\n",
                    sse_delta("lo"),
                    sse_usage(11, 2),
                    sse_done(),
                )
            ),
        )
    )
    provider = ApiKeyChatProvider(_CONFIG, _SECRET, transport=transport)
    events = _collect(provider, _request())

    assert [event.kind for event in events] == [
        AiStreamEventKind.REQUEST_STARTED,
        AiStreamEventKind.STATUS_CHANGED,
        AiStreamEventKind.TEXT_DELTA,
        AiStreamEventKind.TEXT_DELTA,
        AiStreamEventKind.USAGE_UPDATED,
        AiStreamEventKind.REQUEST_FINISHED,
    ]
    assert "".join(event.text for event in events) == "Hello"
    assert events[-1].usage is not None
    assert events[-1].usage.completion_tokens == 2
    # Exactly one terminal event, and no event carries the secret.
    assert sum(1 for event in events if event.is_terminal) == 1
    assert _SECRET not in "".join(repr(event) for event in events)

    outbound = transport.requests[0]
    assert outbound.url == "https://api.example.com/v1/chat/completions"
    headers = dict(outbound.headers)
    assert headers["Accept"] == "text/event-stream"
    assert headers["Authorization"] == f"Bearer {_SECRET}"
    body = json.loads(outbound.body.decode("utf-8"))
    assert body["stream"] is True
    assert body["model"] == "gpt-test"
    assert body["messages"] == [{"content": "hello", "role": "user"}]
    assert transport.requests[0].timeout_seconds == 1.0


def test_api_key_adapter_maps_authentication_network_and_timeout() -> None:
    transport = FakeHttpTransport(
        (
            FakeHttpResponse(
                status_code=401,
                lines=(
                    b'{"error":{"message":"bad key '
                    + _SECRET.encode()
                    + b'"}}',
                ),
            ),
            urllib.error.URLError("down"),
            TimeoutError("slow"),
        )
    )
    provider = ApiKeyChatProvider(_CONFIG, _SECRET, transport=transport)

    unauthorized = _collect(provider, _request())
    assert unauthorized[-1].failure is not None
    assert unauthorized[-1].failure.code is AiFailureCode.AUTHENTICATION
    assert _SECRET not in unauthorized[-1].failure.message
    assert "redacted" in unauthorized[-1].failure.message

    offline = _collect(provider, _request())
    assert offline[-1].failure is not None
    assert offline[-1].failure.code is AiFailureCode.NETWORK

    slow = _collect(provider, _request())
    assert slow[-1].failure is not None
    assert slow[-1].failure.code is AiFailureCode.TIMEOUT


def test_api_key_adapter_reports_an_unreadable_stream_as_invalid() -> None:
    transport = FakeHttpTransport(
        (
            FakeHttpResponse(lines=(sse_raw("{not json"),)),
            FakeHttpResponse(lines=(sse_raw('{"id": "no-choices"}'),)),
        )
    )
    provider = ApiKeyChatProvider(_CONFIG, _SECRET, transport=transport)
    unreadable = _collect(provider, _request())
    assert unreadable[-1].failure is not None
    assert unreadable[-1].failure.code is AiFailureCode.INVALID_RESPONSE
    no_choices = _collect(provider, _request())
    assert no_choices[-1].failure is not None
    assert no_choices[-1].failure.code is AiFailureCode.INVALID_RESPONSE


def test_api_key_adapter_stops_without_a_terminal_when_cancelled() -> None:
    transport = FakeHttpTransport(
        (FakeHttpResponse(lines=(sse_delta("a"), sse_delta("b"), sse_done())),)
    )
    provider = ApiKeyChatProvider(_CONFIG, _SECRET, transport=transport)
    cancelled = [False]
    events: list[AiStreamEvent] = []

    def emit(event: AiStreamEvent) -> None:
        events.append(event)
        if event.kind is AiStreamEventKind.TEXT_DELTA:
            cancelled[0] = True

    provider.stream(
        _request(),
        emit=emit,
        is_cancelled=lambda: cancelled[0],
    )
    assert [event.kind for event in events][-1] is (
        AiStreamEventKind.TEXT_DELTA
    )
    assert not any(event.is_terminal for event in events)


def test_api_key_adapter_probe_reports_success_and_rejection() -> None:
    transport = FakeHttpTransport(
        (
            FakeHttpResponse(lines=(chat_completion_payload(),)),
            FakeHttpResponse(status_code=503, lines=(b"busy",)),
            FakeHttpResponse(lines=(b"not json",)),
        )
    )
    provider = ApiKeyChatProvider(_CONFIG, _SECRET, transport=transport)
    provider.probe(timeout_seconds=2.0)
    assert transport.requests[0].url.endswith("/chat/completions")
    probe_body = json.loads(transport.requests[0].body.decode("utf-8"))
    assert probe_body["stream"] is False

    with pytest.raises(AiProviderFailure) as blocked:
        provider.probe(timeout_seconds=2.0)
    assert blocked.value.failure.code is AiFailureCode.PROVIDER
    assert blocked.value.failure.status_code == 503

    with pytest.raises(AiProviderFailure) as invalid:
        provider.probe(timeout_seconds=2.0)
    assert invalid.value.failure.code is AiFailureCode.INVALID_RESPONSE


def test_chat_completions_url_is_stable_for_both_shapes() -> None:
    assert (
        chat_completions_url("https://api.example.com/v1")
        == "https://api.example.com/v1/chat/completions"
    )
    assert (
        chat_completions_url("https://api.example.com/v1/chat/completions")
        == "https://api.example.com/v1/chat/completions"
    )


# -- credential storage ----------------------------------------------------


def test_provider_identifiers_and_keys_are_validated() -> None:
    store = WindowsDpapiApiKeyStore(None)
    with pytest.raises(ApiKeyFailure) as bad_id:
        store.load("../escape", binding="api_key|https://a.example.com/v1")
    assert bad_id.value.code is ApiKeyFailureCode.INVALID_KEY
    with pytest.raises(ApiKeyFailure) as empty:
        store.save("api_key", "   ", binding="api_key|https://a")
    assert empty.value.code is ApiKeyFailureCode.INVALID_KEY
    with pytest.raises(ApiKeyFailure) as spaced:
        store.save("api_key", "sk with spaces", binding="api_key|https://a")
    assert spaced.value.code is ApiKeyFailureCode.INVALID_KEY
    with pytest.raises(ApiKeyFailure) as unbound:
        store.save("api_key", "sk-plain", binding="")
    assert unbound.value.code is ApiKeyFailureCode.INVALID_KEY


def test_unavailable_store_never_degrades_to_plain_text() -> None:
    store = UnavailableApiKeyStore()
    assert store.present("api_key") is False
    for action in (
        lambda: store.load("api_key", binding="b"),
        lambda: store.save("api_key", _SECRET, binding="b"),
        lambda: store.delete("api_key"),
    ):
        with pytest.raises(ApiKeyFailure) as unavailable:
            action()
        assert unavailable.value.code is ApiKeyFailureCode.STORAGE_UNAVAILABLE


def test_dpapi_store_round_trips_missing_and_corrupt(
    tmp_path: Path,
) -> None:
    store = WindowsDpapiApiKeyStore(tmp_path / "credentials")
    binding = "api_key|https://api.example.com/v1"
    try:
        store.save("api_key", _SECRET, binding=binding)
    except ApiKeyFailure as error:
        if error.code is ApiKeyFailureCode.STORAGE_UNAVAILABLE:
            pytest.skip("no DPAPI secure store on this platform")
        raise
    assert store.present("api_key") is True
    assert store.load("api_key", binding=binding) == _SECRET
    written = (tmp_path / "credentials" / "api_key.credential").read_bytes()
    # The key is encrypted at rest: the ciphertext never contains it.
    assert _SECRET.encode() not in written

    # The record is bound to its target, inside the authenticated ciphertext.
    with pytest.raises(ApiKeyFailure) as moved:
        store.load("api_key", binding="api_key|https://other.example.com/v1")
    assert moved.value.code is ApiKeyFailureCode.BINDING_MISMATCH
    assert _SECRET not in moved.value.message

    store.delete("api_key")
    assert store.present("api_key") is False
    store.delete("api_key")
    with pytest.raises(ApiKeyFailure) as missing:
        store.load("api_key", binding=binding)
    assert missing.value.code is ApiKeyFailureCode.MISSING

    (tmp_path / "credentials" / "api_key.credential").write_bytes(b"garbage")
    with pytest.raises(ApiKeyFailure) as corrupt:
        store.load("api_key", binding=binding)
    assert corrupt.value.code is ApiKeyFailureCode.READ_FAILED
    assert _SECRET not in corrupt.value.message

    # A retired v1 record has no binding and is never usable.
    (tmp_path / "credentials" / "api_key.credential").write_bytes(
        b"MOVIX-AI-APIKEY-1\n" + b"opaque"
    )
    with pytest.raises(ApiKeyFailure) as retired:
        store.load("api_key", binding=binding)
    assert retired.value.code is ApiKeyFailureCode.UNBOUND


def test_default_store_binds_the_environment_root(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MOVIX_AI_CREDENTIAL_DIR", str(tmp_path))
    store = default_api_key_store()
    assert isinstance(store, (WindowsDpapiApiKeyStore, UnavailableApiKeyStore))
    if isinstance(store, WindowsDpapiApiKeyStore):
        assert store.root == tmp_path


def test_provider_failure_projection_keeps_no_secret() -> None:
    failure = AiFailure(AiFailureCode.AUTHENTICATION, "bad key")
    assert _SECRET not in str(failure)
    assert provider_failure().code is AiFailureCode.PROVIDER


# -- completion evidence ---------------------------------------------------


def test_stream_requires_protocol_completion_evidence() -> None:
    """Success needs ``[DONE]`` or a ``finish_reason``, not a closed socket."""

    transport = FakeHttpTransport(
        (
            FakeHttpResponse(lines=()),
            FakeHttpResponse(lines=(sse_delta("Hel"),)),
            FakeHttpResponse(
                lines=(
                    sse_delta("Hel"),
                    sse_raw(
                        '{"choices":[{"delta":{},"finish_reason":"stop"}]}'
                    ),
                )
            ),
        )
    )
    provider = ApiKeyChatProvider(_CONFIG, _SECRET, transport=transport)

    empty = _collect(provider, _request())
    assert empty[-1].kind is AiStreamEventKind.REQUEST_FAILED
    assert empty[-1].failure is not None
    assert empty[-1].failure.code is AiFailureCode.INVALID_RESPONSE
    assert "empty" in empty[-1].failure.message

    truncated = _collect(provider, _request())
    assert truncated[-1].kind is AiStreamEventKind.REQUEST_FAILED
    assert truncated[-1].failure is not None
    assert truncated[-1].failure.code is AiFailureCode.INVALID_RESPONSE
    # The received text is kept in the events that already arrived.
    assert (
        "".join(
            event.text
            for event in truncated
            if event.kind is AiStreamEventKind.TEXT_DELTA
        )
        == "Hel"
    )
    assert not any(
        event.kind is AiStreamEventKind.REQUEST_FINISHED
        for event in truncated
    )

    finish_reason_only = _collect(provider, _request())
    assert finish_reason_only[-1].kind is (
        AiStreamEventKind.REQUEST_FINISHED
    )


def test_stream_error_payload_never_carries_the_secret() -> None:
    error_payload = (
        b'data: {"error":{"message":"rejected key '
        + _SECRET.encode()
        + b'"}}'
    )
    transport = FakeHttpTransport(
        (
            FakeHttpResponse(lines=(sse_delta("part"), error_payload)),
            FakeHttpResponse(status_code=500, lines=(_SECRET.encode(),)),
        )
    )
    provider = ApiKeyChatProvider(_CONFIG, _SECRET, transport=transport)

    streamed = _collect(provider, _request())
    failure = streamed[-1].failure
    assert failure is not None
    assert failure.code is AiFailureCode.PROVIDER
    assert _SECRET not in failure.message
    assert "redacted" in failure.message
    assert _SECRET not in "".join(repr(event) for event in streamed)

    rejected = _collect(provider, _request())
    failure = rejected[-1].failure
    assert failure is not None
    assert _SECRET not in failure.message
    assert _SECRET not in repr(failure)
    assert _SECRET not in repr(rejected[-1])


def test_probe_failure_never_carries_the_secret() -> None:
    transport = FakeHttpTransport(
        (
            FakeHttpResponse(
                status_code=401,
                lines=(b'{"error":"bad ' + _SECRET.encode() + b'"}',),
            ),
        )
    )
    provider = ApiKeyChatProvider(_CONFIG, _SECRET, transport=transport)
    with pytest.raises(AiProviderFailure) as rejected:
        provider.probe(timeout_seconds=1.0)
    assert _SECRET not in str(rejected.value)
    assert _SECRET not in repr(rejected.value.failure)


def test_redirect_handler_refuses_any_target() -> None:
    """No redirect is followed, including a scheme downgrade."""

    from movix.app._ai_provider import (
        _NoRedirectHandler,
        _url_origin,
    )

    handler = _NoRedirectHandler()
    request = urllib.request.Request(
        "https://api.example.com/v1/chat/completions",
        data=b"{}",
    )
    assert (
        handler.redirect_request(
            request,
            None,
            302,
            "Found",
            {},
            "https://api.example.com/v1/elsewhere",
        )
        is None
    )
    assert (
        handler.redirect_request(
            request,
            None,
            307,
            "Temporary Redirect",
            {},
            "http://api.example.com/v1/chat/completions",
        )
        is None
    )
    assert _url_origin("https://api.example.com/v1") != _url_origin(
        "http://api.example.com/v1"
    )
    assert _url_origin("https://api.example.com/v1") != _url_origin(
        "https://other.example.com/v1"
    )
    assert _url_origin("https://api.example.com/v1") == _url_origin(
        "https://API.example.com:443/v2"
    )


class _RecordingHandler(http.server.BaseHTTPRequestHandler):
    """Record one loopback POST without any real credential value."""

    status_code = 302
    location = ""
    body = b""
    received: list[tuple[str, str | None]] = []

    def do_POST(self) -> None:  # noqa: N802 - http.server handler API
        length = int(self.headers.get("Content-Length") or 0)
        self.rfile.read(length)
        type(self).received.append(
            (self.path, self.headers.get("Authorization"))
        )
        self.send_response(self.status_code)
        if self.location:
            self.send_header("Location", self.location)
        self.send_header("Content-Length", str(len(self.body)))
        self.end_headers()
        self.wfile.write(self.body)

    def log_message(self, *_args: object) -> None:
        return


def _serve(handler):
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address[:2]
    return server, f"http://{host}:{port}"


def test_local_transport_refuses_cross_origin_redirect_for_stream_and_probe(
) -> None:
    """A loopback redirect must never reach the other origin with the key."""

    class _CaptureHandler(_RecordingHandler):
        status_code = 200
        body = sse_delta("leak") + sse_done()
        received: list[tuple[str, str | None]] = []

    capture_server, capture_url = _serve(_CaptureHandler)
    redirect_server, redirect_url = _serve(_RecordingHandler)
    _RecordingHandler.location = f"{capture_url}/capture"
    _RecordingHandler.received.clear()
    _CaptureHandler.received.clear()
    try:
        config = AiProviderConfig(
            provider=AiProviderKind.API_KEY,
            auth_mode=AiAuthMode.API_KEY,
            model="gpt-test",
            endpoint=f"{redirect_url}/v1",
        )
        provider = ApiKeyChatProvider(config, _SECRET)
        events = _collect(provider, _request())

        assert events[-1].kind is AiStreamEventKind.REQUEST_FAILED
        assert events[-1].failure is not None
        assert events[-1].failure.code is AiFailureCode.REDIRECT
        # The configured endpoint saw exactly one request...
        assert len(_RecordingHandler.received) == 1
        # ...and the redirect target never received the credential at all.
        assert _CaptureHandler.received == []

        with pytest.raises(AiProviderFailure) as rejected:
            provider.probe(timeout_seconds=2.0)
        assert rejected.value.failure.code is AiFailureCode.REDIRECT
        assert len(_RecordingHandler.received) == 2
        assert _CaptureHandler.received == []
    finally:
        redirect_server.shutdown()
        capture_server.shutdown()
        redirect_server.server_close()
        capture_server.server_close()


def test_transport_reports_a_foreign_final_url_as_a_refused_redirect() -> None:
    from movix.app._ai_provider import UrllibHttpTransport

    class _ForeignResponse:
        status = 200
        reason = "OK"

        def geturl(self) -> str:
            return "https://elsewhere.example.com/v1/chat/completions"

        def close(self) -> None:
            return None

        def __iter__(self):
            return iter(())

    transport = UrllibHttpTransport()
    transport._opener = type(
        "_Opener",
        (),
        {"open": lambda _self, _request, timeout: _ForeignResponse()},
    )()
    response = transport.open(
        AiHttpRequest(
            url="https://api.example.com/v1/chat/completions",
            headers=(("Authorization", f"Bearer {_SECRET}"),),
            body=b"{}",
            timeout_seconds=1.0,
        )
    )
    assert response.status_code == 308
    assert list(response.iter_lines()) == []


# -- settings document robustness -----------------------------------------


def test_settings_document_survives_non_utf8_and_unreadable_bytes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = AiProviderSettingsStore(tmp_path / "ai")
    store.root.mkdir(parents=True)
    path = store.path
    assert path is not None
    damaged = b'{"version":1,"provider":"api_key","model":"\xff\xfe"}'
    path.write_bytes(damaged)
    assert store.load() == AiProviderConfig()
    # Reading never rewrites or deletes what another build wrote.
    assert path.read_bytes() == damaged

    path.write_bytes(b"\xff\xfe\x00not utf-8")
    assert store.load() == AiProviderConfig()
    assert path.read_bytes() == b"\xff\xfe\x00not utf-8"

    def unreadable(self: Path) -> bytes:
        raise PermissionError("denied")

    monkeypatch.setattr(Path, "read_bytes", unreadable)
    gateway = AiProviderGateway(
        settings_store=store,
        api_key_store=_MemoryApiKeyStore(),
    )
    # An unreadable document cannot break a tab: it reads as not configured.
    assert gateway.config() == AiProviderConfig()
    assert gateway.status().ready is False


# -- fail-closed settings saving ------------------------------------------


class _FailingKeyStore(_MemoryApiKeyStore):
    def __init__(
        self,
        *,
        fail_save: bool = False,
        fail_delete: bool = False,
    ) -> None:
        super().__init__()
        self.fail_save = fail_save
        self.fail_delete = fail_delete

    def save(self, provider_id: str, api_key: str, *, binding: str) -> None:
        if self.fail_save:
            raise ApiKeyFailure(
                ApiKeyFailureCode.WRITE_FAILED,
                "The API key could not be written.",
            )
        super().save(provider_id, api_key, binding=binding)

    def delete(self, provider_id: str) -> None:
        if self.fail_delete:
            raise ApiKeyFailure(
                ApiKeyFailureCode.DELETE_FAILED,
                "The stored API key could not be removed.",
            )
        super().delete(provider_id)


class _FailingSettingsStore(AiProviderSettingsStore):
    def save(self, config: AiProviderConfig) -> None:
        raise AiProviderSettingsFailure(
            AiProviderSettingsFailureCode.WRITE_FAILED,
            "The AI settings could not be written.",
        )


def _gateway_with_stores(tmp_path: Path, *, keys, settings=None):
    return AiProviderGateway(
        settings_store=(
            AiProviderSettingsStore(tmp_path / "ai")
            if settings is None
            else settings
        ),
        api_key_store=keys,
    )


def test_failed_key_write_keeps_the_previous_consistent_pair(
    tmp_path: Path,
) -> None:
    keys = _MemoryApiKeyStore()
    gateway = _gateway_with_stores(tmp_path, keys=keys)
    gateway.save_settings(_CONFIG, api_key="sk-old-value")
    assert gateway.status().ready is True

    failing = _FailingKeyStore(fail_save=True)
    failing.values = keys.values
    failing.bindings = keys.bindings
    broken = _gateway_with_stores(tmp_path, keys=failing)
    new_config = AiProviderConfig(
        provider=AiProviderKind.API_KEY,
        auth_mode=AiAuthMode.API_KEY,
        model="gpt-other",
        endpoint="https://other.example.com/v1",
    )
    with pytest.raises(AiProviderFailure):
        broken.save_settings(new_config, api_key="sk-new-value")

    # The document was never replaced: the old endpoint is still the one the
    # stored key belongs to, so nothing can be sent to the new target.
    status = broken.status()
    assert status.config.endpoint == _CONFIG.endpoint
    assert status.config.model == _CONFIG.model
    assert keys.values == {"api_key": "sk-old-value"}
    assert status.ready is True


def test_failed_document_write_removes_the_new_key(tmp_path: Path) -> None:
    keys = _MemoryApiKeyStore()
    gateway = _gateway_with_stores(
        tmp_path,
        keys=keys,
        settings=_FailingSettingsStore(tmp_path / "ai"),
    )
    with pytest.raises(AiProviderSettingsFailure):
        gateway.save_settings(_CONFIG, api_key="sk-new-value")

    # Fail closed: the new credential is gone, so the previous document cannot
    # be used with it, and no partial success is reported.
    assert keys.values == {}
    status = gateway.status()
    assert status.ready is False
    assert status.has_api_key is False
    assert status.config.endpoint == ""


def test_endpoint_change_without_a_key_invalidates_the_stored_key(
    tmp_path: Path,
) -> None:
    keys = _MemoryApiKeyStore()
    gateway = _gateway_with_stores(tmp_path, keys=keys)
    gateway.save_settings(_CONFIG, api_key="sk-old-value")
    moved = AiProviderConfig(
        provider=AiProviderKind.API_KEY,
        auth_mode=AiAuthMode.API_KEY,
        model="gpt-test",
        endpoint="https://other.example.com/v1",
    )
    status = gateway.save_settings(moved)
    assert status.config.endpoint == "https://other.example.com/v1"
    assert keys.values == {}
    assert status.ready is False
    assert status.problem is AiFailureCode.MISSING_API_KEY


def test_model_only_change_keeps_the_stored_key(tmp_path: Path) -> None:
    keys = _MemoryApiKeyStore()
    gateway = _gateway_with_stores(tmp_path, keys=keys)
    gateway.save_settings(_CONFIG, api_key="sk-old-value")
    renamed = AiProviderConfig(
        provider=AiProviderKind.API_KEY,
        auth_mode=AiAuthMode.API_KEY,
        model="gpt-other",
        endpoint=_CONFIG.endpoint,
    )
    status = gateway.save_settings(renamed)
    assert status.ready is True
    assert status.config.model == "gpt-other"
    assert keys.values == {"api_key": "sk-old-value"}


def test_failed_key_removal_still_unbinds_the_old_key(tmp_path: Path) -> None:
    """Removal is hygiene: the binding, not the delete, is the guarantee."""

    keys = _MemoryApiKeyStore()
    gateway = _gateway_with_stores(tmp_path, keys=keys)
    gateway.save_settings(_CONFIG, api_key="sk-old-value")

    failing = _FailingKeyStore(fail_delete=True)
    failing.values = keys.values
    failing.bindings = keys.bindings
    broken = _gateway_with_stores(tmp_path, keys=failing)
    status = broken.save_settings(
        AiProviderConfig(
            provider=AiProviderKind.API_KEY,
            auth_mode=AiAuthMode.API_KEY,
            model="gpt-test",
            endpoint="https://other.example.com/v1",
        )
    )
    # The document is written; the leftover record still belongs to the old
    # endpoint, so it is reported as mismatched and never used.
    assert status.config.endpoint == "https://other.example.com/v1"
    assert status.ready is False
    assert status.problem is AiFailureCode.CREDENTIAL_BINDING
    with pytest.raises(AiProviderFailure) as refused:
        broken.create_provider()
    assert refused.value.failure.code is AiFailureCode.CREDENTIAL_BINDING


def test_new_endpoint_with_a_new_key_is_one_consistent_pair(
    tmp_path: Path,
) -> None:
    keys = _MemoryApiKeyStore()
    gateway = _gateway_with_stores(tmp_path, keys=keys)
    gateway.save_settings(_CONFIG, api_key="sk-old-value")
    status = gateway.save_settings(
        AiProviderConfig(
            provider=AiProviderKind.API_KEY,
            auth_mode=AiAuthMode.API_KEY,
            model="gpt-test",
            endpoint="https://other.example.com/v1",
        ),
        api_key="sk-new-value",
    )
    assert status.ready is True
    assert status.config.endpoint == "https://other.example.com/v1"
    assert keys.values == {"api_key": "sk-new-value"}


def test_failed_cleanup_never_pairs_the_new_key_with_the_old_endpoint(
    tmp_path: Path,
) -> None:
    """The reported P1: key written, document failed, cleanup also failed."""

    keys = _MemoryApiKeyStore()
    settings = AiProviderSettingsStore(tmp_path / "ai")
    gateway = AiProviderGateway(
        settings_store=settings,
        api_key_store=keys,
    )
    gateway.save_settings(_CONFIG, api_key="sk-old-value")
    assert gateway.status().ready is True

    # 2-4: the new key is written, the document write fails, and the
    # compensating delete fails too.
    controlled = _FailingKeyStore(fail_delete=True)
    controlled.values = keys.values
    controlled.bindings = keys.bindings
    broken = AiProviderGateway(
        settings_store=_FailingSettingsStore(tmp_path / "ai"),
        api_key_store=controlled,
    )
    moved = AiProviderConfig(
        provider=AiProviderKind.API_KEY,
        auth_mode=AiAuthMode.API_KEY,
        model="gpt-test",
        endpoint="https://other.example.com/v1",
    )
    with pytest.raises(AiProviderSettingsFailure):
        broken.save_settings(moved, api_key="sk-new-value")
    # The leftover record is bound to the new endpoint while the stored
    # document still names the old one.
    assert controlled.values == {"api_key": "sk-new-value"}
    assert broken.config().endpoint == _CONFIG.endpoint

    # 5: status, create_provider and the connection probe all refuse it.
    status = broken.status()
    assert status.ready is False
    assert status.problem is AiFailureCode.CREDENTIAL_BINDING
    with pytest.raises(AiProviderFailure) as refused:
        broken.create_provider()
    assert refused.value.failure.code is AiFailureCode.CREDENTIAL_BINDING
    probe_failure = broken.test_connection()
    assert probe_failure is not None
    assert probe_failure.code is AiFailureCode.CREDENTIAL_BINDING

    # 6: a reconstructed gateway over the same stores reaches the same verdict.
    rebuilt = AiProviderGateway(
        settings_store=AiProviderSettingsStore(tmp_path / "ai"),
        api_key_store=_FailingKeyStore(fail_delete=True),
    )
    rebuilt._api_keys.values = dict(controlled.values)
    rebuilt._api_keys.bindings = dict(controlled.bindings)
    assert rebuilt.status().ready is False
    assert rebuilt.status().problem is AiFailureCode.CREDENTIAL_BINDING
    with pytest.raises(AiProviderFailure) as refused_again:
        rebuilt.create_provider()
    assert refused_again.value.failure.code is AiFailureCode.CREDENTIAL_BINDING

    # 7: a later, fully successful save restores a single consistent pair.
    healthy = AiProviderGateway(
        settings_store=AiProviderSettingsStore(tmp_path / "ai"),
        api_key_store=controlled,
    )
    controlled.fail_delete = False
    recovered = healthy.save_settings(moved, api_key="sk-new-value")
    assert recovered.ready is True
    assert recovered.config.endpoint == "https://other.example.com/v1"
    assert controlled.values == {"api_key": "sk-new-value"}
    assert controlled.bindings["api_key"] == credential_binding_for(moved)


def test_binding_survives_a_rebuilt_gateway_with_the_real_store(
    tmp_path: Path,
) -> None:
    """The persisted record, not process state, decides usability."""

    binding = credential_binding_for(_CONFIG)
    store = WindowsDpapiApiKeyStore(tmp_path / "credentials")
    try:
        store.save("api_key", _SECRET, binding=binding)
    except ApiKeyFailure as error:
        if error.code is ApiKeyFailureCode.STORAGE_UNAVAILABLE:
            pytest.skip("no DPAPI secure store on this platform")
        raise

    settings = AiProviderSettingsStore(tmp_path / "ai")
    settings.save(_CONFIG)
    # The leftover key belongs to another endpoint (the failed-save shape).
    other = AiProviderConfig(
        provider=AiProviderKind.API_KEY,
        auth_mode=AiAuthMode.API_KEY,
        model="gpt-test",
        endpoint="https://other.example.com/v1",
    )
    store.save(
        "api_key",
        "sk-new-value",
        binding=credential_binding_for(other),
    )

    first = AiProviderGateway(settings_store=settings, api_key_store=store)
    assert first.status().ready is False
    assert first.status().problem is AiFailureCode.CREDENTIAL_BINDING

    rebuilt_store = WindowsDpapiApiKeyStore(tmp_path / "credentials")
    rebuilt = AiProviderGateway(
        settings_store=AiProviderSettingsStore(tmp_path / "ai"),
        api_key_store=rebuilt_store,
    )
    assert rebuilt.status().ready is False
    with pytest.raises(AiProviderFailure) as refused:
        rebuilt.create_provider()
    assert refused.value.failure.code is AiFailureCode.CREDENTIAL_BINDING

    # Saving the current endpoint's key restores readiness for both gateways.
    store.save("api_key", "sk-matched", binding=binding)
    assert rebuilt.status().ready is True
    provider = rebuilt.create_provider()
    assert isinstance(provider, ApiKeyChatProvider)


def test_credential_binding_normalizes_the_target() -> None:
    base = credential_binding_for(
        AiProviderConfig(model="m", endpoint="https://API.Example.com/v1/")
    )
    same = credential_binding_for(
        AiProviderConfig(model="other", endpoint="https://api.example.com/v1")
    )
    moved = credential_binding_for(
        AiProviderConfig(model="m", endpoint="http://api.example.com/v1")
    )
    other_host = credential_binding_for(
        AiProviderConfig(model="m", endpoint="https://api.example.com/v2")
    )
    assert base == same
    assert base != moved
    assert base != other_host
