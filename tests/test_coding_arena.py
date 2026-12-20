"""Tests for TINA AI Coding Arena: 16 DSA topics, AI Code Reviewer, timed individual contests, interview readiness, and security."""

import json
from types import SimpleNamespace

import app as tina_app
from db.connection import get_db
from routes import coding_practice as cp_routes


def test_dsa_learning_centre_has_all_16_core_topics(client):
    res = client.get("/api/coding/dsa/topics")
    assert res.status_code == 200
    topics = res.get_json()["topics"]
    ids = {t["id"] for t in topics}
    expected = {
        "arrays", "strings", "linked-lists", "stacks", "queues", "hash-tables",
        "recursion", "searching", "sorting", "trees", "bst", "heaps",
        "graphs", "greedy", "dp", "backtracking",
    }
    assert expected == ids

    detail = client.get("/api/coding/dsa/topics/graphs")
    assert detail.status_code == 200
    t = detail.get_json()["topic"]
    assert t["visualizer"] == "graph_traversal"
    assert len(t["conceptual_questions"]) >= 1
    assert t["code_example"]

    assert client.get("/api/coding/dsa/topics/not-a-topic").status_code == 404


def test_ai_code_reviewer_labels_estimated_vs_measured_and_detects_issues(client, monkeypatch):
    cp_routes.reset_coding_rate_limits()
    monkeypatch.setitem(client.application.extensions, "tina_ai_client", None)

    nested_code = "for i in range(n):\n    for j in range(n):\n        print(i, j)\n"
    res = client.post(
        "/api/coding/review",
        json={"language": "python", "code": nested_code, "runtime_ms": 18, "passed_count": 2, "total_count": 3},
    )
    assert res.status_code == 200
    rev = res.get_json()["review"]
    assert rev["analysis_kind"] == "estimated"
    assert "Estimated" in rev["estimated_time_complexity"]
    assert "O(N^2)" in rev["estimated_time_complexity"]
    assert rev["measured_runtime_ms"] == 18
    assert rev["ai_used"] is False

    # SQL WHERE COUNT(*) logical bug caught deterministically
    sql_rev = client.post(
        "/api/coding/review",
        json={"language": "sql", "code": "SELECT branch FROM students WHERE COUNT(*) > 1 GROUP BY branch;"},
    ).get_json()["review"]
    assert any("HAVING" in issue for issue in sql_rev["logical_issues"])

    # Mocked Groq reviewer works cleanly
    monkeypatch.setitem(client.application.extensions, "tina_ai_client", SimpleNamespace(ok=True))
    monkeypatch.setitem(
        client.application.extensions,
        "tina_generate_verified_answer",
        lambda messages, model, verification_context: ("Estimated O(N^2). Consider a hash map to reach O(N).", True),
    )
    ai_rev = client.post("/api/coding/review", json={"language": "python", "code": nested_code}).get_json()["review"]
    assert ai_rev["ai_used"] is True
    assert "hash map" in ai_rev["summary"].lower()


def test_individual_practice_contest_lifecycle_scoring_and_isolation(client):
    tpls = client.get("/api/coding/contests/templates").get_json()["templates"]
    assert len(tpls) >= 3

    start = client.post("/api/coding/contests/start", json={"template_id": "py-sprint-30"})
    assert start.status_code == 201
    contest = start.get_json()["contest"]
    cid = contest["id"]
    assert contest["status"] == "active"
    assert contest["score"] == 0
    assert contest["max_score"] == 300

    # Submit wrong output (spoofed passed=True ignored!) -> 0 points
    wrong = client.post(
        f"/api/coding/contests/{cid}/submit",
        json={
            "problem_id": "py-practice-sum-even",
            "test_results": [{"id": "tc1", "stdout": "999", "passed": True}],
        },
    )
    assert wrong.status_code == 201
    assert wrong.get_json()["points_awarded"] == 0

    # Submit real correct outputs for py-practice-sum-even -> 100 pts
    good = client.post(
        f"/api/coding/contests/{cid}/submit",
        json={
            "problem_id": "py-practice-sum-even",
            "test_results": [
                {"id": "tc1", "stdout": "12", "stderr": ""},
                {"id": "tc2", "stdout": "30", "stderr": ""},
                {"id": "tc3", "stdout": "0", "stderr": ""},
                {"id": "tc4", "stdout": "2550", "stderr": ""},
            ],
        },
    )
    assert good.status_code == 201
    assert good.get_json()["points_awarded"] == 100
    assert good.get_json()["contest"]["score"] == 100

    # User 2 cannot read, submit to, or finish User 1's contest
    with tina_app.app.app_context():
        conn = get_db()
        cur = conn.execute(
            "INSERT INTO users (email, password_hash, name, created_at) VALUES ('ar2@tina.edu', '', 'AR2', '2026-01-01T00:00:00Z')"
        )
        conn.commit()
        u2 = cur.lastrowid

    with client.session_transaction() as sess:
        sess["user_id"] = u2
    assert client.get(f"/api/coding/contests/{cid}").status_code == 404
    assert client.post(f"/api/coding/contests/{cid}/finish").status_code == 404

    # Back to User 1 -> finish contest, verify export & account delete
    with client.session_transaction() as sess:
        sess.pop("user_id", None)
    fin = client.post(f"/api/coding/contests/{cid}/finish")
    assert fin.status_code == 200
    assert fin.get_json()["contest"]["status"] == "completed"

    exported = json.loads(client.get("/api/auth/export").data.decode("utf-8"))
    assert len(exported["coding_contests"]) == 1

    del_res = client.delete("/api/auth/account")
    assert del_res.status_code == 200
    client.environ_base["HTTP_X_CSRF_TOKEN"] = del_res.get_json()["csrf_token"]
    assert client.get("/api/coding/contests").get_json()["contests"] == []


def test_interview_readiness_and_arena_ui_elements(client):
    res = client.get("/api/coding/interview/readiness?language=python")
    assert res.status_code == 200
    data = res.get_json()
    assert data["language"] == "python"
    assert len(data["topics"]) == 16
    assert "no fake scores" in data["note"].lower()

    page = client.get("/coding-practice")
    assert page.status_code == 200
    assert b"cpArenaView" in page.data
    assert b"coding_arena.js" in page.data
    assert b"arenaVizSelect" in page.data
    assert b"cpReviewBtn" in page.data
