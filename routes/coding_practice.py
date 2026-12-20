"""Flask blueprint for the TINA AI Coding Practice Agent (`/coding-practice` and `/api/coding/*`)."""

import threading
import time
from collections import defaultdict, deque
from typing import Deque, Dict

from flask import Blueprint, current_app, g, jsonify, render_template, request

from services.coding import (
    adaptive_engine,
    arena_service,
    code_reviewer,
    curriculum,
    dsa_catalog,
    execution_service,
    mentor_service,
    progress_service,
    roadmap_catalog,
)
from services.jarvis import memory_service

coding_practice_bp = Blueprint("coding_practice", __name__)

_RATE_LOCK = threading.Lock()
_EXEC_HITS: Dict[int, Deque[float]] = defaultdict(deque)
_MENTOR_HITS: Dict[int, Deque[float]] = defaultdict(deque)
EXEC_LIMIT_PER_MIN = 25
MENTOR_LIMIT_PER_MIN = 25


def _uid() -> int:
    return int(g.get("user_id") or 1)


def _error(message: str, status: int = 400, **extra):
    return jsonify({"success": False, "error": message, **extra}), status


def _allow_rate(buckets: Dict[int, Deque[float]], uid: int, limit: int, window: float = 60.0) -> bool:
    now = time.monotonic()
    with _RATE_LOCK:
        dq = buckets[uid]
        while dq and now - dq[0] > window:
            dq.popleft()
        if len(dq) >= limit:
            return False
        dq.append(now)
        return True


def reset_coding_rate_limits() -> None:
    with _RATE_LOCK:
        _EXEC_HITS.clear()
        _MENTOR_HITS.clear()


@coding_practice_bp.get("/coding-practice")
def coding_practice_page():
    return render_template(
        "pages/coding_practice.html",
        active_nav="coding_practice",
        page_title="Coding practice",
        page_subtitle="Learn, practice, debug, and master programming with TINA Coding Mentor.",
    )


@coding_practice_bp.get("/api/coding/meta")
def coding_meta():
    uid = _uid()
    prog = progress_service.get_progress_dashboard(uid)
    return jsonify({
        "success": True,
        "mentor_name": "TINA Coding Mentor",
        "languages": curriculum.list_languages(),
        "modes": curriculum.MODES,
        "runners": execution_service.get_runner_capabilities(),
        "daily_challenge": curriculum.get_daily_challenge(),
        "adaptive_difficulty": prog["adaptive_difficulty"],
    })


@coding_practice_bp.get("/api/coding/problems")
def list_problems():
    uid = _uid()
    problems = curriculum.filter_problems(
        language=request.args.get("language"),
        mode=request.args.get("mode"),
        level=request.args.get("level"),
        topic=request.args.get("topic"),
    )
    prog = progress_service.get_progress_dashboard(uid)
    solved = set(prog["solved_problem_ids"])
    for p in problems:
        p["solved"] = p["id"] in solved
    return jsonify({"success": True, "problems": problems})


@coding_practice_bp.get("/api/coding/problems/<problem_id>")
def get_problem(problem_id: str):
    uid = _uid()
    problem = curriculum.get_problem(problem_id, include_hidden=False)
    if problem is None:
        return _error("Problem not found.", 404)

    # Also return authoritative inputs (without exposing hidden expected outputs!)
    full = curriculum.PROBLEMS_BY_ID[problem_id]
    runner_cases = [
        {"id": tc["id"], "input": tc.get("input", ""), "hidden": bool(tc.get("hidden"))}
        for tc in full.get("test_cases", [])
    ]
    milestones = progress_service.get_project_milestones(uid, problem_id) if problem["mode"] == "project" else None
    return jsonify({
        "success": True,
        "problem": problem,
        "runner_cases": runner_cases,
        "milestones": milestones,
    })


@coding_practice_bp.post("/api/coding/execute")
def execute_code():
    uid = _uid()
    if not _allow_rate(_EXEC_HITS, uid, EXEC_LIMIT_PER_MIN):
        return _error("Too many code execution requests. Wait a moment and try again.", 429)

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return _error("Send a valid JSON request.")
    language = str(data.get("language", "python")).strip().lower()
    code = data.get("code", "")
    stdin_input = str(data.get("stdin", "") or "")
    try:
        result = execution_service.execute_remote(language, code, stdin_input=stdin_input)
        return jsonify({"success": True, **result})
    except ValueError as exc:
        return _error(str(exc), 400)
    except Exception:
        current_app.logger.exception("Remote coding sandbox error")
        return _error("The remote execution sandbox is temporarily unavailable.", 502)


@coding_practice_bp.post("/api/coding/submissions")
def submit_solution():
    uid = _uid()
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return _error("Send a valid JSON request.")

    problem_id = str(data.get("problem_id", "")).strip()
    full_problem = curriculum.PROBLEMS_BY_ID.get(problem_id)
    if not full_problem:
        return _error("Select a valid problem before submitting.", 404)

    code = data.get("code", "")
    if not isinstance(code, str) or not code.strip():
        return _error("Write some code before submitting.")
    if len(code) > execution_service.MAX_CODE_CHARS:
        return _error(f"Code exceeds the {execution_service.MAX_CODE_CHARS} character limit.", 413)

    stdin_input = str(data.get("stdin", "") or "")
    stdout = str(data.get("stdout", "") or "")
    stderr = str(data.get("stderr", "") or "")
    runtime_ms = 0
    try:
        runtime_ms = max(0, min(int(data.get("runtime_ms", 0)), 60000))
    except (TypeError, ValueError):
        runtime_ms = 0
    execution_source = str(data.get("execution_source", "browser")).strip()[:40]
    test_results_in = data.get("test_results") if isinstance(data.get("test_results"), list) else []

    # For remote languages with a configured sandbox, run authoritative server-side checks!
    lang_info = curriculum.LANGUAGES.get(full_problem["language"], {})
    expected_cases = full_problem.get("test_cases", [])
    if lang_info.get("runner_type") == "remote_sandbox" and execution_service.get_runner_capabilities()["remote_sandbox"]["available"] and expected_cases:
        computed = []
        total_ms = 0
        for tc in expected_cases:
            try:
                run_res = execution_service.execute_remote(full_problem["language"], code, tc.get("input", ""))
                computed.append({
                    "id": tc["id"],
                    "stdout": run_res.get("stdout", ""),
                    "stderr": run_res.get("stderr", ""),
                })
                total_ms += int(run_res.get("runtime_ms") or 0)
            except Exception as exc:
                computed.append({"id": tc["id"], "stdout": "", "stderr": str(exc)})
        test_results_in = computed
        runtime_ms = total_ms
        execution_source = "remote_sandbox"

    evaluation = execution_service.evaluate_test_results(expected_cases, test_results_in)
    submission = progress_service.record_submission(
        uid,
        problem_id=problem_id,
        language=full_problem["language"],
        mode=full_problem["mode"],
        topic=full_problem["topic"],
        difficulty=full_problem["level"],
        code=code,
        stdin_input=stdin_input,
        stdout=stdout,
        stderr=stderr,
        passed_count=evaluation["passed_count"],
        total_count=evaluation["total_count"],
        status=evaluation["status"],
        runtime_ms=runtime_ms,
        execution_source=execution_source,
    )
    updated_mastery = adaptive_engine.update_mastery_from_submission(
        uid,
        full_problem["language"],
        problem_id,
        evaluation["status"],
        stderr=stderr,
    )
    prog = progress_service.get_progress_dashboard(uid)
    return jsonify({
        "success": True,
        "submission": {
            "id": submission["id"],
            "status": submission["status"],
            "passed_count": submission["passed_count"],
            "total_count": submission["total_count"],
            "runtime_ms": submission["runtime_ms"],
        },
        "evaluation": evaluation,
        "mastery_updates": updated_mastery,
        "progress": prog,
    }), 201


@coding_practice_bp.post("/api/coding/mentor")
def coding_mentor():
    uid = _uid()
    if not _allow_rate(_MENTOR_HITS, uid, MENTOR_LIMIT_PER_MIN):
        return _error("Too many mentor requests. Please pause briefly and try again.", 429)

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return _error("Send a valid JSON request.")

    action = str(data.get("action", "chat")).strip().lower()
    language = str(data.get("language", "python")).strip().lower()
    if language not in curriculum.LANGUAGES:
        language = "python"
    problem_id = str(data.get("problem_id", "")).strip()
    code = str(data.get("code", "") or "")[:execution_service.MAX_CODE_CHARS]
    question = str(data.get("question", "") or "")[:1000]
    stderr = str(data.get("stderr", "") or "")[:1200]
    stdout = str(data.get("stdout", "") or "")[:1200]
    try:
        hint_level = max(1, min(int(data.get("hint_level", 1)), 5))
    except (TypeError, ValueError):
        hint_level = 1
    try:
        passed_count = max(0, int(data.get("passed_count", 0)))
        total_count = max(0, int(data.get("total_count", 0)))
    except (TypeError, ValueError):
        passed_count, total_count = 0, 0

    prog = progress_service.get_progress_dashboard(uid)
    profile_ctx_fn = current_app.extensions.get("tina_profile_context")
    profile_ctx = profile_ctx_fn(uid) if callable(profile_ctx_fn) else ""
    mem_ctx = memory_service.format_memory_context(uid)

    try:
        res = mentor_service.ask_mentor(
            action=action,
            language=language,
            code=code,
            question=question,
            problem_id=problem_id,
            hint_level=hint_level,
            stderr=stderr,
            stdout=stdout,
            passed_count=passed_count,
            total_count=total_count,
            adaptive_difficulty=prog["adaptive_difficulty"],
            ai_client=current_app.extensions.get("tina_ai_client"),
            model=current_app.config.get("GROQ_MODEL"),
            answer_fn=current_app.extensions.get("tina_generate_verified_answer"),
            profile_context=profile_ctx,
            memory_context=mem_ctx,
        )
    except Exception:
        current_app.logger.exception("TINA Coding Mentor error")
        return _error("TINA Coding Mentor could not respond right now. Please try again.", 502)

    if problem_id:
        progress_service.save_mentor_message(uid, problem_id, language, action, "user", question or action)
        progress_service.save_mentor_message(uid, problem_id, language, action, "assistant", res["reply"])

    return jsonify({"success": True, **res})


@coding_practice_bp.post("/api/coding/projects/<project_id>/milestones")
def update_milestone(project_id: str):
    problem = curriculum.PROBLEMS_BY_ID.get(project_id)
    if not problem or problem["mode"] != "project":
        return _error("Project not found.", 404)
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return _error("Send a valid JSON request.")
    try:
        idx = int(data.get("milestone_index"))
    except (TypeError, ValueError):
        return _error("Provide a valid 'milestone_index'.")
    max_len = len(problem.get("milestones", []))
    if idx < 0 or idx >= max_len:
        return _error("Milestone index out of range.", 400)
    completed = bool(data.get("completed", True))
    state = progress_service.set_project_milestone(_uid(), project_id, idx, completed)
    prog = progress_service.get_progress_dashboard(_uid())
    return jsonify({"success": True, "milestones": state, "progress": prog})


@coding_practice_bp.get("/api/coding/progress")
def get_progress():
    return jsonify({"success": True, "progress": progress_service.get_progress_dashboard(_uid())})


@coding_practice_bp.get("/api/coding/submissions")
def get_submissions():
    language = request.args.get("language")
    return jsonify({"success": True, "submissions": progress_service.list_submissions(_uid(), language=language)})


# ---- Personalized Roadmap & Adaptive Learning Engine ----

@coding_practice_bp.get("/api/coding/roadmap")
def get_roadmap():
    language = request.args.get("language", "python").strip().lower()
    try:
        roadmap = adaptive_engine.build_personalized_roadmap(_uid(), language)
        return jsonify({"success": True, "roadmap": roadmap})
    except ValueError as exc:
        return _error(str(exc), 400)


@coding_practice_bp.get("/api/coding/readiness")
def get_readiness():
    language = request.args.get("language", "python").strip().lower()
    try:
        roadmap = adaptive_engine.build_personalized_roadmap(_uid(), language)
        return jsonify({"success": True, "language": roadmap["language"], "readiness": roadmap["readiness"]})
    except ValueError as exc:
        return _error(str(exc), 400)


@coding_practice_bp.get("/api/coding/assessments/<language>/<topic_id>")
def get_topic_assessment(language: str, topic_id: str):
    node = roadmap_catalog.get_topic_node(language, topic_id)
    if node is None:
        return _error("Topic not found for this language.", 404)
    questions = roadmap_catalog.get_assessment_questions(topic_id, include_answers=False)
    if not questions:
        return _error("No short assessment is configured for this topic yet.", 404)
    return jsonify({
        "success": True,
        "language": language.lower(),
        "topic_id": topic_id,
        "topic_title": node["title"],
        "questions": questions,
    })


@coding_practice_bp.post("/api/coding/assessments/<language>/<topic_id>/submit")
def submit_topic_assessment(language: str, topic_id: str):
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not isinstance(data.get("answers"), dict):
        return _error("Send a JSON object with an 'answers' map.")
    try:
        result = adaptive_engine.submit_assessment(_uid(), language, topic_id, data["answers"])
        roadmap = adaptive_engine.build_personalized_roadmap(_uid(), language)
        return jsonify({"success": True, "assessment": result, "roadmap": roadmap}), 201
    except LookupError as exc:
        return _error(str(exc), 404)
    except ValueError as exc:
        return _error(str(exc), 400)


@coding_practice_bp.get("/api/coding/recommendations")
def get_recommendations():
    language = request.args.get("language")
    return jsonify({"success": True, "recommendations": adaptive_engine.list_recommendations(_uid(), language=language)})


@coding_practice_bp.post("/api/coding/recommendations")
def create_recommendations():
    uid = _uid()
    if not _allow_rate(_MENTOR_HITS, uid, MENTOR_LIMIT_PER_MIN):
        return _error("Too many recommendation requests. Wait a moment and try again.", 429)
    data = request.get_json(silent=True) or {}
    language = str(data.get("language", "python")).strip().lower()
    try:
        result = adaptive_engine.generate_recommendations(
            uid,
            language,
            ai_client=current_app.extensions.get("tina_ai_client"),
            model=current_app.config.get("GROQ_MODEL"),
            answer_fn=current_app.extensions.get("tina_generate_verified_answer"),
        )
        return jsonify({"success": True, **result}), 201
    except ValueError as exc:
        return _error(str(exc), 400)


@coding_practice_bp.post("/api/coding/study-plan")
def create_study_plan():
    data = request.get_json(silent=True) or {}
    language = str(data.get("language", "python")).strip().lower()
    try:
        mins = int(data.get("minutes_per_day", 45))
    except (TypeError, ValueError):
        mins = 45
    try:
        plan = adaptive_engine.build_weekly_study_plan(_uid(), language, minutes_per_day=mins)
        return jsonify({"success": True, "plan": plan})
    except ValueError as exc:
        return _error(str(exc), 400)


# ---- DSA Learning Centre, AI Code Reviewer & Competitive Arena ----

@coding_practice_bp.get("/api/coding/dsa/topics")
def list_dsa():
    difficulty = request.args.get("difficulty")
    return jsonify({"success": True, "topics": dsa_catalog.list_dsa_topics(difficulty=difficulty)})


@coding_practice_bp.get("/api/coding/dsa/topics/<topic_id>")
def get_dsa_detail(topic_id: str):
    topic = dsa_catalog.get_dsa_topic(topic_id)
    if topic is None:
        return _error("DSA topic not found.", 404)
    topic["problems"] = [
        curriculum.get_problem(pid) for pid in topic.get("problem_ids", []) if curriculum.get_problem(pid)
    ]
    return jsonify({"success": True, "topic": topic})


@coding_practice_bp.post("/api/coding/review")
def review_student_code():
    uid = _uid()
    if not _allow_rate(_MENTOR_HITS, uid, MENTOR_LIMIT_PER_MIN):
        return _error("Too many review requests. Wait a moment and try again.", 429)
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return _error("Send a valid JSON request.")
    code = str(data.get("code", "") or "")
    language = str(data.get("language", "python")).strip().lower()
    if language not in curriculum.LANGUAGES:
        language = "python"
    measured_ms = data.get("runtime_ms")
    try:
        measured_ms = int(measured_ms) if measured_ms is not None and not isinstance(measured_ms, bool) else None
    except (TypeError, ValueError):
        measured_ms = None
    try:
        review = code_reviewer.review_code(
            language=language,
            code=code[:execution_service.MAX_CODE_CHARS],
            stderr=str(data.get("stderr", "") or "")[:1200],
            passed_count=int(data.get("passed_count", 0) or 0),
            total_count=int(data.get("total_count", 0) or 0),
            measured_runtime_ms=measured_ms,
            ai_client=current_app.extensions.get("tina_ai_client"),
            model=current_app.config.get("GROQ_MODEL"),
            answer_fn=current_app.extensions.get("tina_generate_verified_answer"),
        )
        return jsonify({"success": True, "review": review})
    except ValueError as exc:
        return _error(str(exc), 400)


@coding_practice_bp.get("/api/coding/contests/templates")
def get_contest_templates():
    return jsonify({"success": True, "templates": arena_service.list_contest_templates()})


@coding_practice_bp.get("/api/coding/contests")
def list_contests():
    return jsonify({"success": True, "contests": arena_service.list_user_contests(_uid())})


@coding_practice_bp.post("/api/coding/contests/start")
def start_practice_contest():
    data = request.get_json(silent=True) or {}
    template_id = str(data.get("template_id", "")).strip()
    try:
        contest = arena_service.start_contest(_uid(), template_id)
        return jsonify({"success": True, "contest": contest}), 201
    except LookupError as exc:
        return _error(str(exc), 404)


@coding_practice_bp.get("/api/coding/contests/<int:contest_id>")
def get_contest_detail(contest_id: int):
    contest = arena_service.get_contest(_uid(), contest_id)
    if contest is None:
        return _error("Contest not found.", 404)
    return jsonify({"success": True, "contest": contest})


@coding_practice_bp.post("/api/coding/contests/<int:contest_id>/submit")
def submit_to_contest(contest_id: int):
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return _error("Send a valid JSON request.")
    problem_id = str(data.get("problem_id", "")).strip()
    test_results = data.get("test_results") if isinstance(data.get("test_results"), list) else []
    try:
        res = arena_service.submit_contest_problem(_uid(), contest_id, problem_id, test_results)
        return jsonify({"success": True, **res}), 201
    except LookupError as exc:
        return _error(str(exc), 404)
    except ValueError as exc:
        return _error(str(exc), 400)


@coding_practice_bp.post("/api/coding/contests/<int:contest_id>/finish")
def finish_practice_contest(contest_id: int):
    contest = arena_service.finish_contest(_uid(), contest_id)
    if contest is None:
        return _error("Contest not found.", 404)
    return jsonify({"success": True, "contest": contest})


@coding_practice_bp.get("/api/coding/interview/readiness")
def interview_readiness():
    language = request.args.get("language", "python").strip().lower()
    try:
        data = arena_service.get_interview_readiness(_uid(), language=language)
        return jsonify({"success": True, **data})
    except ValueError as exc:
        return _error(str(exc), 400)
