"""
AutoDogShorts 색 보정 모듈
FFmpeg eq 필터로 채도 부스트 + 비네팅 효과를 적용합니다.
"""

from pathlib import Path

from loguru import logger

from core.config_loader import AppConfig
from modules.editor.ffmpeg_wrapper import run_ffmpeg


class ColorGrader:
    """
    색 보정 처리기

    적용 효과:
    - 채도(saturation) 부스트
    - 비네팅(vignette) 오버레이
    """

    def __init__(self, config: AppConfig):
        self.cfg = config
        self.ec = config.editor

    def grade(self, input_path: str | Path, output_path: str | Path | None = None) -> Path:
        """
        색 보정 적용

        Args:
            input_path: 원본 영상 경로
            output_path: 출력 경로 (None이면 원본 파일을 _graded 접미사로 저장)

        Returns:
            Path: 색 보정된 파일 경로
        """
        input_path = Path(input_path)
        if output_path is None:
            output_path = input_path.with_stem(input_path.stem + "_graded")
        output_path = Path(output_path)

        saturation = self.ec.color_saturation_boost  # 예: 1.15
        vignette = self.ec.vignette_strength          # 예: 0.15

        # eq 필터: 채도 부스트
        # vignette 필터: 표준 비네팅 (angle = PI/4 * strength)
        import math
        vignette_angle = math.pi / 4 * vignette

        vf = (
            f"eq=saturation={saturation:.3f},"
            f"vignette=angle={vignette_angle:.4f}"
        )

        run_ffmpeg([
            "-i", str(input_path),
            "-vf", vf,
            "-c:v", self.cfg.video.codec,
            "-crf", str(self.cfg.video.crf),
            "-c:a", "copy",
            "-preset", "fast",
            str(output_path),
        ])

        logger.info(
            f"색 보정 완료: {input_path.name} → {output_path.name} "
            f"(sat={saturation}, vignette={vignette})"
        )
        return output_path


if __name__ == "__main__":
    import sys
    from core.config_loader import load_config

    if len(sys.argv) < 2:
        print("사용법: python modules/editor/color_grader.py <입력파일> [출력파일]")
        sys.exit(1)

    cfg = load_config()
    grader = ColorGrader(cfg)
    out = grader.grade(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None)
    print(f"색 보정 완료: {out}")
