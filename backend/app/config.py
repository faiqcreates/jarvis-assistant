"""Settings loaded from `.env` (never from code).

The keys are SecretStr so they cannot be printed or logged by accident.
"""

from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]
LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    llm_provider: Literal["groq", "ollama"] = "groq"
    groq_api_key: SecretStr = SecretStr("")
    groq_model: str = Field("openai/gpt-oss-20b", min_length=1)
    # Web search. Empty: the switch can't be turned on.
    tavily_api_key: SecretStr = SecretStr("")
    ollama_url: str = "http://127.0.0.1:11434"
    ollama_model: str = Field("qwen3:1.7b", min_length=1)
    jarvis_port: int = Field(8765, ge=1024, le=65535)
    jarvis_data_dir: Path = PROJECT_ROOT / "data"
    jarvis_request_timeout: float = Field(120.0, gt=0, le=600)
    stt_model: Literal["small.en", "base.en"] = "small.en"
    stt_threads: int = Field(2, ge=1, le=32)
    # Checked by app.tools.paths. A problem turns file tools off; it doesn't stop JARVIS.
    jarvis_allowed_folder: str = ""

    @field_validator("ollama_model")
    @classmethod
    def ollama_model_must_be_local(cls, value: str) -> str:
        """Early hint only: OllamaProvider.check asks Ollama whether the model is remote."""
        if value.lower().endswith((":cloud", "-cloud")):
            raise ValueError("cloud models aren't allowed; choose one that runs on this computer")
        return value

    @field_validator("ollama_url")
    @classmethod
    def ollama_must_be_local(cls, value: str) -> str:
        """Private data goes to Ollama, so Ollama must be on this computer."""
        parsed = urlparse(value)
        if parsed.scheme != "http" or parsed.hostname not in LOCAL_HOSTS:
            raise ValueError(
                "OLLAMA_URL must be http://127.0.0.1:<port> or http://localhost:<port>"
            )
        return value.rstrip("/")
