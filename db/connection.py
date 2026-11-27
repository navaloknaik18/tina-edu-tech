import sqlite3
from flask import current_app, g


def get_db():
    """Return a per-request SQLite connection with WAL and foreign keys enabled."""
    if "db_connection" not in g:
        db_path = current_app.config["DB_PATH"]
        connection = sqlite3.connect(db_path, timeout=15)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA journal_mode = WAL")
        g.db_connection = connection

    return g.db_connection


def close_db(exception=None):
    """Close the per-request SQLite connection on teardown."""
    connection = g.pop("db_connection", None)

    if connection is not None:
        if exception is not None:
            connection.rollback()
        connection.close()
