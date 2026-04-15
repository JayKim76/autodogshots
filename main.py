"""
AutoDogShorts CLI 진입점
typer + rich로 구현된 명령줄 인터페이스입니다.

명령어:
  python main.py watch              # 폴더 감시 데몬 시작
  python main.py process <파일경로>  # 단일 파일 즉시 처리
  python main.py status            # 처리 현황 테이블 출력
  python main.py list-output       # 완성된 영상 목록 출력
  python main.py image-episode     # 강아지 이미지로 티키타카 영상 생성
  python main.py serve             # 웹 UI 서버 시작
"""

import sys
from pathlib import Path

import typer
from loguru import logger
from rich.console import Console
from rich.panel import Panel
from rich.progress import Progress, SpinnerColumn, TextColumn, TimeElapsedColumn
from rich.table import Table

# ── CLI 앱 초기화 ──────────────────────────────────────────────
app = typer.Typer(
    name="autodogshorts",
    help="🐶 강아지 티키타카 영상을 Shorts로 자동 편집하는 AI 파이프라인",
    add_completion=False,
)
console = Console()


def _setup_logger(log_dir: str, level: str = "INFO") -> None:
    """loguru 로거 설정: 콘솔 + 파일 핸들러"""
    log_path = Path(log_dir)
    log_path.mkdir(parents=True, exist_ok=True)

    logger.remove()  # 기본 핸들러 제거

    # 콘솔 (색상 출력)
    logger.add(
        sys.stderr,
        level=level,
        format="<green>{time:HH:mm:ss}</green> | <level>{level: <8}</level> | {message}",
        colorize=True,
    )

    # 파일 (날짜별 로테이션)
    logger.add(
        log_path / "autodogshorts_{time:YYYY-MM-DD}.log",
        level="DEBUG",
        rotation="00:00",      # 자정에 새 파일
        retention="14 days",   # 14일 보관
        encoding="utf-8",
        format="{time:YYYY-MM-DD HH:mm:ss} | {level} | {message}",
    )


def _get_pipeline_and_session():
    """파이프라인 + DB 세션 초기화 (공통 헬퍼)"""
    from core.config_loader import load_config
    from db.repository import get_session_factory

    cfg = load_config()
    _setup_logger(cfg.paths.logs)

    try:
        factory = get_session_factory(cfg.database.url)
        session = factory()
    except Exception as e:
        logger.warning(f"DB 연결 실패 ({e}). DB 없이 실행합니다.")
        session = None

    from core.pipeline import Pipeline
    pipeline = Pipeline(config=cfg, session=session)
    return pipeline, session, cfg


# ─────────────────────────────────────────────────────────────────
# 명령어: process
# ─────────────────────────────────────────────────────────────────

@app.command()
def process(
    file_path: str = typer.Argument(..., help="처리할 원본 영상 파일 경로"),
    verbose: bool = typer.Option(False, "--verbose", "-v", help="DEBUG 로그 출력"),
):
    """단일 영상 파일을 즉시 처리합니다."""
    console.print(Panel(
        f"[bold cyan]AutoDogShorts[/] — 단일 파일 처리\n"
        f"[dim]입력: {file_path}[/]",
        title="🐶 처리 시작",
        border_style="cyan",
    ))

    input_path = Path(file_path)
    if not input_path.exists():
        console.print(f"[bold red]오류: 파일을 찾을 수 없습니다 — {file_path}[/]")
        raise typer.Exit(code=1)

    pipeline, session, cfg = _get_pipeline_and_session()
    if verbose:
        _setup_logger(cfg.paths.logs, "DEBUG")

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        TimeElapsedColumn(),
        console=console,
    ) as progress:
        task = progress.add_task("파이프라인 실행 중...", total=None)
        result = pipeline.run(input_path)
        progress.update(task, description="완료!")

    if result:
        console.print(Panel(
            f"[bold green]완성된 Shorts:[/]\n{result}",
            title="✅ 처리 완료",
            border_style="green",
        ))
    else:
        console.print(Panel(
            "[bold red]파이프라인이 실패했습니다. 로그를 확인하세요.[/]",
            title="❌ 처리 실패",
            border_style="red",
        ))
        raise typer.Exit(code=1)

    if session:
        session.close()


# ─────────────────────────────────────────────────────────────────
# 명령어: watch
# ─────────────────────────────────────────────────────────────────

@app.command()
def watch(
    verbose: bool = typer.Option(False, "--verbose", "-v", help="DEBUG 로그 출력"),
):
    """raw/ 폴더를 감시하여 새 영상을 자동 처리합니다."""
    from core.config_loader import load_config
    from db.repository import get_session_factory
    from modules.collector.folder_watcher import FolderWatcher
    from core.pipeline import Pipeline

    cfg = load_config()
    _setup_logger(cfg.paths.logs, "DEBUG" if verbose else "INFO")

    console.print(Panel(
        f"[bold cyan]AutoDogShorts[/] — 폴더 감시 데몬\n"
        f"[dim]감시 폴더: {Path(cfg.paths.raw_input).resolve()}[/]\n"
        f"[dim]출력 폴더: {Path(cfg.paths.output).resolve()}[/]",
        title="🐶 감시 시작",
        border_style="cyan",
    ))

    try:
        factory = get_session_factory(cfg.database.url)
        session = factory()
    except Exception as e:
        logger.warning(f"DB 연결 실패 ({e}). DB 없이 실행합니다.")
        session = None

    pipeline = Pipeline(config=cfg, session=session)

    def on_new_video(file_path: str) -> None:
        console.print(f"[bold yellow]새 영상 감지:[/] {Path(file_path).name}")
        result = pipeline.run(file_path)
        if result:
            console.print(f"[bold green]완성:[/] {result}")
        else:
            console.print(f"[bold red]실패:[/] {file_path}")

    watcher = FolderWatcher(cfg)
    watcher.start(on_new_video=on_new_video)

    console.print("[dim]Ctrl+C로 감시를 종료합니다.[/]")
    watcher.join()


# ─────────────────────────────────────────────────────────────────
# 명령어: status
# ─────────────────────────────────────────────────────────────────

@app.command()
def status():
    """처리 현황을 테이블로 출력합니다."""
    from core.config_loader import load_config
    from db.repository import get_session_factory, list_raw_videos, list_edited_videos

    cfg = load_config()
    _setup_logger(cfg.paths.logs)

    try:
        factory = get_session_factory(cfg.database.url)
        session = factory()
    except Exception as e:
        console.print(f"[bold red]DB 연결 실패: {e}[/]")
        raise typer.Exit(code=1)

    # 원본 영상 현황
    raw_videos = list_raw_videos(session)
    raw_table = Table(title="원본 소재 현황", show_header=True, header_style="bold cyan")
    raw_table.add_column("ID", style="dim", width=4)
    raw_table.add_column("파일명", min_width=20)
    raw_table.add_column("해상도", width=12)
    raw_table.add_column("길이(초)", width=8)
    raw_table.add_column("상태", width=12)
    raw_table.add_column("등록일시", width=20)

    status_colors = {
        "pending": "yellow", "processing": "blue",
        "done": "green", "failed": "red", "excluded": "dim",
    }
    for v in raw_videos:
        color = status_colors.get(v.status, "white")
        raw_table.add_row(
            str(v.id),
            v.file_name,
            v.resolution or "-",
            f"{v.duration_sec:.1f}" if v.duration_sec else "-",
            f"[{color}]{v.status}[/]",
            str(v.created_at)[:19] if v.created_at else "-",
        )

    console.print(raw_table)

    # 편집 결과 현황
    edited = list_edited_videos(session)
    if edited:
        edit_table = Table(title="편집 완료 현황", show_header=True, header_style="bold green")
        edit_table.add_column("ID", style="dim", width=4)
        edit_table.add_column("출력파일", min_width=25)
        edit_table.add_column("무드", width=10)
        edit_table.add_column("편집시간(초)", width=10)
        edit_table.add_column("상태", width=10)

        for e in edited:
            edit_table.add_row(
                str(e.id),
                Path(e.output_path).name,
                e.mood or "-",
                f"{e.edit_duration_sec:.1f}" if e.edit_duration_sec else "-",
                e.status,
            )
        console.print(edit_table)
    else:
        console.print("[dim]완성된 영상이 없습니다.[/]")

    session.close()


# ─────────────────────────────────────────────────────────────────
# 명령어: list-output
# ─────────────────────────────────────────────────────────────────

@app.command(name="list-output")
def list_output():
    """output/ 폴더의 완성 영상 목록을 출력합니다."""
    from core.config_loader import load_config

    cfg = load_config()
    _setup_logger(cfg.paths.logs)

    output_dir = Path(cfg.paths.output)
    if not output_dir.exists():
        console.print("[yellow]output 폴더가 없습니다.[/]")
        raise typer.Exit()

    mp4_files = sorted(output_dir.glob("*.mp4"), key=lambda f: f.stat().st_mtime, reverse=True)
    if not mp4_files:
        console.print("[dim]완성된 Shorts 파일이 없습니다.[/]")
        raise typer.Exit()

    table = Table(title="완성된 Shorts 목록", show_header=True, header_style="bold magenta")
    table.add_column("파일명", min_width=30)
    table.add_column("크기(MB)", width=10)
    table.add_column("수정일시", width=20)

    for f in mp4_files:
        size_mb = f.stat().st_size / (1024 * 1024)
        mtime = Path(f).stat().st_mtime
        import datetime
        mtime_str = datetime.datetime.fromtimestamp(mtime).strftime("%Y-%m-%d %H:%M")
        table.add_row(f.name, f"{size_mb:.1f}", mtime_str)

    console.print(table)
    console.print(f"[bold]총 {len(mp4_files)}개[/] 파일 | 경로: [cyan]{output_dir.resolve()}[/]")


# ─────────────────────────────────────────────────────────────────────
# 명령어: image-episode
# ─────────────────────────────────────────────────────────────────────

@app.command(name="image-episode")
def image_episode(
    image_a: str = typer.Argument(..., help="강아지 A 이미지 경로"),
    image_b: str = typer.Argument(..., help="강아지 B 이미지 경로"),
    no_bgm: bool = typer.Option(False, "--no-bgm", help="BGM 없이 생성"),
    no_intro: bool = typer.Option(False, "--no-intro", help="인트로/아웃트로 없이 생성"),
    verbose: bool = typer.Option(False, "--verbose", "-v", help="DEBUG 로그 출력"),
):
    """강아지 이미지 2장으로 숏츠 영상을 생성합니다."""
    import datetime
    import shutil
    import tempfile

    from core.config_loader import load_config
    from modules.story.topic_picker import TopicPicker
    from modules.story.episode_generator import EpisodeGenerator
    from modules.editor.dialog_renderer import SceneRenderer
    from modules.editor.slideshow_creator import SlideshowCreator
    from modules.editor.intro_outro import IntroOutroGenerator
    from modules.editor.ffmpeg_wrapper import concat_videos
    from modules.bgm.bgm_selector import BgmSelector
    from modules.bgm.audio_mixer import AudioMixer

    cfg = load_config()
    _setup_logger(cfg.paths.logs, "DEBUG" if verbose else "INFO")

    path_a = Path(image_a)
    path_b = Path(image_b)

    for p in [path_a, path_b]:
        if not p.exists():
            console.print(f"[bold red]오류: 파일을 찾을 수 없습니다 — {p}[/]")
            raise typer.Exit(code=1)

    console.print(Panel(
        f"[bold cyan]AutoDogShorts[/] — 티키타카 AI 숏츠 생성기\n"
        f"[dim]강아지 A: {cfg.project.dog_a_name} ({path_a.name})\n"
        f"강아지 B: {cfg.project.dog_b_name} ({path_b.name})[/]",
        title="영상 제작 시작",
        border_style="magenta",
    ))

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        TimeElapsedColumn(),
        console=console,
    ) as progress:

        output_dir = Path(cfg.paths.output)
        output_dir.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        final_path = output_dir / f"tikitaka_{timestamp}.mp4"

        try:
            with tempfile.TemporaryDirectory() as _tmpdir:
                tmpdir = Path(_tmpdir)

                # ── Step 1: 주제 선정 및 대본 생성 ───────────────────
                task = progress.add_task("AI 대본 생성 중 (Gemini)...", total=None)
                picker = TopicPicker(cfg.paths.logs)
                topic = picker.pick()
                
                gen = EpisodeGenerator(cfg.project.dog_a_name, cfg.project.dog_b_name)
                episode = gen.generate(topic)
                progress.update(task, description=f"대본 완성: {episode.title}")

                # ── Step 2: 씬 이미지 렌더링 ──────────────────────────
                progress.update(task, description="씬 이미지 렌더링 중...")
                renderer = SceneRenderer(path_a, path_b)
                scene_dir = tmpdir / "scenes"
                scene_paths = renderer.render_all(episode, scene_dir)
                progress.update(task, description=f"렌더링 완료 ({len(scene_paths)}개 씬)")

                # ── Step 3: 슬라이드쇼 영상 생성 ──────────────────────
                progress.update(task, description="영상 인코딩 중 (FFmpeg)...")
                creator = SlideshowCreator(
                    fps=cfg.video.fps,
                    codec=cfg.video.codec,
                    crf=cfg.video.crf
                )
                base_video = tmpdir / "base.mp4"
                creator.create_from_episode(scene_paths, episode, base_video)
                current_video = base_video
                progress.update(task, description="베이스 영상 완성")

                # ── Step 4: 인트로·아웃트로 합성 (선택) ──────────────
                if not no_intro:
                    progress.update(task, description="인트로/아웃트로 합성 중...")
                    io_gen = IntroOutroGenerator(cfg)
                    intro_p = tmpdir / "intro.mp4"
                    outro_p = tmpdir / "outro.mp4"
                    io_gen.make_intro(intro_p)
                    io_gen.make_outro(outro_p)
                    
                    full_video = tmpdir / "full.mp4"
                    concat_videos(
                        [intro_p, current_video, outro_p],
                        full_video,
                        cfg.video.codec,
                        cfg.video.crf,
                    )
                    current_video = full_video
                    progress.update(task, description="인트로/아웃트로 완성")

                # ── Step 5: BGM 믹싱 (선택) ───────────────────────────
                if not no_bgm:
                    progress.update(task, description="BGM 믹싱 중...")
                    # 대본 무드에 따라 BGM 선택
                    mood = episode.lines[0].emotion if episode.lines else "happy"
                    bgm_file = BgmSelector(cfg).select(mood)
                    if bgm_file:
                        AudioMixer(cfg).mix(current_video, bgm_file, output_path=final_path)
                        progress.update(task, description="BGM 믹싱 완료")
                    else:
                        shutil.copy2(current_video, final_path)
                        progress.update(task, description="BGM 없음 — 원본 저장")
                else:
                    shutil.copy2(current_video, final_path)

                progress.update(task, description="모든 작업 완료!")

        except Exception as e:
            logger.exception(f"영상 제작 중 오류 발생: {e}")
            console.print(f"[bold red]오류 발생:[/] {e}")
            raise typer.Exit(code=1)

    size_mb = final_path.stat().st_size / (1024 * 1024) if final_path.exists() else 0
    console.print(Panel(
        f"[bold green]티키타카 영상 생성 완료![/]\n\n"
        f"  파일  : [cyan]{final_path}[/]\n"
        f"  크기  : {size_mb:.1f} MB",
        title="완성",
        border_style="green",
    ))


# ─────────────────────────────────────────────────────────────────
# 명령어: serve
# ─────────────────────────────────────────────────────────────────

@app.command()
def serve(
    port: int = typer.Option(8000, "--port", "-p", help="서버 포트 번호"),
    reload: bool = typer.Option(False, "--reload", help="자동 재시작 모드"),
):
    """웹 인터페이스 서버를 시작합니다."""
    import uvicorn
    from modules.web_server import create_app

    console.print(Panel(
        f"[bold cyan]AutoDogShorts[/] - Web UI Server\n"
        f"[dim]URL: http://localhost:{port}[/]",
        title="Server Start",
        border_style="cyan",
    ))

    web_app = create_app()
    uvicorn.run(web_app, host="0.0.0.0", port=port, reload=reload)


# ─────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    app()
