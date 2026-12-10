"""공공 레시피(식품안전나라 '조리식품의 레시피 DB', COOKRCP01) -> 모먹지? 메뉴로 바꾸기

인터넷에서 받는 일은 scripts/import_recipes.py 가 하고, 이 파일은 '받은 줄 하나를 메뉴 하나로 바꾸는 규칙'만 있어요.
(인터넷 없이 테스트할 수 있게 둘을 나눴어요)

바꾸는 규칙
  - 요리 종류(RCP_PAT2): 국&찌개 -> 국(soup), 일품·밥 -> 일품(one), 반찬 -> 고기·생선이면 주메뉴(main) 아니면 반찬(side)
                         후식·기타는 식단에 안 맞아서 빼요.
  - 재료(RCP_PARTS_DTLS): 쉼표·줄바꿈으로 나눠 가격표(menu_data.INGREDIENTS)의 재료 이름을 찾아요.
      · 이름 찾기는 영수증 읽기와 같은 규칙(svc_receipt.match_line) + 레시피에 자주 나오는 말(RECIPE_ALIASES)
      · 기본 양념(간장·소금·설탕 ...)은 집에 있다고 보고 빼요 (기존 메뉴와 같은 기준)
      · 가격표에 없는 재료가 15g 넘게 들어가면 그 메뉴는 빼요 -> 식비를 계산할 수 없으니까요
        (15g 이하는 고명으로 보고 무시해요)
  - 양: 레시피 글의 g·개·모 ... 를 가격표 단위로 바꿔요. 못 읽거나 단위가 안 맞으면 기존 메뉴에서 그 재료를
        보통 쓰는 양(1인분)을 써요. 너무 크거나 작은 값은 보통 양의 0.3배~3배로 맞춰요 (1인분 기준이 아닌 레시피 대비).
  - 매운 메뉴: 재료에 고추장·고춧가루·청양고추·김치가 있으면 '아이와 함께' 옵션에서 빠져요.
"""

import re
import statistics

import menu_data
import svc_receipt

SOURCE_LABEL = "식품안전나라 조리식품의 레시피 DB"

ROLE_BY_TYPE = {"국&찌개": "soup", "일품": "one", "밥": "one", "반찬": "side"}

# 집에 있다고 보는 양념·물 (재료 목록과 비용에서 빼요)
SEASONINGS = (
    "간장", "소금", "설탕", "식용유", "올리브유", "포도씨유", "카놀라유", "참기름", "들기름", "깨", "후추", "후춧가루",
    "고춧가루", "고추장", "된장", "마늘", "마요네즈", "케첩", "케찹", "식초", "새우젓", "멸치액젓", "액젓", "물", "육수",
    "다시마", "올리고당", "물엿", "꿀", "맛술", "미림", "청주", "생강", "굴소스", "매실", "전분", "녹말", "맛소금",
    "조청", "레몬즙", "머스터드", "겨자", "와사비", "쌈장", "소스", "드레싱", "파슬리", "허브", "월계수",
)

# 레시피에서 자주 쓰는 말 -> 가격표 재료 이름 (영수증 규칙으로 못 찾는 것만, 위에서부터 먼저 맞춰요)
RECIPE_ALIASES = [
    ("다진 돼지고기", "돼지고기 다짐육"), ("다진돼지고기", "돼지고기 다짐육"), ("돼지고기 다짐육", "돼지고기 다짐육"),
    ("삼겹살", "돼지고기 삼겹살"), ("돼지고기", "돼지고기 앞다리살"), ("돼지 앞다리", "돼지고기 앞다리살"),
    ("닭가슴살", "닭가슴살"), ("닭다리", "닭다리살"), ("닭고기", "닭다리살"),
    ("쇠고기", "소고기 불고기용"), ("소고기", "소고기 불고기용"),
    ("달걀", "계란"), ("밥", "쌀"),
]
# 밥 = 지은 밥. 쌀 1g 이 밥 약 2.1g 이 돼요 (밥 210g ≈ 쌀 100g)
COOKED_RICE_RATIO = 2.1

GARNISH_GRAMS = 15          # 가격표에 없는 재료라도 이 무게 이하면 고명으로 보고 무시
CLAMP = (0.3, 3.0)          # 레시피 양을 '보통 양'의 몇 배까지 받아들일지

_NUM = r"(\d+(?:\.\d+)?(?:\s*/\s*\d+)?)"
SPICY_WORDS = ("고추장", "고춧가루", "청양고추", "김치", "고추기름", "페퍼론치노")

_MEAT = {"돼지고기 앞다리살", "돼지고기 삼겹살", "닭다리살", "닭가슴살", "소고기 불고기용", "돼지고기 다짐육",
         "소고기 국거리", "소시지", "햄(통조림)"}
_NOODLE = {"소면", "우동면", "칼국수면", "라면사리", "당면"}


def _num(text: str) -> float:
    text = text.replace(" ", "")
    if "/" in text:
        a, b = text.split("/", 1)
        return float(a) / float(b) if float(b) else 0.0
    return float(text)


def grams_in(token: str):
    """'연두부 75g(3/4모)' -> 75.0 / 'kg' 도 읽어요. 없으면 None"""
    m = re.search(_NUM + r"\s*(kg|g)(?![a-zA-Z])", token, re.IGNORECASE)
    if not m:
        return None
    g = _num(m.group(1)) * (1000 if m.group(2).lower() == "kg" else 1)
    return g if g > 0 else None


def count_in(token: str, unit: str):
    """'양파 1/2개' + '개' -> 0.5. 없으면 None"""
    m = re.search(_NUM + r"\s*" + re.escape(unit), token)
    if not m:
        return None
    n = _num(m.group(1))
    return n if n > 0 else None


def split_parts(text: str) -> list:
    """재료 글 -> 재료 조각들. 머리말('●주재료 :', '[2인분]')은 지워요."""
    text = (text or "").replace("●", "\n")
    out = []
    for line in re.split(r"[\n,]", text):
        line = re.sub(r"\[[^\]]*\]", " ", line)
        if ":" in line:
            line = line.split(":", 1)[1]
        line = re.sub(r"\s+", " ", line).strip(" -•·")
        if line:
            out.append(line)
    return out


def _name_part(token: str) -> str:
    """'칵테일새우 20g(5마리)' -> '칵테일새우' (숫자 앞까지, 괄호 지움)"""
    head = re.split(r"\d", token, maxsplit=1)[0]
    head = re.sub(r"\([^)]*\)?", " ", head)
    return re.sub(r"\s+", " ", head).strip()


def is_seasoning(name: str) -> bool:
    n = name.replace(" ", "")
    return any(s in n for s in SEASONINGS)


def find_ingredient(name: str):
    """재료 이름 -> 가격표 이름 또는 None"""
    if not name:
        return None
    for word, ing in RECIPE_ALIASES:
        if word in name and ing in menu_data.INGREDIENTS:
            return ing
    found = svc_receipt.match_line(name)
    return found[0] if found else None


def typical_qty() -> dict:
    """기존 메뉴(가져온 메뉴 제외)에서 재료별 1인분 보통 양 (중앙값)"""
    seen = {}
    for m in menu_data.MENUS:
        if m.name in menu_data.IMPORTED_NAMES:
            continue
        for ing, qty in m.recipe.items():
            seen.setdefault(ing, []).append(float(qty))
    return {k: statistics.median(v) for k, v in seen.items()}


def _qty_for(ing: str, token: str, typical: dict):
    """조각 하나의 양 -> (가격표 단위 양, 추정 여부)"""
    unit, pack_qty, _price, _cat = menu_data.INGREDIENTS[ing]
    normal = typical.get(ing) or pack_qty * 0.25
    if ing == "쌀" and "쌀" not in _name_part(token):
        g = grams_in(token)
        got = g / COOKED_RICE_RATIO if g else None
    elif unit == "g":
        got = grams_in(token)
    else:
        got = count_in(token, unit)
        if got is None:
            g = grams_in(token)
            per = (svc_receipt._load_rules().SEARCH.get(ing) or {}).get("g_per_unit")
            if g and per:
                got = g / per
    if got is None:
        return round(normal, 2), True
    low, high = normal * CLAMP[0], normal * CLAMP[1]
    clamped = min(max(got, low), high)
    return round(clamped, 2), clamped != got


def clean_step(text) -> str:
    """'1. 새우를 데쳐 건진다.a' -> '새우를 데쳐 건진다.'"""
    t = re.sub(r"\s+", " ", (text or "")).strip()
    t = re.sub(r"^\d+\s*[.)]\s*", "", t)
    t = re.sub(r"(?<=[.!?다요])[a-z]$", "", t)
    return t.strip()


def norm_name(name: str) -> str:
    return re.sub(r"\s+", "", name or "")


def _tag(main_ing: str, role: str, recipe: dict) -> str:
    cat = menu_data.INGREDIENTS[main_ing][3]
    if role == "one" and set(recipe) & _NOODLE:
        return "noodle"
    if main_ing in _MEAT:
        return "meat"
    if cat == "정육·수산" or main_ing == "참치캔":
        return "fish"
    if main_ing in ("두부", "순두부"):
        return "tofu"
    if main_ing in ("계란", "메추리알"):
        return "egg"
    if role == "one" and main_ing == "쌀":
        return "rice"
    return "veg"


def convert(row: dict, typical: dict, taken: set) -> tuple:
    """API 한 줄 -> (메뉴 dict 또는 None, 빠진 이유 또는 None, 가격표에 없던 재료 이름들)
    taken: 이미 있는 메뉴 이름(띄어쓰기 지운 것). 받아들이면 여기에 더해요."""
    name = re.sub(r"\s+", " ", (row.get("RCP_NM") or "")).strip()
    if not name:
        return None, "이름 없음", []
    if norm_name(name) in taken:
        return None, "이미 있는 메뉴", []
    kind = (row.get("RCP_PAT2") or "").strip()
    role = ROLE_BY_TYPE.get(kind)
    if not role:
        return None, f"식단에 안 맞는 종류({kind or '없음'})", []

    parts_text = row.get("RCP_PARTS_DTLS") or ""
    recipe, guessed, missing = {}, [], []
    for token in split_parts(parts_text):
        nm = _name_part(token)
        if not nm or norm_name(nm) == norm_name(name):
            continue                       # 첫 줄에 메뉴 이름이 다시 나오는 경우
        ing = find_ingredient(nm)
        if ing is None:
            if is_seasoning(nm):
                continue
            g = grams_in(token)
            if g is not None and g <= GARNISH_GRAMS:
                continue
            if not re.search(r"\d", token):
                continue                   # 숫자 없는 조각은 머리말('고명', '양념장')로 봐요
            missing.append(nm)
            continue
        qty, est = _qty_for(ing, token, typical)
        recipe[ing] = round(recipe.get(ing, 0) + qty, 2)
        if est:
            guessed.append(ing)
    if missing:
        return None, "가격표에 없는 재료", missing
    if not recipe or set(recipe) <= {"쌀"}:
        return None, "재료를 못 읽음", []

    steps = [s for s in (clean_step(row.get(f"MANUAL{i:02d}")) for i in range(1, 21)) if s]
    if len(steps) < 2:
        return None, "조리 순서 없음", []

    cost = {i: q / menu_data.INGREDIENTS[i][1] * menu_data.INGREDIENTS[i][2] for i, q in recipe.items()}
    main_ing = max((i for i in cost if i != "쌀"), key=cost.get)
    tag = _tag(main_ing, role, recipe)
    if role == "side" and tag in ("meat", "fish"):
        role = "main"

    kcal = (row.get("INFO_ENG") or "").strip()
    summary = "식품안전나라 공공 레시피예요"
    if re.fullmatch(r"\d+(\.\d+)?", kcal):
        summary += f" · 1인분 약 {round(float(kcal))}kcal"
    taken.add(norm_name(name))
    return {
        "name": name, "role": role, "tag": tag, "recipe": recipe,
        "spicy": any(w in parts_text for w in SPICY_WORDS),
        "minutes": int(min(40, max(10, 5 * len(steps) + 5))) // 5 * 5,
        "difficulty": 1 if len(steps) <= 4 else 2 if len(steps) <= 6 else 3,
        "summary": summary, "steps": steps[:10], "tip": clean_step(row.get("RCP_NA_TIP")),
        "guessed": sorted(set(guessed)), "source_id": str(row.get("RCP_SEQ") or ""),
        "image": row.get("ATT_FILE_NO_MAIN") or "",
    }, None, []


def convert_all(rows: list, existing_names) -> dict:
    """여러 줄 -> {menus: [...], skipped: {이유: 개수}, missing: {재료: 메뉴 수}}"""
    typical = typical_qty()
    taken = {norm_name(n) for n in existing_names}
    menus, skipped, missing = [], {}, {}
    for row in rows:
        menu, why, miss = convert(row, typical, taken)
        if menu:
            menus.append(menu)
            continue
        skipped[why] = skipped.get(why, 0) + 1
        for m in set(miss):
            missing[m] = missing.get(m, 0) + 1
    return {"menus": menus, "skipped": skipped, "missing": dict(sorted(missing.items(), key=lambda kv: -kv[1]))}
