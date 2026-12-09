import json
import sqlite3
import pytest

import app as tina_app
from db.migrations import init_db


@pytest.fixture()
def app_db(tmp_path, monkeypatch):
    """Create an isolated Flask app and temporary SQLite database."""
    test_db = tmp_path / "test_phase2.db"
    init_db(test_db)
    tina_app.app.config["TESTING"] = True
    tina_app.app.config["DB_PATH"] = test_db
    monkeypatch.setattr(tina_app, "DB_PATH", test_db)
    return test_db


def _csrf_headers(client):
    res = client.get("/api/auth/me")
    assert res.status_code == 200
    token = res.get_json()["csrf_token"]
    return {"X-CSRF-Token": token}


def test_csrf_protection_blocks_missing_token(app_db):
    with tina_app.app.test_client() as client:
        res = client.post(
            "/api/chats",
            data=json.dumps({"title": "No CSRF", "messages": []}),
            content_type="application/json",
        )
        assert res.status_code == 403


def test_auth_me_and_settings_update(app_db):
    with tina_app.app.test_client() as client:
        me_res = client.get("/api/auth/me")
        assert me_res.status_code == 200
        me = me_res.get_json()
        assert me["success"] is True
        assert me["is_authenticated"] is False
        assert me["user"]["id"] == 1
        headers = {"X-CSRF-Token": me["csrf_token"]}

        upd = client.put(
            "/api/auth/settings",
            headers=headers,
            data=json.dumps({
                "name": "Aarav",
                "theme": "light",
                "education_level": "B.Tech / Undergraduate",
                "branch": "CSE",
                "preferred_language": "Telugu",
                "learning_goals": "Master AI/ML",
            }),
            content_type="application/json",
        )
        assert upd.status_code == 200
        body = upd.get_json()
        assert body["name"] == "Aarav"
        assert body["settings"]["theme"] == "light"
        assert body["settings"]["branch"] == "CSE"
        assert body["settings"]["preferred_language"] == "Telugu"


def test_user_data_isolation_and_account_deletion(app_db):
    # Seed a second user in the test DB
    conn = sqlite3.connect(app_db)
    conn.execute(
        "INSERT INTO users (id, email, password_hash, name, google_id) VALUES (2, 'student2@example.com', '', 'Student Two', 'g-2')"
    )
    conn.commit()
    conn.close()

    # User 1 creates a chat and marks a progress item
    with tina_app.app.test_client() as client1:
        headers1 = _csrf_headers(client1)
        c1 = client1.post(
            "/api/chats",
            headers=headers1,
            data=json.dumps({
                "title": "User 1 Secret Chat",
                "messages": [{"role": "user", "content": "Hello from user 1"}],
            }),
            content_type="application/json",
        )
        assert c1.status_code == 201
        chat1_id = c1.get_json()["id"]

        p1 = client1.put(
            "/api/progress/aiml-step-0-topic-0",
            headers=headers1,
            data=json.dumps({"completed": True}),
            content_type="application/json",
        )
        assert p1.status_code == 200

    # User 2 logs in via session and must NOT see or modify User 1's data
    with tina_app.app.test_client() as client2:
        with client2.session_transaction() as sess:
            sess["user_id"] = 2

        headers2 = _csrf_headers(client2)
        list2 = client2.get("/api/chats")
        assert list2.status_code == 200
        assert list2.get_json()["chats"] == []

        assert client2.get(f"/api/chats/{chat1_id}").status_code == 404
        assert client2.delete(f"/api/chats/{chat1_id}", headers=headers2).status_code == 404

        prog2 = client2.get("/api/progress").get_json()
        assert prog2["completed"] == 0

        # User 2 exports their own data
        exp2 = client2.get("/api/auth/export")
        assert exp2.status_code == 200
        exported = json.loads(exp2.data.decode("utf-8"))
        assert exported["user"]["id"] == 2
        assert exported["chats"] == []

        # User 2 deletes their account -> User 1's data remains untouched
        del2 = client2.delete("/api/auth/account", headers=headers2)
        assert del2.status_code == 200

    with tina_app.app.test_client() as client1_check:
        assert client1_check.get(f"/api/chats/{chat1_id}").status_code == 200
        assert client1_check.get("/api/progress").get_json()["completed"] == 1


def test_logout_clears_authenticated_session(app_db):
    conn = sqlite3.connect(app_db)
    conn.execute(
        "INSERT INTO users (id, email, password_hash, name, google_id) VALUES (3, 'student3@example.com', '', 'Student Three', 'g-3')"
    )
    conn.commit()
    conn.close()

    with tina_app.app.test_client() as client:
        with client.session_transaction() as sess:
            sess["user_id"] = 3
        headers = _csrf_headers(client)
        assert client.get("/api/auth/me").get_json()["is_authenticated"] is True

        out = client.post("/api/auth/logout", headers=headers)
        assert out.status_code == 200
        assert out.get_json()["csrf_token"]

        me_after = client.get("/api/auth/me").get_json()
        assert me_after["is_authenticated"] is False
        assert me_after["user"]["id"] == 1
