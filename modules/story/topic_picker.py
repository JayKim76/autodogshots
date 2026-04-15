"""
AutoDogShorts 트렌드 주제 선택기
매번 다른 숏츠 인기 주제를 선택하고, 사용 기록을 JSON에 저장하여
재사용을 방지합니다.
"""

import json
import random
from pathlib import Path
from loguru import logger


# ─────────────────────────────────────────────────────────────────────
# 숏츠 인기 주제 풀 (50+ 항목)
# ─────────────────────────────────────────────────────────────────────
TRENDING_TOPICS = [
    # 먹이/음식
    {"key": "treat_fight",     "title": "간식 쟁탈전",       "emoji": "🍖", "tag": "먹방"},
    {"key": "food_jealousy",   "title": "밥 그릇 훔쳐보기",   "emoji": "👀", "tag": "먹방"},
    {"key": "watermelon",      "title": "수박 처음 먹어보기", "emoji": "🍉", "tag": "먹방"},
    {"key": "ice_cream",       "title": "아이스크림 도둑질",  "emoji": "🍦", "tag": "먹방"},
    {"key": "chicken_smell",   "title": "치킨 냄새 맡기",     "emoji": "🍗", "tag": "먹방"},
    # 산책/야외
    {"key": "walk_refusal",    "title": "산책 거부하기",      "emoji": "🏃", "tag": "산책"},
    {"key": "puddle_play",     "title": "웅덩이 발견",        "emoji": "💧", "tag": "산책"},
    {"key": "squirrel_chase",  "title": "다람쥐 추격전",      "emoji": "🐿️", "tag": "산책"},
    {"key": "other_dog",       "title": "다른 강아지 만남",   "emoji": "🐕", "tag": "산책"},
    {"key": "rain_walk",       "title": "비 오는 날 산책",    "emoji": "🌧️", "tag": "산책"},
    # 장난/놀이
    {"key": "toy_fight",       "title": "장난감 뺏기",        "emoji": "🎾", "tag": "놀이"},
    {"key": "hide_seek",       "title": "숨바꼭질",           "emoji": "🙈", "tag": "놀이"},
    {"key": "sofa_territory",  "title": "소파 자리 싸움",     "emoji": "🛋️", "tag": "놀이"},
    {"key": "ball_obsession",  "title": "공 집착",            "emoji": "⚽", "tag": "놀이"},
    {"key": "tug_war",         "title": "줄다리기 대결",      "emoji": "💪", "tag": "놀이"},
    # 수면/휴식
    {"key": "nap_spot",        "title": "낮잠 자리 다툼",     "emoji": "😴", "tag": "휴식"},
    {"key": "blanket_thief",   "title": "이불 도둑",          "emoji": "🛏️", "tag": "휴식"},
    {"key": "sunny_spot",      "title": "햇빛 자리 다툼",     "emoji": "☀️", "tag": "휴식"},
    # 목욕/그루밍
    {"key": "bath_escape",     "title": "목욕 거부하기",      "emoji": "🛁", "tag": "목욕"},
    {"key": "wet_shake",       "title": "목욕 후 신나게 탈탈", "emoji": "💦", "tag": "목욕"},
    {"key": "brush_fight",     "title": "빗질 싫어하기",      "emoji": "🪮", "tag": "그루밍"},
    # 훈련/명령
    {"key": "sit_fail",        "title": "앉아 훈련 실패",     "emoji": "🎓", "tag": "훈련"},
    {"key": "stay_cheat",      "title": "기다려 몰래 움직이기", "emoji": "🚶", "tag": "훈련"},
    {"key": "trick_competition","title": "재주 경쟁",         "emoji": "🎪", "tag": "훈련"},
    # 질투/감정
    {"key": "attention_jealousy","title": "사람 관심 독차지",  "emoji": "💚", "tag": "질투"},
    {"key": "new_toy_jealousy", "title": "새 장난감 질투",    "emoji": "😤", "tag": "질투"},
    {"key": "visitor_jealousy", "title": "손님한테 질투",     "emoji": "👤", "tag": "질투"},
    # 건강/수의사
    {"key": "vet_fear",        "title": "동물병원 공포",      "emoji": "🏥", "tag": "수의사"},
    {"key": "medicine_fail",   "title": "약 먹이기 대작전",   "emoji": "💊", "tag": "수의사"},
    {"key": "cone_of_shame",   "title": "넥카라 쓰기",        "emoji": "🔵", "tag": "수의사"},
    # 계절/이벤트
    {"key": "first_snow",      "title": "눈 처음 보기",       "emoji": "❄️", "tag": "계절"},
    {"key": "summer_heat",     "title": "더운 여름날",        "emoji": "🌞", "tag": "계절"},
    {"key": "halloween_costume","title": "할로윈 코스튬 입기", "emoji": "🎃", "tag": "이벤트"},
    {"key": "new_year",        "title": "새해 다짐",          "emoji": "🎉", "tag": "이벤트"},
    {"key": "birthday_cake",   "title": "생일파티",           "emoji": "🎂", "tag": "이벤트"},
    # 사람 흉내
    {"key": "selfie_time",     "title": "셀카 찍기",          "emoji": "📸", "tag": "인간흉내"},
    {"key": "phone_call",      "title": "전화 통화 흉내",     "emoji": "📱", "tag": "인간흉내"},
    {"key": "drama_watch",     "title": "드라마 보기",         "emoji": "📺", "tag": "인간흉내"},
    {"key": "workout",         "title": "같이 운동하기",      "emoji": "🏋️", "tag": "인간흉내"},
    # 음식 취향
    {"key": "vegetable_hate",  "title": "채소 싫어하기",      "emoji": "🥦", "tag": "편식"},
    {"key": "spicy_reaction",  "title": "매운 냄새 맡기",     "emoji": "🌶️", "tag": "편식"},
    {"key": "lemon_face",      "title": "레몬 처음 맛보기",   "emoji": "🍋", "tag": "편식"},
    # 개성/캐릭터
    {"key": "boss_fight",      "title": "집사는 누구 편?",    "emoji": "👑", "tag": "캐릭터"},
    {"key": "detective",       "title": "수상한 소리 수사",   "emoji": "🔍", "tag": "캐릭터"},
    {"key": "singing_contest",  "title": "노래 경쟁",         "emoji": "🎤", "tag": "캐릭터"},
    {"key": "cooking_show",    "title": "요리 도전",          "emoji": "👨‍🍳", "tag": "캐릭터"},
    {"key": "travel_planning",  "title": "여행 계획 짜기",    "emoji": "✈️", "tag": "캐릭터"},
    {"key": "morning_routine",  "title": "아침 일과 다툼",    "emoji": "⏰", "tag": "일상"},
    {"key": "bedtime_battle",   "title": "자기 전 한 판",     "emoji": "🌙", "tag": "일상"},
    {"key": "mirror_shock",    "title": "거울 처음 보기",     "emoji": "🪞", "tag": "일상"},
]


class TopicPicker:
    """
    숏츠 인기 주제를 중복 없이 순환 선택합니다.

    사용된 주제 키를 <logs_dir>/used_topics.json에 저장하여
    프로세스 재시작 후에도 중복을 방지합니다.
    """

    def __init__(self, logs_dir: str | Path = "./logs"):
        self.logs_dir = Path(logs_dir)
        self.logs_dir.mkdir(parents=True, exist_ok=True)
        self._state_file = self.logs_dir / "used_topics.json"
        self._used: list[str] = self._load_state()

    def _load_state(self) -> list[str]:
        if self._state_file.exists():
            try:
                data = json.loads(self._state_file.read_text(encoding="utf-8"))
                return data.get("used", [])
            except Exception:
                return []
        return []

    def _save_state(self) -> None:
        self._state_file.write_text(
            json.dumps({"used": self._used}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def pick(self) -> dict:
        """
        아직 사용하지 않은 주제 중 랜덤으로 선택합니다.
        모두 사용하면 초기화 후 다시 시작합니다.

        Returns:
            dict: {"key", "title", "emoji", "tag"} 형태의 주제 정보
        """
        all_keys = [t["key"] for t in TRENDING_TOPICS]
        available = [t for t in TRENDING_TOPICS if t["key"] not in self._used]

        if not available:
            logger.info("모든 주제를 사용했습니다. 주제 목록을 초기화합니다.")
            self._used = []
            available = TRENDING_TOPICS[:]

        topic = random.choice(available)
        self._used.append(topic["key"])
        self._save_state()

        logger.info(
            f"주제 선택: [{topic['tag']}] {topic['emoji']} {topic['title']} "
            f"(남은 주제: {len(available)-1}/{len(all_keys)})"
        )
        return topic

    def force_pick(self, key: str) -> dict:
        """
        키를 직접 지정하여 특정 주제를 선택합니다 (사용 기록에 추가됨).

        Args:
            key: TRENDING_TOPICS 중 하나의 key 값

        Returns:
            dict: 해당 주제 정보

        Raises:
            ValueError: 존재하지 않는 키
        """
        matches = [t for t in TRENDING_TOPICS if t["key"] == key]
        if not matches:
            raise ValueError(f"주제 키를 찾을 수 없습니다: '{key}'. 사용 가능: {[t['key'] for t in TRENDING_TOPICS]}")
        topic = matches[0]
        if key not in self._used:
            self._used.append(key)
            self._save_state()
        logger.info(f"주제 강제 지정: {topic['emoji']} {topic['title']}")
        return topic

    @property
    def remaining_count(self) -> int:
        """아직 사용하지 않은 주제 수"""
        return len([t for t in TRENDING_TOPICS if t["key"] not in self._used])

    @property
    def total_count(self) -> int:
        return len(TRENDING_TOPICS)


if __name__ == "__main__":
    picker = TopicPicker("./logs")
    for i in range(5):
        t = picker.pick()
        print(f"{i+1}. [{t['tag']}] {t['emoji']} {t['title']}")
    print(f"남은 주제: {picker.remaining_count}/{picker.total_count}")
