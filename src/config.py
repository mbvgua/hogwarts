"""
defines the main settings to be used within the application. we utilize
"pydantic_settings" and not the classic "python_dotenv" module as it provides
better type hinting among other things.

the settings object is deliberately free of any filesystem side effects so that
tests can point DATABASE_URL at a throwaway database before anything is imported.
"""

from functools import lru_cache
from pathlib import Path
import secrets

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

# repository root, resolved from this file's location (src/config.py -> parent)
BASE_DIR = Path(__file__).resolve().parent


class Settings(BaseSettings):
    """
    class containing the application settings. Includes:
        * database_url: string - SQLAlchemy connection string
        * secret_key: string - signs the session cookie
        * session_max_age: int - session lifetime in seconds
        * templates_dir / static_dir: paths used by the file serving mounts
        * demo_* : the demo account created and reset by scripts/seed.py
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # --- misc app settings ---------------------------------------------------
    app_name: str = "Sowcrates"
    environment: str

    # --- database ------------------------------------------------------------
    production_database_url: str

    # --- session handling -----------------------------------------------------
    session_cookie_name: str = "sowcrates_session"
    session_max_age: int = 60 * 60 * 8  # 8 hours
    session_https_only: bool  # set True behind TLS in production, False in local dev
    secret_key: SecretStr
    # doesnt work in Vercel, only local dev
    # secret_key: SecretStr = SecretStr(secrets.token_hex(32))

    # --- filesystem -----------------------------------------------------------
    static_dir: Path = BASE_DIR / "static"
    templates_dir: Path = BASE_DIR / "templates"

    # --- images ---------------------------------------------------------------
    max_upload_size_bytes: int = 5 * 1024 * 1024  # 5MB

    # --- aws credentials(now for neondb) --------------------------------------
    aws_bucket_name: str
    aws_region: str
    aws_access_key_id: SecretStr | None = None
    aws_secret_access_key: SecretStr | None = None
    aws_endpoint_url_s3: SecretStr | None = None

    # --- demo account ---------------------------------------------------------
    # NOTE: only used by scripts/seed.py. the demo account owns the sample farm
    # records and is the only account --reset is allowed to delete.
    demo_username: str
    demo_email: str
    demo_password: str

    # --- user contact details ------------------------------------------------
    username: str
    email: str
    phone_number: str

    # --- contact form email (SMTP) -------------------------------------------
    # supply these in .env to enable the contact form; an empty SMTP_HOST makes
    # the endpoint report that sending is unavailable.
    smtp_host: str
    smtp_port: int = 587
    smtp_username: str
    smtp_password: SecretStr
    smtp_from_email: str
    smtp_use_tls: bool = True

    @property
    def database_url(self) -> str:
        """Return the database URL appropriate for the environment."""
        if self.is_production:
            return self.production_database_url

        return "sqlite+aiosqlite:///./sowcrates.db"

    @property
    def is_production(self) -> bool:
        return self.environment.lower() == "production"

    @property
    def is_sqlite(self) -> bool:
        """
        whether we are talking to sqlite, which needs a few special cases.
        """
        return not self.is_production


@lru_cache()
def get_settings() -> Settings:
    """
    actual function to be imported and initialized within application.
    "lru_cache" helps ensure only one instance is defined throughout the
    applications lifespan and not a new instance with each initialization.

    tests call "get_settings.cache_clear()" after overriding the environment so
    that they get a fresh object pointed at their own database.
    """
    return Settings()
