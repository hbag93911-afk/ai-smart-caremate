"""Canonical exercise recording and analytics with legacy data compatibility."""

import sqlite3
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

from analytics import _safe_float, _safe_int


DB_PATH = Path(__file__).resolve().parent / "workout_history.db"

EXERCISES = [
    "스쿼트",
    "걷기",
    "산책",
    "스트레칭",
    "팔 굽혀 펴기",
    "풀업",
    "플랭크",
    "런지",
    "요가",
    "상체 근력 운동",
    "하체 근력 운동",
    "코어 운동",
    "균형 운동",
    "홈트레이닝",
]

ALIASES = {
    "팔 굽혀펴기": "팔 굽혀 펴기",
    "상체 근력": "상체 근력 운동",
    "하체 근력": "하체 근력 운동",
}

REP_EXERCISES = {
    "스쿼트",
    "팔 굽혀 펴기",
    "풀업",
    "런지",
    "상체 근력 운동",
    "하체 근력 운동",
    "코어 운동",
    "균형 운동",
    "홈트레이닝",
}
WALK_EXERCISES = {"걷기", "산책"}
HOLD_EXERCISE = "플랭크"


def normalize_exercise_name(name: str) -> str:
    cleaned = str(name or "").strip()
    if not cleaned:
        return "홈트레이닝"
    return ALIASES.get(cleaned, cleaned)


def init_exercise_records() -> None:
    with closing(sqlite3.connect(DB_PATH)) as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS exercise_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT NOT NULL,
                exercise_name TEXT NOT NULL,
                recorded_at TEXT NOT NULL,
                duration_seconds REAL NOT NULL DEFAULT 0,
                repetitions INTEGER NOT NULL DEFAULT 0,
                sets INTEGER NOT NULL DEFAULT 0,
                steps INTEGER NOT NULL DEFAULT 0,
                distance_km REAL NOT NULL DEFAULT 0,
                hold_seconds REAL NOT NULL DEFAULT 0,
                calories REAL NOT NULL DEFAULT 0,
                posture_accuracy REAL,
                goal_rate REAL NOT NULL DEFAULT 0,
                notes TEXT,
                source_type TEXT NOT NULL DEFAULT 'manual',
                source_id INTEGER
            )
            """
        )
        connection.execute(
            """CREATE UNIQUE INDEX IF NOT EXISTS ux_exercise_records_source
               ON exercise_records(source_type, source_id)
               WHERE source_id IS NOT NULL"""
        )
        connection.execute(
            """CREATE INDEX IF NOT EXISTS ix_exercise_records_user_date
               ON exercise_records(user_id, exercise_name, recorded_at)"""
        )
        existing_tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
        if "personal_exercise_sessions" in existing_tables:
            connection.execute(
                """
                INSERT OR IGNORE INTO exercise_records (
                    user_id, exercise_name, recorded_at, duration_seconds, repetitions,
                    sets, notes, source_type, source_id
                )
                SELECT
                    user_id,
                    CASE exercise_name
                        WHEN '팔 굽혀펴기' THEN '팔 굽혀 펴기'
                        WHEN '상체 근력' THEN '상체 근력 운동'
                        WHEN '하체 근력' THEN '하체 근력 운동'
                        ELSE exercise_name
                    END,
                    session_date,
                    COALESCE(duration_minutes, 0) * 60,
                    COALESCE(repetitions, 0),
                    COALESCE(sets, 0),
                    COALESCE(notes, ''),
                    'personal_exercise_sessions',
                    id
                FROM personal_exercise_sessions
                """
            )
        if "exercise_sessions" in existing_tables:
            connection.execute(
                """
                INSERT OR IGNORE INTO exercise_records (
                    user_id, exercise_name, recorded_at, duration_seconds, repetitions,
                    sets, posture_accuracy, notes, source_type, source_id
                )
                SELECT
                    'legacy',
                    CASE exercise_name
                        WHEN '팔 굽혀펴기' THEN '팔 굽혀 펴기'
                        WHEN '상체 근력' THEN '상체 근력 운동'
                        WHEN '하체 근력' THEN '하체 근력 운동'
                        ELSE exercise_name
                    END,
                    session_date,
                    COALESCE(duration_seconds, 0),
                    COALESCE(repetitions, 0),
                    COALESCE(sets, 0),
                    posture_score,
                    COALESCE(notes, ''),
                    'exercise_sessions',
                    id
                FROM exercise_sessions
                """
            )
        connection.commit()


def estimate_calories(
    exercise_name: str,
    duration_seconds: float,
    repetitions: int = 0,
    steps: int = 0,
) -> float:
    minutes = max(0.0, _safe_float(duration_seconds) / 60.0)
    met = {
        "스쿼트": 5.0,
        "걷기": 3.5,
        "산책": 3.0,
        "스트레칭": 2.3,
        "팔 굽혀 펴기": 7.0,
        "풀업": 8.0,
        "플랭크": 3.8,
        "런지": 6.0,
        "요가": 3.0,
        "상체 근력 운동": 6.0,
        "하체 근력 운동": 6.5,
        "코어 운동": 5.0,
        "균형 운동": 3.0,
        "홈트레이닝": 6.0,
    }.get(exercise_name, 4.0)
    estimated = met * minutes * 1.05
    if minutes == 0 and repetitions:
        estimated = float(repetitions) * 0.45
    if minutes == 0 and steps:
        estimated = float(steps) * 0.04
    return round(max(0.0, estimated), 1)


def save_exercise_record(
    user_id: str,
    exercise_name: str,
    *,
    recorded_at: Optional[Union[str, datetime]] = None,
    duration_seconds: float = 0.0,
    repetitions: int = 0,
    sets: int = 0,
    steps: int = 0,
    distance_km: float = 0.0,
    hold_seconds: float = 0.0,
    calories: Optional[float] = None,
    posture_accuracy: Optional[float] = None,
    goal_rate: float = 0.0,
    notes: str = "",
    source_type: str = "manual",
    source_id: Optional[int] = None,
    connection: Optional[sqlite3.Connection] = None,
) -> int:
    if connection is None:
        init_exercise_records()
    canonical_name = normalize_exercise_name(exercise_name)
    if isinstance(recorded_at, datetime):
        recorded_at_text = recorded_at.strftime("%Y-%m-%d %H:%M:%S")
    else:
        recorded_at_text = str(recorded_at or datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    duration = max(0.0, _safe_float(duration_seconds))
    reps = max(0, _safe_int(repetitions))
    step_count = max(0, _safe_int(steps))
    calorie_value = (
        estimate_calories(canonical_name, duration, reps, step_count)
        if calories is None
        else max(0.0, _safe_float(calories))
    )
    own_connection = connection is None
    db = connection or sqlite3.connect(DB_PATH)
    try:
        if not own_connection:
            db.execute(
                """
                CREATE TABLE IF NOT EXISTS exercise_records (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id TEXT NOT NULL,
                    exercise_name TEXT NOT NULL,
                    recorded_at TEXT NOT NULL,
                    duration_seconds REAL NOT NULL DEFAULT 0,
                    repetitions INTEGER NOT NULL DEFAULT 0,
                    sets INTEGER NOT NULL DEFAULT 0,
                    steps INTEGER NOT NULL DEFAULT 0,
                    distance_km REAL NOT NULL DEFAULT 0,
                    hold_seconds REAL NOT NULL DEFAULT 0,
                    calories REAL NOT NULL DEFAULT 0,
                    posture_accuracy REAL,
                    goal_rate REAL NOT NULL DEFAULT 0,
                    notes TEXT,
                    source_type TEXT NOT NULL DEFAULT 'manual',
                    source_id INTEGER
                )
                """
            )
            db.execute(
                """CREATE UNIQUE INDEX IF NOT EXISTS ux_exercise_records_source
                   ON exercise_records(source_type, source_id)
                   WHERE source_id IS NOT NULL"""
            )
        cursor = db.execute(
            """
            INSERT OR IGNORE INTO exercise_records (
                user_id, exercise_name, recorded_at, duration_seconds, repetitions,
                sets, steps, distance_km, hold_seconds, calories, posture_accuracy,
                goal_rate, notes, source_type, source_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(user_id or "default-user"),
                canonical_name,
                recorded_at_text,
                duration,
                reps,
                max(0, _safe_int(sets)),
                step_count,
                max(0.0, _safe_float(distance_km)),
                max(0.0, _safe_float(hold_seconds)),
                calorie_value,
                None if posture_accuracy is None else max(0.0, min(100.0, _safe_float(posture_accuracy))),
                max(0.0, min(100.0, _safe_float(goal_rate))),
                str(notes or ""),
                str(source_type or "manual"),
                int(source_id) if source_id is not None else None,
            ),
        )
        if own_connection:
            db.commit()
        if cursor.lastrowid:
            return int(cursor.lastrowid)
        row = db.execute(
            """SELECT id FROM exercise_records
               WHERE source_type = ? AND source_id = ? LIMIT 1""",
            (source_type, source_id),
        ).fetchone()
        return int(row[0]) if row else 0
    finally:
        if own_connection:
            db.close()


def _dict_from_row(row) -> Dict[str, Any]:
    item = dict(row)
    item["exercise_name"] = normalize_exercise_name(item.get("exercise_name"))
    for key in ("duration_seconds", "distance_km", "hold_seconds", "calories", "posture_accuracy", "goal_rate"):
        item[key] = _safe_float(item.get(key))
    for key in ("repetitions", "sets", "steps"):
        item[key] = _safe_int(item.get(key))
    return item


def load_exercise_records(
    user_id: str,
    exercise_name: Optional[str] = None,
    limit: int = 1000,
) -> List[Dict[str, Any]]:
    init_exercise_records()
    canonical_name = normalize_exercise_name(exercise_name) if exercise_name else None
    where_name = "AND er.exercise_name = ?" if canonical_name else ""
    parameters: List[Any] = [str(user_id or "default-user")]
    if canonical_name:
        parameters.extend([canonical_name, canonical_name, canonical_name])
    parameters.append(int(limit))

    with closing(sqlite3.connect(DB_PATH)) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(
            f"""
            SELECT er.*
            FROM exercise_records er
            WHERE er.user_id = ? {where_name}
            UNION ALL
            SELECT
                1000000000 + wr.id AS id,
                'legacy' AS user_id,
                '스쿼트' AS exercise_name,
                wr.workout_date AS recorded_at,
                COALESCE(wr.workout_seconds, 0) AS duration_seconds,
                COALESCE(wr.total_count, 0) AS repetitions,
                0 AS sets,
                0 AS steps,
                0.0 AS distance_km,
                0.0 AS hold_seconds,
                COALESCE(wr.total_count, 0) * 0.45 + COALESCE(wr.workout_seconds, 0) / 60.0 * 3.0 AS calories,
                wr.avg_posture_accuracy AS posture_accuracy,
                0.0 AS goal_rate,
                '기존 스쿼트 기록' AS notes,
                'workout_records' AS source_type,
                wr.id AS source_id
            FROM workout_records wr
            WHERE wr.id NOT IN (
                SELECT source_id FROM exercise_records
                WHERE source_type = 'workout_records' AND source_id IS NOT NULL
            )
              {'AND 1 = 1' if not canonical_name else "AND '스쿼트' = ?"}
            UNION ALL
            SELECT
                2000000000 + wr.id AS id,
                'legacy' AS user_id,
                '걷기' AS exercise_name,
                wr.walk_date AS recorded_at,
                COALESCE(wr.duration_seconds, 0) AS duration_seconds,
                0 AS repetitions,
                0 AS sets,
                COALESCE(wr.total_steps, 0) AS steps,
                COALESCE(wr.total_steps, 0) * 0.0007 AS distance_km,
                0.0 AS hold_seconds,
                COALESCE(wr.duration_seconds, 0) / 60.0 * 3.5 AS calories,
                wr.avg_posture_accuracy AS posture_accuracy,
                0.0 AS goal_rate,
                '기존 보행 기록' AS notes,
                'walk_records' AS source_type,
                wr.id AS source_id
            FROM walk_records wr
            WHERE wr.id NOT IN (
                SELECT source_id FROM exercise_records
                WHERE source_type = 'walk_records' AND source_id IS NOT NULL
            )
              {'AND 1 = 1' if not canonical_name else "AND '걷기' = ?"}
            ORDER BY recorded_at DESC
            LIMIT ?
            """,
            tuple(parameters),
        ).fetchall()
    return [_dict_from_row(row) for row in rows]


def summarize_records(records: List[Dict[str, Any]]) -> Dict[str, Any]:
    today = datetime.now().strftime("%Y-%m-%d")
    week_start = (datetime.now() - timedelta(days=6)).strftime("%Y-%m-%d")
    month_start = datetime.now().strftime("%Y-%m-01")
    today_records = [row for row in records if str(row.get("recorded_at", ""))[:10] == today]
    week_records = [row for row in records if str(row.get("recorded_at", ""))[:10] >= week_start]
    month_records = [row for row in records if str(row.get("recorded_at", ""))[:10] >= month_start]

    def aggregate(items: List[Dict[str, Any]]) -> Dict[str, Any]:
        return {
            "sessions": len(items),
            "repetitions": sum(_safe_int(item.get("repetitions")) for item in items),
            "steps": sum(_safe_int(item.get("steps")) for item in items),
            "duration_minutes": sum(_safe_float(item.get("duration_seconds")) for item in items) / 60.0,
            "calories": sum(_safe_float(item.get("calories")) for item in items),
            "hold_seconds": sum(_safe_float(item.get("hold_seconds")) for item in items),
            "distance_km": sum(_safe_float(item.get("distance_km")) for item in items),
            "avg_posture_accuracy": (
                sum(
                    _safe_float(item.get("posture_accuracy"))
                    for item in items
                    if item.get("posture_accuracy") is not None
                )
                / max(1, sum(1 for item in items if item.get("posture_accuracy") is not None))
            ),
            "avg_goal_rate": (
                sum(_safe_float(item.get("goal_rate")) for item in items) / max(1, len(items))
            ),
        }

    return {
        "today": aggregate(today_records),
        "week": aggregate(week_records),
        "month": aggregate(month_records),
        "all": aggregate(records),
    }


def daily_trend(records: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    grouped: Dict[str, Dict[str, float]] = {}
    for record in reversed(records):
        day = str(record.get("recorded_at", ""))[:10]
        if not day:
            continue
        bucket = grouped.setdefault(day, {"count": 0, "minutes": 0.0, "goal_rate": 0.0, "goal_samples": 0})
        bucket["count"] += max(
            _safe_int(record.get("repetitions")),
            _safe_int(record.get("steps")),
            1,
        )
        bucket["minutes"] += _safe_float(record.get("duration_seconds")) / 60.0
        bucket["goal_rate"] += _safe_float(record.get("goal_rate"))
        bucket["goal_samples"] += 1
    result = []
    for day, values in grouped.items():
        samples = max(1, values["goal_samples"])
        result.append(
            {
                "date": day,
                "count": int(values["count"]),
                "minutes": values["minutes"],
                "goal_rate": values["goal_rate"] / samples,
            }
        )
    return sorted(result, key=lambda item: item["date"])
