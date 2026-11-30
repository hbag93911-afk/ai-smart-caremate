#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Linux 환경 호환성 테스트"""

import sys

print("=" * 70)
print("Linux Compatibility Test for AI Smart CareMATE")
print("=" * 70)
print()

# Test 1: OpenCV import
print("[Test 1] OpenCV (cv2) import")
print("-" * 70)
try:
    import cv2
    print(f"[OK] cv2 imported successfully (version: {cv2.__version__})")
    cv2_available = True
except ImportError as e:
    print(f"[WARN] cv2 import failed: {e}")
    print("  → This is expected in Linux environments without GUI libraries")
    print("  → Camera features will be unavailable, but all other features work")
    cv2_available = False
print()

# Test 2: Other required libraries
print("[Test 2] Other required libraries")
print("-" * 70)
libraries = [
    ("streamlit", "Streamlit"),
    ("mediapipe", "MediaPipe"),
    ("altair", "Altair"),
]

all_ok = True
for module_name, display_name in libraries:
    try:
        mod = __import__(module_name)
        version = getattr(mod, "__version__", "unknown")
        print(f"[OK] {display_name:20} {version}")
    except ImportError as e:
        print(f"[ERROR] {display_name:20} {e}")
        all_ok = False
print()

# Test 3: Module imports with cv2 handling
print("[Test 3] Core module imports")
print("-" * 70)

modules_to_test = [
    ("camera", "Camera Manager"),
    ("pose_detection", "Pose Detector"),
    ("squat_analysis", "Squat Analyzer"),
    ("walk_analysis", "Walk Analyzer"),
    ("goal_manager", "Goal Manager"),
    ("analytics", "Analytics"),
    ("workout_recommendation", "Workout Recommender"),
    ("health_tracker", "Health Tracker"),
    ("youtube_integration", "YouTube Integration"),
    ("ui_renderers", "UI Renderers"),
    ("home_dashboard_new", "Home Dashboard"),
]

for module_name, display_name in modules_to_test:
    try:
        __import__(module_name)
        print(f"[OK] {display_name:30} imported")
    except ImportError as e:
        error_str = str(e)
        # Check if it's a cv2 error
        if "cv2" in error_str or "libxcb" in error_str:
            print(f"[WARN] {display_name:30} (cv2 not available)")
        else:
            print(f"[ERROR] {display_name:30} {e}")
            all_ok = False
    except Exception as e:
        print(f"[ERROR] {display_name:30} {e}")
        all_ok = False
print()

# Test 4: App.py syntax check
print("[Test 4] App.py syntax check")
print("-" * 70)
try:
    with open("app.py", "r", encoding="utf-8") as f:
        code = f.read()
    compile(code, "app.py", "exec")
    print("[OK] app.py syntax is valid")
except SyntaxError as e:
    print(f"[ERROR] app.py has syntax errors: {e}")
    all_ok = False
print()

# Test 5: YouTube integration
print("[Test 5] YouTube integration")
print("-" * 70)
try:
    from youtube_integration import YouTubeSearcher
    searcher = YouTubeSearcher()
    squat = searcher.search_videos("스쿼트", "초보자")
    print(f"[OK] YouTube searcher loaded ({len(squat)} videos)")
except Exception as e:
    print(f"[ERROR] YouTube integration: {e}")
    all_ok = False
print()

# Test 6: Database check
print("[Test 6] Database check")
print("-" * 70)
try:
    import sqlite3
    from pathlib import Path
    db_path = Path("workout_history.db")
    if db_path.exists():
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table'")
        tables = cursor.fetchall()
        print(f"[OK] Database exists ({len(tables)} tables)")
        conn.close()
    else:
        print("[WARN] Database will be created on first run")
except Exception as e:
    print(f"[ERROR] Database check: {e}")
    all_ok = False
print()

# Summary
print("=" * 70)
if cv2_available:
    print("Status: ALL OK - App can run in full mode (with camera features)")
elif all_ok:
    print("Status: PARTIAL - App can run without camera features")
    print()
    print("Camera features will be unavailable, but you can still use:")
    print("  - Home Dashboard")
    print("  - YouTube Exercise Videos")
    print("  - Workout Recommendations")
    print("  - Exercise Browsing")
    print("  - Workout Records & Statistics")
    print("  - Health Reports")
    print()
    print("To enable camera features in Linux, install:")
    print("  - System packages from packages.txt")
    print("  - opencv-python-headless (already in requirements.txt)")
else:
    print("Status: ERROR - Some critical components are missing")
print("=" * 70)
print()

if all_ok:
    print("You can now run the app with:")
    print("  python -m streamlit run app.py")
else:
    print("Please fix the errors above before running the app.")
    sys.exit(1)
