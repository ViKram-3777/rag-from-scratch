import os
import tempfile

os.environ.setdefault("SECRET_KEY", "test-secret-key-not-for-production-use-0123456789")
os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://rag:change-me@localhost:5432/rag_test")
os.environ["UPLOAD_DIR"] = tempfile.mkdtemp(prefix="rag-test-uploads-")
os.environ["JOB_BACKEND"] = "inline"                   # run embedding jobs synchronously in tests
os.environ["DEFAULT_EMBEDDING_MODEL"] = "hashing-bow"  # deterministic mock, no model downloads
os.environ["LLM_PROVIDER"] = "mock"                    # deterministic test double

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.core.config import get_settings
from app.database.base import Base
from app.main import app
from app import models  # noqa: F401  (registers tables on Base.metadata)


@pytest.fixture(autouse=True)
def clean_db():
    engine = create_engine(get_settings().database_url)
    with engine.begin() as c:
        c.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with engine.begin() as c:
        c.execute(text("INSERT INTO roles (name) VALUES ('admin'), ('user')"))
    yield


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture
def use_llm():
    from app.llm.registry import get_llm

    def _set(llm):
        app.dependency_overrides[get_llm] = lambda: llm
        return llm

    yield _set
    app.dependency_overrides.pop(get_llm, None)


def register_and_login(client, email, password="a-long-password-1"):
    client.post("/api/auth/register", json={"email": email, "password": password})
    r = client.post("/api/auth/login", data={"username": email, "password": password})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}