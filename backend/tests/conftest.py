"""Pytest fixtures providing isolated temp DB and upload storage."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, create_engine


@pytest.fixture()
def isolated_env(tmp_path: Path, monkeypatch):
    db_file = tmp_path / "test_vendor.db"
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file.as_posix()}")
    monkeypatch.setenv("UPLOAD_DIR", upload_dir.as_posix())
    monkeypatch.setenv("SEED_DEMO_ON_STARTUP", "false")
    monkeypatch.setenv("LLM_PROVIDER", "none")

    from app.config import get_settings

    get_settings.cache_clear()

    import app.db as db_mod

    test_engine = create_engine(
        f"sqlite:///{db_file.as_posix()}",
        connect_args={"check_same_thread": False},
    )
    monkeypatch.setattr(db_mod, "engine", test_engine)

    import app.services.pipeline as pipeline_mod

    monkeypatch.setattr(pipeline_mod, "engine", test_engine)

    SQLModel.metadata.create_all(test_engine)

    yield test_engine, upload_dir

    get_settings.cache_clear()


@pytest.fixture()
def session(isolated_env):
    test_engine, _ = isolated_env
    with Session(test_engine) as sess:
        yield sess


@pytest.fixture()
def client(isolated_env):
    from app.main import app

    with TestClient(app) as c:
        yield c
