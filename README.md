# 🐶 AutoDogShorts

> 강아지 2마리의 티키타카 케미 영상을 AI가 자동 분석·편집하여  
> BGM만으로 YouTube Shorts를 완전 자동 생산하는 시스템

---

�ٷ� �����Ϸ���

cd auto_dog_shorts

# 1. ������ ��ġ
pip install -r requirements.txt

# 2. ȯ�溯�� ����
cp .env.example .env
# .env ���Ͽ� DB URL, Telegram ��ū �Է�

# 3. DB �ʱ�ȭ (PostgreSQL ��� ��)
psql $DATABASE_URL < db/schema.sql

# 4. BGM ���� �߰�
# assets/bgm/comic/, healing/, tension/, active/ �� MP3 ��ġ

# 5. ���� ���� �׽�Ʈ
python main.py process ./raw/sample.mp4

# 6. ���� ���� ����
python main.py watch

## 목차

1. [프로젝트 개요](#프로젝트-개요)
2. [시스템 요구사항](#시스템-요구사항)
3. [설치 방법](#설치-방법)
4. [환경 설정](#환경-설정)
5. [DB 초기화](#db-초기화)
6. [BGM 파일 준비](#bgm-파일-준비)
7. [실행 방법](#실행-방법)
8. [디렉토리 구조](#디렉토리-구조)
9. [파이프라인 흐름](#파이프라인-흐름)
10. [설정 파일 가이드](#설정-파일-가이드)

---

## 프로젝트 개요

**AutoDogShorts**는 원본 강아지 영상을 입력받아 아래 과정을 완전 자동화합니다:

| 단계 | 처리 내용 |
|------|-----------|
| 1 | 품질 검사 (해상도·밝기·블러) |
| 2 | YOLOv8 강아지 감지 + Optical Flow 모션 분석 |
| 3 | 하이라이트 구간 추출 + 행동 태그 분류 |
| 4 | 액션-리액션 교차 편집 + 슬로우모션 |
| 5 | BGM 무드 분류 + 자동 믹싱 |
| 6 | 썸네일 자동 생성 |
| 7 | Telegram 완료 알림 |

**핵심 제약**: TTS 없음 / 자막 없음 / BGM만 사용  
**출력 규격**: 9:16 / 1080×1920 / 60fps / H.264

---

## 시스템 요구사항

- **Python**: 3.11 이상
- **FFmpeg**: 5.0 이상 (PATH에 등록 필요)
- **PostgreSQL**: 14 이상 (선택, DB 없이도 실행 가능)
- **GPU**: NVIDIA GPU 권장 (YOLOv8 가속), CPU도 동작
- **RAM**: 8GB 이상 권장
- **OS**: Windows 10/11 / macOS / Ubuntu 20.04+

### FFmpeg 설치

**Windows:**
```powershell
winget install ffmpeg
# 또는 https://ffmpeg.org/download.html 에서 다운로드 후 PATH 등록
```

**macOS:**
```bash
brew install ffmpeg
```

**Ubuntu:**
```bash
sudo apt update && sudo apt install -y ffmpeg
```

---

## 설치 방법

```bash
# 1. 저장소 클론 (또는 파일 다운로드)
cd auto_dog_shorts

# 2. 가상환경 생성 (권장)
python -m venv .venv

# Windows
.venv\Scripts\activate

# macOS / Linux
source .venv/bin/activate

# 3. 의존성 설치
pip install -r requirements.txt
```

> **GPU 사용 시**: PyTorch CUDA 버전을 먼저 설치하세요.  
> `pip install torch torchvision --index-url https://download.pytorch.org/whl/cu121`

---

## 환경 설정

```bash
# .env.example 복사
cp .env.example .env
```

`.env` 파일을 열고 실제 값 입력:

```env
DATABASE_URL=postgresql://user:password@localhost:5432/auto_dog_shorts
TELEGRAM_BOT_TOKEN=123456789:AABBcc...
TELEGRAM_CHAT_ID=123456789
```

### Telegram Bot 생성 방법

1. Telegram에서 `@BotFather` 검색
2. `/newbot` 명령으로 봇 생성
3. 발급된 토큰을 `TELEGRAM_BOT_TOKEN`에 입력
4. `@userinfobot`에 메시지 보내면 `TELEGRAM_CHAT_ID` 확인 가능

---

## DB 초기화

PostgreSQL을 사용하는 경우:

```bash
# DB 생성
createdb auto_dog_shorts

# 스키마 적용
psql $DATABASE_URL < db/schema.sql
```

DB 없이 실행하려면 `DATABASE_URL`을 비워두면 됩니다 (처리 현황 기록 불가).

---

## BGM 파일 준비

`assets/bgm/` 아래 무드별 폴더에 MP3 파일을 넣어주세요:

```
assets/bgm/
├── comic/      ← 코믹·웃긴 분위기 BGM
├── healing/    ← 힐링·따뜻한 분위기 BGM
├── tension/    ← 긴장·박진감 있는 BGM
└── active/     ← 활발·신나는 BGM
```

저작권 무료 BGM 추천 사이트:
- [Free Music Archive](https://freemusicarchive.org/)
- [Pixabay Music](https://pixabay.com/music/)
- [YouTube Audio Library](https://studio.youtube.com/channel/UCxxxxxx/music)

---

## 실행 방법

### 단일 파일 처리

```bash
python main.py process ./raw/my_dog_video.mp4
```

### 폴더 감시 데몬 시작

`raw/` 폴더에 새 영상을 추가하면 자동으로 처리합니다:

```bash
python main.py watch
```

### 처리 현황 확인

```bash
python main.py status
```

### 완성된 영상 목록

```bash
python main.py list-output
```

### 도움말

```bash
python main.py --help
python main.py process --help
```

---

## 디렉토리 구조

```
auto_dog_shorts/
├── main.py                        # CLI 진입점
├── requirements.txt
├── .env.example
├── config.yaml                    # 전체 설정값
│
├── core/
│   ├── pipeline.py                # 파이프라인 오케스트레이터
│   └── config_loader.py           # 설정 로더
│
├── modules/
│   ├── collector/
│   │   ├── folder_watcher.py      # 폴더 감시 (watchdog)
│   │   └── validator.py           # 영상 품질 필터
│   │
│   ├── analyzer/
│   │   ├── dog_detector.py        # YOLOv8 강아지 감지
│   │   ├── motion_scorer.py       # Optical Flow 모션 분석
│   │   ├── highlight_extractor.py # 하이라이트 구간 추출
│   │   └── behavior_tagger.py     # 행동 태그 분류
│   │
│   ├── editor/
│   │   ├── chemistry_editor.py    # 메인 편집 엔진
│   │   ├── slow_motion.py         # 슬로우모션
│   │   ├── color_grader.py        # 색 보정
│   │   ├── intro_outro.py         # 인트로/아웃트로
│   │   └── ffmpeg_wrapper.py      # FFmpeg 추상화
│   │
│   ├── bgm/
│   │   ├── mood_classifier.py     # 무드 분류
│   │   ├── bgm_selector.py        # BGM 파일 선택
│   │   └── audio_mixer.py         # 오디오 믹싱
│   │
│   ├── thumbnail/
│   │   └── generator.py           # 썸네일 생성
│   │
│   └── notifier/
│       └── telegram_bot.py        # Telegram 알림
│
├── db/
│   ├── models.py                  # SQLAlchemy 모델
│   ├── schema.sql                 # PostgreSQL DDL
│   └── repository.py             # DB CRUD
│
├── assets/
│   ├── bgm/{comic,healing,tension,active}/
│   ├── intro/intro_template.png
│   └── outro/outro_template.png
│
├── raw/                           # 원본 소재 입력
├── output/                        # 최종 Shorts 출력
└── logs/                          # 로그 파일
```

---

## 파이프라인 흐름

```
원본 영상 (raw/)
    │
    ▼
[1] VideoValidator
    해상도 / 밝기 / 블러 검사
    │
    ▼
[2] DogDetector (YOLOv8)
    프레임별 강아지 감지 (1초 5프레임 샘플링)
    │
    ▼
[3] MotionScorer
    Optical Flow로 모션 강도 계산
    │
    ▼
[4] HighlightExtractor
    구간 그룹핑 → 복합 점수 → 상위 N개 클립 추출
    │
    ▼
[5] BehaviorTagger
    모션 + 근접도 패턴 → 행동 태그 분류
    │
    ▼
[6] ChemistryEditor
    훅 → 교차 편집 → 슬로우모션 → 아웃트로 합성
    │
    ▼
[7] ColorGrader
    채도 부스트 + 비네팅
    │
    ▼
[8] MoodClassifier + BgmSelector + AudioMixer
    무드 결정 → BGM 선택 → 오디오 믹싱
    │
    ▼
[9] ThumbnailGenerator
    최고 점수 프레임 추출 → 텍스트 합성 → JPG
    │
    ▼
[10] TelegramNotifier
     썸네일 + 완료 정보 → 승인/재편집 버튼
    │
    ▼
완성된 Shorts (output/)
```

---

## 설정 파일 가이드

`config.yaml`의 주요 설정값:

| 키 | 기본값 | 설명 |
|----|--------|------|
| `project.dog_a_name` | `"콩이"` | 강아지 A 이름 |
| `project.dog_b_name` | `"팥이"` | 강아지 B 이름 |
| `video.target_duration` | `60` | Shorts 목표 길이 (초) |
| `video.crf` | `18` | 화질 (낮을수록 고화질, 18~23) |
| `analyzer.yolo_model` | `yolov8n.pt` | YOLO 모델 크기 |
| `analyzer.highlight_top_n` | `10` | 추출할 하이라이트 수 |
| `editor.slow_motion_speed` | `0.4` | 슬로우모션 배속 (40%) |
| `bgm.keep_original_audio` | `true` | 원본 소리 유지 여부 |

> 설정 변경 후에는 재시작이 필요합니다.

---

## 문제 해결

**Q: `ffmpeg: command not found` 오류**  
A: FFmpeg를 설치하고 시스템 PATH에 등록하세요.

**Q: YOLOv8 모델 다운로드가 안 됩니다**  
A: 최초 실행 시 `yolov8n.pt`가 자동 다운로드됩니다. 인터넷 연결을 확인하세요.

**Q: 강아지가 감지되지 않습니다**  
A: `config.yaml`에서 `analyzer.min_dog_confidence`를 낮추거나 (0.3), `yolov8m.pt`로 변경해보세요.

**Q: 영상이 너무 짧게 나옵니다**  
A: `video.target_duration`을 늘리거나 원본 영상 길이가 충분한지 확인하세요.

---

*Made with ❤️ for 콩이 & 팥이*
#   a u t o d o g s h o t s  
 