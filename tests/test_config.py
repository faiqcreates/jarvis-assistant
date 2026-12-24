"""Settings come from .env / environment, with safe defaults."""

import pytest
from pydantic import ValidationError

from app.config import Settings
from conftest import FAKE_KEY, make_settings


def test_defaults(tmp_path) -> None:
    s = Settings(_env_file=None)
    assert s.llm_provider == "groq"
    assert s.groq_model == "openai/gpt-oss-20b"
    assert s.ollama_model == "qwen3:1.7b"
    assert s.ollama_url == "http://127.0.0.1:11434"
    assert s.jarvis_port == 8765


def test_groq_model_comes_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GROQ_MODEL", "openai/gpt-oss-120b")
    assert Settings(_env_file=None).groq_model == "openai/gpt-oss-120b"


def test_groq_model_comes_from_env_file(tmp_path) -> None:
    env = tmp_path / ".env"
    env.write_text("GROQ_MODEL=qwen/qwen3.8-27b\nLLM_PROVIDER=ollama\n", encoding="utf-8")
    s = Settings(_env_file=env)
    assert s.groq_model == "qwen/qwen3.8-27b"
    assert s.llm_provider == "ollama"


@pytest.mark.parametrize(
    "url",
    [
        "http://192.168.1.20:11434",
        "https://127.0.0.1:11434",
        "http://example.com:11434",
        "file:///x",
    ],
)
def test_ollama_url_must_be_local(url: str) -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, ollama_url=url)


def test_localhost_ollama_url_allowed() -> None:
    assert Settings(_env_file=None, ollama_url="http://localhost:11434/").ollama_url == (
        "http://localhost:11434"
    )


def test_unknown_provider_rejected() -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, llm_provider="openai")


def test_key_is_masked_when_printed(tmp_path) -> None:
    s = make_settings(tmp_path)
    assert FAKE_KEY not in repr(s)
    assert FAKE_KEY not in str(s)
    assert FAKE_KEY not in s.model_dump_json()
    assert s.groq_api_key.get_secret_value() == FAKE_KEY


@pytest.mark.parametrize("model", ["gpt-oss:120b-cloud", "some-model:cloud"])
def test_ollama_cloud_models_rejected(model: str) -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, ollama_model=model)
