from __future__ import annotations

from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def _parse_csv(raw: str) -> tuple[str, ...]:
    return tuple(item.strip() for item in raw.split(",") if item.strip())


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=True,
    )

    APP_ENV: Literal["local", "test", "production"] = "local"
    PROVIDER_MODE: Literal["fake", "live"] = "fake"
    SARVAM_API_KEY: str = ""
    GEMINI_API_KEY: str = ""
    PUBLIC_ORIGIN: str = "http://127.0.0.1:8000"
    ALLOWED_ORIGINS: str = ""
    DATA_DIR: Path = Path("./data")
    SESSION_TTL_DAYS: int = Field(default=14, ge=1, le=90)
    DEMO_CLOCK_ENABLED: bool = False
    PRISM_ENABLED: bool = False
    CAPTIONS_ENABLED: bool = False
    PRONUNCIATION_DICT_ID: str = ""
    VOICE_EN_IN_PROSECUTOR: str = "simran_en_customer"
    VOICE_EN_IN_JUDGE: str = "simran_en_customer"
    VOICE_HI_IN_PROSECUTOR: str = "shubh_hi_customer"
    VOICE_HI_IN_JUDGE: str = "aparna_hi_customer"
    DAILY_PROVIDER_CALL_LIMIT: int = Field(default=200, ge=0)
    SESSION_PAID_CALL_LIMIT: int = Field(default=20, ge=0)
    DAILY_BUDGET_INR: str = "0"
    SESSION_BUDGET_INR: str = "0"
    RATE_CARD_VERSION: str = "2026-12-23"
    RATE_CARD_EXPIRES_AT: datetime = datetime(2027, 1, 1, 0, 0, 0, tzinfo=UTC)
    CACHE_HMAC_SECRET: str = ""
    CACHE_HMAC_VERSION: str = "v1"
    MAX_ACTIVE_JOBS: int = Field(default=3, ge=1, le=32)
    SHARE_SIGNING_KEY: str = ""
    TRUSTED_PROXIES: str = ""
    PROSECUTOR_MODEL: str = "sarvam-105b-conversations"
    JUDGE_MODEL: str = "sarvam-105b"
    JUDGE_REASONING_EFFORT: Literal["low", "medium", "high", "none"] = "none"
    JUDGE_MAX_TOKENS: int = Field(default=1024, ge=128, le=8192)
    PROSECUTOR_MAX_TOKENS: int = Field(default=320, ge=64, le=2048)
    PARSE_MODEL: str = "sarvam-vision-v1"
    STT_MODEL: str = "saaras:v4"
    TTS_MODEL: str = "bulbul:v4-flash"
    PRISM_MODEL: str = "sarvam-prism"
    TRANSLATE_MODEL: str = "mayura:v1"
    PROMPT_VERSION: str = "v2"
    SCHEMA_VERSION: str = "v1"
    RATE_LIMIT_CASES_PER_SESSION_HOUR: int = Field(default=5, ge=1)
    RATE_LIMIT_CASES_PER_IP_HOUR: int = Field(default=20, ge=1)
    RATE_LIMIT_WRITES_PER_SESSION_MIN: int = Field(default=30, ge=1)
    RATE_LIMIT_SESSIONS_PER_IP_HOUR: int = Field(default=30, ge=1)
    WORKER_POLL_INTERVAL_SECONDS: float = Field(default=0.25, gt=0.01, le=30.0)
    WORKER_LEASE_SECONDS: int = Field(default=90, ge=10, le=600)
    WORKER_HEARTBEAT_SECONDS: int = Field(default=20, ge=5, le=120)
    PARSE_POLL_INTERVAL_SECONDS: int = Field(default=5, ge=1, le=30)
    PARSE_TIMEOUT_SECONDS: int = Field(default=180, ge=10, le=600)
    PRISM_DEADLINE_SECONDS: float = Field(default=2.0, gt=0.1, le=15.0)
    ALLOW_PUBLIC_SAMPLE_CACHE: bool = False
    DATABASE_URL_OVERRIDE: str = ""
    DISABLE_WORKER: bool = False

    @field_validator("RATE_CARD_EXPIRES_AT", mode="after")
    @classmethod
    def _ensure_utc(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)

    @property
    def allowed_origins(self) -> tuple[str, ...]:
        origins = {self.PUBLIC_ORIGIN.rstrip("/")}
        origins.update(o.rstrip("/") for o in _parse_csv(self.ALLOWED_ORIGINS))
        loopback = {"http://127.0.0.1:8000", "http://localhost:8000"}
        if self.APP_ENV == "local" and self.PUBLIC_ORIGIN.rstrip("/") in loopback:
            origins.update(loopback)
        return tuple(sorted(origins))

    @property
    def trusted_proxies(self) -> tuple[str, ...]:
        return _parse_csv(self.TRUSTED_PROXIES)

    @property
    def sqlite_path(self) -> Path:
        return self.DATA_DIR / "book_adalat.sqlite3"

    @property
    def sqlite_url(self) -> str:
        if self.DATABASE_URL_OVERRIDE:
            return self.DATABASE_URL_OVERRIDE
        resolved = self.sqlite_path.resolve().as_posix()
        return f"sqlite:///{resolved}"

    @property
    def private_files_dir(self) -> Path:
        return self.DATA_DIR / "private"

    @property
    def is_production(self) -> bool:
        return self.APP_ENV == "production"

    @property
    def cookie_secure(self) -> bool:
        return self.is_production or self.PUBLIC_ORIGIN.startswith("https://")

    @property
    def daily_budget_nano_inr(self) -> int:
        from book_adalat.domain.pricing import parse_inr_to_nano_inr

        return parse_inr_to_nano_inr(self.DAILY_BUDGET_INR)

    @property
    def session_budget_nano_inr(self) -> int:
        from book_adalat.domain.pricing import parse_inr_to_nano_inr

        return parse_inr_to_nano_inr(self.SESSION_BUDGET_INR)

    @property
    def effective_cache_hmac_secret(self) -> bytes:
        if self.CACHE_HMAC_SECRET:
            return self.CACHE_HMAC_SECRET.encode("utf-8")
        if self.APP_ENV == "production":
            raise ValueError("CACHE_HMAC_SECRET is required in production.")
        # Local/test deterministic fallback only when non-production.
        return b"book-adalat-local-dev-hmac-secret-not-for-production"

    def speaker_for(self, locale: str, role: Literal["prosecutor", "judge"]) -> str | None:
        key = f"VOICE_{locale.replace('-', '_').upper()}_{role.upper()}"
        value = getattr(self, key, "")
        return value.strip() or None

    def ensure_data_dir(self) -> None:
        self.DATA_DIR.mkdir(parents=True, exist_ok=True)
        self.private_files_dir.mkdir(parents=True, exist_ok=True)

    def validate_startup(self) -> None:
        # Validate budget strings eagerly.
        _ = self.daily_budget_nano_inr
        _ = self.session_budget_nano_inr

        if self.PROVIDER_MODE == "live" and not self.SARVAM_API_KEY.strip():
            raise ValueError("PROVIDER_MODE=live requires SARVAM_API_KEY to be set.")

        if self.is_production:
            if self.PROVIDER_MODE == "fake":
                raise ValueError("Production mode refuses PROVIDER_MODE=fake.")
            if not self.PUBLIC_ORIGIN.startswith("https://"):
                raise ValueError("Production mode requires an HTTPS PUBLIC_ORIGIN.")
            if "*" in self.allowed_origins:
                raise ValueError("Production mode forbids wildcard origins.")
            if not self.CACHE_HMAC_SECRET.strip():
                raise ValueError("Production mode requires CACHE_HMAC_SECRET.")
            if not self.SHARE_SIGNING_KEY.strip():
                raise ValueError("Production mode requires SHARE_SIGNING_KEY.")
            if not self.SARVAM_API_KEY.strip():
                raise ValueError("Production mode requires SARVAM_API_KEY.")

        if (
            self.APP_ENV == "production"
            and self.WORKER_HEARTBEAT_SECONDS >= self.WORKER_LEASE_SECONDS
        ):
            raise ValueError("WORKER_HEARTBEAT_SECONDS must be smaller than WORKER_LEASE_SECONDS.")


@lru_cache(maxsize=1)
def load_settings() -> Settings:
    return Settings()
