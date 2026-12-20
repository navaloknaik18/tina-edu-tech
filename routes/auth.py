import json
import secrets
from datetime import datetime, timezone

from authlib.integrations.flask_client import OAuth
from flask import Blueprint, current_app, g, jsonify, redirect, request, session, url_for

from db.connection import get_db

auth_bp = Blueprint("auth", __name__)
oauth = OAuth()


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def init_oauth(app):
    """Initialize Authlib Google OAuth client if credentials are configured."""
    oauth.init_app(app)
    client_id = app.config.get("GOOGLE_CLIENT_ID", "")
    client_secret = app.config.get("GOOGLE_CLIENT_SECRET", "")
    if client_id and client_secret:
        oauth.register(
            name="google",
            client_id=client_id,
            client_secret=client_secret,
            server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
            client_kwargs={"scope": "openid email profile"},
        )


def google_oauth_configured():
    return bool(
        current_app.config.get("GOOGLE_CLIENT_ID")
        and current_app.config.get("GOOGLE_CLIENT_SECRET")
    )


def get_or_create_csrf_token():
    token = session.get("csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["csrf_token"] = token
    return token


def log_audit(user_id, action, details=""):
    try:
        conn = get_db()
        conn.execute(
            "INSERT INTO audit_logs (user_id, action, details, created_at) VALUES (?, ?, ?, ?)",
            (user_id, action, str(details)[:500], utc_now()),
        )
        conn.commit()
    except Exception:
        current_app.logger.exception("Failed to write audit log")


def _get_user_settings(conn, user_id):
    row = conn.execute(
        """
        SELECT theme, education_level, branch, preferred_language, learning_goals,
               memory_enabled, voice_enabled, voice_id, voice_speed, voice_volume,
               auto_speak, wake_word_enabled
        FROM user_settings
        WHERE user_id = ?
        """,
        (user_id,),
    ).fetchone()
    if row:
        return dict(row)
    return {
        "theme": "dark",
        "education_level": "",
        "branch": "",
        "preferred_language": "English",
        "learning_goals": "",
        "memory_enabled": 0,
        "voice_enabled": 1,
        "voice_id": "auto",
        "voice_speed": 1.0,
        "voice_volume": 1.0,
        "auto_speak": 0,
        "wake_word_enabled": 0,
    }


@auth_bp.get("/api/auth/me")
def auth_me():
    uid = int(g.get("user_id") or 1)
    is_authenticated = bool(session.get("user_id"))
    conn = get_db()
    user_row = conn.execute(
        "SELECT id, email, name, avatar_url, created_at FROM users WHERE id = ?",
        (uid,),
    ).fetchone()

    user_data = (
        dict(user_row)
        if user_row
        else {
            "id": 1,
            "email": "local@tina.edu",
            "name": "Student",
            "avatar_url": "",
            "created_at": utc_now(),
        }
    )

    return jsonify({
        "success": True,
        "is_authenticated": is_authenticated,
        "google_configured": google_oauth_configured(),
        "csrf_token": get_or_create_csrf_token(),
        "user": user_data,
        "settings": _get_user_settings(conn, uid),
    })


@auth_bp.get("/auth/google/login")
def google_login():
    if not google_oauth_configured():
        return jsonify({
            "success": False,
            "error": "Google Sign-In is not configured. Set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET in .env.",
        }), 503

    redirect_uri = current_app.config.get("GOOGLE_REDIRECT_URI") or url_for(
        "auth.google_callback", _external=True
    )
    nonce = secrets.token_urlsafe(16)
    session["oauth_nonce"] = nonce
    return oauth.google.authorize_redirect(redirect_uri, nonce=nonce)


@auth_bp.get("/auth/google/callback")
def google_callback():
    if not google_oauth_configured():
        return redirect("/?auth_error=not_configured")

    try:
        token = oauth.google.authorize_access_token()
        nonce = session.pop("oauth_nonce", None)
        userinfo = token.get("userinfo")
        if not userinfo:
            userinfo = oauth.google.parse_id_token(token, nonce=nonce)

        google_id = str(userinfo.get("sub", "")).strip()
        email = str(userinfo.get("email", "")).strip().lower()
        name = str(userinfo.get("name", "")).strip() or email.split("@")[0] or "Student"
        picture = str(userinfo.get("picture", "")).strip()

        if not google_id or not email:
            return redirect("/?auth_error=missing_profile")

        conn = get_db()
        existing = conn.execute(
            "SELECT id FROM users WHERE google_id = ? OR email = ?",
            (google_id, email),
        ).fetchone()

        if existing:
            user_id = existing["id"]
            conn.execute(
                """
                UPDATE users
                SET google_id = ?, name = ?, avatar_url = ?
                WHERE id = ?
                """,
                (google_id, name[:120], picture[:500], user_id),
            )
        else:
            cursor = conn.execute(
                """
                INSERT INTO users (email, password_hash, name, avatar_url, google_id, created_at)
                VALUES (?, '', ?, ?, ?, ?)
                """,
                (email, name[:120], picture[:500], google_id, utc_now()),
            )
            user_id = cursor.lastrowid

        conn.commit()
        session.clear()
        session.permanent = True
        session["user_id"] = user_id
        session["csrf_token"] = secrets.token_urlsafe(32)
        log_audit(user_id, "google_login", f"email={email}")
        return redirect("/")
    except Exception:
        current_app.logger.exception("Google OAuth callback failed")
        return redirect("/?auth_error=oauth_failed")


@auth_bp.post("/api/auth/logout")
def auth_logout():
    uid = session.get("user_id")
    if uid:
        log_audit(uid, "logout")
    session.clear()
    new_csrf = get_or_create_csrf_token()
    return jsonify({"success": True, "csrf_token": new_csrf})


@auth_bp.put("/api/auth/settings")
def update_settings():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"success": False, "error": "Send a valid JSON request."}), 400

    uid = int(g.get("user_id") or 1)
    conn = get_db()

    name = str(data.get("name", "")).strip()[:80]
    theme = str(data.get("theme", "dark")).strip().lower()
    if theme not in ("light", "dark", "system"):
        theme = "dark"

    education_level = str(data.get("education_level", "")).strip()[:80]
    branch = str(data.get("branch", "")).strip()[:80]
    preferred_language = str(data.get("preferred_language", "English")).strip()[:40] or "English"
    learning_goals = str(data.get("learning_goals", "")).strip()[:500]
    memory_enabled = int(data.get("memory_enabled") is True)

    if name:
        conn.execute("UPDATE users SET name = ? WHERE id = ?", (name, uid))

    conn.execute(
        """
        INSERT INTO user_settings (
            user_id, theme, education_level, branch, preferred_language, learning_goals, memory_enabled, updated_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(user_id) DO UPDATE SET
            theme = excluded.theme,
            education_level = excluded.education_level,
            branch = excluded.branch,
            preferred_language = excluded.preferred_language,
            learning_goals = excluded.learning_goals,
            memory_enabled = excluded.memory_enabled,
            updated_at = excluded.updated_at
        """,
        (uid, theme, education_level, branch, preferred_language, learning_goals, memory_enabled, utc_now()),
    )
    conn.commit()
    log_audit(uid, "settings_updated")

    return jsonify({
        "success": True,
        "settings": _get_user_settings(conn, uid),
        "name": name or "Student",
    })


@auth_bp.get("/api/auth/export")
def export_user_data():
    uid = int(g.get("user_id") or 1)
    conn = get_db()

    user = conn.execute(
        "SELECT id, email, name, avatar_url, created_at FROM users WHERE id = ?",
        (uid,),
    ).fetchone()
    chats = conn.execute(
        "SELECT id, title, messages, created_at, updated_at FROM chats WHERE user_id = ? ORDER BY updated_at DESC",
        (uid,),
    ).fetchall()
    progress = conn.execute(
        "SELECT item_id, completed, updated_at FROM progress WHERE user_id = ?",
        (uid,),
    ).fetchall()
    notes = conn.execute(
        "SELECT id, title, subject, body, created_at, updated_at FROM notes WHERE user_id = ? ORDER BY updated_at DESC",
        (uid,),
    ).fetchall()
    progress_events = conn.execute(
        "SELECT item_id, completed, occurred_at FROM progress_events WHERE user_id = ? ORDER BY occurred_at",
        (uid,),
    ).fetchall()
    coding_work = conn.execute(
        "SELECT exercise_id, language, code, updated_at FROM coding_work WHERE user_id = ? ORDER BY updated_at DESC",
        (uid,),
    ).fetchall()
    lab_completions = conn.execute(
        "SELECT module, activity_id, completed_at FROM lab_completions WHERE user_id = ? ORDER BY completed_at DESC",
        (uid,),
    ).fetchall()
    hackathons = conn.execute(
        "SELECT id, title, source_url, deadline, eligibility, theme, problem_statement, draft, checklist, status, created_at, updated_at FROM hackathons WHERE user_id = ? ORDER BY updated_at DESC",
        (uid,),
    ).fetchall()
    video_search_usage = conn.execute(
        "SELECT occurred_at FROM video_search_usage WHERE user_id = ? ORDER BY occurred_at",
        (uid,),
    ).fetchall()
    memories = conn.execute(
        "SELECT id, category, key, value, source, approved, created_at, updated_at FROM user_memories WHERE user_id = ? ORDER BY updated_at DESC",
        (uid,),
    ).fetchall()
    jarvis_tasks = conn.execute(
        "SELECT id, title, goal, intent, assigned_agent, status, result_summary, error_message, created_at, updated_at FROM jarvis_tasks WHERE user_id = ? ORDER BY updated_at DESC",
        (uid,),
    ).fetchall()
    jarvis_approvals = conn.execute(
        "SELECT id, task_id, step_id, agent_id, action_type, risk_level, summary, status, decision_note, created_at, resolved_at FROM jarvis_approvals WHERE user_id = ? ORDER BY created_at DESC",
        (uid,),
    ).fetchall()
    notifications = conn.execute(
        "SELECT id, level, title, message, is_read, link, created_at FROM user_notifications WHERE user_id = ? ORDER BY created_at DESC",
        (uid,),
    ).fetchall()
    companion_devices = conn.execute(
        "SELECT id, device_name, platform, status, allowed_roots_json, paired_at, last_seen_at, created_at FROM companion_devices WHERE user_id = ? ORDER BY created_at DESC",
        (uid,),
    ).fetchall()
    companion_actions = conn.execute(
        "SELECT id, device_id, action_type, risk_level, status, approval_id, error, created_at, updated_at FROM companion_actions WHERE user_id = ? ORDER BY created_at DESC",
        (uid,),
    ).fetchall()
    web_monitors = conn.execute(
        "SELECT id, url, label, last_title, last_checked_at, changed, created_at FROM web_monitors WHERE user_id = ? ORDER BY created_at DESC",
        (uid,),
    ).fetchall()
    user_tasks = conn.execute(
        "SELECT id, title, notes, priority, due_date, completed, created_at, updated_at FROM user_tasks WHERE user_id = ? ORDER BY updated_at DESC",
        (uid,),
    ).fetchall()
    user_reminders = conn.execute(
        "SELECT id, title, remind_at, status, created_at FROM user_reminders WHERE user_id = ? ORDER BY remind_at ASC",
        (uid,),
    ).fetchall()
    email_drafts = conn.execute(
        "SELECT id, recipient, subject, body, status, created_at, updated_at FROM email_drafts WHERE user_id = ? ORDER BY updated_at DESC",
        (uid,),
    ).fetchall()
    coding_submissions = conn.execute(
        "SELECT id, problem_id, language, mode, topic, difficulty, code, passed_count, total_count, status, runtime_ms, execution_source, created_at FROM coding_submissions WHERE user_id = ? ORDER BY created_at DESC",
        (uid,),
    ).fetchall()
    coding_project_milestones = conn.execute(
        "SELECT project_id, milestone_index, completed, updated_at FROM coding_project_milestones WHERE user_id = ?",
        (uid,),
    ).fetchall()
    coding_concept_mastery = conn.execute(
        "SELECT language, topic_id, mastery_score, confidence, status, attempts, passes, fails, avg_test_accuracy, error_repeat_count, review_interval_days, next_review_at, last_practiced_at, updated_at FROM coding_concept_mastery WHERE user_id = ? ORDER BY language, topic_id",
        (uid,),
    ).fetchall()
    coding_assessments = conn.execute(
        "SELECT id, language, topic_id, score_pct, passed, correct_count, total_count, created_at FROM coding_assessments WHERE user_id = ? ORDER BY created_at DESC",
        (uid,),
    ).fetchall()
    coding_recommendations = conn.execute(
        "SELECT id, language, kind, topic_id, title, rationale, recommended_difficulty, action_target, source, created_at FROM coding_recommendations WHERE user_id = ? ORDER BY created_at DESC",
        (uid,),
    ).fetchall()
    coding_contests = conn.execute(
        "SELECT id, template_id, title, difficulty, language, problem_ids_json, duration_minutes, status, score, max_score, started_at, ends_at, completed_at, created_at FROM coding_contests WHERE user_id = ? ORDER BY created_at DESC",
        (uid,),
    ).fetchall()
    settings = _get_user_settings(conn, uid)

    parsed_chats = []
    for row in chats:
        try:
            msgs = json.loads(row["messages"])
        except (TypeError, json.JSONDecodeError):
            msgs = []
        parsed_chats.append({
            "id": row["id"],
            "title": row["title"],
            "messages": msgs,
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        })

    payload = {
        "exported_at": utc_now(),
        "user": dict(user) if user else None,
        "settings": settings,
        "chats": parsed_chats,
        "notes": [dict(row) for row in notes],
        "progress": [dict(r) for r in progress],
        "progress_events": [dict(row) for row in progress_events],
        "coding_work": [dict(row) for row in coding_work],
        "lab_completions": [dict(row) for row in lab_completions],
        "hackathons": [dict(row) for row in hackathons],
        "video_search_usage": [dict(row) for row in video_search_usage],
        "memories": [dict(row) for row in memories],
        "jarvis_tasks": [dict(row) for row in jarvis_tasks],
        "jarvis_approvals": [dict(row) for row in jarvis_approvals],
        "notifications": [dict(row) for row in notifications],
        "companion_devices": [dict(row) for row in companion_devices],
        "companion_actions": [dict(row) for row in companion_actions],
        "web_monitors": [dict(row) for row in web_monitors],
        "user_tasks": [dict(row) for row in user_tasks],
        "user_reminders": [dict(row) for row in user_reminders],
        "email_drafts": [dict(row) for row in email_drafts],
        "coding_submissions": [dict(row) for row in coding_submissions],
        "coding_project_milestones": [dict(row) for row in coding_project_milestones],
        "coding_concept_mastery": [dict(row) for row in coding_concept_mastery],
        "coding_assessments": [dict(row) for row in coding_assessments],
        "coding_recommendations": [dict(row) for row in coding_recommendations],
        "coding_contests": [dict(row) for row in coding_contests],
    }

    log_audit(uid, "data_exported")
    response = current_app.response_class(
        response=json.dumps(payload, indent=2),
        status=200,
        mimetype="application/json",
    )
    response.headers["Content-Disposition"] = 'attachment; filename="tina-user-data.json"'
    return response


@auth_bp.delete("/api/auth/account")
def delete_account():
    uid = int(g.get("user_id") or 1)
    conn = get_db()

    conn.execute("DELETE FROM progress WHERE user_id = ?", (uid,))
    conn.execute("DELETE FROM progress_events WHERE user_id = ?", (uid,))
    conn.execute("DELETE FROM coding_work WHERE user_id = ?", (uid,))
    conn.execute("DELETE FROM lab_completions WHERE user_id = ?", (uid,))
    conn.execute("DELETE FROM hackathons WHERE user_id = ?", (uid,))
    conn.execute("DELETE FROM image_generation_usage WHERE user_id = ?", (uid,))
    conn.execute("DELETE FROM chat_generated_images WHERE user_id = ?", (uid,))
    conn.execute("DELETE FROM video_search_usage WHERE user_id = ?", (uid,))
    conn.execute("DELETE FROM jarvis_approvals WHERE user_id = ?", (uid,))
    conn.execute("DELETE FROM jarvis_task_steps WHERE user_id = ?", (uid,))
    conn.execute("DELETE FROM jarvis_tasks WHERE user_id = ?", (uid,))
    conn.execute("DELETE FROM user_memories WHERE user_id = ?", (uid,))
    conn.execute("DELETE FROM user_notifications WHERE user_id = ?", (uid,))
    conn.execute("DELETE FROM companion_actions WHERE user_id = ?", (uid,))
    conn.execute("DELETE FROM companion_nonces WHERE device_id IN (SELECT id FROM companion_devices WHERE user_id = ?)", (uid,))
    conn.execute("DELETE FROM companion_devices WHERE user_id = ?", (uid,))
    conn.execute("DELETE FROM web_monitors WHERE user_id = ?", (uid,))
    conn.execute("DELETE FROM user_tasks WHERE user_id = ?", (uid,))
    conn.execute("DELETE FROM user_reminders WHERE user_id = ?", (uid,))
    conn.execute("DELETE FROM email_drafts WHERE user_id = ?", (uid,))
    conn.execute("DELETE FROM coding_submissions WHERE user_id = ?", (uid,))
    conn.execute("DELETE FROM coding_project_milestones WHERE user_id = ?", (uid,))
    conn.execute("DELETE FROM coding_mentor_sessions WHERE user_id = ?", (uid,))
    conn.execute("DELETE FROM coding_concept_mastery WHERE user_id = ?", (uid,))
    conn.execute("DELETE FROM coding_assessments WHERE user_id = ?", (uid,))
    conn.execute("DELETE FROM coding_recommendations WHERE user_id = ?", (uid,))
    conn.execute("DELETE FROM coding_contest_submissions WHERE user_id = ?", (uid,))
    conn.execute("DELETE FROM coding_contests WHERE user_id = ?", (uid,))
    conn.execute("DELETE FROM chats WHERE user_id = ?", (uid,))
    conn.execute("DELETE FROM notes WHERE user_id = ?", (uid,))
    conn.execute("DELETE FROM user_settings WHERE user_id = ?", (uid,))

    if uid > 1 and session.get("user_id") == uid:
        conn.execute("DELETE FROM users WHERE id = ?", (uid,))
        conn.commit()
        log_audit(None, "account_deleted", f"deleted_user_id={uid}")
        session.clear()
    else:
        conn.commit()
        log_audit(uid, "local_data_cleared")

    return jsonify({
        "success": True,
        "csrf_token": get_or_create_csrf_token(),
    })
