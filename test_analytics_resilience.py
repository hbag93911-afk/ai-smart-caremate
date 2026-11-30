import gc
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import datetime
from pathlib import Path

import analytics
from analytics import Analytics


class AnalyticsResilienceTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "analytics.db"
        self.original_db = analytics.DB_PATH
        analytics.DB_PATH = self.db_path
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        with closing(sqlite3.connect(self.db_path)) as connection:
            connection.execute(
                """CREATE TABLE workout_records (
                    id INTEGER PRIMARY KEY,
                    workout_date TEXT,
                    exercise_type TEXT,
                    total_count,
                    workout_seconds,
                    avg_posture_accuracy
                )"""
            )
            connection.execute(
                """CREATE TABLE walk_records (
                    id INTEGER PRIMARY KEY,
                    walk_date TEXT,
                    duration_seconds,
                    total_steps,
                    cadence,
                    avg_left_right_balance,
                    gait_symmetry,
                    avg_posture_accuracy
                )"""
            )
            connection.execute(
                "INSERT INTO workout_records VALUES (1, ?, '스쿼트', ?, ?, ?)",
                (now, None, "", "not-a-number"),
            )
            connection.execute(
                "INSERT INTO walk_records VALUES (1, ?, ?, ?, ?, ?, ?, ?)",
                (now, None, "", "invalid", None, None, ""),
            )
            connection.commit()

    def tearDown(self) -> None:
        gc.collect()
        analytics.DB_PATH = self.original_db
        self.temp_dir.cleanup()

    def test_all_reports_handle_null_empty_and_non_numeric_values(self):
        report = Analytics()
        today = report.get_today_summary()
        weekly = report.get_weekly_summary()
        monthly = report.get_monthly_summary()
        squat_trend = report.get_daily_trend("squat")
        walk_trend = report.get_daily_trend("walk")
        squat_best = report.get_personal_best("squat")
        walk_best = report.get_personal_best("walk")

        self.assertEqual(today["squat"]["count"], 0)
        self.assertEqual(today["walk"]["steps"], 0)
        self.assertEqual(monthly["walk"]["avg_cadence"], 0.0)
        self.assertEqual(monthly["walk"]["avg_accuracy"], 0.0)
        self.assertEqual(weekly["walk"]["total_seconds"], 0.0)
        self.assertEqual(squat_trend[0]["accuracy"], 0.0)
        self.assertEqual(walk_trend[0]["cadence"], 0.0)
        self.assertEqual(squat_best["accuracy"], 0.0)
        self.assertEqual(walk_best["cadence"], 0.0)

    def test_today_and_weekly_include_timestamp_dates(self):
        report = Analytics()
        self.assertEqual(report.get_today_summary()["date"], datetime.now().strftime("%Y-%m-%d"))
        self.assertEqual(report.get_weekly_summary()["squat"]["workout_days"], 1)
        self.assertEqual(report.get_weekly_summary()["walk"]["walk_days"], 1)


if __name__ == "__main__":
    unittest.main()
