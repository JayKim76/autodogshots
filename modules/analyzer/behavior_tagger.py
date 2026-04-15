"""
AutoDogShorts 행동 태그 분류기
하이라이트 클립의 모션·근접도 패턴으로 강아지 행동을 분류합니다.
"""

from loguru import logger
from core.config_loader import AppConfig
from modules.analyzer.dog_detector import FrameAnalysis
from modules.analyzer.highlight_extractor import Clip

# 행동 태그 정의
# (태그명, 한국어 설명, mood_hint 매핑)
BEHAVIOR_TAGS = {
    "chasing":   ("chasing",   "쫓기/도망",   "active"),
    "playing":   ("playing",   "장난/놀기",   "comic"),
    "resting":   ("resting",   "쉬기/졸음",   "healing"),
    "fighting":  ("fighting",  "싸움/실랑이", "tension"),
    "cuddling":  ("cuddling",  "붙어있기",    "healing"),
    "unknown":   ("unknown",   "알 수 없음",  "healing"),
}

MOOD_FROM_TAG = {tag: data[2] for tag, data in BEHAVIOR_TAGS.items()}


def _classify_behavior(
    motion_avg: float,
    proximity_avg: float,
) -> str:
    """
    모션 평균과 근접도 평균으로 행동 태그 결정

    규칙 기반 (Rule-based) 분류:
    - 고모션 + 저근접도 → chasing (쫓기)
    - 고모션 + 고근접도 → fighting (실랑이) 또는 playing (장난)
    - 저모션 + 고근접도 → cuddling (붙어있기)
    - 저모션 + 저근접도 → resting (쉬기)
    """
    HIGH_MOTION = 0.5
    HIGH_PROX = 0.5

    if motion_avg >= HIGH_MOTION and proximity_avg < HIGH_PROX:
        return "chasing"
    if motion_avg >= HIGH_MOTION and proximity_avg >= HIGH_PROX:
        # 매우 고모션이면 fighting, 아니면 playing
        return "fighting" if motion_avg >= 0.75 else "playing"
    if motion_avg < HIGH_MOTION and proximity_avg >= HIGH_PROX:
        return "cuddling"
    return "resting"


class BehaviorTagger:
    """
    행동 태그 분류기

    각 Clip의 mood_hint 필드를 채웁니다.
    """

    def __init__(self, config: AppConfig):
        self.cfg = config

    def tag(
        self,
        clips: list[Clip],
        frame_analyses: list[FrameAnalysis],
    ) -> list[Clip]:
        """
        클립별 행동 태그 및 mood_hint 할당

        Args:
            clips: HighlightExtractor.extract() 결과
            frame_analyses: 전체 FrameAnalysis 목록 (참조용)

        Returns:
            mood_hint가 채워진 Clip 리스트
        """
        for clip in clips:
            fas = clip.frame_analyses
            if not fas:
                clip.mood_hint = "healing"
                continue

            import numpy as np
            motion_avg = float(np.mean([fa.motion_score for fa in fas]))
            proximity_avg = float(np.mean([fa.proximity_score for fa in fas]))

            tag = _classify_behavior(motion_avg, proximity_avg)
            clip.mood_hint = MOOD_FROM_TAG.get(tag, "healing")

            logger.debug(
                f"클립 {clip.start:.1f}~{clip.end:.1f}s → "
                f"태그={tag}, mood={clip.mood_hint} "
                f"(motion={motion_avg:.2f}, prox={proximity_avg:.2f})"
            )

        tag_summary = {}
        for clip in clips:
            tag_summary[clip.mood_hint] = tag_summary.get(clip.mood_hint, 0) + 1
        logger.info(f"행동 태그 완료: {tag_summary}")

        return clips


if __name__ == "__main__":
    import sys
    from core.config_loader import load_config
    from modules.analyzer.dog_detector import DogDetector
    from modules.analyzer.motion_scorer import MotionScorer
    from modules.analyzer.highlight_extractor import HighlightExtractor

    if len(sys.argv) < 2:
        print("사용법: python modules/analyzer/behavior_tagger.py <영상파일>")
        sys.exit(1)

    cfg = load_config()
    detector = DogDetector(cfg)
    scorer = MotionScorer(cfg)
    extractor = HighlightExtractor(cfg)
    tagger = BehaviorTagger(cfg)

    analyses = detector.detect(sys.argv[1])
    analyses = scorer.score(sys.argv[1], analyses)
    clips = extractor.extract(analyses)
    clips = tagger.tag(clips, analyses)

    for i, clip in enumerate(clips):
        print(f"  #{i+1}: {clip.start:.1f}~{clip.end:.1f}s mood={clip.mood_hint} score={clip.score:.4f}")
