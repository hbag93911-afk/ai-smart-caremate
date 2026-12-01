# AI 스마트 케어메이트 (AI Smart Caremate)

스마트한 생활 습관과 운동 관리를 위한 **실시간 AI 자세 분석 및 운동 기록 대시보드** 웹 애플리케이션입니다.

## 앱 URL
- 로컬 실행 주소: http://localhost:8501/

## 주요 기능
- **실시간 자세 인식 및 분석**: 카메라 영상과 MediaPipe Pose 모델(`pose_landmark_lite.task`)을 활용해 관절 좌표를 추적하고 자세를 판별합니다.
- **종합 자세 분석 피드백**: 서 있는 자세/앉아 있는 자세를 선택해 자세 정렬, 좌우 비대칭, 균형 상태를 실시간 안내합니다.
- **운동 기록 대시보드**: 일별 운동 횟수, 총 운동 시간, 목표 달성률, 날짜별 운동 추이를 한눈에 확인할 수 있습니다.

## 기술 스택
- **Frontend / Web App**: Python, Streamlit, Altair
- **AI / Computer Vision**: OpenCV (`cv2`), MediaPipe (`pose_landmark_lite.task`)
- **Database**: SQLite (`workout_history.db`)

## 프로젝트 구조
```text
AI 스마트 케어메이트/
├── app.py                     # 메인 Streamlit 대시보드 및 UI 실행 파일
├── camera.py                  # 웹캠 제어 및 영상 스트리밍 모듈
├── pose_detection.py          # 관절 좌표 검출 모듈
├── squat_analysis.py          # 스쿼트 자세 및 횟수 분석 로직
└── pose_landmark_lite.task    # 자세 추정 AI 모델 파일
# 1. 저장소 클론
git clone [https://github.com/hbag93911-afk/ai-smart-caremate.git](https://github.com/hbag93911-afk/ai-smart-caremate.git)
cd ai-smart-caremate

# 2. 필수 패키지 설치
pip install -r requirements.txt

# 3. 앱 실행
streamlit run app.py

# 4. 브라우저 카메라 권한 허용
- 앱 접속 후 `🎥 AI 카메라 자세 분석` 메뉴에서 `🎬 카메라 시작`을 누르면
  브라우저에서 카메라 권한 요청 팝업이 나타납니다.
- `허용`을 선택하면 실시간 영상과 자세 분석 오버레이가 표시됩니다.

## 배포 가이드

### 1) Render (권장: Docker 배포)
이 저장소는 바로 배포할 수 있도록 [render.yaml](</C:/Users/504/Desktop/AI 스마트 케어메이트/render.yaml>)과 [Dockerfile](</C:/Users/504/Desktop/AI 스마트 케어메이트/Dockerfile>)이 포함되어 있습니다.

1. GitHub에 코드 푸시
2. Render 대시보드에서 **New + > Blueprint** 선택
3. 저장소 연결 후 배포 실행
4. 배포 완료 후 Render가 발급한 URL로 접속

### 2) Streamlit Community Cloud
1. GitHub 저장소 연결
2. Main file path: `app.py`
3. Python version: `3.11` (runtime.txt 포함)
4. Deploy 클릭

> 참고: 카메라(WebRTC) 기능은 HTTPS 환경에서 정상 동작합니다. 배포 URL(https://...)에서 카메라 권한을 허용해 주세요.

## 자세 분석 기반 맞춤 운동
1. 같은 `사용자 ID`로 자세 분석 메뉴에 진입해 카메라를 실행합니다.
2. `서 있는 자세 분석` 또는 `앉아 있는 자세 분석`을 선택하고 `📸 촬영` 후 `📊 분석 시작`을 누릅니다.
3. 분석 결과에는 최종 추천 운동이 **1개만** 표시되며 추천 이유/목표/주의사항을 함께 확인할 수 있습니다.
4. `🎬 추천 운동 시작` 또는 `🤖 AI 맞춤 운동 추천으로 이동`을 눌러 기존 기능과 연동합니다.
5. 추천 프로그램의 세트, 반복/시간, 목표 부위, 시범 영상, 주의사항을 확인합니다.
6. 운동 수행 기록을 저장하고 이후 다시 촬영하면 최근 신뢰도와 자세 변화 그래프를 확인할 수 있습니다.

## 통합 기능 테스트
```bash
python -m unittest test_posture_integration.py -v
python -m py_compile app.py ui_renderers.py posture_analysis.py workout_recommendation.py
streamlit run app.py
```

유튜브 운동 영상 카탈로그 테스트:
```bash
python -m unittest test_youtube_catalog.py -v
```

## 운동 및 자세 기록 초기화
`⚙️ 환경 설정` 메뉴의 `전체 기록 초기화` 버튼에서 확인 후 삭제할 수 있습니다.
SQLite에 저장된 스쿼트, 보행, 자세 분석, 개인 운동 세션, 추천 이력, 건강 통계와
일일 목표 달성 기록이 삭제되며 사용자 설정, 운동 종류, 목표 자체, 유튜브 캐시는 유지됩니다.

초기화 테스트:
```bash
python -m unittest test_data_reset.py -v
```

## 운동 종류별 기록 및 통계
`운동 기록 및 통계` 메뉴에서 통합 또는 운동별 기록을 선택할 수 있습니다.
스쿼트·걷기·보행의 기존 기록은 삭제하지 않고 범용 운동 통계에 자동 포함되며,
AI 카메라 자세 분석 기록과 추천 운동 수행 기록도 같은 통계에 저장됩니다.

직접 기록할 때 운동 종류에 따라 반복/세트, 걸음/거리, 플랭크 유지 시간 중 해당
항목만 표시됩니다. 소모 칼로리를 0으로 두면 운동 종류와 시간으로 자동 추정합니다.

```bash
python -m unittest test_exercise_records.py -v
```

## 홈 대시보드 통합
홈 대시보드에서 카테고리와 운동을 선택하면 추천 근거, 검증된 유튜브 영상,
회/걸음/분/초 단위의 하루 목표, 오늘 진행률이 함께 표시됩니다.
선택 운동은 AI 추천, 유튜브 영상, 운동 기록 통계, 목표 관리 메뉴의 기본 선택과 연결됩니다.

```bash
python -m unittest test_home_dashboard.py -v
```
