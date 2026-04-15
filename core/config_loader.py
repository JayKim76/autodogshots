"""
AutoDogShorts 설정 로더
config.yaml을 읽어 Pydantic 모델로 변환합니다.
.env의 환경변수로 민감 정보를 주입합니다.
"""

import os
import re
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv
from loguru import logger
from pydantic import BaseModel, field_validator

# .env 로드 (config_loader 임포트 시 자동 실행)
load_dotenv()

# ─────────────────────────────────────────
# 설정 Pydantic 모델
# ─────────────────────────────────────────

class ProjectConfig(BaseModel):
    name: str
    version: str
    dog_a_name: str
    dog_b_name: str
    channel_name: str


class PathsConfig(BaseModel):
    raw_input: str
    output: str
    bgm_dir: str
    intro_template: str
    outro_template: str
    logs: str


class VideoConfig(BaseModel):
    target_width: int
    target_height: int
    fps: int
    codec: str
    crf: int
    target_duration: int
    intro_duration: int
    outro_duration: int


class AnalyzerConfig(BaseModel):
    yolo_model: str
    dog_class_id: int
    min_dog_confidence: float
    min_both_dogs_ratio: float
    min_proximity_score: float
    highlight_top_n: int


class EditorConfig(BaseModel):
    action_clip_duration: list[float]
    reaction_clip_duration: list[float]
    slow_motion_speed: float
    slow_motion_top_k: int
    color_saturation_boost: float
    vignette_strength: float


class BgmConfig(BaseModel):
    master_volume_db: int
    original_audio_db: int
    keep_original_audio: bool
    fade_in_sec: float
    fade_out_sec: float


class QualityFilterConfig(BaseModel):
    min_resolution: list[int]
    min_brightness: int
    max_brightness: int
    max_blur_variance: int


class DatabaseConfig(BaseModel):
    url: str


class TelegramConfig(BaseModel):
    token: str
    chat_id: str


class AppConfig(BaseModel):
    """전체 앱 설정 루트 모델"""
    project: ProjectConfig
    paths: PathsConfig
    video: VideoConfig
    analyzer: AnalyzerConfig
    editor: EditorConfig
    bgm: BgmConfig
    quality_filter: QualityFilterConfig
    database: DatabaseConfig
    telegram: TelegramConfig


# ─────────────────────────────────────────
# 환경변수 치환 함수
# ─────────────────────────────────────────

def _resolve_env_vars(obj: Any) -> Any:
    """
    딕셔너리/리스트 내의 '${VAR_NAME}' 형태 문자열을 환경변수 값으로 치환합니다.
    환경변수가 없으면 빈 문자열로 대체하고 경고 로그를 출력합니다.
    """
    if isinstance(obj, dict):
        return {k: _resolve_env_vars(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_resolve_env_vars(item) for item in obj]
    if isinstance(obj, str):
        pattern = re.compile(r"\$\{([^}]+)\}")
        def replacer(match: re.Match) -> str:
            var_name = match.group(1)
            value = os.getenv(var_name, "")
            if not value:
                logger.warning(f"환경변수 '{var_name}' 가 설정되지 않았습니다.")
            return value
        return pattern.sub(replacer, obj)
    return obj


# ─────────────────────────────────────────
# 설정 로드 함수
# ─────────────────────────────────────────

_config_cache: AppConfig | None = None


def load_config(config_path: str | Path | None = None) -> AppConfig:
    """
    config.yaml을 로드하여 AppConfig 객체를 반환합니다.
    한 번 로드된 설정은 캐시되어 재사용됩니다.

    Args:
        config_path: config.yaml 경로 (None이면 auto_dog_shorts/ 루트에서 자동 탐색)

    Returns:
        AppConfig: 전체 앱 설정 객체

    Raises:
        FileNotFoundError: config.yaml 파일이 없을 때
        ValueError: 설정값 형식이 잘못된 경우
    """
    global _config_cache
    if _config_cache is not None:
        return _config_cache

    if config_path is None:
        # 이 파일(core/config_loader.py) 기준으로 상위 디렉토리 탐색
        config_path = Path(__file__).parent.parent / "config.yaml"

    config_path = Path(config_path)
    if not config_path.exists():
        raise FileNotFoundError(f"config.yaml 파일을 찾을 수 없습니다: {config_path}")

    with open(config_path, "r", encoding="utf-8") as f:
        raw: dict = yaml.safe_load(f)

    # 환경변수 치환
    resolved = _resolve_env_vars(raw)

    # Pydantic 검증
    _config_cache = AppConfig(**resolved)
    logger.info(f"설정 로드 완료: {config_path}")
    return _config_cache


def reload_config(config_path: str | Path | None = None) -> AppConfig:
    """캐시를 무효화하고 설정을 다시 로드합니다."""
    global _config_cache
    _config_cache = None
    return load_config(config_path)


if __name__ == "__main__":
    # 단독 테스트
    cfg = load_config()
    print(f"프로젝트: {cfg.project.name} v{cfg.project.version}")
    print(f"강아지 A: {cfg.project.dog_a_name}, B: {cfg.project.dog_b_name}")
    print(f"출력 해상도: {cfg.video.target_width}x{cfg.video.target_height} @ {cfg.video.fps}fps")
    print(f"DB URL: {cfg.database.url[:30]}...")
