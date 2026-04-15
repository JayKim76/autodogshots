"""
AutoDogShorts Telegram Bot 알림 모듈
python-telegram-bot v20 비동기 방식으로 편집 완료 알림을 전송합니다.
"""

from pathlib import Path
from typing import Optional

from loguru import logger

from core.config_loader import AppConfig


class TelegramNotifier:
    """
    Telegram Bot 알림 전송기

    편집 완료 시:
    - 썸네일 이미지
    - 영상 정보 (무드, 소요시간, 클립 수)
    - 승인(✅) / 재편집(🔄) 인라인 버튼

    오류 발생 시:
    - 오류 메시지 + 스택 트레이스 요약
    """

    def __init__(self, config: AppConfig):
        self.cfg = config
        self.token = config.telegram.token
        self.chat_id = config.telegram.chat_id
        self._bot = None

    def _get_bot(self):
        """Bot 인스턴스 지연 초기화 (토큰 없을 때 import 오류 방지)"""
        if self._bot is None:
            if not self.token or self.token == "your_telegram_bot_token_here":
                raise ValueError(
                    "TELEGRAM_BOT_TOKEN이 설정되지 않았습니다. .env 파일을 확인하세요."
                )
            from telegram import Bot
            self._bot = Bot(token=self.token)
        return self._bot

    async def send_completion(
        self,
        video_path: Path,
        thumbnail_path: Optional[Path],
        mood: str,
        edit_duration_sec: float,
        highlight_count: int,
        edited_video_id: Optional[int] = None,
    ) -> None:
        """
        편집 완료 알림 전송

        Args:
            video_path: 완성된 Shorts 파일 경로
            thumbnail_path: 썸네일 이미지 경로 (없으면 텍스트만)
            mood: 영상 무드
            edit_duration_sec: 편집 소요 시간 (초)
            highlight_count: 사용된 하이라이트 클립 수
            edited_video_id: DB EditedVideo ID (인라인 버튼용)
        """
        mood_emoji = {
            "comic": "😂",
            "healing": "🐾",
            "tension": "😤",
            "active": "🐕",
        }.get(mood, "🎬")

        mins = int(edit_duration_sec // 60)
        secs = int(edit_duration_sec % 60)
        duration_str = f"{mins}분 {secs}초" if mins > 0 else f"{secs}초"

        caption = (
            f"{mood_emoji} *AutoDogShorts 편집 완료!*\n\n"
            f"📁 파일: `{video_path.name}`\n"
            f"🎭 무드: {mood}\n"
            f"✂️ 하이라이트: {highlight_count}개 클립\n"
            f"⏱️ 편집 소요: {duration_str}\n\n"
            f"📂 경로: `{video_path}`"
        )

        try:
            bot = self._get_bot()
            from telegram import InlineKeyboardButton, InlineKeyboardMarkup

            keyboard = InlineKeyboardMarkup([
                [
                    InlineKeyboardButton("✅ 승인 (업로드)", callback_data=f"approve:{edited_video_id}"),
                    InlineKeyboardButton("🔄 재편집", callback_data=f"reedit:{edited_video_id}"),
                ]
            ])

            if thumbnail_path and thumbnail_path.exists():
                with open(thumbnail_path, "rb") as thumb_file:
                    await bot.send_photo(
                        chat_id=self.chat_id,
                        photo=thumb_file,
                        caption=caption,
                        parse_mode="Markdown",
                        reply_markup=keyboard,
                    )
            else:
                await bot.send_message(
                    chat_id=self.chat_id,
                    text=caption,
                    parse_mode="Markdown",
                    reply_markup=keyboard,
                )

            logger.info(f"Telegram 알림 전송 완료: {video_path.name}")

        except Exception as e:
            logger.error(f"Telegram 알림 전송 실패: {e}", exc_info=True)
            raise

    async def send_error(
        self,
        error_message: str,
        file_name: Optional[str] = None,
        traceback_str: Optional[str] = None,
    ) -> None:
        """
        오류 알림 전송

        Args:
            error_message: 오류 메시지
            file_name: 처리 중이던 파일명
            traceback_str: 스택 트레이스 (너무 길면 앞 500자만)
        """
        text = (
            f"❌ *AutoDogShots 오류 발생*\n\n"
            f"📁 파일: `{file_name or 'N/A'}`\n"
            f"💬 오류: {error_message}\n"
        )
        if traceback_str:
            snippet = traceback_str[-500:]
            text += f"\n```\n{snippet}\n```"

        text += "\n⚠️ 로그를 확인하고 파이프라인을 재시작하세요."

        try:
            bot = self._get_bot()
            await bot.send_message(
                chat_id=self.chat_id,
                text=text,
                parse_mode="Markdown",
            )
            logger.info("Telegram 오류 알림 전송 완료")
        except Exception as e:
            logger.error(f"Telegram 오류 알림도 실패: {e}", exc_info=True)


if __name__ == "__main__":
    import asyncio
    from core.config_loader import load_config

    async def test():
        cfg = load_config()
        notifier = TelegramNotifier(cfg)
        await notifier.send_completion(
            video_path=Path("./output/test_shorts.mp4"),
            thumbnail_path=None,
            mood="comic",
            edit_duration_sec=142.5,
            highlight_count=8,
            edited_video_id=1,
        )
        print("테스트 알림 전송 완료")

    asyncio.run(test())
