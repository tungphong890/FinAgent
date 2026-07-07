"""Central configuration. All tunables live here or in .env — never hardcoded in agents."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_prefix="FINAGENT_",
        extra="ignore",
    )

    # --- LLM ---
    llm_provider: str = "gemini"  # gemini | groq | mock
    model_fast: str = "gemini-2.5-flash"
    model_smart: str = "gemini-2.5-pro"
    llm_rpm: int = 10  # free-tier friendly requests/minute, shared across agents
    llm_max_retries: int = 5
    max_tokens_per_section: int = 8192

    # --- Workflow ---
    debate_rounds: int = 1
    extraction_quality_threshold: float = 0.7
    max_validation_retries: int = 1

    # --- Paths ---
    db_path: str = "data/finagent.db"
    upload_dir: str = "data/uploads"
    output_dir: str = "data/outputs"
    checkpoint_db: str = "data/finagent_checkpoints.db"

    # --- Logging ---
    log_level: str = "INFO"

    # API keys are read without the FINAGENT_ prefix
    google_api_key: str = ""
    google_api_key_backup: str = ""   # rotated in on quota/auth failure
    groq_api_key: str = ""

    def resolve(self, rel: str) -> Path:
        p = Path(rel)
        return p if p.is_absolute() else PROJECT_ROOT / p

    def google_keys(self) -> list[str]:
        """Ordered, de-duplicated list of usable Google API keys."""
        seen: list[str] = []
        for key in (self.google_api_key, self.google_api_key_backup):
            if key and key not in seen:
                seen.append(key)
        return seen


class _KeySettings(BaseSettings):
    """Unprefixed secrets (GOOGLE_API_KEY, GROQ_API_KEY)."""

    model_config = SettingsConfigDict(env_file=PROJECT_ROOT / ".env", extra="ignore")

    google_api_key: str = ""
    google_api_key_backup: str = ""
    groq_api_key: str = ""


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    keys = _KeySettings()
    settings.google_api_key = settings.google_api_key or keys.google_api_key
    settings.google_api_key_backup = (
        settings.google_api_key_backup or keys.google_api_key_backup)
    settings.groq_api_key = settings.groq_api_key or keys.groq_api_key
    for rel in (settings.upload_dir, settings.output_dir):
        settings.resolve(rel).mkdir(parents=True, exist_ok=True)
    settings.resolve(settings.db_path).parent.mkdir(parents=True, exist_ok=True)
    return settings
