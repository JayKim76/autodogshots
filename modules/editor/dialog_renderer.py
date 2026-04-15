"""
AutoDogShorts 대화 씬 이미지 렌더러
하나의 DialogLine을 받아 두 강아지 이미지 + 말풍선 + 자막이 합성된
1080×1920 씬 이미지를 생성합니다.
"""

import textwrap
from pathlib import Path
from typing import Optional, Tuple

import numpy as np
from loguru import logger
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

from modules.story.episode_generator import DialogLine, Episode


# ─────────────────────────────────────────────────────────────────────
# 상수
# ─────────────────────────────────────────────────────────────────────

W, H = 1080, 1920          # 9:16 숏츠 해상도
BG_COLOR   = (18, 18, 28)   # 배경 (거의 검정)
CAPTION_BG = (0, 0, 0, 190) # 자막 배경 반투명

# 감정별 배경 그라디언트 색상
EMOTION_COLORS: dict[str, Tuple[int, int, int]] = {
    "happy":     (255, 220, 80),
    "excited":   (255, 140, 0),
    "surprised": (100, 200, 255),
    "angry":     (255, 80,  80),
    "sad":       (100, 130, 200),
    "smug":      (200, 100, 255),
    "confused":  (180, 180, 100),
    "shy":       (255, 180, 200),
    "sleepy":    (130, 150, 180),
}


def _load_font(size: int) -> ImageFont.FreeTypeFont:
    """한글 폰트를 크기별로 로드. 없으면 기본 폰트."""
    candidates = [
        "malgun.ttf",              # Windows 기본 한글
        "malgunbd.ttf",            # Windows 한글 Bold
        "NanumGothic.ttf",
        "NanumGothicBold.ttf",
        "C:/Windows/Fonts/malgun.ttf",
        "C:/Windows/Fonts/malgunbd.ttf",
    ]
    for name in candidates:
        try:
            return ImageFont.truetype(name, size)
        except (OSError, IOError):
            continue
    return ImageFont.load_default()


def _draw_rounded_rect(
    draw: ImageDraw.Draw,
    xy: Tuple[int, int, int, int],
    radius: int,
    fill: Tuple,
    outline: Optional[Tuple] = None,
    outline_width: int = 0,
) -> None:
    """둥근 모서리 사각형 그리기"""
    x0, y0, x1, y1 = xy
    draw.rounded_rectangle(xy, radius=radius, fill=fill,
                           outline=outline, width=outline_width)


def _fit_image(img: Image.Image, max_w: int, max_h: int) -> Image.Image:
    """비율 유지하며 최대 크기에 맞게 리사이즈"""
    img.thumbnail((max_w, max_h), Image.LANCZOS)
    return img


def _add_glow(img: Image.Image, color: Tuple[int, int, int], radius: int = 30) -> Image.Image:
    """이미지 가장자리에 발광 효과 추가"""
    glow = Image.new("RGBA", img.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(glow)
    w, h = img.size
    # 반투명 컬러 사각형 레이어
    overlay_color = (*color, 60)
    for i in range(radius, 0, -5):
        alpha = int(60 * (1 - i / radius))
        draw.rectangle(
            [i, i, w - i, h - i],
            outline=(*color, alpha),
            width=3,
        )
    result = Image.alpha_composite(img.convert("RGBA"), glow)
    return result


class SceneRenderer:
    """
    한 에피소드의 모든 씬 이미지를 렌더링합니다.

    씬 레이아웃:
    ┌────────────────────────┐
    │  [상대방 강아지 - 작게] │  ← 상단 1/3 (흐림 + 어둡게)
    │  [주제 뱃지]           │
    │────────────────────────│
    │  [화자 강아지 - 크게]  │  ← 중하단 (선명, 발광 효과)
    │────────────────────────│
    │  [자막바]              │  ← 하단 고정
    └────────────────────────┘
    """

    SPEAKER_IMG_W    = 900    # 화자 이미지 최대 너비
    SPEAKER_IMG_H    = 900    # 화자 이미지 최대 높이
    LISTENER_IMG_W   = 380    # 상대방 이미지 최대 너비
    LISTENER_IMG_H   = 380    # 상대방 이미지 최대 높이
    CAPTION_HEIGHT   = 260    # 자막 영역 높이
    BADGE_H          = 70     # 상단 주제 뱃지 높이

    def __init__(
        self,
        img_a_path: str | Path,
        img_b_path: str | Path,
    ):
        self.img_a = Image.open(img_a_path).convert("RGBA")
        self.img_b = Image.open(img_b_path).convert("RGBA")
        logger.debug(f"렌더러 초기화: A={Path(img_a_path).name}, B={Path(img_b_path).name}")

    def render_all(
        self,
        episode: Episode,
        output_dir: Path,
    ) -> list[Path]:
        """
        에피소드 전체 씬 이미지를 렌더링합니다.

        Args:
            episode: 생성된 에피소드 대본
            output_dir: 씬 이미지를 저장할 폴더

        Returns:
            list[Path]: 각 씬 이미지 파일 경로 목록 (순서 중요)
        """
        output_dir.mkdir(parents=True, exist_ok=True)
        paths: list[Path] = []

        # 타이틀 씬
        title_path = output_dir / "scene_title.png"
        self._render_title_scene(episode, title_path)
        paths.append(title_path)

        # 대화 씬
        for i, line in enumerate(episode.lines):
            scene_path = output_dir / f"scene_{i:03d}.png"
            self._render_dialog_scene(episode, line, i, scene_path)
            paths.append(scene_path)

        logger.info(f"씬 렌더링 완료: {len(paths)}개 이미지 → {output_dir}")
        return paths

    # ─────────────────────────────────────────────────────────────────
    # 내부 렌더링 메서드
    # ─────────────────────────────────────────────────────────────────

    def _make_canvas(self, emotion: str = "happy") -> Image.Image:
        """에피소드 배경 캔버스 생성 (감정별 그라디언트)"""
        canvas = Image.new("RGBA", (W, H), BG_COLOR)
        accent = EMOTION_COLORS.get(emotion, (100, 200, 255))

        # 상단 컬러 그라디언트 (반투명 오버레이)
        grad = Image.new("RGBA", (W, H // 2), (0, 0, 0, 0))
        grad_draw = ImageDraw.Draw(grad)
        for y in range(H // 2):
            alpha = int(80 * (1 - y / (H // 2)))
            grad_draw.line([(0, y), (W, y)], fill=(*accent, alpha))
        canvas.paste(grad, (0, 0), grad)
        return canvas

    def _render_title_scene(self, episode: Episode, output_path: Path) -> None:
        """에피소드 타이틀 씬 (첫 컷)"""
        canvas = self._make_canvas("excited")
        draw = ImageDraw.Draw(canvas)

        # 두 강아지 나란히 배치
        a_img = _fit_image(self.img_a.copy(), 480, 700)
        b_img = _fit_image(self.img_b.copy(), 480, 700)

        aw, ah = a_img.size
        bw, bh = b_img.size

        a_x = (W // 4) - aw // 2
        b_x = (3 * W // 4) - bw // 2
        img_y = 400

        canvas.paste(a_img, (a_x, img_y), a_img)
        canvas.paste(b_img, (b_x, img_y), b_img)

        # VS 텍스트
        vs_font = _load_font(120)
        _draw_text_centered(draw, "VS", W // 2, img_y + 300, vs_font,
                            fill=(255, 220, 80), stroke_width=4, stroke_fill=(0, 0, 0))

        # 이름 표시
        name_font = _load_font(64)
        _draw_text_centered(draw, episode.dog_a_name, a_x + aw // 2, img_y + ah + 20,
                            name_font, fill=(255, 255, 255))
        _draw_text_centered(draw, episode.dog_b_name, b_x + bw // 2, img_y + bh + 20,
                            name_font, fill=(255, 255, 255))

        # 에피소드 타이틀
        title_font = _load_font(76)
        _draw_text_centered(draw, episode.title, W // 2, 240,
                            title_font, fill=(255, 255, 255), stroke_width=3, stroke_fill=(0, 0, 0))

        canvas.convert("RGB").save(output_path, "PNG")

    def _render_dialog_scene(
        self,
        episode: Episode,
        line: DialogLine,
        idx: int,
        output_path: Path,
    ) -> None:
        """대화 씬 하나 렌더링"""
        is_a_speaking = (line.speaker == episode.dog_a_name)
        speaker_img = self.img_a.copy() if is_a_speaking else self.img_b.copy()
        listener_img = self.img_b.copy() if is_a_speaking else self.img_a.copy()
        speaker_name = line.speaker
        emotion = line.emotion
        accent = EMOTION_COLORS.get(emotion, (100, 200, 255))

        canvas = self._make_canvas(emotion)
        draw = ImageDraw.Draw(canvas)

        # ── 1. 상대방 (상단, 흐리게 작게) ──────────────────────────
        listener = _fit_image(listener_img, self.LISTENER_IMG_W, self.LISTENER_IMG_H)
        listener = listener.filter(ImageFilter.GaussianBlur(radius=2))
        # 어둡게
        enhancer = ImageEnhance.Brightness(listener)
        listener = enhancer.enhance(0.6)
        lw, lh = listener.size
        listener_x = (W - lw) // 2
        listener_y = 80
        canvas.paste(listener, (listener_x, listener_y), listener)

        # 상대방 이름
        small_font = _load_font(42)
        _draw_text_centered(draw, ("..." if is_a_speaking else "...") + episode.dog_b_name if is_a_speaking else episode.dog_a_name,
                            listener_x + lw // 2, listener_y + lh + 10,
                            small_font, fill=(180, 180, 180))

        # ── 2. 화자 강아지 (중하단, 크게) ───────────────────────────
        speaker = _fit_image(speaker_img, self.SPEAKER_IMG_W, self.SPEAKER_IMG_H)
        sw, sh = speaker.size
        speaker_x = (W - sw) // 2
        speaker_y = H - self.CAPTION_HEIGHT - sh - 40
        canvas.paste(speaker, (speaker_x, speaker_y), speaker)

        # 발광 테두리 (감정 컬러)
        glow_rect = [speaker_x - 8, speaker_y - 8, speaker_x + sw + 8, speaker_y + sh + 8]
        draw.rounded_rectangle(glow_rect, radius=30,
                               outline=(*accent, 200), width=6)

        # 화자 이름 뱃지
        badge_font = _load_font(52)
        badge_text = f"{line.emotion_emoji} {speaker_name}"
        bbox = draw.textbbox((0, 0), badge_text, font=badge_font)
        bw_ = bbox[2] - bbox[0] + 48
        bh_ = 60
        bx = (W - bw_) // 2
        by = speaker_y - bh_ - 12
        _draw_rounded_rect(draw, (bx, by, bx + bw_, by + bh_), 30,
                           fill=(*accent, 220), outline=(255, 255, 255, 180), outline_width=2)
        _draw_text_centered(draw, badge_text, W // 2, by + bh_ // 2 - 4,
                            badge_font, fill=(0, 0, 0))

        # ── 3. 자막 바 ───────────────────────────────────────────────
        self._draw_caption(draw, line, accent)

        # ── 4. 씬 번호 표시 (우상단, 작게) ──────────────────────────
        num_font = _load_font(36)
        draw.text((W - 80, 40), f"{idx + 1}", font=num_font,
                  fill=(255, 255, 255, 120))

        canvas.convert("RGB").save(output_path, "PNG")

    def _draw_caption(
        self,
        draw: ImageDraw.Draw,
        line: DialogLine,
        accent: Tuple[int, int, int],
    ) -> None:
        """하단 자막 바 그리기"""
        cap_y = H - self.CAPTION_HEIGHT
        # 배경 반투명 사각형
        cap_bg = Image.new("RGBA", (W, self.CAPTION_HEIGHT), (0, 0, 0, 0))
        bg_draw = ImageDraw.Draw(cap_bg)
        bg_draw.rectangle([0, 0, W, self.CAPTION_HEIGHT], fill=(10, 10, 20, 210))
        # 상단 경계선 (감정 컬러)
        bg_draw.rectangle([0, 0, W, 5], fill=(*accent, 255))
        # 이것을 캔버스에 합성하려면 draw가 아닌 canvas 레벨에서 해야 함
        # 단순화: draw를 통해 직접 그리기
        draw.rectangle([0, cap_y, W, H], fill=(10, 10, 20, 210))
        draw.rectangle([0, cap_y, W, cap_y + 5], fill=(*accent, 255))

        # 자막 텍스트 (줄 바꿈 처리)
        caption_font = _load_font(66)
        wrapped = textwrap.fill(line.text, width=16)
        lines_ = wrapped.split("\n")
        total_h = len(lines_) * 80
        text_y = cap_y + (self.CAPTION_HEIGHT - total_h) // 2

        for txt_line in lines_:
            bbox = draw.textbbox((0, 0), txt_line, font=caption_font)
            tw = bbox[2] - bbox[0]
            tx = (W - tw) // 2
            # 그림자
            draw.text((tx + 3, text_y + 3), txt_line, font=caption_font,
                      fill=(0, 0, 0, 200))
            # 본문
            draw.text((tx, text_y), txt_line, font=caption_font,
                      fill=(255, 255, 255, 255))
            text_y += 80


# ─────────────────────────────────────────────────────────────────────
# 유틸
# ─────────────────────────────────────────────────────────────────────

def _draw_text_centered(
    draw: ImageDraw.Draw,
    text: str,
    cx: int,
    cy: int,
    font: ImageFont.FreeTypeFont,
    fill: Tuple = (255, 255, 255),
    stroke_width: int = 0,
    stroke_fill: Tuple = (0, 0, 0),
) -> None:
    bbox = draw.textbbox((0, 0), text, font=font)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    x, y = cx - tw // 2, cy - th // 2
    if stroke_width:
        draw.text((x, y), text, font=font, fill=stroke_fill,
                  stroke_width=stroke_width, stroke_fill=stroke_fill)
    draw.text((x, y), text, font=font, fill=fill)


if __name__ == "__main__":
    import sys
    import tempfile
    from modules.story.topic_picker import TopicPicker
    from modules.story.episode_generator import EpisodeGenerator

    if len(sys.argv) < 3:
        print("사용법: python dialog_renderer.py <이미지A> <이미지B>")
        sys.exit(1)

    topic = TopicPicker("./logs").pick()
    ep = EpisodeGenerator("콩이", "팥이").generate(topic)
    renderer = SceneRenderer(sys.argv[1], sys.argv[2])

    with tempfile.TemporaryDirectory() as tmpdir:
        paths = renderer.render_all(ep, Path(tmpdir))
        print(f"씬 이미지 {len(paths)}개 생성:")
        for p in paths:
            print(f"  {p.name}")
