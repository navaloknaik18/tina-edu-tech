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
        """)

        connection.commit()
    finally:
        connection.close()
