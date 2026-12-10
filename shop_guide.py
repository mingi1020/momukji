"""모먹지? 장보기 안내: 언제 살지(구매일), 어떻게 보관할지, 주별 예산표

- 화면(app.py, ui_shop.py)이 쓰는 계산만 모아 둔 파일이에요. DB 를 읽거나 쓰지 않아요.
- 식단 딕셔너리(store.plan_to_dict 결과)만 보고 계산해요.
- 보관 기간은 kb.py 의 '예상' 값이에요. 화면에서도 '예상'으로 안내해요.
"""

from datetime import date

import kb
import menu_data

WD = "월화수목금토일"
from ingredients import MEAL_KO, meal_rank  # noqa: E402
FRESH_DAYS = 4        # 보관 기간이 이 일수 이하면 '신선 재료': 쓰는 날 가까이 사요
LATE_GAP = 3          # 주 첫날보다 이만큼 뒤에 처음 쓰는 신선 재료는 '중간 장보기'로 미뤄요

# 재료별 보관 요령 (없으면 분류별 요령을 써요)
STORAGE_BY_NAME = {
    "두부": "물에 잠기게 담아 냉장, 물은 매일 갈아 주세요",
    "순두부": "뜯지 말고 냉장, 뜯으면 그날 다 써요",
    "콩나물": "물에 담가 냉장, 2~3일 안에 써요",
    "숙주": "물에 담가 냉장, 이틀 안에 써요",
    "계란": "뾰족한 쪽을 아래로 해서 냉장",
    "대파": "썰어서 냉동해 두면 오래 써요",
    "양파": "망에 담아 서늘하고 어두운 실온",
    "감자": "빛을 막아 서늘한 실온 (양파와 따로)",
    "상추": "키친타월로 싸서 밀폐 용기에 냉장",
    "샐러드채소": "키친타월로 싸서 밀폐 용기에 냉장",
    "시금치": "젖은 키친타월로 싸서 세워서 냉장",
    "부추": "씻지 말고 키친타월로 싸서 냉장",
    "김치": "꾹 눌러 공기를 빼고 냉장",
    "쌀": "밀폐 용기에 담아 서늘한 곳",
}
STORAGE_BY_CATEGORY = {
    "정육·수산": "냉장 1~2일. 그 뒤에 쓸 양은 1회분씩 나눠 냉동",
    "계란·두부": "냉장 보관",
    "채소": "키친타월로 감싸 채소칸에 냉장",
    "곡물·면": "서늘한 실온, 뜯은 뒤에는 밀봉",
    "가공·기타": "뜯은 뒤에는 냉장",
}


def _d(text: str) -> date:
    return date.fromisoformat(text)


def day_text(d: date) -> str:
    return f"{d.month}/{d.day}({WD[d.weekday()]})"


def category_of(name: str) -> str:
    info = menu_data.INGREDIENTS.get(name)
    return info[3] if info else "가공·기타"


def shelf_days(name: str):
    """예상 보관 일수 (None 이면 오래 둬도 되는 재료)"""
    return kb.default_shelf_days(name, category_of(name))


DRY_TIP = "습기 없는 곳에 밀봉 (뜯은 뒤에도 오래 가요)"


def storage_tip(name: str) -> str:
    if name in STORAGE_BY_NAME:
        return STORAGE_BY_NAME[name]
    shelf, cat = shelf_days(name), category_of(name)
    if cat in ("정육·수산", "채소") and shelf and shelf >= 60:    # 건미역·북어채·멸치처럼 말린 재료, 냉동 새우 등
        return "냉동실에 그대로" if "냉동" in name else DRY_TIP
    return STORAGE_BY_CATEGORY.get(cat, "")


def usage(plan: dict) -> dict:
    """{(주 차, 재료): [(날짜, 끼니), ...]} 날짜 순. 재료를 언제 쓰는지 모아요"""
    out = {}
    for w in plan.get("weeks", []):
        for day in w.get("days", []):
            meal = day.get("meal") or plan.get("meal", "")
            for ing in day.get("ingredients", []):
                out.setdefault((w["index"], ing["name"]), []).append((_d(day["date"]), meal))
    for v in out.values():
        v.sort(key=lambda x: (x[0], meal_rank(x[1])))
    return out


def buy_plan(plan: dict) -> dict:
    """재료마다 언제 사면 좋은지. {(주 차, 재료): {buy_on, first, first_meal, last, shelf, fresh, late, category, tip}}
    - buy_on : 이날까지 사면 돼요. 보통은 그 주 첫 끼니 날(한 번에 장보기), 늦게 쓰는 신선 재료는 처음 쓰는 날(중간 장보기)
    - late   : 산 날부터 보관 기간이 지난 뒤에도 쓰는 재료 (남은 양 냉동 등 보관 안내가 필요해요)"""
    starts = {}
    for w in plan.get("weeks", []):
        days = [_d(d["date"]) for d in w.get("days", [])]
        if days:
            starts[w["index"]] = min(days)
    out = {}
    for (wk, name), uses in usage(plan).items():
        first, first_meal = uses[0]
        last = uses[-1][0]
        shelf = shelf_days(name)
        fresh = shelf is not None and shelf <= FRESH_DAYS
        ws = starts.get(wk, first)
        buy_on = first if fresh and (first - ws).days >= LATE_GAP else ws
        late = shelf is not None and (last - buy_on).days >= shelf
        out[(wk, name)] = {"buy_on": buy_on, "first": first, "first_meal": first_meal, "last": last,
                           "shelf": shelf, "fresh": fresh, "late": late, "category": category_of(name),
                           "tip": storage_tip(name)}
    return out


def buy_text(info: dict) -> str:
    """'언제 사요' 한 줄"""
    meal = MEAL_KO.get(info["first_meal"], "")
    t = f'{day_text(info["buy_on"])}까지 사요 · 처음 쓰는 끼니 {day_text(info["first"])} {meal}'.rstrip()
    if info["late"]:
        if info["category"] == "정육·수산":
            t += f' · {day_text(info["last"])}에 쓸 양은 사 온 날 냉동해 두세요'
        else:
            t += f' · {day_text(info["last"])}까지 써서 보관에 신경 써 주세요 (예상 보관 {info["shelf"]}일)'
    return t


def trips(plan: dict, week_index: int) -> list:
    """한 주의 장보기를 '언제 갈지'로 묶어요. [(날짜, [재료 ...])] 날짜 순"""
    groups = {}
    for (wk, name), info in buy_plan(plan).items():
        if wk == week_index:
            groups.setdefault(info["buy_on"], []).append(name)
    return sorted((d, sorted(v)) for d, v in groups.items())


def budget_rows(plan: dict) -> list:
    """주별 예산표: [{label, range, meals, budget, total, per_meal, left}] (마지막 줄은 합계)
    per_meal = 1인 1끼 장보기 비용 (장보기 합계 / (인원 x 끼니 수))"""
    people = max(1, int(plan.get("people", 1)))
    rows = []
    for w in plan.get("weeks", []):
        meals = len(w.get("days", []))
        total, budget = int(w.get("total", 0)), int(w.get("budget", 0))
        rows.append({"label": f'{w["index"]}주 차', "range": w.get("range", ""), "meals": meals, "budget": budget,
                     "total": total, "per_meal": round(total / (people * meals), -1) if meals else 0,
                     "left": budget - total})
    meals = sum(r["meals"] for r in rows)
    total = sum(r["total"] for r in rows)
    budget = int(plan.get("budget", 0)) or sum(r["budget"] for r in rows)
    rows.append({"label": "합계", "range": "", "meals": meals, "budget": budget, "total": total,
                 "per_meal": round(total / (people * meals), -1) if meals else 0, "left": budget - total})
    return rows


def storage_groups(names: list) -> list:
    """보관법을 분류별로: [(분류, [(재료, 요령, 예상 보관 일수)])]"""
    groups = {}
    for n in sorted(set(names)):
        groups.setdefault(category_of(n), []).append((n, storage_tip(n), shelf_days(n)))
    order = menu_data.CATEGORY_ORDER
    return sorted(groups.items(), key=lambda kv: order.index(kv[0]) if kv[0] in order else 99)
