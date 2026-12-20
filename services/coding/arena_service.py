"""Competitive Programming Practice Contests & Interview Readiness Service.

Design invariants:
- Individual practice contests ONLY — zero fake participants or artificial leaderboards.
- Schema supports future multiplayer room IDs cleanly.
- Interview readiness derives directly from existing `coding_concept_mastery` and
  `coding_submissions` (zero duplicated mastery records).
"""

import json
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from db.connection import get_db
from services.coding import adaptive_engine, curriculum, dsa_catalog, execution_service

CONTEST_TEMPLATES: List[Dict[str, Any]] = [
    {
        "id": "py-sprint-30",
        "title": "Python Fundamentals Sprint",
        "language": "python",
        "difficulty": "Beginner",
        "duration_minutes": 30,
        "problem_ids": ["py-practice-sum-even", "py-debug-factorial", "py-challenge-fizzbuzz"],
        "points_per_problem": 100,
    },
    {
        "id": "js-speed-25",
        "title": "JavaScript Problem-Solving Round",
        "language": "javascript",
        "difficulty": "Intermediate",
        "duration_minutes": 25,
        "problem_ids": ["js-practice-word-count", "js-debug-equality", "js-challenge-anagram"],
        "points_per_problem": 100,
    },
    {
        "id": "sql-query-cup",
        "title": "SQL Query Cup",
        "language": "sql",
        "difficulty": "Intermediate",
        "duration_minutes": 30,
        "problem_ids": ["sql-learn-select", "sql-practice-groupby", "sql-debug-having", "sql-interview-join"],
        "points_per_problem": 100,
    },
    {
        "id": "py-interview-pack",
        "title": "DSA & Interview Warmup (Python)",
        "language": "python",
        "difficulty": "Intermediate",
        "duration_minutes": 40,
        "problem_ids": ["py-practice-palindrome", "py-interview-two-sum"],
        "points_per_problem": 150,
    },
]

TEMPLATES_BY_ID = {t["id"]: t for t in CONTEST_TEMPLATES}


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: Optional[datetime] = None) -> str:
    return (dt or _utc_now()).isoformat()


def list_contest_templates() -> List[Dict[str, Any]]:
    return [dict(t) for t in CONTEST_TEMPLATES]


def _contest_dict(row, include_submissions: bool = False) -> Dict[str, Any]:
    try:
        pids = json.loads(row["problem_ids_json"])
    except (TypeError, json.JSONDecodeError):
        pids = []
    data: Dict[str, Any] = {
        "id": row["id"],
        "template_id": row["template_id"],
        "title": row["title"],
        "difficulty": row["difficulty"],
        "language": row["language"],
        "problem_ids": pids,
        "problems": [curriculum.get_problem(pid) for pid in pids if curriculum.get_problem(pid)],
        "duration_minutes": row["duration_minutes"],
        "status": row["status"],
        "score": row["score"],
        "max_score": row["max_score"],
        "started_at": row["started_at"],
        "ends_at": row["ends_at"],
        "completed_at": row["completed_at"],
        "created_at": row["created_at"],
    }
    if include_submissions:
        subs = get_db().execute(
            "SELECT problem_id, language, passed_count, total_count, status, points, created_at FROM coding_contest_submissions WHERE contest_id = ? ORDER BY created_at DESC",
            (row["id"],),
        ).fetchall()
        data["submissions"] = [dict(s) for s in subs]
    return data


def start_contest(user_id: int, template_id: str) -> Dict[str, Any]:
    tpl = TEMPLATES_BY_ID.get(str(template_id or "").strip())
    if not tpl:
        raise LookupError("Contest template not found.")
    now = _utc_now()
    ends = now + timedelta(minutes=int(tpl["duration_minutes"]))
    max_score = len(tpl["problem_ids"]) * int(tpl["points_per_problem"])

    conn = get_db()
    cur = conn.execute(
        """
        INSERT INTO coding_contests (
            user_id, template_id, title, difficulty, language, problem_ids_json,
            duration_minutes, status, score, max_score, started_at, ends_at, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, 'active', 0, ?, ?, ?, ?)
        """,
        (
            int(user_id), tpl["id"], tpl["title"], tpl["difficulty"], tpl["language"],
            json.dumps(tpl["problem_ids"]), int(tpl["duration_minutes"]),
            max_score, _iso(now), _iso(ends), _iso(now),
        ),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM coding_contests WHERE id = ?", (cur.lastrowid,)).fetchone()
    return _contest_dict(row, include_submissions=True)


def list_user_contests(user_id: int) -> List[Dict[str, Any]]:
    rows = get_db().execute(
        "SELECT * FROM coding_contests WHERE user_id = ? ORDER BY created_at DESC LIMIT 30",
        (int(user_id),),
    ).fetchall()
    return [_contest_dict(r, include_submissions=False) for r in rows]


def get_contest(user_id: int, contest_id: int) -> Optional[Dict[str, Any]]:
    row = get_db().execute(
        "SELECT * FROM coding_contests WHERE id = ? AND user_id = ?",
        (int(contest_id), int(user_id)),
    ).fetchone()
    return _contest_dict(row, include_submissions=True) if row else None


def submit_contest_problem(
    user_id: int,
    contest_id: int,
    problem_id: str,
    test_results: List[Dict[str, Any]],
) -> Dict[str, Any]:
    uid = int(user_id)
    conn = get_db()
    row = conn.execute(
        "SELECT * FROM coding_contests WHERE id = ? AND user_id = ?",
        (int(contest_id), uid),
    ).fetchone()
    if row is None:
        raise LookupError("Contest not found.")
    if row["status"] != "active":
        raise ValueError(f"Contest is already {row['status']}.")

    pids = json.loads(row["problem_ids_json"] or "[]")
    if problem_id not in pids:
        raise ValueError("This problem is not part of the selected contest.")

    full_problem = curriculum.PROBLEMS_BY_ID.get(problem_id)
    if not full_problem:
        raise LookupError("Problem not found.")

    ev = execution_service.evaluate_test_results(full_problem.get("test_cases", []), test_results)
    tpl = TEMPLATES_BY_ID.get(row["template_id"], {"points_per_problem": 100})
    per_prob = int(tpl.get("points_per_problem", 100))
    points = round(per_prob * (ev["passed_count"] / ev["total_count"])) if ev["total_count"] else 0

    conn.execute(
        """
        INSERT INTO coding_contest_submissions (
            contest_id, user_id, problem_id, language, passed_count, total_count, status, points, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (int(contest_id), uid, problem_id, full_problem["language"], ev["passed_count"], ev["total_count"], ev["status"], points, _iso()),
    )

    # Best score per problem sums to total personal contest score
    best_rows = conn.execute(
        "SELECT problem_id, MAX(points) AS best_pts FROM coding_contest_submissions WHERE contest_id = ? GROUP BY problem_id",
        (int(contest_id),),
    ).fetchall()
    total_score = sum(int(r["best_pts"] or 0) for r in best_rows)
    conn.execute("UPDATE coding_contests SET score = ? WHERE id = ?", (total_score, int(contest_id)))
    conn.commit()

    return {
        "evaluation": ev,
        "points_awarded": points,
        "contest": get_contest(uid, contest_id),
    }


def finish_contest(user_id: int, contest_id: int) -> Optional[Dict[str, Any]]:
    uid = int(user_id)
    conn = get_db()
    row = conn.execute(
        "SELECT * FROM coding_contests WHERE id = ? AND user_id = ?",
        (int(contest_id), uid),
    ).fetchone()
    if row is None:
        return None
    if row["status"] == "active":
        conn.execute(
            "UPDATE coding_contests SET status = 'completed', completed_at = ? WHERE id = ? AND user_id = ?",
            (_iso(), int(contest_id), uid),
        )
        conn.commit()
    return get_contest(uid, contest_id)


def get_interview_readiness(user_id: int, language: str = "python") -> Dict[str, Any]:
    """Compute topic-wise interview readiness directly from existing roadmap mastery + submissions."""
    rm = adaptive_engine.build_personalized_roadmap(user_id, language)
    subs = get_db().execute(
        "SELECT problem_id, status FROM coding_submissions WHERE user_id = ? AND mode = 'interview'",
        (int(user_id),),
    ).fetchall()
    solved_interview = len({s["problem_id"] for s in subs if s["status"] == "solved"})
    attempted_interview = len({s["problem_id"] for s in subs})

    topic_status = []
    for dsa in dsa_catalog.list_dsa_topics():
        linked_ids = set(dsa.get("problem_ids", []))
        matched_solved = sum(
            1 for s in subs if s["status"] == "solved" and s["problem_id"] in linked_ids
        )
        topic_status.append({
            "id": dsa["id"],
            "title": dsa["title"],
            "difficulty": dsa["difficulty"],
            "interview_solved": matched_solved,
            "has_practice_problems": bool(linked_ids),
            "ready": matched_solved >= 1,
        })

    return {
        "language": rm["language"],
        "roadmap_readiness": rm["readiness"],
        "interview_problems_attempted": attempted_interview,
        "interview_problems_solved": solved_interview,
        "topics": topic_status,
        "note": "Readiness reflects only verified submissions and assessments in your account (no fake scores).",
    }
