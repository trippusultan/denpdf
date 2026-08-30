from __future__ import annotations

from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

WORKSPACE = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(WORKSPACE / ".env", WORKSPACE / "backend" / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    denpdf_database_url: str = Field(
        default="postgresql://postgres:postgres@127.0.0.1:54329/postgres"
    )
    denpdf_store: Path = Field(default=WORKSPACE / "data" / "denpdf" / "store")
    denpdf_engine_host: str = "127.0.0.1"
    denpdf_engine_port: int = 8765
    denpdf_max_upload_mb: int = 80
    denpdf_default_expiry_days: int = 30
    denpdf_actor: str = "local-owner"
    libreoffice_bin: str = "soffice"
    tesseract_bin: str = "tesseract"

    @property
    def max_upload_bytes(self) -> int:
        return self.denpdf_max_upload_mb * 1024 * 1024

    @property
    def store(self) -> Path:
        path = self.denpdf_store
        if not path.is_absolute():
            path = (WORKSPACE / path).resolve()
        return path


settings = Settings()
