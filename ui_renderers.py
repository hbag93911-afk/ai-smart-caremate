"""UI 렌더 함수들 - 새로운 메뉴 화면을 렌더링합니다."""

import threading
import time
import sqlite3
import html
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import streamlit as st
from workout_recommendation import WorkoutRecommender, UserProfile, ExerciseLibrary
from health_tracker import HealthTracker
from youtube_integration import YouTubeSearcher, VideoWatchTracker
from pose_detection import PoseDetector, PoseModelError
from posture_analysis import (
    PostureAnalysisAccumulator,
    analyze_joint_frame,
    compare_posture_reports,
    load_posture_history,
    save_personal_exercise_session,
    save_posture_analysis,
)
from exercise_records import EXERCISES, save_exercise_record
from squat_analysis import SquatAnalyzer
from workout_recommendation import save_recommendation_to_db
from urllib.parse import quote_plus

try:
    import cv2
    CV2_AVAILABLE = True
except ImportError:
    CV2_AVAILABLE = False
    cv2 = None

try:
    import av
    from streamlit_webrtc import WebRtcMode, webrtc_streamer
    WEBRTC_AVAILABLE = True
    WEBRTC_IMPORT_ERROR = ""
except ImportError as error:
    av = None
    WebRtcMode = None
    webrtc_streamer = None
    WEBRTC_AVAILABLE = False
    WEBRTC_IMPORT_ERROR = str(error)


class PostureVideoProcessor:
    def __init__(
        self,
        detector: PoseDetector,
        squat_analyzer: SquatAnalyzer,
        analysis_type: str,
        view_angle: str,
    ) -> None:
        self.detector = detector
        self.squat_analyzer = squat_analyzer
        self.analysis_type = analysis_type
        self.view_angle = view_angle
        self.analysis_accumulator = PostureAnalysisAccumulator()
        self._lock = threading.Lock()
        self._latest_snapshot: Dict[str, Any] = {
            "detected": False,
            "status": "관절 인식 대기",
            "squat_count": int(self.squat_analyzer.squat_count),
            "knee_angle": None,
            "trunk_tilt_deg": None,
            "depth_level": "대기",
            "view_tip": "",
            "error": "",
            "frame_count": 0,
            "last_frame_timestamp": None,
            "detector_ready": True,
            "callback_active": False,
            "frame_width": 0,
            "frame_height": 0,
            "live_posture": {},
        }

    def process_frame(self, frame):
        received_at = time.time()
        image = frame.to_ndarray(format="bgr24")
        timestamp_ms = int(time.time() * 1000)

        try:
            annotated, detected, joints = self.detector.detect_and_draw(image, timestamp_ms)
            snapshot: Dict[str, Any] = {
                "detected": bool(detected),
                "status": "관절 인식 대기",
                "squat_count": int(self.squat_analyzer.squat_count),
                "knee_angle": None,
                "trunk_tilt_deg": None,
                "depth_level": "대기",
                "view_tip": "",
                "error": "",
                "frame_count": 1,
                "last_frame_timestamp": received_at,
                "detector_ready": self.detector is not None,
                "callback_active": True,
                "frame_width": int(image.shape[1]),
                "frame_height": int(image.shape[0]),
            }

            if detected:
                live_posture = analyze_joint_frame(joints, self.analysis_type, self.view_angle)
                self.analysis_accumulator.add(live_posture)
                result = self.squat_analyzer.update(joints, timestamp_ms, True)
                status, view_tip = self._build_status(result)
                snapshot.update(
                    {
                        "status": status,
                        "squat_count": int(result.get("count", self.squat_analyzer.squat_count)),
                        "knee_angle": result.get("angle"),
                        "trunk_tilt_deg": result.get("trunk_tilt_deg"),
                        "depth_level": str(result.get("depth_level", "대기")),
                        "view_tip": view_tip,
                        "live_posture": live_posture,
                    }
                )
                self._draw_overlay(annotated, status, int(snapshot["squat_count"]))
            else:
                self._draw_overlay(annotated, "사람이 화면 안에 보이도록 위치를 조정해 주세요.", int(snapshot["squat_count"]))

            with self._lock:
                snapshot["frame_count"] = int(self._latest_snapshot.get("frame_count", 0)) + 1
                self._latest_snapshot = snapshot
            return av.VideoFrame.from_ndarray(annotated, format="bgr24")

        except Exception as error:
            error_message = str(error)
            with self._lock:
                self._latest_snapshot["frame_count"] = int(self._latest_snapshot.get("frame_count", 0)) + 1
                self._latest_snapshot["last_frame_timestamp"] = received_at
                self._latest_snapshot["callback_active"] = True
                self._latest_snapshot["frame_width"] = int(image.shape[1])
                self._latest_snapshot["frame_height"] = int(image.shape[0])
                self._latest_snapshot["error"] = error_message
                self._latest_snapshot["status"] = "분석 오류"

            error_frame = image.copy()
            if CV2_AVAILABLE:
                cv2.putText(
                    error_frame,
                    "Analysis error",
                    (12, 36),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.8,
                    (0, 0, 255),
                    2,
                    cv2.LINE_AA,
                )
            return av.VideoFrame.from_ndarray(error_frame, format="bgr24")

    def _build_status(self, squat_result: Dict[str, Any]) -> tuple:
        knee_angle = squat_result.get("angle")
        trunk_tilt = squat_result.get("trunk_tilt_deg")
        posture_status = str(squat_result.get("posture_status", "대기"))
        depth_level = str(squat_result.get("depth_level", "대기"))

        if self.analysis_type == "상체 자세":
            trunk_text = "-" if trunk_tilt is None else f"{float(trunk_tilt):.1f}°"
            status = f"상체 분석({self.view_angle}) | 상체 기울기 {trunk_text} | {posture_status}"
        elif self.analysis_type == "하체 자세":
            knee_text = "-" if knee_angle is None else f"{float(knee_angle):.1f}°"
            status = f"하체 분석({self.view_angle}) | 무릎 각도 {knee_text} | 깊이 {depth_level}"
        else:
            knee_text = "-" if knee_angle is None else f"{float(knee_angle):.1f}°"
            trunk_text = "-" if trunk_tilt is None else f"{float(trunk_tilt):.1f}°"
            status = f"전신 분석({self.view_angle}) | 무릎 {knee_text} | 상체 {trunk_text} | {posture_status}"

        if self.view_angle == "측면":
            tip = "측면 촬영: 한쪽 어깨-엉덩이-무릎-발목 라인이 보이도록 서 주세요."
        else:
            tip = "정면 촬영: 양쪽 어깨·엉덩이·무릎이 화면 안에 모두 보이도록 서 주세요."
        return status, tip

    @staticmethod
    def _draw_overlay(frame_bgr, status: str, squat_count: int) -> None:
        if not CV2_AVAILABLE:
            return
        cv2.rectangle(frame_bgr, (10, 10), (frame_bgr.shape[1] - 10, 86), (0, 0, 0), -1)
        cv2.putText(
            frame_bgr,
            status[:90],
            (16, 42),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.62,
            (255, 255, 255),
            2,
            cv2.LINE_AA,
        )
        cv2.putText(
            frame_bgr,
            f"Squat Count: {squat_count}",
            (16, 74),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.62,
            (0, 255, 255),
            2,
            cv2.LINE_AA,
        )

    def get_latest_snapshot(self) -> Dict[str, Any]:
        with self._lock:
            return dict(self._latest_snapshot)

    def build_analysis_report(self) -> Dict[str, Any]:
        snapshot = self.get_latest_snapshot()
        return self.analysis_accumulator.summarize(snapshot, self.analysis_type, self.view_angle)


@st.fragment(run_every="1s")
def render_posture_diagnostics(processor: PostureVideoProcessor, started_at: float, context) -> None:
    latest = processor.get_latest_snapshot()
    frame_count = int(latest.get("frame_count", 0))
    last_timestamp = latest.get("last_frame_timestamp")
    playing = bool(getattr(context.state, "playing", False))
    signalling = bool(getattr(context.state, "signalling", False))
    elapsed = max(0.0, time.time() - started_at)

    status_col, frame_col, time_col, model_col = st.columns(4)
    with status_col:
        connection_status = "재생 중" if playing else ("연결 중" if signalling else "대기 중")
        st.metric("WebRTC 연결", connection_status)
    with frame_col:
        st.metric("수신 프레임", f"{frame_count}개")
    with time_col:
        if isinstance(last_timestamp, (int, float)):
            last_text = datetime.fromtimestamp(float(last_timestamp)).strftime("%H:%M:%S")
        else:
            last_text = "-"
        st.metric("마지막 프레임", last_text)
    with model_col:
        st.metric("MediaPipe", "전달됨" if latest.get("detector_ready") else "준비 안 됨")

    resolution = (
        f"{int(latest.get('frame_width', 0))}x{int(latest.get('frame_height', 0))}"
        if frame_count
        else "-"
    )
    st.caption(f"콜백 상태: {'프레임 수신 중' if latest.get('callback_active') else '아직 콜백 미호출'} | 영상 해상도: {resolution}")

    processing_error = str(latest.get("error", "")).strip()
    if processing_error:
        st.error(
            "영상 프레임은 수신했지만 MediaPipe 처리 중 오류가 발생했습니다.\n\n"
            f"원인: {processing_error}"
        )
    elif frame_count > 0:
        if latest.get("detected"):
            st.success("실제 웹캠 프레임 수신 및 관절 인식에 성공했습니다.")
        else:
            st.info("영상 프레임은 정상 수신 중입니다. 사람의 전신이 화면 안에 보이도록 위치를 조정해 주세요.")
    elif playing and elapsed >= 8:
        st.error(
            "WebRTC는 재생 상태지만 영상 콜백에 프레임이 도착하지 않습니다. "
            "카메라 스트림 초기화 실패, 브라우저 장치 오류 또는 다른 앱 점유 여부를 확인해 주세요."
        )
    elif not playing and elapsed >= 15:
        st.error(
            "15초 동안 웹캠 연결이 완료되지 않았습니다. 아래 중 하나를 확인해 주세요.\n\n"
            "1. 브라우저 주소창의 카메라 권한이 '허용'인지\n"
            "2. Teams, Zoom, 카메라 앱이 웹캠을 점유하지 않는지\n"
            "3. 운영체제 설정에서 브라우저의 카메라 접근이 허용됐는지\n"
            "4. WebRTC 영상 영역의 장치 선택 목록에서 다른 카메라를 선택했는지"
        )
    elif signalling:
        st.info("브라우저와 카메라 연결을 협상하는 중입니다. 잠시 기다려 주세요.")
    else:
        st.warning("브라우저 카메라 권한 팝업을 허용한 뒤 영상 영역의 START 버튼이 재생 상태인지 확인해 주세요.")

    if latest.get("detected"):
        col_m1, col_m2, col_m3, col_m4 = st.columns(4)
        with col_m1:
            st.metric("스쿼트 횟수", int(latest.get("squat_count", 0)))
        with col_m2:
            knee = latest.get("knee_angle")
            st.metric("무릎 각도", "-" if knee is None else f"{float(knee):.1f}°")
        with col_m3:
            trunk = latest.get("trunk_tilt_deg")
            st.metric("상체 기울기", "-" if trunk is None else f"{float(trunk):.1f}°")
        with col_m4:
            st.metric("깊이", str(latest.get("depth_level", "대기")))

        st.info(str(latest.get("status", "분석 중")))
        tip = str(latest.get("view_tip", "")).strip()
        if tip:
            st.caption(f"💡 {tip}")


def render_posture_report(report: Dict[str, Any]) -> None:
    st.markdown("### 📋 개인 자세 분석 결과")
    if not report:
        st.info("아직 저장된 분석 결과가 없습니다.")
        return

    metric_cols = st.columns(4)
    with metric_cols[0]:
        st.metric("전체 결과", str(report.get("overall_result", "분석 불가")))
    with metric_cols[1]:
        st.metric("분석 신뢰도", f"{float(report.get('confidence_percent', 0)):.1f}%")
    with metric_cols[2]:
        st.metric("유효 샘플", int(report.get("sample_count", 0)))
    with metric_cols[3]:
        st.metric("스쿼트 감지", f"{int(report.get('squat_count', 0))}회")

    st.markdown(
        f"**촬영:** {report.get('analysis_type', '분석 불가')} / {report.get('view_angle', '분석 불가')}"
    )
    detail_rows = [
        ("왼쪽 무릎 각도", report.get("left_knee_angle"), "°"),
        ("오른쪽 무릎 각도", report.get("right_knee_angle"), "°"),
        ("상체 기울기", report.get("trunk_tilt_deg"), "°"),
        ("어깨 좌우 높이 차이", report.get("shoulder_balance"), "px"),
        ("골반 좌우 높이 차이", report.get("hip_balance"), "px"),
        ("무릎 좌우 높이 차이", report.get("knee_balance"), "px"),
    ]
    for label, value, unit in detail_rows:
        if value is None:
            st.write(f"- {label}: **분석 불가**")
        else:
            st.write(f"- {label}: **{float(value):.1f}{unit}**")

    issues = report.get("issues", [])
    if issues:
        st.warning("개선이 필요한 항목")
        for issue in issues:
            st.write(f"- {issue}")
    else:
        st.success("이번 측정에서 명확한 개선 항목이 발견되지 않았습니다.")

    cautions = report.get("cautions", [])
    if cautions:
        st.info("주의사항")
        for caution in cautions:
            st.write(f"- {caution}")


def render_posture_history(user_id: str) -> List[Dict[str, Any]]:
    history = load_posture_history(user_id, limit=20)
    if not history:
        st.info("아직 저장된 자세 분석 기록이 없습니다.")
        return []

    st.markdown("### 📈 개인 자세 변화")
    chart_rows = [
        {
            "분석일": item["analysis_date"][:16],
            "신뢰도": float(item["report"].get("confidence_percent", 0)),
        }
        for item in reversed(history)
        if item["report"].get("confidence_percent") is not None
    ]
    if chart_rows:
        st.line_chart(chart_rows, x="분석일", y="신뢰도", height=240)

    with st.expander("이전 자세 분석 기록", expanded=False):
        for item in history:
            st.markdown(f"**{item['analysis_date']} · {item['analysis_type']} · {item['view_angle']}**")
            st.write(
                f"- 결과: {item['report'].get('overall_result', '분석 불가')} / "
                f"신뢰도: {float(item['report'].get('confidence_percent', 0)):.1f}%"
            )

    if len(history) >= 2:
        st.markdown("#### 최근 분석 비교")
        latest_report = history[0]["report"]
        previous_report = history[1]["report"]
        for comparison in compare_posture_reports(previous_report, latest_report):
            st.write(f"- **{comparison['metric']}**: {comparison['comparison']} ({comparison['detail']})")
    return history


def render_posture_analysis(model_path: Optional[Path] = None) -> None:
    """AI 카메라 자세 분석 화면을 렌더링합니다."""
    if model_path is None:
        app_dir = Path(__file__).resolve().parent
        model_path = (app_dir / "pose_landmarker_lite.task").resolve()
    else:
        model_path = Path(model_path).resolve()

    st.title("🎥 AI 카메라 자세 분석")
    st.subheader("브라우저 웹캠으로 실시간 자세를 분석합니다")

    st.markdown("""
    이 메뉴에서는:
    - 브라우저 권한 요청 후 웹캠을 실행합니다
    - MediaPipe 기반으로 신체 관절을 실시간 인식합니다
    - 전신/상체/하체 및 정면/측면 분석을 제공합니다
    - 스쿼트 동작(무릎·허리·엉덩이)을 분석합니다
    """)

    col1, col2 = st.columns(2)

    with col1:
        analysis_type = st.radio("분석 종류", ["전신 자세", "상체 자세", "하체 자세"], key="analysis_type")

    with col2:
        view_angle = st.radio("촬영 각도", ["정면", "측면"], key="view_angle")

    posture_state_defaults = {
        "pose_detector": None,
        "pose_detector_model_path": "",
        "posture_video_processor": None,
        "posture_processor_config": "",
        "posture_stream_started_at": 0.0,
        "posture_camera_active": False,
        "posture_camera_error": "",
        "latest_posture_analysis": None,
        "user_id": "default-user",
    }
    for state_name, default_value in posture_state_defaults.items():
        if state_name not in st.session_state:
            st.session_state[state_name] = default_value
    if "squat_analyzer" not in st.session_state:
        st.session_state["squat_analyzer"] = SquatAnalyzer()

    user_id = st.text_input("사용자 ID", value=str(st.session_state.get("user_id", "default-user")), key="camera_user_id")
    st.session_state["user_id"] = user_id.strip() or "default-user"

    control_col1, control_col2 = st.columns(2)
    with control_col1:
        if st.button(
            "🎬 카메라 시작",
            key="start_posture_camera",
            use_container_width=True,
            disabled=bool(st.session_state.get("posture_camera_active", False)),
        ):
            st.session_state["posture_camera_active"] = True
            st.session_state["posture_camera_error"] = ""
            st.session_state["posture_stream_started_at"] = time.time()
            st.session_state["posture_video_processor"] = None
            st.session_state["posture_processor_config"] = ""
            st.session_state["squat_analyzer"].reset()
            st.rerun()
    with control_col2:
        if st.button(
            "🛑 카메라 종료",
            key="stop_posture_camera",
            use_container_width=True,
            disabled=not bool(st.session_state.get("posture_camera_active", False)),
        ):
            processor = st.session_state.get("posture_video_processor")
            if isinstance(processor, PostureVideoProcessor):
                report = processor.build_analysis_report()
                try:
                    report["id"] = save_posture_analysis(st.session_state["user_id"], report)
                    st.session_state["latest_posture_analysis"] = report
                    if int(report.get("squat_count", 0)) > 0:
                        elapsed = max(
                            0.0,
                            time.time() - float(st.session_state.get("posture_stream_started_at", time.time())),
                        )
                        save_exercise_record(
                            st.session_state["user_id"],
                            "스쿼트",
                            duration_seconds=elapsed,
                            repetitions=int(report.get("squat_count", 0)),
                            posture_accuracy=float(report.get("confidence_percent", 0)),
                            notes=f"AI 카메라 자세 분석 #{report['id']}",
                            source_type="posture_analysis",
                            source_id=int(report["id"]),
                        )
                except (RuntimeError, OSError, sqlite3.Error) as error:
                    st.session_state["posture_camera_error"] = f"자세 분석 기록 저장 실패: {error}"
            st.session_state["posture_camera_active"] = False
            st.session_state["posture_stream_started_at"] = 0.0
            st.rerun()

    camera_error = st.session_state.get("posture_camera_error", "")
    if camera_error:
        st.error(camera_error)

    if not WEBRTC_AVAILABLE:
        st.error(
            "streamlit-webrtc를 불러오지 못했습니다. "
            f"오류: {WEBRTC_IMPORT_ERROR}\n\n"
            "다음 명령으로 설치 후 다시 실행해 주세요:\n"
            "pip install streamlit-webrtc av"
        )
        return

    if not CV2_AVAILABLE:
        st.error("OpenCV(cv2)를 불러오지 못했습니다. 카메라 분석 기능을 사용할 수 없습니다.")
        return

    if st.session_state.get("posture_camera_active", False):
        try:
            detector = st.session_state.get("pose_detector")
            if detector is None or st.session_state.get("pose_detector_model_path") != str(model_path):
                detector = PoseDetector(model_path=model_path)
                st.session_state["pose_detector"] = detector
                st.session_state["pose_detector_model_path"] = str(model_path)
        except (FileNotFoundError, ImportError, PoseModelError, RuntimeError) as error:
            error_message = (
                "카메라 AI 모델을 준비하지 못했습니다.\n\n"
                f"{error}"
            )
            st.session_state["posture_camera_error"] = error_message
            st.error(error_message)
            st.session_state["posture_camera_active"] = False
            return

        # WebRTC factory는 별도 스레드에서 호출될 수 있으므로 Streamlit
        # session_state를 닫힌 함수 안에서 읽지 않고 객체를 지역 변수로 전달합니다.
        squat_analyzer = st.session_state.get("squat_analyzer")
        if not isinstance(squat_analyzer, SquatAnalyzer):
            squat_analyzer = SquatAnalyzer()
            st.session_state["squat_analyzer"] = squat_analyzer

        processor_config = f"{model_path}|{analysis_type}|{view_angle}"
        processor = st.session_state.get("posture_video_processor")
        if (
            not isinstance(processor, PostureVideoProcessor)
            or st.session_state.get("posture_processor_config") != processor_config
        ):
            processor = PostureVideoProcessor(
                detector=detector,
                squat_analyzer=squat_analyzer,
                analysis_type=analysis_type,
                view_angle=view_angle,
            )
            st.session_state["posture_video_processor"] = processor
            st.session_state["posture_processor_config"] = processor_config

        rtc_config = {"iceServers": [{"urls": ["stun:stun.l.google.com:19302"]}]}
        translations = {
            "start": "카메라 시작",
            "stop": "스트림 중지",
            "select_device": "카메라 장치 선택",
            "device_ask_permission": "브라우저 카메라 권한을 허용해 주세요.",
            "device_not_available": "사용 가능한 카메라 장치가 없습니다. 다른 카메라를 선택하거나 웹캠 연결을 확인해 주세요.",
            "device_access_denied": "카메라 권한이 거부되었습니다. 브라우저 주소창에서 카메라 권한을 허용한 뒤 다시 시작해 주세요.",
            "select_camera": "카메라 선택",
            "turn_camera_on": "카메라 켜기",
            "turn_camera_off": "카메라 끄기",
        }
        ctx = webrtc_streamer(
            key="posture-analysis-webrtc",
            mode=WebRtcMode.SENDRECV,
            rtc_configuration=rtc_config,
            media_stream_constraints={
                "video": {
                    "width": {"ideal": 1280},
                    "height": {"ideal": 720},
                    "frameRate": {"ideal": 30},
                },
                "audio": False,
            },
            video_frame_callback=processor.process_frame,
            async_processing=False,
            desired_playing_state=True,
            sendback_video=True,
            media_toggle_controls=True,
            video_html_attrs={"autoPlay": True, "playsInline": True, "muted": True, "controls": False},
            translations=translations,
        )

        st.info("여러 카메라가 있으면 위 영상 영역의 카메라 장치 선택 목록에서 원하는 장치를 고를 수 있습니다.")
        render_posture_diagnostics(
            processor,
            float(st.session_state.get("posture_stream_started_at", time.time())),
            ctx,
        )
    else:
        st.info("카메라가 꺼져 있습니다. [🎬 카메라 시작] 버튼을 누르면 브라우저가 카메라 권한을 요청합니다.")

    latest_report = st.session_state.get("latest_posture_analysis")
    if latest_report:
        render_posture_report(latest_report)
        if st.button("🤖 이 분석으로 맞춤 운동 추천 보기", key="go_to_posture_recommendations", use_container_width=True):
            st.session_state["current_menu"] = "🤖 AI 맞춤 운동 추천"
            st.session_state["show_recommendations"] = True
            st.session_state["recommendation_posture_source"] = latest_report
            st.rerun()

    render_posture_history(st.session_state["user_id"])

    st.markdown("---")
    st.info("💡 팁: 밝은 환경에서 카메라와 1~2m 거리 유지, 전신이 화면에 보이도록 촬영해 주세요.")


def render_posture_analysis_legacy() -> None:
    """기존 자세 분석 함수 (호환성 유지)"""
    # 기존 render_pose_page() 로직을 여기에 넣음
    pass


def render_workout_recommendations() -> None:
    """AI 맞춤 운동 추천 화면을 렌더링합니다."""
    st.title("🤖 AI 맞춤 운동 추천")
    st.subheader("카메라 자세 분석과 운동 경험을 결합한 개인 프로그램")

    recommender: WorkoutRecommender = st.session_state.workout_recommender
    user_profile: UserProfile = st.session_state.user_profile
    user_id = st.text_input(
        "사용자 ID",
        value=str(st.session_state.get("user_id", "default-user")),
        key="recommendation_user_id",
    ).strip() or "default-user"
    st.session_state["user_id"] = user_id
    focused_default = st.session_state.get("dashboard_exercise", EXERCISES[0])
    focused_exercise = st.selectbox(
        "추천 중점 운동",
        EXERCISES,
        index=EXERCISES.index(focused_default) if focused_default in EXERCISES else 0,
        key="focused_recommendation_exercise",
        help="홈 대시보드에서 선택한 운동을 기본값으로 사용합니다.",
    )
    st.session_state["dashboard_exercise"] = focused_exercise

    latest_history = load_posture_history(user_id, limit=2)
    posture_report = st.session_state.get("recommendation_posture_source")
    if not isinstance(posture_report, dict):
        posture_report = latest_history[0]["report"] if latest_history else st.session_state.get("latest_posture_analysis")
    if posture_report:
        st.info(
            f"최근 카메라 분석 연결됨: {posture_report.get('analysis_type', '자세')} / "
            f"{posture_report.get('view_angle', '촬영 각도')} / "
            f"신뢰도 {float(posture_report.get('confidence_percent', 0)):.1f}%"
        )
        if not bool(posture_report.get("available", False)):
            st.warning("최근 분석은 프레임이 부족해 '분석 불가' 항목이 포함될 수 있으며, 추천은 프로필만으로 보수적으로 생성됩니다.")
    else:
        st.warning("카메라 자세 분석 기록이 없습니다. 프로필 기반 추천을 먼저 제공하고, 자세 촬영 후 더 정밀하게 갱신할 수 있습니다.")

    with st.expander("👤 개인 프로필 설정", expanded=True):
        col1, col2 = st.columns(2)

        with col1:
            fitness_level = st.selectbox(
                "현재 체력 수준",
                ["초보자", "중급자", "고급자"],
                key="fitness_level"
            )
            user_profile.set_fitness_level(fitness_level)

        with col2:
            available_time = st.slider(
                "하루 운동 가능 시간 (분)",
                5, 120, user_profile.available_time_minutes,
                key="available_time"
            )
            user_profile.available_time_minutes = available_time

        st.markdown("---")

        # 운동 목표 선택
        goal_options = [
            "자세 개선",
            "유연성 향상",
            "근력 강화",
            "균형 감각 향상",
            "기초 체력 향상",
            "전신 건강 관리",
        ]
        goals = st.multiselect(
            "운동 목표",
            goal_options,
            default=[goal for goal in user_profile.goals if goal in goal_options],
            key="exercise_goals"
        )
        user_profile.goals = goals

        # 신체적 제한사항
        limitations = st.multiselect(
            "신체적 제한사항 (해당하는 항목 선택)",
            ["무릎", "허리", "어깨", "목", "팔목", "발목"],
            default=user_profile.physical_limitations if user_profile.physical_limitations else [],
            key="physical_limitations"
        )
        user_profile.physical_limitations = limitations

    st.markdown("---")

    if st.button("📷 자세부터 다시 촬영", key="recommendation_reanalyze"):
        st.session_state["current_menu"] = "🎥 AI 카메라 자세 분석"
        st.session_state["show_recommendations"] = False
        st.session_state["recommendation_posture_source"] = None
        st.rerun()

    if st.button("✨ 운동 추천받기", key="get_recommendations"):
        squat_performance = None
        if st.session_state.get("workout_history"):
            latest_squat = st.session_state["workout_history"][0]
            squat_performance = {
                "count": latest_squat.get("count", 0),
                "average_score": latest_squat.get("accuracy", 0),
            }
        walk_performance = None
        if st.session_state.get("walk_history"):
            latest_walk = st.session_state["walk_history"][0]
            walk_performance = {"steps": latest_walk.get("steps", 0)}

        recommendations = recommender.get_recommended_exercises(
            user_profile,
            squat_performance=squat_performance,
            walk_performance=walk_performance,
            posture_performance=posture_report if posture_report and posture_report.get("available") else None,
            limit=5,
        )
        focused_library_name = {
            "팔 굽혀 펴기": "팔 굽혀펴기",
            "상체 근력 운동": "상체 근력",
            "하체 근력 운동": "하체 근력",
        }.get(focused_exercise, focused_exercise)
        recommendations.sort(
            key=lambda item: item["exercise"].name != focused_library_name
        )
        st.session_state["current_recommendations"] = recommendations
        st.session_state["show_recommendations"] = True
        source_posture_id = int(posture_report["id"]) if posture_report and posture_report.get("id") else None
        for recommendation in recommendations:
            save_recommendation_to_db(
                recommendation["exercise"].name,
                recommendation["reason"],
                recommendation["difficulty"],
                recommendation["minutes"],
                user_id=user_id,
                source_posture_id=source_posture_id,
            )
        st.success("자세 분석과 개인 목표를 반영한 운동 프로그램을 생성하고 기록했습니다.")

    if st.session_state.get("show_recommendations", False):
        st.markdown("### 개인별 운동 프로그램")
        recommendations = st.session_state.get("current_recommendations", [])
        if not recommendations:
            recommendations = recommender.get_recommended_exercises(
                user_profile,
                posture_performance=posture_report if posture_report and posture_report.get("available") else None,
                limit=5,
            )
            st.session_state["current_recommendations"] = recommendations

        if recommendations:
            total_minutes = sum(int(rec.get("minutes", 0)) for rec in recommendations)
            st.success(
                f"{user_profile.fitness_level} · 총 {len(recommendations)}개 운동 · "
                f"예상 {total_minutes}분 (하루 목표 {user_profile.available_time_minutes}분)"
            )
            for idx, rec in enumerate(recommendations, 1):
                with st.container():
                    col1, col2 = st.columns([2, 1])

                    with col1:
                        st.markdown(f"**{idx}. {rec['exercise'].name}**")
                        st.markdown(f"**추천 이유:** {rec['reason']}")
                        st.markdown(f"**설명:** {rec['exercise'].description}")
                        st.markdown(f"**효과:** {rec['benefits']}")
                        st.markdown(f"**목표 부위:** {', '.join(rec['exercise'].target_areas)}")
                        st.markdown(f"**방법 및 순서:**")
                        for step_no, step in enumerate(rec.get("sequence", []), 1):
                            st.write(f"{step_no}. {step}")
                        st.markdown(f"**주의사항:** {rec['exercise'].precautions}")

                    with col2:
                        st.markdown(f"**난이도:** {rec['difficulty']}")
                        st.markdown(f"**소요 시간:** {rec['duration']}")
                        st.markdown(f"**프로그램:** {rec.get('sets', 2)}세트 × {rec.get('repetitions', '10회')}")
                        video_query = quote_plus(" ".join(rec["exercise"].video_keywords[:2]))
                        st.link_button("📺 시범 영상 찾기", f"https://www.youtube.com/results?search_query={video_query}")
                        if st.button("🎬 이 운동 시작", key=f"start_rec_{idx}"):
                            st.session_state.current_menu = "💪 실시간 AI 운동 코칭"
                            st.session_state.selected_exercise = rec['exercise'].name
                            st.rerun()

                    with st.expander(f"'{rec['exercise'].name}' 운동 수행 기록", expanded=False):
                        repetitions = st.number_input(
                            "반복 횟수",
                            min_value=0,
                            max_value=500,
                            value=0,
                            key=f"record_reps_{idx}",
                        )
                        minutes = st.number_input(
                            "운동 시간(분)",
                            min_value=0.0,
                            max_value=240.0,
                            value=float(rec.get("minutes", 10)),
                            step=1.0,
                            key=f"record_minutes_{idx}",
                        )
                        if st.button("💾 수행 기록 저장", key=f"save_exercise_{idx}"):
                            save_personal_exercise_session(
                                user_id,
                                rec["exercise"].name,
                                int(repetitions),
                                int(rec.get("sets", 2)),
                                float(minutes),
                                notes="자세 분석 기반 추천 운동",
                            )
                            st.success("운동 수행 기록을 저장했습니다. 다음 자세 분석에서 변화가 비교됩니다.")
                    st.markdown("---")
        else:
            st.warning("현재 프로필에 맞는 추천 운동이 없습니다.")


def render_exercise_browse() -> None:
    """운동 종류별 탐색 화면을 렌더링합니다."""
    st.title("📚 운동 종류별 탐색")
    st.subheader("원하는 운동을 카테고리별로 탐색합니다")

    library = ExerciseLibrary()
    categories = set(ex.category for ex in library.get_all_exercises())

    selected_category = st.selectbox("운동 카테고리 선택", sorted(categories), key="category_select")

    if selected_category:
        exercises = library.get_exercises_by_category(selected_category)

        st.markdown(f"### {selected_category} 운동 목록")

        for exercise in exercises:
            with st.container():
                col1, col2 = st.columns([2, 1])

                with col1:
                    st.markdown(f"**{exercise.name}**")
                    st.markdown(f"{exercise.description}")
                    st.markdown(f"**효과:** {exercise.benefits}")
                    st.markdown(f"**목표 부위:** {', '.join(exercise.target_areas)}")
                    st.markdown(f"**주의사항:** {exercise.precautions}")

                with col2:
                    st.markdown(f"**난이도:** {exercise.difficulty}")
                    st.markdown(f"**소요 시간:** {exercise.duration_range}")
                    if st.button("▶️ 시작", key=f"browse_start_{exercise.name}"):
                        st.session_state.current_menu = "💪 실시간 AI 운동 코칭"
                        st.session_state.selected_exercise = exercise.name
                        st.rerun()

                st.markdown("---")


def render_youtube_videos() -> None:
    """유튜브 운동 영상 화면을 렌더링합니다."""
    st.title("📹 유튜브 운동 영상")
    st.subheader("운동별 유튜브 영상을 검색하고 시청합니다")

    searcher: YouTubeSearcher = st.session_state.youtube_searcher
    tracker: VideoWatchTracker = st.session_state.video_tracker

    # 운동 선택
    library = ExerciseLibrary()
    all_exercises = EXERCISES

    col1, col2, col3 = st.columns(3)

    with col1:
        selected_exercise = st.selectbox("운동 선택", all_exercises, key="youtube_exercise_select")

    with col2:
        difficulty_filter = st.selectbox(
            "난이도 필터",
            ["모두", "초보자", "중급자", "고급자"],
            key="youtube_difficulty"
        )
    
    with col3:
        playback_method = st.selectbox(
            "재생 방식",
            ["앱 내 임베드", "유튜브 열기"],
            key="youtube_playback_method",
            help="앱 내에서 재생되지 않으면 '유튜브 열기'를 선택하세요"
        )

    st.markdown(
        """
        <style>
        .youtube-card {
            border: 1px solid #d7e7f8;
            border-radius: 14px;
            background: rgba(255, 255, 255, 0.92);
            padding: 12px;
            margin-bottom: 12px;
            box-shadow: 0 2px 8px rgba(31, 78, 121, 0.08);
        }
        .youtube-card a { color: #1557a0; text-decoration: none; }
        .youtube-card img {
            width: 100%;
            max-height: 240px;
            object-fit: cover;
            border-radius: 10px;
        }
        .youtube-card-title { font-size: 1rem; font-weight: 700; margin: 10px 0 6px; }
        @media (max-width: 768px) {
            .youtube-card { padding: 10px; }
            .youtube-card img { max-height: 190px; }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    if selected_exercise:
        st.markdown(f"### {selected_exercise} 관련 영상")
        
        # 운동 정보 표시
        exercise_info = library.get_exercise(selected_exercise)
        if exercise_info:
            st.info(f"**{selected_exercise}** - {exercise_info.description}")

        # 영상 검색
        difficulty_param = None if difficulty_filter == "모두" else difficulty_filter
        try:
            videos = searcher.search_videos(selected_exercise, difficulty_param, limit=6)
        except Exception as error:
            videos = []
            st.error(f"영상 목록을 불러오지 못했습니다. 유튜브 검색 바로가기를 사용해 주세요. 원인: {error}")

        if st.session_state.get("selected_video_exercise") != selected_exercise:
            st.session_state["selected_video"] = None
            st.session_state["selected_video_exercise"] = selected_exercise

        if not videos:
            st.warning(
                f"{selected_exercise} / {difficulty_filter}에 표시할 검증된 영상이 없습니다. "
                "아래 검색에서 현재 재생 가능한 영상을 확인할 수 있습니다."
            )
            st.link_button(
                f"🔎 유튜브에서 {selected_exercise} 시범영상 검색",
                searcher.search_fallback_url(selected_exercise),
                use_container_width=True,
            )
        else:
            # 재생 가능한 영상과 불가능한 영상 분류
            playable_videos = [v for v in videos if v.get("is_playable", True)]
            unavailable_videos = [v for v in videos if not v.get("is_playable", True)]

            st.markdown(f"**찾은 영상:** {len(playable_videos)}개 (재생 가능) | {len(unavailable_videos)}개 (재생 불가)")

            # 영상 그리드로 표시
            cols = st.columns(2)
            for idx, video in enumerate(playable_videos):
                with cols[idx % 2]:
                    video_url = video.get("url") or searcher.search_fallback_url(selected_exercise)
                    thumbnail_url = video.get("thumbnail_url", "")
                    safe_title = html.escape(str(video.get("title", "제목 없음")), quote=True)
                    safe_url = html.escape(str(video_url), quote=True)
                    safe_thumbnail = html.escape(str(thumbnail_url), quote=True)
                    st.markdown(
                        f"""
                        <div class="youtube-card">
                            <a href="{safe_url}" target="_blank" rel="noopener noreferrer">
                                <img src="{safe_thumbnail}" alt="{safe_title}">
                                <div class="youtube-card-title">{safe_title}</div>
                            </a>
                        </div>
                        """,
                        unsafe_allow_html=True,
                    )
                    st.markdown(f"**채널:** {video.get('channel', '채널 정보 없음')}")
                    
                    # duration_text가 없으면 duration_seconds에서 계산
                    duration_text = video.get('duration_text')
                    if not duration_text and video.get('duration_seconds'):
                        mins = video['duration_seconds'] // 60
                        secs = video['duration_seconds'] % 60
                        duration_text = f"{mins}:{secs:02d}"
                    
                    duration_display = duration_text if duration_text else "정보 없음"
                    st.markdown(f"**길이:** {duration_display} | **난이도:** {video.get('difficulty', '정보 없음')}")

                    if video.get("description"):
                        st.caption(str(video["description"]))

                    col_play, col_external = st.columns(2)
                    with col_play:
                        video_id = video.get('video_id', '')
                        if st.button("▶️ 재생", key=f"play_{video_id}", use_container_width=True):
                            st.session_state.selected_video = video_id
                            st.session_state.selected_video_title = video.get('title', '제목 없음')
                            st.session_state.selected_video_playability = video.get("playability", "playable")
                            st.session_state.selected_video_url = video.get('url', f"https://www.youtube.com/watch?v={video_id}")
                            st.session_state.selected_video_exercise = selected_exercise
                            st.rerun()

                    with col_external:
                        st.link_button(
                            "🔗 유튜브 바로가기",
                            video_url,
                            use_container_width=True
                        )

                    st.markdown("---")

            # 재생 불가능한 영상 표시
            if unavailable_videos:
                st.markdown("### ⚠️ 재생할 수 없는 영상")
                for video in unavailable_videos:
                    video_title = video.get('title', '제목 없음')
                    with st.expander(f"❌ {video_title}"):
                        reason = "재생할 수 없습니다"
                        if video.get("playability") == "unavailable":
                            reason = "🗑️ 이 영상은 삭제되었습니다."
                        elif video.get("playability") == "private":
                            reason = "🔒 이 영상은 비공개입니다."
                        elif video.get("playability") == "restricted":
                            reason = "⛔ 이 영상은 재생이 제한되어 있습니다."
                        elif video.get("playability") == "embed_disabled":
                            reason = "🚫 이 영상은 임베드가 허용되지 않습니다. 유튜브에서 직접 보세요."
                        
                        st.markdown(f"{reason}")
                        if video.get("restricted_message"):
                            st.info(f"상세 정보: {video.get('restricted_message')}")
                        
                        video_url = video.get('url', f"https://www.youtube.com/watch?v={video.get('video_id', '')}")
                        st.link_button("유튜브에서 보기", video_url, use_container_width=True)

            st.link_button(
                f"🔎 {selected_exercise} 영상 더 보기",
                searcher.search_fallback_url(selected_exercise),
                use_container_width=True,
            )

        # 선택한 영상 재생
        if st.session_state.get("selected_video"):
            st.markdown("---")
            st.markdown("### 현재 재생 중")
            
            video_id = st.session_state.selected_video
            video_title = st.session_state.selected_video_title
            video_url = st.session_state.get("selected_video_url") or f"https://www.youtube.com/watch?v={video_id}"
            playability = st.session_state.get("selected_video_playability", "playable")
            
            if playability == "playable":
                col_title, col_clear = st.columns([4, 1])
                with col_title:
                    st.markdown(f"**{video_title}**")
                with col_clear:
                    if st.button("❌ 닫기", key="close_video"):
                        st.session_state.selected_video = None
                        st.rerun()
                
                # 재생 방식에 따라 다른 방법 사용
                if playback_method == "앱 내 임베드":
                    # HTML iframe 임베드 (개선된 버전)
                    embed_url = f"https://www.youtube.com/embed/{video_id}"
                    
                    # Streamlit에서 HTML iframe 렌더링
                    # 주의: 모든 YouTube 영상이 임베드를 허용하지는 않습니다
                    iframe_title = html.escape(str(video_title), quote=True)
                    iframe_html = f"""
                    <div style="display:flex;justify-content:center;width:100%;margin:10px 0;">
                        <iframe 
                            width="100%" 
                            height="600" 
                            src="{embed_url}?rel=0&showinfo=0&modestbranding=1" 
                            title="{iframe_title}"
                            frameborder="0" 
                            allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture" 
                            allowfullscreen
                            style="max-width:100%;border-radius:8px;border:1px solid #ddd;">
                        </iframe>
                    </div>
                    """
                    
                    st.markdown(iframe_html, unsafe_allow_html=True)
                    st.info("""
                    💡 팁: 위에서 비디오가 보이지 않으면 아래 버튼으로 유튜브에서 직접 보세요.
                    일부 영상은 외부 사이트에서의 임베드를 허용하지 않습니다.
                    """)
                
                else:  # 유튜브 열기
                    st.info("🔗 유튜브 페이지에서 영상을 재생합니다.")
                    st.link_button("🔗 유튜브에서 직접 재생", video_url, use_container_width=True)
                
                col_complete, col_external = st.columns(2)
                with col_complete:
                    if st.button("✅ 시청 완료", key="video_watch_complete", use_container_width=True):
                        tracker.record_watch(st.session_state.selected_video, st.session_state.selected_video_title)
                        st.success("✅ 영상 시청이 기록되었습니다!")
                        st.session_state.selected_video = None
                        st.rerun()
                
                with col_external:
                    st.link_button("🔗 유튜브 바로가기 (새 탭)", video_url, use_container_width=True)
                    
            else:
                st.warning("🚫 이 영상은 재생할 수 없습니다.")
                st.markdown("**재생할 수 없는 이유:**")
                if playability == "unavailable":
                    st.info("🗑️ 이 영상은 삭제되었습니다.")
                elif playability == "private":
                    st.info("🔒 이 영상은 비공개입니다.")
                elif playability == "restricted":
                    st.info("⛔ 이 영상은 재생이 제한되어 있습니다.")
                elif playability == "embed_disabled":
                    st.info("🚫 이 영상은 임베드가 허용되지 않습니다.")
                
                st.link_button("유튜브에서 직접 보기", video_url, use_container_width=True)

        st.markdown("---")
        st.markdown("### 최근 시청 기록")
        recent = tracker.get_watch_history(5)
        if recent:
            for watch in recent:
                st.markdown(f"- **{watch['title']}** ({watch['watched_at'][:10]})")
        else:
            st.info("시청 기록이 없습니다.")



def render_realtime_coaching() -> None:
    """실시간 AI 운동 코칭 화면을 렌더링합니다."""
    st.title("💪 실시간 AI 운동 코칭")
    st.subheader("선택한 운동을 카메라로 실시간 분석합니다")

    # 기존 운동 메뉴 통합
    library = ExerciseLibrary()
    all_exercises = [ex.name for ex in library.get_all_exercises()]

    if "selected_exercise" not in st.session_state:
        selected_ex = st.selectbox("운동 선택", all_exercises, key="coaching_exercise")
        st.session_state.selected_exercise = selected_ex
    else:
        selected_ex = st.session_state.selected_exercise
        st.markdown(f"**선택한 운동:** {selected_ex}")

        if st.button("🔄 다른 운동 선택"):
            st.session_state.selected_exercise = None
            st.rerun()

    if selected_ex:
        exercise_info = library.get_exercise(selected_ex)
        
        with st.expander("📋 운동 상세 정보", expanded=False):
            st.markdown(f"**{exercise_info.name}**")
            st.markdown(f"**설명:** {exercise_info.description}")
            st.markdown(f"**효과:** {exercise_info.benefits}")
            st.markdown(f"**난이도:** {exercise_info.difficulty}")
            st.markdown(f"**목표 부위:** {', '.join(exercise_info.target_areas)}")
            st.markdown(f"**주의사항:** {exercise_info.precautions}")

        st.markdown("---")

        # 운동별 카메라 실행
        if selected_ex == "스쿼트":
            render_squat_coaching()
        elif selected_ex in ["걷기", "산책"]:
            render_walk_coaching()
        else:
            render_generic_coaching(selected_ex)


def render_squat_coaching() -> None:
    """스쿼트 운동 코칭을 렌더링합니다."""
    st.info("스쿼트 운동을 시작합니다. 카메라를 보고 천천히 움직여주세요.")

    col1, col2 = st.columns(2)

    with col1:
        if st.button("🎬 카메라 시작", key="squat_camera_start"):
            if not st.session_state.camera_running:
                try:
                    # 순환 임포트 방지를 위해 app 모듈 임포트
                    from app import start_camera
                    start_camera()
                except Exception as e:
                    st.error(f"카메라 시작 실패: {e}")
            else:
                st.info("카메라가 이미 실행 중입니다.")

    with col2:
        if st.button("🛑 카메라 중지", key="squat_camera_stop"):
            try:
                from app import stop_camera
                stop_camera()
                st.info("카메라가 중지되었습니다.")
            except Exception:
                pass

    if st.session_state.get("camera_running"):
        st.markdown("### 실시간 운동 분석")
        st.info("카메라에서 실시간 스쿼트를 분석합니다.")
        
        # 여기에 기존 스쿼트 분석 로직 통합
        col1, col2 = st.columns(2)
        with col1:
            st.metric("현재 반복 횟수", st.session_state.today_count)
        with col2:
            st.metric("운동 시간", f"{int(st.session_state.workout_seconds // 60)}분")


def render_walk_coaching() -> None:
    """보행 운동 코칭을 렌더링합니다."""
    st.info("보행 운동을 시작합니다. 카메라를 보고 걸어주세요.")

    col1, col2 = st.columns(2)

    with col1:
        if st.button("🎬 카메라 시작", key="walk_camera_start"):
            if not st.session_state.camera_running:
                try:
                    from app import start_camera
                    start_camera()
                except Exception as e:
                    st.error(f"카메라 시작 실패: {e}")
            else:
                st.info("카메라가 이미 실행 중입니다.")

    with col2:
        if st.button("🛑 카메라 중지", key="walk_camera_stop"):
            try:
                from app import stop_camera
                stop_camera()
                st.info("카메라가 중지되었습니다.")
            except Exception:
                pass

    if st.session_state.get("camera_running"):
        st.markdown("### 실시간 운동 분석")
        st.info("카메라에서 실시간 보행을 분석합니다.")

        col1, col2 = st.columns(2)
        with col1:
            st.metric("걸음 수", st.session_state.today_steps)
        with col2:
            st.metric("운동 시간", f"{int(st.session_state.walk_seconds // 60)}분")


def render_generic_coaching(exercise_name: str) -> None:
    """일반 운동 코칭을 렌더링합니다."""
    st.info(f"{exercise_name} 운동을 위한 카메라 분석 기능을 준비 중입니다.")
    st.markdown("""
    현재 버전에서는 다음 운동들의 실시간 분석을 지원합니다:
    - 스쿼트
    - 걷기 / 산책
    
    다른 운동들은 위의 유튜브 영상 메뉴에서 영상을 보며 따라 할 수 있습니다.
    """)


def render_goal_management_new() -> None:
    """운동 목표 관리 화면을 렌더링합니다."""
    st.title("🎯 운동 목표 관리")
    st.subheader("개인별 운동 목표를 설정하고 진행도를 추적합니다")

    health_tracker: HealthTracker = st.session_state.health_tracker

    with st.expander("🎯 운동별 목표 설정", expanded=True):
        library = ExerciseLibrary()
        all_exercises = EXERCISES
        default_exercise = st.session_state.get("goal_management_exercise", all_exercises[0])
        if default_exercise not in all_exercises:
            default_exercise = all_exercises[0]
        exercise_name = st.selectbox(
            "운동 선택",
            all_exercises,
            index=all_exercises.index(default_exercise),
            key="goal_exercise",
        )

        if exercise_name:
            current_goal = health_tracker.get_exercise_goal(exercise_name)
            default_goals = {
                "스쿼트": (30, "회"),
                "걷기": (5000, "걸음"),
                "산책": (30, "분"),
                "스트레칭": (10, "분"),
                "팔 굽혀 펴기": (20, "회"),
                "풀업": (5, "회"),
                "플랭크": (60, "초"),
                "런지": (20, "회"),
                "요가": (20, "분"),
                "상체 근력 운동": (20, "분"),
                "하체 근력 운동": (20, "분"),
                "코어 운동": (15, "분"),
                "균형 운동": (10, "분"),
                "홈트레이닝": (30, "분"),
            }
            default_value, default_unit = default_goals[exercise_name]
            goal_col1, goal_col2 = st.columns([2, 1])
            with goal_col1:
                daily_value = st.number_input(
                    "하루 목표",
                    min_value=0,
                    value=int(current_goal.get("target_value") or default_value) if current_goal else default_value,
                    key=f"daily_value_{exercise_name}",
                )
            with goal_col2:
                unit_options = ["회", "걸음", "분", "초"]
                current_unit = current_goal.get("target_unit") if current_goal else default_unit
                daily_unit = st.selectbox(
                    "단위",
                    unit_options,
                    index=unit_options.index(current_unit) if current_unit in unit_options else 0,
                    key=f"daily_unit_{exercise_name}",
                )

            col1, col2 = st.columns(2)

            with col1:
                target_frequency = st.slider(
                    "주간 목표 빈도 (회/주)",
                    1, 7,
                    current_goal["target_frequency_per_week"] if current_goal else 3,
                    key=f"freq_{exercise_name}"
                )

            with col2:
                target_duration = st.slider(
                    "목표 소요 시간 (분)",
                    5, 120,
                    current_goal["target_duration_minutes"] if current_goal else 30,
                    key=f"duration_{exercise_name}"
                )

            notes = st.text_area(
                "메모",
                current_goal["notes"] if current_goal else "",
                key=f"notes_{exercise_name}"
            )

            if st.button(f"💾 {exercise_name} 목표 저장"):
                weekly_saved = health_tracker.set_exercise_goal(
                    exercise_name, target_frequency, target_duration, notes
                )
                daily_saved = health_tracker.set_daily_exercise_goal(
                    exercise_name, daily_value, daily_unit, notes
                )
                if weekly_saved and daily_saved:
                    st.success(f"{exercise_name}의 목표가 저장되었습니다!")
                else:
                    st.error("운동 목표 저장에 실패했습니다.")

    st.markdown("---")

    # 운동별 진행도 표시
    st.markdown("### 📊 목표 달성 현황")

    library = ExerciseLibrary()
    all_exercises = EXERCISES

    for exercise_name in all_exercises:
        goal = health_tracker.get_exercise_goal(exercise_name)
        if goal:
            progress = health_tracker.get_weekly_progress(exercise_name, days_back=7)

            with st.expander(f"{exercise_name}"):
                col1, col2, col3 = st.columns(3)

                with col1:
                    st.metric("완료 세션", f"{progress['sessions_completed']}회")

                with col2:
                    achievement_rate = progress.get("session_achievement_rate", 0)
                    st.metric("달성률", f"{achievement_rate:.1f}%")

                with col3:
                    total_time = progress.get("total_duration_minutes", 0)
                    st.metric("총 시간", f"{total_time}분")

                st.progress(min(100, achievement_rate) / 100.0)
