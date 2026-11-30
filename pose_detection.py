"""포즈 감지 모듈 - MediaPipe 기반"""

from pathlib import Path
from typing import Union

try:
    import cv2
    CV2_AVAILABLE = True
except ImportError:
    CV2_AVAILABLE = False
    cv2 = None

import mediapipe as mp
from mediapipe.tasks import python
from mediapipe.tasks.python import vision


class PoseModelError(RuntimeError):
    """MediaPipe 포즈 모델 파일 검증 또는 초기화 오류."""


class PoseDetector:
    JOINT_INDEX = {
        "left_ear": 7,
        "right_ear": 8,
        "left_shoulder": 11,
        "right_shoulder": 12,
        "left_elbow": 13,
        "right_elbow": 14,
        "left_wrist": 15,
        "right_wrist": 16,
        "left_hip": 23,
        "right_hip": 24,
        "left_knee": 25,
        "right_knee": 26,
        "left_ankle": 27,
        "right_ankle": 28,
    }

    JOINT_CONNECTIONS = (
        ("left_ear", "left_shoulder"),
        ("right_ear", "right_shoulder"),
        ("left_shoulder", "left_elbow"),
        ("left_elbow", "left_wrist"),
        ("right_shoulder", "right_elbow"),
        ("right_elbow", "right_wrist"),
        ("left_shoulder", "left_hip"),
        ("right_shoulder", "right_hip"),
        ("left_hip", "left_knee"),
        ("left_knee", "left_ankle"),
        ("right_hip", "right_knee"),
        ("right_knee", "right_ankle"),
    )

    def __init__(self, model_path: Union[str, Path]) -> None:
        if not CV2_AVAILABLE:
            raise ImportError(
                "OpenCV (cv2) 라이브러리를 사용할 수 없습니다. "
                "포즈 감지 기능을 사용할 수 없습니다."
            )

        model_file = Path(model_path).expanduser().resolve()
        if not model_file.exists():
            raise FileNotFoundError(
                "MediaPipe 모델 파일을 찾을 수 없습니다.\n"
                f"확인한 경로: {model_file}\n"
                "pose_landmarker_lite.task 파일을 app.py와 같은 폴더에 다운로드해 주세요."
            )

        if not model_file.is_file():
            raise PoseModelError(
                "MediaPipe 모델 경로가 파일이 아니라 폴더이거나 잘못된 항목입니다.\n"
                f"확인한 경로: {model_file}"
            )

        try:
            model_size = model_file.stat().st_size
            if model_size == 0:
                raise PoseModelError(
                    "MediaPipe 모델 파일 크기가 0바이트입니다. 파일이 손상되었거나 다운로드가 완료되지 않았습니다.\n"
                    f"확인한 경로: {model_file}"
                )
            if model_size < 1_000_000:
                raise PoseModelError(
                    "MediaPipe 모델 파일이 비정상적으로 작습니다. Pose Landmarker Lite 모델은 보통 약 5MB입니다.\n"
                    f"확인한 경로: {model_file}\n"
                    f"현재 파일 크기: {model_size:,} bytes\n"
                    "파일을 삭제하고 원본 .task 모델을 다시 다운로드해 주세요."
                )

            model_data = model_file.read_bytes()
        except PoseModelError:
            raise
        except OSError as error:
            raise PoseModelError(
                "MediaPipe 모델 파일을 읽을 수 없습니다. "
                "파일 접근 권한, 잠금 상태, 또는 손상 여부를 확인해 주세요.\n"
                f"확인한 경로: {model_file}\n"
                f"원인: {type(error).__name__}: {error}"
            ) from error

        try:
            options = vision.PoseLandmarkerOptions(
                # 일부 환경에서는 한글 경로를 MediaPipe C++ 계층이 직접 열지 못하므로
                # 검증된 파일 데이터를 메모리 버퍼로 전달합니다.
                base_options=python.BaseOptions(model_asset_buffer=model_data),
                running_mode=vision.RunningMode.VIDEO,
                num_poses=1,
                min_pose_detection_confidence=0.5,
                min_pose_presence_confidence=0.5,
                min_tracking_confidence=0.5,
            )
            self.landmarker = vision.PoseLandmarker.create_from_options(options)
        except Exception as error:
            raise PoseModelError(
                "MediaPipe Pose Landmarker 모델 초기화에 실패했습니다.\n"
                f"확인한 경로: {model_file}\n"
                f"파일 크기: {model_size:,} bytes\n"
                f"원인: {type(error).__name__}: {error}\n"
                "파일이 실제 pose_landmarker_lite.task인지, HTML 오류 페이지나 ZIP 파일이 아닌지 확인하고 "
                "원본 MediaPipe 모델을 다시 다운로드해 주세요."
            ) from error

    def detect_and_draw(self, frame_bgr, timestamp_ms: int):
        if not CV2_AVAILABLE:
            raise ImportError("OpenCV를 사용할 수 없습니다.")

        rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
        mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
        detection_result = self.landmarker.detect_for_video(mp_image, timestamp_ms)

        annotated = frame_bgr.copy()
        if not detection_result.pose_landmarks:
            return annotated, False, {}

        landmarks = detection_result.pose_landmarks[0]
        frame_h, frame_w = annotated.shape[:2]
        points = {}
        joint_data = {}

        for name, index in self.JOINT_INDEX.items():
            landmark = landmarks[index]
            x = int(landmark.x * frame_w)
            y = int(landmark.y * frame_h)
            visibility = float(getattr(landmark, "visibility", 1.0))
            presence = float(getattr(landmark, "presence", 1.0))
            confidence = min(1.0, max(0.0, (visibility + presence) / 2.0))
            if 0 <= x < frame_w and 0 <= y < frame_h:
                points[name] = (x, y)
                joint_data[name] = {
                    "x": x,
                    "y": y,
                    "point": (x, y),
                    "confidence": confidence,
                }
                cv2.circle(annotated, (x, y), 6, (0, 255, 0), -1)

        for start_name, end_name in self.JOINT_CONNECTIONS:
            if start_name in points and end_name in points:
                cv2.line(annotated, points[start_name], points[end_name], (255, 200, 0), 3)

        return annotated, len(points) > 0, joint_data

