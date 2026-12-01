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


def _status_from_value(
    value: Optional[float],
    caution_threshold: float,
    warning_threshold: float,
) -> str:
    if value is None:
        return "분석 불가"
    if float(value) >= warning_threshold:
        return "개선 필요"
    if float(value) >= caution_threshold:
        return "주의"
    return "정상"


def _summarize_status(statuses: List[str]) -> str:
    if not statuses:
        return "분석 불가"
    if "개선 필요" in statuses:
        return "개선 필요"
    if "주의" in statuses:
        return "주의"
    if "정상" in statuses:
        return "정상"
    return "분석 불가"


def analyze_joint_frame(
    joints: Dict[str, Dict[str, Any]],
    posture_mode: str,
    capture_variant: str = "기본",
) -> Dict[str, Any]:
    """Return metrics by selected posture mode (standing/sitting)."""
    metrics: Dict[str, Any] = {
        "analysis_type": posture_mode,
        "view_angle": capture_variant,
        "confidence": 0.0,
        "available": False,
        "shoulder_balance": None,
        "hip_balance": None,
        "knee_balance": None,
        "left_knee_angle": None,
        "right_knee_angle": None,
        "trunk_alignment": None,
        "neck_tilt": None,
        "elbow_balance": None,
        "ankle_balance": None,
        "body_lean": None,
        "forward_head_shift": None,
        "trunk_forward_tilt": None,
        "pelvis_tilt": None,
        "knee_ankle_alignment": None,
        "item_results": {},
        "upper_status": "분석 불가",
        "lower_status": "분석 불가",
        "balance_status": "분석 불가",
        "asymmetry_status": "분석 불가",
        "issues": [],
        "cautions": [],
    }
    required_by_type = {
        "서 있는 자세 분석": ["left_shoulder", "right_shoulder", "left_hip", "right_hip", "left_knee", "right_knee", "left_ankle", "right_ankle"],
        "앉아 있는 자세 분석": ["left_shoulder", "right_shoulder", "left_hip", "right_hip", "left_ear", "right_ear"],
    }
    required = required_by_type.get(posture_mode, required_by_type["서 있는 자세 분석"])
    usable = [name for name in required if name in joints and float(joints[name].get("confidence", 0)) >= 0.45]
    metrics["confidence"] = sum(float(joints[name]["confidence"]) for name in usable) / len(required) if required else 0.0
    metrics["available"] = len(usable) >= max(2, len(required) // 2)
    if not metrics["available"]:
        metrics["issues"].append("관절 인식 신뢰도가 낮아 자세 지표를 계산할 수 없습니다.")
        return metrics

    def point(name: str):
        return joints[name]["point"] if name in usable else None

    left_shoulder, right_shoulder = point("left_shoulder"), point("right_shoulder")
    left_elbow, right_elbow = point("left_elbow"), point("right_elbow")
    left_hip, right_hip = point("left_hip"), point("right_hip")
    left_knee, right_knee = point("left_knee"), point("right_knee")
    left_ankle, right_ankle = point("left_ankle"), point("right_ankle")
    left_ear, right_ear = point("left_ear"), point("right_ear")

    if left_shoulder and right_shoulder:
        metrics["shoulder_balance"] = abs(left_shoulder[1] - right_shoulder[1])
        if metrics["shoulder_balance"] > 35:
            metrics["issues"].append("어깨 좌우 높이 차이가 큽니다.")
    if left_hip and right_hip:
        metrics["hip_balance"] = abs(left_hip[1] - right_hip[1])
        if metrics["hip_balance"] > 35:
            metrics["issues"].append("골반 좌우 높이 차이가 큽니다.")
    if left_knee and right_knee:
        metrics["knee_balance"] = abs(left_knee[1] - right_knee[1])
        if metrics["knee_balance"] > 35:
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

    if left_elbow and right_elbow:
        metrics["elbow_balance"] = abs(left_elbow[1] - right_elbow[1])
    if left_ankle and right_ankle:
        metrics["ankle_balance"] = abs(left_ankle[1] - right_ankle[1])
    if left_ear and right_ear and left_shoulder and right_shoulder:
        metrics["neck_tilt"] = abs(((left_ear[1] + right_ear[1]) / 2) - ((left_shoulder[1] + right_shoulder[1]) / 2))
    if left_shoulder and right_shoulder and left_hip and right_hip:
        metrics["body_lean"] = metrics["trunk_alignment"]

    shoulder = right_shoulder or left_shoulder
    ear = right_ear or left_ear
    hip = right_hip or left_hip
    knee = right_knee or left_knee
    ankle = right_ankle or left_ankle
    if ear and shoulder:
        metrics["forward_head_shift"] = abs(float(ear[0] - shoulder[0]))
    if shoulder and hip:
        metrics["trunk_forward_tilt"] = abs(math.degrees(math.atan2(float(shoulder[0] - hip[0]), max(1.0, abs(float(shoulder[1] - hip[1]))))))
    if hip and knee:
        metrics["pelvis_tilt"] = abs(math.degrees(math.atan2(float(hip[0] - knee[0]), max(1.0, abs(float(hip[1] - knee[1]))))))
    if knee and ankle:
        metrics["knee_ankle_alignment"] = abs(float(knee[0] - ankle[0]))

    item_results: Dict[str, Dict[str, Any]] = {}
    if posture_mode == "서 있는 자세 분석":
        item_results = {
            "shoulder_balance": {
                "label": "좌우 어깨 높이 차이",
                "value": metrics["shoulder_balance"],
                "unit": "px",
                "status": _status_from_value(metrics["shoulder_balance"], 20.0, 35.0),
                "reason": "정면에서 좌우 어깨의 수평 정렬 상태를 확인합니다.",
                "improvement": "양쪽 어깨에 같은 힘을 주고 귀-어깨-골반 수직선을 맞춰 서 보세요.",
            },
            "hip_balance": {
                "label": "좌우 골반 높이 차이",
                "value": metrics["hip_balance"],
                "unit": "px",
                "status": _status_from_value(metrics["hip_balance"], 20.0, 35.0),
                "reason": "정면에서 골반 좌우 균형을 평가합니다.",
                "improvement": "한쪽 다리에 체중이 쏠리지 않도록 양발 체중을 균등하게 분산하세요.",
            },
            "knee_balance": {
                "label": "좌우 무릎 높이 차이",
                "value": metrics["knee_balance"],
                "unit": "px",
                "status": _status_from_value(metrics["knee_balance"], 20.0, 35.0),
                "reason": "양쪽 하체 정렬과 균형을 확인합니다.",
                "improvement": "무릎 방향을 정면으로 맞추고 발 간격을 골반 너비로 조정하세요.",
            },
            "body_lean": {
                "label": "몸통 좌우 기울기",
                "value": metrics["body_lean"],
                "unit": "°",
                "status": _status_from_value(metrics["body_lean"], 10.0, 20.0),
                "reason": "상체 중심축이 좌우로 기울어졌는지 평가합니다.",
                "improvement": "복부에 힘을 주고 어깨와 골반의 중심을 일직선으로 유지하세요.",
            },
            "elbow_balance": {
                "label": "좌우 팔꿈치 높이 차이",
                "value": metrics["elbow_balance"],
                "unit": "px",
                "status": _status_from_value(metrics["elbow_balance"], 25.0, 40.0),
                "reason": "상체 및 팔 정렬의 비대칭 여부를 확인합니다.",
                "improvement": "양쪽 팔의 위치를 비슷한 높이로 맞추고 어깨 힘을 빼세요.",
            },
            "ankle_balance": {
                "label": "좌우 발목 높이 차이",
                "value": metrics["ankle_balance"],
                "unit": "px",
                "status": _status_from_value(metrics["ankle_balance"], 25.0, 40.0),
                "reason": "하체 지지 안정성과 좌우 균형을 확인합니다.",
                "improvement": "양발을 평행하게 두고 발목이 흔들리지 않게 바닥을 고르게 딛어 주세요.",
            },
            "forward_head_shift": {
                "label": "목-어깨 수평 정렬 오차",
                "value": metrics["forward_head_shift"],
                "unit": "px",
                "status": _status_from_value(metrics["forward_head_shift"], 28.0, 45.0),
                "reason": "머리 중심과 어깨 중심의 수평 정렬을 확인합니다.",
                "improvement": "턱을 가볍게 당기고 귀와 어깨가 수직선에 가깝도록 자세를 조정하세요.",
            },
        }
    else:
        item_results = {
            "forward_head_shift": {
                "label": "목-어깨 수평 정렬 오차",
                "value": metrics["forward_head_shift"],
                "unit": "px",
                "status": _status_from_value(metrics["forward_head_shift"], 24.0, 40.0),
                "reason": "앉은 자세에서 목과 어깨 중심의 정렬을 확인합니다.",
                "improvement": "의자 등받이에 기대지 말고 턱을 당겨 목을 길게 유지해 주세요.",
            },
            "body_lean": {
                "label": "상체 기울기",
                "value": metrics["body_lean"],
                "unit": "°",
                "status": _status_from_value(metrics["body_lean"], 10.0, 18.0),
                "reason": "앉은 자세에서 척추 축이 한쪽으로 기울어졌는지 평가합니다.",
                "improvement": "엉덩이를 의자 깊숙이 넣고 양쪽 좌골에 체중을 고르게 두세요.",
            },
            "pelvis_tilt": {
                "label": "골반-허리 정렬 기울기",
                "value": metrics["pelvis_tilt"],
                "unit": "°",
                "status": _status_from_value(metrics["pelvis_tilt"], 12.0, 20.0),
                "reason": "앉은 상태의 골반 중립 및 허리 정렬을 확인합니다.",
                "improvement": "골반을 세우고 허리 과신전/과굴곡을 피하세요.",
            },
            "shoulder_balance": {
                "label": "좌우 어깨 높이 차이",
                "value": metrics["shoulder_balance"],
                "unit": "px",
                "status": _status_from_value(metrics["shoulder_balance"], 20.0, 35.0),
                "reason": "앉은 자세에서 어깨 수평 균형을 평가합니다.",
                "improvement": "책상이나 화면 중심을 몸 중앙에 맞추고 양쪽 어깨 높이를 맞추세요.",
            },
            "hip_balance": {
                "label": "좌우 골반 높이 차이",
                "value": metrics["hip_balance"],
                "unit": "px",
                "status": _status_from_value(metrics["hip_balance"], 20.0, 35.0),
                "reason": "앉은 자세에서 골반 좌우 균형을 평가합니다.",
                "improvement": "양발을 바닥에 평평하게 두고 엉덩이 체중을 좌우 균형 있게 분산하세요.",
            },
        }

    item_keys_by_type = {
        "서 있는 자세 분석": set(item_results.keys()),
        "앉아 있는 자세 분석": set(item_results.keys()),
    }
    allowed_keys = item_keys_by_type.get(posture_mode, set(item_results.keys()))
    item_results = {key: value for key, value in item_results.items() if key in allowed_keys}
    metrics["item_results"] = item_results
    for metric in item_results.values():
        if metric["status"] == "개선 필요":
            metrics["issues"].append(f"{metric['label']} 지표가 크게 벗어났습니다.")
        elif metric["status"] == "주의":
            metrics["cautions"].append(f"{metric['label']} 지표를 주의해서 확인해 주세요.")

    if posture_mode == "서 있는 자세 분석" and (metrics["right_knee_angle"] is None or metrics["left_knee_angle"] is None):
        metrics["cautions"].append("서 있는 자세에서는 무릎과 발목이 모두 보이도록 촬영해 주세요.")
    if posture_mode == "앉아 있는 자세 분석" and not (left_ear and right_ear):
        metrics["cautions"].append("앉은 자세에서는 얼굴/귀가 보여야 목-어깨 정렬을 평가할 수 있습니다.")
    if len(usable) < len(required):
        metrics["cautions"].append("신체가 화면에서 잘리지 않도록 위치를 조정하면 분석 정확도가 올라갑니다.")
    metrics["upper_status"] = _summarize_status(
        [
            item_results.get("shoulder_balance", {}).get("status", "분석 불가"),
            item_results.get("body_lean", {}).get("status", "분석 불가"),
            item_results.get("elbow_balance", {}).get("status", "분석 불가"),
            item_results.get("forward_head_shift", {}).get("status", "분석 불가"),
            item_results.get("trunk_forward_tilt", {}).get("status", "분석 불가"),
        ]
    )
    metrics["lower_status"] = _summarize_status(
        [
            item_results.get("hip_balance", {}).get("status", "분석 불가"),
            item_results.get("knee_balance", {}).get("status", "분석 불가"),
            item_results.get("ankle_balance", {}).get("status", "분석 불가"),
            item_results.get("pelvis_tilt", {}).get("status", "분석 불가"),
            item_results.get("knee_ankle_alignment", {}).get("status", "분석 불가"),
        ]
    )
    metrics["balance_status"] = _summarize_status(
        [
            item_results.get("body_lean", {}).get("status", "분석 불가"),
            item_results.get("trunk_forward_tilt", {}).get("status", "분석 불가"),
            item_results.get("pelvis_tilt", {}).get("status", "분석 불가"),
        ]
    )
    metrics["asymmetry_status"] = _summarize_status(
        [
            item_results.get("shoulder_balance", {}).get("status", "분석 불가"),
            item_results.get("hip_balance", {}).get("status", "분석 불가"),
            item_results.get("knee_balance", {}).get("status", "분석 불가"),
            item_results.get("ankle_balance", {}).get("status", "분석 불가"),
        ]
    )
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
        latest_items: Dict[str, Dict[str, Any]] = snapshot.get("live_posture", {}).get("item_results", {}) if isinstance(snapshot.get("live_posture"), dict) else {}
        status_by_section: Dict[str, List[str]] = {"전신": [], "상체": [], "하체": []}
        for item_key, item_value in latest_items.items():
            status = str(item_value.get("status", "분석 불가"))
            if item_key in {"shoulder_balance", "body_lean", "neck_tilt", "elbow_balance", "forward_head_shift", "trunk_forward_tilt"}:
                status_by_section["상체"].append(status)
            if item_key in {"hip_balance", "knee_balance", "ankle_balance", "left_knee_angle", "right_knee_angle", "pelvis_tilt", "knee_ankle_alignment"}:
                status_by_section["하체"].append(status)
            status_by_section["전신"].append(status)

        section_status = {
            key: _summarize_status(value)
            for key, value in status_by_section.items()
        }
        asymmetry_status = _summarize_status(
            [
                latest_items.get("shoulder_balance", {}).get("status", "분석 불가"),
                latest_items.get("hip_balance", {}).get("status", "분석 불가"),
                latest_items.get("knee_balance", {}).get("status", "분석 불가"),
                latest_items.get("ankle_balance", {}).get("status", "분석 불가"),
            ]
        )
        balance_status = _summarize_status(
            [
                latest_items.get("body_lean", {}).get("status", "분석 불가"),
                latest_items.get("trunk_forward_tilt", {}).get("status", "분석 불가"),
                latest_items.get("pelvis_tilt", {}).get("status", "분석 불가"),
            ]
        )

        measured_items = []
        improvement_items = []
        for key, item in latest_items.items():
            value = item.get("value")
            measured = value is not None
            row = {
                "key": key,
                "label": item.get("label", key),
                "value": value,
                "unit": item.get("unit", ""),
                "status": item.get("status", "분석 불가" if not measured else "정상"),
                "reason": item.get("reason", ""),
                "improvement": item.get("improvement", ""),
                "measured": measured,
            }
            measured_items.append(row)
            if row["status"] in {"주의", "개선 필요"}:
                improvement_items.append(row)

        report = {
            "analysis_type": analysis_type,
            "view_angle": view_angle,
            "available": enough_samples,
            "confidence_percent": round(min(100.0, confidence * 100), 1),
            "sample_count": len(self.samples),
            "frame_count": int(snapshot.get("frame_count", 0)),
            "knee_angle": avg_metric("left_knee_angle") or avg_metric("right_knee_angle"),
            "left_knee_angle": avg_metric("left_knee_angle"),
            "right_knee_angle": avg_metric("right_knee_angle"),
            "trunk_tilt_deg": avg_metric("body_lean") or avg_metric("trunk_forward_tilt"),
            "trunk_alignment": avg_metric("trunk_alignment"),
            "shoulder_balance": avg_metric("shoulder_balance"),
            "hip_balance": avg_metric("hip_balance"),
            "knee_balance": avg_metric("knee_balance"),
            "posture_status": str(snapshot.get("status", "분석 대기")),
            "section_status": section_status,
            "balance_status": balance_status,
            "asymmetry_status": asymmetry_status,
            "item_results": measured_items,
            "improvement_items": improvement_items,
            "issues": sorted(self.issues),
            "cautions": sorted(self.cautions),
        }
        if not enough_samples:
            report["issues"] = [
                "분석 가능한 프레임이 부족합니다. 신체가 잘리지 않게 화면 중앙에서 조금 더 촬영해 주세요."
            ]
        if not enough_samples:
            report["overall_result"] = "분석 불가"
        elif any(item["status"] == "개선 필요" for item in improvement_items):
            report["overall_result"] = "개선 필요"
        elif any(item["status"] == "주의" for item in improvement_items):
            report["overall_result"] = "주의"
        else:
            report["overall_result"] = "정상"
        report["summary"] = (
            f"{analysis_type} 기준 분석 결과: "
            f"상체 {section_status.get('상체', '분석 불가')}, "
            f"하체 {section_status.get('하체', '분석 불가')}, "
            f"균형 {balance_status}, 비대칭 {asymmetry_status}"
        )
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
                str(report.get("analysis_type", "서 있는 자세 분석")),
                str(report.get("view_angle", "기본")),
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
    previous_items = {
        str(item.get("key")): item
        for item in previous.get("item_results", [])
        if isinstance(item, dict)
    }
    for item in current.get("item_results", []):
        if not isinstance(item, dict):
            continue
        key = str(item.get("key", ""))
        label = str(item.get("label", key))
        prev_item = previous_items.get(key)
        if not prev_item:
            continue
        before_status = str(prev_item.get("status", "분석 불가"))
        after_status = str(item.get("status", "분석 불가"))
        if before_status == after_status:
            comparison = "변화 없음"
        elif before_status == "개선 필요" and after_status in {"주의", "정상"}:
            comparison = "개선"
        elif before_status == "주의" and after_status == "정상":
            comparison = "개선"
        elif after_status == "개선 필요":
            comparison = "악화"
        else:
            comparison = "변화"
        comparisons.append(
            {
                "metric": f"{label} 상태",
                "comparison": comparison,
                "detail": f"{before_status} → {after_status}",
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
