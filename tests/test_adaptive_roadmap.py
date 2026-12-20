"""Tests for Personalized Coding Roadmap & Adaptive Learning Engine."""

import json
from datetime import datetime, timedelta, timezone

import app as tina_app
from db.connection import get_db


def _submit_fail(client, problem_id="py-practice-sum-even", stderr="TypeError: unsupported operand"):
    return client.post(
        "/api/coding/submissions",
        json={
            "problem_id": problem_id,
            "code": "print(0)",
            "stderr": stderr,
            "mastery_score": 100,  # spoofed score must be completely ignored!
            "test_results": [
                {"id": "tc1", "stdout": "0", "stderr": stderr},
                {"id": "tc2", "stdout": "0", "stderr": stderr},
                {"id": "tc3", "stdout": "0", "stderr": stderr},
                {"id": "tc4", "stdout": "0", "stderr": stderr},
            ],
        },
    )


def _submit_sum_even_pass(client):
    return client.post(
        "/api/coding/submissions",
        json={
            "problem_id": "py-practice-sum-even",
            "code": "n=int(input()); print(sum(range(2, n+1, 2)))",
            "test_results": [
                {"id": "tc1", "stdout": "12", "stderr": ""},
                {"id": "tc2", "stdout": "30", "stderr": ""},
                {"id": "tc3", "stdout": "0", "stderr": ""},
                {"id": "tc4", "stdout": "2550", "stderr": ""},
            ],
        },
    )


def test_new_student_roadmaps_exist_for_all_6_languages(client):
    for lang in ("python", "c", "cpp", "java", "javascript", "sql"):
        res = client.get(f"/api/coding/roadmap?language={lang}")
        assert res.status_code == 200
        rm = res.get_json()["roadmap"]
        assert rm["language"] == lang
        assert len(rm["topics"]) == 6
        assert rm["overall_progress_pct"] == 0
        assert rm["topics"][0]["unlocked"] is True
        assert rm["mastered_count"] == 0


def test_multi_observation_weakness_and_mastery_and_language_isolation(client):
    # 1st failed attempt -> must be 'developing', NOT 'weak'!
    _submit_fail(client)
    rm1 = client.get("/api/coding/roadmap?language=python").get_json()["roadmap"]
    py_fund = rm1["topics"][0]
    assert py_fund["effective_status"] == "developing"
    assert py_fund["mastery_score"] == 0  # spoofed mastery_score=100 ignored!
    assert rm1["weak_concepts"] == []

    # 2nd failed attempt with repeated TypeError -> NOW classified as 'weak'
    _submit_fail(client)
    rm2 = client.get("/api/coding/roadmap?language=python").get_json()["roadmap"]
    py_fund2 = rm2["topics"][0]
    assert py_fund2["effective_status"] == "weak"
    assert py_fund2["last_error_signature"] == "TypeError"
    assert py_fund2["error_repeat_count"] == 2
    assert len(rm2["weak_concepts"]) == 1

    # Python weakness must NOT leak into C or Java
    c_rm = client.get("/api/coding/roadmap?language=c").get_json()["roadmap"]
    assert c_rm["topics"][0]["effective_status"] == "not_started"
    assert c_rm["weak_concepts"] == []


def test_assessment_hides_answers_grades_server_side_and_unlocks_mastery(client):
    # GET must never expose answer keys or explanations
    q_res = client.get("/api/coding/assessments/python/py-fundamentals")
    assert q_res.status_code == 200
    questions = q_res.get_json()["questions"]
    assert len(questions) == 2
    for q in questions:
        assert "answer" not in q
        assert "explanation" not in q

    # 1st pass via problem submission -> still developing (observations=1 < 2)
    _submit_sum_even_pass(client)
    rm_mid = client.get("/api/coding/roadmap?language=python").get_json()["roadmap"]
    assert rm_mid["topics"][0]["effective_status"] == "developing"

    # 2nd observation via passing short assessment -> NOW mastered!
    sub = client.post(
        "/api/coding/assessments/python/py-fundamentals/submit",
        json={"answers": {"q1": 2, "q2": 1}},
    )
    assert sub.status_code == 201
    assess = sub.get_json()["assessment"]
    assert assess["passed"] is True
    assert assess["score_pct"] == 100
    rm_done = sub.get_json()["roadmap"]
    assert rm_done["topics"][0]["effective_status"] == "mastered"
    assert rm_done["readiness"]["readiness_percentage"] > 0


def test_spaced_repetition_flags_due_revision(client):
    _submit_sum_even_pass(client)
    client.post(
        "/api/coding/assessments/python/py-fundamentals/submit",
        json={"answers": {"q1": 2, "q2": 1}},
    )
    # Push next_review_at into the past to verify revision scheduler detects it
    past = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()
    with tina_app.app.app_context():
        conn = get_db()
        conn.execute(
            "UPDATE coding_concept_mastery SET next_review_at = ? WHERE user_id = 1 AND language = 'python' AND topic_id = 'py-fundamentals'",
            (past,),
        )
        conn.commit()

    rm = client.get("/api/coding/roadmap?language=python").get_json()["roadmap"]
    assert rm["topics"][0]["due_revision"] is True
    assert rm["topics"][0]["effective_status"] == "needs_revision"
    assert len(rm["revision_queue"]) == 1


def test_recommendations_offline_fallback_and_weekly_study_plan(client, monkeypatch):
    monkeypatch.setitem(client.application.extensions, "tina_ai_client", None)
    _submit_fail(client)
    _submit_fail(client)

    rec_res = client.post("/api/coding/recommendations", json={"language": "python"})
    assert rec_res.status_code == 201
    data = rec_res.get_json()
    assert data["ai_used"] is False
    assert any(r["kind"] == "weakness_support" for r in data["recommendations"])
    assert "TypeError" in json.dumps(data["recommendations"])

    # Recommendation history persists
    hist = client.get("/api/coding/recommendations?language=python").get_json()["recommendations"]
    assert len(hist) >= 1

    # Weekly study plan grounded in weak concept
    plan = client.post("/api/coding/study-plan", json={"language": "python", "minutes_per_day": 30}).get_json()["plan"]
    assert len(plan["schedule"]) == 7
    assert plan["total_minutes_week"] == 210
    assert plan["grounded_on"]["weak_count"] == 1


def test_adaptive_user_isolation_export_delete_and_csrf(client):
    _submit_sum_even_pass(client)
    client.post("/api/coding/assessments/python/py-fundamentals/submit", json={"answers": {"q1": 2, "q2": 1}})
    client.post("/api/coding/recommendations", json={"language": "python"})

    # User 2 sees a clean slate
    with tina_app.app.app_context():
        conn = get_db()
        cur = conn.execute(
            "INSERT INTO users (email, password_hash, name, created_at) VALUES ('ad2@tina.edu', '', 'AD2', '2026-01-01T00:00:00Z')"
        )
        conn.commit()
        u2 = cur.lastrowid

    with client.session_transaction() as sess:
        sess["user_id"] = u2
    assert client.get("/api/coding/roadmap?language=python").get_json()["roadmap"]["mastered_count"] == 0
    assert client.get("/api/coding/recommendations?language=python").get_json()["recommendations"] == []

    # Back to User 1 -> export & delete include all 3 adaptive tables
    with client.session_transaction() as sess:
        sess.pop("user_id", None)
    exported = json.loads(client.get("/api/auth/export").data.decode("utf-8"))
    assert len(exported["coding_concept_mastery"]) >= 1
    assert len(exported["coding_assessments"]) == 1
    assert len(exported["coding_recommendations"]) >= 1

    del_res = client.delete("/api/auth/account")
    assert del_res.status_code == 200
    client.environ_base["HTTP_X_CSRF_TOKEN"] = del_res.get_json()["csrf_token"]
    assert client.get("/api/coding/roadmap?language=python").get_json()["roadmap"]["mastered_count"] == 0
    assert client.get("/api/coding/recommendations?language=python").get_json()["recommendations"] == []

    # CSRF enforced
    saved = client.environ_base.pop("HTTP_X_CSRF_TOKEN")
    try:
        assert client.post("/api/coding/recommendations", json={"language": "python"}).status_code == 403
        assert client.post("/api/coding/study-plan", json={"language": "python"}).status_code == 403
    finally:
        client.environ_base["HTTP_X_CSRF_TOKEN"] = saved


def test_coding_practice_renders_roadmap_tab_and_panels(client):
    res = client.get("/coding-practice")
    assert res.status_code == 200
    assert b"My Roadmap" in res.data
    assert b"cpRoadmapView" in res.data
    assert b"cpAssessmentPanel" in res.data
    assert b"cpStudyPlanBtn" in res.data
