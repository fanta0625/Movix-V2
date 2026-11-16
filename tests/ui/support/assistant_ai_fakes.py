"""Test doubles for the private Assistant AI gateway.

These are tests-only seams on the real production port/controller boundaries:
an in-memory credential store and an injected provider factory. No product path
installs them, and the product provider (API-key adapter over HTTP) is covered
separately with scripted HTTP bytes.
"""

from __future__ import annotations

from pathlib import Path

from movix.app._ai_credentials import (
    ApiKeyFailure,
    ApiKeyFailureCode,
    ApiKeyStore,
)
from movix.app._ai_provider import (
    AiAuthMode,
    AiProviderConfig,
    AiProviderGateway,
    AiProviderKind,
    AiProviderSettingsFailure,
    AiProviderSettingsFailureCode,
    AiProviderSettingsStore,
)
from movix.app._ai_provider_fakes import FakeChatProvider, FakeChatScript


class MemoryApiKeyStore(ApiKeyStore):
    """In-memory credential store: never a product fallback.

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


class FailingApiKeyStore(MemoryApiKeyStore):
    """Memory store whose writes/removals can be made to fail on demand."""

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


class FailingSettingsStore(AiProviderSettingsStore):
    """Settings document store whose write can be made to fail on demand."""

    def __init__(self, root: Path | None) -> None:
        super().__init__(root)
        self.fail_save = False

    def save(self, config: AiProviderConfig) -> None:
        if self.fail_save:
            raise AiProviderSettingsFailure(
                AiProviderSettingsFailureCode.WRITE_FAILED,
                "The AI settings could not be written.",
            )
        super().save(config)


class FakeAssistantProviders:
    """Hand out scripted fake providers and remember every one of them."""

    def __init__(self, script: FakeChatScript | None = None) -> None:
        self.script = FakeChatScript() if script is None else script
        self.providers: list[FakeChatProvider] = []
        self.configs: list[AiProviderConfig] = []
        self.api_keys: list[str | None] = []

    def factory(self, config, api_key) -> FakeChatProvider:
        self.configs.append(config)
        self.api_keys.append(api_key)
        provider = FakeChatProvider(self.script)
        self.providers.append(provider)
        return provider

    def use_script(self, script: FakeChatScript) -> FakeChatScript:
        self.script = script
        return script


def assistant_config(
    *,
    provider: AiProviderKind = AiProviderKind.API_KEY,
    model: str = "gpt-test",
    endpoint: str = "https://api.example.com/v1",
    vision_model: str = "",
) -> AiProviderConfig:
    return AiProviderConfig(
        provider=provider,
        auth_mode=AiAuthMode.API_KEY,
        model=model,
        endpoint=endpoint,
        vision_model=vision_model,
    )


def make_assistant_gateway(
    directory: Path,
    *,
    providers: FakeAssistantProviders | None = None,
    configured: bool = True,
    provider: AiProviderKind = AiProviderKind.API_KEY,
    model: str = "gpt-test",
    endpoint: str = "https://api.example.com/v1",
    vision_model: str = "",
    api_key: str = "sk-test-not-a-real-key",
    key_store: MemoryApiKeyStore | None = None,
    settings_store: AiProviderSettingsStore | None = None,
) -> tuple[AiProviderGateway, FakeAssistantProviders, MemoryApiKeyStore]:
    """Build one real gateway with a scripted adapter for UI tests."""

    owner = FakeAssistantProviders() if providers is None else providers
    keys = MemoryApiKeyStore() if key_store is None else key_store
    gateway = AiProviderGateway(
        settings_store=(
            AiProviderSettingsStore(directory / "assistant-ai")
            if settings_store is None
            else settings_store
        ),
        api_key_store=keys,
        provider_factory=owner.factory,
    )
    if configured:
        gateway.save_settings(
            assistant_config(
                provider=provider,
                model=model,
                endpoint=endpoint,
                vision_model=vision_model,
            ),
            api_key=api_key,
        )
    return gateway, owner, keys
