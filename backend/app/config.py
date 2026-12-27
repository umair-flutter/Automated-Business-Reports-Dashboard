"""Central configuration, loaded from environment variables / .env."""
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Database: Supabase Postgres in production, SQLite for local dev/tests.
    database_url: str = "sqlite:///./reports.db"

    # Security
    jwt_secret: str = "change-me-in-production"
    jwt_expire_hours: int = 24 * 7
    # Fernet key used to encrypt connector credentials at rest.
    # Generate with: python -c "from cryptography.fernet import Fernet;print(Fernet.generate_key().decode())"
    encryption_key: str = ""

    # App
    app_base_url: str = "http://localhost:3000"
    cors_origins: str = "http://localhost:3000"
    enable_scheduler: bool = True
    outbox_dir: str = "./outbox"  # emails are written here when Resend is not configured
    # Create the demo agency + 90 days of demo data on first start (for hosts with no shell, e.g. Render free).
    seed_demo_on_start: bool = False

    # AI (Claude)
    anthropic_api_key: str = ""
    ai_model: str = "claude-opus-5-5"

    # Email (Resend)
    resend_api_key: str = ""
    email_from: str = "Reports <reports@example.com>"

    # Connector API versions (bump here when platforms deprecate versions)
    meta_api_version: str = "v23.0"
    google_ads_api_version: str = "v21"
    shopify_api_version: str = "2025-10"
    google_ads_developer_token: str = ""
    google_oauth_client_id: str = ""
    google_oauth_client_secret: str = ""

    # Sync behaviour
    sync_hour_local: int = 2           # nightly sync at 2am client time
    weekly_report_hour_local: int = 8  # Monday 8am client time
    lookback_days: int = 3             # re-pull recent days: ad platforms restate late conversions
    backfill_days: int = 90
    max_catchup_days: int = 90  # after downtime, re-sync every missed day up to this many

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
