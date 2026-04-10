"""
AutoDogShorts 티키타카 케미 편집 엔진
하이라이트 클립을 액션-리액션 패턴으로 교차 편집하고
슬로우모션·인트로·아웃트로를 합쳐 최종 Shorts 영상을 생성합니다.
"""

import random
import tempfile
from pathlib import Path

from loguru import logger

from core.config_loader import AppConfig
from modules.analyzer.highlight_extractor import Clip
from modules.editor.ffmpeg_wrapper import (
    concat_videos,
    extract_clip,
    scale_and_pad,
)
from modules.editor.intro_outro import IntroOutroGenerator
from modules.editor.slow_motion import SlowMotionProcessor


class ChemistryEditor:
    """
    케미 편집 엔진

    편집 패턴:
    1. 훅 클립 (최고점수 구간, 0~3초)
    2. 액션-리액션 교차 편집 (3~40초)
    3. 슬로우모션 하이라이트 (40~55초)
    4. 아웃트로 (55~60초)
    """

    def __init__(self, config: AppConfig):
        self.cfg = config
        self.vc = config.video
        self.ec = config.editor
        self.slow_mo = SlowMotionProcessor(config)
        self.intro_outro = IntroOutroGenerator(config)

    def edit(self, input_path: str | Path, clips: list[Clip]) -> Path:
        """
        케미 편집 실행

        Args:
            input_path: 원본 영상 경로
            clips: 점수 내림차순 Clip 목록

        Returns:
            Path: 완성된 Shorts 파일 경로 (output 폴더)

        Raises:
            ValueError: 클립이 없을 때
            RuntimeError: FFmpeg 오류
        """
        if not clips:
            raise ValueError("편집할 클립이 없습니다.")

        input_path = Path(input_path)
        output_dir = Path(self.cfg.paths.output)
        output_dir.mkdir(parents=True, exist_ok=True)
        output_path = output_dir / f"{input_path.stem}_shorts.mp4"

        with tempfile.TemporaryDirectory() as tmpdir:
            tmpdir = Path(tmpdir)
            segments: list[Path] = []

            # ── 1. 훅 클립 (상위 점수 클립 앞부분) ──────────────
            logger.info("편집: 훅 클립 생성")
            hook_clip = clips[0]
            hook_duration = min(
                self.cfg.video.intro_duration,
                hook_clip.duration,
            )
            hook_path = extract_clip(
                input_path,
                tmpdir / "hook.mp4",
                start=hook_clip.start,
                duration=hook_duration,
                codec=self.vc.codec,
                crf=self.vc.crf,
            )
            hook_scaled = scale_and_pad(
                hook_path, tmpdir / "hook_scaled.mp4",
                self.vc.target_width, self.vc.target_height,
                self.vc.codec, self.vc.crf,
            )
            segments.append(hook_scaled)

            # ── 2. 액션-리액션 교차 편집 ─────────────────────────
            logger.info("편집: 액션-리액션 교차 편집")
            crosscut_segs = self._build_crosscut(input_path, clips, tmpdir)
            segments.extend(crosscut_segs)

            # ── 3. 슬로우모션 하이라이트 ─────────────────────────
            logger.info("편집: 슬로우모션 하이라이트")
            slo_mo_segs = self._build_slowmo(input_path, clips, tmpdir)
            segments.extend(slo_mo_segs)

            # ── 4. 아웃트로 카드 ──────────────────────────────────
            logger.info("편집: 아웃트로 생성")
            outro_path = self.intro_outro.make_outro(tmpdir / "outro.mp4")
            segments.append(outro_path)

            # ── 최종 병합 ─────────────────────────────────────────
            logger.info(f"편집: {len(segments)}개 세그먼트 병합")
            concat_videos(segments, output_path, self.vc.codec, self.vc.crf)

        logger.info(f"케미 편집 완료: {output_path}")
        return output_path

    def _build_crosscut(
        self, input_path: Path, clips: list[Clip], tmpdir: Path
    ) -> list[Path]:
        """
        액션-리액션 교차 편집 세그먼트 목록 생성

        상위 클립을 A/B로 번갈아 짧게 자르며 교차합니다.
        총 길이가 target_duration - intro - outro - slowmo 에 맞도록 조정합니다.
        """
        action_min, action_max = self.ec.action_clip_duration
        react_min, react_max = self.ec.reaction_clip_duration

        target_crosscut_sec = (
            self.vc.target_duration
            - self.vc.intro_duration
            - self.vc.outro_duration
            - (self.ec.slow_motion_top_k * 3.0)  # 슬로우모션 예상 길이
        )

        segments: list[Path] = []
        accumulated = 0.0
        clip_pool = (clips[1:] if len(clips) > 1 else clips) * 10  # 반복 허용
        idx = 0
        seg_num = 0

        while accumulated < target_crosscut_sec and idx < len(clip_pool):
            clip = clip_pool[idx]
            is_action = (seg_num % 2 == 0)
            dur_range = (action_min, action_max) if is_action else (react_min, react_max)

            seg_dur = round(random.uniform(*dur_range), 2)
            seg_start = clip.start + random.uniform(0, max(0, clip.duration - seg_dur))
            seg_dur = min(seg_dur, clip.end - seg_start)

            if seg_dur < 0.2:
                idx += 1
                continue

            seg_path = tmpdir / f"cross_{seg_num:03d}.mp4"
            extracted = extract_clip(
                input_path, seg_path,
                start=seg_start,
                duration=seg_dur,
                codec=self.vc.codec,
                crf=self.vc.crf,
            )
            scaled = scale_and_pad(
                extracted,
                tmpdir / f"cross_{seg_num:03d}_s.mp4",
                self.vc.target_width, self.vc.target_height,
                self.vc.codec, self.vc.crf,
            )
            segments.append(scaled)
            accumulated += seg_dur
            seg_num += 1
            idx += 1

        logger.debug(f"교차 편집: {len(segments)}개 세그먼트, 총 {accumulated:.1f}초")
        return segments

    def _build_slowmo(
        self, input_path: Path, clips: list[Clip], tmpdir: Path
    ) -> list[Path]:
        """
        슬로우모션 하이라이트 세그먼트 목록 생성 (상위 K개 클립)
        """
        top_k = self.ec.slow_motion_top_k
        top_clips = clips[:top_k]
        segments: list[Path] = []

        for i, clip in enumerate(top_clips):
            seg_dur = min(2.0, clip.duration)
            seg_start = clip.start

            raw_path = tmpdir / f"slo_raw_{i}.mp4"
            slo_path = tmpdir / f"slo_{i}.mp4"
            slo_scaled = tmpdir / f"slo_{i}_s.mp4"

            extract_clip(
                input_path, raw_path,
                start=seg_start,
                duration=seg_dur,
                codec=self.vc.codec,
                crf=self.vc.crf,
            )
            self.slow_mo.apply(raw_path, slo_path)
            scale_and_pad(
                slo_path, slo_scaled,
                self.vc.target_width, self.vc.target_height,
                self.vc.codec, self.vc.crf,
            )
            segments.append(slo_scaled)

        logger.debug(f"슬로우모션: {len(segments)}개 클립")
        return segments


if __name__ == "__main__":
    import sys
    from core.config_loader import load_config
    from modules.analyzer.dog_detector import DogDetector
    from modules.analyzer.motion_scorer import MotionScorer
    from modules.analyzer.highlight_extractor import HighlightExtractor
    from modules.analyzer.behavior_tagger import BehaviorTagger

    if len(sys.argv) < 2:
        print("사용법: python modules/editor/chemistry_editor.py <영상파일>")
        sys.exit(1)

    cfg = load_config()
    detector = DogDetector(cfg)
    scorer = MotionScorer(cfg)
    extractor = HighlightExtractor(cfg)
    tagger = BehaviorTagger(cfg)
    editor = ChemistryEditor(cfg)

    analyses = detector.detect(sys.argv[1])
    analyses = scorer.score(sys.argv[1], analyses)
    clips = extractor.extract(analyses)
    clips = tagger.tag(clips, analyses)
    output = editor.edit(sys.argv[1], clips)
    print(f"편집 완료: {output}")
