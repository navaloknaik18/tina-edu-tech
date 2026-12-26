import sqlite3
from datetime import datetime, timezone


def _utc_now():
    return datetime.now(timezone.utc).isoformat()


def _table_columns(connection, table_name):
    rows = connection.execute(f"PRAGMA table_info({table_name})").fetchall()
    return {row[1] for row in rows}


def init_db(db_path):
    """
    Safely initialize and migrate the SQLite database without deleting
    or overwriting existing user data.
    """
    connection = sqlite3.connect(db_path, timeout=15)

    try:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.executescript("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL DEFAULT '',
                name TEXT NOT NULL DEFAULT 'Student',
                avatar_url TEXT NOT NULL DEFAULT '',
                google_id TEXT DEFAULT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS chats (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL DEFAULT 1,
                title TEXT NOT NULL DEFAULT 'New chat',
                messages TEXT NOT NULL DEFAULT '[]',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS progress (
                user_id INTEGER NOT NULL DEFAULT 1,
                item_id TEXT NOT NULL,
                completed INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (user_id, item_id)
            );

            CREATE TABLE IF NOT EXISTS user_settings (
                user_id INTEGER PRIMARY KEY,
                theme TEXT NOT NULL DEFAULT 'dark',
                education_level TEXT NOT NULL DEFAULT '',
                branch TEXT NOT NULL DEFAULT '',
                preferred_language TEXT NOT NULL DEFAULT 'English',
                learning_goals TEXT NOT NULL DEFAULT '',
                memory_enabled INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS audit_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                action TEXT NOT NULL,
                details TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS notes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL DEFAULT 1,
                title TEXT NOT NULL,
                subject TEXT NOT NULL DEFAULT '',
                body TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS progress_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                item_id TEXT NOT NULL,
                completed INTEGER NOT NULL,
                occurred_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS coding_work (
                user_id INTEGER NOT NULL,
                exercise_id TEXT NOT NULL,
                language TEXT NOT NULL,
                code TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL,
                PRIMARY KEY (user_id, exercise_id)
            );

            CREATE TABLE IF NOT EXISTS lab_completions (
                user_id INTEGER NOT NULL,
                module TEXT NOT NULL,
                activity_id TEXT NOT NULL,
                completed_at TEXT NOT NULL,
                PRIMARY KEY (user_id, module, activity_id)
            );

            CREATE TABLE IF NOT EXISTS image_generation_usage (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                occurred_at TEXT NOT NULL,
                succeeded INTEGER NOT NULL DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS chat_generated_images (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                prompt TEXT NOT NULL,
                mime_type TEXT NOT NULL,
                image_data BLOB NOT NULL,
                provider TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS video_search_usage (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                occurred_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS hackathons (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                source_url TEXT NOT NULL,
                deadline TEXT NOT NULL DEFAULT '',
                eligibility TEXT NOT NULL DEFAULT '',
                theme TEXT NOT NULL DEFAULT '',
                problem_statement TEXT NOT NULL DEFAULT '',
                draft TEXT NOT NULL DEFAULT '',
                checklist TEXT NOT NULL DEFAULT '[]',
                status TEXT NOT NULL DEFAULT 'saved',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS user_memories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                category TEXT NOT NULL DEFAULT 'preference',
                key TEXT NOT NULL,
                value TEXT NOT NULL,
                source TEXT NOT NULL DEFAULT 'user',
                approved INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE(user_id, category, key)
            );

            CREATE TABLE IF NOT EXISTS jarvis_tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                goal TEXT NOT NULL,
                intent TEXT NOT NULL DEFAULT 'general',
                assigned_agent TEXT NOT NULL DEFAULT 'main_jarvis',
                status TEXT NOT NULL DEFAULT 'planned',
                result_summary TEXT NOT NULL DEFAULT '',
                error_message TEXT NOT NULL DEFAULT '',
                context_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS jarvis_task_steps (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                step_order INTEGER NOT NULL,
                title TEXT NOT NULL,
                agent_id TEXT NOT NULL DEFAULT 'main_jarvis',
                tool_name TEXT NOT NULL DEFAULT '',
                risk_level TEXT NOT NULL DEFAULT 'read',
                status TEXT NOT NULL DEFAULT 'pending',
                output TEXT NOT NULL DEFAULT '',
                error TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (task_id) REFERENCES jarvis_tasks(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS jarvis_approvals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                task_id INTEGER,
                step_id INTEGER,
                agent_id TEXT NOT NULL DEFAULT 'main_jarvis',
                action_type TEXT NOT NULL,
                risk_level TEXT NOT NULL DEFAULT 'sensitive',
                summary TEXT NOT NULL,
                payload_json TEXT NOT NULL DEFAULT '{}',
                status TEXT NOT NULL DEFAULT 'pending',
                decision_note TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                resolved_at TEXT DEFAULT NULL
            );

            CREATE TABLE IF NOT EXISTS user_notifications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                level TEXT NOT NULL DEFAULT 'info',
                title TEXT NOT NULL,
                message TEXT NOT NULL,
                is_read INTEGER NOT NULL DEFAULT 0,
                link TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS companion_devices (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                device_name TEXT NOT NULL,
                platform TEXT NOT NULL DEFAULT 'windows-11',
                pairing_code_hash TEXT DEFAULT NULL,
                pairing_expires_at TEXT DEFAULT NULL,
                hmac_secret_enc TEXT DEFAULT NULL,
                status TEXT NOT NULL DEFAULT 'pairing',
                allowed_roots_json TEXT NOT NULL DEFAULT '[]',
                last_snapshot_json TEXT NOT NULL DEFAULT '{}',
                paired_at TEXT DEFAULT NULL,
                last_seen_at TEXT DEFAULT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS companion_nonces (
                nonce TEXT PRIMARY KEY,
                device_id INTEGER NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS companion_actions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                device_id INTEGER NOT NULL,
                action_type TEXT NOT NULL,
                params_json TEXT NOT NULL DEFAULT '{}',
                risk_level TEXT NOT NULL DEFAULT 'sensitive',
                status TEXT NOT NULL DEFAULT 'pending_approval',
                approval_id INTEGER DEFAULT NULL,
                result_json TEXT NOT NULL DEFAULT '{}',
                error TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (device_id) REFERENCES companion_devices(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS web_monitors (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                url TEXT NOT NULL,
                label TEXT NOT NULL DEFAULT '',
                last_hash TEXT NOT NULL DEFAULT '',
                last_title TEXT NOT NULL DEFAULT '',
                last_checked_at TEXT DEFAULT NULL,
                changed INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS user_tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                notes TEXT NOT NULL DEFAULT '',
                priority TEXT NOT NULL DEFAULT 'medium',
                due_date TEXT NOT NULL DEFAULT '',
                completed INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS user_reminders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                remind_at TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'active',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS email_drafts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                recipient TEXT NOT NULL DEFAULT '',
                subject TEXT NOT NULL,
                body TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'draft',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS coding_submissions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                problem_id TEXT NOT NULL,
                language TEXT NOT NULL,
                mode TEXT NOT NULL DEFAULT 'practice',
                topic TEXT NOT NULL DEFAULT 'general',
                difficulty TEXT NOT NULL DEFAULT 'Beginner',
                code TEXT NOT NULL DEFAULT '',
                stdin_input TEXT NOT NULL DEFAULT '',
                stdout TEXT NOT NULL DEFAULT '',
                stderr TEXT NOT NULL DEFAULT '',
                passed_count INTEGER NOT NULL DEFAULT 0,
                total_count INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'attempted',
                runtime_ms INTEGER NOT NULL DEFAULT 0,
                execution_source TEXT NOT NULL DEFAULT 'none',
                ai_feedback TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS coding_project_milestones (
                user_id INTEGER NOT NULL,
                project_id TEXT NOT NULL,
                milestone_index INTEGER NOT NULL,
                completed INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (user_id, project_id, milestone_index)
            );

            CREATE TABLE IF NOT EXISTS coding_mentor_sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                problem_id TEXT NOT NULL,
                language TEXT NOT NULL,
                mode TEXT NOT NULL DEFAULT 'practice',
                messages_json TEXT NOT NULL DEFAULT '[]',
                updated_at TEXT NOT NULL,
                UNIQUE(user_id, problem_id)
            );

            CREATE TABLE IF NOT EXISTS coding_concept_mastery (
                user_id INTEGER NOT NULL,
                language TEXT NOT NULL,
                topic_id TEXT NOT NULL,
                mastery_score REAL NOT NULL DEFAULT 0.0,
                confidence REAL NOT NULL DEFAULT 0.0,
                status TEXT NOT NULL DEFAULT 'not_started',
                attempts INTEGER NOT NULL DEFAULT 0,
                passes INTEGER NOT NULL DEFAULT 0,
                fails INTEGER NOT NULL DEFAULT 0,
                avg_test_accuracy REAL NOT NULL DEFAULT 0.0,
                avg_runtime_ms REAL NOT NULL DEFAULT 0.0,
                last_error_signature TEXT NOT NULL DEFAULT '',
                error_repeat_count INTEGER NOT NULL DEFAULT 0,
                review_interval_days INTEGER NOT NULL DEFAULT 1,
                ease_factor REAL NOT NULL DEFAULT 2.5,
                next_review_at TEXT DEFAULT NULL,
                last_practiced_at TEXT DEFAULT NULL,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (user_id, language, topic_id)
            );

            CREATE TABLE IF NOT EXISTS coding_assessments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                language TEXT NOT NULL,
                topic_id TEXT NOT NULL,
                score_pct INTEGER NOT NULL DEFAULT 0,
                passed INTEGER NOT NULL DEFAULT 0,
                correct_count INTEGER NOT NULL DEFAULT 0,
                total_count INTEGER NOT NULL DEFAULT 0,
                answers_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS coding_recommendations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                language TEXT NOT NULL,
                kind TEXT NOT NULL DEFAULT 'next_topic',
                topic_id TEXT NOT NULL DEFAULT '',
                title TEXT NOT NULL,
                rationale TEXT NOT NULL DEFAULT '',
                recommended_difficulty TEXT NOT NULL DEFAULT 'Beginner',
                action_target TEXT NOT NULL DEFAULT '',
                source TEXT NOT NULL DEFAULT 'deterministic',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS coding_contests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                template_id TEXT NOT NULL DEFAULT 'custom',
                title TEXT NOT NULL,
                difficulty TEXT NOT NULL DEFAULT 'Mixed',
                language TEXT NOT NULL DEFAULT 'python',
                problem_ids_json TEXT NOT NULL DEFAULT '[]',
                duration_minutes INTEGER NOT NULL DEFAULT 30,
                status TEXT NOT NULL DEFAULT 'active',
                score INTEGER NOT NULL DEFAULT 0,
                max_score INTEGER NOT NULL DEFAULT 0,
                started_at TEXT NOT NULL,
                ends_at TEXT NOT NULL,
                completed_at TEXT DEFAULT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS coding_contest_submissions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                contest_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                problem_id TEXT NOT NULL,
                language TEXT NOT NULL,
                passed_count INTEGER NOT NULL DEFAULT 0,
                total_count INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'failed',
                points INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                FOREIGN KEY (contest_id) REFERENCES coding_contests(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS arena_media_jobs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                media_type TEXT NOT NULL,
                mode TEXT NOT NULL DEFAULT 'text_to_image',
                prompt TEXT NOT NULL,
                model TEXT NOT NULL DEFAULT '',
                provider TEXT NOT NULL DEFAULT 'arena',
                status TEXT NOT NULL DEFAULT 'pending',
                error_message TEXT NOT NULL DEFAULT '',
                external_job_id TEXT NOT NULL DEFAULT '',
                mime_type TEXT NOT NULL DEFAULT '',
                media_data BLOB DEFAULT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
        """)

        # Migrate existing users table if created before Phase 1
        user_cols = _table_columns(connection, "users")
        if "name" not in user_cols:
            connection.execute("ALTER TABLE users ADD COLUMN name TEXT NOT NULL DEFAULT 'Student'")
        if "avatar_url" not in user_cols:
            connection.execute("ALTER TABLE users ADD COLUMN avatar_url TEXT NOT NULL DEFAULT ''")
        if "google_id" not in user_cols:
            connection.execute("ALTER TABLE users ADD COLUMN google_id TEXT DEFAULT NULL")

        # Migrate existing chats table if user_id column was missing
        chat_cols = _table_columns(connection, "chats")
        if "user_id" not in chat_cols:
            connection.execute("ALTER TABLE chats ADD COLUMN user_id INTEGER NOT NULL DEFAULT 1")

        settings_cols = _table_columns(connection, "user_settings")
        if "memory_enabled" not in settings_cols:
            connection.execute("ALTER TABLE user_settings ADD COLUMN memory_enabled INTEGER NOT NULL DEFAULT 0")
        if "voice_enabled" not in settings_cols:
            connection.execute("ALTER TABLE user_settings ADD COLUMN voice_enabled INTEGER NOT NULL DEFAULT 1")
        if "voice_id" not in settings_cols:
            connection.execute("ALTER TABLE user_settings ADD COLUMN voice_id TEXT NOT NULL DEFAULT 'auto'")
        if "voice_speed" not in settings_cols:
            connection.execute("ALTER TABLE user_settings ADD COLUMN voice_speed REAL NOT NULL DEFAULT 1.0")
        if "voice_volume" not in settings_cols:
            connection.execute("ALTER TABLE user_settings ADD COLUMN voice_volume REAL NOT NULL DEFAULT 1.0")
        if "auto_speak" not in settings_cols:
            connection.execute("ALTER TABLE user_settings ADD COLUMN auto_speak INTEGER NOT NULL DEFAULT 0")
        if "wake_word_enabled" not in settings_cols:
            connection.execute("ALTER TABLE user_settings ADD COLUMN wake_word_enabled INTEGER NOT NULL DEFAULT 0")

        # Ensure default local user (id=1) exists for local single-user mode
        existing_local = connection.execute("SELECT id FROM users WHERE id = 1").fetchone()
        if not existing_local:
            connection.execute(
                """
                INSERT OR IGNORE INTO users (id, email, password_hash, name, created_at)
                VALUES (1, 'local@tina.edu', '', 'Student', ?)
                """,
                (_utc_now(),),
            )

        connection.executescript("""
            CREATE INDEX IF NOT EXISTS idx_chats_user_updated
            ON chats(user_id, updated_at DESC);

            CREATE INDEX IF NOT EXISTS idx_progress_user
            ON progress(user_id);

            CREATE INDEX IF NOT EXISTS idx_notes_user_updated
            ON notes(user_id, updated_at DESC);

            CREATE INDEX IF NOT EXISTS idx_progress_events_user_date
            ON progress_events(user_id, occurred_at DESC);

            CREATE INDEX IF NOT EXISTS idx_coding_work_user_updated
            ON coding_work(user_id, updated_at DESC);

            CREATE INDEX IF NOT EXISTS idx_lab_completions_user_date
            ON lab_completions(user_id, completed_at DESC);

            CREATE INDEX IF NOT EXISTS idx_hackathons_user_updated
            ON hackathons(user_id, updated_at DESC);

            CREATE INDEX IF NOT EXISTS idx_image_usage_user_date
            ON image_generation_usage(user_id, occurred_at DESC);

            CREATE INDEX IF NOT EXISTS idx_chat_gen_images_user
            ON chat_generated_images(user_id, created_at DESC);

            CREATE INDEX IF NOT EXISTS idx_video_search_user_date
            ON video_search_usage(user_id, occurred_at DESC);

            CREATE INDEX IF NOT EXISTS idx_user_memories_user_category
            ON user_memories(user_id, category, updated_at DESC);

            CREATE INDEX IF NOT EXISTS idx_jarvis_tasks_user_updated
            ON jarvis_tasks(user_id, updated_at DESC);

            CREATE INDEX IF NOT EXISTS idx_jarvis_task_steps_task
            ON jarvis_task_steps(task_id, step_order ASC);

            CREATE INDEX IF NOT EXISTS idx_jarvis_approvals_user_status
            ON jarvis_approvals(user_id, status, created_at DESC);

            CREATE INDEX IF NOT EXISTS idx_user_notifications_user_read
            ON user_notifications(user_id, is_read, created_at DESC);

            CREATE INDEX IF NOT EXISTS idx_companion_devices_user
            ON companion_devices(user_id, status);

            CREATE INDEX IF NOT EXISTS idx_companion_actions_device_status
            ON companion_actions(device_id, status, created_at ASC);

            CREATE INDEX IF NOT EXISTS idx_web_monitors_user
            ON web_monitors(user_id, created_at DESC);

            CREATE INDEX IF NOT EXISTS idx_user_tasks_user
            ON user_tasks(user_id, completed, updated_at DESC);

            CREATE INDEX IF NOT EXISTS idx_user_reminders_user
            ON user_reminders(user_id, status, remind_at ASC);

            CREATE INDEX IF NOT EXISTS idx_email_drafts_user
            ON email_drafts(user_id, updated_at DESC);

            CREATE INDEX IF NOT EXISTS idx_coding_submissions_user_lang
            ON coding_submissions(user_id, language, created_at DESC);

            CREATE INDEX IF NOT EXISTS idx_coding_submissions_user_problem
            ON coding_submissions(user_id, problem_id, status);

            CREATE INDEX IF NOT EXISTS idx_coding_mentor_sessions_user
            ON coding_mentor_sessions(user_id, updated_at DESC);

            CREATE INDEX IF NOT EXISTS idx_coding_concept_mastery_user_lang
            ON coding_concept_mastery(user_id, language, status);

            CREATE INDEX IF NOT EXISTS idx_coding_assessments_user_lang
            ON coding_assessments(user_id, language, topic_id, created_at DESC);

            CREATE INDEX IF NOT EXISTS idx_coding_recommendations_user_lang
            ON coding_recommendations(user_id, language, created_at DESC);

            CREATE INDEX IF NOT EXISTS idx_coding_contests_user_status
            ON coding_contests(user_id, status, created_at DESC);

            CREATE INDEX IF NOT EXISTS idx_coding_contest_subs_contest
            ON coding_contest_submissions(contest_id, problem_id);

            CREATE INDEX IF NOT EXISTS idx_arena_media_jobs_user
            ON arena_media_jobs(user_id, created_at DESC);
        """)

        connection.commit()
    finally:
        connection.close()
