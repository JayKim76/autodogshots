"""
AutoDogShorts Ken Burns 영상 생성기
두 강아지 이미지에 Ken Burns 카메라 무브먼트(줌인/아웃/패닝)를 적용하고
xfade 전환 효과로 이어붙여, 슬라이드쇼가 아닌 역동적인 영상을 생성합니다.

구조:
  Shot 1 (2.5s) : 두 강아지 나란히 + gentle zoom
  Shot 2 (3.0s) : 강아지 A 풀스크린 + 얼굴 줌인
  Shot 3 (2.5s) : 강아지 B 풀스크린 + 패닝
  Shot 4 (2.0s) : 강아지 A + 줌아웃 (후퇴 효과)
  Shot 5 (2.0s) : 강아지 B + 줌인
  Shot 6 (2.5s) : 두 강아지 나란히 + 패닝
  ---
  Raw total : ~14.5s  →  xfade 5회 × 0.4s 오버랩 = 실제 ~12.5s
"""

import random
import shutil
import tempfile
from pathlib import Path
from typing import Literal

from loguru import logger
from PIL import Image, ImageEnhance, ImageFilter

from modules.editor.ffmpeg_wrapper import run_ffmpeg

# ─────────────────────────────────────────────────────────────────────
# 상수
# ─────────────────────────────────────────────────────────────────────
W, H = 1080, 1920  # 9:16 숏츠 해상도

# 샷 구성 — (촬영 대상, Ken Burns 효과, 기본 길이(초))
_SHOT_PLANS = [
    ("split",  "gentle_zoom",  2.5),   # 두 강아지 나란히 오프닝
    ("full_a", "zoom_in_top",  3.0),   # A 강아지 얼굴 줌인
    ("full_b", "pan_right",    2.5),   # B 강아지 패닝
    ("full_a", "zoom_out",     2.0),   # A 강아지 풀아웃
    ("full_b", "zoom_in",      2.0),   # B 강아지 클로즈업
    ("split",  "drift",        2.5),   # 두 강아지 마무리 드리프트
]

# xfade 전환 타입 순서 (매번 다른 전환)
_TRANSITIONS = ["fade", "wiperight", "fade", "slideleft", "fade"]


# ─────────────────────────────────────────────────────────────────────
# PIL 이미지 합성
# ─────────────────────────────────────────────────────────────────────

def _fit_fill(img: Image.Image, w: int, h: int) -> Image.Image:
    """이미지를 w×h에 꽉 채우도록 비율 유지 크롭"""
    img_r = img.width / img.height
    tgt_r = w / h
    if img_r > tgt_r:          # 원본이 더 넓음 → 높이 맞추고 좌우 크롭
        new_h, new_w = h, int(img_r * h)
    else:                       # 원본이 더 좁음 → 너비 맞추고 상하 크롭
        new_w, new_h = w, int(w / img_r)
    img = img.resize((new_w, new_h), Image.LANCZOS)
    left = (new_w - w) // 2
    top  = (new_h - h) // 3    # 얼굴이 주로 상단에 있으므로 약간 위쪽으로 크롭
    top  = max(0, min(top, new_h - h))
    return img.crop((left, top, left + w, top + h))


def _compose_full(img: Image.Image) -> Image.Image:
    """단일 강아지 이미지를 1080×1920으로 변환"""
    return _fit_fill(img, W, H)


def _compose_split(img_a: Image.Image, img_b: Image.Image) -> Image.Image:
    """두 강아지를 위/아래(1080×960 씩) 스택 배치"""
    half_h = H // 2
    top  = _fit_fill(img_a, W, half_h)
    bot  = _fit_fill(img_b, W, half_h)

    # 중간 구분선 (3px 흰색)
    canvas = Image.new("RGB", (W, H), (255, 255, 255))
    canvas.paste(top, (0, 0))
    canvas.paste(bot, (0, half_h + 3))
    return canvas


# ─────────────────────────────────────────────────────────────────────
# FFmpeg Ken Burns + xfade
# ─────────────────────────────────────────────────────────────────────

def _kenburns_vf(effect: str, duration: float, fps: int) -> str:
    """Ken Burns 효과별 FFmpeg vf 필터 문자열 반환"""
    frames = max(1, int(duration * fps))

    if effect == "zoom_in":
        z = f"min(1.0+0.4*on/{frames},1.4)"
        x = "iw/2-(iw/zoom/2)"
        y = "ih/2-(ih/zoom/2)"
    elif effect == "zoom_in_top":
        # 얼굴(상단)으로 줌인
        z = f"min(1.0+0.5*on/{frames},1.5)"
        x = "iw/2-(iw/zoom/2)"
        y = "0"
    elif effect == "zoom_out":
        # 1.4 → 1.0 풀아웃
        z = f"max(1.4-0.4*on/{frames},1.0)"
        x = "iw/2-(iw/zoom/2)"
        y = "ih/2-(ih/zoom/2)"
    elif effect == "pan_right":
        # 고정 줌, 왼→오 패닝
        z = "1.25"
        x = f"min(iw*(1-1/1.25)*on/{frames},iw*(1-1/1.25))"
        y = "ih/2-(ih/zoom/2)"
    elif effect == "pan_left":
        # 고정 줌, 오→왼 패닝
        z = "1.25"
        x = f"max(iw*(1-1/1.25)*(1-on/{frames}),0)"
        y = "ih/2-(ih/zoom/2)"
    elif effect == "gentle_zoom":
        # 스플릿 화면용 아주 완만한 줌
        z = f"min(1.0+0.1*on/{frames},1.1)"
        x = "iw/2-(iw/zoom/2)"
        y = "ih/2-(ih/zoom/2)"
    elif effect == "drift":
        # 대각선 드리프트
        z = "1.15"
        x = f"iw*(1-1/1.15)*on/{frames}/2"
        y = f"ih*(1-1/1.15)*on/{frames}/2"
    else:
        z = f"min(1.0+0.3*on/{frames},1.3)"
        x = "iw/2-(iw/zoom/2)"
        y = "ih/2-(ih/zoom/2)"

    # 2× 업스케일 → zoompan → 원본 해상도로 출력 (업스케일 시 화질 보존)
    return (
        f"scale={W*2}:{H*2},"
        f"zoompan=z='{z}':x='{x}':y='{y}':"
        f"d={frames}:s={W}x{H}:fps={fps},"
        f"eq=saturation=1.2,"          # 채도 약간 부스트
        f"vignette=PI/5,"              # 비네팅 (영화감)
        f"setsar=1"
    )


def _make_clip(
    img_path: Path,
    output_path: Path,
    effect: str,
    duration: float,
    fps: int = 30,
    codec: str = "libx264",
    crf: int = 18,
) -> None:
    """정지 이미지에 Ken Burns를 적용해 MP4 클립 생성"""
    vf = _kenburns_vf(effect, duration, fps)
    run_ffmpeg([
        "-loop", "1",
        "-i", str(img_path),
        "-t", str(duration),
        "-vf", vf,
        "-c:v", codec,
        "-crf", str(crf),
        "-preset", "fast",
        "-pix_fmt", "yuv420p",
        "-an",
        str(output_path),
    ], timeout=120)


def _chain_xfade(
    clips: list[Path],
    durations: list[float],
    output_path: Path,
    fade_sec: float = 0.4,
    codec: str = "libx264",
    crf: int = 18,
) -> None:
    """N개 클립을 xfade로 체이닝한 최종 영상 생성"""
    n = len(clips)
    if n == 1:
        shutil.copy2(clips[0], output_path)
        return

    # FFmpeg 입력 인자 구성
    args: list[str] = []
    for clip in clips:
        args += ["-i", str(clip)]

    # filter_complex 구성
    parts: list[str] = []
    offset = 0.0
    for i in range(n - 1):
        in1 = f"[{i}:v]" if i == 0 else f"[xf{i-1}]"
        in2 = f"[{i + 1}:v]"
        out = "[vout]" if i == n - 2 else f"[xf{i}]"
        offset += durations[i] - fade_sec
        trans = _TRANSITIONS[i % len(_TRANSITIONS)]
        parts.append(
            f"{in1}{in2}xfade=transition={trans}:"
            f"duration={fade_sec}:offset={offset:.4f}{out}"
        )

    args += [
        "-filter_complex", ";".join(parts),
        "-map", "[vout]",
        "-c:v", codec,
        "-crf", str(crf),
        "-preset", "fast",
        "-pix_fmt", "yuv420p",
        "-an",
        str(output_path),
    ]
    run_ffmpeg(args, timeout=300)


# ─────────────────────────────────────────────────────────────────────
# 메인 클래스
# ─────────────────────────────────────────────────────────────────────

class KenBurnsCreator:
    """
    두 강아지 이미지를 받아 역동적인 Ken Burns 숏츠 영상을 생성합니다.

    Args:
        fps: 출력 프레임레이트 (기본 30)
        codec: 비디오 코덱
        crf: 화질 (낮을수록 고화질)
        fade_sec: 씬 간 xfade 길이
        randomize_shots: True면 샷 순서를 무작위로 섞음
    """

    def __init__(
        self,
        fps: int = 30,
        codec: str = "libx264",
        crf: int = 18,
        fade_sec: float = 0.4,
        randomize_shots: bool = True,
    ):
        self.fps = fps
        self.codec = codec
        self.crf = crf
        self.fade_sec = fade_sec
        self.randomize_shots = randomize_shots

    def create(
        self,
        img_a_path: str | Path,
        img_b_path: str | Path,
        output_path: str | Path,
    ) -> Path:
        """
        두 강아지 이미지로 Ken Burns 영상 생성

        Args:
            img_a_path: 강아지 A 이미지 경로
            img_b_path: 강아지 B 이미지 경로
            output_path: 출력 MP4 경로

        Returns:
            Path: 생성된 영상 경로
        """
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        img_a = Image.open(img_a_path).convert("RGB")
        img_b = Image.open(img_b_path).convert("RGB")

        shots = list(_SHOT_PLANS)
        if self.randomize_shots:
            # 중간 샷(인덱스 1~4)만 섞고 첫/마지막 스플릿은 고정
            middle = shots[1:-1]
            random.shuffle(middle)
            shots = [shots[0]] + middle + [shots[-1]]

        with tempfile.TemporaryDirectory() as _tmp:
            tmpdir = Path(_tmp)

            clip_paths: list[Path] = []
            durations: list[float]  = []

            for i, (comp, effect, dur) in enumerate(shots):
                # ── PIL 합성 이미지 저장 ──────────────────────────
                if comp == "split":
                    pil_img = _compose_split(img_a, img_b)
                elif comp == "full_a":
                    pil_img = _compose_full(img_a)
                else:  # full_b
                    pil_img = _compose_full(img_b)

                img_path = tmpdir / f"frame_{i:02d}.png"
                pil_img.save(img_path, "PNG")

                # ── Ken Burns 클립 생성 ────────────────────────────
                clip_path = tmpdir / f"clip_{i:02d}.mp4"
                logger.debug(f"Shot {i+1}/{len(shots)}: {comp} / {effect} / {dur:.1f}s")
                _make_clip(img_path, clip_path, effect, dur,
                           self.fps, self.codec, self.crf)
                clip_paths.append(clip_path)
                durations.append(dur)

            # ── xfade 체이닝 ──────────────────────────────────────
            logger.info(f"xfade 체이닝: {len(clip_paths)}개 클립")
            _chain_xfade(
                clip_paths, durations, output_path,
                self.fade_sec, self.codec, self.crf,
            )

        total_sec = sum(durations) - self.fade_sec * (len(durations) - 1)
        logger.info(
            f"Ken Burns 영상 완성: {output_path.name}  "
            f"({total_sec:.1f}초 / {len(shots)}샷)"
        )
        return output_path


# ─────────────────────────────────────────────────────────────────────
# Stand-alone 테스트
# ─────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    import sys
    if len(sys.argv) < 4:
        print("사용법: python kenburns_creator.py <이미지A> <이미지B> <출력.mp4>")
        sys.exit(1)

    creator = KenBurnsCreator()
    out = creator.create(sys.argv[1], sys.argv[2], sys.argv[3])
    print(f"완성: {out}")
