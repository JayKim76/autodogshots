"""
AutoDogShorts 인트로/아웃트로 카드 생성기
템플릿 이미지에 채널명/강아지 이름 텍스트를 합성하고
FFmpeg로 고정 길이 영상 카드를 만듭니다.
"""

import tempfile
from pathlib import Path

from loguru import logger
from PIL import Image, ImageDraw, ImageFont

from core.config_loader import AppConfig
from modules.editor.ffmpeg_wrapper import run_ffmpeg


def _add_text_to_image(
    template_path: Path,
    output_path: Path,
    lines: list[str],
    font_size: int = 80,
    text_color: tuple = (255, 255, 255),
    shadow_color: tuple = (0, 0, 0),
) -> Path:
    """
    템플릿 이미지에 텍스트 여러 줄을 중앙 정렬로 합성

    Args:
        template_path: 배경 이미지 경로 (없으면 검정 배경 생성)
        output_path: 출력 이미지 경로
        lines: 표시할 텍스트 줄 목록
        font_size: 폰트 크기 (픽셀)
        text_color: 텍스트 색상 RGB
        shadow_color: 그림자 색상 RGB

    Returns:
        Path: 텍스트가 합성된 이미지 경로
    """
    if template_path.exists():
        img = Image.open(template_path).convert("RGBA")
    else:
        logger.warning(f"템플릿 이미지 없음 → 검정 배경 사용: {template_path}")
        img = Image.new("RGBA", (1080, 1920), (10, 10, 10, 255))

    draw = ImageDraw.Draw(img)
    W, H = img.size

    # 기본 폰트 (시스템에 나눔고딕 등 한글 폰트가 있으면 경로 지정 권장)
    try:
        font = ImageFont.truetype("NanumGothic.ttf", font_size)
    except (OSError, IOError):
        try:
            # Windows 기본 한글 폰트 시도
            font = ImageFont.truetype("malgun.ttf", font_size)
        except (OSError, IOError):
            logger.warning("한글 폰트를 찾을 수 없습니다. 기본 폰트 사용.")
            font = ImageFont.load_default()

    total_height = len(lines) * (font_size + 20)
    start_y = (H - total_height) // 2

    for i, line in enumerate(lines):
        bbox = draw.textbbox((0, 0), line, font=font)
        text_w = bbox[2] - bbox[0]
        x = (W - text_w) // 2
        y = start_y + i * (font_size + 20)
        # 그림자
        draw.text((x + 3, y + 3), line, font=font, fill=shadow_color)
        # 텍스트
        draw.text((x, y), line, font=font, fill=text_color)

    rgb_img = img.convert("RGB")
    rgb_img.save(output_path)
    return output_path


class IntroOutroGenerator:
    """
    인트로/아웃트로 카드 영상 생성기

    고정 이미지를 지정 길이의 MP4 클립으로 변환합니다.
    """

    def __init__(self, config: AppConfig):
        self.cfg = config
        self.vc = config.video
        self.pc = config.project
        self.paths = config.paths

    def make_intro(self, output_path: str | Path) -> Path:
        """
        인트로 카드 영상 생성

        Returns:
            Path: 인트로 MP4 클립 경로
        """
        output_path = Path(output_path)
        duration = self.vc.intro_duration

        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
            tmp_img = Path(tmp.name)

        _add_text_to_image(
            template_path=Path(self.paths.intro_template),
            output_path=tmp_img,
            lines=[self.pc.channel_name, f"{self.pc.dog_a_name} & {self.pc.dog_b_name}"],
            font_size=90,
        )

        self._image_to_video(tmp_img, output_path, duration)
        tmp_img.unlink(missing_ok=True)
        logger.info(f"인트로 생성: {output_path.name} ({duration}초)")
        return output_path

    def make_outro(self, output_path: str | Path) -> Path:
        """
        아웃트로 카드 영상 생성

        Returns:
            Path: 아웃트로 MP4 클립 경로
        """
        output_path = Path(output_path)
        duration = self.vc.outro_duration

        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
            tmp_img = Path(tmp.name)

        _add_text_to_image(
            template_path=Path(self.paths.outro_template),
            output_path=tmp_img,
            lines=[
                "구독 & 좋아요",
                self.pc.channel_name,
                f"@{self.pc.channel_name}",
            ],
            font_size=80,
        )

        self._image_to_video(tmp_img, output_path, duration)
        tmp_img.unlink(missing_ok=True)
        logger.info(f"아웃트로 생성: {output_path.name} ({duration}초)")
        return output_path

    def _image_to_video(self, image_path: Path, output_path: Path, duration: float) -> None:
        """정지 이미지 → 고정 길이 MP4 변환"""
        run_ffmpeg([
            "-loop", "1",
            "-i", str(image_path),
            "-t", str(duration),
            "-vf", f"scale={self.vc.target_width}:{self.vc.target_height}",
            "-r", str(self.vc.fps),
            "-c:v", self.vc.codec,
            "-crf", str(self.vc.crf),
            "-pix_fmt", "yuv420p",
            "-an",  # 오디오 없음
            str(output_path),
        ])


if __name__ == "__main__":
    from core.config_loader import load_config
    import tempfile, os

    cfg = load_config()
    gen = IntroOutroGenerator(cfg)

    with tempfile.TemporaryDirectory() as tmpdir:
        intro = gen.make_intro(os.path.join(tmpdir, "intro.mp4"))
        outro = gen.make_outro(os.path.join(tmpdir, "outro.mp4"))
        print(f"인트로: {intro}")
        print(f"아웃트로: {outro}")
