"""Shared pytest fixtures.

Uses an isolated temporary SQLite database so the full stack (models, vector
search, agent graph, approval flow) runs with zero external infrastructure.
"""
from __future__ import annotations

import atexit
import os
import tempfile

import pytest

# Configure the DB BEFORE importing any app module (settings are cached at import
# time and the engine binds to DATABASE_URL immediately).
#
# If DATABASE_URL already points at Postgres (the pgvector CI job), respect it so
# the full suite exercises the native pgvector path. Otherwise default to an
# isolated temp SQLite file for zero-infra local/CI runs.
_existing_url = os.environ.get("DATABASE_URL", "")
if not _existing_url.startswith("postgres"):
    _DB_DIR = tempfile.TemporaryDirectory(prefix="dealflow-test-")
    atexit.register(_DB_DIR.cleanup)
    os.environ["DATABASE_URL"] = f"sqlite:///{_DB_DIR.name}/dealflow_test.db"
os.environ.setdefault("EMBEDDING_PROVIDER", "local")

from fastapi.testclient import TestClient  # noqa: E402

from app.db.init_db import init_db  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from scripts.seed_demo_data import seed  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def _prepare_db():
    init_db()
    session = SessionLocal()
    try:
        seed(session)
        session.commit()
    finally:
        session.close()
    yield


@pytest.fixture()
def session():
    s = SessionLocal()
    try:
        yield s
    finally:
        s.close()


@pytest.fixture()
def client():
    return TestClient(app)
