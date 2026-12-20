"""SQLite persistence, adaptive difficulty, weak-topic analytics, and achievements for Coding Practice."""

import json
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from db.connection import get_db
from services.coding.curriculum import LANGUAGE_ORDER, LANGUAGES, PROBLEMS, PROBLEMS_BY_ID, _public_problem


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def record_submission(
    user_id: int,
    *,
    problem_id: str,
    language: str,
    mode: str,
    topic: str,
    difficulty: str,
    code: str,
    stdin_input: str = "",
    stdout: str = "",
    stderr: str = "",
    passed_count: int = 0,
    total_count: int = 0,
    status: str = "attempted",
    runtime_ms: int = 0,
    execution_source: str = "none",
    ai_feedback: str = "",
) -> Dict[str, Any]:
    now = _utc_now()
    conn = get_db()
    cur = conn.execute(
        """
        INSERT INTO coding_submissions (
            user_id, problem_id, language, mode, topic, difficulty, code, stdin_input,
            stdout, stderr, passed_count, total_count, status, runtime_ms,
            execution_source, ai_feedback, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            int(user_id),
            str(problem_id)[:80],
            str(language)[:30].lower(),
            str(mode)[:30].lower(),
            str(topic)[:80],
            str(difficulty)[:24],
            str(code)[:12000],
            str(stdin_input)[:4000],
            str(stdout)[:8000],
            str(stderr)[:8000],
            int(passed_count),
            int(total_count),
            str(status)[:24],
            max(0, int(runtime_ms)),
            str(execution_source)[:40],
            str(ai_feedback)[:4000],
            now,
        ),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM coding_submissions WHERE id = ?", (cur.lastrowid,)).fetchone()
    return dict(row)


def list_submissions(user_id: int, language: Optional[str] = None, limit: int = 30) -> List[Dict[str, Any]]:
    capped = max(1, min(int(limit), 100))
    if language and language.lower() != "all":
        rows = get_db().execute(
            """
            SELECT id, problem_id, language, mode, topic, difficulty, passed_count,
                   total_count, status, runtime_ms, execution_source, created_at
            FROM coding_submissions
            WHERE user_id = ? AND language = ?
            ORDER BY created_at DESC, id DESC
            LIMIT ?
            """,
            (int(user_id), language.lower(), capped),
        ).fetchall()
    else:
        rows = get_db().execute(
            """
            SELECT id, problem_id, language, mode, topic, difficulty, passed_count,
                   total_count, status, runtime_ms, execution_source, created_at
            FROM coding_submissions
            WHERE user_id = ?
            ORDER BY created_at DESC, id DESC
            LIMIT ?
            """,
            (int(user_id), capped),
        ).fetchall()
    return [dict(r) for r in rows]


def set_project_milestone(user_id: int, project_id: str, milestone_index: int, completed: bool) -> Dict[str, Any]:
    now = _utc_now()
    conn = get_db()
    conn.execute(
        """
        INSERT INTO coding_project_milestones (user_id, project_id, milestone_index, completed, updated_at)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(user_id, project_id, milestone_index) DO UPDATE SET
            completed = excluded.completed,
            updated_at = excluded.updated_at
        """,
        (int(user_id), str(project_id)[:80], int(milestone_index), int(bool(completed)), now),
    )
    conn.commit()
    return get_project_milestones(user_id, project_id)


def get_project_milestones(user_id: int, project_id: str) -> Dict[str, Any]:
    rows = get_db().execute(
        "SELECT milestone_index, completed FROM coding_project_milestones WHERE user_id = ? AND project_id = ?",
        (int(user_id), str(project_id)),
    ).fetchall()
    return {
        "project_id": project_id,
        "completed_indices": sorted(r["milestone_index"] for r in rows if r["completed"]),
    }


def save_mentor_message(user_id: int, problem_id: str, language: str, mode: str, role: str, content: str) -> None:
    uid = int(user_id)
    conn = get_db()
    row = conn.execute(
        "SELECT messages_json FROM coding_mentor_sessions WHERE user_id = ? AND problem_id = ?",
        (uid, problem_id),
    ).fetchone()
    try:
        msgs = json.loads(row["messages_json"]) if row else []
    except (TypeError, json.JSONDecodeError):
        msgs = []
    msgs.append({"role": role, "content": str(content)[:2000], "at": _utc_now()})
    msgs = msgs[-24:]
    conn.execute(
        """
        INSERT INTO coding_mentor_sessions (user_id, problem_id, language, mode, messages_json, updated_at)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(user_id, problem_id) DO UPDATE SET
            messages_json = excluded.messages_json,
            updated_at = excluded.updated_at
        """,
        (uid, problem_id, language, mode, json.dumps(msgs), _utc_now()),
    )
    conn.commit()


def compute_adaptive_difficulty(solved_count: int, accuracy_pct: int) -> str:
    if solved_count >= 8 and accuracy_pct >= 75:
        return "Advanced"
    if solved_count >= 3 and accuracy_pct >= 55:
        return "Intermediate"
    return "Beginner"


def get_progress_dashboard(user_id: int) -> Dict[str, Any]:
    uid = int(user_id)
    conn = get_db()
    rows = conn.execute(
        """
        SELECT problem_id, language, mode, topic, difficulty, status, created_at
        FROM coding_submissions
        WHERE user_id = ?
        ORDER BY created_at ASC
        """,
        (uid,),
    ).fetchall()

    total_attempts = len(rows)
    correct_submissions = sum(1 for r in rows if r["status"] == "solved")
    solved_ids = {r["problem_id"] for r in rows if r["status"] == "solved"}
    solved_languages = {r["language"] for r in rows if r["status"] == "solved"}
    debug_solved = any(r["status"] == "solved" and r["mode"] == "debug" for r in rows)
    challenge_solved = any(r["status"] == "solved" and r["mode"] == "challenge" for r in rows)
    interview_solved = any(r["status"] == "solved" and r["mode"] == "interview" for r in rows)

    milestone_rows = conn.execute(
        "SELECT project_id, completed FROM coding_project_milestones WHERE user_id = ? AND completed = 1",
        (uid,),
    ).fetchall()
    project_milestones_done = len(milestone_rows)

    by_lang: Dict[str, Dict[str, Any]] = {}
    for lang_id in LANGUAGE_ORDER:
        lang_total_problems = sum(1 for p in PROBLEMS if p["language"] == lang_id)
        lang_rows = [r for r in rows if r["language"] == lang_id]
        lang_solved = len({r["problem_id"] for r in lang_rows if r["status"] == "solved"})
        by_lang[lang_id] = {
            "id": lang_id,
            "name": LANGUAGES[lang_id]["name"],
            "attempts": len(lang_rows),
            "solved": lang_solved,
            "total_problems": lang_total_problems,
            "percentage": round((lang_solved / lang_total_problems) * 100) if lang_total_problems else 0,
        }

    topic_stats: Dict[str, Dict[str, int]] = defaultdict(lambda: {"attempts": 0, "solved": 0})
    for r in rows:
        t = r["topic"] or "General"
        topic_stats[t]["attempts"] += 1
        if r["status"] == "solved":
            topic_stats[t]["solved"] += 1

    weak_topics = [
        {"topic": t, "attempts": st["attempts"], "solved": st["solved"]}
        for t, st in topic_stats.items()
        if st["solved"] == 0 or (st["attempts"] >= 2 and (st["solved"] / st["attempts"]) < 0.5)
    ]
    weak_topics.sort(key=lambda item: (item["solved"], -item["attempts"]))

    accuracy_pct = round((correct_submissions / total_attempts) * 100) if total_attempts else 0
    adaptive_level = compute_adaptive_difficulty(len(solved_ids), accuracy_pct)

    # Active practice days (strictly from real recorded submission dates)
    active_days = sorted({str(r["created_at"])[:10] for r in rows if r["created_at"]})

    # Achievements
    achievements = []
    if len(solved_ids) >= 1:
        achievements.append({"id": "first_solve", "title": "First Solve", "description": "Passed all test cases on your first coding problem."})
    if len(solved_languages) >= 2:
        achievements.append({"id": "polyglot", "title": "Polyglot Learner", "description": "Solved problems in 2 or more languages."})
    if debug_solved:
        achievements.append({"id": "bug_squasher", "title": "Bug Squasher", "description": "Fixed a broken program in Debug Mode."})
    if challenge_solved:
        achievements.append({"id": "daily_challenger", "title": "Challenger", "description": "Solved a Challenge Mode problem."})
    if interview_solved:
        achievements.append({"id": "interview_ready", "title": "Interview Ready", "description": "Solved an Interview Mode problem."})
    if project_milestones_done >= 1:
        achievements.append({"id": "project_builder", "title": "Project Builder", "description": "Completed a coding project milestone."})

    # Recommend next unsolved problem matching adaptive difficulty
    next_rec = None
    for p in PROBLEMS:
        if p["id"] not in solved_ids and p.get("test_cases") and p["level"] == adaptive_level:
            next_rec = _public_problem(p)
            break
    if next_rec is None:
        for p in PROBLEMS:
            if p["id"] not in solved_ids and p.get("test_cases"):
                next_rec = _public_problem(p)
                break

    return {
        "total_attempts": total_attempts,
        "correct_submissions": correct_submissions,
        "problems_solved": len(solved_ids),
        "solved_problem_ids": sorted(solved_ids),
        "total_problems": len(PROBLEMS),
        "accuracy_percentage": accuracy_pct,
        "topics_attempted": sorted(topic_stats.keys()),
        "weak_topics": weak_topics[:5],
        "active_days_count": len(active_days),
        "project_milestones_completed": project_milestones_done,
        "adaptive_difficulty": adaptive_level,
        "by_language": list(by_lang.values()),
        "achievements": achievements,
        "recommended_next": next_rec,
    }
