"""모먹지? 재료 가격표 (재료 이름·단위·포장 수량·포장 가격·분류)

식단 생성 방식과 상관없이 계속 쓰는 데이터예요. (메뉴·레시피는 AI 가 만들어요)
- INGREDIENTS[이름] = (단위, 포장 수량, 포장 가격(원), 분류)
  예) "돼지고기 앞다리살": ("g", 500, 8000, "정육·수산") -> 500g 한 팩이 8,000원
- 장보기는 '포장 단위'로 올림해서 계산해요. (150g 필요해도 500g 팩을 사야 하니까요)
- BASE_INGREDIENTS 의 가격은 '기본 추정치'예요. scripts/update_prices.py 가 네이버 쇼핑 시세를 ingredient_prices.json 에
  저장하면, 앱을 켤 때 그 값으로 바꿔요(PRICE_STATUS 에 재료별 출처). 파일에 없는 재료는 추정치 그대로.
- AI 가 쓴 재료 중 가격표에 없는 것은 AI_INGREDIENTS 에 'AI 추정 가격'으로 따로 등록해요 (가격표 재료는 덮어쓰지 않아요).
- 기본 양념(간장·소금·설탕·식용유·참기름 등)은 집에 있다고 보고 넣지 않았어요.
- 이 파일은 v1(AI 전용) 전환 때 menu_data.py 에서 떼어 냈어요. (예전 원본이 있던 legacy 폴더는 2026-12-10 정리 때 지웠어요.)
"""

import prices

BREAKFAST = "breakfast"
LUNCH = "lunch"
DINNER = "dinner"
BOTH = (LUNCH, DINNER)
MEALS = (BREAKFAST, LUNCH, DINNER)                    # 하루 끼니 순서
MEAL_KO = {BREAKFAST: "아침", LUNCH: "점심", DINNER: "저녁"}


def meal_rank(meal: str) -> int:
    """끼니 정렬 순서: 아침 0, 점심 1, 저녁 2 (모르는 값은 맨 뒤)"""
    return MEALS.index(meal) if meal in MEALS else len(MEALS)


def meals_label(meals) -> str:
    """끼니 목록 -> '아침·저녁' 같은 글자 (순서대로)"""
    ms = sorted({m for m in meals if m in MEAL_KO}, key=meal_rank)
    return "·".join(MEAL_KO[m] for m in ms)

CATEGORY_ORDER = ["정육·수산", "계란·두부", "채소", "곡물·면", "가공·기타"]

BASE_INGREDIENTS = {
    # ---- 정육·수산 ----
    "돼지고기 앞다리살": ("g", 500, 8000, "정육·수산"),
    "돼지고기 삼겹살": ("g", 400, 9000, "정육·수산"),
    "닭다리살": ("g", 500, 7500, "정육·수산"),
    "닭가슴살": ("g", 500, 6500, "정육·수산"),
    "소고기 불고기용": ("g", 200, 6000, "정육·수산"),
    "고등어": ("마리", 1, 3500, "정육·수산"),
    "오징어": ("마리", 1, 3500, "정육·수산"),
    "북어채": ("g", 100, 3500, "정육·수산"),
    "진미채": ("g", 100, 3500, "정육·수산"),
    "멸치(볶음용)": ("g", 100, 3000, "정육·수산"),
    "건미역": ("g", 50, 2500, "정육·수산"),
    "돼지고기 다짐육": ("g", 300, 4500, "정육·수산"),
    "소고기 국거리": ("g", 300, 10000, "정육·수산"),
    "삼치": ("마리", 1, 5000, "정육·수산"),
    "냉동 새우살": ("g", 300, 7000, "정육·수산"),
    "바지락": ("g", 500, 5000, "정육·수산"),
    # ---- 계란·두부 ----
    "계란": ("개", 10, 3000, "계란·두부"),
    "두부": ("모", 1, 2000, "계란·두부"),
    "순두부": ("봉", 1, 2000, "계란·두부"),
    "메추리알": ("개", 30, 4000, "계란·두부"),
    # ---- 채소 ----
    "양파": ("개", 3, 2000, "채소"),
    "대파": ("단", 1, 2500, "채소"),
    "콩나물": ("g", 300, 1500, "채소"),
    "시금치": ("g", 200, 3000, "채소"),
    "애호박": ("개", 1, 1500, "채소"),
    "감자": ("개", 3, 2500, "채소"),
    "당근": ("개", 2, 2000, "채소"),
    "오이": ("개", 2, 2000, "채소"),
    "양배추": ("g", 500, 2500, "채소"),
    "상추": ("g", 150, 2500, "채소"),
    "샐러드채소": ("g", 200, 3000, "채소"),
    "연근": ("g", 200, 3500, "채소"),
    "김치": ("g", 500, 3500, "채소"),
    "무": ("개", 1, 2500, "채소"),
    "알배추": ("개", 1, 3000, "채소"),
    "느타리버섯": ("g", 200, 2500, "채소"),
    "부추": ("g", 200, 2500, "채소"),
    "숙주": ("g", 300, 1500, "채소"),
    "가지": ("개", 2, 2500, "채소"),
    "브로콜리": ("개", 1, 2500, "채소"),
    # ---- 곡물·면 ----
    "쌀": ("g", 1000, 3300, "곡물·면"),
    "소면": ("g", 500, 2500, "곡물·면"),
    "우동면": ("g", 200, 1800, "곡물·면"),
    "칼국수면": ("g", 400, 2500, "곡물·면"),
    "당면": ("g", 300, 3000, "곡물·면"),
    "떡볶이떡": ("g", 500, 3000, "곡물·면"),
    "떡국떡": ("g", 500, 4000, "곡물·면"),
    "라면사리": ("개", 5, 4000, "곡물·면"),
    "부침가루": ("g", 500, 2500, "곡물·면"),
    # ---- 가공·기타 ----
    "어묵": ("g", 200, 2500, "가공·기타"),
    "소시지": ("g", 300, 3500, "가공·기타"),
    "참치캔": ("캔", 1, 2000, "가공·기타"),
    "카레가루": ("g", 100, 2500, "가공·기타"),
    "짜장가루": ("g", 100, 2500, "가공·기타"),
    "햄(통조림)": ("g", 200, 4000, "가공·기타"),
    "냉동 만두": ("g", 500, 5500, "가공·기타"),
    "김밥김": ("봉", 1, 3000, "가공·기타"),      # 1봉 = 10장
    "조미김": ("봉", 8, 4000, "가공·기타"),      # 도시락김 8봉
    "단무지": ("g", 300, 2000, "가공·기타"),
}

# 수집한 시세(ingredient_prices.json)를 덮어쓴 '실제로 쓰는 가격표'. PRICE_STATUS 는 재료별 가격 출처(시세/추정치)
INGREDIENTS, PRICE_STATUS = prices.apply(BASE_INGREDIENTS, prices.load())


# ---------------------------------------------------------------- 제외 재료 검사 (식단 생성·AI 추천·냉장고 털기가 같이 써요)
# 같은 재료의 다른 이름 (AI 가 이렇게 부르기도 해요). 김치를 빼면 묵은지·깍두기 메뉴도 빠져요
EXCLUDE_ALIASES = {"김치": ("묵은지", "깍두기", "겉절이", "섞박지", "갓김치", "총각김치", "열무김치")}


def _contains(text: str, ex: str) -> bool:
    """text 안에 제외 재료 ex 가 들어 있나. 단, 가격표의 '다른 재료' 이름 속 글자는 빼고 봐요
    (예: '고추'를 빼도 가격표에 따로 있는 '고추장'은 다른 재료라서 걸리지 않아요. '배추김치'·'김치볶음밥'은 '김치'로 걸려요)"""
    if len(ex) < 2:                       # 한 글자 이름(무·파 …)은 다른 낱말에 너무 많이 섞여서 이름이 같을 때만 봐요
        return text == ex
    for other in BASE_INGREDIENTS:
        if other != ex and ex in other:
            text = text.replace(other, " ")
    return ex in text


def excluded_hits(ing_names, exclude, menu_name: str = "") -> list:
    """메뉴(재료 이름들 + 메뉴 이름)에 들어간 제외 재료 목록. 비어 있으면 괜찮은 메뉴예요.
    재료 이름이 같을 때뿐 아니라, AI 가 붙인 다른 이름(배추김치·묵은지)이나 메뉴 이름(김치볶음밥)으로도 찾아요"""
    hits = []
    names = [str(n) for n in ing_names]
    for ex in sorted(set(exclude)):
        terms = (ex,) + EXCLUDE_ALIASES.get(ex, ())
        if any(n == ex for n in names) or any(_contains(n, t) for n in names if n not in BASE_INGREDIENTS for t in terms)                 or (menu_name and any(_contains(menu_name, t) for t in terms)):
            hits.append(ex)
    return hits

AI_INGREDIENTS = {}   # 가격표에 없어서 AI 가 단위·포장·가격을 추정해 준 재료: 이름 -> (단위, 포장수량, 포장가격, 분류)
AI_UNITS = ("g", "ml", "개", "단", "봉", "캔", "모", "마리", "팩", "장")
_BASE_ING_NAMES = set(INGREDIENTS)


def _check_categories() -> None:
    for ing, (_u, _q, _p, cat) in INGREDIENTS.items():
        if cat not in CATEGORY_ORDER:
            raise ValueError(f"ingredients.py 오류: '{ing}'의 분류 '{cat}'이(가) CATEGORY_ORDER에 없어요.")


_check_categories()


def register_ai_ingredient(name: str, unit: str, pack_qty: float, pack_price: int, cat: str) -> bool:
    """가격표에 없는 재료를 'AI 추정 가격'으로 등록한다. 가격표 재료는 덮어쓰지 않아요(False).
    값이 이상하면 ValueError"""
    name = str(name).strip()
    if not name or name in _BASE_ING_NAMES:
        return False
    pack_qty, pack_price = float(pack_qty), int(pack_price)
    if unit not in AI_UNITS or cat not in CATEGORY_ORDER or not 0 < pack_qty <= 10000 or not 100 <= pack_price <= 100000:
        raise ValueError(f"AI 재료 '{name}'의 단위·포장·가격 값이 올바르지 않아요.")
    INGREDIENTS[name] = (unit, pack_qty, pack_price, cat)
    AI_INGREDIENTS[name] = INGREDIENTS[name]
    return True
