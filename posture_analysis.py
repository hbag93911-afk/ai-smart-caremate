"""Live posture metrics, persistence, and before/after comparison helpers."""

import json
import math
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from exercise_records import save_exercise_record


DB_PATH = Path(__file__).resolve().parent / "workout_history.db"


def _average(values: List[float]) -> Optional[float]:
    return sum(values) / len(values) if values else None


def _angle(a: tuple, b: tuple, c: tuple) -> float:
    ab = (a[0] - b[0], a[1] - b[1])
    cb = (c[0] - b[0], c[1] - b[1])
    denominator = math.hypot(*ab) * math.hypot(*cb)
    if denominator == 0:
        return 180.0
    cosine = max(-1.0, min(1.0, (ab[0] * cb[0] + ab[1] * cb[1]) / denominator))
    return math.degrees(math.acos(cosine))


def analyze_joint_frame(
    joints: Dict[str, Dict[str, Any]],
    analysis_type: str,
    view_angle: str,
) -> Dict[str, Any]:
    """Return only metrics supported by visible, sufficiently confident joints."""
    metrics: Dict[str, Any] = {
        "analysis_type": analysis_type,
        "view_angle": view_angle,
        "confidence": 0.0,
        "available": False,
        "shoulder_balance": None,
        "hip_balance": None,
        "knee_balance": None,
        "left_knee_angle": None,
        "right_knee_angle": None,
        "trunk_alignment": None,
        "issues": [],
        "cautions": [],
    }
    required_by_type = {
        "전신 자세": ["left_shoulder", "right_shoulder", "left_hip", "right_hip", "left_knee", "right_knee", "left_ankle", "right_ankle"],
        "상체 자세": ["left_shoulder", "right_shoulder", "left_hip", "right_hip"],
        "하체 자세": ["left_hip", "right_hip", "left_knee", "right_knee", "left_ankle", "right_ankle"],
    }
    required = required_by_type.get(analysis_type, required_by_type["전신 자세"])
    usable = [name for name in required if name in joints and float(joints[name].get("confidence", 0)) >= 0.45]
    metrics["confidence"] = sum(float(joints[name]["confidence"]) for name in usable) / len(required) if required else 0.0
    metrics["available"] = len(usable) >= max(2, len(required) // 2)
    if not metrics["available"]:
        metrics["issues"].append("관절 인식 신뢰도가 낮아 자세 지표를 계산할 수 없습니다.")
        return metrics

    def point(name: str):
        return joints[name]["point"] if name in usable else None

    left_shoulder, right_shoulder = point("left_shoulder"), point("right_shoulder")
    left_hip, right_hip = point("left_hip"), point("right_hip")
    left_knee, right_knee = point("left_knee"), point("right_knee")
    left_ankle, right_ankle = point("left_ankle"), point("right_ankle")

    if left_shoulder and right_shoulder:
        metrics["shoulder_balance"] = abs(left_shoulder[1] - right_shoulder[1])
        if view_angle == "정면" and metrics["shoulder_balance"] > 35:
            metrics["issues"].append("어깨 좌우 높이 차이가 큽니다.")
    if left_hip and right_hip:
        metrics["hip_balance"] = abs(left_hip[1] - right_hip[1])
        if view_angle == "정면" and metrics["hip_balance"] > 35:
            metrics["issues"].append("골반 좌우 높이 차이가 큽니다.")
    if left_knee and right_knee:
        metrics["knee_balance"] = abs(left_knee[1] - right_knee[1])
        if view_angle == "정면" and metrics["knee_balance"] > 35:
            metrics["issues"].append("무릎 좌우 높이 차이가 큽니다.")
    if left_hip and left_knee and left_ankle:
        metrics["left_knee_angle"] = _angle(left_hip, left_knee, left_ankle)
    if right_hip and right_knee and right_ankle:
        metrics["right_knee_angle"] = _angle(right_hip, right_knee, right_ankle)
    if left_shoulder and right_shoulder and left_hip and right_hip:
        shoulder_mid = ((left_shoulder[0] + right_shoulder[0]) / 2, (left_shoulder[1] + right_shoulder[1]) / 2)
        hip_mid = ((left_hip[0] + right_hip[0]) / 2, (left_hip[1] + right_hip[1]) / 2)
        dx = shoulder_mid[0] - hip_mid[0]
        dy = shoulder_mid[1] - hip_mid[1]
        metrics["trunk_alignment"] = abs(math.degrees(math.atan2(dx, abs(dy)))) if dx or dy else 0.0
        if metrics["trunk_alignment"] > 25:
            metrics["issues"].append("상체와 골반 정렬이 벗어나 몸통 기울기가 큽니다.")

    if view_angle == "측면" and metrics["right_knee_angle"] is None and metrics["left_knee_angle"] is None:
        metrics["cautions"].append("측면에서는 엉덩이-무릎-발목이 한쪽에서 모두 보여야 각도를 계산할 수 있습니다.")
    if view_angle == "정면" and len(usable) < len(required):
        metrics["cautions"].append("양쪽 관절이 모두 보이도록 거리를 조정하면 좌우 균형 정확도가 올라갑니다.")
    return metrics


class PostureAnalysisAccumulator:
    """Accumulate live frame metrics without storing per-frame rows."""

    def __init__(self) -> None:
        self.samples: List[Dict[str, Any]] = []
        self.issues: set = set()
        self.cautions: set = set()

    def add(self, metrics: Dict[str, Any]) -> None:
        if metrics.get("available"):
            self.samples.append(metrics)
        self.issues.update(metrics.get("issues", []))
        self.cautions.update(metrics.get("cautions", []))

    def summarize(
        self,
        snapshot: Dict[str, Any],
        analysis_type: str,
        view_angle: str,
    ) -> Dict[str, Any]:
        def avg_metric(name: str) -> Optional[float]:
            values = [
                float(sample[name])
                for sample in self.samples
                if sample.get(name) is not None
            ]
            return _average(values)

        confidence = avg_metric("confidence") or 0.0
        enough_samples = len(self.samples) >= 10
        report = {
            "analysis_type": analysis_type,
            "view_angle": view_angle,
            "available": enough_samples,
            "confidence_percent": round(min(100.0, confidence * 100), 1),
            "sample_count": len(self.samples),
            "frame_count": int(snapshot.get("frame_count", 0)),
            "squat_count": int(snapshot.get("squat_count", 0)),
            "knee_angle": snapshot.get("knee_angle"),
            "left_knee_angle": avg_metric("left_knee_angle"),
            "right_knee_angle": avg_metric("right_knee_angle"),
            "trunk_tilt_deg": snapshot.get("trunk_tilt_deg"),
            "trunk_alignment": avg_metric("trunk_alignment"),
            "shoulder_balance": avg_metric("shoulder_balance"),
            "hip_balance": avg_metric("hip_balance"),
            "knee_balance": avg_metric("knee_balance"),
            "depth_level": str(snapshot.get("depth_level", "분석 대기")),
            "posture_status": str(snapshot.get("status", "분석 대기")),
            "issues": sorted(self.issues),
            "cautions": sorted(self.cautions),
        }
        if not enough_samples:
            report["issues"] = [
                "분석 가능한 프레임이 부족합니다. 전신을 화면 중앙에 두고 조금 더 촬영해 주세요."
            ]
        if not enough_samples:
            report["overall_result"] = "분석 불가"
        elif report["issues"]:
            report["overall_result"] = "개선 필요"
        else:
            report["overall_result"] = "관찰된 항목에서 큰 정렬 문제 없음"
        return report


def init_personal_analysis_tables() -> None:
    with closing(sqlite3.connect(DB_PATH)) as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS posture_analysis_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT NOT NULL,
                analysis_date TEXT NOT NULL,
                analysis_type TEXT NOT NULL,
                view_angle TEXT NOT NULL,
                report_json TEXT NOT NULL
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS personal_exercise_sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT NOT NULL,
                exercise_name TEXT NOT NULL,
                session_date TEXT NOT NULL,
                repetitions INTEGER NOT NULL,
                sets INTEGER NOT NULL,
                duration_minutes REAL NOT NULL,
                notes TEXT
            )
            """
        )
        connection.commit()


def save_posture_analysis(user_id: str, report: Dict[str, Any]) -> int:
    init_personal_analysis_tables()
    with closing(sqlite3.connect(DB_PATH)) as connection:
        cursor = connection.execute(
            """
            INSERT INTO posture_analysis_history
                (user_id, analysis_date, analysis_type, view_angle, report_json)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                user_id,
                datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                str(report.get("analysis_type", "전신 자세")),
                str(report.get("view_angle", "정면")),
                json.dumps(report, ensure_ascii=False),
            ),
        )
        connection.commit()
        return int(cursor.lastrowid)


def load_posture_history(user_id: str, limit: int = 20) -> List[Dict[str, Any]]:
    init_personal_analysis_tables()
    with closing(sqlite3.connect(DB_PATH)) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(
            """
            SELECT id, user_id, analysis_date, analysis_type, view_angle, report_json
            FROM posture_analysis_history
            WHERE user_id = ?
            ORDER BY analysis_date DESC, id DESC
            LIMIT ?
            """,
            (user_id, int(limit)),
        ).fetchall()
    history = []
    for row in rows:
        item = dict(row)
        item["report"] = json.loads(item.pop("report_json"))
        history.append(item)
    return history


def compare_posture_reports(previous: Dict[str, Any], current: Dict[str, Any]) -> List[Dict[str, str]]:
    labels = {
        "confidence_percent": ("신뢰도", "%"),
        "trunk_alignment": ("몸통 정렬", "°"),
        "shoulder_balance": ("어깨 높이 차이", "px"),
        "hip_balance": ("골반 높이 차이", "px"),
        "knee_balance": ("무릎 높이 차이", "px"),
    }
    comparisons = []
    for key, (label, unit) in labels.items():
        before, after = previous.get(key), current.get(key)
        if before is None or after is None:
            comparisons.append({"metric": label, "comparison": "분석 불가", "detail": "두 분석 모두에서 측정되지 않았습니다."})
            continue
        delta = float(after) - float(before)
        direction = "증가" if delta > 0 else "감소" if delta < 0 else "변화 없음"
        comparisons.append(
            {
                "metric": label,
                "comparison": direction,
                "detail": f"{float(before):.1f}{unit} → {float(after):.1f}{unit}",
            }
        )
    return comparisons


def save_personal_exercise_session(
    user_id: str,
    exercise_name: str,
    repetitions: int,
    sets: int,
    duration_minutes: float,
    notes: str = "",
) -> int:
    init_personal_analysis_tables()
    with closing(sqlite3.connect(DB_PATH)) as connection:
        cursor = connection.execute(
            """
            INSERT INTO personal_exercise_sessions
                (user_id, exercise_name, session_date, repetitions, sets, duration_minutes, notes)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                exercise_name,
                datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                int(repetitions),
                int(sets),
                float(duration_minutes),
                notes,
            ),
        )
        session_id = int(cursor.lastrowid)
        save_exercise_record(
            user_id,
            exercise_name,
            recorded_at=datetime.now(),
            duration_seconds=float(duration_minutes) * 60,
            repetitions=repetitions,
            sets=sets,
            notes=notes or "추천 운동 수행 기록",
            source_type="personal_exercise_sessions",
            source_id=session_id,
            connection=connection,
        )
        connection.commit()
        return session_id
