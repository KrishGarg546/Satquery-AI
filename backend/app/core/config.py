"""Centralised configuration (environment variables prefixed SATQUERY_)."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="SATQUERY_", env_file=(".env", "backend/.env"), extra="ignore"
    )

    app_name: str = "SatQuery AI"
    version: str = "0.1.0"

    data_dir: Path = REPO_ROOT / "data"
    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:3000", "http://127.0.0.1:3000"]
    )

    # Ollama
    ollama_host: str = "http://localhost:11434"
    llm_model: str = "phi3"
    vision_model: str = "moondream"
    ollama_keep_alive: str = "60s"
    llm_timeout_s: float = 180.0
    llm_num_ctx: int = 4096
    llm_temperature: float = 0.2

    # Embeddings
    clip_model: str = "openai/clip-vit-base-patch32"
    device: Literal["cpu", "mps", "auto"] = "cpu"
    embed_batch_size: int = 16

    # Image processing
    patch_size: int = 256
    patch_overlap: int = 64
    max_patches: int = 400
    working_max_px: int = 2048
    max_upload_mb: int = 200
    top_k: int = 6
    allowed_extensions: tuple[str, ...] = (".jpg", ".jpeg", ".png", ".tif", ".tiff")

    # Agent
    router_mode: Literal["rules", "llm"] = "rules"
    history_turns: int = 6

    # Optional detector
    detector_weights: str | None = None

    # ---- derived paths -------------------------------------------------
    @property
    def db_url(self) -> str:
        return f"sqlite:///{self.data_dir / 'satquery.db'}"

    def path(self, name: str) -> Path:
        return self.data_dir / name

    def ensure_dirs(self) -> None:
        for name in (
            "uploads", "previews", "patches", "masks", "overlays",
            "indices", "reports", "samples", "compare", "exports",
        ):
            self.path(name).mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    s.ensure_dirs()
    return s
