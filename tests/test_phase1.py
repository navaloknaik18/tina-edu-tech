import io
import json
import pytest
from PIL import Image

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
        # Mirror the browser startup flow: fetch a session CSRF token before
        # sending API writes, then include it in subsequent requests.
        csrf_token = test_client.get("/api/auth/me").get_json()["csrf_token"]
        test_client.environ_base["HTTP_X_CSRF_TOKEN"] = csrf_token
        yield test_client


def test_health_endpoint(client):
    res = client.get("/api/health")
    assert res.status_code == 200
    data = res.get_json()
    assert data["success"] is True
    assert data["app"] == "TINA"
    assert res.headers.get("X-Content-Type-Options") == "nosniff"
    assert res.headers.get("X-Frame-Options") == "SAMEORIGIN"


def test_careers_endpoints(client):
    res = client.get("/api/careers")
    assert res.status_code == 200
    data = res.get_json()
    assert data["success"] is True
    assert len(data["careers"]) >= 5

    res_aiml = client.get("/api/careers/aiml")
    assert res_aiml.status_code == 200
    assert res_aiml.get_json()["career"]["id"] == "aiml"

    res_missing = client.get("/api/careers/nonexistent")
    assert res_missing.status_code == 404


def test_progress_percentage_uses_total_tasks(client):
    # Initially 0%
    res0 = client.get("/api/progress")
    assert res0.status_code == 200
    d0 = res0.get_json()
    assert d0["completed"] == 0
    assert d0["total_tasks"] > 10
    assert d0["percentage"] == 0

    # Complete 1 task -> percentage must be < 100% (not 100%!)
    res1 = client.put(
        "/api/progress/aiml-step-0-topic-0",
        data=json.dumps({"completed": True}),
        content_type="application/json",
    )
    assert res1.status_code == 200
    d1 = res1.get_json()
    assert d1["completed"] is True
    assert d1["progress"]["completed"] == 1
    assert 0 < d1["progress"]["percentage"] < 100
    assert d1["progress"]["by_career"]["aiml"]["completed"] == 1

    # Invalid task ID returns 404
    res_bad = client.put(
        "/api/progress/not-a-real-task",
        data=json.dumps({"completed": True}),
        content_type="application/json",
    )
    assert res_bad.status_code == 404


def test_chats_crud_lifecycle(client):
    # Create
    create_res = client.post(
        "/api/chats",
        data=json.dumps({
            "title": "Python Basics",
            "messages": [
                {"role": "user", "content": "What is a list?"},
                {"role": "assistant", "content": "A list is an ordered mutable collection."},
            ],
        }),
        content_type="application/json",
    )
    assert create_res.status_code == 201
    chat_id = create_res.get_json()["id"]

    # List
    list_res = client.get("/api/chats")
    assert list_res.status_code == 200
    assert len(list_res.get_json()["chats"]) == 1

    # Get
    get_res = client.get(f"/api/chats/{chat_id}")
    assert get_res.status_code == 200
    assert len(get_res.get_json()["chat"]["messages"]) == 2

    # Update
    upd_res = client.post(
        "/api/chats",
        data=json.dumps({
            "id": chat_id,
            "title": "Python Lists",
            "messages": [{"role": "user", "content": "Updated"}],
        }),
        content_type="application/json",
    )
    assert upd_res.status_code == 200
    assert upd_res.get_json()["id"] == chat_id

    # Delete
    del_res = client.delete(f"/api/chats/{chat_id}")
    assert del_res.status_code == 200
    assert client.get(f"/api/chats/{chat_id}").status_code == 404


def test_chat_validation(client):
    res_empty = client.post(
        "/api/chat",
        data=json.dumps({"message": "   "}),
        content_type="application/json",
    )
    assert res_empty.status_code in (400, 503)


def test_solve_image_validation(client):
    # Missing file
    res_no_file = client.post("/api/solve-image")
    assert res_no_file.status_code in (400, 503)

    # Invalid file bytes
    res_bad_img = client.post(
        "/api/solve-image",
        data={"image": (io.BytesIO(b"not an image"), "fake.png")},
        content_type="multipart/form-data",
    )
    assert res_bad_img.status_code in (400, 503)


def test_notes_crud_and_validation(client):
    missing_title = client.post(
        "/api/notes",
        data=json.dumps({"title": " ", "body": "Note text"}),
        content_type="application/json",
    )
    assert missing_title.status_code == 400

    create = client.post(
        "/api/notes",
        data=json.dumps({"title": "Cell structure", "subject": "Biology", "body": "Cells are the basic units of life."}),
        content_type="application/json",
    )
    assert create.status_code == 201
    note = create.get_json()["note"]
    note_id = note["id"]
    assert note["subject"] == "Biology"

    listed = client.get("/api/notes").get_json()["notes"]
    assert len(listed) == 1

    updated = client.put(
        f"/api/notes/{note_id}",
        data=json.dumps({"title": "Cell structure review", "subject": "Biology", "body": "Review the cell parts and their roles."}),
        content_type="application/json",
    )
    assert updated.status_code == 200
    assert updated.get_json()["note"]["title"] == "Cell structure review"

    exported = client.get("/api/auth/export").get_json()
    assert len(exported["notes"]) == 1

    assert client.delete(f"/api/notes/{note_id}").status_code == 200
    assert client.get(f"/api/notes/{note_id}").status_code == 404


def test_notes_writes_require_csrf(client):
    response = client.post(
        "/api/notes",
        data=json.dumps({"title": "Note", "body": "Text"}),
        content_type="application/json",
        headers={"X-CSRF-Token": "wrong-token"},
    )
    assert response.status_code == 403


def test_learning_profile_is_only_used_after_opt_in(client):
    settings = client.get("/api/auth/me").get_json()["settings"]
    assert settings["memory_enabled"] == 0
    assert tina_app.learning_profile_context(1) == ""

    saved = client.put(
        "/api/auth/settings",
        data=json.dumps({
            "education_level": "Intermediate",
            "branch": "Biology",
            "preferred_language": "Telugu",
            "learning_goals": "Understand cell division",
            "memory_enabled": True,
        }),
        content_type="application/json",
    )
    assert saved.status_code == 200
    assert saved.get_json()["settings"]["memory_enabled"] == 1
    context = tina_app.learning_profile_context(1)
    assert "Biology" in context
    assert "Understand cell division" in context

    client.put(
        "/api/auth/settings",
        data=json.dumps({"memory_enabled": False}),
        content_type="application/json",
    )
    assert tina_app.learning_profile_context(1) == ""
