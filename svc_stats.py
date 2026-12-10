"""모먹지? 지출 분석 (모든 숫자는 실제로 저장된 기록에서만 계산해요. 기록이 없으면 '데이터 없음'이에요)

두 가지 기준을 구분해요.
  구매 기준(현금) : 장보기에서 '구매 완료'로 기록한 실제 가격 + 외식·배달로 기록한 금액. 일/주/월 지출, 예산 대비, 재료별 비중에 써요.
  식사 기준(원가) : 한 끼를 먹는 데 든 비용. 집밥은 조리할 때 줄어든 재료의 원가(실제 구매가가 있으면 그 가격), 외식·배달은 입력한 금액.
                    끼니당 평균·1인당 비용에 써요. 금액을 모르는 끼니는 계산에서 빼고 '금액 미입력 n건'으로 따로 알려줘요.
절약 금액(두 가지)
  예산 대비 = (식단 예산 중 그 달 끼니 몫) - (그 달 구매 기준 지출)
  외식 대비 = (집밥으로 먹은 끼니 수 x 인원 x 외식 1끼 평균가 가정) - (그 끼니들의 원가)   <- 평균가는 mogmukji.ini 의 eatout_per_meal (가정값)
"""

import calendar
import datetime as dt
import threading

import config
import menu_data
import repo
import svc_meal
import units
from svc_fridge import use


def month_range(year: int, month: int) -> tuple:
    last = calendar.monthrange(year, month)[1]
    return f"{year:04d}-{month:02d}-01", f"{year:04d}-{month:02d}-{last:02d}"


def _prev_month(year: int, month: int) -> tuple:
    return (year - 1, 12) if month == 1 else (year, month - 1)


_memo = threading.local()      # month_overview 가 도는 동안만 같은 기간을 한 번만 읽도록 기억해 둬요 (스레드마다 따로)


def collect(first: str, last: str, c=None) -> dict:
    """기간 안의 구매 기록과 끼니 기록을 모은다 (다른 모든 계산의 바탕)"""
    cache = getattr(_memo, "cache", None)
    if cache is not None and (first, last) in cache:
        return cache[(first, last)]
    data = _collect(first, last, c)
    if cache is not None:
        cache[(first, last)] = data
    return data


def _collect(first: str, last: str, c=None) -> dict:
    with use(c) as cc:
        purchases = repo.list_purchases(cc, first, last)
        entries = [e for es in repo.entries_between(cc, first, last).values() for e in es]
        logs = {l["entry_id"]: l for l in repo.list_meal_logs(cc, [e["entry_id"] for e in entries])}
        plans = {}
        for e in entries:
            pid = e.get("plan_id")
            if pid and pid not in plans:
                plans[pid] = repo.get_plan(cc, pid)
    meals = []
    for e in entries:
        lg = logs.get(e["entry_id"])
        if lg is None:
            continue
        kind = lg["kind"]
        counted = (kind in ("eatout", "delivery")) or (kind == "home" and (lg["cooked"] or lg["eaten"]))
        if not counted:
            continue
        meals.append({"date": e["date"], "entry_id": e["entry_id"], "people": e["people"], "kind": kind,
                      "cost": lg["actual_cost"], "planned_cost": int(e.get("cost", 0)), "plan_id": e.get("plan_id")})
    return {"purchases": purchases, "meals": meals, "entries": entries, "plans": plans, "logs": logs}


def _dining(m) -> bool:
    return m["kind"] in ("eatout", "delivery")


def _bucket_day(day: str, mode: str) -> str:
    d = units.parse_date(day)
    if mode == "day":
        return day
    if mode == "week":
        return (d - dt.timedelta(days=d.weekday())).isoformat()      # 그 주 월요일
    return day[:7]


def series(first: str, last: str, mode: str = "day", c=None) -> list:
    """기간별 지출 [{key, grocery, dining, total}] (구매 기준). mode: day / week / month. 기록이 없으면 빈 목록"""
    data = collect(first, last, c)
    buckets = {}
    for p in data["purchases"]:
        b = buckets.setdefault(_bucket_day(p["bought_on"], mode), {"grocery": 0, "dining": 0})
        b["grocery"] += int(p["price"])
    for m in data["meals"]:
        if _dining(m) and m["cost"]:
            b = buckets.setdefault(_bucket_day(m["date"], mode), {"grocery": 0, "dining": 0})
            b["dining"] += int(m["cost"])
    return [{"key": k, "grocery": v["grocery"], "dining": v["dining"], "total": v["grocery"] + v["dining"]}
            for k, v in sorted(buckets.items())]


def meal_basis(first: str, last: str, c=None) -> dict:
    """식사 기준 원가: 끼니 수, 금액을 아는 끼니 수, 합계, 끼니당 평균, 1인당 평균, 금액 미입력 건수"""
    data = collect(first, last, c)
    known = [m for m in data["meals"] if m["cost"] is not None]
    total = sum(int(m["cost"]) for m in known)
    people_meals = sum(m["people"] for m in known)
    return {"meals": len(data["meals"]), "known": len(known), "unknown": len(data["meals"]) - len(known),
            "total": total, "per_meal": round(total / len(known)) if known else None,
            "per_person": round(total / people_meals) if people_meals else None,
            "home": sum(1 for m in data["meals"] if m["kind"] == "home"),
            "dining": sum(1 for m in data["meals"] if _dining(m))}


def ingredient_share(first: str, last: str, top: int = 8, c=None) -> dict:
    """구매 금액의 재료별·분류별 비중. {items:[{name, price, share}], categories:[...], total}"""
    data = collect(first, last, c)
    by_ing, by_cat = {}, {}
    for p in data["purchases"]:
        by_ing[p["ing_name"]] = by_ing.get(p["ing_name"], 0) + int(p["price"])
        info = menu_data.INGREDIENTS.get(p["ing_name"])
        cat = info[3] if info else "기타"
        by_cat[cat] = by_cat.get(cat, 0) + int(p["price"])
    total = sum(by_ing.values())

    def pack(d, limit=None):
        rows = sorted(d.items(), key=lambda kv: -kv[1])
        rest = rows[limit:] if limit else []
        rows = rows[:limit] if limit else rows
        out = [{"name": k, "price": v, "share": (v / total) if total else 0} for k, v in rows]
        if rest:
            r = sum(v for _k, v in rest)
            out.append({"name": f"기타 {len(rest)}개", "price": r, "share": r / total})
        return out
    return {"items": pack(by_ing, top), "categories": pack(by_cat), "total": total}


def budget_vs_actual(first: str, last: str, c=None) -> dict:
    """예산 대비 실제 지출. 예산은 그 기간 끼니들이 속한 식단의 (예산 / 일수)를 끼니마다 더한 값이에요.
    식단 없이 만든 끼니(냉장고 털기 등)는 예산에 넣지 않아요. 예산을 알 수 없으면 budget=None"""
    data = collect(first, last, c)
    budget, covered = 0.0, 0
    for e in data["entries"]:
        plan = data["plans"].get(e.get("plan_id"))
        if plan and plan.get("days"):
            budget += plan.get("budget", 0) / plan["days"]
            covered += 1
    spent_grocery = sum(int(p["price"]) for p in data["purchases"])
    spent_dining = sum(int(m["cost"]) for m in data["meals"] if _dining(m) and m["cost"])
    actual = spent_grocery + spent_dining
    if not covered:
        return {"budget": None, "actual": actual, "grocery": spent_grocery, "dining": spent_dining, "rate": None, "saved": None}
    budget = int(round(budget))
    return {"budget": budget, "actual": actual, "grocery": spent_grocery, "dining": spent_dining,
            "rate": actual / budget if budget else None, "saved": budget - actual, "meals_with_budget": covered}


def savings(first: str, last: str, c=None) -> dict:
    """절약 금액과 절약률 (두 기준). 근거가 없으면 해당 값은 None"""
    cfg = config.load()
    data = collect(first, last, c)
    bva = budget_vs_actual(first, last, c)
    home = [m for m in data["meals"] if m["kind"] == "home" and m["cost"] is not None]
    base = sum(m["people"] * cfg.eatout_per_meal for m in home)
    cost = sum(int(m["cost"]) for m in home)
    out = {"vs_budget": bva["saved"], "vs_budget_rate": (bva["saved"] / bva["budget"]) if bva["budget"] else None,
           "vs_eatout": (base - cost) if home else None, "vs_eatout_rate": ((base - cost) / base) if base else None,
           "home_meals": len(home), "eatout_price": cfg.eatout_per_meal}
    return out


KIND_LABEL = {"eatout": "외식", "delivery": "배달"}
MEAL_KO = {"breakfast": "아침", "lunch": "점심", "dinner": "저녁"}


def ledger(first: str, last: str, c=None) -> list:
    """가계부 '지출 내역': 기간 안의 지출을 날짜 최신 순으로. 읽기만 해요.
    - 장보기: 같은 날 같은 곳(장보기 목록/영수증/직접)의 구매를 한 줄로 묶어요 (예: 대파 외 3개)
    - 외식·배달: 끼니 기록(먹은 날 기준). 금액을 안 적었으면 amount=None
    반환 [{date, kind, label, title, detail, amount, count}]"""
    data = collect(first, last, c)
    rows = []
    groups = {}
    for p in data["purchases"]:
        src = "영수증" if (p.get("mall") or "") == "영수증" else "장보기"
        groups.setdefault((p["bought_on"], src), []).append(p)
    for (day, src), ps in groups.items():
        names = list(dict.fromkeys(p["ing_name"] for p in ps))
        title = names[0] + (f" 외 {len(names) - 1}개" if len(names) > 1 else "")
        rows.append({"date": day, "kind": "grocery", "label": src, "title": title, "detail": ", ".join(names[:6]),
                     "amount": int(sum(int(p["price"] or 0) for p in ps)), "count": len(names)})
    entries = {e["entry_id"]: e for e in data["entries"]}
    for m in data["meals"]:
        if not _dining(m):
            continue
        e = entries.get(m["entry_id"]) or {}
        lg = data["logs"].get(m["entry_id"]) or {}
        menu = (lg.get("actual_menu") or "").strip() or ", ".join(x["name"] for x in e.get("menus", [])[:2])
        rows.append({"date": m["date"], "kind": m["kind"], "label": KIND_LABEL.get(m["kind"], "외식"),
                     "title": f'{MEAL_KO.get(e.get("meal"), "")} {menu}'.strip() or "끼니", "detail": "",
                     "amount": int(m["cost"]) if m["cost"] is not None else None, "count": 1})
    rows.sort(key=lambda r: (r["date"], r["kind"] != "grocery"), reverse=True)
    return rows


def month_overview(year: int, month: int, c=None) -> dict:
    """한 달 요약 + 지난달 비교. has_data=False 면 화면에 '데이터 없음'을 보여주세요."""
    _memo.cache = {}
    try:
        return _month_overview(year, month, c)
    finally:
        _memo.cache = None


def _month_overview(year: int, month: int, c=None) -> dict:
    first, last = month_range(year, month)
    py, pm = _prev_month(year, month)
    pfirst, plast = month_range(py, pm)
    cur = budget_vs_actual(first, last, c)
    prev = budget_vs_actual(pfirst, plast, c)
    mb, pmb = meal_basis(first, last, c), meal_basis(pfirst, plast, c)
    data = collect(first, last, c)
    has = bool(data["purchases"] or data["meals"])
    diff = None
    if prev["actual"] and cur["actual"] is not None:
        diff = {"amount": cur["actual"] - prev["actual"], "rate": (cur["actual"] - prev["actual"]) / prev["actual"]}
    return {"has_data": has, "first": first, "last": last, "spend": cur, "meal": mb, "prev_spend": prev, "prev_meal": pmb,
            "month_diff": diff, "prev_has_data": bool(prev["actual"]), "savings": savings(first, last, c),
            "share": ingredient_share(first, last, 8, c), "daily": series(first, last, "day", c),
            "weekly": series(first, last, "week", c)}
