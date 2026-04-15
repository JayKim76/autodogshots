"""
AutoDogShorts 영상 품질 검사기
해상도, 밝기, 블러 기준으로 소재 영상 필터링
"""

from pathlib import Path
from typing import Optional

import cv2
import numpy as np
from loguru import logger

from core.config_loader import AppConfig


class VideoValidator:
    """
    영상 품질 필터

    검사 항목:
    - 최소 해상도 (width, height)
    - 평균 밝기 (너무 어둡거나 밝은 영상 제외)
    - 블러 강도 (라플라시안 분산 기반)
    """

    SUPPORTED_EXTENSIONS = {".mp4", ".mov", ".avi", ".mkv"}

    def __init__(self, config: AppConfig):
        self.cfg = config
        self.qf = config.quality_filter

    def validate(self, file_path: Path) -> tuple[bool, Optional[str]]:
        """
        영상 품질 검사 실행

        Args:
            file_path: 검사할 영상 파일 경로

        Returns:
            (통과 여부, 실패 사유 문자열 or None)
        """
        # 확장자 검사
        if file_path.suffix.lower() not in self.SUPPORTED_EXTENSIONS:
            reason = f"지원하지 않는 형식: {file_path.suffix}"
            logger.debug(f"Validator 제외: {reason}")
            return False, reason

        if not file_path.exists():
            return False, "파일이 존재하지 않습니다."

        cap = cv2.VideoCapture(str(file_path))
        if not cap.isOpened():
            return False, "영상 파일을 열 수 없습니다."

        try:
            # 해상도 검사
            width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
            height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
            min_w, min_h = self.qf.min_resolution

            if width < min_w or height < min_h:
                reason = f"해상도 미달: {width}x{height} (최소 {min_w}x{min_h})"
                logger.debug(f"Validator 제외: {reason}")
                return False, reason

            # 밝기 및 블러 검사 — 균등 간격 10프레임 샘플링
            total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
            sample_count = min(10, total_frames)
            indices = np.linspace(0, total_frames - 1, sample_count, dtype=int)

            brightness_values: list[float] = []
            blur_values: list[float] = []

            for idx in indices:
                cap.set(cv2.CAP_PROP_POS_FRAMES, int(idx))
                ret, frame = cap.read()
                if not ret:
                    continue
                gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                brightness_values.append(float(gray.mean()))
                blur_values.append(float(cv2.Laplacian(gray, cv2.CV_64F).var()))

            if not brightness_values:
                return False, "프레임을 읽을 수 없습니다."

            avg_brightness = float(np.mean(brightness_values))
            avg_blur = float(np.mean(blur_values))

            if avg_brightness < self.qf.min_brightness:
                reason = f"영상이 너무 어둡습니다 (밝기={avg_brightness:.1f})"
                logger.debug(f"Validator 제외: {reason}")
                return False, reason

            if avg_brightness > self.qf.max_brightness:
                reason = f"영상이 너무 밝습니다 (밝기={avg_brightness:.1f})"
                logger.debug(f"Validator 제외: {reason}")
                return False, reason

            if avg_blur < self.qf.max_blur_variance:
                reason = f"영상이 너무 흐립니다 (블러 분산={avg_blur:.1f})"
                logger.debug(f"Validator 제외: {reason}")
                return False, reason

            logger.info(
                f"Validator 통과: {file_path.name} "
                f"({width}x{height}, 밝기={avg_brightness:.1f}, 선명도={avg_blur:.1f})"
            )
            return True, None

        finally:
            cap.release()


if __name__ == "__main__":
    import sys
    from core.config_loader import load_config

    if len(sys.argv) < 2:
        print("사용법: python modules/collector/validator.py <영상파일>")
        sys.exit(1)

    cfg = load_config()
    validator = VideoValidator(cfg)
    path = Path(sys.argv[1])
    ok, msg = validator.validate(path)
    print(f"결과: {'통과' if ok else '제외'}")
    if msg:
        print(f"사유: {msg}")
