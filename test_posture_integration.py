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
        metrics = posture.analyze_joint_frame({}, "전신 자세", "정면")
        self.assertFalse(metrics["available"])
        accumulator = posture.PostureAnalysisAccumulator()
        accumulator.add(metrics)
        report = accumulator.summarize({}, "전신 자세", "정면")
        self.assertFalse(report["available"])
        self.assertEqual(report["overall_result"], "분석 불가")
        self.assertIsNone(report["left_knee_angle"])

    def test_posture_history_recommendation_and_session_are_user_scoped(self):
        accumulator = posture.PostureAnalysisAccumulator()
        for _ in range(12):
            accumulator.add(
                posture.analyze_joint_frame(
                    self.sample_joints(), "전신 자세", "정면"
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
            "전신 자세",
            "정면",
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


if __name__ == "__main__":
    unittest.main()
