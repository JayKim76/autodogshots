"""
AutoDogShorts 폴더 감시기
watchdog 이벤트 기반으로 신규 영상 파일을 감지하고 파이프라인 큐에 추가합니다.
"""

import queue
import threading
import time
from pathlib import Path
from typing import Callable, Optional

from loguru import logger
from watchdog.events import FileCreatedEvent, FileMovedEvent, FileSystemEventHandler
from watchdog.observers import Observer

from core.config_loader import AppConfig
from modules.collector.validator import VideoValidator

SUPPORTED_EXTENSIONS = {".mp4", ".mov", ".avi", ".mkv"}


class VideoEventHandler(FileSystemEventHandler):
    """
    파일 시스템 이벤트 핸들러

    신규 파일 생성 또는 이동 이벤트를 감지하여
    지원 확장자 확인 → 쓰기 완료 대기 → 큐에 추가합니다.
    """

    def __init__(
        self,
        video_queue: queue.Queue,
        validator: VideoValidator,
        processed_paths: set[str],
        write_wait_sec: float = 2.0,
    ):
        super().__init__()
        self.video_queue = video_queue
        self.validator = validator
        self.processed_paths = processed_paths
        self.write_wait_sec = write_wait_sec
        self._pending_lock = threading.Lock()
        self._pending: set[str] = set()

    def _is_supported(self, path: str) -> bool:
        return Path(path).suffix.lower() in SUPPORTED_EXTENSIONS

    def _wait_and_enqueue(self, file_path: str) -> None:
        """파일 쓰기가 완료될 때까지 대기 후 큐에 추가"""
        path = Path(file_path)
        # 파일 크기가 안정될 때까지 대기
        prev_size = -1
        for _ in range(10):
            time.sleep(self.write_wait_sec)
            try:
                curr_size = path.stat().st_size
            except FileNotFoundError:
                logger.warning(f"파일이 사라졌습니다: {file_path}")
                return
            if curr_size == prev_size and curr_size > 0:
                break
            prev_size = curr_size

        # 중복 체크
        if file_path in self.processed_paths:
            logger.debug(f"이미 처리된 파일 (스킵): {path.name}")
            with self._pending_lock:
                self._pending.discard(file_path)
            return

        # 품질 검사
        ok, reason = self.validator.validate(path)
        if not ok:
            logger.info(f"품질 검사 실패 (스킵): {path.name} — {reason}")
            with self._pending_lock:
                self._pending.discard(file_path)
            return

        self.processed_paths.add(file_path)
        self.video_queue.put(file_path)
        logger.info(f"큐에 추가: {path.name}")

        with self._pending_lock:
            self._pending.discard(file_path)

    def _schedule(self, file_path: str) -> None:
        """중복 없이 백그라운드 처리 스레드 실행"""
        with self._pending_lock:
            if file_path in self._pending:
                return
            self._pending.add(file_path)

        thread = threading.Thread(
            target=self._wait_and_enqueue,
            args=(file_path,),
            daemon=True,
        )
        thread.start()

    def on_created(self, event: FileCreatedEvent) -> None:
        if event.is_directory:
            return
        if self._is_supported(event.src_path):
            logger.debug(f"신규 파일 감지: {event.src_path}")
            self._schedule(event.src_path)

    def on_moved(self, event: FileMovedEvent) -> None:
        if event.is_directory:
            return
        if self._is_supported(event.dest_path):
            logger.debug(f"파일 이동 감지: {event.dest_path}")
            self._schedule(event.dest_path)


class FolderWatcher:
    """
    지정 폴더를 감시하여 신규 영상 파일을 파이프라인 콜백으로 전달합니다.

    사용법:
        watcher = FolderWatcher(config)
        watcher.start(on_new_video=lambda path: pipeline.run(path))
        watcher.join()  # 데몬 실행 (Ctrl+C로 종료)
    """

    def __init__(self, config: AppConfig):
        self.cfg = config
        self.watch_dir = Path(config.paths.raw_input).resolve()
        self.validator = VideoValidator(config)
        self._queue: queue.Queue = queue.Queue()
        self._processed: set[str] = set()
        self._observer: Optional[Observer] = None
        self._stop_event = threading.Event()

    def start(self, on_new_video: Callable[[str], None]) -> None:
        """
        폴더 감시 및 처리 루프 시작

        Args:
            on_new_video: 새 영상 경로를 받아 처리하는 콜백 함수
        """
        self.watch_dir.mkdir(parents=True, exist_ok=True)
        handler = VideoEventHandler(self._queue, self.validator, self._processed)

        self._observer = Observer()
        self._observer.schedule(handler, str(self.watch_dir), recursive=False)
        self._observer.start()
        logger.info(f"폴더 감시 시작: {self.watch_dir}")

        # 소비 루프 — 별도 스레드
        consumer = threading.Thread(
            target=self._consume,
            args=(on_new_video,),
            daemon=True,
        )
        consumer.start()

    def _consume(self, callback: Callable[[str], None]) -> None:
        """큐에서 영상 경로를 꺼내 콜백 호출"""
        while not self._stop_event.is_set():
            try:
                file_path = self._queue.get(timeout=1.0)
                logger.info(f"처리 시작: {Path(file_path).name}")
                try:
                    callback(file_path)
                except Exception as e:
                    logger.error(f"파이프라인 오류: {e}", exc_info=True)
                finally:
                    self._queue.task_done()
            except queue.Empty:
                continue

    def stop(self) -> None:
        """감시 중지"""
        self._stop_event.set()
        if self._observer:
            self._observer.stop()
            self._observer.join()
        logger.info("폴더 감시 중지")

    def join(self) -> None:
        """Ctrl+C까지 블로킹"""
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            logger.info("KeyboardInterrupt — 감시 종료")
            self.stop()


if __name__ == "__main__":
    from core.config_loader import load_config

    cfg = load_config()
    watcher = FolderWatcher(cfg)

    def mock_pipeline(path: str) -> None:
        print(f"[테스트] 파이프라인 실행: {path}")

    watcher.start(on_new_video=mock_pipeline)
    print(f"'{cfg.paths.raw_input}' 폴더를 감시합니다. Ctrl+C로 종료.")
    watcher.join()
