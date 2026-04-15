"""
AutoDogShorts 슬로우모션 처리 모듈
FFmpeg setpts 필터로 영상 속도를 줄입니다.
"""

from pathlib import Path

from loguru import logger

from core.config_loader import AppConfig
from modules.editor.ffmpeg_wrapper import run_ffmpeg


class SlowMotionProcessor:
    """
    슬로우모션 처리기

    PTS(Presentation TimeStamp) 배율을 조정하여 속도를 줄입니다.
    오디오는 atempo 필터로 동기화합니다.
    """

    def __init__(self, config: AppConfig):
        self.cfg = config
        self.speed = config.editor.slow_motion_speed  # 예: 0.4 → 40% 속도

    def apply(
        self,
        input_path: str | Path,
        output_path: str | Path,
        speed: float | None = None,
    ) -> Path:
        """
        슬로우모션 적용

        Args:
            input_path: 원본 클립 경로
            output_path: 출력 경로
            speed: 재생 속도 배율 (None이면 config 값 사용)

        Returns:
            Path: 슬로우모션 적용된 파일 경로

        Raises:
            RuntimeError: FFmpeg 오류
        """
        input_path = Path(input_path)
        output_path = Path(output_path)
        speed = speed if speed is not None else self.speed

        # PTS 배율 = 1/speed (속도를 낮추면 PTS가 늘어남)
        pts_factor = 1.0 / speed

        # atempo는 0.5~2.0 범위만 지원 → 필요 시 체이닝
        atempo_filters = _build_atempo_chain(speed)
        audio_filter = ",".join(atempo_filters)

        vf = f"setpts={pts_factor:.4f}*PTS"
        af = audio_filter

        run_ffmpeg([
            "-i", str(input_path),
            "-vf", vf,
            "-af", af,
            "-c:v", self.cfg.video.codec,
            "-crf", str(self.cfg.video.crf),
            "-c:a", "aac",
            "-preset", "fast",
            str(output_path),
        ])

        logger.info(
            f"슬로우모션 적용: {input_path.name} "
            f"→ {output_path.name} (speed={speed}x)"
        )
        return output_path


def _build_atempo_chain(speed: float) -> list[str]:
    """
    atempo 필터 체인 생성 (범위 0.5~2.0 제한 우회)

    예: speed=0.25 → ["atempo=0.5", "atempo=0.5"]
    """
    filters: list[str] = []
    remaining = speed
    while remaining < 0.5:
        filters.append("atempo=0.5")
        remaining /= 0.5
    filters.append(f"atempo={remaining:.4f}")
    return filters


if __name__ == "__main__":
    import sys
    from core.config_loader import load_config

    if len(sys.argv) < 3:
        print("사용법: python modules/editor/slow_motion.py <입력파일> <출력파일>")
        sys.exit(1)

    cfg = load_config()
    processor = SlowMotionProcessor(cfg)
    result = processor.apply(sys.argv[1], sys.argv[2])
    print(f"슬로우모션 완료: {result}")
