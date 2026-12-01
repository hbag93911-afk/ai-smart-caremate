import gc
import tempfile
import unittest
from pathlib import Path

import posture_analysis as posture
import workout_recommendation as recommendation
from workout_recommendation import UserProfile, WorkoutRecommender


class PostureIntegrationTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        test_db = Path(self.temp_dir.name) / "integration.db"
        self.original_posture_db = posture.DB_PATH
        self.original_recommendation_db = recommendation.DB_PATH
        posture.DB_PATH = test_db
        recommendation.DB_PATH = test_db

    def tearDown(self) -> None:
        gc.collect()
        posture.DB_PATH = self.original_posture_db
        recommendation.DB_PATH = self.original_recommendation_db
        self.temp_dir.cleanup()

    @staticmethod
    def sample_joints():
        points = {
            "left_shoulder": (250, 120),
            "right_shoulder": (390, 125),
            "left_hip": (270, 300),
            "right_hip": (370, 305),
            "left_knee": (265, 450),
            "right_knee": (375, 455),
            "left_ankle": (270, 600),
            "right_ankle": (380, 605),
        }
        return {
            name: {"point": point, "confidence": 0.9}
            for name, point in points.items()
        }

    def test_accumulator_reports_unknown_metrics_when_unavailable(self):
        metrics = posture.analyze_joint_frame({}, "서 있는 자세 분석", "기본")
        self.assertFalse(metrics["available"])
        accumulator = posture.PostureAnalysisAccumulator()
        accumulator.add(metrics)
        report = accumulator.summarize({}, "서 있는 자세 분석", "기본")
        self.assertFalse(report["available"])
        self.assertEqual(report["overall_result"], "분석 불가")
        self.assertIsNone(report["left_knee_angle"])

    def test_posture_history_recommendation_and_session_are_user_scoped(self):
        accumulator = posture.PostureAnalysisAccumulator()
        for _ in range(12):
            accumulator.add(
                posture.analyze_joint_frame(
                    self.sample_joints(), "서 있는 자세 분석", "기본"
                )
            )
        report = accumulator.summarize(
            {
                "frame_count": 12,
                "squat_count": 1,
                "knee_angle": 130,
                "trunk_tilt_deg": 8,
                "depth_level": "보통",
                "status": "참고용 분석",
            },
            "서 있는 자세 분석",
            "기본",
        )
        posture_id = posture.save_posture_analysis("user-a", report)
        self.assertEqual(len(posture.load_posture_history("user-a")), 1)
        self.assertEqual(len(posture.load_posture_history("user-b")), 0)

        profile = UserProfile()
        profile.goals = ["자세 개선", "균형 감각 향상"]
        recommendations = WorkoutRecommender().get_recommended_exercises(
            profile, posture_performance=report, limit=5
        )
        self.assertEqual(len(recommendations), 5)
        single = WorkoutRecommender().get_single_best_recommendation(
            profile, posture_performance=report
        )
        self.assertIsNotNone(single)
        self.assertIn("exercise_name", single)
        self.assertEqual(single["data_source"], "카메라 분석 기반")
        recommendation.save_recommendation_to_db(
            recommendations[0]["exercise"].name,
            recommendations[0]["reason"],
            recommendations[0]["difficulty"],
            recommendations[0]["minutes"],
            user_id="user-a",
            source_posture_id=posture_id,
        )
        self.assertEqual(
            len(recommendation.get_recent_recommendations(user_id="user-a")), 1
        )
        self.assertEqual(
            len(recommendation.get_recent_recommendations(user_id="user-b")), 0
        )

        session_id = posture.save_personal_exercise_session(
            "user-a", recommendations[0]["exercise"].name, 10, 2, 15
        )
        self.assertGreater(session_id, 0)

    def test_single_recommendation_for_standing_and_sitting(self):
        profile = UserProfile()
        profile.goals = ["자세 개선"]
        recommender = WorkoutRecommender()

        standing_report = {
            "analysis_type": "서 있는 자세 분석",
            "available": True,
            "confidence_percent": 85.0,
            "issues": ["골반 좌우 높이 차이가 큽니다."],
            "item_results": [
                {"key": "hip_balance", "label": "좌우 골반 높이 차이", "status": "개선 필요", "value": 44.0, "unit": "px"},
                {"key": "knee_balance", "label": "좌우 무릎 높이 차이", "status": "주의", "value": 28.0, "unit": "px"},
            ],
        }
        sitting_report = {
            "analysis_type": "앉아 있는 자세 분석",
            "available": True,
            "confidence_percent": 82.0,
            "issues": ["어깨 좌우 높이 차이가 큽니다."],
            "item_results": [
                {"key": "shoulder_balance", "label": "좌우 어깨 높이 차이", "status": "개선 필요", "value": 42.0, "unit": "px"},
                {"key": "forward_head_shift", "label": "목-어깨 수평 정렬 오차", "status": "주의", "value": 30.0, "unit": "px"},
            ],
        }

        standing_single = recommender.get_single_best_recommendation(profile, posture_performance=standing_report)
        sitting_single = recommender.get_single_best_recommendation(profile, posture_performance=sitting_report)

        self.assertIsNotNone(standing_single)
        self.assertIsNotNone(sitting_single)
        self.assertTrue(str(standing_single.get("exercise_name", "")).strip())
        self.assertTrue(str(sitting_single.get("exercise_name", "")).strip())
        self.assertEqual(standing_single.get("data_source"), "카메라 분석 기반")
        self.assertEqual(sitting_single.get("data_source"), "카메라 분석 기반")


if __name__ == "__main__":
    unittest.main()
