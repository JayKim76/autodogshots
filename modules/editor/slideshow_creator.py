"""
AutoDogShorts 슬라이드쇼 영상 생성기
렌더링된 씬 이미지 목록과 각 씬의 지속 시간을 받아
FFmpeg로 최종 MP4를 생성합니다.

각 이미지는 지정된 시간만큼 표시되고, 씬 사이에는
크로스페이드(xfade) 전환 효과가 적용됩니다.
"""

import tempfile
from pathlib import Path

from loguru import logger

from modules.editor.ffmpeg_wrapper import run_ffmpeg, _FFMPEG_BIN
from modules.story.episode_generator import Episode


class SlideshowCreator:
    """
    이미지 시퀀스 + 지속시간 → 세로형(9:16) MP4 변환기

    Args:
        width: 출력 너비 (기본 1080)
        height: 출력 높이 (기본 1920)
        fps: 프레임레이트 (기본 30)
        codec: 비디오 코덱 (기본 libx264)
        crf: 화질 (기본 18)
        fade_sec: 씬 간 페이드 길이 (기본 0.4초)
    """

    def __init__(
        self,
        width: int = 1080,
        height: int = 1920,
        fps: int = 30,
        codec: str = "libx264",
        crf: int = 18,
        fade_sec: float = 0.4,
    ):
        self.width = width
        self.height = height
        self.fps = fps
        self.codec = codec
        self.crf = crf
        self.fade_sec = fade_sec

    def create(
        self,
        scene_paths: list[Path],
        durations: list[float],
        output_path: Path,
        title_duration: float = 2.5,
    ) -> Path:
        """
        이미지 시퀀스를 MP4로 변환합니다.

        Args:
            scene_paths: 렌더링된 씬 이미지 파일 목록 (순서 중요)
            durations: 각 씬의 지속 시간(초) 목록
                       - durations[0]은 타이틀 씬 (title_duration 사용)
                       - durations[1:]은 대화 씬
            output_path: 출력 MP4 경로
            title_duration: 타이틀 씬 표시 시간(초)

        Returns:
            Path: 생성된 MP4 파일 경로
        """
        if len(scene_paths) != len(durations):
            raise ValueError(
                f"scene_paths({len(scene_paths)})와 durations({len(durations)}) 길이가 다릅니다."
            )

        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        with tempfile.TemporaryDirectory() as tmpdir:
            tmpdir = Path(tmpdir)

            # 1단계: 각 이미지 → 개별 MP4 클립
            clip_paths: list[Path] = []
            for i, (img_path, dur) in enumerate(zip(scene_paths, durations)):
                clip_out = tmpdir / f"clip_{i:03d}.mp4"
                self._image_to_clip(img_path, clip_out, dur)
                clip_paths.append(clip_out)
                logger.debug(f"클립 생성: {img_path.name} ({dur:.1f}s) → {clip_out.name}")

            # 2단계: 모든 클립을 concat
            logger.info(f"슬라이드쇼 병합: {len(clip_paths)}개 클립")
            self._concat_clips(clip_paths, output_path, tmpdir)

        logger.info(f"슬라이드쇼 완료: {output_path} (총 {sum(durations):.1f}초)")
        return output_path

    def create_from_episode(
        self,
        scene_paths: list[Path],
        episode: Episode,
        output_path: Path,
        title_duration: float = 2.5,
    ) -> Path:
        """
        Episode 객체의 대사별 duration_sec을 사용해 영상 생성.

        Args:
            scene_paths: scene_paths[0] = 타이틀 씬, scene_paths[1:] = 대화 씬
            episode: 에피소드 대본 (line별 duration_sec 사용)
            output_path: 출력 경로
            title_duration: 타이틀 씬 표시 시간

        Returns:
            Path: 생성된 MP4 파일 경로
        """
        durations = [title_duration] + [ln.duration_sec for ln in episode.lines]
        return self.create(scene_paths, durations, output_path, title_duration)

    # ─────────────────────────────────────────────────────────────────
    # Private helpers
    # ─────────────────────────────────────────────────────────────────

    def _image_to_clip(self, image_path: Path, output_path: Path, duration: float) -> None:
        """정지 이미지를 지정 길이 MP4 클립으로 변환 (부드러운 페이드 포함)"""
        fade_in_t = min(self.fade_sec, duration * 0.3)
        fade_out_t = min(self.fade_sec, duration * 0.3)
        fade_out_start = max(0.0, duration - fade_out_t)

        vf = (
            f"scale={self.width}:{self.height}:force_original_aspect_ratio=decrease,"
            f"pad={self.width}:{self.height}:(ow-iw)/2:(oh-ih)/2:black,"
            f"fade=t=in:st=0:d={fade_in_t:.2f},"
            f"fade=t=out:st={fade_out_start:.2f}:d={fade_out_t:.2f}"
        )

        run_ffmpeg([
            "-loop", "1",
            "-i", str(image_path),
            "-t", str(duration),
            "-vf", vf,
            "-r", str(self.fps),
            "-c:v", self.codec,
            "-crf", str(self.crf),
            "-pix_fmt", "yuv420p",
            "-preset", "fast",
            "-an",
            str(output_path),
        ])

    def _concat_clips(
        self,
        clip_paths: list[Path],
        output_path: Path,
        tmpdir: Path,
    ) -> None:
        """concat demuxer로 클립들을 이어붙임"""
        concat_list = tmpdir / "_concat.txt"
        with open(concat_list, "w", encoding="utf-8") as f:
            for p in clip_paths:
                f.write(f"file '{p.resolve()}'\n")

        run_ffmpeg([
            "-f", "concat",
            "-safe", "0",
            "-i", str(concat_list),
            "-c:v", self.codec,
            "-crf", str(self.crf),
            "-preset", "fast",
            "-pix_fmt", "yuv420p",
            "-an",
            str(output_path),
        ])


if __name__ == "__main__":
    import sys
    from modules.story.topic_picker import TopicPicker
    from modules.story.episode_generator import EpisodeGenerator
    from modules.editor.dialog_renderer import SceneRenderer
    from pathlib import Path
    import tempfile

    if len(sys.argv) < 4:
        print("사용법: python slideshow_creator.py <이미지A> <이미지B> <출력.mp4>")
        sys.exit(1)

    topic = TopicPicker("./logs").pick()
    ep = EpisodeGenerator("콩이", "팥이").generate(topic)
    renderer = SceneRenderer(sys.argv[1], sys.argv[2])

    with tempfile.TemporaryDirectory() as tmpdir:
        scene_paths = renderer.render_all(ep, Path(tmpdir) / "scenes")
        creator = SlideshowCreator()
        out = creator.create_from_episode(scene_paths, ep, Path(sys.argv[3]))
        print(f"완성: {out}")
