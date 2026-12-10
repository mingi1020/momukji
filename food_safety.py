"""모먹지? 남은 음식 보관·재가열 안전 기준 (파이썬 고정 규칙 — AI 판단보다 먼저 적용해요)

출처 (공개 기준을 쉬운 말로 옮겼어요. 바꾸려면 이 파일의 표만 고치면 돼요)
- 식품의약품안전처 '식중독 예방 6대 수칙'·가정 내 음식 보관 안내: 조리한 음식은 식힌 뒤 빨리 냉장, 다시 먹을 때 중심 온도 75℃ 1분 이상 가열
- USDA FSIS 'Leftovers and Food Safety': 조리 음식 냉장 3~4일, 실온 2시간 넘게 둔 음식은 버리기, 재가열 165℉(74℃),
  국·소스는 팔팔 끓여서, 냉장 해동한 음식은 다시 얼릴 수 있지만 품질이 떨어지고, 전자레인지·찬물 해동한 것은 바로 조리
앱의 권장 소비 기한(kb.LEFTOVER_DAYS)은 이 기준보다 짧거나 같게 잡혀 있어요.
"""

import datetime as dt

COOKED_FRIDGE_MAX_DAYS = 4          # 조리 음식 냉장 보관 최대 (USDA 3~4일)
ROOM_TEMP_MAX_HOURS = 2             # 실온에 이보다 오래 둔 음식은 먹지 않기

COMMON = [
    "다시 먹을 때는 속까지 뜨겁게 데워요 (중심 온도 75℃ 이상에서 1분 넘게).",
    "먹을 만큼만 덜어서 데우고, 한 번 데운 음식은 다시 보관하지 않아요.",
    f"실온에 {ROOM_TEMP_MAX_HOURS}시간 넘게 둔 음식은 먹지 말고 버려요.",
]
# (키워드, 추가 안내) 앞에서부터 맞는 것을 모두 붙여요
BY_KIND = [
    (("국", "찌개", "탕", "전골", "죽", "카레", "소스"), "국물 요리는 냄비에 옮겨 한 번 팔팔 끓인 뒤 먹어요."),
    (("밥",), "밥은 식으면 바로 냉장·냉동해요. 실온에 오래 둔 밥은 데워도 안전하지 않아요."),
    (("생선", "고등어", "삼치", "연어", "오징어", "새우", "조개", "바지락", "해물", "회"),
     "생선·해산물 요리는 하루 이틀 안에 먹어요. 비린내나 끈적임이 있으면 버려요."),
    (("나물", "무침", "샐러드", "겉절이"), "무침·샐러드는 다시 데우지 않는 음식이라 냉장 상태로 빨리 먹고, 물이 생기거나 냄새가 나면 버려요."),
    (("튀김", "전", "부침"), "튀김·전은 전자레인지보다 프라이팬·에어프라이어로 데워야 눅눅하지 않아요 (속까지 뜨겁게)."),
]
EXPIRED = "권장 소비 기한이 지났어요. 다시 요리하지 말고 버려 주세요."
TODAY = "오늘까지 먹어야 해요. 데워서 바로 드시는 걸 권해요 (새 요리로 바꾸려면 오늘 안에)."
NO_REFREEZE = "얼렸다가 녹인 음식은 다시 얼리지 말고, 녹인 날 다 먹어요."


def notes(item_name: str, days_left, frozen: bool = False) -> list:
    """남은 음식 하나의 안전 안내 문장 목록 (화면에 그대로 보여 줘요)"""
    if days_left is not None and days_left < 0:
        return [EXPIRED]
    out = []
    if days_left == 0:
        out.append(TODAY)
    for kws, text in BY_KIND:
        if any(k in item_name for k in kws):
            out.append(text)
    out += COMMON
    if frozen:
        out.append(NO_REFREEZE)
    return out


def usable_for_ai(item: dict) -> bool:
    """AI 에 '활용법'을 물어봐도 되는 남은 음식인가: 기한이 안 지났고, 조리 후 냉장 최대 일수를 넘지 않음"""
    dl = item.get("days_left")
    if dl is not None and dl < 0:
        return False
    try:
        stored = dt.date.fromisoformat(item.get("stored_on") or "")
        if (dt.date.today() - stored).days > COOKED_FRIDGE_MAX_DAYS and "김치" not in item.get("item_name", ""):
            return False
    except ValueError:
        pass
    return True


# AI 활용법 문구에 이런 말이 있으면 안전 기준과 어긋나서 화면에 내지 않아요
UNSAFE_WORDS = ("다시 얼", "재냉동", "실온에 두", "상온에 두", "데우지 않고 그대로", "덜 익혀", "냄새가 나도")


def idea_is_safe(text: str) -> bool:
    return not any(w in (text or "") for w in UNSAFE_WORDS)
