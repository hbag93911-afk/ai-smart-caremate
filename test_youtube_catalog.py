import unittest

from workout_recommendation import ExerciseLibrary
from youtube_integration import YouTubeSearcher


class YouTubeCatalogTest(unittest.TestCase):
    EXPECTED_EXERCISES = [
        "스쿼트",
        "걷기",
        "산책",
        "스트레칭",
        "팔 굽혀펴기",
        "풀업",
        "플랭크",
        "런지",
        "상체 근력",
        "하체 근력",
        "코어 운동",
        "균형 운동",
        "홈트레이닝",
        "요가",
        "근력 운동",
    ]

    def test_catalog_covers_every_exercise(self):
        self.assertEqual(
            [exercise.name for exercise in ExerciseLibrary.get_all_exercises()],
            self.EXPECTED_EXERCISES,
        )
        self.assertEqual(set(YouTubeSearcher.VERIFIED_VIDEOS), set(self.EXPECTED_EXERCISES))

    def test_each_exercise_has_multiple_difficulty_appropriate_videos(self):
        for exercise in self.EXPECTED_EXERCISES:
            videos = YouTubeSearcher.VERIFIED_VIDEOS[exercise]
            self.assertGreaterEqual(len(videos), 2, exercise)
            self.assertGreaterEqual(
                len({video["difficulty"] for video in videos}),
                2,
                exercise,
            )
            for video in videos:
                self.assertEqual(len(video["video_id"]), 11)
                self.assertIn(video["difficulty"], {"초보자", "중급자", "고급자"})
                self.assertTrue(video["title"])
                self.assertTrue(video["channel"])
                self.assertTrue(video["description"])

    def test_search_returns_direct_thumbnail_embed_and_fallback_urls(self):
        searcher = YouTubeSearcher()
        searcher._availability_cache = {
            video["video_id"]: (None, True)
            for videos in YouTubeSearcher.VERIFIED_VIDEOS.values()
            for video in videos
        }
        searcher._check_availability = lambda video_id: True
        for exercise in self.EXPECTED_EXERCISES:
            videos = searcher.search_videos(exercise, limit=6)
            self.assertTrue(videos, exercise)
            for video in videos:
                self.assertTrue(video["url"].startswith("https://www.youtube.com/watch?v="))
                self.assertTrue(video["embed_url"].startswith("https://www.youtube.com/embed/"))
                self.assertTrue(video["thumbnail_url"].startswith("https://i.ytimg.com/vi/"))
                self.assertTrue(searcher.search_fallback_url(exercise).startswith("https://www.youtube.com/results"))


if __name__ == "__main__":
    unittest.main()
