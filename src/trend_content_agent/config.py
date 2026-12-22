"""Environment-backed configuration. Secrets come only from env / .env — never hardcode them."""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


Channel = Literal["facebook", "instagram", "tiktok"]
SUPPORTED_CHANNELS: tuple[Channel, ...] = ("facebook", "instagram", "tiktok")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Monid — https://api.monid.ai (Bearer monid_live_…)
    monid_api_key: str = Field(default="", validation_alias="MONID_API_KEY")
    monid_base_url: str = Field(
        default="https://api.monid.ai",
        validation_alias="MONID_BASE_URL",
    )
    # Free Social paths are documented as /free/{platform}/… on
    # https://monid.ai/lp/free-social-api — confirm provider slug via discover.
    monid_free_provider: str = Field(default="free", validation_alias="MONID_FREE_PROVIDER")

    # AiToEarn International — https://aitoearn.ai (X-Api-Key)
    aitoearn_api_key: str = Field(default="", validation_alias="AITOEARN_API_KEY")
    aitoearn_base_url: str = Field(
        default="https://aitoearn.ai",
        validation_alias="AITOEARN_BASE_URL",
    )
    aitoearn_facebook_account_id: str = Field(
        default="",
        validation_alias="AITOEARN_FACEBOOK_ACCOUNT_ID",
    )
    aitoearn_instagram_account_id: str = Field(
        default="",
        validation_alias="AITOEARN_INSTAGRAM_ACCOUNT_ID",
    )
    aitoearn_tiktok_account_id: str = Field(
        default="",
        validation_alias="AITOEARN_TIKTOK_ACCOUNT_ID",
    )

    # Local Qwen via Ollama — this is a model name, not an API key.
    # Install: https://ollama.com  then: ollama pull qwen2.5:7b
    ollama_base_url: str = Field(
        default="http://127.0.0.1:11434",
        validation_alias="OLLAMA_BASE_URL",
    )
    ollama_model: str = Field(default="qwen2.5:7b", validation_alias="OLLAMA_MODEL")
    llm_enabled: bool = Field(default=True, validation_alias="LLM_ENABLED")

    niche_prompt: str = Field(
        default=(
            "men's backpack branding and sales content for Facebook, Instagram, and TikTok"
        ),
        validation_alias="NICHE_PROMPT",
    )
    content_channels: str = Field(
        default="facebook,instagram,tiktok",
        validation_alias="CONTENT_CHANNELS",
    )
    search_queries: str = Field(
        default="men's backpack,backpack for men,everyday carry backpack,travel backpack men",
        validation_alias="SEARCH_QUERIES",
    )
    dry_run: bool = Field(default=True, validation_alias="DRY_RUN")
    top_hooks: int = Field(default=5, ge=1, le=50, validation_alias="TOP_HOOKS")

    @field_validator("aitoearn_base_url")
    @classmethod
    def _reject_china_site(cls, value: str) -> str:
        normalized = value.rstrip("/")
        if "aitoearn.cn" in normalized.lower():
            raise ValueError(
                "This project is locked to AiToEarn international (aitoearn.ai). "
                "Do not use aitoearn.cn."
            )
        return normalized

    @property
    def channels(self) -> list[Channel]:
        raw = [c.strip().lower() for c in self.content_channels.split(",") if c.strip()]
        allowed: list[Channel] = []
        for c in raw:
            if c in SUPPORTED_CHANNELS:
                allowed.append(c)  # type: ignore[arg-type]
        return allowed or ["facebook", "instagram", "tiktok"]

    @property
    def queries(self) -> list[str]:
        return [q.strip() for q in self.search_queries.split(",") if q.strip()]

    def require_monid(self) -> None:
        if not self.monid_api_key.strip():
            raise RuntimeError(
                "MONID_API_KEY is missing. Create one at "
                "https://app.monid.ai/access/api-keys and set it in .env"
            )

    def require_aitoearn(self) -> None:
        if not self.aitoearn_api_key.strip():
            raise RuntimeError(
                "AITOEARN_API_KEY is missing. Create one at "
                "https://aitoearn.ai (Developer → API Keys) and set it in .env"
            )


@lru_cache
def get_settings() -> Settings:
    return Settings()
