from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

# backend/app/core/settings.py -> repository root
REPO_ROOT = Path(__file__).resolve().parents[3]

PositiveInt = Annotated[int, Field(gt=0)]


class Settings(BaseSettings):
    """Runtime configuration (Technical Design §3). Relative paths resolve against the repo root."""

    model_config = SettingsConfigDict(
        env_file=REPO_ROOT / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    app_env: Literal["development", "test", "production"] = "development"
    data_dir: Path = Path("./data")
    sample_data_dir: Path = Path("./sample_data")
    # Built SPA (frontend/dist) served by the API in the single-container deployment.
    frontend_dist: Path | None = None
    cors_origins: Annotated[list[str], NoDecode] = ["http://localhost:5173"]

    # Derived from data_dir when unset, so tests and deployments only need DATA_DIR.
    database_url: str | None = None
    qdrant_path: Path | None = None
    qdrant_collection: str = "meetiq_chunks_v1"
    embedding_cache_dir: Path | None = None

    llm_base_url: str = "https://api.groq.com/openai/v1"
    llm_api_key: SecretStr | None = None
    llm_model: str = "openai/gpt-oss-120b"
    llm_max_output_tokens: PositiveInt = 1000
    llm_timeout_seconds: PositiveInt = 45
    # gpt-oss reasoning tokens count against the output budget; low keeps JSON from truncating.
    llm_reasoning_effort: Literal["low", "medium", "high"] | None = "low"

    audio_enabled: bool = False
    transcription_base_url: str = "https://api.groq.com/openai/v1"
    # When unset, the LLM key is reused only if the LLM points at the same endpoint.
    transcription_api_key: SecretStr | None = None
    transcription_model: str = "whisper-large-v3-turbo"
    transcription_timeout_seconds: PositiveInt = 120
    audio_max_bytes: PositiveInt = 24_000_000
    debug_retrieval: bool = False

    embedding_model: str = "BAAI/bge-small-en-v1.5"
    sparse_model: str = "Qdrant/bm25"

    chunk_target_tokens: PositiveInt = 320
    chunk_max_tokens: PositiveInt = 480
    chunk_overlap_turns: Annotated[int, Field(ge=0)] = 1
    dense_top_k: PositiveInt = 20
    sparse_top_k: PositiveInt = 20
    rrf_k: PositiveInt = 60
    final_top_k: PositiveInt = 8
    evidence_token_budget: PositiveInt = 3500
    insights_token_budget: PositiveInt = 6000
    chat_history_exchanges: Annotated[int, Field(ge=0)] = 4

    upload_max_bytes: PositiveInt = 2_097_152
    upload_max_files: PositiveInt = 5
    question_max_chars: PositiveInt = 2000
    selected_meetings_max: PositiveInt = 50

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value

    @field_validator("llm_api_key", "transcription_api_key", mode="before")
    @classmethod
    def _blank_key_is_none(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @model_validator(mode="after")
    def _resolve_paths(self) -> Self:
        if self.chunk_target_tokens > self.chunk_max_tokens:
            raise ValueError("CHUNK_TARGET_TOKENS must not exceed CHUNK_MAX_TOKENS")
        self.data_dir = _resolve(self.data_dir)
        self.sample_data_dir = _resolve(self.sample_data_dir)
        if self.frontend_dist is not None:
            self.frontend_dist = _resolve(self.frontend_dist)
        self.qdrant_path = _resolve(self.qdrant_path or self.data_dir / "vectors")
        self.embedding_cache_dir = _resolve(self.embedding_cache_dir or self.data_dir / "models")
        if self.database_url is None:
            self.database_url = f"sqlite:///{(self.data_dir / 'meetiq.db').as_posix()}"
        elif self.database_url.startswith("sqlite:///") and not self.database_url.startswith(
            "sqlite:////"
        ):
            db_path = Path(self.database_url.removeprefix("sqlite:///"))
            self.database_url = f"sqlite:///{_resolve(db_path).as_posix()}"
        return self

    @property
    def effective_transcription_key(self) -> SecretStr | None:
        """TECHNICAL_DESIGN §3: never send the LLM key to a different provider endpoint."""
        if self.transcription_api_key is not None:
            return self.transcription_api_key
        same_endpoint = self.llm_base_url.rstrip("/") == self.transcription_base_url.rstrip("/")
        return self.llm_api_key if same_endpoint else None

    @property
    def llm_configured(self) -> bool:
        return self.llm_api_key is not None


def _resolve(path: Path) -> Path:
    return path if path.is_absolute() else (REPO_ROOT / path).resolve()
