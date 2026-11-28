"""FastAPI application entrypoint."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlmodel import Session

from app.config import get_settings
from app.db import engine, init_db
from app.routers import demo, submissions
from app.services.demo_fixtures import seed_demo_scenarios


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    settings = get_settings()
    if settings.seed_demo_on_startup:
        with Session(engine) as session:
            await seed_demo_scenarios(session, reset=False)
    yield


settings = get_settings()
app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
    description=(
        "Automated Vendor Onboarding & Verification Platform: PyMuPDF + OCR extraction, "
        "Groq/LLM structured parsing, Python rule engine, and decision dashboard."
    ),
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list + ["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(submissions.router)
app.include_router(demo.router)


@app.get("/api/health")
def health_check():
    from app.services.llm_extractor import _resolve_llm_config

    cfg = _resolve_llm_config()
    return {
        "status": "ok",
        "environment": settings.environment,
        "database_backend": "postgresql" if "postgresql" in settings.normalized_database_url else "sqlite",
        "llm_configured": cfg is not None,
        "llm_provider": cfg[0] if cfg else "none",
        "llm_model": cfg[3] if cfg else None,
    }


# Serve built React frontend when deployed as a single container or after `npm run build`
FRONTEND_DIST = Path(__file__).resolve().parents[2].parent / "frontend" / "dist"
if FRONTEND_DIST.exists():
    app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="assets")

    @app.get("/{full_path:path}")
    def serve_spa(full_path: str):
        candidate = FRONTEND_DIST / full_path
        if full_path and candidate.exists() and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(FRONTEND_DIST / "index.html")
else:
    @app.get("/")
    def root_info():
        return {
            "service": settings.app_name,
            "status": "ok",
            "health": "/api/health",
            "docs": "/docs",
        }
