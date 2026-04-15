import os
import shutil
import uuid
import asyncio
from pathlib import Path
from typing import Dict, List, Optional

from fastapi import FastAPI, UploadFile, File, BackgroundTasks, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel
from loguru import logger

from core.config_loader import load_config
from modules.story.topic_picker import TopicPicker
from modules.story.episode_generator import EpisodeGenerator
from modules.editor.dialog_renderer import SceneRenderer
from modules.editor.slideshow_creator import SlideshowCreator
from modules.editor.intro_outro import IntroOutroGenerator
from modules.editor.ffmpeg_wrapper import concat_videos
from modules.bgm.bgm_selector import BgmSelector
from modules.bgm.audio_mixer import AudioMixer

# ── 데이터 모델 ──────────────────────────────────────────────

class JobStatus(BaseModel):
    job_id: str
    status: str  # pending, processing, completed, failed
    progress: int  # 0 to 100
    message: str
    video_url: Optional[str] = None
    error: Optional[str] = None

# 임시 상태 저장소 (실제 앱에서는 Redis나 DB 권장)
jobs: Dict[str, JobStatus] = {}

# ── 앱 초기화 ───────────────────────────────────────────────

def create_app() -> FastAPI:
    app = FastAPI(title="AutoDogShorts Web API")
    cfg = load_config()
    
    # 정적 파일 경로 설정
    base_dir = Path(__file__).parent.parent
    web_dir = base_dir / "web"
    output_dir = Path(cfg.paths.output).resolve()
    
    # 정적 파일 서빙
    if web_dir.exists():
        app.mount("/static", StaticFiles(directory=str(web_dir)), name="static")
    
    # 출력 영상 서빙
    app.mount("/outputs", StaticFiles(directory=str(output_dir)), name="outputs")

    @app.get("/")
    async def get_index():
        index_file = web_dir / "index.html"
        if index_file.exists():
            return FileResponse(index_file)
        return {"message": "AutoDogShorts Web Server is running. UI files not found."}

    @app.post("/api/generate")
    async def generate_video(
        dog_a: UploadFile = File(...),
        dog_b: UploadFile = File(...),
    ):
        job_id = str(uuid.uuid4())
        jobs[job_id] = JobStatus(
            job_id=job_id,
            status="pending",
            progress=0,
            message="작업 예약됨"
        )
        
        # 임시 폴더에 이미지 저장
        tmp_dir = Path("temp_uploads") / job_id
        tmp_dir.mkdir(parents=True, exist_ok=True)
        
        path_a = tmp_dir / f"dog_a_{dog_a.filename}"
        path_b = tmp_dir / f"dog_b_{dog_b.filename}"
        
        with path_a.open("wb") as buffer:
            shutil.copyfileobj(dog_a.file, buffer)
        with path_b.open("wb") as buffer:
            shutil.copyfileobj(dog_b.file, buffer)
            
        # 백그라운드 작업 시작
        asyncio.create_task(process_video_task(job_id, path_a, path_b))
        
        return {"job_id": job_id}

    @app.get("/api/status/{job_id}")
    async def get_status(job_id: str):
        if job_id not in jobs:
            raise HTTPException(status_code=404, detail="Job not found")
        return jobs[job_id]

    return app

# ── 백그라운드 작업 ──────────────────────────────────────────

async def process_video_task(job_id: str, path_a: Path, path_b: Path):
    cfg = load_config()
    job = jobs[job_id]
    
    try:
        job.status = "processing"
        job.progress = 10
        job.message = "AI 대본 생성 중..."
        
        # 1. 주제 및 대본 생성
        picker = TopicPicker(cfg.paths.logs)
        topic = picker.pick()
        
        gen = EpisodeGenerator(cfg.project.dog_a_name, cfg.project.dog_b_name)
        episode = gen.generate(topic)
        
        job.progress = 30
        job.message = f"대본 완성: {episode.title}. 씬 렌더링 중..."
        
        import tempfile
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            
            # 2. 씬 이미지 렌더링
            renderer = SceneRenderer(path_a, path_b)
            scene_dir = tmp_path / "scenes"
            scene_paths = renderer.render_all(episode, scene_dir)
            
            job.progress = 60
            job.message = "영상 인코딩 중..."
            
            # 3. 비디오 생성
            creator = SlideshowCreator(fps=cfg.video.fps, codec=cfg.video.codec, crf=cfg.video.crf)
            base_video = tmp_path / "base.mp4"
            creator.create_from_episode(scene_paths, episode, base_video)
            
            job.progress = 60
            job.message = "영상 인코딩 중..."
            
            job.progress = 80
            job.message = "인트로 및 BGM 합성 중..."
            
            # 4. 인트로/BGM 및 최종 합본
            io_gen = IntroOutroGenerator(cfg)
            intro_p = tmp_path / "intro.mp4"
            outro_p = tmp_path / "outro.mp4"
            io_gen.make_intro(intro_p)
            io_gen.make_outro(outro_p)
            
            full_video = tmp_path / "full.mp4"
            concat_videos([intro_p, base_video, outro_p], full_video, cfg.video.codec, cfg.video.crf)
            
            timestamp = uuid.uuid4().hex[:8]
            final_filename = f"web_tikitaka_{timestamp}.mp4"
            final_path = Path(cfg.paths.output) / final_filename
            
            # BGM
            mood = episode.lines[0].emotion if episode.lines else "happy"
            bgm_file = BgmSelector(cfg).select(mood)
            if bgm_file:
                AudioMixer(cfg).mix(full_video, bgm_file, output_path=final_path)
            else:
                shutil.copy2(full_video, final_path)
                
            job.status = "completed"
            job.progress = 100
            job.message = "완료!"
            job.video_url = f"/outputs/{final_filename}"
            
    except Exception as e:
        logger.exception(f"Web Job {job_id} failed: {e}")
        job.status = "failed"
        job.message = "오류 발생"
        job.error = str(e)
    finally:
        # 임시 파일 삭제
        if path_a.parent.exists():
            shutil.rmtree(path_a.parent)
