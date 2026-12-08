"""FastAPI application factory and entrypoint for RepoMind."""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import chat, evaluation, health, investigations, repositories
from app.api import settings as settings_api
from app.config import get_settings
from app.database import init_db
from app.exceptions import register_exception_handlers


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


def create_app() -> FastAPI:
    cfg = get_settings()
    app = FastAPI(
        title="RepoMind API",
        description="Agentic Codebase Intelligence & Bug Investigation System",
        version=cfg.app_version,
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    register_exception_handlers(app)

    app.include_router(health.router)
    app.include_router(repositories.router)
    app.include_router(chat.router)
    app.include_router(investigations.router)
    app.include_router(evaluation.router)
    app.include_router(settings_api.router)

    return app


app = create_app()
