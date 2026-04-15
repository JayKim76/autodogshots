"""
AutoDogShorts 강아지 감지 모듈
YOLOv8로 프레임별 강아지 바운딩 박스를 감지하고 FrameAnalysis 목록을 반환합니다.
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import cv2
import numpy as np
from loguru import logger
from ultralytics import YOLO

from core.config_loader import AppConfig


@dataclass
class BoundingBox:
    """강아지 바운딩 박스"""
    x1: float
    y1: float
    x2: float
    y2: float
    confidence: float

    @property
    def center(self) -> tuple[float, float]:
        return ((self.x1 + self.x2) / 2, (self.y1 + self.y2) / 2)

    @property
    def area(self) -> float:
        return (self.x2 - self.x1) * (self.y2 - self.y1)


@dataclass
class FrameAnalysis:
    """단일 프레임 분석 결과"""
    timestamp: float               # 영상 내 시간 (초)
    frame_index: int               # 프레임 번호
    dogs: list[BoundingBox] = field(default_factory=list)
    dog_count: int = 0
    proximity_score: float = 0.0   # 두 강아지 근접도 (0~1)
    motion_score: float = 0.0      # 모션 강도 (MotionScorer가 채움)
    behavior_tag: str = "unknown"  # BehaviorTagger가 채움


def _compute_proximity(box_a: BoundingBox, box_b: BoundingBox, frame_w: int, frame_h: int) -> float:
    """두 바운딩 박스 중심 사이의 거리를 정규화된 근접도 점수(0~1)로 변환"""
    cx_a, cy_a = box_a.center
    cx_b, cy_b = box_b.center
    dist = np.hypot((cx_a - cx_b) / frame_w, (cy_a - cy_b) / frame_h)
    # 거리가 0이면 근접도 1, 화면 대각선(1.0) 이상이면 0
    return float(max(0.0, 1.0 - dist))


class DogDetector:
    """
    YOLOv8 기반 강아지 감지기

    - 1초당 sample_fps(기본 5) 프레임 샘플링
    - COCO class 16 = dog
    - 2마리 동시 감지 구간 목록 반환
    """

    SAMPLE_FPS = 5  # 초당 샘플링 프레임 수

    def __init__(self, config: AppConfig):
        self.cfg = config
        self.ac = config.analyzer
        logger.info(f"YOLO 모델 로드: {self.ac.yolo_model}")
        self.model = YOLO(self.ac.yolo_model)

    def detect(self, video_path: str | Path) -> list[FrameAnalysis]:
        """
        영상 전체를 샘플링하여 프레임별 강아지 분석 결과 반환

        Args:
            video_path: 분석할 영상 파일 경로

        Returns:
            List[FrameAnalysis]: 강아지가 1마리 이상 감지된 프레임 목록

        Raises:
            RuntimeError: 영상 파일을 열 수 없을 때
        """
        video_path = Path(video_path)
        cap = cv2.VideoCapture(str(video_path))
        if not cap.isOpened():
            raise RuntimeError(f"영상을 열 수 없습니다: {video_path}")

        fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        frame_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        frame_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        step = max(1, int(fps / self.SAMPLE_FPS))

        logger.info(
            f"강아지 감지 시작: {video_path.name} "
            f"({total_frames}프레임, {fps:.1f}fps, step={step})"
        )

        results: list[FrameAnalysis] = []
        frame_idx = 0

        while True:
            ret, frame = cap.read()
            if not ret:
                break

            if frame_idx % step == 0:
                timestamp = frame_idx / fps
                detections = self._detect_frame(frame, frame_w, frame_h)

                if detections:
                    fa = FrameAnalysis(
                        timestamp=round(timestamp, 3),
                        frame_index=frame_idx,
                        dogs=detections,
                        dog_count=len(detections),
                    )
                    if len(detections) >= 2:
                        fa.proximity_score = _compute_proximity(
                            detections[0], detections[1], frame_w, frame_h
                        )
                    results.append(fa)

            frame_idx += 1

        cap.release()

        two_dog_count = sum(1 for fa in results if fa.dog_count >= 2)
        two_dog_ratio = two_dog_count / max(len(results), 1)
        logger.info(
            f"감지 완료: 총 {len(results)}프레임 중 2마리 동시 {two_dog_count}프레임 "
            f"(비율={two_dog_ratio:.2%})"
        )

        # 2마리 동시 등장 비율 최소 기준 로그
        if two_dog_ratio < self.ac.min_both_dogs_ratio:
            logger.warning(
                f"2마리 동시 비율({two_dog_ratio:.2%})이 기준({self.ac.min_both_dogs_ratio:.2%}) 미만"
            )

        return results

    def _detect_frame(
        self, frame: np.ndarray, frame_w: int, frame_h: int
    ) -> list[BoundingBox]:
        """단일 프레임에서 강아지 감지"""
        preds = self.model(frame, verbose=False)[0]
        boxes: list[BoundingBox] = []

        for det in preds.boxes:
            cls_id = int(det.cls[0])
            conf = float(det.conf[0])
            if cls_id == self.ac.dog_class_id and conf >= self.ac.min_dog_confidence:
                x1, y1, x2, y2 = det.xyxy[0].tolist()
                boxes.append(BoundingBox(x1, y1, x2, y2, conf))

        # 신뢰도 내림차순 정렬
        boxes.sort(key=lambda b: b.confidence, reverse=True)
        return boxes


if __name__ == "__main__":
    import sys
    from core.config_loader import load_config

    if len(sys.argv) < 2:
        print("사용법: python modules/analyzer/dog_detector.py <영상파일>")
        sys.exit(1)

    cfg = load_config()
    detector = DogDetector(cfg)
    analyses = detector.detect(sys.argv[1])
    print(f"감지된 프레임 수: {len(analyses)}")
    for fa in analyses[:5]:
        print(f"  t={fa.timestamp:.2f}s, dogs={fa.dog_count}, proximity={fa.proximity_score:.2f}")
