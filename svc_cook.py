"""모먹지? 냉장고 털기: 냉장고에 있는 재료로 만들 수 있는 메뉴 추천

점수 = 재료 활용률 + (유통기한 임박 재료를 쓰면 가산) + (취향 점수 일부) - (부족한 재료 수 x 작은 감점)
- 활용률: 메뉴에 필요한 재료(쌀 제외) 중 냉장고에 있는 비율. 수량까지 반영해서 1.0 = 필요한 양을 다 갖고 있음.
- 쌀은 집에 항상 있다고 가정해요(화면에도 안내). 기본 양념도 마찬가지예요.
- 유통기한이 지난 재료는 쓸 수 있는 재료로 세지 않아요.
- 부족한 재료는 비슷한 재료(kb.SUBSTITUTES)로 대신할 수 있는지, 대신할 재료를 가지고 있는지도 알려줘요.
"""

import datetime as dt

import kb
import menu_data
import prefs
import recipes
import repo
import svc_fridge as fridge
import svc_meal
import units
from ingredients import excluded_hits
from svc_fridge import use

W_EXPIRING = 0.5
W_PREF = 0.5
P_MISSING = 0.04


def _stock(today, c) -> dict:
    """{재료: {unit: 총 수량}} 와 {재료: 가장 빠른 유통기한 일수}"""
    have, soonest = {}, {}
    for r in fridge.list_items("active", today, c):
        if r["status"] == "expired" or r["qty"] <= units.EPS:
            continue
        have.setdefault(r["item_name"], {})
        have[r["item_name"]][r["unit"]] = units.q(have[r["item_name"]].get(r["unit"], 0) + r["qty"])
        if r["days_left"] is not None:
            soonest[r["item_name"]] = min(soonest.get(r["item_name"], 10 ** 6), r["days_left"])
    return have, soonest


def _have_in(have: dict, name: str, unit: str) -> float:
    total = 0.0
    for u, qty in have.get(name, {}).items():
        v = units.convert(qty, u, unit)
        if v is not None:
            total += v
    return units.q(total)


def recommend(people: int = 2, meal: str = None, top: int = 10, today=None, excluded=(), only_expiring: bool = False,
              mild: bool = False, c=None) -> list:
    """냉장고 재료로 만들기 좋은 메뉴 순위. 각 항목:
    {name, role, minutes, difficulty, usage, uses:[...], missing:[...], extra_cost, expiring_used:[이름], score, reasons:[...]}
    mild=True 면 매운 메뉴(menu_data.SPICY)는 빼요 (아이와 함께 먹어요)"""
    today_d = units.parse_date(today) or dt.date.today()
    soon = fridge.soon_days()
    with use(c) as cc:
        have, soonest = _stock(today_d, cc)
        prof = prefs.profile(today_d, cc)
        banned = {n for n, v in prof["prefs"].items() if v == -1}
    excluded = set(excluded)
    out = []
    for m in menu_data.MENUS:
        if meal and meal not in m.meals:
            continue
        if m.name in banned or (excluded & set(m.recipe)):
            continue
        if mild and m.name in menu_data.SPICY:
            continue
        uses, missing, cover_sum, n_ing = [], [], 0.0, 0
        extra = 0.0
        for ing, per in m.recipe.items():
            if ing in kb.STAPLES:
                continue
            unit, pack_qty, pack_price, _cat = menu_data.INGREDIENTS[ing]
            need = units.q(per * people)
            got = _have_in(have, ing, unit)
            n_ing += 1
            cover = min(1.0, got / need) if need > 0 else 1.0
            cover_sum += cover
            dl = soonest.get(ing)
            if got > units.EPS:
                uses.append({"name": ing, "need": need, "have": got, "unit": unit, "days_left": dl,
                             "expiring": dl is not None and dl <= soon})
            if got + units.EPS < need:
                short = units.q(need - got)
                subs = []
                for alt in kb.SUBSTITUTES.get(ing, []):
                    a_unit = menu_data.INGREDIENTS[alt][0]
                    a_have = _have_in(have, alt, a_unit)
                    if a_unit == unit and a_have + units.EPS >= short:
                        subs.append({"name": alt, "have": a_have, "unit": a_unit})
                cost = 0.0 if subs else short / pack_qty * pack_price
                extra += cost
                missing.append({"name": ing, "need": need, "have": got, "short": short, "unit": unit,
                                "extra_cost": int(round(cost)), "subs": subs})
        if n_ing == 0 or not uses:
            continue                                   # 냉장고 재료를 하나도 안 쓰는 메뉴는 '털기' 추천에서 빼요
        exp_used = [u["name"] for u in uses if u["expiring"]]
        if only_expiring and not exp_used:
            continue
        usage = cover_sum / n_ing
        bias = sum(v for _t, v in prefs.score_parts(m.name, prof))
        score = usage + W_EXPIRING * min(1.0, len(exp_used) / 2) + W_PREF * bias - P_MISSING * len(missing)
        info = recipes.menu_info(m.name)
        reasons = [f"냉장고 재료 활용률 {round(usage * 100)}%"]
        if exp_used:
            reasons.append("유통기한 임박 재료 사용: " + ", ".join(exp_used))
        if not missing:
            reasons.append("추가로 살 재료가 없어요")
        reasons += [t for t, v in prefs.score_parts(m.name, prof) if v > 0 and "임박" not in t]
        out.append({"name": m.name, "role": m.role, "minutes": info["minutes"], "difficulty": info["difficulty"],
                    "usage": round(usage, 3), "uses": uses, "missing": missing, "extra_cost": int(round(extra)),
                    "expiring_used": exp_used, "score": round(score, 3), "reasons": reasons})
    out.sort(key=lambda r: (-r["score"], r["extra_cost"], r["name"]))
    return out[:top]


# ------------------------------------------------------------------ AI 추천 메뉴 계산 (v1: 후보는 AI, 계산은 여기서)
def price_source(name: str) -> str:
    """재료 가격 출처: 'collected'(실제 수집 시세) / 'ai'(AI 추정 가격) / 'estimate'(앱 기본 추정치)"""
    if name in menu_data.AI_INGREDIENTS:
        return "ai"
    st = menu_data.PRICE_STATUS.get(name) or {}
    return "collected" if st.get("source") not in (None, "estimate") else "estimate"


PRICE_LABEL = {"collected": "실제 수집 가격", "estimate": "추정 가격", "ai": "AI 추정 가격"}


def evaluate(recipe: dict, people: int = 2, today=None, excluded=(), c=None, stock=None) -> dict:
    """메뉴 하나(1인분 재료 {이름: 양})를 냉장고 재고로 계산한다. (AI 가 만든 메뉴도 이 계산을 거쳐요)
    반환 {usage, uses:[{name, need, have, unit, days_left, expiring}],
          missing:[{name, need, have, short, unit, packs, buy_qty, pack_qty, cost, price_source, subs}],
          buy_cost, can_make_now, expiring_used, excluded_used, price_sources}
    - 기한 지난 재료는 보유로 세지 않아요 (_stock). 쌀은 집에 있다고 봐요.
    - 부족하면 포장 단위로 올림해서 살 양·비용을 계산해요 (예: 대파 0.2단 부족 -> 1단 구매)"""
    import math
    today_d = units.parse_date(today) or dt.date.today()
    soon = fridge.soon_days()
    if stock is None:
        with use(c) as cc:
            stock = _stock(today_d, cc)
    have, soonest = stock
    uses, missing, cover_sum, n_ing, buy = [], [], 0.0, 0, 0
    srcs = {}
    for ing, per in recipe.items():
        if ing in kb.STAPLES or ing not in menu_data.INGREDIENTS:
            continue
        unit, pack_qty, pack_price, _cat = menu_data.INGREDIENTS[ing]
        need = units.q(per * people)
        got = _have_in(have, ing, unit)
        n_ing += 1
        cover_sum += min(1.0, got / need) if need > 0 else 1.0
        dl = soonest.get(ing)
        if got > units.EPS:
            uses.append({"name": ing, "need": need, "have": got, "unit": unit, "days_left": dl,
                         "expiring": dl is not None and dl <= soon})
        if got + units.EPS < need:
            short = units.q(need - got)
            subs = []
            for alt in kb.SUBSTITUTES.get(ing, []):
                if alt not in menu_data.INGREDIENTS:
                    continue
                a_unit = menu_data.INGREDIENTS[alt][0]
                a_have = _have_in(have, alt, a_unit)
                if a_unit == unit and a_have + units.EPS >= short:
                    subs.append({"name": alt, "have": a_have, "unit": a_unit})
            packs = 0 if subs else max(1, math.ceil(round(short / pack_qty, 6)))
            cost = packs * pack_price
            src = price_source(ing)
            srcs[ing] = src
            buy += cost
            missing.append({"name": ing, "need": need, "have": got, "short": short, "unit": unit, "packs": packs,
                            "pack_qty": pack_qty, "buy_qty": units.q(packs * pack_qty), "cost": int(cost),
                            "price_source": src, "subs": subs})
    return {"usage": round(cover_sum / n_ing, 3) if n_ing else 0.0, "uses": uses, "missing": missing,
            "buy_cost": int(buy), "can_make_now": all(m["subs"] for m in missing),
            "expiring_used": [u["name"] for u in uses if u["expiring"]],
            "excluded_used": excluded_hits(recipe, excluded), "price_sources": srcs}


def stock_snapshot(today=None, c=None) -> tuple:
    """evaluate 에 넘길 냉장고 재고 (한 번만 읽어서 여러 메뉴에 써요)"""
    today_d = units.parse_date(today) or dt.date.today()
    with use(c) as cc:
        return _stock(today_d, cc)


# ------------------------------------------------------------------ 기존 식단에 추가
def upcoming_slots(days: int = 14, today=None, c=None) -> list:
    """메뉴를 추가할 수 있는 끼니 목록: 오늘부터 days 일 안의 아직 조리 전인 식단 [{entry_id, date, meal_label, menus}]"""
    from store import entries_by_date
    today_d = units.parse_date(today) or dt.date.today()
    found = entries_by_date(today_d.isoformat(), (today_d + dt.timedelta(days=days)).isoformat())
    logs = svc_meal.logs_for([e["entry_id"] for es in found.values() for e in es], c)
    out = []
    for day, es in sorted(found.items()):
        for e in es:
            lg = logs.get(e["entry_id"])
            if lg and (lg["stock_deducted"] or lg["kind"] != "home"):
                continue
            out.append({"entry_id": e["entry_id"], "date": day, "meal_label": e.get("meal_label", ""),
                        "meal": e["meal"], "menus": [m["name"] for m in e.get("menus", [])], "people": e["people"]})
    return out


def add_to_plan(menu_name: str, entry_id: int = None, day_iso: str = None, meal: str = "dinner", people: int = 2, c=None):
    """추천한 메뉴를 식단에 넣는다. entry_id 가 있으면 그 끼니에 추가, 없으면 day_iso/meal 에 새 끼니를 만든다."""
    if entry_id:
        return svc_meal.add_to_entry(entry_id, [menu_name], c)
    return svc_meal.create_entry(day_iso, meal, people, [menu_name], c=c)
