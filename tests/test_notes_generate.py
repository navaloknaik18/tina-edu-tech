"""Tests for /api/notes/generate ported from f997488 onto the multi-page portal schema ('body' column)."""

from types import SimpleNamespace

import app as tina_app
from db.connection import get_db


def test_generate_ai_note_unconfigured_and_validation(client, monkeypatch):
    monkeypatch.setitem(client.application.extensions, "tina_ai_client", None)
    unconf = client.post("/api/notes/generate", json={"topic": "Ohm's Law", "subject": "Physics"})
    assert unconf.status_code == 503

    class FakeCompletions:
        def create(self, **kwargs):
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="ok"))])

    fake_client = SimpleNamespace(chat=SimpleNamespace(completions=FakeCompletions()))
    monkeypatch.setitem(client.application.extensions, "tina_ai_client", fake_client)

    bad = client.post("/api/notes/generate", json={"topic": "  ", "source_text": ""})
    assert bad.status_code == 400


def test_generate_ai_note_saves_body_and_isolates_users(client, monkeypatch):
    captured_messages = []

    class FakeCompletions:
        def create(self, **kwargs):
            captured_messages.extend(kwargs.get("messages", []))
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content="## Key Concepts\n- Ohm's Law: V = I * R"))]
            )

    fake_client = SimpleNamespace(chat=SimpleNamespace(completions=FakeCompletions()))
    monkeypatch.setitem(client.application.extensions, "tina_ai_client", fake_client)

    # Enable memory & add approved memory to verify integration
    client.put("/api/auth/settings", json={"theme": "dark", "memory_enabled": True})
    client.post("/api/jarvis/memories", json={"category": "preference", "key": "Style", "value": "Bullet points"})

    res = client.post(
        "/api/notes/generate",
        json={"topic": "Ohm's Law", "subject": "Physics", "source_text": "Voltage equals current times resistance."},
    )
    assert res.status_code == 201
    note = res.get_json()["note"]
    assert note["title"] == "Ohm's Law"
    assert note["subject"] == "Physics"
    assert "V = I * R" in note["body"]
    assert "content" not in note  # strictly matches portal schema
    assert any("Bullet points" in str(m.get("content", "")) for m in captured_messages)

    # User 2 cannot read User 1's generated note
    with tina_app.app.app_context():
        conn = get_db()
        cur = conn.execute(
            "INSERT INTO users (email, password_hash, name, created_at) VALUES ('u2@tina.edu', '', 'U2', '2026-01-01T00:00:00Z')"
        )
        conn.commit()
        u2_id = cur.lastrowid

    with client.session_transaction() as sess:
        sess["user_id"] = u2_id
    assert client.get(f"/api/notes/{note['id']}").status_code == 404


def test_notes_page_renders_ai_generate_button(client):
    res = client.get("/notes")
    assert res.status_code == 200
    assert b"data-note-generate" in res.data
    assert b"Generate with AI" in res.data
