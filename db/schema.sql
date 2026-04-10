-- AutoDogShorts PostgreSQL DDL
-- 실행: psql $DATABASE_URL < db/schema.sql

-- 원본 소재 영상 테이블
CREATE TABLE IF NOT EXISTS raw_videos (
  id                SERIAL PRIMARY KEY,
  file_path         TEXT UNIQUE NOT NULL,       -- 절대 경로
  file_name         TEXT NOT NULL,
  file_size_mb      FLOAT,
  duration_sec      FLOAT,
  resolution        TEXT,                        -- 예: "1920x1080"
  status            TEXT DEFAULT 'pending',      -- pending/processing/done/failed/excluded
  exclusion_reason  TEXT,                        -- 제외 사유 (quality_filter 실패 등)
  created_at        TIMESTAMPTZ DEFAULT NOW()
);

-- 편집 결과 영상 테이블
CREATE TABLE IF NOT EXISTS edited_videos (
  id                SERIAL PRIMARY KEY,
  raw_video_id      INT REFERENCES raw_videos(id) ON DELETE SET NULL,
  output_path       TEXT NOT NULL,              -- 최종 output 파일 경로
  duration_sec      FLOAT,
  mood              TEXT,                        -- comic/healing/tension/active
  bgm_file          TEXT,                        -- 사용된 BGM 파일명
  edit_duration_sec FLOAT,                       -- 편집 소요 시간 (초)
  highlight_count   INT,                         -- 사용된 하이라이트 클립 수
  thumbnail_path    TEXT,                        -- 썸네일 이미지 경로
  youtube_video_id  TEXT,                        -- 업로드 후 YouTube 영상 ID
  status            TEXT DEFAULT 'ready',        -- ready/uploaded/failed
  created_at        TIMESTAMPTZ DEFAULT NOW()
);

-- 성과 지표 테이블
CREATE TABLE IF NOT EXISTS performance_metrics (
  id                      SERIAL PRIMARY KEY,
  edited_video_id         INT REFERENCES edited_videos(id) ON DELETE CASCADE,
  measured_at             TIMESTAMPTZ DEFAULT NOW(),
  hours_after_upload      INT,                   -- 업로드 후 경과 시간 (시)
  views                   INT,
  likes                   INT,
  comments                INT,
  ctr_pct                 FLOAT,                 -- 클릭률 (%)
  avg_view_duration_sec   FLOAT                  -- 평균 시청 시간 (초)
);

-- 인덱스
CREATE INDEX IF NOT EXISTS idx_raw_videos_status ON raw_videos(status);
CREATE INDEX IF NOT EXISTS idx_edited_videos_status ON edited_videos(status);
CREATE INDEX IF NOT EXISTS idx_performance_edited_video_id ON performance_metrics(edited_video_id);
