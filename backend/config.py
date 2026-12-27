"""Application settings, read from ``ASTM_*`` environment variables and an optional ``.env`` file."""

from functools import lru_cache
from pathlib import Path
from typing import Any, List, Literal, Optional

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT_URL = "https://github.com/sebnembasak/astm-prototype/releases/download/data/astm.db.gz"
DEFAULT_ALLOWED_ORIGINS = ("http://localhost:8000", "http://127.0.0.1:8000")


class Settings(BaseSettings):
    """Deployment-specific configuration; domain constants live next to the code that uses them."""

    model_config = SettingsConfigDict(
        env_prefix="ASTM_",
        env_file=PROJECT_ROOT / ".env",
        extra="ignore",
        frozen=True,
    )

    api_key: Optional[SecretStr] = None
    # Lets everybody start computations; the data then comes only from the snapshot.
    public_demo: bool = False
    # Comma-separated: pydantic-settings would require JSON for a list field.
    allowed_origins: str = ",".join(DEFAULT_ALLOWED_ORIGINS)
    data_dir: Path = PROJECT_ROOT / "data"
    dashboard_dir: Path = PROJECT_ROOT / "dashboard"
    # Ready-made database for the first start; empty to start without one.
    snapshot_url: str = SNAPSHOT_URL
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    @field_validator("api_key")
    @classmethod
    def _blank_key_is_unset(cls, value: Optional[SecretStr]) -> Optional[SecretStr]:
        key = value.get_secret_value().strip() if value else ""
        return SecretStr(key) if key else None

    @field_validator("data_dir", "dashboard_dir")
    @classmethod
    def _resolve_against_project_root(cls, value: Path) -> Path:
        return (PROJECT_ROOT / value.expanduser()).resolve()

    @field_validator("log_level", mode="before")
    @classmethod
    def _uppercase_level(cls, value: Any) -> Any:
        return value.strip().upper() if isinstance(value, str) else value

    @property
    def cors_origins(self) -> List[str]:
        """Permitted CORS origins, falling back to the local dashboard when none are listed."""
        origins = [origin.strip() for origin in self.allowed_origins.split(",") if origin.strip()]
        return origins or list(DEFAULT_ALLOWED_ORIGINS)

    @property
    def db_path(self) -> Path:
        return self.data_dir / "astm.db"

    @property
    def ssa_model_path(self) -> Path:
        return self.data_dir / "ssa_model.joblib"

    @property
    def ucs_database_path(self) -> Path:
        return self.data_dir / "ucs_database.csv"


@lru_cache
def get_settings() -> Settings:
    """Return the process-wide settings, loaded on first use."""
    return Settings()
