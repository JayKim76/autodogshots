"""
AutoDogShorts BGM + 원본 오디오 믹서
FFmpeg amix 필터로 BGM과 원본 사운드를 혼합합니다.
"""

from pathlib import Path
from typing import Optional

from loguru import logger

from core.config_loader import AppConfig
from modules.editor.ffmpeg_wrapper import run_ffmpeg


class AudioMixer:
    """
    BGM + 원본 오디오 믹서

    FFmpeg filter_complex를 사용하여:
    - 원본 오디오 볼륨 조정
    - BGM 볼륨 조정 + 페이드인/아웃 적용
    - amix로 두 트랙 혼합
    """

    def __init__(self, config: AppConfig):
        self.cfg = config
        self.bc = config.bgm
        self.vc = config.video

    def mix(
        self,
        video_path: str | Path,
        bgm_path: str | Path,
        output_path: Optional[str | Path] = None,
    ) -> Path:
        """
        BGM과 원본 오디오 믹싱

        Args:
            video_path: 편집 완료된 영상 (오디오 포함)
            bgm_path: BGM 오디오 파일
            output_path: 출력 경로 (None이면 _mixed 접미사)

        Returns:
            Path: 믹싱된 영상 파일 경로

        Raises:
            RuntimeError: FFmpeg 오류
        """
        video_path = Path(video_path)
        bgm_path = Path(bgm_path)

        if output_path is None:
            output_path = video_path.with_stem(video_path.stem + "_mixed")
        output_path = Path(output_path)

        orig_db = self.bc.original_audio_db       # 원본 볼륨 (dBFS)
        bgm_db = self.bc.master_volume_db          # BGM 볼륨 (dBFS)
        fade_in = self.bc.fade_in_sec
        fade_out = self.bc.fade_out_sec

        # 영상 길이 추출
        video_duration = self._get_duration(video_path)
        fade_out_start = max(0.0, video_duration - fade_out)

        if self.bc.keep_original_audio:
            # 원본 오디오 + BGM 믹싱
            filter_complex = (
                f"[0:a]volume={orig_db}dB[orig];"
                f"[1:a]volume={bgm_db}dB,"
                f"afade=t=in:st=0:d={fade_in},"
                f"afade=t=out:st={fade_out_start:.2f}:d={fade_out}[bgm];"
                f"[orig][bgm]amix=inputs=2:duration=first:dropout_transition=3[aout]"
            )
            run_ffmpeg([
                "-i", str(video_path),
                "-i", str(bgm_path),
                "-filter_complex", filter_complex,
                "-map", "0:v",
                "-map", "[aout]",
                "-c:v", "copy",
                "-c:a", "aac",
                "-shortest",
                str(output_path),
            ])
        else:
            # BGM만 사용 (원본 오디오 제거)
            filter_complex = (
                f"[1:a]volume={bgm_db}dB,"
                f"afade=t=in:st=0:d={fade_in},"
                f"afade=t=out:st={fade_out_start:.2f}:d={fade_out}[bgm]"
            )
            run_ffmpeg([
                "-i", str(video_path),
                "-i", str(bgm_path),
                "-filter_complex", filter_complex,
                "-map", "0:v",
                "-map", "[bgm]",
                "-c:v", "copy",
                "-c:a", "aac",
                "-shortest",
                str(output_path),
            ])

        logger.info(
            f"오디오 믹싱 완료: {video_path.name} + {bgm_path.name} "
            f"→ {output_path.name}"
        )
        return output_path

    def _get_duration(self, video_path: Path) -> float:
        """ffprobe로 영상 길이 조회"""
        import subprocess
        import json

        result = subprocess.run(
            [
                "ffprobe", "-v", "quiet",
                "-print_format", "json",
                "-show_format",
                str(video_path),
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=30,
        )
        if result.returncode != 0:
            logger.warning("ffprobe 실패. 기본 길이 60초 사용.")
            return 60.0

        data = json.loads(result.stdout)
        return float(data.get("format", {}).get("duration", 60.0))


if __name__ == "__main__":
    import sys
    from core.config_loader import load_config

    if len(sys.argv) < 3:
        print("사용법: python modules/bgm/audio_mixer.py <영상파일> <bgm파일> [출력파일]")
        sys.exit(1)

    cfg = load_config()
    mixer = AudioMixer(cfg)
    out = mixer.mix(
        sys.argv[1],
        sys.argv[2],
        sys.argv[3] if len(sys.argv) > 3 else None,
    )
    print(f"믹싱 완료: {out}")
