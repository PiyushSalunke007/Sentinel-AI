import os
import tempfile
from collections.abc import Generator
from pathlib import Path

TEST_DB_PATH = Path(tempfile.gettempdir()) / "sentinel-ai-test.db"
if TEST_DB_PATH.exists():
    TEST_DB_PATH.unlink()

os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB_PATH.as_posix()}"

import pytest
from fastapi.testclient import TestClient

from app.database import Base, engine, init_db
from app.main import app


@pytest.fixture
def client() -> Generator[TestClient, None, None]:
    Base.metadata.drop_all(bind=engine)
    init_db()
    with TestClient(app, client=("127.0.0.1", 50000)) as test_client:
        yield test_client
    Base.metadata.drop_all(bind=engine)
