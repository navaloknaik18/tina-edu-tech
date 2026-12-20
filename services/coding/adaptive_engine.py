"""Adaptive Learning & Personalized Coding Roadmap Engine.

Design guarantees:
- Mastery is ALWAYS computed server-side from real SQLite observations (`coding_submissions`
  and `coding_assessments`). Frontend-provided scores are ignored.
- Single failed attempts NEVER classify a topic as `weak`.
- Viewing a lesson NEVER marks a topic as `mastered` — mastery requires sufficient
  evidence (`observations >= 2`, `mastery_score >= 0.80`, and >= 1 verified pass).
- Spaced repetition (SM-2 style) schedules reviews for mastered concepts and surfaces
  `needs_revision` automatically when due.
- Language isolation: Python mastery never transfers silently into C/Java/SQL.
"""

import json
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional

from db.connection import get_db
from services.coding import curriculum, roadmap_catalog

MASTERY_MIN_OBSERVATIONS = 2
MASTERY_SCORE_THRESHOLD = 0.80
WEAK_MIN_OBSERVATIONS = 2
WEAK_SCORE_THRESHOLD = 0.45

_ERROR_SIGNATURES = (
    ("SyntaxError", re.compile(r"\bSyntaxError\b", re.I)),
    ("IndentationError", re.compile(r"\bIndentationError\b", re.I)),
    ("NameError", re.compile(r"\bNameError\b|not defined|undeclared", re.I)),
    ("TypeError", re.compile(r"\bTypeError\b|incompatible types", re.I)),
    ("IndexError", re.compile(r"\bIndexError\b|out of bounds|ArrayIndexOutOfBounds", re.I)),
    ("ZeroDivisionError", re.compile(r"\bZeroDivisionError\b|division by zero", re.I)),
    ("SQLError", re.compile(r"no such column|no such table|misuse of aggregate|near \"", re.I)),
    ("Timeout", re.compile(r"Time Limit Exceeded|timeout", re.I)),
    ("CompileError", re.compile(r"error:|cannot find symbol|expected ';'", re.I)),
)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: Optional[datetime] = None) -> str:
    return (dt or _utc_now()).isoformat()


def classify_error_signature(stderr: str, status: str) -> str:
    text = str(stderr or "").strip()
    if text:
        for label, pattern in _ERROR_SIGNATURES:
            if pattern.search(text):
                return label
        return "RuntimeError"
    if status in ("failed", "partial"):
        return "WrongAnswer"
    return ""


def _next_sm2_interval(prev_interval: int, ease_factor: float, success: bool) -> tuple[int, float]:
    """Lightweight SM-2 spaced repetition interval update."""
    if not success:
        new_ease = max(1.3, round(ease_factor - 0.2, 2))
        return 1, new_ease
    new_ease = min(3.2, round(ease_factor + 0.08, 2))
    if prev_interval <= 1:
        return 3, new_ease
    if prev_interval <= 3:
        return 7, new_ease
    if prev_interval <= 7:
        return 14, new_ease
    return min(60, int(round(prev_interval * new_ease))), new_ease


def _recompute_and_persist_topic(
    user_id: int,
    language: str,
    topic_id: str,
    *,
    last_error_sig: str = "",
    verified_event_passed: Optional[bool] = None,
) -> Dict[str, Any]:
    """Recompute topic mastery strictly from authoritative SQLite rows."""
    uid = int(user_id)
    lang = str(language).strip().lower()
    node = roadmap_catalog.get_topic_node(lang, topic_id)
    if node is None:
        return {}

    conn = get_db()
    problem_ids = node.get("problem_ids", [])

    sub_rows = []
    if problem_ids:
        placeholders = ",".join("?" for _ in problem_ids)
        sub_rows = conn.execute(
            f"""
            SELECT passed_count, total_count, status, runtime_ms, stderr, created_at
            FROM coding_submissions
            WHERE user_id = ? AND language = ? AND problem_id IN ({placeholders})
            ORDER BY created_at ASC
            """,
            (uid, lang, *problem_ids),
        ).fetchall()

    assess_rows = conn.execute(
        """
        SELECT score_pct, passed, created_at
        FROM coding_assessments
        WHERE user_id = ? AND language = ? AND topic_id = ?
        ORDER BY created_at ASC
        """,
        (uid, lang, topic_id),
    ).fetchall()

    existing = conn.execute(
        "SELECT * FROM coding_concept_mastery WHERE user_id = ? AND language = ? AND topic_id = ?",
        (uid, lang, topic_id),
    ).fetchone()

    # Collect weighted observations (recent attempts weigh slightly more naturally via average)
    scores: List[float] = []
    passes = 0
    fails = 0
    runtimes: List[int] = []
    test_accuracies: List[float] = []
    error_counts: Dict[str, int] = {}
    last_at: Optional[str] = None

    for r in sub_rows:
        total = int(r["total_count"] or 0)
        passed_tc = int(r["passed_count"] or 0)
        if r["status"] == "solved":
            acc = 1.0
            passes += 1
        elif total > 0:
            acc = passed_tc / total
            fails += 1
        else:
            # Project/no-test submission counts as low-weight attempt, NOT mastery
            acc = 0.5
        scores.append(acc)
        if total > 0:
            test_accuracies.append(acc)
        if int(r["runtime_ms"] or 0) > 0:
            runtimes.append(int(r["runtime_ms"]))
        sig = classify_error_signature(r["stderr"], r["status"])
        if sig:
            error_counts[sig] = error_counts.get(sig, 0) + 1
        last_at = r["created_at"]

    for a in assess_rows:
        acc = float(a["score_pct"] or 0) / 100.0
        scores.append(acc)
        if a["passed"]:
            passes += 1
        else:
            fails += 1
        last_at = a["created_at"]

    attempts = len(scores)
    avg_score = round(sum(scores) / attempts, 3) if attempts else 0.0
    avg_test_acc = round(sum(test_accuracies) / len(test_accuracies), 3) if test_accuracies else 0.0
    avg_rt = round(sum(runtimes) / len(runtimes), 1) if runtimes else 0.0

    # Confidence grows smoothly with observations (caps at 1.0 at 5 observations)
    confidence = round(min(1.0, attempts / 5.0), 2)

    # Identify most repeated error signature
    top_err = last_error_sig
    repeat_cnt = 0
    if error_counts:
        top_err, repeat_cnt = max(error_counts.items(), key=lambda kv: kv[1])

    # Classify mastery with strict multi-observation thresholds
    if attempts == 0:
        status = "not_started"
    elif attempts >= MASTERY_MIN_OBSERVATIONS and avg_score >= MASTERY_SCORE_THRESHOLD and passes >= 1:
        status = "mastered"
    elif attempts >= WEAK_MIN_OBSERVATIONS and (avg_score < WEAK_SCORE_THRESHOLD or repeat_cnt >= 2):
        status = "weak"
    else:
        status = "developing"

    # SM-2 Spaced repetition scheduling
    prev_interval = int(existing["review_interval_days"]) if existing else 1
    prev_ease = float(existing["ease_factor"]) if existing else 2.5
    now_dt = _utc_now()
    next_review_at = existing["next_review_at"] if existing else None

    if verified_event_passed is not None:
        new_interval, new_ease = _next_sm2_interval(prev_interval, prev_ease, verified_event_passed)
        if status == "mastered" or verified_event_passed:
            next_review_at = _iso(now_dt + timedelta(days=new_interval))
        else:
            next_review_at = _iso(now_dt + timedelta(days=1))
    else:
        new_interval, new_ease = prev_interval, prev_ease
        if status == "mastered" and not next_review_at:
            next_review_at = _iso(now_dt + timedelta(days=3))

    conn.execute(
        """
        INSERT INTO coding_concept_mastery (
            user_id, language, topic_id, mastery_score, confidence, status,
            attempts, passes, fails, avg_test_accuracy, avg_runtime_ms,
            last_error_signature, error_repeat_count, review_interval_days,
            ease_factor, next_review_at, last_practiced_at, updated_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(user_id, language, topic_id) DO UPDATE SET
            mastery_score = excluded.mastery_score,
            confidence = excluded.confidence,
            status = excluded.status,
            attempts = excluded.attempts,
            passes = excluded.passes,
            fails = excluded.fails,
            avg_test_accuracy = excluded.avg_test_accuracy,
            avg_runtime_ms = excluded.avg_runtime_ms,
            last_error_signature = excluded.last_error_signature,
            error_repeat_count = excluded.error_repeat_count,
            review_interval_days = excluded.review_interval_days,
            ease_factor = excluded.ease_factor,
            next_review_at = excluded.next_review_at,
            last_practiced_at = excluded.last_practiced_at,
            updated_at = excluded.updated_at
        """,
        (
            uid, lang, topic_id, avg_score, confidence, status,
            attempts, passes, fails, avg_test_acc, avg_rt,
            top_err, repeat_cnt, new_interval, new_ease,
            next_review_at, last_at or _iso(now_dt), _iso(now_dt),
        ),
    )
    conn.commit()
    row = conn.execute(
        "SELECT * FROM coding_concept_mastery WHERE user_id = ? AND language = ? AND topic_id = ?",
        (uid, lang, topic_id),
    ).fetchone()
    return dict(row) if row else {}


def update_mastery_from_submission(
    user_id: int,
    language: str,
    problem_id: str,
    status: str,
    stderr: str = "",
) -> List[Dict[str, Any]]:
    topic_ids = roadmap_catalog.find_topics_for_problem(language, problem_id)
    sig = classify_error_signature(stderr, status)
    event_ok = status == "solved" if status in ("solved", "failed", "partial") else None
    updated = []
    for tid in topic_ids:
        updated.append(
            _recompute_and_persist_topic(
                user_id, language, tid, last_error_sig=sig, verified_event_passed=event_ok
            )
        )
    return updated


def submit_assessment(
    user_id: int,
    language: str,
    topic_id: str,
    answers: Dict[str, Any],
) -> Dict[str, Any]:
    """Grade a topic concept assessment strictly server-side and update mastery."""
    lang = str(language or "").strip().lower()
    node = roadmap_catalog.get_topic_node(lang, topic_id)
    if node is None:
        raise LookupError("Topic not found for this language.")

    questions = roadmap_catalog.get_assessment_questions(topic_id, include_answers=True)
    if not questions:
        raise ValueError("No assessment questions are configured for this topic yet.")

    correct = 0
    feedback = []
    safe_answers = {}
    for q in questions:
        qid = q["id"]
        given = answers.get(qid)
        try:
            given_idx = int(given) if given is not None and not isinstance(given, bool) else -1
        except (TypeError, ValueError):
            given_idx = -1
        safe_answers[qid] = given_idx
        is_ok = given_idx == q["answer"]
        if is_ok:
            correct += 1
        feedback.append({
            "id": qid,
            "kind": q["kind"],
            "correct": is_ok,
            "explanation": q["explanation"],
        })

    total = len(questions)
    score_pct = round((correct / total) * 100) if total else 0
    passed = score_pct >= 70

    conn = get_db()
    conn.execute(
        """
        INSERT INTO coding_assessments (
            user_id, language, topic_id, score_pct, passed, correct_count, total_count, answers_json, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (int(user_id), lang, topic_id, score_pct, int(passed), correct, total, json.dumps(safe_answers), _iso()),
    )
    conn.commit()

    mastery = _recompute_and_persist_topic(
        user_id, lang, topic_id, last_error_sig="" if passed else "ConceptGap", verified_event_passed=passed
    )
    return {
        "language": lang,
        "topic_id": topic_id,
        "score_pct": score_pct,
        "passed": passed,
        "correct_count": correct,
        "total_count": total,
        "feedback": feedback,
        "mastery": mastery,
    }


def _compute_readiness(topics: List[Dict[str, Any]]) -> Dict[str, Any]:
    beginner = [t for t in topics if t["difficulty"] == "Beginner"]
    intermediate = [t for t in topics if t["difficulty"] == "Intermediate"]

    beg_mastered = sum(1 for t in beginner if t["effective_status"] == "mastered")
    int_mastered = sum(1 for t in intermediate if t["effective_status"] == "mastered")
    total_mastered = sum(1 for t in topics if t["effective_status"] == "mastered")

    if beginner and beg_mastered < len(beginner):
        target = "Intermediate"
        pct = round((beg_mastered / len(beginner)) * 100)
        remaining = len(beginner) - beg_mastered
        summary = f"Master {remaining} more Beginner topic(s) to unlock full Intermediate readiness."
    elif intermediate and int_mastered < len(intermediate):
        target = "Advanced"
        pct = round((int_mastered / len(intermediate)) * 100)
        remaining = len(intermediate) - int_mastered
        summary = f"Master {remaining} more Intermediate topic(s) to reach Advanced readiness."
    else:
        target = "Mastery"
        pct = round((total_mastered / len(topics)) * 100) if topics else 0
        summary = "Great progress! Continue challenging yourself with Interview and Project modes."

    return {
        "current_tier": "Beginner" if target == "Intermediate" else ("Intermediate" if target == "Advanced" else "Advanced"),
        "next_tier": target,
        "readiness_percentage": pct,
        "mastered_topics": total_mastered,
        "total_topics": len(topics),
        "summary": summary,
    }


def build_personalized_roadmap(user_id: int, language: str = "python") -> Dict[str, Any]:
    uid = int(user_id)
    lang = str(language or "python").strip().lower()
    nodes = roadmap_catalog.get_language_roadmap(lang)
    if not nodes:
        raise ValueError(f"Unsupported roadmap language '{lang}'.")

    rows = get_db().execute(
        "SELECT * FROM coding_concept_mastery WHERE user_id = ? AND language = ?",
        (uid, lang),
    ).fetchall()
    by_topic = {r["topic_id"]: dict(r) for r in rows}
    now_iso = _iso()

    enriched: List[Dict[str, Any]] = []
    status_lookup: Dict[str, str] = {}

    for node in nodes:
        tid = node["id"]
        m = by_topic.get(tid)
        base_status = m["status"] if m else "not_started"
        due_revision = False
        if m and m["status"] == "mastered" and m.get("next_review_at") and m["next_review_at"] <= now_iso:
            due_revision = True
        eff_status = "needs_revision" if due_revision else base_status
        status_lookup[tid] = base_status

        prereqs = node.get("prereqs", [])
        unlocked = not prereqs or all(
            status_lookup.get(pr) in ("mastered", "developing") or by_topic.get(pr, {}).get("attempts", 0) >= 1
            for pr in prereqs
        )
        # First topic is always unlocked
        if node["level"] == 1:
            unlocked = True

        problems = [curriculum.get_problem(pid) for pid in node.get("problem_ids", [])]
        problems = [p for p in problems if p is not None]

        enriched.append({
            **node,
            "unlocked": unlocked,
            "due_revision": due_revision,
            "effective_status": eff_status,
            "mastery_score": round(float(m["mastery_score"]) * 100) if m else 0,
            "confidence": round(float(m["confidence"]) * 100) if m else 0,
            "attempts": int(m["attempts"]) if m else 0,
            "passes": int(m["passes"]) if m else 0,
            "fails": int(m["fails"]) if m else 0,
            "last_error_signature": m["last_error_signature"] if m else "",
            "error_repeat_count": int(m["error_repeat_count"]) if m else 0,
            "review_interval_days": int(m["review_interval_days"]) if m else 1,
            "next_review_at": m["next_review_at"] if m else None,
            "has_assessment": bool(roadmap_catalog.get_assessment_questions(tid)),
            "linked_problems": [
                {"id": p["id"], "title": p["title"], "mode": p["mode"], "level": p["level"]}
                for p in problems
            ],
        })

    # Adaptive priority queue: revision -> weak -> unlocked developing -> unlocked not_started
    weak_topics = [t for t in enriched if t["effective_status"] == "weak"]
    revision_queue = [t for t in enriched if t["due_revision"]]
    mastered_topics = [t for t in enriched if t["effective_status"] == "mastered"]
    developing_topics = [t for t in enriched if t["effective_status"] == "developing"]
    upcoming_topics = [t for t in enriched if t["effective_status"] == "not_started" and t["unlocked"]]

    next_recommended = (
        revision_queue[0] if revision_queue
        else weak_topics[0] if weak_topics
        else developing_topics[0] if developing_topics
        else upcoming_topics[0] if upcoming_topics
        else enriched[0]
    )

    overall_pct = round(sum(t["mastery_score"] for t in enriched) / len(enriched)) if enriched else 0
    readiness = _compute_readiness(enriched)

    return {
        "language": lang,
        "overall_progress_pct": overall_pct,
        "topics": enriched,
        "weak_concepts": weak_topics,
        "revision_queue": revision_queue,
        "mastered_count": len(mastered_topics),
        "developing_count": len(developing_topics),
        "upcoming_topics": upcoming_topics,
        "next_recommended_topic": next_recommended,
        "readiness": readiness,
    }


def list_recommendations(user_id: int, language: Optional[str] = None, limit: int = 12) -> List[Dict[str, Any]]:
    capped = max(1, min(int(limit), 50))
    if language and language.lower() != "all":
        rows = get_db().execute(
            """
            SELECT id, language, kind, topic_id, title, rationale, recommended_difficulty, action_target, source, created_at
            FROM coding_recommendations
            WHERE user_id = ? AND language = ?
            ORDER BY created_at DESC, id DESC
            LIMIT ?
            """,
            (int(user_id), language.lower(), capped),
        ).fetchall()
    else:
        rows = get_db().execute(
            """
            SELECT id, language, kind, topic_id, title, rationale, recommended_difficulty, action_target, source, created_at
            FROM coding_recommendations
            WHERE user_id = ?
            ORDER BY created_at DESC, id DESC
            LIMIT ?
            """,
            (int(user_id), capped),
        ).fetchall()
    return [dict(r) for r in rows]


def generate_recommendations(
    user_id: int,
    language: str = "python",
    *,
    ai_client: Any = None,
    model: Optional[str] = None,
    answer_fn: Optional[Callable] = None,
) -> Dict[str, Any]:
    """Generate recommendations strictly grounded in real DB roadmap state (+ optional Groq coach note)."""
    roadmap = build_personalized_roadmap(user_id, language)
    uid = int(user_id)
    lang = roadmap["language"]
    now = _iso()
    recs: List[Dict[str, Any]] = []

    if roadmap["revision_queue"]:
        top = roadmap["revision_queue"][0]
        recs.append({
            "kind": "revision",
            "topic_id": top["id"],
            "title": f"Revise: {top['title']}",
            "rationale": f"Scheduled spaced-repetition check-in (previously mastered, interval {top['review_interval_days']}d).",
            "recommended_difficulty": top["difficulty"],
            "action_target": top["linked_problems"][0]["id"] if top["linked_problems"] else "",
            "source": "spaced_repetition",
        })

    if roadmap["weak_concepts"]:
        weak = roadmap["weak_concepts"][0]
        err_note = f" Repeated error: {weak['last_error_signature']} ({weak['error_repeat_count']}x)." if weak["last_error_signature"] else ""
        recs.append({
            "kind": "weakness_support",
            "topic_id": weak["id"],
            "title": f"Strengthen: {weak['title']}",
            "rationale": f"Mastery is {weak['mastery_score']}% over {weak['attempts']} attempts.{err_note} Try a simpler explanation and guided practice.",
            "recommended_difficulty": "Beginner",
            "action_target": weak["linked_problems"][0]["id"] if weak["linked_problems"] else "",
            "source": "weakness_detector",
        })

    nxt = roadmap["next_recommended_topic"]
    if nxt and not any(r["topic_id"] == nxt["id"] for r in recs):
        recs.append({
            "kind": "next_topic",
            "topic_id": nxt["id"],
            "title": f"Next up: {nxt['title']}",
            "rationale": f"Recommended based on your current {roadmap['readiness']['current_tier']} readiness ({roadmap['readiness']['readiness_percentage']}%).",
            "recommended_difficulty": nxt["difficulty"],
            "action_target": nxt["linked_problems"][0]["id"] if nxt["linked_problems"] else "",
            "source": "adaptive_planner",
        })

    # Optional AI coach summary strictly grounded in the real computed roadmap JSON
    coach_summary = ""
    if ai_client is not None and answer_fn is not None:
        facts = (
            f"Language: {lang}\n"
            f"Overall progress: {roadmap['overall_progress_pct']}%\n"
            f"Readiness: {roadmap['readiness']['summary']}\n"
            f"Weak topics: {[t['title'] for t in roadmap['weak_concepts']]}\n"
            f"Revision due: {[t['title'] for t in roadmap['revision_queue']]}\n"
            f"Next recommended: {nxt['title'] if nxt else 'None'}"
        )
        try:
            coach_summary, _ = answer_fn(
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "You are TINA Coding Mentor. Write a warm, motivating 3-sentence study recommendation "
                            "strictly grounded in the student metrics provided. Never invent scores or topics."
                        ),
                    },
                    {"role": "user", "content": facts},
                ],
                model=model,
                verification_context=facts,
            )
        except Exception:
            coach_summary = ""

    if not coach_summary:
        if roadmap["weak_concepts"]:
            coach_summary = (
                f"Focus first on {roadmap['weak_concepts'][0]['title']} with a simpler walkthrough, "
                f"then continue to {nxt['title']} once your confidence improves."
            )
        else:
            coach_summary = (
                f"Your {lang.upper()} roadmap is ready ({roadmap['overall_progress_pct']}% complete). "
                f"Start with {nxt['title']} and take a short assessment to lock in mastery!"
            )

    conn = get_db()
    saved = []
    for r in recs:
        cur = conn.execute(
            """
            INSERT INTO coding_recommendations (
                user_id, language, kind, topic_id, title, rationale,
                recommended_difficulty, action_target, source, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (uid, lang, r["kind"], r["topic_id"], r["title"], r["rationale"],
             r["recommended_difficulty"], r["action_target"], r["source"], now),
        )
        saved.append({"id": cur.lastrowid, "language": lang, "created_at": now, **r})
    conn.commit()

    return {
        "language": lang,
        "coach_summary": coach_summary,
        "ai_used": bool(ai_client is not None and answer_fn is not None),
        "recommendations": saved,
        "readiness": roadmap["readiness"],
    }


def build_weekly_study_plan(user_id: int, language: str = "python", minutes_per_day: int = 45) -> Dict[str, Any]:
    """Generate a realistic 7-day plan grounded strictly in weak, due-revision, and upcoming topics."""
    mins = max(15, min(int(minutes_per_day or 45), 180))
    roadmap = build_personalized_roadmap(user_id, language)
    priority_queue = (
        roadmap["revision_queue"]
        + roadmap["weak_concepts"]
        + [t for t in roadmap["topics"] if t["effective_status"] == "developing"]
        + roadmap["upcoming_topics"]
    )
    if not priority_queue:
        priority_queue = roadmap["topics"]

    days = ["Day 1 (Mon)", "Day 2 (Tue)", "Day 3 (Wed)", "Day 4 (Thu)", "Day 5 (Fri)", "Day 6 (Sat)", "Day 7 (Sun)"]
    schedule = []
    for i, day in enumerate(days):
        topic = priority_queue[i % len(priority_queue)]
        if i == 6:
            focus = "Weekly review & mini-project milestone"
            activity = f"Revise {topic['title']} and reflect on mistakes solved this week."
        elif topic["due_revision"]:
            focus = f"Revision: {topic['title']}"
            activity = f"Quick spaced-repetition check-in + 1 practice problem ({mins} min)."
        elif topic["effective_status"] == "weak":
            focus = f"Concept rebuild: {topic['title']}"
            activity = f"Read simpler explanation, ask TINA Coding Mentor for examples, retry 1 easy exercise ({mins} min)."
        else:
            focus = f"Learn & Practice: {topic['title']}"
            activity = f"Study concept notes, solve linked problem, then take the short assessment ({mins} min)."
        schedule.append({
            "day": day,
            "topic_id": topic["id"],
            "topic_title": topic["title"],
            "focus": focus,
            "minutes": mins,
            "activity": activity,
        })

    return {
        "language": roadmap["language"],
        "minutes_per_day": mins,
        "total_minutes_week": mins * 7,
        "schedule": schedule,
        "grounded_on": {
            "weak_count": len(roadmap["weak_concepts"]),
            "revision_due_count": len(roadmap["revision_queue"]),
            "mastered_count": roadmap["mastered_count"],
        },
    }
