"""
AutoDogShorts DB CRUD 함수 모음
SQLAlchemy 세션 기반 레포지토리 패턴
"""

from datetime import datetime
from typing import Optional

from loguru import logger
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from db.models import Base, EditedVideo, PerformanceMetric, RawVideo


def get_engine(database_url: str):
    """SQLAlchemy 엔진 생성"""
    engine = create_engine(database_url, echo=False)
    return engine


def init_db(database_url: str) -> None:
    """DB 테이블 생성 (schema.sql 없이 코드로 초기화 시 사용)"""
    engine = get_engine(database_url)
    Base.metadata.create_all(engine)
    logger.info("DB 테이블 초기화 완료")


def get_session_factory(database_url: str) -> sessionmaker:
    """세션 팩토리 반환"""
    engine = get_engine(database_url)
    return sessionmaker(bind=engine, expire_on_commit=False)


# ─────────────────────────────────────────
# RawVideo CRUD
# ─────────────────────────────────────────

def create_raw_video(
    session: Session,
    file_path: str,
    file_name: str,
    file_size_mb: Optional[float] = None,
    duration_sec: Optional[float] = None,
    resolution: Optional[str] = None,
) -> RawVideo:
    """원본 영상 레코드 생성"""
    video = RawVideo(
        file_path=file_path,
        file_name=file_name,
        file_size_mb=file_size_mb,
        duration_sec=duration_sec,
        resolution=resolution,
        status="pending",
    )
    session.add(video)
    session.commit()
    logger.info(f"RawVideo 생성: {file_name} (id={video.id})")
    return video


def get_raw_video_by_path(session: Session, file_path: str) -> Optional[RawVideo]:
    """파일 경로로 원본 영상 조회 (중복 체크용)"""
    stmt = select(RawVideo).where(RawVideo.file_path == file_path)
    return session.scalar(stmt)


def update_raw_video_status(
    session: Session,
    video_id: int,
    status: str,
    exclusion_reason: Optional[str] = None,
) -> None:
    """원본 영상 상태 업데이트"""
    video = session.get(RawVideo, video_id)
    if not video:
        logger.warning(f"RawVideo id={video_id} 를 찾을 수 없습니다.")
        return
    video.status = status
    if exclusion_reason:
        video.exclusion_reason = exclusion_reason
    session.commit()
    logger.debug(f"RawVideo id={video_id} 상태 변경: {status}")


def list_raw_videos(
    session: Session, status: Optional[str] = None
) -> list[RawVideo]:
    """원본 영상 목록 조회 (상태 필터 선택)"""
    stmt = select(RawVideo)
    if status:
        stmt = stmt.where(RawVideo.status == status)
    stmt = stmt.order_by(RawVideo.created_at.desc())
    return list(session.scalars(stmt).all())


# ─────────────────────────────────────────
# EditedVideo CRUD
# ─────────────────────────────────────────

def create_edited_video(
    session: Session,
    raw_video_id: int,
    output_path: str,
    duration_sec: Optional[float] = None,
    mood: Optional[str] = None,
    bgm_file: Optional[str] = None,
    edit_duration_sec: Optional[float] = None,
    highlight_count: Optional[int] = None,
    thumbnail_path: Optional[str] = None,
) -> EditedVideo:
    """편집 결과 영상 레코드 생성"""
    edited = EditedVideo(
        raw_video_id=raw_video_id,
        output_path=output_path,
        duration_sec=duration_sec,
        mood=mood,
        bgm_file=bgm_file,
        edit_duration_sec=edit_duration_sec,
        highlight_count=highlight_count,
        thumbnail_path=thumbnail_path,
        status="ready",
    )
    session.add(edited)
    session.commit()
    logger.info(f"EditedVideo 생성: {output_path} (id={edited.id})")
    return edited


def update_edited_video_youtube_id(
    session: Session, edited_id: int, youtube_video_id: str
) -> None:
    """YouTube 업로드 후 영상 ID 업데이트"""
    edited = session.get(EditedVideo, edited_id)
    if not edited:
        logger.warning(f"EditedVideo id={edited_id} 를 찾을 수 없습니다.")
        return
    edited.youtube_video_id = youtube_video_id
    edited.status = "uploaded"
    session.commit()


def list_edited_videos(
    session: Session, status: Optional[str] = None
) -> list[EditedVideo]:
    """편집 영상 목록 조회"""
    stmt = select(EditedVideo)
    if status:
        stmt = stmt.where(EditedVideo.status == status)
    stmt = stmt.order_by(EditedVideo.created_at.desc())
    return list(session.scalars(stmt).all())


# ─────────────────────────────────────────
# PerformanceMetric CRUD
# ─────────────────────────────────────────

def create_performance_metric(
    session: Session,
    edited_video_id: int,
    hours_after_upload: int,
    views: int,
    likes: int,
    comments: int,
    ctr_pct: Optional[float] = None,
    avg_view_duration_sec: Optional[float] = None,
) -> PerformanceMetric:
    """성과 지표 레코드 생성"""
    metric = PerformanceMetric(
        edited_video_id=edited_video_id,
        measured_at=datetime.utcnow(),
        hours_after_upload=hours_after_upload,
        views=views,
        likes=likes,
        comments=comments,
        ctr_pct=ctr_pct,
        avg_view_duration_sec=avg_view_duration_sec,
    )
    session.add(metric)
    session.commit()
    logger.info(
        f"PerformanceMetric 기록: video_id={edited_video_id} "
        f"{hours_after_upload}h 후 views={views}"
    )
    return metric


if __name__ == "__main__":
    # 단독 테스트: DB 연결 및 기본 CRUD 확인
    import os
    from dotenv import load_dotenv

    load_dotenv()
    db_url = os.getenv("DATABASE_URL", "sqlite:///test_autodogshots.db")
    print(f"DB URL: {db_url}")

    factory = get_session_factory(db_url)
    with factory() as sess:
        init_db(db_url)
        # 테스트 레코드 생성
        rv = create_raw_video(sess, "/tmp/test.mp4", "test.mp4", 50.0, 120.0, "1920x1080")
        print(f"생성된 RawVideo: {rv}")
        # 조회 테스트
        found = get_raw_video_by_path(sess, "/tmp/test.mp4")
        print(f"조회 결과: {found}")
