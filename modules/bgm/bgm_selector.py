"""
AutoDogShorts BGM 파일 선택기
무드에 맞는 assets/bgm/{mood}/ 폴더에서 랜덤 BGM 파일을 선택합니다.
"""

import random
from pathlib import Path
from typing import Optional

from loguru import logger

from core.config_loader import AppConfig

SUPPORTED_AUDIO_EXTENSIONS = {".mp3", ".wav", ".aac", ".m4a", ".ogg"}


class BgmSelector:
    """
    무드 기반 BGM 파일 선택기

    assets/bgm/{mood}/ 폴더 구조:
    - comic/    → 코믹 무드
    - healing/  → 힐링 무드
    - tension/  → 긴장 무드
    - active/   → 활발 무드
    """

    def __init__(self, config: AppConfig):
        self.cfg = config
        self.bgm_dir = Path(config.paths.bgm_dir).resolve()

    def select(self, mood: str) -> Optional[Path]:
        """
        무드에 맞는 BGM 파일 랜덤 선택

        Args:
            mood: "comic" | "healing" | "tension" | "active"

        Returns:
            Path: 선택된 BGM 파일 경로 (없으면 None)
        """
        mood_dir = self.bgm_dir / mood

        if not mood_dir.exists():
            logger.warning(f"BGM 폴더 없음: {mood_dir}")
            return self._fallback()

        candidates = [
            f for f in mood_dir.iterdir()
            if f.is_file() and f.suffix.lower() in SUPPORTED_AUDIO_EXTENSIONS
        ]

        if not candidates:
            logger.warning(f"BGM 파일 없음: {mood_dir}")
            return self._fallback()

        selected = random.choice(candidates)
        logger.info(f"BGM 선택: {mood}/{selected.name}")
        return selected

    def _fallback(self) -> Optional[Path]:
        """모든 무드 폴더에서 임의 BGM 선택 (폴백)"""
        all_bgm: list[Path] = []
        for subdir in self.bgm_dir.iterdir():
            if subdir.is_dir():
                all_bgm.extend(
                    f for f in subdir.iterdir()
                    if f.is_file() and f.suffix.lower() in SUPPORTED_AUDIO_EXTENSIONS
                )

        if all_bgm:
            chosen = random.choice(all_bgm)
            logger.info(f"폴백 BGM: {chosen.name}")
            return chosen

        logger.warning("사용 가능한 BGM 파일이 전혀 없습니다.")
        return None


if __name__ == "__main__":
    from core.config_loader import load_config

    cfg = load_config()
    selector = BgmSelector(cfg)
    for mood in ["comic", "healing", "tension", "active"]:
        result = selector.select(mood)
        print(f"무드={mood}: {result}")
