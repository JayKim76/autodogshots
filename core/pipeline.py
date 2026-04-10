"""
AutoDogShorts 파이프라인 오케스트레이터
소재 수집 → 분석 → 편집 → BGM 믹싱 → 썸네일 → 알림 순으로 실행합니다.
"""

import time
from pathlib import Path
from typing import Optional

from loguru import logger
from sqlalchemy.orm import Session

from core.config_loader import AppConfig, load_config
from db.repository import (
    create_edited_video,
    create_raw_video,
    get_raw_video_by_path,
    update_raw_video_status,
)
from modules.analyzer.dog_detector import DogDetector
from modules.analyzer.highlight_extractor import HighlightExtractor
from modules.analyzer.motion_scorer import MotionScorer
from modules.analyzer.behavior_tagger import BehaviorTagger
from modules.bgm.mood_classifier import MoodClassifier
from modules.bgm.bgm_selector import BgmSelector
from modules.bgm.audio_mixer import AudioMixer
from modules.collector.validator import VideoValidator
from modules.editor.chemistry_editor import ChemistryEditor
from modules.editor.color_grader import ColorGrader
from modules.thumbnail.generator import ThumbnailGenerator
from modules.notifier.telegram_bot import TelegramNotifier


class Pipeline:
    """
    AutoDogShorts 전체 파이프라인

    단일 원본 영상을 입력받아 아래 단계를 순서대로 실행합니다:
    1. 품질 검사 (Validator)
    2. DB 등록 (RawVideo 레코드 생성)
    3. 강아지 감지 + 모션 분석 + 하이라이트 추출 + 행동 태그
    4. 교차 편집 + 색 보정 (ChemistryEditor)
    5. BGM 무드 분류 → 선택 → 믹싱
    6. 썸네일 생성
    7. DB 기록 (EditedVideo)
    8. Telegram 알림
    """

    def __init__(self, config: Optional[AppConfig] = None, session: Optional[Session] = None):
        self.cfg = config or load_config()
        self.session = session

        # 모듈 초기화
        self.validator = VideoValidator(self.cfg)
        self.detector = DogDetector(self.cfg)
        self.motion_scorer = MotionScorer(self.cfg)
        self.highlight_extractor = HighlightExtractor(self.cfg)
        self.behavior_tagger = BehaviorTagger(self.cfg)
        self.mood_classifier = MoodClassifier(self.cfg)
        self.bgm_selector = BgmSelector(self.cfg)
        self.audio_mixer = AudioMixer(self.cfg)
        self.editor = ChemistryEditor(self.cfg)
        self.color_grader = ColorGrader(self.cfg)
        self.thumbnail_gen = ThumbnailGenerator(self.cfg)
        self.notifier = TelegramNotifier(self.cfg)

    def run(self, input_path: str | Path) -> Optional[str]:
        """
        단일 영상 파이프라인 실행

        Args:
            input_path: 처리할 원본 영상 파일 경로

        Returns:
            str: 완성된 Shorts 파일 경로 (실패 시 None)
        """
        input_path = Path(input_path).resolve()
        start_time = time.time()

        logger.info(f"[파이프라인 시작] {input_path.name}")

        # ── 단계 1: 품질 검사 ──────────────────────────────────
        logger.info("Step 1/8 — 품질 검사")
        valid, reason = self.validator.validate(input_path)
        if not valid:
            logger.warning(f"품질 검사 실패: {reason}")
            if self.session:
                rv = get_raw_video_by_path(self.session, str(input_path))
                if rv:
                    update_raw_video_status(self.session, rv.id, "excluded", reason)
            return None

        # ── 단계 2: DB 등록 ────────────────────────────────────
        logger.info("Step 2/8 — DB 등록")
        if self.session:
            rv = get_raw_video_by_path(self.session, str(input_path))
            if not rv:
                import cv2
                cap = cv2.VideoCapture(str(input_path))
                duration = cap.get(cv2.CAP_PROP_FRAME_COUNT) / max(cap.get(cv2.CAP_PROP_FPS), 1)
                w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
                h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
                cap.release()
                size_mb = input_path.stat().st_size / (1024 * 1024)
                rv = create_raw_video(
                    self.session,
                    str(input_path),
                    input_path.name,
                    round(size_mb, 2),
                    round(duration, 2),
                    f"{w}x{h}",
                )
            update_raw_video_status(self.session, rv.id, "processing")

        # ── 단계 3: AI 분석 ────────────────────────────────────
        logger.info("Step 3/8 — 강아지 감지 및 하이라이트 추출")
        frame_analyses = self.detector.detect(input_path)
        if not frame_analyses:
            logger.error("강아지를 감지하지 못했습니다. 파이프라인 중단.")
            if self.session and rv:
                update_raw_video_status(self.session, rv.id, "failed", "강아지 감지 실패")
            return None

        motion_scores = self.motion_scorer.score(input_path, frame_analyses)
        clips = self.highlight_extractor.extract(frame_analyses, motion_scores)
        clips = self.behavior_tagger.tag(clips, frame_analyses)

        if not clips:
            logger.error("유효한 하이라이트 구간이 없습니다. 파이프라인 중단.")
            if self.session and rv:
                update_raw_video_status(self.session, rv.id, "failed", "하이라이트 없음")
            return None

        logger.info(f"  → 하이라이트 {len(clips)}개 추출 완료")

        # ── 단계 4: 교차 편집 ──────────────────────────────────
        logger.info("Step 4/8 — 케미 편집")
        edited_path = self.editor.edit(input_path, clips)
        edited_path = self.color_grader.grade(edited_path)
        logger.info(f"  → 편집 완료: {edited_path}")

        # ── 단계 5: BGM 믹싱 ───────────────────────────────────
        logger.info("Step 5/8 — BGM 선택 및 믹싱")
        mood = self.mood_classifier.classify(clips)
        bgm_file = self.bgm_selector.select(mood)
        if bgm_file:
            final_path = self.audio_mixer.mix(edited_path, bgm_file)
        else:
            logger.warning("BGM 파일 없음. 원본 오디오만 사용합니다.")
            final_path = edited_path
        logger.info(f"  → 무드: {mood}, BGM: {bgm_file}")

        # ── 단계 6: 썸네일 생성 ────────────────────────────────
        logger.info("Step 6/8 — 썸네일 생성")
        thumbnail_path = self.thumbnail_gen.generate(final_path, clips)
        logger.info(f"  → 썸네일: {thumbnail_path}")

        # ── 단계 7: DB 기록 ────────────────────────────────────
        elapsed = round(time.time() - start_time, 1)
        edited_record = None
        if self.session and rv:
            update_raw_video_status(self.session, rv.id, "done")
            edited_record = create_edited_video(
                self.session,
                rv.id,
                str(final_path),
                duration_sec=self.cfg.video.target_duration,
                mood=mood,
                bgm_file=str(bgm_file) if bgm_file else None,
                edit_duration_sec=elapsed,
                highlight_count=len(clips),
                thumbnail_path=str(thumbnail_path) if thumbnail_path else None,
            )

        # ── 단계 8: Telegram 알림 ──────────────────────────────
        logger.info("Step 8/8 — Telegram 알림 전송")
        try:
            import asyncio
            asyncio.run(
                self.notifier.send_completion(
                    video_path=final_path,
                    thumbnail_path=thumbnail_path,
                    mood=mood,
                    edit_duration_sec=elapsed,
                    highlight_count=len(clips),
                    edited_video_id=edited_record.id if edited_record else None,
                )
            )
        except Exception as e:
            logger.warning(f"Telegram 알림 실패 (파이프라인은 계속): {e}")

        logger.info(
            f"[파이프라인 완료] {input_path.name} → {final_path} "
            f"({elapsed}초 소요)"
        )
        return str(final_path)


if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print("사용법: python core/pipeline.py <영상파일경로>")
        sys.exit(1)

    pipeline = Pipeline()
    result = pipeline.run(sys.argv[1])
    if result:
        print(f"완성: {result}")
    else:
        print("파이프라인 실패")
        sys.exit(1)
