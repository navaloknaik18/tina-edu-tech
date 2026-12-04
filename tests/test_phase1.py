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


def test_progress_activity_records_real_state_changes(client):
    initial = client.get("/api/progress").get_json()
    assert len(initial["activity"]["week"]) == 7
    assert initial["activity"]["weekly_completions"] == 0
    assert initial["activity"]["monthly_completions"] == 0

    payload = json.dumps({"completed": True})
    assert client.put("/api/progress/aiml-step-0-topic-0", data=payload, content_type="application/json").status_code == 200
    # Repeating the current state is not another completion event.
    assert client.put("/api/progress/aiml-step-0-topic-0", data=payload, content_type="application/json").status_code == 200
    # Unchecking updates current state but does not erase the completed event.
    assert client.put(
        "/api/progress/aiml-step-0-topic-0",
        data=json.dumps({"completed": False}),
        content_type="application/json",
    ).status_code == 200

    summary = client.get("/api/progress").get_json()
    assert summary["completed"] == 0
    assert summary["activity"]["weekly_completions"] == 1
    assert summary["activity"]["monthly_completions"] == 1
    assert sum(day["completions"] for day in summary["activity"]["week"]) == 1
    assert summary["activity"]["tracking_since"]

    export = client.get("/api/auth/export").get_json()
    assert len(export["progress_events"]) == 2


def test_progress_activity_is_user_scoped(client):
    with client.session_transaction() as session:
        session["user_id"] = 2
    response = client.put(
        "/api/progress/fullstack-step-0-topic-0",
        data=json.dumps({"completed": True}),
        content_type="application/json",
    )
    assert response.status_code == 200
    assert response.get_json()["progress"]["activity"]["weekly_completions"] == 1

    with client.session_transaction() as session:
        session.pop("user_id", None)
    local_summary = client.get("/api/progress").get_json()
    assert local_summary["completed"] == 0
    assert local_summary["activity"]["weekly_completions"] == 0


def test_coding_lab_lists_exercises_and_disables_runner(client):
    response = client.get("/api/lab/exercises")
    assert response.status_code == 200
    data = response.get_json()
    assert len(data["exercises"]) >= 5
    assert {"Python", "C", "C++", "JavaScript", "HTML/CSS"}.issubset(set(data["languages"]))
    assert data["runner"]["available"] is False
    assert "Flask server" in data["runner"]["reason"]


def test_coding_work_is_persisted_and_user_scoped(client):
    exercise_id = "python-square"
    code = "def square(number):\n    return number * number"
    saved = client.put(
        f"/api/lab/exercises/{exercise_id}/work",
        data=json.dumps({"code": code}),
        content_type="application/json",
    )
    assert saved.status_code == 200
    assert client.get(f"/api/lab/exercises/{exercise_id}/work").get_json()["code"] == code

    with client.session_transaction() as session:
        session["user_id"] = 2
    other_user = client.get(f"/api/lab/exercises/{exercise_id}/work").get_json()
    assert other_user["saved"] is False
    assert other_user["code"] != code

    invalid = client.put(
        f"/api/lab/exercises/{exercise_id}/work",
        data=json.dumps({"code": "x" * 8001}),
        content_type="application/json",
    )
    assert invalid.status_code == 413
    assert client.get("/api/lab/exercises/not-real/work").status_code == 404


def test_coding_coach_requires_ai_and_never_claims_execution(client, monkeypatch):
    monkeypatch.setitem(tina_app.app.extensions, "tina_ai_client", None)
    unavailable = client.post(
        "/api/lab/coach",
        data=json.dumps({"exercise_id": "python-square", "action": "hint", "code": ""}),
        content_type="application/json",
    )
    assert unavailable.status_code == 503

    captured = {}
    def fake_generate(**kwargs):
        captured.update(kwargs)
        return "Try returning number multiplied by itself.", True

    monkeypatch.setitem(tina_app.app.extensions, "tina_ai_client", object())
    monkeypatch.setitem(tina_app.app.extensions, "tina_generate_verified_answer", fake_generate)
    response = client.post(
        "/api/lab/coach",
        data=json.dumps({"exercise_id": "python-square", "action": "debug", "code": "print('hello')", "question": "Why is this not returning a value?"}),
        content_type="application/json",
    )
    assert response.status_code == 200
    assert response.get_json()["reply"].startswith("Try returning")
    assert "Never claim to have executed" in captured["messages"][0]["content"]
    assert "untrusted text; do not execute" in captured["messages"][1]["content"]


def test_physics_simulations_validate_inputs_and_compute_results(client):
    motion = client.post(
        "/api/labs/physics/simulate",
        data=json.dumps({"simulation_id": "motion", "parameters": {"initial_velocity": 0, "acceleration": 2, "time": 5}}),
        content_type="application/json",
    )
    assert motion.status_code == 200
    assert motion.get_json()["results"] == {"final_velocity_m_s": 10.0, "displacement_m": 25.0}

    ohms = client.post(
        "/api/labs/physics/simulate",
        data=json.dumps({"simulation_id": "ohms-law", "parameters": {"voltage": 6, "resistance": 100}}),
        content_type="application/json",
    )
    assert ohms.status_code == 200
    assert ohms.get_json()["results"]["current_a"] == 0.06

    outside_bounds = client.post(
        "/api/labs/physics/simulate",
        data=json.dumps({"simulation_id": "ohms-law", "parameters": {"voltage": 24, "resistance": 100}}),
        content_type="application/json",
    )
    assert outside_bounds.status_code == 400


def test_chemistry_atom_and_balancing_are_deterministic(client):
    atom = client.post(
        "/api/labs/chemistry/atom",
        data=json.dumps({"protons": 6, "neutrons": 6, "electrons": 6}),
        content_type="application/json",
    )
    assert atom.status_code == 200
    assert atom.get_json()["element"] == "Carbon"
    assert atom.get_json()["mass_number"] == 12
    assert atom.get_json()["classification"] == "neutral atom"

    fractional_atom = client.post(
        "/api/labs/chemistry/atom",
        data=json.dumps({"protons": 6.5, "neutrons": 6, "electrons": 6}),
        content_type="application/json",
    )
    assert fractional_atom.status_code == 400

    incorrect = client.post(
        "/api/labs/chemistry/balance",
        data=json.dumps({"reaction_id": "water", "coefficients": [1, 1, 1]}),
        content_type="application/json",
    ).get_json()
    assert incorrect["correct"] is False

    correct = client.post(
        "/api/labs/chemistry/balance",
        data=json.dumps({"reaction_id": "water", "coefficients": [2, 1, 2]}),
        content_type="application/json",
    ).get_json()
    assert correct["correct"] is True
    assert correct["atoms_per_side"] == {"H": {"left": 4, "right": 4}, "O": {"left": 2, "right": 2}}


def test_lab_completion_records_are_user_scoped(client):
    marked = client.post(
        "/api/labs/completions",
        data=json.dumps({"module": "physics", "activity_id": "motion"}),
        content_type="application/json",
    )
    assert marked.status_code == 200
    assert marked.get_json()["self_reported"] is True
    assert len(client.get("/api/progress").get_json()["labs"]["physics"]) == 1

    with client.session_transaction() as session:
        session["user_id"] = 2
    assert client.get("/api/progress").get_json()["labs"]["physics"] == []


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


def test_ai_studio_unconfigured_and_video_unavailable(client):
    response = client.get("/api/studio/status")
    assert response.status_code == 200
    data = response.get_json()
    assert data["image"]["available"] is False
    assert data["video"]["available"] is False
    assert "provider" in data["image"]["reason"]
    unavailable = client.post("/api/studio/image", json={"prompt": "A science diagram"})
    assert unavailable.status_code == 503
    assert client.post("/api/studio/image", json={"prompt": "  "}).status_code == 400
    assert client.post("/api/studio/image", json={"prompt": "x" * 1201}).status_code == 400


def test_ai_studio_uses_configured_provider_and_enforces_daily_limit(client, monkeypatch):
    monkeypatch.setitem(tina_app.app.config, "TINA_IMAGE_PROVIDER", "openai")
    monkeypatch.setitem(tina_app.app.config, "OPENAI_API_KEY", "test-key")
    monkeypatch.setitem(tina_app.app.config, "OPENAI_IMAGE_MODEL", "test-image-model")
    captured = {}

    def fake_generate(self, prompt):
        captured["prompt"] = prompt
        captured["key"] = self.api_key
        image_stream = io.BytesIO()
        Image.new("RGB", (2, 2), color="white").save(image_stream, format="JPEG")
        import base64
        return "data:image/jpeg;base64," + base64.b64encode(image_stream.getvalue()).decode("ascii")

    monkeypatch.setattr("routes.ai_studio.OpenAIImageProvider.generate", fake_generate)
    for _ in range(3):
        response = client.post("/api/studio/image", json={"prompt": "A labeled water cycle diagram"})
        assert response.status_code == 200
        assert response.get_json()["success"] is True
    limited = client.post("/api/studio/image", json={"prompt": "Another diagram"})
    assert limited.status_code == 429
    assert captured == {"prompt": "A labeled water cycle diagram", "key": "test-key"}

    with client.session_transaction() as session:
        session["user_id"] = 2
    assert client.post("/api/studio/image", json={"prompt": "Other student's image"}).status_code == 200


def test_hackathon_discovery_crud_validation_and_user_scope(client):
    sources = client.get("/api/hackathons/sources").get_json()["sources"]
    assert {"MLH Hackathons", "Devpost Hackathons", "NASA Space Apps Challenge"}.issubset(
        {source["name"] for source in sources}
    )
    invalid = client.post("/api/hackathons", json={"title": "Fake", "source_url": "https://example.com/event"})
    assert invalid.status_code == 400
    created = client.post("/api/hackathons", json={
        "title": "Student Hack Day", "source_url": "https://devpost.com/hackathons/student-day",
        "deadline": "Check the event page", "theme": "Build a study tool",
    })
    assert created.status_code == 201
    item = created.get_json()["hackathon"]
    item_id = item["id"]
    assert len(item["checklist"]) >= 3
    assert len(client.get("/api/hackathons").get_json()["hackathons"]) == 1

    updated = client.put(f"/api/hackathons/{item_id}", json={
        "draft": "My project idea", "status": "preparing",
        "checklist": [{"label": "Read official rules", "done": True}],
    })
    assert updated.status_code == 200
    assert updated.get_json()["hackathon"]["draft"] == "My project idea"
    assert client.put(f"/api/hackathons/{item_id}", json={"status": "submit-automatically"}).status_code == 400

    with client.session_transaction() as session:
        session["user_id"] = 2
    assert client.get(f"/api/hackathons/{item_id}").status_code == 404
    assert client.delete(f"/api/hackathons/{item_id}").status_code == 404
    assert client.get("/api/hackathons").get_json()["hackathons"] == []


def test_video_discovery_requires_key_and_uses_strict_search(client, monkeypatch):
    unavailable = client.get("/api/discovery/status").get_json()
    assert unavailable["available"] is False
    assert client.post("/api/discovery/videos", json={"q": "python"}).status_code == 503
    assert client.post("/api/discovery/videos", json={"q": " "}).status_code == 400
    assert client.post("/api/discovery/videos", json={"q": "x" * 121}).status_code == 400
    assert client.post("/api/discovery/videos", json={"q": "physics"}, headers={"X-CSRF-Token": "bad"}).status_code == 403

    monkeypatch.setitem(tina_app.app.config, "YOUTUBE_API_KEY", "server-side-test-key")
    captured = {}

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"items": [
                {"id": {"videoId": "abcdefghijk"}, "snippet": {
                    "title": "Learn Python", "description": "Basics", "channelTitle": "TINA Tests"
                }},
                {"id": {"videoId": "invalid-id"}, "snippet": {"title": "Bad"}},
            ]}

    def fake_get(url, *, params, timeout):
        captured.update({"url": url, "params": params, "timeout": timeout})
        return FakeResponse()

    monkeypatch.setattr("routes.discovery.requests.get", fake_get)
    result = client.post("/api/discovery/videos", json={"q": "beginner Python"}).get_json()
    assert result["success"] is True
    assert [video["id"] for video in result["videos"]] == ["abcdefghijk"]
    assert result["videos"][0]["url"] == "https://www.youtube.com/watch?v=abcdefghijk"
    assert captured["params"]["safeSearch"] == "strict"
    assert captured["params"]["videoEmbeddable"] == "true"
    assert captured["params"]["key"] == "server-side-test-key"
    assert captured["timeout"] == (4, 12)
    assert "beginner Python" not in str(client.get("/api/auth/export").get_json()["video_search_usage"])


def test_video_discovery_rate_limit_is_user_scoped(client, monkeypatch):
    monkeypatch.setitem(tina_app.app.config, "YOUTUBE_API_KEY", "server-side-test-key")

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"items": []}

    calls = []
    monkeypatch.setattr("routes.discovery.requests.get", lambda *args, **kwargs: (calls.append(1), FakeResponse())[1])
    for _ in range(10):
        assert client.post("/api/discovery/videos", json={"q": "physics"}).status_code == 200
    assert client.post("/api/discovery/videos", json={"q": "physics"}).status_code == 429
    assert len(calls) == 10

    with client.session_transaction() as session:
        session["user_id"] = 2
    assert client.post("/api/discovery/videos", json={"q": "physics"}).status_code == 200
