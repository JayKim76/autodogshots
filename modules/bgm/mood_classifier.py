"""
AutoDogShorts BGM 무드 분류기
클립의 행동 태그를 집계하여 전체 영상 무드를 결정합니다.
"""

from collections import Counter

from loguru import logger

from core.config_loader import AppConfig
from modules.analyzer.highlight_extractor import Clip

# 무드 우선순위 (높을수록 우선)
MOOD_PRIORITY: dict[str, int] = {
    "comic": 4,
    "active": 3,
    "healing": 2,
    "tension": 1,
}

VALID_MOODS = set(MOOD_PRIORITY.keys())


class MoodClassifier:
    """
    영상 감정 무드 분류기

    클립별 mood_hint 집계 → 우선순위 기반 최종 무드 결정

    반환값: "comic" | "healing" | "tension" | "active"
    """

    def __init__(self, config: AppConfig):
        self.cfg = config

    def classify(self, clips: list[Clip]) -> str:
        """
        클립 목록에서 전체 영상 무드 결정

        Args:
            clips: BehaviorTagger.tag() 이후 mood_hint가 채워진 Clip 목록

        Returns:
            str: 영상 전체 무드 ("comic" | "healing" | "tension" | "active")
        """
        if not clips:
            logger.warning("클립이 없어 기본 무드 'healing'으로 설정합니다.")
            return "healing"

        counter: Counter = Counter()
        for clip in clips:
            mood = clip.mood_hint
            if mood not in VALID_MOODS:
                mood = "healing"
            # 점수 가중 집계
            counter[mood] += clip.score

        logger.debug(f"무드 집계: {dict(counter)}")

        # 우선순위 + 가중 점수로 최종 무드 결정
        sorted_moods = sorted(
            counter.keys(),
            key=lambda m: (MOOD_PRIORITY.get(m, 0), counter[m]),
            reverse=True,
        )
        final_mood = sorted_moods[0] if sorted_moods else "healing"
        logger.info(f"최종 무드: {final_mood} (집계={dict(counter)})")
        return final_mood


if __name__ == "__main__":
    from core.config_loader import load_config
    from modules.analyzer.highlight_extractor import Clip

    cfg = load_config()
    classifier = MoodClassifier(cfg)

    # 테스트용 더미 클립
    test_clips = [
        Clip(start=0, end=3, score=0.8, mood_hint="comic"),
        Clip(start=5, end=8, score=0.6, mood_hint="active"),
        Clip(start=10, end=13, score=0.4, mood_hint="comic"),
    ]
    mood = classifier.classify(test_clips)
    print(f"분류된 무드: {mood}")
