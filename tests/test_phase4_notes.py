import json
import sqlite3
from types import SimpleNamespace
import pytest

import app as tina_app
from db.migrations import init_db


@pytest.fixture()
def app_db(tmp_path, monkeypatch):
    test_db = tmp_path / "test_phase4.db"
    init_db(test_db)
    tina_app.app.config["TESTING"] = True
    tina_app.app.config["DB_PATH"] = test_db
    monkeypatch.setattr(tina_app, "DB_PATH", test_db)
    return test_db


def _csrf_headers(client):
    token = client.get("/api/auth/me").get_json()["csrf_token"]
    return {"X-CSRF-Token": token}


def test_voice_static_script_served(app_db):
    with tina_app.app.test_client() as client:
        res = client.get("/static/voice.js")
        assert res.status_code == 200
        assert b"TINAVoice" in res.data


def test_notes_crud_and_user_isolation(app_db):
    conn = sqlite3.connect(app_db)
    conn.execute(
        "INSERT INTO users (id, email, password_hash, name, google_id) VALUES (2, 'u2@example.com', '', 'User Two', 'g-u2')"
    )
    conn.commit()
    conn.close()

    with tina_app.app.test_client() as client1:
        headers1 = _csrf_headers(client1)

        # Validation: empty content rejected
        bad = client1.post(
            "/api/notes",
            headers=headers1,
            data=json.dumps({"title": "Empty", "content": "   "}),
            content_type="application/json",
        )
        assert bad.status_code == 400

        # Create
        created = client1.post(
            "/api/notes",
            headers=headers1,
            data=json.dumps({
                "title": "Binary Trees",
                "subject": "DSA",
                "content": "Each node has at most two children.",
            }),
            content_type="application/json",
        )
        assert created.status_code == 201
        note_id = created.get_json()["note"]["id"]

        # Update
        updated = client1.post(
            "/api/notes",
            headers=headers1,
            data=json.dumps({
                "id": note_id,
                "title": "Binary Search Trees",
                "subject": "DSA",
                "content": "Left < Root < Right.",
            }),
            content_type="application/json",
        )
        assert updated.status_code == 200
        assert updated.get_json()["note"]["title"] == "Binary Search Trees"

        # List
        listed = client1.get("/api/notes")
        assert listed.status_code == 200
        assert len(listed.get_json()["notes"]) == 1

    # User 2 cannot see, update, or delete User 1's note
    with tina_app.app.test_client() as client2:
        with client2.session_transaction() as sess:
            sess["user_id"] = 2
        headers2 = _csrf_headers(client2)

        assert client2.get("/api/notes").get_json()["notes"] == []
        assert client2.post(
            "/api/notes",
            headers=headers2,
            data=json.dumps({"id": note_id, "title": "Hijack", "content": "x"}),
            content_type="application/json",
        ).status_code == 404
        assert client2.delete(f"/api/notes/{note_id}", headers=headers2).status_code == 404

    # User 1 deletes their note
    with tina_app.app.test_client() as client1:
        headers1 = _csrf_headers(client1)
        assert client1.delete(f"/api/notes/{note_id}", headers=headers1).status_code == 200
        assert client1.get("/api/notes").get_json()["notes"] == []


def test_generate_ai_note_saves_to_db(app_db, monkeypatch):
    class FakeCompletions:
        def create(self, **kwargs):
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content="## Key Concepts\n- Ohm's Law: V = I * R"))]
            )

    fake_client = SimpleNamespace(chat=SimpleNamespace(completions=FakeCompletions()))
    monkeypatch.setattr(tina_app, "client", fake_client)

    with tina_app.app.test_client() as client:
        headers = _csrf_headers(client)
        res = client.post(
            "/api/notes/generate",
            headers=headers,
            data=json.dumps({"topic": "Ohm's Law", "subject": "Physics"}),
            content_type="application/json",
        )
        assert res.status_code == 201
        note = res.get_json()["note"]
        assert note["title"] == "Ohm's Law"
        assert note["subject"] == "Physics"
        assert "V = I * R" in note["content"]
