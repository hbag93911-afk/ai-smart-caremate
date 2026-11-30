import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from pathlib import Path

import health_tracker
from health_tracker import HealthTracker
from home_dashboard_new import (
    DEFAULT_DAILY_GOALS,
    EXERCISE_CATEGORIES,
    EXERCISES,
    PRIMARY_SHORTCUTS,
    SECONDARY_SHORTCUTS,
    navigate_from_dashboard,
)
from youtube_integration import YouTubeSearcher


class HomeDashboardIntegrationTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.original_db = health_tracker.DB_PATH
        health_tracker.DB_PATH = Path(self.temp_dir.name) / "home.db"

    def tearDown(self) -> None:
        health_tracker.DB_PATH = self.original_db
        self.temp_dir.cleanup()

    def test_all_requested_exercises_are_in_categories_and_defaults(self):
        categorized = {
            exercise
            for exercises in EXERCISE_CATEGORIES.values()
            for exercise in exercises
        }
        self.assertEqual(set(EXERCISES), categorized)
        self.assertEqual(set(EXERCISES), set(DEFAULT_DAILY_GOALS))

    def test_each_dashboard_exercise_has_video_and_search_fallback(self):
        searcher = YouTubeSearcher()
        searcher._check_availability = lambda video_id: True
        for exercise in EXERCISES:
            self.assertTrue(searcher.search_videos(exercise), exercise)
            self.assertIn("youtube.com/results", searcher.search_fallback_url(exercise))

    def test_daily_goal_persists_unit_and_value(self):
        tracker = HealthTracker()
        self.assertTrue(tracker.set_daily_exercise_goal("플랭크", 90, "초"))
        goal = tracker.get_exercise_goal("플랭크")
        self.assertEqual(goal["target_value"], 90)
        self.assertEqual(goal["target_unit"], "초")
        self.assertEqual(goal["target_frequency_per_week"], 3)

    def test_dashboard_shortcuts_map_to_exact_app_menu_routes(self):
        expected = {
            "자세 분석으로 이동": "🎥 AI 카메라 자세 분석",
            "상세 맞춤 추천": "🤖 AI 맞춤 운동 추천",
            "운동 시작": "💪 실시간 AI 운동 코칭",
            "운동 기록 보기": "📊 운동 기록 및 통계",
            "목표 관리 보기": "🎯 운동 목표 관리",
            "운동 종류별 탐색": "📚 운동 종류별 탐색",
            "추천 운동 영상": "📹 유튜브 운동 영상",
            "종합 건강 리포트": "📈 종합 건강 리포트",
            "환경 설정": "⚙️ 환경 설정",
        }
        routes = {
            title: menu_name
            for _, title, _, menu_name in PRIMARY_SHORTCUTS + SECONDARY_SHORTCUTS
        }
        self.assertEqual(routes, expected)

    def test_dashboard_navigation_uses_current_menu_and_reruns(self):
        fake_state = {"dashboard_exercise": "플랭크"}
        fake_streamlit = SimpleNamespace(
            session_state=fake_state,
            rerun=lambda: fake_state.setdefault("reran", True),
        )
        with patch("home_dashboard_new.st", fake_streamlit):
            navigate_from_dashboard("🎯 운동 목표 관리")
        self.assertEqual(fake_state["current_menu"], "🎯 운동 목표 관리")
        self.assertEqual(fake_state["goal_management_exercise"], "플랭크")
        self.assertTrue(fake_state["reran"])


if __name__ == "__main__":
    unittest.main()
