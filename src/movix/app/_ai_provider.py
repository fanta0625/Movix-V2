"""Private provider-neutral AI chat boundary and its API-key adapter.

Owner: ``movix.app``. This module owns the adapter seam between the Assistant
conversation runtime and one chat provider, and nothing about the Project:

* :class:`AiProviderConfig` is the *non-secret* user choice (provider kind,
  authentication mode, model, endpoint). It is application-level preference
  data; it never enters Project JSON, a Workspace session or a history record.
* :class:`AiStreamEvent` is the only shape a provider may report. Provider
  SDK objects, HTTP payloads and wire tokens stay inside an adapter, so the
  Assistant UI, Core, editing and Program never see them.
* :class:`ApiKeyChatProvider` is the first real adapter. It speaks a plain
  OpenAI-compatible streaming chat-completions protocol through an injected
  HTTP transport, which is what makes the wire format testable without a
  network and replaceable without touching the runtime.
* :class:`AiProviderGateway` is the single place that combines the stored
  non-secret configuration, the stored secret and the adapter factory.

Codex-style providers (account login, local CLI process, codex-specific
OAuth) are deliberately not implemented here: their runtime mode is not
established in this repository yet, so no login flow, CLI protocol or token
refresh is guessed. The seam accepts another provider kind later without
changing the event or failure vocabulary.

Nothing in this module logs, prints or embeds an API key or an
``Authorization`` header value.
"""

from __future__ import annotations

import json
import os
import re
import socket
import uuid
import urllib.error
import urllib.request
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Callable, Iterator, Protocol
from urllib.parse import urlsplit

from ._ai_credentials import (
    ApiKeyFailure,
    ApiKeyFailureCode,
    ApiKeyStore,
    default_api_key_store,
)

__all__ = ()


_DEFAULT_REQUEST_TIMEOUT_SECONDS = 60.0
_DEFAULT_PROBE_TIMEOUT_SECONDS = 15.0
_MAX_MODEL_LENGTH = 128
_MAX_ENDPOINT_LENGTH = 2_048
_MAX_ERROR_DETAIL_LENGTH = 400
_ENVIRONMENT_SETTINGS_ROOT = "MOVIX_AI_SETTINGS_DIR"
_SETTINGS_FILE_NAME = "provider.json"
_SETTINGS_SCHEMA_VERSION = 2
_COMPLETIONS_PATH = "/chat/completions"
_REDACTED = "[redacted]"
_URL_PATTERN = re.compile(r"^https?://[^\s/]+", re.IGNORECASE)


class AiProviderKind(str, Enum):
    """Closed set of provider kinds this build knows about.

    ``API_KEY`` is the only product kind. ``FAKE`` exists for tests and
    development only and is never offered by the product settings surface or
    used as a fallback.
    """

    API_KEY = "api_key"
    FAKE = "fake"


class AiAuthMode(str, Enum):
    """Closed set of authentication modes; only API keys exist today."""

    API_KEY = "api_key"


class AiChatRole(str, Enum):
    """Roles the provider boundary accepts.

    ``SYSTEM`` carries the frozen, user-authorized request context (and any
    fixed instruction about it). Asset names, tags and notes never enter it as
    instructions: they are only data inside the serialized context value.
    """

    SYSTEM = "system"
    USER = "user"
    ASSISTANT = "assistant"


#: Image types the boundary may carry. The set is the documented input set of
#: the one verified vision path; it is not a guess about a model.
_IMAGE_MEDIA_TYPES = frozenset(
    {"image/png", "image/jpeg", "image/webp", "image/gif"}
)
#: ``low`` asks the provider to reason about a downscaled copy, which matches
#: the bounded representative frames Movix sends. ``high``/``original``/
#: ``auto`` are accepted so a caller can be explicit about a larger payload.
_IMAGE_DETAIL_LEVELS = frozenset({"low", "high", "original", "auto"})
_MAX_IMAGE_LABEL_LENGTH = 200
_MAX_IMAGE_BASE64_LENGTH = 8 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class AiImageContent:
    """One image the provider boundary may carry next to text.

    Provider-neutral: no protocol JSON, header or URL shape lives here. The
    adapter owns how an image is encoded on the wire, so a caller never turns
    base64 into ordinary chat text.

    ``label`` is application-authored text (asset/stream identity and the exact
    source time of the frame). It is sent as its own text block immediately
    before the image so the model can attribute it, and it is never model text.
    """

    label: str
    media_type: str
    data_base64: str
    detail: str = "low"

    def __post_init__(self) -> None:
        if not isinstance(self.label, str) or not self.label.strip():
            raise ValueError("label must be non-empty text")
        if len(self.label) > _MAX_IMAGE_LABEL_LENGTH:
            raise ValueError("label is too long")
        if self.media_type not in _IMAGE_MEDIA_TYPES:
            raise ValueError("media_type must be a supported image type")
        if not isinstance(self.data_base64, str) or not self.data_base64:
            raise ValueError("data_base64 must be non-empty text")
        if len(self.data_base64) > _MAX_IMAGE_BASE64_LENGTH:
            raise ValueError("data_base64 is too long")
        if self.detail not in _IMAGE_DETAIL_LEVELS:
            raise ValueError("detail must be a known detail level")

    @property
    def byte_length(self) -> int:
        """Exact decoded byte length of the encoded image payload."""

        padding = 2 if self.data_base64.endswith("==") else (
            1 if self.data_base64.endswith("=") else 0
        )
        return (len(self.data_base64) * 3) // 4 - padding


@dataclass(frozen=True, slots=True)
class AiChatMessage:
    """One provider-neutral chat turn.

    An empty ``content`` is allowed only when the turn carries ``images``: the
    label of each image then supplies the text that attributes it.
    """

    role: AiChatRole
    content: str = ""
    images: tuple[AiImageContent, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.role, AiChatRole):
            raise TypeError("role must be an AiChatRole")
        if not isinstance(self.content, str):
            raise TypeError("content must be text")
        if not isinstance(self.images, tuple) or any(
            not isinstance(image, AiImageContent) for image in self.images
        ):
            raise TypeError("images must be a tuple of AiImageContent")
        if not self.content and not self.images:
            raise ValueError("a message needs text or images")
        if self.images and self.role is AiChatRole.ASSISTANT:
            # The verified path accepts images in user/system turns only; an
            # assistant turn carrying an image could never be sent.
            raise ValueError("an assistant turn cannot carry images")

    @property
    def has_images(self) -> bool:
        return bool(self.images)


class AiProviderConfigErrorCode(str, Enum):
    """Closed failure codes of the non-secret provider configuration."""

    UNSUPPORTED_PROVIDER = "ai_provider_unsupported"
    UNSUPPORTED_AUTH_MODE = "ai_auth_mode_unsupported"
    INVALID_ENDPOINT = "ai_endpoint_invalid"
    INVALID_MODEL = "ai_model_invalid"
    INVALID_VISION_MODEL = "ai_vision_model_invalid"


class AiProviderConfigError(Exception):
    """Typed rejection of one provider configuration value."""

    def __init__(
        self,
        code: AiProviderConfigErrorCode,
        message: str,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class AiFailureCode(str, Enum):
    """Closed failure vocabulary of one provider request.

    These tokens are structured facts, not user copy: the Assistant UI maps
    them to translated text and keeps any provider detail in a tooltip.
    """

    NOT_CONFIGURED = "ai_provider_not_configured"
    INVALID_CONFIG = "ai_provider_config_invalid"
    MISSING_API_KEY = "api_key_missing"
    CREDENTIAL_UNAVAILABLE = "api_key_storage_unavailable"
    CREDENTIAL_WRITE = "api_key_write_failed"
    CREDENTIAL_DELETE = "api_key_delete_failed"
    CREDENTIAL_BINDING = "api_key_binding_mismatch"
    AUTHENTICATION = "ai_authentication_failed"
    NETWORK = "ai_network_error"
    TIMEOUT = "ai_request_timeout"
    CANCELLED = "ai_request_cancelled"
    INVALID_RESPONSE = "ai_invalid_response"
    PROVIDER = "ai_provider_error"
    REDIRECT = "ai_redirect_refused"
    UNSUPPORTED = "ai_provider_unsupported"
    VISION_NOT_CONFIGURED = "ai_vision_model_not_configured"


@dataclass(frozen=True, slots=True)
class AiFailure:
    """One structured provider failure; never contains a secret."""

    code: AiFailureCode
    message: str = ""
    status_code: int | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.code, AiFailureCode):
            raise TypeError("code must be an AiFailureCode")
        if not isinstance(self.message, str):
            raise TypeError("message must be text")


class AiProviderFailure(Exception):
    """Raised when a provider cannot be created for the current settings."""

    def __init__(self, failure: AiFailure) -> None:
        super().__init__(failure.message or failure.code.value)
        self.failure = failure


class AiStreamEventKind(str, Enum):
    """Closed lifecycle of one streamed provider request."""

    REQUEST_STARTED = "request_started"
    TEXT_DELTA = "text_delta"
    STATUS_CHANGED = "status_changed"
    USAGE_UPDATED = "usage_updated"
    REQUEST_FAILED = "request_failed"
    REQUEST_CANCELLED = "request_cancelled"
    REQUEST_FINISHED = "request_finished"


TERMINAL_STREAM_EVENTS = frozenset(
    {
        AiStreamEventKind.REQUEST_FAILED,
        AiStreamEventKind.REQUEST_CANCELLED,
        AiStreamEventKind.REQUEST_FINISHED,
    }
)


@dataclass(frozen=True, slots=True)
class AiUsage:
    """Provider-reported token usage; absent when a provider omits it."""

    prompt_tokens: int = 0
    completion_tokens: int = 0

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens


@dataclass(frozen=True, slots=True)
class AiStreamEvent:
    """One provider-neutral streaming event.

    ``status`` carries a stable token (``connecting``/``streaming``/
    ``finishing``); the UI owns its wording. No event carries a fabricated
    completion percentage or remaining time.
    """

    kind: AiStreamEventKind
    request_id: str
    text: str = ""
    status: str = ""
    usage: AiUsage | None = None
    failure: AiFailure | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.kind, AiStreamEventKind):
            raise TypeError("kind must be an AiStreamEventKind")
        if not isinstance(self.request_id, str) or not self.request_id:
            raise ValueError("request_id must be a non-empty string")

    @property
    def is_terminal(self) -> bool:
        return self.kind in TERMINAL_STREAM_EVENTS


@dataclass(frozen=True, slots=True)
class AiChatRequest:
    """One provider-neutral request issued by the conversation runtime."""

    request_id: str
    messages: tuple[AiChatMessage, ...]
    timeout_seconds: float = _DEFAULT_REQUEST_TIMEOUT_SECONDS
    conversation_id: str = ""
    # An empty model means "the configured chat model". A request that carries
    # images must name the separately configured image model instead: Movix
    # never silently swaps a provider, endpoint or model for a vision request.
    model: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.request_id, str) or not self.request_id:
            raise ValueError("request_id must be a non-empty string")
        if not isinstance(self.messages, tuple) or not self.messages:
            raise ValueError("messages must be a non-empty tuple")
        for message in self.messages:
            if not isinstance(message, AiChatMessage):
                raise TypeError("messages must contain AiChatMessage values")
        if not isinstance(self.model, str):
            raise TypeError("model must be text")
        if any(message.has_images for message in self.messages) and (
            not self.model.strip()
        ):
            raise ValueError(
                "a request carrying images must name the configured image model"
            )


class AiChatProvider(Protocol):
    """The one adapter contract the conversation runtime consumes."""

    def stream(
        self,
        request: AiChatRequest,
        *,
        emit: Callable[[AiStreamEvent], None],
        is_cancelled: Callable[[], bool],
    ) -> None:
        """Report one request through neutral events.

        The adapter emits ``REQUEST_STARTED`` first and at most one terminal
        event last. A cancelled request stops producing events without a
        terminal event: the runtime already published the cancellation.
        """

    def probe(self, *, timeout_seconds: float) -> None:
        """Raise :class:`AiProviderFailure` unless the provider answers."""


@dataclass(frozen=True, slots=True)
class AiProviderConfig:
    """Non-secret provider selection owned by the Assistant settings."""

    provider: AiProviderKind = AiProviderKind.API_KEY
    auth_mode: AiAuthMode = AiAuthMode.API_KEY
    model: str = ""
    endpoint: str = ""
    # The model that answers an image request. Empty means "no image input
    # configured": image requests are refused instead of falling back to the
    # chat model, because an OpenAI-compatible endpoint is not evidence that a
    # given model accepts images.
    vision_model: str = ""

    def validated(self) -> AiProviderConfig:
        """Return a normalized copy or raise ``AiProviderConfigError``."""

        if not isinstance(self.provider, AiProviderKind):
            raise AiProviderConfigError(
                AiProviderConfigErrorCode.UNSUPPORTED_PROVIDER,
                "Unknown provider kind.",
            )
        if not isinstance(self.auth_mode, AiAuthMode):
            raise AiProviderConfigError(
                AiProviderConfigErrorCode.UNSUPPORTED_AUTH_MODE,
                "Unknown authentication mode.",
            )
        model = self.model.strip()
        if (
            not model
            or len(model) > _MAX_MODEL_LENGTH
            or any(character.isspace() for character in model)
        ):
            raise AiProviderConfigError(
                AiProviderConfigErrorCode.INVALID_MODEL,
                "A model name is required.",
            )
        endpoint = self.endpoint.strip().rstrip("/")
        if (
            not endpoint
            or len(endpoint) > _MAX_ENDPOINT_LENGTH
            or not _URL_PATTERN.match(endpoint)
        ):
            raise AiProviderConfigError(
                AiProviderConfigErrorCode.INVALID_ENDPOINT,
                "A http or https endpoint is required.",
            )
        vision_model = self.vision_model.strip()
        if vision_model and (
            len(vision_model) > _MAX_MODEL_LENGTH
            or any(character.isspace() for character in vision_model)
        ):
            raise AiProviderConfigError(
                AiProviderConfigErrorCode.INVALID_VISION_MODEL,
                "The image model name is invalid.",
            )
        return AiProviderConfig(
            provider=self.provider,
            auth_mode=self.auth_mode,
            model=model,
            endpoint=endpoint,
            vision_model=vision_model,
        )

    def is_complete(self) -> bool:
        """Return whether the non-secret half of the settings is usable."""

        try:
            self.validated()
        except AiProviderConfigError:
            return False
        return True


@dataclass(frozen=True, slots=True)
class AiProviderPreset:
    """A service's defaults for the existing API-key transport.

    These are UI choices, not additional adapters or persisted provider kinds.
    Sources: api-docs.deepseek.com and opencode.ai/docs/console/go/.
    """

    identity: str
    name: str
    endpoint: str
    models: tuple[str, ...]


AI_PROVIDER_PRESETS = (
    AiProviderPreset(
        "deepseek", "DeepSeek", "https://api.deepseek.com",
        ("deepseek-flash", "deepseek-v4-pro"),
    ),
    AiProviderPreset(
        "opencode_go", "OpenCode Go",
        "https://opencode.ai/inference/go/openai/v1",
        (
            "glm-5.3-flash", "glm-5.3", "glm-5.2", "kimi-k3.1-pro",
            "kimi-k3", "kimi-k2.7-code", "longcat-2.0",
            "deepseek-v4.1-flash", "deepseek-v4-pro", "mimo-v2.6-flash",
            "mimo-v2.6-pro", "mimo-v2.5", "mimo-v2.5-pro",
            "minimax-m3.1-flash", "minimax-m3", "grok-4.7", "gpt-6-luna",
            "gpt-5.6-luna", "claude-haiku-5-5", "gemini-4-argon",
            "muse-spark-1.3-contributor", "muse-spark-1.2-contributor",
            "qwen3.8-max", "qwen3.8-flash", "qwen3.7-plus", "hy4",
            "hy4-preview", "hy3", "step-5-preview", "beam-free",
            "iceman-contributor-free", "longcat-2.5-free",
        ),
    ),
)


class AiProviderSettingsFailureCode(str, Enum):
    """Closed failure codes of the non-secret settings document."""

    UNAVAILABLE = "ai_settings_unavailable"
    READ_FAILED = "ai_settings_read_failed"
    WRITE_FAILED = "ai_settings_write_failed"


class AiProviderSettingsFailure(Exception):
    """Typed failure of the non-secret provider settings document."""

    def __init__(
        self,
        code: AiProviderSettingsFailureCode,
        message: str,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def default_ai_settings_root() -> Path | None:
    """Return the per-user AI settings directory, or ``None`` when unknown."""

    override = os.environ.get(_ENVIRONMENT_SETTINGS_ROOT)
    if override:
        return Path(override)
    try:
        home = Path.home()
    except (RuntimeError, KeyError):
        return None
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA", home / "AppData" / "Local"))
        return base / "Movix" / "ai"
    return home / ".local" / "share" / "movix" / "ai"


def provider_config_payload(config: AiProviderConfig) -> dict[str, object]:
    """Encode the non-secret provider choice as one strict JSON document."""

    validated = config.validated()
    return {
        "auth_mode": validated.auth_mode.value,
        "endpoint": validated.endpoint,
        "model": validated.model,
        "provider": validated.provider.value,
        "version": _SETTINGS_SCHEMA_VERSION,
        "vision_model": validated.vision_model,
    }


def parse_provider_config(payload: object) -> AiProviderConfig | None:
    """Decode the one current settings shape; anything else is not one.

    Under the pre-release compatibility policy only the current shape is read.
    Unknown versions, extra keys and damaged values decode to ``None`` so the
    settings page starts from an empty configuration instead of guessing.
    """

    if not isinstance(payload, dict):
        return None
    if set(payload) != {
        "auth_mode",
        "endpoint",
        "model",
        "provider",
        "version",
        "vision_model",
    }:
        return None
    version = payload.get("version")
    if isinstance(version, bool) or version != _SETTINGS_SCHEMA_VERSION:
        return None
    provider = payload.get("provider")
    auth_mode = payload.get("auth_mode")
    model = payload.get("model")
    endpoint = payload.get("endpoint")
    vision_model = payload.get("vision_model")
    if (
        not isinstance(model, str)
        or not isinstance(endpoint, str)
        or not isinstance(vision_model, str)
    ):
        return None
    try:
        kind = AiProviderKind(provider)
        mode = AiAuthMode(auth_mode)
    except ValueError:
        return None
    return AiProviderConfig(
        provider=kind,
        auth_mode=mode,
        model=model,
        endpoint=endpoint,
        vision_model=vision_model,
    )


class AiProviderSettingsStore:
    """Read and write the non-secret provider configuration document.

    The document holds the provider kind, authentication mode, model and
    endpoint only. ``provider_config_payload`` is the only writer, so a secret
    cannot be added to it by accident.
    """

    def __init__(self, root: Path | None) -> None:
        self.root = root

    @property
    def path(self) -> Path | None:
        return None if self.root is None else self.root / _SETTINGS_FILE_NAME

    def load(self) -> AiProviderConfig:
        """Return the stored configuration or an empty one.

        Reading is total for content problems: bytes this build cannot decode,
        damaged JSON or a foreign document all decode to an empty
        configuration. Nothing here rewrites, truncates or deletes the stored
        bytes, so a document written by another build is never destroyed by a
        read.
        """

        path = self.path
        if path is None:
            return AiProviderConfig()
        try:
            raw = path.read_bytes()
        except FileNotFoundError:
            return AiProviderConfig()
        except OSError as error:
            raise AiProviderSettingsFailure(
                AiProviderSettingsFailureCode.READ_FAILED,
                "The AI settings could not be read: "
                f"{error.__class__.__name__}",
            ) from None
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            return AiProviderConfig()
        try:
            payload = json.loads(text)
        except (TypeError, ValueError):
            return AiProviderConfig()
        return parse_provider_config(payload) or AiProviderConfig()

    def save(self, config: AiProviderConfig) -> None:
        """Atomically persist one validated configuration."""

        payload = provider_config_payload(config)
        path = self.path
        if path is None:
            raise AiProviderSettingsFailure(
                AiProviderSettingsFailureCode.UNAVAILABLE,
                "No per-user AI settings directory is available.",
            )
        text = json.dumps(
            payload,
            ensure_ascii=True,
            sort_keys=True,
            separators=(",", ":"),
        )
        temporary = path.with_name(f"{path.name}.tmp")
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            temporary.write_text(text, encoding="utf-8")
            os.replace(temporary, path)
        except OSError as error:
            raise AiProviderSettingsFailure(
                AiProviderSettingsFailureCode.WRITE_FAILED,
                f"The AI settings could not be written: "
                f"{error.__class__.__name__}",
            ) from None


@dataclass(frozen=True, slots=True)
class AiHttpRequest:
    """One HTTP request the API-key adapter may issue."""

    url: str
    headers: tuple[tuple[str, str], ...]
    body: bytes
    timeout_seconds: float


class AiHttpResponse(Protocol):
    """Minimal streaming HTTP response surface used by the adapter."""

    @property
    def status_code(self) -> int:
        ...

    @property
    def reason(self) -> str:
        ...

    def iter_lines(self) -> Iterator[bytes]:
        ...

    def close(self) -> None:
        ...


class AiHttpTransport(Protocol):
    """The one HTTP seam of the API-key adapter."""

    def open(self, request: AiHttpRequest) -> AiHttpResponse:
        ...


class _UrllibResponse:
    """Adapt one ``urllib`` response to the transport protocol."""

    def __init__(self, response: object) -> None:
        self._response = response

    @property
    def status_code(self) -> int:
        return int(getattr(self._response, "status", 0) or 0)

    @property
    def reason(self) -> str:
        return str(getattr(self._response, "reason", "") or "")

    def iter_lines(self) -> Iterator[bytes]:
        return iter(self._response)  # type: ignore[arg-type]

    def close(self) -> None:
        close = getattr(self._response, "close", None)
        if close is not None:
            close()


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Refuse every redirect instead of rebuilding the request.

    ``urllib`` follows 3xx by default and rebuilds the request itself, keeping
    the caller's ``Authorization`` header. That would send the API key to
    whatever host the provider (or an interceptor) names, including an
    ``https`` -> ``http`` downgrade. Returning ``None`` makes the redirect
    handler raise the 3xx as an ``HTTPError`` answer instead, so no second
    request and no credential ever leaves the configured endpoint.
    """

    def redirect_request(
        self,
        req: object,
        fp: object,
        code: int,
        msg: str,
        headers: object,
        newurl: str,
    ) -> None:
        return None


def _url_origin(url: str) -> tuple[str, str, int | None]:
    """Return ``(scheme, host, port)`` of one absolute http(s) URL."""

    parts = urlsplit(url)
    scheme = (parts.scheme or "").lower()
    host = (parts.hostname or "").lower()
    try:
        port = parts.port
    except ValueError:
        port = None
    if port is None and scheme == "https":
        port = 443
    if port is None and scheme == "http":
        port = 80
    return (scheme, host, port)


class _RefusedResponse:
    """One synthesized answer that reports a refused redirect."""

    def __init__(self, status_code: int, reason: str) -> None:
        self._status_code = status_code
        self._reason = reason
        self.closed = False

    @property
    def status_code(self) -> int:
        return self._status_code

    @property
    def reason(self) -> str:
        return self._reason

    def iter_lines(self) -> Iterator[bytes]:
        return iter(())

    def close(self) -> None:
        self.closed = True


class UrllibHttpTransport:
    """Default transport: standard-library HTTP with no third-party client.

    Redirects are refused outright (see ``_NoRedirectHandler``), and the final
    response URL is verified against the requested origin as a second guard:
    if a platform behaviour ever followed one, the answer is reported as a
    refused redirect instead of being treated as provider output.
    """

    def __init__(self) -> None:
        self._opener = urllib.request.build_opener(_NoRedirectHandler())

    def open(self, request: AiHttpRequest) -> AiHttpResponse:
        outbound = urllib.request.Request(
            request.url,
            data=request.body,
            headers=dict(request.headers),
            method="POST",
        )
        try:
            response = self._opener.open(
                outbound,
                timeout=request.timeout_seconds,
            )
        except urllib.error.HTTPError as error:
            # An error status is a provider answer, not a transport defect:
            # the adapter decides what it means.
            return _UrllibResponse(error)
        final_url = getattr(response, "geturl", None)
        if callable(final_url):
            try:
                answered = final_url()
            except Exception:  # noqa: BLE001 - a missing URL is not a redirect
                answered = request.url
            if _url_origin(str(answered)) != _url_origin(request.url):
                try:
                    response.close()
                except Exception:  # noqa: BLE001 - close is best effort
                    pass
                return _RefusedResponse(
                    308,
                    "The provider redirected the request; redirects are "
                    "refused so credentials cannot leave the endpoint.",
                )
        return _UrllibResponse(response)


def _wire_message(message: AiChatMessage) -> dict[str, object]:
    """Encode one neutral turn, including image content parts.

    A text-only turn stays a plain string, which is what every provider accepts
    for the existing paths. A turn with images becomes the documented content
    block array: the turn text (when present), then for each image its
    application-authored label followed by the image itself as a ``data:`` URL
    content part. Base64 pixels therefore never travel as ordinary chat text.
    """

    if not message.images:
        return {"content": message.content, "role": message.role.value}
    blocks: list[dict[str, object]] = []
    if message.content:
        blocks.append({"text": message.content, "type": "text"})
    for image in message.images:
        blocks.append({"text": image.label, "type": "text"})
        blocks.append(
            {
                "image_url": {
                    "detail": image.detail,
                    "url": (
                        f"data:{image.media_type};base64,{image.data_base64}"
                    ),
                },
                "type": "image_url",
            }
        )
    return {"content": blocks, "role": message.role.value}


def chat_completions_url(endpoint: str) -> str:
    """Return the completions URL for one configured endpoint base."""

    base = endpoint.rstrip("/")
    if base.endswith(_COMPLETIONS_PATH):
        return base
    return f"{base}{_COMPLETIONS_PATH}"


def _redact(text: str, secret: str) -> str:
    """Remove the configured secret from provider-derived text."""

    if secret and secret in text:
        text = text.replace(secret, _REDACTED)
    return text[:_MAX_ERROR_DETAIL_LENGTH]


def _sanitized(failure: AiFailure, secret: str) -> AiFailure:
    """Return one failure whose message cannot carry the secret.

    Every failure this module publishes passes through here, whether it came
    from an HTTP status body, an SSE ``error`` payload or a transport defect.
    """

    message = _redact(failure.message, secret)
    if message == failure.message:
        return failure
    return AiFailure(failure.code, message, failure.status_code)


def _failure_for_status(status_code: int, detail: str) -> AiFailure:
    if 300 <= status_code < 400:
        return AiFailure(
            AiFailureCode.REDIRECT,
            detail
            or "The provider redirected the request; redirects are refused.",
            status_code,
        )
    if status_code in (401, 403):
        return AiFailure(
            AiFailureCode.AUTHENTICATION,
            detail or "The provider rejected the API key.",
            status_code,
        )
    return AiFailure(
        AiFailureCode.PROVIDER,
        detail or "The provider refused the request.",
        status_code,
    )


def _transport_failure(error: BaseException) -> AiFailure:
    if isinstance(error, (TimeoutError, socket.timeout)):
        return AiFailure(
            AiFailureCode.TIMEOUT,
            "The provider did not answer in time.",
        )
    if isinstance(error, urllib.error.URLError):
        reason = error.reason
        if isinstance(reason, (TimeoutError, socket.timeout)):
            return AiFailure(
                AiFailureCode.TIMEOUT,
                "The provider did not answer in time.",
            )
        return AiFailure(
            AiFailureCode.NETWORK,
            f"The provider could not be reached: "
            f"{reason.__class__.__name__}",
        )
    return AiFailure(
        AiFailureCode.NETWORK,
        f"The provider request failed: {error.__class__.__name__}",
    )


class ApiKeyChatProvider:
    """OpenAI-compatible streaming chat adapter authenticated by API key.

    The adapter owns the wire format: request JSON, SSE framing, delta
    extraction, usage extraction and status mapping. Nothing above it sees an
    HTTP payload, a provider SDK object or an ``Authorization`` value.
    """

    def __init__(
        self,
        config: AiProviderConfig,
        api_key: str,
        *,
        transport: AiHttpTransport | None = None,
    ) -> None:
        self._config = config.validated()
        self._api_key = api_key
        self._session_id = uuid.uuid4().hex
        self._transport: AiHttpTransport = (
            UrllibHttpTransport() if transport is None else transport
        )

    def stream(
        self,
        request: AiChatRequest,
        *,
        emit: Callable[[AiStreamEvent], None],
        is_cancelled: Callable[[], bool],
    ) -> None:
        emit(
            AiStreamEvent(
                AiStreamEventKind.REQUEST_STARTED,
                request.request_id,
                status="connecting",
            )
        )
        if is_cancelled():
            return
        body = {
            "messages": [
                _wire_message(message) for message in request.messages
            ],
            "model": request.model.strip() or self._config.model,
            "stream": True,
        }
        outbound = AiHttpRequest(
            url=chat_completions_url(self._config.endpoint),
            headers=self._headers(
                "text/event-stream", request.conversation_id,
            ),
            body=json.dumps(body).encode("utf-8"),
            timeout_seconds=request.timeout_seconds,
        )
        try:
            response = self._transport.open(outbound)
        except Exception as error:  # noqa: BLE001 - mapped to a typed failure
            emit(
                AiStreamEvent(
                    AiStreamEventKind.REQUEST_FAILED,
                    request.request_id,
                    failure=_sanitized(
                        _transport_failure(error),
                        self._api_key,
                    ),
                )
            )
            return
        try:
            if response.status_code != 200:
                detail = _redact(
                    self._read_error_detail(response),
                    self._api_key,
                )
                emit(
                    AiStreamEvent(
                        AiStreamEventKind.REQUEST_FAILED,
                        request.request_id,
                        failure=_sanitized(
                            _failure_for_status(
                                response.status_code,
                                detail,
                            ),
                            self._api_key,
                        ),
                    )
                )
                return
            emit(
                AiStreamEvent(
                    AiStreamEventKind.STATUS_CHANGED,
                    request.request_id,
                    status="streaming",
                )
            )
            self._consume_stream(
                response,
                request,
                emit=emit,
                is_cancelled=is_cancelled,
            )
        finally:
            response.close()

    def probe(self, *, timeout_seconds: float) -> None:
        body = {
            "max_tokens": 1,
            "messages": [{"content": "ping", "role": AiChatRole.USER.value}],
            "model": self._config.model,
            "stream": False,
        }
        outbound = AiHttpRequest(
            url=chat_completions_url(self._config.endpoint),
            headers=self._headers("application/json"),
            body=json.dumps(body).encode("utf-8"),
            timeout_seconds=timeout_seconds,
        )
        try:
            response = self._transport.open(outbound)
        except Exception as error:  # noqa: BLE001 - mapped to a typed failure
            raise AiProviderFailure(
                _sanitized(_transport_failure(error), self._api_key)
            ) from None
        try:
            if response.status_code != 200:
                detail = _redact(
                    self._read_error_detail(response),
                    self._api_key,
                )
                raise AiProviderFailure(
                    _sanitized(
                        _failure_for_status(response.status_code, detail),
                        self._api_key,
                    )
                )
            payload = self._read_payload(response)
        finally:
            response.close()
        if not isinstance(payload, dict) or not isinstance(
            payload.get("choices"), list
        ):
            raise AiProviderFailure(
                AiFailure(
                    AiFailureCode.INVALID_RESPONSE,
                    "The provider did not answer with a chat completion.",
                )
            )

    def _headers(
        self, accept: str, conversation_id: str = "",
    ) -> tuple[tuple[str, str], ...]:
        headers = (
            ("Accept", accept),
            ("Authorization", f"Bearer {self._api_key}"),
            ("Content-Type", "application/json"),
            ("User-Agent", "Movix/0.1"),
        )
        go = next(
            preset for preset in AI_PROVIDER_PRESETS
            if preset.identity == "opencode_go"
        )
        if self._config.endpoint.rstrip("/") == go.endpoint:
            headers += ((
                "x-opencode-session", conversation_id or self._session_id,
            ),)
        return headers

    def _consume_stream(
        self,
        response: AiHttpResponse,
        request: AiChatRequest,
        *,
        emit: Callable[[AiStreamEvent], None],
        is_cancelled: Callable[[], bool],
    ) -> None:
        usage: AiUsage | None = None
        saw_payload = False
        saw_completion = False
        try:
            for line in response.iter_lines():
                if is_cancelled():
                    return
                payload = _sse_payload(line)
                if payload is _STREAM_DONE:
                    saw_completion = True
                    break
                if payload is None:
                    continue
                if isinstance(payload, AiFailure):
                    emit(
                        AiStreamEvent(
                            AiStreamEventKind.REQUEST_FAILED,
                            request.request_id,
                            failure=_sanitized(payload, self._api_key),
                        )
                    )
                    return
                saw_payload = True
                chunk = _stream_chunk(payload)
                if chunk.failure is not None:
                    emit(
                        AiStreamEvent(
                            AiStreamEventKind.REQUEST_FAILED,
                            request.request_id,
                            failure=_sanitized(
                                chunk.failure,
                                self._api_key,
                            ),
                        )
                    )
                    return
                if chunk.usage is not None:
                    usage = chunk.usage
                    emit(
                        AiStreamEvent(
                            AiStreamEventKind.USAGE_UPDATED,
                            request.request_id,
                            usage=chunk.usage,
                        )
                    )
                if chunk.text:
                    emit(
                        AiStreamEvent(
                            AiStreamEventKind.TEXT_DELTA,
                            request.request_id,
                            text=chunk.text,
                        )
                    )
                if chunk.finished:
                    saw_completion = True
        except Exception as error:  # noqa: BLE001 - mapped to a typed failure
            emit(
                AiStreamEvent(
                    AiStreamEventKind.REQUEST_FAILED,
                    request.request_id,
                    failure=_sanitized(
                        _transport_failure(error),
                        self._api_key,
                    ),
                )
            )
            return
        if is_cancelled():
            return
        if not saw_completion:
            # Success needs protocol evidence (`data: [DONE]` or a non-null
            # `finish_reason`). An empty body or an early EOF leaves the text
            # that already arrived in place and reports a typed failure, so a
            # truncated answer is never presented as finished.
            message = (
                "The provider stream ended before the completion event."
                if saw_payload
                else "The provider sent an empty stream."
            )
            emit(
                AiStreamEvent(
                    AiStreamEventKind.REQUEST_FAILED,
                    request.request_id,
                    failure=AiFailure(AiFailureCode.INVALID_RESPONSE, message),
                )
            )
            return
        emit(
            AiStreamEvent(
                AiStreamEventKind.REQUEST_FINISHED,
                request.request_id,
                status="finished",
                usage=usage,
            )
        )

    def _read_error_detail(self, response: AiHttpResponse) -> str:
        chunks: list[str] = []
        try:
            for line in response.iter_lines():
                chunks.append(line.decode("utf-8", "replace"))
                if sum(len(item) for item in chunks) > 4_000:
                    break
        except Exception:  # noqa: BLE001 - a detail read never fails the call
            pass
        return " ".join(part.strip() for part in chunks if part.strip())

    def _read_payload(self, response: AiHttpResponse) -> object:
        chunks = [line for line in response.iter_lines()]
        try:
            return json.loads(b"".join(chunks).decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            return None


_STREAM_DONE = object()


def _sse_payload(line: bytes) -> object:
    """Decode one SSE payload: a value, ``None`` to skip, or done."""

    try:
        text = line.decode("utf-8", "replace").strip()
    except Exception:  # noqa: BLE001 - a broken line is skipped, not fatal
        return None
    if not text or text.startswith(":"):
        return None
    if not text.startswith("data:"):
        return None
    data = text[len("data:"):].strip()
    if not data:
        return None
    if data == "[DONE]":
        return _STREAM_DONE
    try:
        return json.loads(data)
    except ValueError:
        return AiFailure(
            AiFailureCode.INVALID_RESPONSE,
            "The provider sent a stream payload this build cannot read.",
        )


@dataclass(frozen=True, slots=True)
class _StreamChunk:
    """One decoded SSE payload: text, usage, a failure or completion."""

    text: str = ""
    usage: AiUsage | None = None
    failure: AiFailure | None = None
    finished: bool = False


def _stream_chunk(payload: object) -> _StreamChunk:
    """Decode one stream payload into provider-neutral facts."""

    if not isinstance(payload, dict):
        return _StreamChunk(
            failure=AiFailure(
                AiFailureCode.INVALID_RESPONSE,
                "The provider sent a stream payload this build cannot read.",
            )
        )
    error = payload.get("error")
    if error is not None:
        detail = ""
        if isinstance(error, dict):
            message = error.get("message")
            if isinstance(message, str):
                detail = message
        return _StreamChunk(failure=AiFailure(AiFailureCode.PROVIDER, detail))
    usage_payload = payload.get("usage")
    if isinstance(usage_payload, dict):
        prompt = _token_count(usage_payload.get("prompt_tokens"))
        completion = _token_count(usage_payload.get("completion_tokens"))
        return _StreamChunk(
            usage=AiUsage(prompt_tokens=prompt, completion_tokens=completion)
        )
    choices = payload.get("choices")
    if not isinstance(choices, list):
        return _StreamChunk(
            failure=AiFailure(
                AiFailureCode.INVALID_RESPONSE,
                "The provider stream has no readable choices.",
            )
        )
    text = ""
    finished = False
    for choice in choices:
        if not isinstance(choice, dict):
            continue
        finish_reason = choice.get("finish_reason")
        if isinstance(finish_reason, str) and finish_reason:
            finished = True
        delta = choice.get("delta")
        if not isinstance(delta, dict):
            delta = choice.get("message")
        if not isinstance(delta, dict):
            continue
        content = delta.get("content")
        if isinstance(content, str) and content:
            text += content
    return _StreamChunk(text=text, finished=finished)


def _token_count(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return 0
    return value


def credential_binding_for(config: AiProviderConfig) -> str:
    """Return the binding token that ties a stored key to its target.

    The token is the provider kind plus the normalized endpoint (scheme and
    host are case-insensitive, a trailing slash is ignored). Model changes do
    not move the credential target, so they keep the stored key; an endpoint or
    provider-kind change makes any previously stored key unusable.
    """

    parts = urlsplit(config.endpoint.strip())
    scheme = (parts.scheme or "").lower()
    host = (parts.hostname or "").lower()
    origin = f"{scheme}://{host}" if host else scheme
    try:
        port = parts.port
    except ValueError:
        port = None
    if port is not None:
        origin = f"{origin}:{port}"
    path = (parts.path or "").rstrip("/")
    if parts.query:
        path = f"{path}?{parts.query}"
    return f"{config.provider.value}|{origin}{path}"


@dataclass(frozen=True, slots=True)
class AiProviderStatus:
    """What the Assistant settings and the Send entry may assume.

    ``has_api_key`` only reports that a credential record exists (so the user
    can still delete it); ``ready`` is the single usability signal and requires
    the record's binding to match the current endpoint.
    """

    config: AiProviderConfig
    has_api_key: bool
    ready: bool
    problem: AiFailureCode | None = None
    # ``vision_ready`` is the single signal an image request may rely on: the
    # provider is usable AND a separate image model was chosen. Pressing
    # Analyze with only the chat model configured must explain that choice
    # instead of sending images to a model that may not accept them.
    vision_ready: bool = False
    vision_problem: AiFailureCode | None = None


class AiProviderGateway:
    """Single owner of "configured provider + stored secret -> adapter".

    The gateway never caches the API key beyond one call and never exposes it:
    callers ask for a provider or for a status, not for the secret.
    """

    def __init__(
        self,
        *,
        settings_store: AiProviderSettingsStore,
        api_key_store: ApiKeyStore,
        transport: AiHttpTransport | None = None,
        provider_factory: (
            Callable[[AiProviderConfig, str | None], AiChatProvider] | None
        ) = None,
    ) -> None:
        self._settings = settings_store
        self._api_keys = api_key_store
        self._transport = transport
        # Development/test seam: production never installs it, so the product
        # path is always the API-key adapter below.
        self._provider_factory = provider_factory

    @classmethod
    def default(
        cls,
        *,
        settings_root: Path | None = None,
        credential_root: Path | None = None,
        transport: AiHttpTransport | None = None,
    ) -> AiProviderGateway:
        return cls(
            settings_store=AiProviderSettingsStore(
                default_ai_settings_root()
                if settings_root is None
                else settings_root
            ),
            api_key_store=default_api_key_store(credential_root),
            transport=transport,
        )

    def config(self) -> AiProviderConfig:
        """Return the stored configuration, or an empty one.

        This is a preference read that runs while a Workspace tab is being
        built, so *no* document problem may escape: a damaged, non-UTF-8 or
        unreadable document becomes "not configured" instead of a construction
        failure. The stored bytes are never rewritten here.
        """

        try:
            return self._settings.load()
        except AiProviderSettingsFailure:
            return AiProviderConfig()
        except Exception:  # noqa: BLE001 - a preference read never blocks a tab
            return AiProviderConfig()

    def status(self) -> AiProviderStatus:
        """Project what the Assistant may assume from the stored state.

        A stored credential is usable only when its binding matches the
        current endpoint, so a leftover key from a failed save can never make
        this report ready and can never reach a provider.
        """

        config = self.config()
        try:
            has_record = self._api_keys.present(config.provider.value)
        except ApiKeyFailure:
            return AiProviderStatus(
                config,
                has_api_key=False,
                ready=False,
                problem=AiFailureCode.CREDENTIAL_UNAVAILABLE,
            )
        if not config.is_complete():
            return AiProviderStatus(
                config,
                has_api_key=has_record,
                ready=False,
                problem=AiFailureCode.NOT_CONFIGURED,
            )
        if not has_record:
            return AiProviderStatus(
                config,
                has_api_key=False,
                ready=False,
                problem=AiFailureCode.MISSING_API_KEY,
            )
        try:
            self._api_keys.load(
                config.provider.value,
                binding=credential_binding_for(config),
            )
        except ApiKeyFailure as error:
            return AiProviderStatus(
                config,
                has_api_key=True,
                ready=False,
                problem=_api_key_failure(error).code,
            )
        return AiProviderStatus(
            config,
            has_api_key=True,
            ready=True,
            vision_ready=bool(config.vision_model),
            vision_problem=(
                None
                if config.vision_model
                else AiFailureCode.VISION_NOT_CONFIGURED
            ),
        )

    def save_config(self, config: AiProviderConfig) -> AiProviderStatus:
        """Persist only the non-secret configuration document."""

        self._settings.save(config.validated())
        return self.status()

    def save_settings(
        self,
        config: AiProviderConfig,
        *,
        api_key: str | None = None,
    ) -> AiProviderStatus:
        """Persist configuration and credential as one fail-closed change.

        The product settings page calls this instead of the two lower-level
        writers, because a half-applied change could pair a new endpoint with
        the previously stored key. Ordering rules:

        * a supplied key is written **before** the document, so a rejected key
          leaves the previous configuration/credential pair untouched and
          still consistent;
        * if the document write then fails, the key written by this call is
          removed again (it is our own value, no plaintext backup is involved)
          so the old document can never be used with the new credential;
        * changing the sending target without a new key attempts to remove the
          old key. Binding validation refuses any leftover record even when
          removal fails; deletion is cleanup rather than a safety condition.
        """

        validated = config.validated()
        stored = self.config()
        binding = credential_binding_for(validated)
        wrote_key = False
        if api_key is not None:
            try:
                self._api_keys.save(
                    validated.provider.value,
                    api_key,
                    binding=binding,
                )
            except ApiKeyFailure as error:
                # The document was not touched, so the previous configuration
                # and credential record stay a matching pair.
                raise AiProviderFailure(_api_key_failure(error)) from None
            wrote_key = True
        elif credential_binding_for(stored) != binding:
            # Removal is hygiene only. Safety comes from the binding: the old
            # record no longer matches this configuration, so it can never be
            # used even if this delete fails.
            try:
                self._api_keys.delete(stored.provider.value)
            except ApiKeyFailure:
                pass
        try:
            self._settings.save(validated)
        except AiProviderSettingsFailure:
            if wrote_key:
                try:
                    self._api_keys.delete(validated.provider.value)
                except ApiKeyFailure:
                    # A failed cleanup cannot pair the leftover key with the
                    # previous document: the record is bound to the new
                    # endpoint, the stored document still names the old one, so
                    # status stays not-ready and create_provider refuses it.
                    pass
            raise
        return self.status()

    def save_api_key(self, api_key: str) -> AiProviderStatus:
        """Store one key for the current endpoint (lower-level writer)."""

        config = self.config()
        try:
            self._api_keys.save(
                config.provider.value,
                api_key,
                binding=credential_binding_for(config),
            )
        except ApiKeyFailure as error:
            raise AiProviderFailure(_api_key_failure(error)) from None
        return self.status()

    def delete_api_key(self) -> AiProviderStatus:
        config = self.config()
        try:
            self._api_keys.delete(config.provider.value)
        except ApiKeyFailure as error:
            raise AiProviderFailure(_api_key_failure(error)) from None
        return self.status()

    def create_provider(self) -> AiChatProvider:
        """Build the adapter for these settings or raise a typed failure."""

        config = self.config()
        try:
            config = config.validated()
        except AiProviderConfigError as error:
            raise AiProviderFailure(
                AiFailure(AiFailureCode.INVALID_CONFIG, error.message)
            ) from None
        api_key: str | None = None
        if config.provider is AiProviderKind.API_KEY:
            try:
                api_key = self._api_keys.load(
                    config.provider.value,
                    binding=credential_binding_for(config),
                )
            except ApiKeyFailure as error:
                # A key stored for another endpoint is refused here, not just
                # hidden by the Send button.
                raise AiProviderFailure(_api_key_failure(error)) from None
        elif config.provider is not AiProviderKind.FAKE:
            raise AiProviderFailure(
                AiFailure(
                    AiFailureCode.UNSUPPORTED,
                    "This provider kind is not implemented in this build.",
                )
            )
        if self._provider_factory is not None:
            return self._provider_factory(config, api_key)
        if config.provider is AiProviderKind.FAKE:
            raise AiProviderFailure(
                AiFailure(
                    AiFailureCode.UNSUPPORTED,
                    "The development provider is not installed.",
                )
            )
        if api_key is None:
            raise AiProviderFailure(
                AiFailure(
                    AiFailureCode.MISSING_API_KEY,
                    "No API key is stored for this provider.",
                )
            )
        return ApiKeyChatProvider(
            config,
            api_key,
            transport=self._transport,
        )

    def test_connection(
        self,
        *,
        timeout_seconds: float = _DEFAULT_PROBE_TIMEOUT_SECONDS,
    ) -> AiFailure | None:
        """Probe the configured provider; return the failure or ``None``."""

        try:
            provider = self.create_provider()
        except AiProviderFailure as error:
            return error.failure
        try:
            provider.probe(timeout_seconds=timeout_seconds)
        except AiProviderFailure as error:
            return error.failure
        except Exception as error:  # noqa: BLE001 - never leak an adapter bug
            return AiFailure(
                AiFailureCode.PROVIDER,
                f"The provider test failed: {error.__class__.__name__}",
            )
        return None


def _api_key_failure(error: ApiKeyFailure) -> AiFailure:
    """Map one credential failure onto the provider failure vocabulary."""

    if error.code is ApiKeyFailureCode.MISSING:
        code = AiFailureCode.MISSING_API_KEY
    elif error.code is ApiKeyFailureCode.STORAGE_UNAVAILABLE:
        code = AiFailureCode.CREDENTIAL_UNAVAILABLE
    elif error.code is ApiKeyFailureCode.WRITE_FAILED:
        code = AiFailureCode.CREDENTIAL_WRITE
    elif error.code is ApiKeyFailureCode.DELETE_FAILED:
        code = AiFailureCode.CREDENTIAL_DELETE
    elif error.code is ApiKeyFailureCode.BINDING_MISMATCH:
        code = AiFailureCode.CREDENTIAL_BINDING
    elif error.code is ApiKeyFailureCode.UNBOUND:
        code = AiFailureCode.CREDENTIAL_BINDING
    elif error.code is ApiKeyFailureCode.INVALID_KEY:
        code = AiFailureCode.INVALID_CONFIG
    else:
        code = AiFailureCode.CREDENTIAL_UNAVAILABLE
    return AiFailure(code, error.message)
