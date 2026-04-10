"""
AutoDogShorts 모션 강도 계산 모듈
Optical Flow(Farneback)로 프레임 간 움직임을 수치화합니다.
"""

from pathlib import Path

import cv2
import numpy as np
from loguru import logger

from core.config_loader import AppConfig
from modules.analyzer.dog_detector import FrameAnalysis


class MotionScorer:
    """
    Optical Flow 기반 모션 강도 계산기

    인접 프레임 쌍에 대해 Farneback Dense Optical Flow를 계산하고
    각 FrameAnalysis의 motion_score 필드를 채워 반환합니다.
    """

    def __init__(self, config: AppConfig):
        self.cfg = config

    def score(
        self, video_path: str | Path, frame_analyses: list[FrameAnalysis]
    ) -> list[FrameAnalysis]:
        """
        각 FrameAnalysis에 motion_score를 계산하여 채웁니다.

        Args:
            video_path: 원본 영상 경로
            frame_analyses: dog_detector.DogDetector.detect() 결과

        Returns:
            motion_score가 채워진 FrameAnalysis 리스트
        """
        if not frame_analyses:
            return frame_analyses

        video_path = Path(video_path)
        cap = cv2.VideoCapture(str(video_path))
        if not cap.isOpened():
            raise RuntimeError(f"영상을 열 수 없습니다: {video_path}")

        # 프레임 인덱스 → FrameAnalysis 매핑
        idx_to_fa: dict[int, FrameAnalysis] = {
            fa.frame_index: fa for fa in frame_analyses
        }
        sorted_indices = sorted(idx_to_fa.keys())

        logger.info(f"모션 스코어 계산 시작: {len(sorted_indices)}개 프레임")

        prev_gray: np.ndarray | None = None
        prev_idx: int | None = None

        scores: dict[int, float] = {}

        for idx in sorted_indices:
            cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
            ret, frame = cap.read()
            if not ret:
                continue
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)

            if prev_gray is not None and prev_idx is not None:
                flow = cv2.calcOpticalFlowFarneback(
                    prev_gray, gray,
                    None,
                    pyr_scale=0.5,
                    levels=3,
                    winsize=15,
                    iterations=3,
                    poly_n=5,
                    poly_sigma=1.2,
                    flags=0,
                )
                magnitude = np.sqrt(flow[..., 0] ** 2 + flow[..., 1] ** 2)
                scores[idx] = float(magnitude.mean())

            prev_gray = gray
            prev_idx = idx

        cap.release()

        # 정규화 (0~1)
        if scores:
            max_score = max(scores.values())
            min_score = min(scores.values())
            score_range = max_score - min_score or 1.0
            for fa in frame_analyses:
                if fa.frame_index in scores:
                    fa.motion_score = round(
                        (scores[fa.frame_index] - min_score) / score_range, 4
                    )

        avg = np.mean([fa.motion_score for fa in frame_analyses])
        logger.info(f"모션 스코어 계산 완료 (평균={avg:.4f})")
        return frame_analyses


if __name__ == "__main__":
    import sys
    from core.config_loader import load_config
    from modules.analyzer.dog_detector import DogDetector

    if len(sys.argv) < 2:
        print("사용법: python modules/analyzer/motion_scorer.py <영상파일>")
        sys.exit(1)

    cfg = load_config()
    detector = DogDetector(cfg)
    scorer = MotionScorer(cfg)

    analyses = detector.detect(sys.argv[1])
    analyses = scorer.score(sys.argv[1], analyses)

    top5 = sorted(analyses, key=lambda fa: fa.motion_score, reverse=True)[:5]
    print("모션 상위 5프레임:")
    for fa in top5:
        print(f"  t={fa.timestamp:.2f}s, motion={fa.motion_score:.4f}")
