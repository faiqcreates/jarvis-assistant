"""Privacy rule: private data only goes to the local model."""

import pytest

from app.model.base import ProviderError
from app.model.router import ModelRouter, Sensitivity
from conftest import FakeProvider


def test_private_data_refused_by_cloud_provider() -> None:
    router = ModelRouter(FakeProvider(name="groq", is_local=False))
    with pytest.raises(ProviderError) as info:
        router.select(Sensitivity.PRIVATE)
    assert info.value.code == "privacy_blocked"
    assert "LLM_PROVIDER=ollama" in info.value.message


def test_private_data_allowed_on_local_provider() -> None:
    local = FakeProvider(name="ollama", is_local=True)
    assert ModelRouter(local).select(Sensitivity.PRIVATE) is local


@pytest.mark.parametrize("is_local", [True, False])
def test_synthetic_data_allowed_on_either(is_local: bool) -> None:
    provider = FakeProvider(is_local=is_local)
    assert ModelRouter(provider).select(Sensitivity.SYNTHETIC) is provider
