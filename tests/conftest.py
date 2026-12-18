import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.db import init_db
from app.services import rooms as rooms_service
from app.services.engine import shutdown_engine


@pytest.fixture()
def client(tmp_path, monkeypatch):
    db_path = tmp_path / "test.db"
    monkeypatch.setenv("CHESS_DB_PATH", str(db_path))
    shutdown_engine()
    rooms_service._manager = None
    init_db()
    with TestClient(app) as test_client:
        yield test_client
    shutdown_engine()
    rooms_service._manager = None
