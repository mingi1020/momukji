"""okfood 메뉴·재료 데이터 (v0.2)

[재료 가격표 INGREDIENTS]
  이름: (단위, 포장 수량, 포장 가격(원), 분류)
  예) "돼지고기 앞다리살": ("g", 500, 8000, ...)  -> 500g 한 팩이 8,000원
  장보기 목록은 '포장 단위'로 올림해서 계산합니다. (150g 필요해도 500g 팩을 사야 하니까요)

[메뉴 MENUS]
  recipe = {재료 이름: 1인분 수량}  (수량 단위는 위 가격표의 단위와 같습니다)
  role : one(일품 단독), main(주메뉴), soup(국/찌개), side(반찬)
  tag  : 같은 주재료가 연속으로 나오지 않게 하는 분류
  meals: 어울리는 끼니

[가격]
  아래 BASE_INGREDIENTS 의 가격은 '기본 추정치'예요.
  scripts/update_prices.py 를 실행하면 네이버 쇼핑 시세를 모아 ingredient_prices.json 에 저장하고,
  앱은 켤 때 그 파일을 읽어 INGREDIENTS 의 포장 가격을 시세로 바꿔요. (파일에 없는 재료는 추정치 그대로)
  -> 메뉴 1인분 재료비(Menu.cost), 장보기 예상가, 통계가 모두 같은 INGREDIENTS 를 써요.
기본 양념(간장·소금·설탕·식용유·참기름·깨·후추·고춧가루·고추장·된장·다진 마늘·마요네즈·케첩·식초·새우젓)은
집에 있다고 가정해서 목록과 비용에 넣지 않았습니다.
"""

import json
import os
import re
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

from ingredients import (AI_INGREDIENTS, AI_UNITS, BASE_INGREDIENTS, BOTH, CATEGORY_ORDER, DINNER,  # noqa: F401
                         INGREDIENTS, LUNCH, PRICE_STATUS, _BASE_ING_NAMES, register_ai_ingredient)

# 재료 가격표는 ingredients.py 로 옮겼어요 (같은 객체를 그대로 써요)


@dataclass
class Menu:
    name: str
    role: str
    tag: str
    recipe: dict
    meals: tuple = BOTH

    @cached_property
    def cost(self) -> int:
        """1인분 재료비 (포장 올림 없이 단가로만 계산한 값, 메뉴 고를 때 쓰는 기준)"""
        total = 0.0
        for ing, qty in self.recipe.items():
            _unit, pack_qty, pack_price, _cat = INGREDIENTS[ing]
            total += qty / pack_qty * pack_price
        return round(total)


# 밥은 주메뉴+국+반찬 구성에 자동으로 붙습니다.
RICE = Menu("밥", "rice", "rice", {"쌀": 100})

MENUS = [
    # ---- 일품 (한 그릇으로 끝) ----
    Menu("계란볶음밥", "one", "egg", {"쌀": 100, "계란": 2, "대파": 0.1, "양파": 0.25}),
    Menu("김치볶음밥", "one", "rice", {"쌀": 100, "김치": 80, "계란": 1, "대파": 0.1, "양파": 0.25}),
    Menu("참치마요덮밥", "one", "fish", {"쌀": 100, "참치캔": 0.5, "양파": 0.25, "계란": 1}),
    Menu("비빔밥", "one", "veg", {"쌀": 100, "시금치": 40, "콩나물": 50, "당근": 0.25, "애호박": 0.25, "계란": 1}),
    Menu("제육덮밥", "one", "meat", {"쌀": 100, "돼지고기 앞다리살": 150, "양파": 0.5, "대파": 0.1}),
    Menu("소고기덮밥", "one", "meat", {"쌀": 100, "소고기 불고기용": 100, "양파": 0.5, "계란": 1}, (DINNER,)),
    Menu("오므라이스", "one", "egg", {"쌀": 100, "계란": 3, "양파": 0.25, "당근": 0.25, "소시지": 50}),
    Menu("카레라이스", "one", "meat", {"쌀": 100, "닭다리살": 100, "감자": 0.5, "양파": 0.5, "당근": 0.5, "카레가루": 25}),
    Menu("짜장밥", "one", "meat", {"쌀": 100, "돼지고기 앞다리살": 80, "양파": 0.5, "애호박": 0.25, "짜장가루": 25}),
    Menu("잔치국수", "one", "noodle", {"소면": 100, "애호박": 0.25, "계란": 1, "대파": 0.1}, (LUNCH,)),
    Menu("비빔국수", "one", "noodle", {"소면": 100, "오이": 0.5, "계란": 1}, (LUNCH,)),
    Menu("우동", "one", "noodle", {"우동면": 200, "어묵": 50, "대파": 0.1}),
    Menu("닭가슴살 샐러드", "one", "meat", {"닭가슴살": 100, "샐러드채소": 80, "계란": 1, "오이": 0.5}, (LUNCH,)),
    # (v0.7 추가) 일품
    Menu("떡볶이", "one", "noodle", {"떡볶이떡": 150, "어묵": 50, "양배추": 50, "대파": 0.1}, (LUNCH,)),
    Menu("떡국", "one", "meat", {"떡국떡": 150, "소고기 국거리": 40, "계란": 1, "대파": 0.1}),
    Menu("만둣국", "one", "meat", {"냉동 만두": 150, "계란": 1, "대파": 0.1}),
    Menu("바지락칼국수", "one", "fish", {"칼국수면": 150, "바지락": 150, "애호박": 0.25, "대파": 0.1}, (LUNCH,)),
    Menu("김밥", "one", "rice", {"쌀": 100, "김밥김": 0.2, "햄(통조림)": 30, "단무지": 30, "계란": 1,
                                "시금치": 30, "당근": 0.15}, (LUNCH,)),
    Menu("콩나물국밥", "one", "veg", {"쌀": 100, "콩나물": 100, "계란": 1, "김치": 30, "대파": 0.1}),
    Menu("마파두부덮밥", "one", "tofu", {"쌀": 100, "두부": 0.5, "돼지고기 다짐육": 60, "양파": 0.25, "대파": 0.1}),
    Menu("볶음우동", "one", "noodle", {"우동면": 200, "양배추": 60, "어묵": 40, "양파": 0.25, "당근": 0.15}),
    Menu("닭죽", "one", "meat", {"쌀": 60, "닭가슴살": 80, "당근": 0.15, "양파": 0.15, "대파": 0.05}),
    Menu("새우볶음밥", "one", "fish", {"쌀": 100, "냉동 새우살": 60, "계란": 1, "양파": 0.25, "당근": 0.15,
                                    "대파": 0.05}),
    # ---- 주메뉴 ----
    Menu("제육볶음", "main", "meat", {"돼지고기 앞다리살": 150, "양파": 0.5, "대파": 0.1}),
    Menu("닭갈비", "main", "meat", {"닭다리살": 150, "양배추": 100, "양파": 0.25, "대파": 0.1}),
    Menu("불고기", "main", "meat", {"소고기 불고기용": 120, "양파": 0.5, "대파": 0.1}),
    Menu("고등어구이", "main", "fish", {"고등어": 0.5}),
    Menu("두부김치", "main", "tofu", {"두부": 0.5, "김치": 80, "돼지고기 앞다리살": 60}),
    Menu("소시지야채볶음", "main", "meat", {"소시지": 100, "양파": 0.25, "애호박": 0.25, "당근": 0.25}),
    Menu("오징어볶음", "main", "fish", {"오징어": 0.5, "양파": 0.5, "대파": 0.1, "당근": 0.25}, (DINNER,)),
    Menu("닭볶음탕", "main", "meat", {"닭다리살": 200, "감자": 1, "양파": 0.5, "당근": 0.5, "대파": 0.1}, (DINNER,)),
    Menu("삼겹살구이", "main", "meat", {"돼지고기 삼겹살": 200, "상추": 50}, (DINNER,)),
    Menu("계란찜", "main", "egg", {"계란": 3, "대파": 0.1}),
    # (v0.7 추가) 주메뉴
    Menu("김치찜", "main", "meat", {"김치": 150, "돼지고기 앞다리살": 120, "양파": 0.25, "대파": 0.1}, (DINNER,)),
    Menu("간장제육볶음", "main", "meat", {"돼지고기 앞다리살": 150, "양파": 0.5, "당근": 0.15, "대파": 0.1}),
    Menu("찜닭", "main", "meat", {"닭다리살": 180, "감자": 0.5, "당근": 0.25, "양파": 0.25, "당면": 20,
                                "대파": 0.1}, (DINNER,)),
    Menu("닭다리살 간장구이", "main", "meat", {"닭다리살": 150, "양파": 0.25, "대파": 0.05}),
    Menu("콩나물불고기", "main", "meat", {"돼지고기 앞다리살": 130, "콩나물": 100, "양파": 0.25, "대파": 0.1},
         (DINNER,)),
    Menu("돼지고기 수육", "main", "meat", {"돼지고기 삼겹살": 180, "양파": 0.25, "대파": 0.1, "김치": 60}, (DINNER,)),
    Menu("동그랑땡", "main", "meat", {"돼지고기 다짐육": 80, "두부": 0.2, "양파": 0.15, "당근": 0.1, "계란": 1,
                                  "부침가루": 20}),
    Menu("두부조림", "main", "tofu", {"두부": 0.5, "양파": 0.15, "대파": 0.1}),
    Menu("삼치구이", "main", "fish", {"삼치": 0.5}),
    Menu("고등어조림", "main", "fish", {"고등어": 0.5, "무": 0.15, "양파": 0.25, "대파": 0.1}, (DINNER,)),
    Menu("새우브로콜리볶음", "main", "fish", {"냉동 새우살": 80, "브로콜리": 0.3, "양파": 0.25}),
    Menu("잡채", "main", "veg", {"당면": 50, "돼지고기 앞다리살": 40, "시금치": 40, "느타리버섯": 40,
                               "당근": 0.15, "양파": 0.25}),
    Menu("부추전", "main", "veg", {"부추": 60, "부침가루": 60, "양파": 0.15}),
    Menu("김치전", "main", "veg", {"김치": 80, "부침가루": 60, "양파": 0.15}),
    # ---- 국/찌개 ----
    Menu("된장찌개", "soup", "tofu", {"두부": 0.25, "애호박": 0.25, "양파": 0.25, "대파": 0.1}),
    Menu("김치찌개", "soup", "meat", {"김치": 100, "돼지고기 앞다리살": 60, "두부": 0.25, "대파": 0.1, "양파": 0.25}),
    Menu("미역국", "soup", "veg", {"건미역": 10, "대파": 0.05}),
    Menu("순두부찌개", "soup", "tofu", {"순두부": 0.5, "계란": 0.5, "대파": 0.1, "양파": 0.25}),
    Menu("콩나물국", "soup", "veg", {"콩나물": 100, "대파": 0.1}),
    Menu("계란국", "soup", "egg", {"계란": 1, "대파": 0.1}),
    Menu("어묵탕", "soup", "fish", {"어묵": 100, "대파": 0.1, "양파": 0.25}, (DINNER,)),
    Menu("북엇국", "soup", "fish", {"북어채": 20, "계란": 1, "대파": 0.1}),
    # (v0.7 추가) 국/찌개
    Menu("소고기무국", "soup", "meat", {"소고기 국거리": 50, "무": 0.15, "대파": 0.1}),
    Menu("육개장", "soup", "meat", {"소고기 국거리": 60, "숙주": 60, "느타리버섯": 40, "대파": 0.25}, (DINNER,)),
    Menu("고추장찌개", "soup", "meat", {"돼지고기 앞다리살": 60, "감자": 0.3, "애호박": 0.2, "양파": 0.2,
                                    "대파": 0.05}),
    Menu("부대찌개", "soup", "meat", {"햄(통조림)": 50, "소시지": 50, "김치": 60, "두부": 0.15, "라면사리": 0.25,
                                  "대파": 0.1}, (DINNER,)),
    Menu("참치김치찌개", "soup", "fish", {"참치캔": 0.5, "김치": 100, "두부": 0.25, "대파": 0.1}),
    Menu("감자국", "soup", "veg", {"감자": 0.5, "양파": 0.15, "대파": 0.1}),
    Menu("배추된장국", "soup", "veg", {"알배추": 0.15, "대파": 0.05}),
    Menu("시금치된장국", "soup", "veg", {"시금치": 50, "대파": 0.05}),
    Menu("김치콩나물국", "soup", "veg", {"김치": 50, "콩나물": 70, "대파": 0.1}),
    Menu("오이냉국", "soup", "veg", {"오이": 0.5, "건미역": 3}, (LUNCH,)),
    # ---- 반찬 ----
    Menu("계란말이", "side", "egg", {"계란": 2, "당근": 0.1}),
    Menu("시금치나물", "side", "veg", {"시금치": 70}),
    Menu("콩나물무침", "side", "veg", {"콩나물": 100}),
    Menu("어묵볶음", "side", "fish", {"어묵": 80, "양파": 0.25, "당근": 0.1}),
    Menu("감자채볶음", "side", "veg", {"감자": 0.5, "당근": 0.1}),
    Menu("멸치볶음", "side", "fish", {"멸치(볶음용)": 20}),
    Menu("애호박볶음", "side", "veg", {"애호박": 0.5}),
    Menu("김치", "side", "veg", {"김치": 50}),
    Menu("두부부침", "side", "tofu", {"두부": 0.5}),
    Menu("오이무침", "side", "veg", {"오이": 0.5}),
    Menu("진미채볶음", "side", "fish", {"진미채": 25}),
    Menu("연근조림", "side", "veg", {"연근": 100}),
    # (v0.7 추가) 반찬
    Menu("메추리알장조림", "side", "egg", {"메추리알": 5}),
    Menu("애호박전", "side", "egg", {"애호박": 0.4, "계란": 0.5, "부침가루": 15}),
    Menu("감자조림", "side", "veg", {"감자": 0.5}),
    Menu("무생채", "side", "veg", {"무": 0.1}),
    Menu("숙주나물", "side", "veg", {"숙주": 80}),
    Menu("버섯볶음", "side", "veg", {"느타리버섯": 70, "양파": 0.15}),
    Menu("가지볶음", "side", "veg", {"가지": 0.5}),
    Menu("브로콜리무침", "side", "veg", {"브로콜리": 0.3}),
    Menu("양배추쌈", "side", "veg", {"양배추": 100}),
    Menu("상추겉절이", "side", "veg", {"상추": 40, "양파": 0.1}),
    Menu("부추무침", "side", "veg", {"부추": 40, "양파": 0.1}),
    Menu("김구이", "side", "veg", {"조미김": 1}),
]

# 고추장·고춧가루·김치가 들어가 아이가 먹기 매운 메뉴 ('아이와 함께 먹어요' 옵션을 켜면 빠져요)
# (집마다 맵기가 달라서 추정이에요. 보통 고춧가루를 넣지 않는 콩나물무침·찜닭은 넣지 않았어요)
SPICY = {
    "김치볶음밥", "비빔밥", "제육덮밥", "비빔국수", "떡볶이", "마파두부덮밥",
    "제육볶음", "닭갈비", "두부김치", "오징어볶음", "닭볶음탕", "김치찜", "김치전", "고등어조림",
    "김치찌개", "순두부찌개", "육개장", "고추장찌개", "부대찌개", "참치김치찌개", "김치콩나물국",
    "김치", "오이무침", "진미채볶음", "무생채", "상추겉절이", "부추무침",
}


# ---- 공공 레시피에서 가져온 메뉴 ----
# scripts/import_recipes.py 가 만든 imported_menus.json 이 있으면 위 MENUS 뒤에 덧붙여요.
# - 위 메뉴와 이름이 같거나, 가격표에 없는 재료가 있거나, 값이 이상한 메뉴는 조용히 건너뛰어요 (기존 메뉴는 바뀌지 않아요)
# - 파일을 지우면 다음 실행부터 가져온 메뉴가 추천에서 빠져요
IMPORTED_INFO = {}       # 메뉴 이름 -> {minutes, difficulty, summary, steps, tip, source}
IMPORTED_NAMES = set()
_ROLES = {"one", "main", "soup", "side"}
_TAGS = {"meat", "fish", "tofu", "egg", "veg", "noodle", "rice"}


def imported_path() -> Path:
    return Path(os.environ.get("MOGMUKJI_IMPORTED") or Path(__file__).resolve().parent / "imported_menus.json")


def _load_imported() -> None:
    path = imported_path()
    if not path.exists():
        return
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        rows = list(data.get("menus", []))
    except (OSError, ValueError, AttributeError, TypeError) as e:
        print(f"[모먹지] {path.name} 을(를) 읽지 못해서 가져온 메뉴 없이 시작해요: {e}")
        return
    taken = {re.sub(r"\s+", "", m.name) for m in MENUS}
    source = data.get("source", "공공 레시피")
    for d in rows:
        try:
            name = str(d["name"]).strip()
            recipe = {str(k): float(v) for k, v in dict(d["recipe"]).items()}
            ok = (name and re.sub(r"\s+", "", name) not in taken and d.get("role") in _ROLES and d.get("tag") in _TAGS
                  and recipe and all(k in INGREDIENTS and 0 < v < 10000 for k, v in recipe.items()))
            if not ok:
                continue
            steps = [str(t)[:255] for t in d.get("steps", []) if str(t).strip()] or ["레시피 순서를 확인해 주세요."]
            info = {"minutes": int(d.get("minutes", 20)), "difficulty": int(d.get("difficulty", 2)),
                    "summary": str(d.get("summary", "")), "steps": steps, "tip": str(d.get("tip", "")), "source": source}
        except (KeyError, TypeError, ValueError):
            continue
        MENUS.append(Menu(name, d["role"], d["tag"], recipe, BOTH))
        taken.add(re.sub(r"\s+", "", name))
        IMPORTED_NAMES.add(name)
        IMPORTED_INFO[name] = info
        if d.get("spicy"):
            SPICY.add(name)


_load_imported()


def _check_data() -> None:
    """레시피에 가격표에 없는 재료가 있거나, 같은 이름의 메뉴가 두 번 있으면 바로 알려줍니다."""
    names = [m.name for m in MENUS]
    dup = sorted({n for n in names if names.count(n) > 1})
    if dup:
        raise ValueError(f"menu_data.py 오류: 같은 이름의 메뉴가 두 번 있어요 -> {', '.join(dup)}")
    unknown = sorted(SPICY - set(names))
    if unknown:
        raise ValueError(f"menu_data.py 오류: SPICY 에 없는 메뉴 이름이 있어요 -> {', '.join(unknown)}")
    for m in MENUS + [RICE]:
        for ing in m.recipe:
            if ing not in INGREDIENTS:
                raise ValueError(
                    f"menu_data.py 오류: '{m.name}' 레시피의 재료 '{ing}'이(가) "
                    f"INGREDIENTS(가격표)에 없어요. 가격표에 추가하거나 이름을 맞춰 주세요."
                )
    for ing, (_u, _q, _p, cat) in INGREDIENTS.items():
        if cat not in CATEGORY_ORDER:
            raise ValueError(f"menu_data.py 오류: '{ing}'의 분류 '{cat}'이(가) CATEGORY_ORDER에 없어요.")


_check_data()


# ---- AI 가 만든 메뉴 (ai_plan.py) ----
# MENUS(규칙 엔진 후보)에는 넣지 않고 따로 보관해요. 상세 화면·재료 계산이 이름으로 찾을 수 있게만 해요.
AI_MENUS = {}      # 메뉴 이름 -> Menu
AI_INFO = {}       # 메뉴 이름 -> {minutes, difficulty, summary, steps, tip, source}
_CATALOG_NAMES = {m.name for m in MENUS}


def register_ai_menu(d: dict):
    """AI 메뉴 딕셔너리를 Menu 로 바꿔 등록한다. 카탈로그 메뉴와 이름이 같으면 카탈로그 것을 그대로 돌려줘요.
    d = {name, role, tag, recipe{재료: 1인분 양}, info{minutes, difficulty, summary, steps, tip}, spicy}
    값이 이상하면 ValueError"""
    name = str(d["name"]).strip()      # v1: 기존 메뉴와 이름이 같아도 AI 가 만든 레시피로 등록해요
    recipe = {str(k): float(v) for k, v in dict(d["recipe"]).items()}
    for ing, (unit, pack_qty, pack_price, cat) in dict((d.get("info") or {}).get("new_ings") or {}).items():
        register_ai_ingredient(ing, unit, pack_qty, pack_price, cat)     # 이 메뉴가 쓰는 AI 추정 가격 재료 먼저
    if not name or d.get("role") not in _ROLES or d.get("tag") not in _TAGS or not recipe:
        raise ValueError(f"AI 메뉴 '{name}'의 값이 올바르지 않아요.")
    if any(k not in INGREDIENTS or not 0 < v < 10000 for k, v in recipe.items()):
        raise ValueError(f"AI 메뉴 '{name}'에 가격표에 없는 재료나 이상한 양이 있어요.")
    menu = Menu(name, d["role"], d["tag"], recipe, BOTH)
    info = dict(d.get("info") or {})
    AI_MENUS[name] = menu
    AI_INFO[name] = {"minutes": int(info.get("minutes", 20)), "difficulty": int(info.get("difficulty", 2)),
                     "summary": str(info.get("summary", "")),
                     "steps": [str(s)[:255] for s in info.get("steps", []) if str(s).strip()] or ["조리 순서를 확인해 주세요."],
                     "tip": str(info.get("tip", "")), "source": "AI 추천 메뉴",
                     "main": str(info.get("main", "기타")), "cuisine": str(info.get("cuisine", "")),
                     "method": str(info.get("method", "기타")),      # 주재료·음식 종류·조리법 (다양성 검사용)
                     "storage": str(info.get("storage", "")),
                     "substitutes": [str(x) for x in info.get("substitutes") or []]}
    return menu
