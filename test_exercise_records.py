import gc
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

import exercise_records as records


class ExerciseRecordsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "exercise.db"
        self.original_db = records.DB_PATH
        records.DB_PATH = self.db_path
        with closing(sqlite3.connect(self.db_path)) as connection:
            connection.execute(
                """CREATE TABLE workout_records (
                    id INTEGER PRIMARY KEY, workout_date TEXT, exercise_type TEXT,
                    total_count, workout_seconds, avg_posture_accuracy
                )"""
            )
            connection.execute(
                """CREATE TABLE walk_records (
                    id INTEGER PRIMARY KEY, walk_date TEXT, duration_seconds,
                    total_steps, cadence, avg_left_right_balance, gait_symmetry,
                    avg_posture_accuracy
                )"""
            )
            connection.execute(
                "INSERT INTO workout_records VALUES (1, '2026-11-30 08:00:00', '스쿼트', 10, 120, 82)"
            )
            connection.execute(
                "INSERT INTO walk_records VALUES (1, '2026-11-30 07:00:00', 600, 900, 90, 95, 96, 78)"
            )
            connection.commit()
        records.init_exercise_records()

    def tearDown(self) -> None:
        gc.collect()
        records.DB_PATH = self.original_db
        self.temp_dir.cleanup()

    def test_legacy_records_are_preserved_and_not_double_counted(self):
        rows = records.load_exercise_records("user-a")
        self.assertEqual(len(rows), 2)
        source_ids = {
            (row["source_type"], row["source_id"])
            for row in rows
        }
        self.assertIn(("workout_records", 1), source_ids)
        self.assertIn(("walk_records", 1), source_ids)

        records.save_exercise_record(
            "user-a",
            "스쿼트",
            recorded_at="2026-11-30 08:00:00",
            repetitions=10,
            duration_seconds=120,
            source_type="workout_records",
            source_id=1,
        )
        rows = records.load_exercise_records("user-a", "스쿼트")
        self.assertEqual(len(rows), 1)

    def test_aliases_metric_types_and_user_isolation(self):
        records.save_exercise_record(
            "user-a",
            "팔 굽혀펴기",
            repetitions=12,
            sets=3,
            duration_seconds=300,
            calories=35,
            posture_accuracy=90,
            goal_rate=100,
        )
        records.save_exercise_record(
            "user-a",
            "플랭크",
            duration_seconds=60,
            hold_seconds=45,
            goal_rate=75,
        )
        rows = records.load_exercise_records("user-a")
        pushup = next(row for row in rows if row["exercise_name"] == "팔 굽혀 펴기")
        plank = next(row for row in rows if row["exercise_name"] == "플랭크")
        self.assertEqual(pushup["repetitions"], 12)
        self.assertEqual(pushup["sets"], 3)
        self.assertEqual(plank["hold_seconds"], 45.0)
        self.assertEqual(len(records.load_exercise_records("user-b")), 2)  # legacy only

    def test_summary_and_daily_trend_cover_totals(self):
        records.save_exercise_record(
            "user-a",
            "걷기",
            duration_seconds=600,
            steps=1000,
            distance_km=0.7,
            calories=30,
            goal_rate=80,
        )
        rows = records.load_exercise_records("user-a")
        summary = records.summarize_records(rows)
        trend = records.daily_trend(rows)
        self.assertEqual(summary["today"]["steps"], 1900)
        self.assertEqual(summary["all"]["sessions"], 3)
        self.assertGreater(summary["all"]["duration_minutes"], 0)
        self.assertTrue(trend)


if __name__ == "__main__":
    unittest.main()
