"""Selective workout/posture history reset without deleting configuration."""

import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Dict, Union


DEFAULT_DB_PATH = Path(__file__).resolve().parent / "workout_history.db"

# Configuration tables intentionally excluded:
# goals, exercise_goals, youtube_videos and application session settings.
RESET_RECORD_TABLES = (
    "posture_analysis_history",
    "workout_records",
    "walk_records",
    "exercise_sessions",
    "personal_exercise_sessions",
    "health_metrics",
    "daily_goals",
    "exercise_recommendations",
    "exercise_records",
)


def reset_all_activity_records(
    db_path: Union[str, Path] = DEFAULT_DB_PATH,
) -> Dict[str, int]:
    """Atomically delete all activity-derived records and return row counts."""
    path = Path(db_path).resolve()
    deleted: Dict[str, int] = {}

    with closing(sqlite3.connect(path)) as connection:
        existing = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
        try:
            connection.execute("BEGIN")
            for table in RESET_RECORD_TABLES:
                if table not in existing:
                    deleted[table] = 0
                    continue
                cursor = connection.execute(f"DELETE FROM {table}")
                deleted[table] = int(cursor.rowcount)

            reset_tables = [
                table for table in RESET_RECORD_TABLES if table in existing
            ]
            if reset_tables and "sqlite_sequence" in existing:
                placeholders = ", ".join("?" for _ in reset_tables)
                connection.execute(
                    f"DELETE FROM sqlite_sequence WHERE name IN ({placeholders})",
                    reset_tables,
                )
            connection.commit()
        except Exception:
            connection.rollback()
            raise

    return deleted
