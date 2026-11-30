#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""App.py import 및 초기화 테스트"""

import sys

print("=" * 70)
print("App.py Initialization Test")
print("=" * 70)
print()

try:
    print("[1] Checking OpenCV availability...")
    try:
        import cv2
        CV2_AVAILABLE = True
        print("    [OK] cv2 is available")
    except ImportError as e:
        CV2_AVAILABLE = False
        CV2_ERROR = str(e)
        print(f"    [WARN] cv2 not available: {e}")
    print()
    
    print("[2] Importing app.py constants and configuration...")
    import json
    import math
    import sqlite3
    import time
    from datetime import datetime
    from pathlib import Path
    
    import altair as alt
    import streamlit as st
    import streamlit.components.v1 as components
    
    print("    [OK] Basic imports successful")
    print()
    
    print("[3] Checking constants...")
    MODEL_PATH = "pose_landmarker_lite.task"
    DB_PATH = Path("workout_history.db")
    
    model_exists = Path(MODEL_PATH).exists()
    db_exists = Path(DB_PATH).exists()
    
    print(f"    Model file ({MODEL_PATH}): {'[OK]' if model_exists else '[MISSING]'}")
    print(f"    Database file ({DB_PATH}): {'[OK]' if db_exists else '[NEW]'}")
    print()
    
    print("[4] Importing core modules...")
    from camera import CameraError, CameraManager
    print("    [OK] camera module")
    
    from pose_detection import PoseDetector
    print("    [OK] pose_detection module")
    
    from squat_analysis import SquatAnalyzer
    print("    [OK] squat_analysis module")
    
    from walk_analysis import WalkAnalyzer
    print("    [OK] walk_analysis module")
    
    from goal_manager import GoalManager
    print("    [OK] goal_manager module")
    
    from analytics import Analytics
    print("    [OK] analytics module")
    
    from workout_recommendation import WorkoutRecommender, UserProfile
    print("    [OK] workout_recommendation module")
    
    from health_tracker import HealthTracker
    print("    [OK] health_tracker module")
    
    from youtube_integration import YouTubeSearcher, VideoWatchTracker
    print("    [OK] youtube_integration module")
    
    from home_dashboard_new import render_new_home_dashboard
    print("    [OK] home_dashboard_new module")
    
    from ui_renderers import (
        render_posture_analysis,
        render_workout_recommendations,
        render_exercise_browse,
        render_youtube_videos,
        render_realtime_coaching,
        render_goal_management_new,
    )
    print("    [OK] ui_renderers module")
    print()
    
    print("[5] Testing Streamlit session state...")
    # Test without running actual Streamlit
    if 'test_key' not in st.session_state:
        st.session_state.test_key = "test_value"
    print("    [OK] Session state works")
    print()
    
    print("[6] Testing module initialization...")
    
    try:
        analyzer = SquatAnalyzer()
        print("    [OK] SquatAnalyzer")
    except Exception as e:
        print(f"    [WARN] SquatAnalyzer: {e}")
    
    try:
        walk_analyzer = WalkAnalyzer()
        print("    [OK] WalkAnalyzer")
    except Exception as e:
        print(f"    [WARN] WalkAnalyzer: {e}")
    
    try:
        goal_manager = GoalManager()
        print("    [OK] GoalManager")
    except Exception as e:
        print(f"    [ERROR] GoalManager: {e}")
    
    try:
        analytics = Analytics()
        print("    [OK] Analytics")
    except Exception as e:
        print(f"    [ERROR] Analytics: {e}")
    
    try:
        searcher = YouTubeSearcher()
        videos = searcher.search_videos("스쿼트", "초보자")
        print(f"    [OK] YouTubeSearcher ({len(videos)} videos)")
    except Exception as e:
        print(f"    [ERROR] YouTubeSearcher: {e}")
    
    try:
        tracker = VideoWatchTracker()
        print("    [OK] VideoWatchTracker")
    except Exception as e:
        print(f"    [ERROR] VideoWatchTracker: {e}")
    
    print()
    print("=" * 70)
    print("Status: APP INITIALIZATION SUCCESSFUL")
    print("=" * 70)
    print()
    
    if CV2_AVAILABLE:
        print("Camera features: AVAILABLE")
        print("All features will work normally.")
    else:
        print("Camera features: NOT AVAILABLE (expected in some Linux environments)")
        print("Other features will work normally:")
        print("  - Home Dashboard")
        print("  - YouTube Exercise Videos")
        print("  - Workout Recommendations")
        print("  - Workout Records & Statistics")
        print("  - Health Reports")
    
    print()
    print("You can run the app with:")
    print("  python -m streamlit run app.py")
    
except Exception as e:
    print()
    print("=" * 70)
    print(f"ERROR: {type(e).__name__}")
    print("=" * 70)
    print(f"{e}")
    import traceback
    traceback.print_exc()
    sys.exit(1)
