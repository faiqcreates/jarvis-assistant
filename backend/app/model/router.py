"""Chooses the provider for a request and enforces the privacy rule.

Rule (master plan): real email, client data and private files go only to the local model.
"""

from enum import StrEnum

from app.model.base import ChatProvider, ProviderError


class Sensitivity(StrEnum):
    SYNTHETIC = "synthetic"
    PRIVATE = "private"


class ModelRouter:
    def __init__(self, provider: ChatProvider) -> None:
        self._provider = provider

    @property
    def provider(self) -> ChatProvider:
        return self._provider

    def select(self, sensitivity: Sensitivity) -> ChatProvider:
        if sensitivity is Sensitivity.PRIVATE and not self._provider.is_local:
            raise ProviderError(
                "privacy_blocked",
                "This request includes private data, so it can only use the local model. "
                "Set LLM_PROVIDER=ollama in .env.",
            )
        return self._provider
