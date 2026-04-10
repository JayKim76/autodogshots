"""
AutoDogShorts 하이라이트 구간 추출기
FrameAnalysis 목록에서 연속 구간을 그룹핑하고 점수 기반 상위 클립을 추출합니다.
"""

from dataclasses import dataclass, field
from typing import Optional

import numpy as np
from loguru import logger

from core.config_loader import AppConfig
from modules.analyzer.dog_detector import FrameAnalysis


@dataclass
class Clip:
    """편집에 사용될 하이라이트 클립"""
    start: float          # 시작 시간 (초)
    end: float            # 종료 시간 (초)
    score: float          # 종합 점수 (0~1)
    mood_hint: str = "unknown"  # 행동 무드 힌트 (BehaviorTagger가 채움)
    frame_analyses: list[FrameAnalysis] = field(default_factory=list, repr=False)

    @property
    def duration(self) -> float:
        return self.end - self.start


class HighlightExtractor:
    """
    하이라이트 구간 추출기

    알고리즘:
    1. dog_count >= 1 인 프레임을 연속 구간으로 그룹핑 (gap_tolerance 이내 허용)
    2. 구간별 복합 점수 계산:
       점수 = 모션 강도(0.4) + 근접도(0.3) + 화질(0.2) + 지속성(0.1)
    3. 상위 N개 구간을 Clip으로 반환
    """

    GAP_TOLERANCE_SEC = 1.0  # 프레임 간 공백 허용 시간 (초)
    MIN_CLIP_DURATION = 0.5   # 최소 클립 길이 (초)

    def __init__(self, config: AppConfig):
        self.cfg = config
        self.ac = config.analyzer

    def extract(
        self,
        frame_analyses: list[FrameAnalysis],
        motion_scores: Optional[list[FrameAnalysis]] = None,
    ) -> list[Clip]:
        """
        하이라이트 클립 추출

        Args:
            frame_analyses: FrameAnalysis 목록 (motion_score 포함)
            motion_scores: 사용하지 않음 (frame_analyses 내 포함 전제)

        Returns:
            List[Clip]: 점수 내림차순 정렬된 상위 N개 클립
        """
        if not frame_analyses:
            logger.warning("FrameAnalysis 목록이 비어 있습니다.")
            return []

        # 타임스탬프 오름차순 정렬
        sorted_fa = sorted(frame_analyses, key=lambda fa: fa.timestamp)

        # ── 구간 그룹핑 ──────────────────────────────────────────
        groups: list[list[FrameAnalysis]] = []
        current_group: list[FrameAnalysis] = []

        for fa in sorted_fa:
            if not current_group:
                current_group.append(fa)
            else:
                gap = fa.timestamp - current_group[-1].timestamp
                if gap <= self.GAP_TOLERANCE_SEC:
                    current_group.append(fa)
                else:
                    groups.append(current_group)
                    current_group = [fa]

        if current_group:
            groups.append(current_group)

        logger.debug(f"구간 그룹핑: {len(groups)}개 연속 구간")

        # ── 구간 점수 계산 ───────────────────────────────────────
        clips: list[Clip] = []

        for group in groups:
            start = group[0].timestamp
            end = group[-1].timestamp

            if (end - start) < self.MIN_CLIP_DURATION:
                continue

            # 복합 점수 계산
            motion_avg = float(np.mean([fa.motion_score for fa in group]))
            proximity_avg = float(np.mean([fa.proximity_score for fa in group]))
            # 화질 대리 지표: 강아지 신뢰도 평균
            quality_avg = float(
                np.mean([
                    max((d.confidence for d in fa.dogs), default=0.0)
                    for fa in group
                ])
            )
            # 지속성: 구간 길이를 60초 기준으로 정규화 (최대 1.0)
            persistence = min((end - start) / 60.0, 1.0)

            score = (
                motion_avg * 0.4
                + proximity_avg * 0.3
                + quality_avg * 0.2
                + persistence * 0.1
            )

            clips.append(Clip(
                start=round(start, 3),
                end=round(end, 3),
                score=round(score, 4),
                frame_analyses=group,
            ))

        # 점수 내림차순 정렬 → 상위 N개
        clips.sort(key=lambda c: c.score, reverse=True)
        top_clips = clips[: self.ac.highlight_top_n]

        logger.info(
            f"하이라이트 추출: {len(clips)}개 구간 중 상위 {len(top_clips)}개 선택"
        )
        for i, clip in enumerate(top_clips[:3]):
            logger.debug(
                f"  #{i+1}: {clip.start:.1f}~{clip.end:.1f}s "
                f"(score={clip.score:.4f}, dur={clip.duration:.1f}s)"
            )

        return top_clips


if __name__ == "__main__":
    import sys
    from core.config_loader import load_config
    from modules.analyzer.dog_detector import DogDetector
    from modules.analyzer.motion_scorer import MotionScorer

    if len(sys.argv) < 2:
        print("사용법: python modules/analyzer/highlight_extractor.py <영상파일>")
        sys.exit(1)

    cfg = load_config()
    detector = DogDetector(cfg)
    scorer = MotionScorer(cfg)
    extractor = HighlightExtractor(cfg)

    analyses = detector.detect(sys.argv[1])
    analyses = scorer.score(sys.argv[1], analyses)
    clips = extractor.extract(analyses)

    print(f"추출된 클립: {len(clips)}개")
    for i, clip in enumerate(clips):
        print(f"  #{i+1}: {clip.start:.1f}~{clip.end:.1f}s score={clip.score:.4f}")
