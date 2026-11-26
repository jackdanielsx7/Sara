"""Configuration management for J.A.R.V.I.S."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


@dataclass
class Settings:
    """Runtime settings loaded from environment variables with sensible local defaults."""

    app_name: str = os.getenv("SARA_APP_NAME", os.getenv("JARVIS_APP_NAME", "SARA AGENT"))
    host: str = os.getenv("JARVIS_HOST", "127.0.0.1")
    port: int = int(os.getenv("JARVIS_PORT", "8000"))
    db_path: Path = Path(os.getenv("JARVIS_DB_PATH", str(BASE_DIR / "data" / "sara.db")))
    ollama_base_url: str = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
    ollama_model: str = os.getenv("OLLAMA_MODEL", "qwen2.5:7b")
    ollama_embed_model: str = os.getenv("OLLAMA_EMBED_MODEL", "nomic-embed-text")
    ollama_timeout_seconds: float = float(os.getenv("OLLAMA_TIMEOUT_SECONDS", "90"))
    # Keep the model resident between prompts so it does not reload (5-15s) per turn.
    ollama_keep_alive: str = os.getenv("OLLAMA_KEEP_ALIVE", "30m")
    # Smaller KV cache = faster prefill and lower memory for chat-sized contexts.
    ollama_num_ctx: int = int(os.getenv("OLLAMA_NUM_CTX", "4096"))
    ollama_embed_timeout_seconds: float = float(os.getenv("OLLAMA_EMBED_TIMEOUT_SECONDS", "10"))
    # Load models in the background at startup so the first prompt is not cold.
    prewarm_models: bool = os.getenv("JARVIS_PREWARM", "1").lower() not in ("0", "false", "no")
    # Upper bound of memories scanned for vector recall (protects pathological vaults).
    memory_vector_limit: int = int(os.getenv("JARVIS_MEMORY_VECTOR_LIMIT", "20000"))
    workspace_root: Path = Path(
        os.getenv("JARVIS_WORKSPACE_ROOT", str(BASE_DIR.parent))
    )

    def ensure_paths(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)


settings = Settings()
