"""FastAPI application factory and static SPA mount for J.A.R.V.I.S."""

from __future__ import annotations

import threading
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Iterator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.config import BASE_DIR, settings
from app.db import Database
from app.llm import DEFAULT_PERSONA, JarvisAgent, OllamaClient
from app.net import close_client
from app.routers import assistant, google, phone, projects, sections
from app.security import ALLOWED_LOCAL_ORIGINS, SecurityShieldMiddleware
from app.services.memory import MemoryService
from app.services.scheduler import BackgroundScheduler
from app.tools import ToolExecutor


def _prewarm(ollama_url: str, model: str, embed_model: str) -> None:
    """Load the chat + embedding models into Ollama ahead of the first prompt."""
    client = OllamaClient(ollama_url, keep_alive=settings.ollama_keep_alive, num_ctx=settings.ollama_num_ctx)
    try:
        client.chat(model=model, messages=[{"role": "user", "content": "ping"}], tools=None)
    except Exception:
        pass
    try:
        from app.net import get_client

        get_client().post(
            f"{ollama_url.rstrip('/')}/api/embeddings",
            json={"model": embed_model, "prompt": "warmup"},
            timeout=settings.ollama_embed_timeout_seconds,
        )
    except Exception:
        pass


def create_app(db_path: Path | None = None) -> FastAPI:
    """Create and configure the FastAPI application instance."""
    resolved_db = Path(db_path) if db_path else settings.db_path
    db = Database(resolved_db)
    db.seed_defaults(
        {
            "ollama_base_url": settings.ollama_base_url,
            "ollama_model": settings.ollama_model,
            "ollama_embed_model": settings.ollama_embed_model,
            "ollama_keep_alive": settings.ollama_keep_alive,
            "ollama_num_ctx": str(settings.ollama_num_ctx),
            "workspace_root": str(settings.workspace_root),
            "persona_prompt": DEFAULT_PERSONA,
            "voice_enabled": "true",
            "voice_engine": "piper",
            "voice_name": "en_US-hfc_male-medium",
            "voice_pitch": "-3",
            "voice_rate": "-1",
            "voice_auto_speak": "false",
        }
    )

    memory_service = MemoryService(db)
    tool_executor = ToolExecutor(db, memory_service)
    agent = JarvisAgent(db, memory_service, tool_executor)
    scheduler = BackgroundScheduler(db, agent, poll_seconds=10.0)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> Iterator[None]:
        scheduler.start()
        # Warm the models in the background so startup is instant but the first
        # prompt is not a cold 5-15s model load.
        if settings.prewarm_models:
            settings_map = db.get_settings_map()
            thread = threading.Thread(
                target=_prewarm,
                args=(
                    settings_map.get("ollama_base_url", settings.ollama_base_url),
                    settings_map.get("ollama_model", settings.ollama_model),
                    settings_map.get("ollama_embed_model", settings.ollama_embed_model),
                ),
                daemon=True,
                name="jarvis-prewarm",
            )
            thread.start()
        try:
            yield
        finally:
            scheduler.stop()
            close_client()

    application = FastAPI(
        title="SARA AGENT Local Assistant", version="1.2.0", lifespan=lifespan
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=ALLOWED_LOCAL_ORIGINS,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "Authorization"],
    )
    application.add_middleware(SecurityShieldMiddleware)
    # Compress the SPA bundle + JSON payloads (no-op for tiny responses).
    application.add_middleware(GZipMiddleware, minimum_size=800)

    application.state.db = db
    application.state.memory_service = memory_service
    application.state.tool_executor = tool_executor
    application.state.agent = agent
    application.state.scheduler = scheduler

    application.include_router(projects.router)
    application.include_router(assistant.router)
    application.include_router(sections.router)
    application.include_router(google.router)
    application.include_router(phone.router)

    static_dir = BASE_DIR / "static"
    if static_dir.exists():
        application.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

        @application.get("/", include_in_schema=False)
        def serve_index() -> FileResponse:
            return FileResponse(static_dir / "index.html")

    return application


app = create_app()
