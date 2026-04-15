"""
AutoDogShorts FFmpeg 명령 추상화 레이어
subprocess로 FFmpeg를 실행하고 returncode를 검사합니다.
로컬 tools/ffmpeg/bin/ 폴더가 있으면 우선 사용합니다.
"""

import os
import subprocess
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
from loguru import logger

load_dotenv()

# ─────────────────────────────────────────
# 바이너리 경로 해석
# ─────────────────────────────────────────

def _resolve_bin(env_key: str, fallback_name: str) -> str:
    """
    1) 환경변수(FFMPEG_PATH / FFPROBE_PATH) 확인
    2) 스크립트 루트 기준 tools/ffmpeg/bin/ 확인
    3) 시스템 PATH 폴백
    """
    # __file__ = modules/editor/ffmpeg_wrapper.py
    # .parent       = modules/editor/
    # .parent.parent = modules/
    # .parent.parent.parent = 프로젝트 루트 (tools/ 가 있는 곳)
    PROJECT_ROOT = Path(__file__).parent.parent.parent

    # 1. 환경변수
    env_val = os.getenv(env_key, "")
    if env_val:
        candidate = Path(env_val)
        if not candidate.is_absolute():
            candidate = (PROJECT_ROOT / candidate).resolve()
        if candidate.exists():
            logger.debug(f"{fallback_name} 바이너리: {candidate}")
            return str(candidate)
        logger.warning(f"{env_key} 경로를 찾을 수 없습니다: {candidate}")

    # 2. 로컬 tools/ffmpeg/bin/ 폴더
    local = PROJECT_ROOT / "tools" / "ffmpeg" / "bin" / (fallback_name + ".exe")
    if local.exists():
        logger.debug(f"{fallback_name} 바이너리(로컬): {local}")
        return str(local)

    # 3. 시스템 PATH 폴백
    return fallback_name


_FFMPEG_BIN: str = _resolve_bin("FFMPEG_PATH", "ffmpeg")
_FFPROBE_BIN: str = _resolve_bin("FFPROBE_PATH", "ffprobe")


def run_ffmpeg(args: list[str], timeout: int = 300) -> subprocess.CompletedProcess:
    """
    FFmpeg 명령 실행

    Args:
        args: ffmpeg 이후 인자 목록 (예: ["-i", "in.mp4", "out.mp4"])
        timeout: 최대 대기 시간 (초, 기본 5분)

    Returns:
        CompletedProcess 객체

    Raises:
        RuntimeError: FFmpeg 실행 실패 (returncode != 0)
        FileNotFoundError: ffmpeg 바이너리를 찾을 수 없을 때
    """
    cmd = [_FFMPEG_BIN, "-y"] + args  # -y: 기존 파일 덮어쓰기
    logger.debug(f"FFmpeg 실행: {' '.join(cmd)}")

    result = subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=timeout,
    )

    if result.returncode != 0:
        stderr_text = result.stderr.decode("utf-8", errors="replace")
        logger.error(f"FFmpeg 오류 (returncode={result.returncode}):\n{stderr_text}")
        raise RuntimeError(
            f"FFmpeg 실패 (returncode={result.returncode}): {stderr_text[-500:]}"
        )

    return result


def probe_video(video_path: str | Path) -> dict:
    """
    ffprobe로 영상 메타데이터를 JSON으로 반환

    Args:
        video_path: 대상 영상 파일 경로

    Returns:
        ffprobe JSON 출력의 파싱된 dict
    """
    import json

    cmd = [
        _FFPROBE_BIN, "-v", "quiet",
        "-print_format", "json",
        "-show_streams", "-show_format",
        str(video_path),
    ]
    logger.debug(f"ffprobe 실행: {video_path}")

    result = subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=30,
    )
    if result.returncode != 0:
        err = result.stderr.decode("utf-8", errors="replace")
        raise RuntimeError(f"ffprobe 실패: {err}")

    return json.loads(result.stdout)


def extract_clip(
    input_path: str | Path,
    output_path: str | Path,
    start: float,
    duration: float,
    codec: str = "libx264",
    crf: int = 18,
) -> Path:
    """
    영상에서 구간 클립 추출

    Args:
        input_path: 원본 영상
        output_path: 출력 경로
        start: 시작 시간 (초)
        duration: 길이 (초)
        codec: 비디오 코덱
        crf: 화질 파라미터

    Returns:
        Path: 생성된 클립 파일 경로
    """
    output_path = Path(output_path)
    run_ffmpeg([
        "-ss", str(start),
        "-i", str(input_path),
        "-t", str(duration),
        "-c:v", codec,
        "-crf", str(crf),
        "-c:a", "aac",
        "-preset", "fast",
        str(output_path),
    ])
    logger.debug(f"클립 추출: {start:.2f}s + {duration:.2f}s → {output_path.name}")
    return output_path


def scale_and_pad(
    input_path: str | Path,
    output_path: str | Path,
    width: int,
    height: int,
    codec: str = "libx264",
    crf: int = 18,
) -> Path:
    """
    영상을 9:16 비율로 스케일 + 패딩 (letterbox/pillarbox)

    Args:
        input_path: 원본 영상
        output_path: 출력 경로
        width: 목표 너비 (예: 1080)
        height: 목표 높이 (예: 1920)
        codec: 비디오 코덱
        crf: 화질

    Returns:
        Path: 변환된 파일 경로
    """
    output_path = Path(output_path)
    vf = (
        f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
        f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:black"
    )
    run_ffmpeg([
        "-i", str(input_path),
        "-vf", vf,
        "-c:v", codec,
        "-crf", str(crf),
        "-c:a", "aac",
        "-preset", "fast",
        str(output_path),
    ])
    return output_path


def concat_videos(
    input_paths: list[Path],
    output_path: str | Path,
    codec: str = "libx264",
    crf: int = 18,
) -> Path:
    """
    여러 영상 파일을 순서대로 이어붙이기

    Args:
        input_paths: 이어붙일 영상 파일 목록 (순서 중요)
        output_path: 출력 경로
        codec: 비디오 코덱
        crf: 화질

    Returns:
        Path: 이어붙인 파일 경로
    """
    output_path = Path(output_path)

    # concat demuxer 용 텍스트 파일 작성
    concat_list = output_path.parent / "_concat_list.txt"
    with open(concat_list, "w", encoding="utf-8") as f:
        for p in input_paths:
            f.write(f"file '{p.resolve()}'\n")

    try:
        run_ffmpeg([
            "-f", "concat",
            "-safe", "0",
            "-i", str(concat_list),
            "-c:v", codec,
            "-crf", str(crf),
            "-c:a", "aac",
            "-preset", "fast",
            str(output_path),
        ])
    finally:
        concat_list.unlink(missing_ok=True)

    logger.debug(f"영상 {len(input_paths)}개 병합 → {output_path.name}")
    return output_path


if __name__ == "__main__":
    print("FFmpeg 버전 확인:")
    result = subprocess.run([_FFMPEG_BIN, "-version"], capture_output=True, text=True)
    print(result.stdout.split("\n")[0])
