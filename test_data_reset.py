import sqlite3
import tempfile
import unittest
import gc
from contextlib import closing
from pathlib import Path

from data_reset import RESET_RECORD_TABLES, reset_all_activity_records


class DataResetTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "records.db"
        with closing(sqlite3.connect(self.db_path)) as connection:
            for table in (*RESET_RECORD_TABLES, "goals", "exercise_goals", "youtube_videos"):
                connection.execute(f"CREATE TABLE {table} (id INTEGER PRIMARY KEY, value TEXT)")
                connection.execute(f"INSERT INTO {table} (value) VALUES ('preserved-or-record')")
            connection.commit()

    def tearDown(self) -> None:
        gc.collect()
        self.temp_dir.cleanup()

    def test_reset_deletes_records_and_preserves_configuration(self):
        deleted = reset_all_activity_records(self.db_path)

        self.assertTrue(all(value == 1 for value in deleted.values()))
        with closing(sqlite3.connect(self.db_path)) as connection:
            for table in RESET_RECORD_TABLES:
                self.assertEqual(
                    connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0],
                    0,
                    table,
                )
            for table in ("goals", "exercise_goals", "youtube_videos"):
                self.assertEqual(
                    connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0],
                    1,
                    table,
                )

    def test_reset_is_persistent_and_idempotent(self):
        reset_all_activity_records(self.db_path)
        second = reset_all_activity_records(self.db_path)
        self.assertTrue(all(value == 0 for value in second.values()))
        self.assertTrue(self.db_path.exists())


if __name__ == "__main__":
    unittest.main()
