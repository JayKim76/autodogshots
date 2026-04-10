"""
AutoDogShorts 썸네일 자동 생성기
최고 점수 클립의 중간 프레임을 추출하여 채널명·이름 텍스트를 합성합니다.
"""

import tempfile
from pathlib import Path
from typing import Optional

import cv2
import numpy as np
from loguru import logger
from PIL import Image, ImageDraw, ImageEnhance, ImageFont

from core.config_loader import AppConfig
from modules.analyzer.highlight_extractor import Clip


class ThumbnailGenerator:
    """
    Shorts 썸네일 자동 생성기

    동작:
    1. 최고 점수 클립의 중간 타임스탬프에서 프레임 추출
    2. 1080×1920 크롭/패딩
    3. 채도 증가 + 텍스트 오버레이
    4. PNG로 저장
    """

    THUMB_WIDTH = 1080
    THUMB_HEIGHT = 1920

    def __init__(self, config: AppConfig):
        self.cfg = config
        self.pc = config.project
        self.paths = config.paths

    def generate(
        self,
        video_path: str | Path,
        clips: list[Clip],
        output_path: Optional[str | Path] = None,
    ) -> Optional[Path]:
        """
        썸네일 생성

        Args:
            video_path: 편집 완료된 Shorts 영상
            clips: 점수 정렬된 Clip 목록 (최고점수 클립 사용)
            output_path: 저장 경로 (None이면 output/ 폴더에 _thumb.jpg)

        Returns:
            Path: 생성된 썸네일 파일 경로 (오류 시 None)
        """
        video_path = Path(video_path)

        if output_path is None:
            output_path = (
                Path(self.paths.output)
                / f"{video_path.stem}_thumb.jpg"
            )
        output_path = Path(output_path)

        try:
            # 최고 점수 클립의 중간 시점에서 프레임 추출
            best_clip = clips[0] if clips else None
            ts = ((best_clip.start + best_clip.end) / 2) if best_clip else 0.0

            frame = self._extract_frame(video_path, ts)
            if frame is None:
                logger.warning("썸네일용 프레임 추출 실패.")
                return None

            img = self._frame_to_pil(frame)
            img = self._crop_and_pad(img)
            img = self._enhance(img)
            img = self._overlay_text(img)
            img.save(output_path, "JPEG", quality=95)

            logger.info(f"썸네일 저장: {output_path}")
            return output_path

        except Exception as e:
            logger.error(f"썸네일 생성 오류: {e}", exc_info=True)
            return None

    # ─────────────────────────────────────────

    def _extract_frame(self, video_path: Path, timestamp: float) -> Optional[np.ndarray]:
        """특정 타임스탬프에서 BGR 프레임 추출"""
        cap = cv2.VideoCapture(str(video_path))
        if not cap.isOpened():
            return None

        fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
        frame_idx = int(timestamp * fps)
        cap.set(cv2.CAP_PROP_POS_FRAMES, frame_idx)
        ret, frame = cap.read()
        cap.release()
        return frame if ret else None

    def _frame_to_pil(self, frame: np.ndarray) -> Image.Image:
        """BGR numpy 배열 → PIL RGB 이미지"""
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        return Image.fromarray(rgb)

    def _crop_and_pad(self, img: Image.Image) -> Image.Image:
        """이미지를 9:16 비율(1080×1920)로 크롭/패딩"""
        target_ratio = self.THUMB_WIDTH / self.THUMB_HEIGHT
        w, h = img.size
        current_ratio = w / h

        if current_ratio > target_ratio:
            # 너무 넓으면 좌우 크롭
            new_w = int(h * target_ratio)
            left = (w - new_w) // 2
            img = img.crop((left, 0, left + new_w, h))
        else:
            # 너무 세로면 상하 크롭
            new_h = int(w / target_ratio)
            top = (h - new_h) // 2
            img = img.crop((0, top, w, top + new_h))

        return img.resize((self.THUMB_WIDTH, self.THUMB_HEIGHT), Image.LANCZOS)

    def _enhance(self, img: Image.Image) -> Image.Image:
        """채도 + 대비 부스트"""
        sat_factor = self.cfg.editor.color_saturation_boost
        img = ImageEnhance.Color(img).enhance(sat_factor)
        img = ImageEnhance.Contrast(img).enhance(1.1)
        return img

    def _overlay_text(self, img: Image.Image) -> Image.Image:
        """채널명과 강아지 이름을 하단에 오버레이"""
        draw = ImageDraw.Draw(img)
        W, H = img.size

        texts = [
            self.pc.channel_name,
            f"{self.pc.dog_a_name} & {self.pc.dog_b_name}",
        ]
        font_size = 72

        try:
            font = ImageFont.truetype("malgun.ttf", font_size)
            small_font = ImageFont.truetype("malgun.ttf", 48)
        except (OSError, IOError):
            try:
                font = ImageFont.truetype("NanumGothic.ttf", font_size)
                small_font = ImageFont.truetype("NanumGothic.ttf", 48)
            except (OSError, IOError):
                font = ImageFont.load_default()
                small_font = font

        fonts = [font, small_font]
        start_y = H - 300

        for i, (text, fnt) in enumerate(zip(texts, fonts)):
            bbox = draw.textbbox((0, 0), text, font=fnt)
            text_w = bbox[2] - bbox[0]
            x = (W - text_w) // 2
            y = start_y + i * 90
            # 그림자
            draw.text((x + 3, y + 3), text, font=fnt, fill=(0, 0, 0, 200))
            # 본문
            draw.text((x, y), text, font=fnt, fill=(255, 255, 255, 255))

        return img


if __name__ == "__main__":
    import sys
    from core.config_loader import load_config
    from modules.analyzer.highlight_extractor import Clip

    if len(sys.argv) < 2:
        print("사용법: python modules/thumbnail/generator.py <영상파일>")
        sys.exit(1)

    cfg = load_config()
    gen = ThumbnailGenerator(cfg)
    # 더미 클립으로 테스트
    dummy_clips = [Clip(start=5.0, end=10.0, score=0.9)]
    result = gen.generate(sys.argv[1], dummy_clips)
    if result:
        print(f"썸네일 생성: {result}")
    else:
        print("썸네일 생성 실패")
