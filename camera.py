"""카메라 관리 모듈 - OpenCV 없는 환경 지원"""

try:
    import cv2
    CV2_AVAILABLE = True
except ImportError:
    CV2_AVAILABLE = False
    cv2 = None


class CameraError(RuntimeError):
    pass


class CameraManager:
    def __init__(self, camera_index: int = 0) -> None:
        self.camera_index = camera_index
        self.cap = None
        
        if not CV2_AVAILABLE:
            raise CameraError(
                "OpenCV (cv2) 라이브러리를 사용할 수 없습니다. "
                "Linux 환경에서 필요한 시스템 라이브러리가 설치되지 않았을 수 있습니다. "
                "웹캠 기능은 사용할 수 없지만 다른 모든 기능은 정상입니다."
            )

    def start(self) -> None:
        if not CV2_AVAILABLE:
            raise CameraError("OpenCV 라이브러리를 사용할 수 없습니다.")
        
        if self.cap is not None and self.cap.isOpened():
            return

        # Windows: CV_CAP_PROP_DSHOW, Linux: 0
        try:
            self.cap = cv2.VideoCapture(self.camera_index)
        except Exception as e:
            self.cap = None
            raise CameraError(f"카메라를 열 수 없습니다: {e}")
        
        self.cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        if not self.cap.isOpened():
            self.cap.release()
            self.cap = None
            raise CameraError("카메라를 열 수 없습니다. 웹캠 연결 상태를 확인하세요.")

    def read_frame(self):
        if self.cap is None or not self.cap.isOpened():
            raise CameraError("카메라가 시작되지 않았습니다.")

        ok, frame = self.cap.read()
        if not ok:
            raise CameraError("카메라 프레임을 읽지 못했습니다.")
        return frame

    def stop(self) -> None:
        if self.cap is not None:
            self.cap.release()
            self.cap = None

