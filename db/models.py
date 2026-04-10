"""
AutoDogShorts DB 모델
SQLAlchemy 2.0 선언적 매핑 방식 사용
"""

from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    """모든 모델의 기반 클래스"""
    pass


class RawVideo(Base):
    """원본 소재 영상 레코드"""
    __tablename__ = "raw_videos"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    file_path: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    file_name: Mapped[str] = mapped_column(Text, nullable=False)
    file_size_mb: Mapped[Optional[float]] = mapped_column(Float)
    duration_sec: Mapped[Optional[float]] = mapped_column(Float)
    resolution: Mapped[Optional[str]] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20), default="pending")
    exclusion_reason: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(default=func.now())

    # 관계
    edited_videos: Mapped[list["EditedVideo"]] = relationship(
        "EditedVideo", back_populates="raw_video"
    )

    def __repr__(self) -> str:
        return f"<RawVideo id={self.id} name={self.file_name} status={self.status}>"


class EditedVideo(Base):
    """편집 결과 영상 레코드"""
    __tablename__ = "edited_videos"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    raw_video_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("raw_videos.id", ondelete="SET NULL"), nullable=True
    )
    output_path: Mapped[str] = mapped_column(Text, nullable=False)
    duration_sec: Mapped[Optional[float]] = mapped_column(Float)
    mood: Mapped[Optional[str]] = mapped_column(String(20))
    bgm_file: Mapped[Optional[str]] = mapped_column(Text)
    edit_duration_sec: Mapped[Optional[float]] = mapped_column(Float)
    highlight_count: Mapped[Optional[int]] = mapped_column(Integer)
    thumbnail_path: Mapped[Optional[str]] = mapped_column(Text)
    youtube_video_id: Mapped[Optional[str]] = mapped_column(String(50))
    status: Mapped[str] = mapped_column(String(20), default="ready")
    created_at: Mapped[datetime] = mapped_column(default=func.now())

    # 관계
    raw_video: Mapped[Optional[RawVideo]] = relationship(
        "RawVideo", back_populates="edited_videos"
    )
    performance_metrics: Mapped[list["PerformanceMetric"]] = relationship(
        "PerformanceMetric", back_populates="edited_video"
    )

    def __repr__(self) -> str:
        return f"<EditedVideo id={self.id} mood={self.mood} status={self.status}>"


class PerformanceMetric(Base):
    """YouTube 성과 지표 레코드"""
    __tablename__ = "performance_metrics"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    edited_video_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("edited_videos.id", ondelete="CASCADE"), nullable=False
    )
    measured_at: Mapped[datetime] = mapped_column(default=func.now())
    hours_after_upload: Mapped[Optional[int]] = mapped_column(Integer)
    views: Mapped[Optional[int]] = mapped_column(Integer)
    likes: Mapped[Optional[int]] = mapped_column(Integer)
    comments: Mapped[Optional[int]] = mapped_column(Integer)
    ctr_pct: Mapped[Optional[float]] = mapped_column(Float)
    avg_view_duration_sec: Mapped[Optional[float]] = mapped_column(Float)

    # 관계
    edited_video: Mapped[EditedVideo] = relationship(
        "EditedVideo", back_populates="performance_metrics"
    )

    def __repr__(self) -> str:
        return (
            f"<PerformanceMetric id={self.id} "
            f"video_id={self.edited_video_id} views={self.views}>"
        )
