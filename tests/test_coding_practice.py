"""Tests for TINA AI Coding Practice Agent: 6 languages, 6 modes, isolated runners, evaluation, mentor, progress, and security."""

import json
from types import SimpleNamespace

import pytest
import requests

import app as tina_app
from db.connection import get_db
from routes import coding_practice as cp_routes
from services.coding import execution_service


def test_coding_practice_page_and_nav_preserve_existing_lab(client):
    home = client.get("/")
    assert home.status_code == 200
    assert b'href="/coding-practice"' in home.data
    assert b'href="/programming-lab"' in home.data

    page = client.get("/coding-practice")
    assert page.status_code == 200
    assert b"TINA CODING MENTOR" in page.data
    assert b"coding_practice.js" in page.data
    assert b"coding_practice.css" in page.data
    assert b"cpCodeHighlight" in page.data
    assert b"cpModeTabs" in page.data


def test_meta_languages_modes_and_daily_challenge(client):
    res = client.get("/api/coding/meta")
    assert res.status_code == 200
    data = res.get_json()
    assert data["mentor_name"] == "TINA Coding Mentor"
    assert data["runners"]["in_flask_execution"] is False

    lang_ids = {l["id"] for l in data["languages"]}
    assert lang_ids == {"python", "c", "cpp", "java", "javascript", "sql"}

    mode_ids = {m["id"] for m in data["modes"]}
    assert mode_ids == {"learn", "practice", "debug", "challenge", "interview", "project"}

    assert data["daily_challenge"]["id"]
    assert "test_cases" in data["daily_challenge"]


def test_hidden_test_outputs_are_not_leaked_by_problem_api(client):
    res = client.get("/api/coding/problems/py-practice-sum-even")
    assert res.status_code == 200
    data = res.get_json()
    assert all(not tc.get("hidden") for tc in data["problem"]["test_cases"])
    assert data["problem"]["hidden_test_count"] >= 1
    # runner_cases include hidden inputs ONLY, never expected outputs
    for rc in data["runner_cases"]:
        assert "expected" not in rc


def test_execute_delegates_browser_languages_and_guards_remote(client, monkeypatch):
    cp_routes.reset_coding_rate_limits()

    for lang in ("python", "javascript", "sql"):
        res = client.post("/api/coding/execute", json={"language": lang, "code": "print(1)"})
        assert res.status_code == 200
        d = res.get_json()
        assert d["executed"] is False
        assert d["delegate_to_browser"] is True

    # Remote C without configured URL reports honest unavailable
    monkeypatch.delenv("CODING_EXECUTION_PROVIDER_URL", raising=False)
    unconf = client.post("/api/coding/execute", json={"language": "c", "code": "int main(){return 0;}"})
    assert unconf.status_code == 200
    assert unconf.get_json()["executed"] is False
    assert "CODING_EXECUTION_PROVIDER_URL" in unconf.get_json()["error"]

    # Remote URL pointing to localhost is blocked by SSRF guard
    monkeypatch.setenv("CODING_EXECUTION_PROVIDER_URL", "http://127.0.0.1:9999/execute")
    ssrf = client.post("/api/coding/execute", json={"language": "c", "code": "int main(){return 0;}"})
    assert ssrf.status_code == 400
    assert "unsafe" in ssrf.get_json()["error"].lower()

    # Valid mocked remote Piston execution
    monkeypatch.setenv("CODING_EXECUTION_PROVIDER_URL", "https://sandbox.example.edu/api/v2/execute")
    monkeypatch.setattr(execution_service, "validate_public_url", lambda url, resolve_dns=True: url)

    class _FakeResp:
        def raise_for_status(self):
            pass

        def json(self):
            return {"compile": {"code": 0}, "run": {"stdout": "11\n", "stderr": "", "code": 0, "time_ms": 14}}

    monkeypatch.setattr(requests, "post", lambda *a, **kw: _FakeResp())
    ok = client.post("/api/coding/execute", json={"language": "c", "code": "#include <stdio.h>\nint main(){}", "stdin": "4 7"})
    assert ok.status_code == 200
    assert ok.get_json()["executed"] is True
    assert ok.get_json()["stdout"] == "11\n"


def test_submission_verifies_real_outputs_and_updates_progress(client):
    # Submitting spoofed passed=True with WRONG stdout MUST fail!
    bad = client.post(
        "/api/coding/submissions",
        json={
            "problem_id": "py-practice-sum-even",
            "code": "print(999)",
            "test_results": [
                {"id": "tc1", "stdout": "999", "passed": True},
                {"id": "tc2", "stdout": "999", "passed": True},
                {"id": "tc3", "stdout": "999", "passed": True},
                {"id": "tc4", "stdout": "999", "passed": True},
            ],
        },
    )
    assert bad.status_code == 201
    assert bad.get_json()["evaluation"]["status"] == "failed"
    assert bad.get_json()["evaluation"]["passed_count"] == 0

    # Weak topic should be flagged after failed attempt
    prog1 = client.get("/api/coding/progress").get_json()["progress"]
    assert any(w["topic"] == "Conditionals & Math" for w in prog1["weak_topics"])

    # Real matching outputs mark problem solved and grant First Solve badge
    good = client.post(
        "/api/coding/submissions",
        json={
            "problem_id": "py-practice-sum-even",
            "code": "n=int(input()); print(sum(range(2, n+1, 2)))",
            "runtime_ms": 22,
            "test_results": [
                {"id": "tc1", "stdout": "12\n", "stderr": ""},
                {"id": "tc2", "stdout": "30", "stderr": ""},
                {"id": "tc3", "stdout": "0", "stderr": ""},
                {"id": "tc4", "stdout": "2550", "stderr": ""},
            ],
        },
    )
    assert good.status_code == 201
    g_data = good.get_json()
    assert g_data["evaluation"]["status"] == "solved"
    assert g_data["evaluation"]["passed_count"] == 4
    assert g_data["progress"]["problems_solved"] == 1
    assert any(a["id"] == "first_solve" for a in g_data["progress"]["achievements"])

    # Solve a debug problem in JS -> unlocks Polyglot + Bug Squasher
    dbg = client.post(
        "/api/coding/submissions",
        json={
            "problem_id": "js-debug-equality",
            "code": "const a = input.trim().split(/\\s+/).map(Number); console.log(Math.max(...a));",
            "test_results": [
                {"id": "tc1", "stdout": "9", "stderr": ""},
                {"id": "tc2", "stdout": "-2", "stderr": ""},
                {"id": "tc3", "stdout": "-100", "stderr": ""},
            ],
        },
    )
    assert dbg.status_code == 201
    badge_ids = {a["id"] for a in dbg.get_json()["progress"]["achievements"]}
    assert {"first_solve", "polyglot", "bug_squasher"}.issubset(badge_ids)


def test_project_milestones_and_user_isolation(client):
    res = client.post(
        "/api/coding/projects/py-project-grade-tracker/milestones",
        json={"milestone_index": 0, "completed": True},
    )
    assert res.status_code == 200
    assert 0 in res.get_json()["milestones"]["completed_indices"]
    assert any(a["id"] == "project_builder" for a in res.get_json()["progress"]["achievements"])

    # User 2 cannot see User 1's milestones or submissions
    with tina_app.app.app_context():
        conn = get_db()
        cur = conn.execute(
            "INSERT INTO users (email, password_hash, name, created_at) VALUES ('c2@tina.edu', '', 'C2', '2026-01-01T00:00:00Z')"
        )
        conn.commit()
        u2 = cur.lastrowid

    with client.session_transaction() as sess:
        sess["user_id"] = u2
    assert client.get("/api/coding/progress").get_json()["progress"]["project_milestones_completed"] == 0
    assert client.get("/api/coding/submissions").get_json()["submissions"] == []


def test_coding_mentor_offline_fallback_and_mocked_groq(client, monkeypatch):
    cp_routes.reset_coding_rate_limits()
    monkeypatch.setitem(client.application.extensions, "tina_ai_client", None)

    hint = client.post(
        "/api/coding/mentor",
        json={"action": "hint", "language": "python", "problem_id": "py-debug-factorial", "hint_level": 1},
    )
    assert hint.status_code == 200
    assert "Hint #1" in hint.get_json()["reply"]
    assert hint.get_json()["ai_used"] is False

    # Mock Groq verified answer
    monkeypatch.setitem(client.application.extensions, "tina_ai_client", SimpleNamespace(ok=True))
    monkeypatch.setitem(
        client.application.extensions,
        "tina_generate_verified_answer",
        lambda messages, model, verification_context: ("Great progress! Consider initializing result = 1.", True),
    )
    ai_res = client.post(
        "/api/coding/mentor",
        json={
            "action": "debug",
            "language": "python",
            "problem_id": "py-debug-factorial",
            "code": "result = 0",
            "stderr": "Wrong answer",
        },
    )
    assert ai_res.status_code == 200
    assert ai_res.get_json()["ai_used"] is True
    assert ai_res.get_json()["verified"] is True
    assert "result = 1" in ai_res.get_json()["reply"]


def test_coding_export_delete_and_csrf(client):
    client.post(
        "/api/coding/submissions",
        json={"problem_id": "py-practice-sum-even", "code": "print(1)", "test_results": []},
    )
    client.post(
        "/api/coding/projects/py-project-grade-tracker/milestones",
        json={"milestone_index": 1, "completed": True},
    )
    exported = json.loads(client.get("/api/auth/export").data.decode("utf-8"))
    assert len(exported["coding_submissions"]) == 1
    assert len(exported["coding_project_milestones"]) == 1

    del_res = client.delete("/api/auth/account")
    assert del_res.status_code == 200
    client.environ_base["HTTP_X_CSRF_TOKEN"] = del_res.get_json()["csrf_token"]
    assert client.get("/api/coding/submissions").get_json()["submissions"] == []

    # CSRF enforced
    saved = client.environ_base.pop("HTTP_X_CSRF_TOKEN")
    try:
        assert client.post("/api/coding/execute", json={"language": "python", "code": "1"}).status_code == 403
        assert client.post("/api/coding/mentor", json={"action": "chat", "question": "hi"}).status_code == 403
    finally:
        client.environ_base["HTTP_X_CSRF_TOKEN"] = saved
