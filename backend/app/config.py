"""Settings. Every value can be overridden in the project's .env file."""
import os
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Application settings loaded from environment variables or .env."""

    model_config = SettingsConfigDict(env_file=PROJECT_DIR / ".env", case_sensitive=True, extra="ignore")

    # Server. 127.0.0.1 keeps Codemaster private to this computer.
    HOST: str = "127.0.0.1"
    PORT: int = 8000
    API_KEY: str = ""  # Required only if HOST is opened to other computers
    ALLOWED_ORIGINS: str = "http://localhost:3000,http://localhost:8080"

    # Everything Codemaster stores (index, memory, logs) lives in this one folder
    CODEMASTER_DATA_DIR: str = str(PROJECT_DIR / "data")

    # Models
    LLM_PROVIDER: str = "ollama"
    OLLAMA_HOST: str = "http://127.0.0.1:11434"
    OLLAMA_BASE_URL: str = ""
    OLLAMA_ENABLED: bool = True
    OLLAMA_TIMEOUT: float = 300.0
    CODE_MODEL: str = "qwen2.5-coder:7b"
    FAST_MODEL: str = "qwen2.5-coder:1.5b"
    OPENAI_API_KEY: str = ""
    OPENAI_MODEL: str = "gpt-4o-mini"

    # Generation. NUM_CTX is the prompt + answer budget in tokens.
    GENERATION_TEMPERATURE: float = 0.1
    GENERATION_TOP_P: float = 0.9
    GENERATION_TOP_K: int = 40
    GENERATION_TIMEOUT: float = 300.0
    NUM_CTX: int = 8192

    # Document search (RAG). EMBEDDINGS="hash" is a word-matching stand-in for tests.
    EMBEDDINGS: str = "ollama"
    EMBED_MODEL: str = "nomic-embed-text"
    # How close a match must be (0-1). Code requests are stricter: unrelated text
    # slows the model down and can lead it astray.
    RELEVANCE_MIN: float = 0.6
    RELEVANCE_MIN_CODE: float = 0.68
    CONTEXT_CHUNKS: int = 3
    CONTEXT_CHARS: int = 3600

    # Memory: how much recent conversation is sent with each question
    HISTORY_TURNS: int = 6
    HISTORY_CHARS: int = 3000

    MAX_PROMPT_LENGTH: int = 20000
    MAX_CODE_LENGTH: int = 50000

    MCP_ALLOWED_HOSTS: str = ""
    MCP_ALLOWED_ORIGINS: str = ""


settings = Settings()


def data_dir() -> Path:
    path = Path(os.getenv("CODEMASTER_DATA_DIR") or settings.CODEMASTER_DATA_DIR).resolve()
    path.mkdir(parents=True, exist_ok=True)
    return path


def ollama_url() -> str:
    """Return a URL a client can use, whatever form OLLAMA_HOST was written in."""
    url = (
        os.getenv("OLLAMA_BASE_URL")
        or os.getenv("OLLAMA_HOST")
        or settings.OLLAMA_BASE_URL
        or settings.OLLAMA_HOST
    ).strip().rstrip("/")
    if "://" not in url:
        url = f"http://{url}"
    url = url.replace("://0.0.0.0", "://127.0.0.1")
    if url.count(":") == 1:
        url += ":11434"
    return url
