"""
AutoDogShorts AI 에피소드 대본 생성기
Gemini API를 사용해 두 강아지의 티키타카 대화 대본을 생성합니다.
"""

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
from loguru import logger

load_dotenv()

# ─────────────────────────────────────────────────────────────────────
# 데이터 모델
# ─────────────────────────────────────────────────────────────────────

@dataclass
class DialogLine:
    """티키타카 대화 한 줄"""
    speaker: str          # 화자 이름 (dog_a 또는 dog_b)
    text: str             # 대사 내용
    emotion: str          # 감정 (happy / surprised / angry / sad / excited / smug / confused)
    duration_sec: float   # 이 씬을 화면에 보여줄 시간 (초)

    @property
    def emotion_emoji(self) -> str:
        """감정에 맞는 이모지 반환"""
        mapping = {
            "happy":     "😊",
            "surprised": "😮",
            "angry":     "😤",
            "sad":       "🥺",
            "excited":   "🤩",
            "smug":      "😏",
            "confused":  "🤔",
            "shy":       "😳",
            "sleepy":    "😪",
        }
        return mapping.get(self.emotion, "🐾")


@dataclass
class Episode:
    """한 에피소드 전체"""
    topic_title: str       # 주제 제목 (예: "간식 쟁탈전")
    topic_emoji: str       # 대표 이모지
    topic_tag: str         # 카테고리 태그
    dog_a_name: str
    dog_b_name: str
    title: str             # 에피소드 타이틀 (영상 상단 표시용)
    lines: list[DialogLine]

    @property
    def total_duration(self) -> float:
        """전체 대화 길이 (초)"""
        return sum(ln.duration_sec for ln in self.lines)


# ─────────────────────────────────────────────────────────────────────
# 에피소드 생성기
# ─────────────────────────────────────────────────────────────────────

_FALLBACK_SCRIPTS: dict[str, list[dict]] = {
    "treat_fight": [
        {"speaker": "A", "text": "그 간식… 내 거야.", "emotion": "smug", "duration_sec": 2.5},
        {"speaker": "B", "text": "어? 나도 받았는데?!", "emotion": "surprised", "duration_sec": 2.5},
        {"speaker": "A", "text": "내가 먼저 봤으니까 내 거지~", "emotion": "smug", "duration_sec": 3.0},
        {"speaker": "B", "text": "...집사는 공평했다고!", "emotion": "angry", "duration_sec": 2.5},
        {"speaker": "A", "text": "(두 개 다 입에 물고) 응~", "emotion": "happy", "duration_sec": 2.0},
        {"speaker": "B", "text": "야!!! 집사아아아!!!", "emotion": "angry", "duration_sec": 2.5},
    ],
    "_default": [
        {"speaker": "A", "text": "오늘도 신나는 하루야!", "emotion": "excited", "duration_sec": 2.5},
        {"speaker": "B", "text": "뭔가 좋은 일이 생길 것 같아~", "emotion": "happy", "duration_sec": 2.5},
        {"speaker": "A", "text": "당연하지! 우리가 함께니까!", "emotion": "happy", "duration_sec": 3.0},
        {"speaker": "B", "text": "맞아, 최고야!", "emotion": "excited", "duration_sec": 2.0},
        {"speaker": "A", "text": "그나저나 간식은 어디 있지?", "emotion": "confused", "duration_sec": 2.5},
        {"speaker": "B", "text": "...나도 그 생각 하고 있었어.", "emotion": "smug", "duration_sec": 2.5},
    ],
}

SYSTEM_PROMPT = """당신은 두 강아지의 타격감 넘치는 티키타카 대본을 쓰는 숏츠 작가입니다.
가장 중요한 컨셉은 '톰과 제리' 애니메이션입니다!
한 마리는 끊임없이 깐족거리고 놀리는 약삭빠른 장난꾸러기(제리 역할)이고, 다른 한 마리는 매번 혼내주려다 당하거나 억울하게 분노하는 역할(톰 역할)이 되어야 합니다.
주제에 따라 누가 톰이고 누가 제리일지 매번 무작위로 재미있게 설정하세요.
대화는 쫓고 쫓기는 느낌의 슬랩스틱 코미디처럼 빠르고 역동적이고 과장되어야 합니다.
반드시 JSON 형식으로만 응답하세요."""

def _build_user_prompt(
    dog_a: str,
    dog_b: str,
    topic_title: str,
    topic_tag: str,
    lines_min: int = 8,
    lines_max: int = 14,
) -> str:
    return f"""두 강아지 "{dog_a}"(강아지 A)와 "{dog_b}"(강아지 B)의 대화를 써주세요.

주제: {topic_title} (카테고리: {topic_tag})

규칙:
1. {lines_min}~{lines_max}줄의 숨 막히는 티키타카 대화
2. '톰과 제리'식 슬랩스틱 느낌 (한 명은 엄청 깐족대고, 한 명은 극대노 혹은 허탈함)
3. 상황에 맞춰 "{dog_a}"와 "{dog_b}" 중 누가 능글맞은 장난꾸러기고 누가 분노하는 역할인지 임의로 부여
4. 말투는 유머러스한 반말과 이모지를 적극 사용
5. 대사는 화면에 짧게 짧게 넘어가야 하니 한 문장을 최대 25자 이내로 구성
6. 쫓고 쫓기거나 물리적인 장난(예: 꿀밤, 도망, 물어뜯기 흉내)을 암시하는 지문/대사 포함
7. 마지막 장면은 통쾌한 반전이거나 완전히 허탈한 웃음 포인트로 마무리

응답은 반드시 아래 JSON 형식으로만:
{{
  "episode_title": "에피소드 제목 (15자 이내)",
  "lines": [
    {{
      "speaker": "A 또는 B",
      "text": "대사 내용",
      "emotion": "happy|surprised|angry|sad|excited|smug|confused|shy|sleepy 중 하나",
      "duration_sec": 2.5
    }}
  ]
}}"""


class EpisodeGenerator:
    """
    Gemini API를 사용해 강아지 티키타카 에피소드 대본을 생성합니다.
    API 호출 실패 시 사전 작성된 폴백 대본을 사용합니다.
    """

    def __init__(
        self,
        dog_a_name: str,
        dog_b_name: str,
        model: str = "gemini-2.0-flash",
        lines_min: int = 8,
        lines_max: int = 14,
    ):
        self.dog_a = dog_a_name
        self.dog_b = dog_b_name
        self.model = model
        self.lines_min = lines_min
        self.lines_max = lines_max
        self._client = self._init_client()

    def _init_client(self):
        """Gemini 클라이언트 초기화"""
        api_key = os.getenv("GEMINI_API_KEY", "")
        if not api_key:
            logger.warning("GEMINI_API_KEY 가 설정되지 않았습니다. 폴백 대본을 사용합니다.")
            return None
        try:
            import google.generativeai as genai
            genai.configure(api_key=api_key)
            client = genai.GenerativeModel(
                model_name=self.model,
                system_instruction=SYSTEM_PROMPT,
            )
            logger.info(f"Gemini 클라이언트 초기화 완료 (모델: {self.model})")
            return client
        except ImportError:
            logger.warning("google-generativeai 패키지가 없습니다. 폴백 대본을 사용합니다.")
            return None
        except Exception as e:
            logger.warning(f"Gemini 초기화 실패 ({e}). 폴백 대본을 사용합니다.")
            return None

    def generate(self, topic: dict) -> Episode:
        """
        에피소드 대본 생성

        Args:
            topic: TopicPicker.pick() 이 반환한 주제 dict
                   {"key", "title", "emoji", "tag"}

        Returns:
            Episode: 완성된 에피소드 대본
        """
        topic_key = topic["key"]
        topic_title = topic["title"]
        topic_tag = topic["tag"]
        topic_emoji = topic["emoji"]

        logger.info(f"에피소드 대본 생성 시작: {topic_emoji} {topic_title}")

        raw_lines: Optional[list[dict]] = None

        if self._client is not None:
            raw_lines = self._call_gemini(topic_title, topic_tag)

        if raw_lines is None:
            logger.warning("AI 생성 실패. 사전 작성된 폴백 대본을 사용합니다.")
            raw_lines = (
                _FALLBACK_SCRIPTS.get(topic_key)
                or _FALLBACK_SCRIPTS["_default"]
            )

        lines = self._parse_lines(raw_lines)
        episode_title = f"{topic_emoji} {topic_title}"

        ep = Episode(
            topic_title=topic_title,
            topic_emoji=topic_emoji,
            topic_tag=topic_tag,
            dog_a_name=self.dog_a,
            dog_b_name=self.dog_b,
            title=episode_title,
            lines=lines,
        )
        logger.info(
            f"에피소드 생성 완료: '{episode_title}' — "
            f"{len(ep.lines)}줄, 총 {ep.total_duration:.1f}초"
        )
        return ep

    def _call_gemini(self, topic_title: str, topic_tag: str) -> Optional[list[dict]]:
        """Gemini API 호출 및 JSON 파싱"""
        prompt = _build_user_prompt(
            self.dog_a, self.dog_b, topic_title, topic_tag,
            self.lines_min, self.lines_max,
        )
        try:
            response = self._client.generate_content(prompt)
            text = response.text.strip()
            logger.debug(f"Gemini 응답:\n{text[:300]}...")

            # JSON 블록 추출 (```json ... ``` 또는 순수 JSON)
            match = re.search(r"```json\s*(.*?)\s*```", text, re.DOTALL)
            if match:
                text = match.group(1)
            elif text.startswith("{"):
                pass  # 순수 JSON
            else:
                # 첫 번째 { 부터 마지막 } 까지 추출 시도
                start = text.find("{")
                end = text.rfind("}") + 1
                if start >= 0 and end > start:
                    text = text[start:end]
                else:
                    raise ValueError("JSON 블록을 찾을 수 없습니다.")

            data = json.loads(text)
            lines = data.get("lines", [])
            if not lines:
                raise ValueError("lines 필드가 비어 있습니다.")

            logger.info(f"Gemini 대본 생성 성공: {len(lines)}줄")
            return lines

        except Exception as e:
            logger.error(f"Gemini API 오류: {e}")
            return None

    def _parse_lines(self, raw: list[dict]) -> list[DialogLine]:
        """raw JSON 줄 목록을 DialogLine 객체로 변환"""
        lines: list[DialogLine] = []
        for item in raw:
            speaker_raw = str(item.get("speaker", "A")).strip().upper()
            speaker = self.dog_a if speaker_raw in ("A", self.dog_a) else self.dog_b
            text = str(item.get("text", "")).strip()
            emotion = str(item.get("emotion", "happy")).lower()
            duration = float(item.get("duration_sec", 2.5))
            duration = max(1.5, min(5.0, duration))  # 1.5~5초 범위 클램프

            if text:
                lines.append(DialogLine(speaker=speaker, text=text, emotion=emotion, duration_sec=duration))

        return lines


if __name__ == "__main__":
    from modules.story.topic_picker import TopicPicker

    picker = TopicPicker("./logs")
    topic = picker.pick()

    gen = EpisodeGenerator("콩이", "팥이")
    ep = gen.generate(topic)

    print(f"\n=== {ep.title} ===")
    for i, ln in enumerate(ep.lines, 1):
        print(f"{i:2d}. [{ln.speaker}] {ln.emotion_emoji} {ln.text}  ({ln.duration_sec}s)")
    print(f"\n총 {ep.total_duration:.1f}초")
