"""Integration tests for JARVIS-unified /api/chat, video honesty, BBA career, quiz/flowchart/PDF/resume, and productivity suite."""

import json
from io import BytesIO
from types import SimpleNamespace

import app as tina_app
from db.connection import get_db


def test_unified_chat_routes_jarvis_commands_and_video_honesty(client):
    # Video generation honestly reports unavailable without faking a clip
    vid = client.post("/api/chat", json={"message": "Generate a video explaining DNA replication"})
    assert vid.status_code == 200
    v_data = vid.get_json()
    assert v_data["routed_service"] == "video_unavailable"
    assert v_data["video_available"] is False
    assert "video" in v_data["reply"].lower()

    # Memory command runs inside unified /api/chat
    client.post("/api/jarvis/memories", json={"category": "learning", "key": "Track", "value": "B.Tech CSE"})
    mem = client.post("/api/chat", json={"message": "What do you remember about me?"})
    assert mem.status_code == 200
    m_data = mem.get_json()
    assert m_data["routed_service"] == "memory"
    assert m_data["routed_agent"] == "main_jarvis"
    assert "B.Tech CSE" in m_data["reply"]
    assert m_data["task_id"] > 0

    # Sensitive desktop command inside /api/chat pauses for approval
    desk = client.post("/api/chat", json={"message": "Open VS Code on my computer"})
    assert desk.status_code == 200
    d_data = desk.get_json()
    assert d_data["routed_agent"] == "desktop"
    assert d_data["task_status"] == "awaiting_approval"
    assert len(d_data["approvals"]) == 1

    # Voice command inside /api/chat reports female voice defaults
    voice = client.post("/api/chat", json={"message": "What is my female voice speed?"})
    assert voice.status_code == 200
    assert voice.get_json()["routed_agent"] == "voice"
    assert "en-IN-NeerjaExpressiveNeural" in voice.get_json()["reply"]


def test_bba_roadmap_and_resume_skill_gap(client):
    careers = client.get("/api/careers").get_json()["careers"]
    assert len(careers) >= 6
    ids = {c["id"] for c in careers}
    assert {"aiml", "fullstack", "software", "cybersecurity", "agriculture", "bba"}.issubset(ids)

    bba = client.get("/api/careers/bba")
    assert bba.status_code == 200
    assert "BBA" in bba.get_json()["career"]["title"]

    gap = client.post(
        "/api/careers/analyze-resume",
        json={"career_id": "bba", "resume_text": "Strong Excel, SQL, and Communication skills with Accounting internship."},
    )
    assert gap.status_code == 200
    g_data = gap.get_json()
    assert "Excel" in g_data["matched_skills"]
    assert "Marketing" in g_data["missing_skills"]
    assert 0 < g_data["match_percentage"] < 100


def test_learning_tools_flowchart_quiz_and_pdf_validation(client, monkeypatch):
    status = client.get("/api/learning/tools/status").get_json()
    assert status["flowchart_available"] is True
    assert status["resume_analyzer_available"] is True

    # Deterministic Mermaid flowchart
    fc = client.post("/api/learning/flowchart", json={"topic": "Binary Search", "steps": ["Sort array", "Pick mid", "Halve range"]})
    assert fc.status_code == 200
    assert fc.get_json()["format"] == "mermaid"
    assert "flowchart TD" in fc.get_json()["diagram"]
    assert "Pick mid" in fc.get_json()["diagram"]

    # Quiz: 503 when Groq absent, 200 when configured
    monkeypatch.setitem(client.application.extensions, "tina_ai_client", None)
    assert client.post("/api/learning/quiz", json={"topic": "Python loops"}).status_code == 503

    class FakeCompletions:
        def create(self, **kwargs):
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="Q1. What is 2+2? A) 3 B) 4"))])

    monkeypatch.setitem(client.application.extensions, "tina_ai_client", SimpleNamespace(chat=SimpleNamespace(completions=FakeCompletions())))
    q_ok = client.post("/api/learning/quiz", json={"topic": "Arithmetic", "count": 3, "language": "English"})
    assert q_ok.status_code == 200
    assert "Q1." in q_ok.get_json()["quiz"]

    # PDF validation: reject non-PDF file
    bad_pdf = client.post(
        "/api/learning/pdf",
        data={"file": (BytesIO(b"not a pdf"), "fake.pdf", "application/pdf")},
        content_type="multipart/form-data",
    )
    assert bad_pdf.status_code == 400


def test_productivity_tasks_reminders_email_drafts_and_export_delete(client):
    # Create task
    t = client.post("/api/productivity/tasks", json={"title": "Finish OS lab", "priority": "high", "due_date": "2026-12-25"})
    assert t.status_code == 201
    tid = t.get_json()["task"]["id"]
    assert client.put(f"/api/productivity/tasks/{tid}", json={"completed": True}).get_json()["task"]["completed"] is True

    # Create reminder
    r = client.post("/api/productivity/reminders", json={"title": "Revision", "remind_at": "2026-12-22T09:00:00Z"})
    assert r.status_code == 201
    rid = r.get_json()["reminder"]["id"]

    # Create email draft (never auto-sends!)
    d = client.post(
        "/api/productivity/email-drafts",
        json={"recipient": "prof@college.edu", "subject": "Project update", "body": "Here is our progress."},
    )
    assert d.status_code == 201
    d_data = d.get_json()
    assert d_data["auto_sent"] is False
    assert d_data["draft"]["status"] == "draft"
    did = d_data["draft"]["id"]

    # Summary matches live DB counts
    summ = client.get("/api/productivity/summary").get_json()["summary"]
    assert summ["completed_tasks"] == 1
    assert summ["active_reminders"] == 1
    assert summ["email_drafts"] == 1

    # User 2 isolation check
    with tina_app.app.app_context():
        conn = get_db()
        cur = conn.execute(
            "INSERT INTO users (email, password_hash, name, created_at) VALUES ('iso@tina.edu', '', 'Iso', '2026-01-01T00:00:00Z')"
        )
        conn.commit()
        u2 = cur.lastrowid

    with client.session_transaction() as sess:
        sess["user_id"] = u2
    assert client.get("/api/productivity/tasks").get_json()["tasks"] == []
    assert client.delete(f"/api/productivity/tasks/{tid}").status_code == 404
    assert client.delete(f"/api/productivity/reminders/{rid}").status_code == 404
    assert client.delete(f"/api/productivity/email-drafts/{did}").status_code == 404

    # Switch back to user 1 -> export & delete include all 3 tables
    with client.session_transaction() as sess:
        sess.pop("user_id", None)
    exported = json.loads(client.get("/api/auth/export").data.decode("utf-8"))
    assert len(exported["user_tasks"]) == 1
    assert len(exported["user_reminders"]) == 1
    assert len(exported["email_drafts"]) == 1

    del_res = client.delete("/api/auth/account")
    assert del_res.status_code == 200
    client.environ_base["HTTP_X_CSRF_TOKEN"] = del_res.get_json()["csrf_token"]
    assert client.get("/api/productivity/tasks").get_json()["tasks"] == []
    assert client.get("/api/productivity/reminders").get_json()["reminders"] == []
    assert client.get("/api/productivity/email-drafts").get_json()["drafts"] == []


def test_render_yaml_and_docs_present():
    root = tina_app.BASE_DIR
    assert (root / "render.yaml").is_file()
    assert (root / "API_INTEGRATIONS.md").is_file()
    assert (root / "JARVIS_PROGRESS.md").is_file()
