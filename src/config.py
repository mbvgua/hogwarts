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

# repository root, resolved from this file's location (src/config.py -> parent.parent)
BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """
    class containing the application settings. Includes:
        * database_url: string - SQLAlchemy connection string
        * secret_key: string - signs the session cookie
        * session_max_age: int - session lifetime in seconds
        * media_dir / static_dir: paths used by the file serving mounts
        * seed_admin_* : credentials used by scripts/seed.py on first run
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    database_url: str
    secret_key: SecretStr = SecretStr(secrets.token_hex(32))

    # --- session handling -----------------------------------------------------
    session_cookie_name: str = "hogwarts_session"
    session_max_age: int = 60 * 60 * 8  # 8 hours

    # --- filesystem -----------------------------------------------------------
    media_dir: Path = BASE_DIR / "media"
    static_dir: Path = BASE_DIR / "static"
    templates_dir: Path = BASE_DIR / "templates"

    # --- images ---------------------------------------------------------------
    max_upload_size_bytes: int = 5 * 1024 * 1024  # 5MB

    # --- first run seed credentials ------------------------------------------
    # NOTE: only used by scripts/seed.py. change these before deploying.
    seed_admin_username: str = "admin"
    seed_admin_email: str = "admin@hogwarts.local"
    seed_admin_password: str = "admin12345"
    seed_farmer_username: str = "farmer"
    seed_farmer_email: str = "farmer@hogwarts.local"
    seed_farmer_password: str = "farmer12345"

    @property
    def is_sqlite(self) -> bool:
        """whether we are talking to sqlite, which needs a few special cases."""
        return self.database_url.startswith("sqlite")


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
