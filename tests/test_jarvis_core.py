"""Phase 2 tests: Core JARVIS intelligence, multi-step planning, approvals, memory isolation, and export/delete."""

import json

import app as tina_app
from db.connection import get_db
from services.jarvis import agent_registry, intent_engine, memory_service, permission_manager


def _create_second_user(test_client, email="other@tina.edu"):
    with tina_app.app.app_context():
        conn = get_db()
        cursor = conn.execute(
            "INSERT INTO users (email, password_hash, name, created_at) VALUES (?, '', 'Other User', '2026-01-01T00:00:00Z')",
            (email,),
        )
        conn.commit()
        return cursor.lastrowid


def test_jarvis_status_and_agents_directory(client):
    res = client.get("/api/jarvis/status")
    assert res.status_code == 200
    data = res.get_json()
    assert data["success"] is True
    assert data["engine"] == "TINA JARVIS Core"
    assert data["agents_count"] == 12
    assert data["memory_enabled"] is False
    assert data["pending_approvals_count"] == 0

    agents_res = client.get("/api/jarvis/agents")
    assert agents_res.status_code == 200
    agents = agents_res.get_json()["agents"]
    ids = {a["id"] for a in agents}
    assert {
        "main_jarvis",
        "voice",
        "research",
        "coding",
        "education",
        "career",
        "browser",
        "desktop",
        "productivity",
        "document",
        "presentation",
        "monitoring",
    } == ids


def test_agent_tool_allowlist_blocks_unauthorized_tools():
    assert agent_registry.is_tool_allowed("voice", "voice_tts") is True
    assert agent_registry.is_tool_allowed("voice", "companion_open_app") is False
    assert agent_registry.is_tool_allowed("education", "email_draft") is False
    assert agent_registry.is_tool_allowed("nonexistent", "chat_llm") is False

    check = permission_manager.authorize_tool("voice", "companion_open_app")
    assert check["allowed"] is False

    sensitive = permission_manager.authorize_tool("desktop", "companion_open_app")
    assert sensitive["allowed"] is True
    assert sensitive["requires_approval"] is True
    assert sensitive["risk_level"] == "sensitive"


def test_intent_engine_routes_jarvis_and_existing_intents():
    cases = [
        ("Open VS Code on my laptop", "desktop", "desktop"),
        ("Remember that I prefer Telugu explanations", "memory", "main_jarvis"),
        ("Draft email to my professor about project deadline", "communication", "productivity"),
        ("Check my CPU usage and battery status", "monitoring", "monitoring"),
        ("Create slides for my AI seminar presentation", "presentation", "presentation"),
        ("Turn on the smart light in my room", "iot", "monitoring"),
        ("Remind me to submit the lab record tomorrow", "productivity", "productivity"),
        ("Summarize this website https://example.com/article", "browser", "browser"),
        ("Review my code for bugs and generate tests", "coding", "coding"),
        ("Compare sources and write a research report", "research", "research"),
        ("Change voice speed to slower female voice", "voice", "voice"),
        ("Explain Newton's second law", "academic", "education"),
    ]
    for text, expected_intent, expected_agent in cases:
        result = intent_engine.classify_jarvis_intent(text, ai_client=None)
        assert result["intent"] == expected_intent, f"Failed for: {text} -> {result}"
        assert result["agent_id"] == expected_agent, f"Failed agent for: {text} -> {result}"


def test_memory_crud_and_opt_in_context(client):
    create = client.post(
        "/api/jarvis/memories",
        json={"category": "project", "key": "Capstone", "value": "Smart irrigation IoT"},
    )
    assert create.status_code == 201
    mem = create.get_json()["memory"]
    assert mem["category"] == "project"
    assert mem["key"] == "Capstone"
    assert mem["approved"] is True

    # Memory disabled by default -> must NOT leak into prompt context
    with tina_app.app.app_context():
        assert memory_service.format_memory_context(1) == ""

    # Enable memory in user settings -> now approved memories appear in context
    settings_res = client.put(
        "/api/auth/settings",
        json={"theme": "dark", "memory_enabled": True, "preferred_language": "English"},
    )
    assert settings_res.status_code == 200
    with tina_app.app.app_context():
        ctx = memory_service.format_memory_context(1)
        assert "Capstone" in ctx
        assert "Smart irrigation IoT" in ctx

    # Update
    upd = client.put(
        f"/api/jarvis/memories/{mem['id']}",
        json={"value": "Smart irrigation IoT with ESP32", "approved": False},
    )
    assert upd.status_code == 200
    assert upd.get_json()["memory"]["value"] == "Smart irrigation IoT with ESP32"
    assert upd.get_json()["memory"]["approved"] is False

    # Unapproved memory excluded from context
    with tina_app.app.app_context():
        assert memory_service.format_memory_context(1) == ""

    # Delete
    deleted = client.delete(f"/api/jarvis/memories/{mem['id']}")
    assert deleted.status_code == 200
    assert client.get("/api/jarvis/memories").get_json()["memories"] == []


def test_memory_strict_user_isolation(client):
    # User 1 creates a memory
    mem_id = client.post(
        "/api/jarvis/memories",
        json={"category": "preference", "key": "Voice", "value": "Female English"},
    ).get_json()["memory"]["id"]

    # Switch session to User 2
    other_uid = _create_second_user(client)
    with client.session_transaction() as sess:
        sess["user_id"] = other_uid

    assert client.get("/api/jarvis/memories").get_json()["memories"] == []
    assert client.put(f"/api/jarvis/memories/{mem_id}", json={"value": "Hijack"}).status_code == 404
    assert client.delete(f"/api/jarvis/memories/{mem_id}").status_code == 404


def test_orchestrate_sensitive_desktop_action_requires_approval(client):
    res = client.post("/api/jarvis/orchestrate", json={"message": "Open VS Code on my laptop"})
    assert res.status_code == 200
    data = res.get_json()
    assert data["task"]["status"] == "awaiting_approval"
    assert data["agent"]["id"] == "desktop"
    assert len(data["approvals"]) == 1
    approval_id = data["approvals"][0]["id"]

    # Notification should be created
    notifs = client.get("/api/jarvis/notifications?unread=1").get_json()["notifications"]
    assert len(notifs) >= 1
    assert notifs[0]["level"] == "approval"

    # Deny approval -> task becomes cancelled
    decision = client.post(
        f"/api/jarvis/approvals/{approval_id}/decision",
        json={"decision": "denied", "note": "Not right now"},
    )
    assert decision.status_code == 200
    assert decision.get_json()["approval"]["status"] == "denied"

    task = client.get(f"/api/jarvis/tasks/{data['task']['id']}").get_json()["task"]
    assert task["status"] == "cancelled"

    # Cannot re-decide an already resolved approval
    repeat = client.post(
        f"/api/jarvis/approvals/{approval_id}/decision",
        json={"decision": "approved"},
    )
    assert repeat.status_code == 400


def test_orchestrate_safe_memory_and_plan_only_modes(client):
    client.post(
        "/api/jarvis/memories",
        json={"category": "learning", "key": "Goal", "value": "Master Python"},
    )
    res = client.post("/api/jarvis/orchestrate", json={"message": "What do you remember about me?"})
    assert res.status_code == 200
    data = res.get_json()
    assert data["task"]["status"] == "completed"
    assert "Master Python" in data["reply"]

    plan = client.post(
        "/api/jarvis/orchestrate",
        json={"message": "Create slides for my AI seminar presentation", "execute": False},
    )
    assert plan.status_code == 200
    assert plan.get_json()["task"]["status"] == "planned"
    assert len(plan.get_json()["task"]["steps"]) == 2


def test_jarvis_mutations_require_csrf(client):
    saved_csrf = client.environ_base.pop("HTTP_X_CSRF_TOKEN")
    try:
        assert client.post("/api/jarvis/memories", json={"key": "k", "value": "v"}).status_code == 403
        assert client.post("/api/jarvis/orchestrate", json={"message": "hello"}).status_code == 403
    finally:
        client.environ_base["HTTP_X_CSRF_TOKEN"] = saved_csrf


def test_export_and_delete_include_jarvis_records(client):
    client.post("/api/jarvis/memories", json={"category": "note", "key": "Exam", "value": "DBMS Friday"})
    client.post("/api/jarvis/orchestrate", json={"message": "Open VS Code on my laptop"})

    exported = json.loads(client.get("/api/auth/export").data.decode("utf-8"))
    assert len(exported["memories"]) == 1
    assert len(exported["jarvis_tasks"]) == 1
    assert len(exported["jarvis_approvals"]) == 1
    assert len(exported["notifications"]) >= 1

    del_res = client.delete("/api/auth/account")
    assert del_res.status_code == 200
    # Update CSRF after data clear
    new_csrf = del_res.get_json()["csrf_token"]
    client.environ_base["HTTP_X_CSRF_TOKEN"] = new_csrf

    assert client.get("/api/jarvis/memories").get_json()["memories"] == []
    assert client.get("/api/jarvis/tasks").get_json()["tasks"] == []
    assert client.get("/api/jarvis/approvals").get_json()["approvals"] == []
    assert client.get("/api/jarvis/notifications").get_json()["notifications"] == []


def test_settings_page_includes_memory_panel_and_jarvis_script(client):
    res = client.get("/settings")
    assert res.status_code == 200
    assert b"jarvisMemorySection" in res.data
    assert b"jarvis.js" in res.data
