import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import pytest

import app as tina_app
from db.migrations import init_db


@pytest.fixture()
def client(tmp_path, monkeypatch):
    """Create an isolated Flask test client with a temporary SQLite DB."""
    test_db = tmp_path / "test_tina.db"
    init_db(test_db)
    tina_app.app.config["TESTING"] = True
    tina_app.app.config["DB_PATH"] = test_db
    monkeypatch.setattr(tina_app, "DB_PATH", test_db)

    with tina_app.app.test_client() as test_client:
        csrf_token = test_client.get("/api/auth/me").get_json()["csrf_token"]
        test_client.environ_base["HTTP_X_CSRF_TOKEN"] = csrf_token
        yield test_client
