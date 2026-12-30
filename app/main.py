"""FastAPI application entrypoint for Decision Memory."""

from __future__ import annotations

from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.api import chat, decisions, doc_intelligence, documents, intelligence
from app.config import get_settings
from app.database import init_db
from app.logging_config import configure_logging

settings = get_settings()
configure_logging(settings.log_level)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings.ensure_runtime_dirs()
    init_db()
    logger.info(
        "%s v%s started (db=%s, qdrant=%s, llm=%s)",
        settings.app_name,
        __version__,
        "sqlite" if settings.is_sqlite else "postgresql",
        settings.qdrant_mode,
        settings.llm_provider,
    )
    yield


app = FastAPI(
    title=settings.app_name,
    description=(
        "Evidence-based organizational decision reconstruction, archaeology, "
        "drift detection, counterfactual exploration, and hybrid RAG API."
    ),
    version=__version__,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(documents.router)
app.include_router(decisions.router)
app.include_router(intelligence.router)
app.include_router(chat.router)
app.include_router(doc_intelligence.router)


@app.get("/health", tags=["system"])
def health_check() -> dict:
    return {
        "status": "ok",
        "app": settings.app_name,
        "version": __version__,
        "database_backend": "sqlite" if settings.is_sqlite else "postgresql",
        "qdrant_mode": settings.qdrant_mode,
        "llm_provider": settings.llm_provider,
        "embedding_model": settings.embedding_model,
    }
