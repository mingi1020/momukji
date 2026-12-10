"""모먹지? 냉장고(보유 식재료) 서비스

화면(app.py)은 이 파일의 함수만 부르고, SQL 은 repo.py 에만 있어요.
- 모든 함수는 마지막 인자 c 로 이미 열린 DB 작업(session)을 받을 수 있어요. 안 주면 스스로 열고 닫아요.
  (여러 단계를 한 번에 저장하거나 한 번에 취소해야 할 때 services 끼리 같은 c 를 넘겨 써요)
- 수량이 바뀌는 모든 일(구매, 직접 수정, 조리로 사용, 다 씀)은 fridge_log 에 남겨서 나중에 되돌릴 수 있어요.
- 재고 상태: active(사용 가능) / depleted(다 씀 - 기록은 남김). 지우기(remove)는 기록까지 지워요.
"""

import datetime as dt
from contextlib import contextmanager

import config
import db
import kb
import menu_data
import repo
import units
from db import DatabaseError


@contextmanager
def use(c=None):
    """c 가 있으면 그대로 쓰고, 없으면 새로 열어서 끝나면 저장하고 닫는다."""
    if c is not None:
        yield c
    else:
        with db.session() as conn:
            yield conn


def soon_days() -> int:
    return config.load().soon_days


def _today(today=None) -> dt.date:
    return today or dt.date.today()


def _clean_date(text, label: str):
    if text in (None, ""):
        return None
    d = units.parse_date(text)
    if d is None:
        raise ValueError(f"{label} 형식이 올바르지 않아요. 예) 2026-12-24")
    return d.isoformat()


def catalog_info(name: str):
    """카탈로그에 있는 재료면 (단위, 포장수량, 포장가격, 분류), 없으면 None"""
    return menu_data.INGREDIENTS.get(name)


def suggest_expiry(name: str, category: str = "", bought_on=None):
    """재료 이름으로 짐작한 예상 소비기한 날짜 (정확하지 않은 추정치예요). 모르면 None"""
    days = kb.default_shelf_days(name, category or (catalog_info(name) or ("", 0, 0, ""))[3])
    return None if days is None else units.add_days(bought_on or dt.date.today(), days)


# ------------------------------------------------------------------ 보관 위치 (v4)
STORAGE_PLACES = ("냉장", "냉동", "실온")
STORAGE_UNSET = "미지정"         # 칸이 비어 있을 때 (기존 재료는 추측하지 않고 비워 둬요)


def clean_place(place):
    """보관 위치 값 확인: 냉장·냉동·실온 중 하나, 비었거나 '미지정'이면 None(저장할 때 빈 칸)"""
    if place in (None, "", STORAGE_UNSET):
        return None
    place = str(place).strip()
    if place not in STORAGE_PLACES:
        raise ValueError(f"보관 위치는 {', '.join(STORAGE_PLACES)} 중에서 골라 주세요.")
    return place


# ------------------------------------------------------------------ 추가 / 수정 / 삭제
def add(name: str, qty: float, unit: str = None, category: str = None, bought_on=None, expires_on=None,
        note: str = "", reason: str = "add", ref_id=None, c=None, storage_place=None) -> int:
    """냉장고에 재료를 넣는다. 이름·단위·기한이 같은 재료가 이미 있으면 수량만 늘려요(중복 줄 방지). 반환: item_id"""
    name = (name or "").strip()
    if not name:
        raise ValueError("재료 이름을 입력해 주세요.")
    if len(name) > 50:
        raise ValueError("재료 이름은 50자 이내로 입력해 주세요.")
    qty = units.q(qty)
    if qty <= 0:
        raise ValueError("수량은 0보다 커야 해요.")
    info = catalog_info(name)
    unit = (unit or (info[0] if info else "개")).strip()[:10]
    category = category if category is not None else (info[3] if info else "기타")
    bought_on = _clean_date(bought_on, "구매일") or db.today_text()
    expires_on = _clean_date(expires_on, "유통기한")
    if expires_on and expires_on < bought_on:
        raise ValueError("유통기한이 구매일보다 빠를 수 없어요.")
    place = clean_place(storage_place)
    with use(c) as cc:
        same = [r for r in repo.list_fridge(cc) if r["item_name"] == name and r["unit"] == unit
                and (r["expires_on"] or None) == expires_on
                and (place is None or (r.get("storage_place") or None) in (None, place))]
        if same and reason in ("add", "manual"):
            item_id = same[0]["item_id"]
            upd = {"qty": units.q(same[0]["qty"] + qty)}
            if place and not same[0].get("storage_place"):
                upd["storage_place"] = place      # 위치를 처음 알려 준 경우에만 채워요
            repo.update_fridge(cc, item_id, **upd)
        else:
            item_id = repo.add_fridge(cc, name, qty, unit, category, repo.get_ingredient_id(cc, name),
                                      bought_on, expires_on, note[:200], place)
        repo.add_fridge_log(cc, item_id, qty, reason, ref_id)
        return item_id


def update(item_id: int, c=None, **fields) -> dict:
    """재료 정보를 고친다. 수량을 고치면 차이만큼 변동 기록(edit)이 남고, 0 이하면 '다 씀'으로 바뀌어요."""
    allowed = {"item_name", "category", "qty", "unit", "bought_on", "expires_on", "note_text", "storage_place"}
    bad = set(fields) - allowed
    if bad:
        raise ValueError(f"고칠 수 없는 항목이에요: {sorted(bad)}")
    with use(c) as cc:
        row = repo.get_fridge(cc, item_id)
        if row is None:
            raise DatabaseError("이미 삭제된 재료예요. 목록을 새로고침해 주세요.")
        upd = dict(fields)
        if "item_name" in upd:
            upd["item_name"] = upd["item_name"].strip()
            if not upd["item_name"]:
                raise ValueError("재료 이름을 입력해 주세요.")
            if len(upd["item_name"]) > 50:
                raise ValueError("재료 이름은 50자 이내로 입력해 주세요.")
            upd["ing_id"] = repo.get_ingredient_id(cc, upd["item_name"])
        for k, label in (("bought_on", "구매일"), ("expires_on", "유통기한")):
            if k in upd:
                upd[k] = _clean_date(upd[k], label)
        b = upd.get("bought_on", row["bought_on"])
        e = upd.get("expires_on", row["expires_on"])
        if b and e and e < b:
            raise ValueError("유통기한이 구매일보다 빠를 수 없어요.")
        if "qty" in upd:
            new_qty = units.q(upd["qty"])
            if new_qty < 0:
                raise ValueError("수량은 0보다 작을 수 없어요.")
            delta = units.q(new_qty - row["qty"])
            upd["qty"] = new_qty
            if abs(delta) > units.EPS:
                repo.add_fridge_log(cc, item_id, delta, "edit")
            upd["state"] = "active" if new_qty > units.EPS else "depleted"
        if "note_text" in upd:
            upd["note_text"] = (upd["note_text"] or "")[:200]
        if "storage_place" in upd:
            upd["storage_place"] = clean_place(upd["storage_place"])
        repo.update_fridge(cc, item_id, **upd)
        return repo.get_fridge(cc, item_id)


def adjust(item_id: int, delta: float, reason: str = "adjust", ref_id=None, c=None) -> dict:
    """수량을 delta 만큼 늘리거나 줄인다(+/-). 0 이 되면 '다 씀' 처리. 없는 양을 쓰려 하면 가진 만큼만 줄여요."""
    with use(c) as cc:
        row = repo.get_fridge(cc, item_id)
        if row is None:
            raise DatabaseError("이미 삭제된 재료예요. 목록을 새로고침해 주세요.")
        new_qty = units.q(max(0.0, row["qty"] + delta))
        real = units.q(new_qty - row["qty"])
        if abs(real) > units.EPS:
            repo.add_fridge_log(cc, item_id, real, reason, ref_id)
        repo.update_fridge(cc, item_id, qty=new_qty, state="active" if new_qty > units.EPS else "depleted")
        return repo.get_fridge(cc, item_id)


def deplete(item_id: int, c=None) -> dict:
    """남은 수량을 전부 쓴 것으로 처리 (기록은 남겨요)"""
    with use(c) as cc:
        row = repo.get_fridge(cc, item_id)
        if row is None:
            raise DatabaseError("이미 삭제된 재료예요. 목록을 새로고침해 주세요.")
        return adjust(item_id, -row["qty"], "depleted", c=cc)


def remove(item_id: int, c=None) -> None:
    """목록에서 완전히 지운다 (잘못 넣은 재료를 지울 때). 변동 기록도 함께 지워져요."""
    with use(c) as cc:
        repo.delete_fridge(cc, item_id)


# ------------------------------------------------------------------ 조회
# 냉장고 큰 유형 (화면 위쪽 그림 타일). 가격표 분류 '정육·수산'은 이름으로 육류/수산으로 나눠요 (DB 는 그대로)
FOOD_GROUPS = [("meat", "육류"), ("sea", "수산"), ("veg", "채소"), ("egg", "계란·두부"), ("grain", "곡물·면"), ("etc", "가공·기타")]
GROUP_LABEL = dict(FOOD_GROUPS)
_MEAT_WORDS = ("돼지", "닭", "소고기", "고기", "삼겹", "오리", "양고기", "갈비", "목살", "베이컨")
_CAT_GROUP = {"계란·두부": "egg", "채소": "veg", "곡물·면": "grain", "가공·기타": "etc"}


def food_group(name: str, category: str | None = None) -> str:
    """재료 -> 큰 유형 key (meat/sea/veg/egg/grain/etc). 분류가 비어 있으면 가격표에서 찾아요"""
    import menu_data
    cat = category or (menu_data.INGREDIENTS.get(name) or (None, None, None, ""))[3]
    if cat == "정육·수산":
        return "meat" if any(w in name for w in _MEAT_WORDS) else "sea"
    if cat in _CAT_GROUP:
        return _CAT_GROUP[cat]
    if any(w in name for w in _MEAT_WORDS):
        return "meat"
    return "etc"


def _enrich(row: dict, today=None) -> dict:
    st = units.expiry_status(row["expires_on"], _today(today), soon_days())
    out = dict(row)
    out.update({"status": st["code"], "status_label": st["label"], "days_left": st["days_left"], "dday": st["text"],
                "storage_label": row.get("storage_place") or STORAGE_UNSET})
    g = food_group(row["item_name"], row.get("category"))
    out.update({"group": g, "group_label": GROUP_LABEL[g]})
    return out


def list_items(state: str = "active", today=None, c=None) -> list:
    """냉장고 목록 (유통기한 빠른 순, 기한 없는 것은 맨 뒤). state: active / depleted / all"""
    with use(c) as cc:
        states = ("active", "depleted") if state == "all" else (state,)
        rows = [_enrich(r, today) for r in repo.list_fridge(cc, states=states)]
    rows.sort(key=lambda r: (r["days_left"] is None, r["days_left"] if r["days_left"] is not None else 0, r["item_name"]))
    return rows


def holdings(today=None, c=None) -> list:
    """재료별 보유량 합계. [{name, unit, qty, nearest_expiry, status, status_label, dday, lots:[...]}]
    같은 재료라도 단위가 다르면(예: 양파 2개, 양파 300g) 따로 보여줘요."""
    groups = {}
    for r in list_items("active", today, c):
        g = groups.setdefault((r["item_name"], r["unit"]), {"name": r["item_name"], "unit": r["unit"], "qty": 0.0,
                                                           "category": r["category"], "lots": []})
        g["qty"] = units.q(g["qty"] + r["qty"])
        g["lots"].append(r)
    out = []
    for g in groups.values():
        first = g["lots"][0]
        g.update({"nearest_expiry": first["expires_on"], "status": first["status"], "status_label": first["status_label"],
                  "dday": first["dday"]})
        out.append(g)
    out.sort(key=lambda g: (g["lots"][0]["days_left"] is None, g["lots"][0]["days_left"] or 0, g["name"]))
    return out


def expiry_summary(today=None, c=None) -> dict:
    """홈 화면용: {expired, today, soon, ok, none 개수, urgent:[임박·오늘·경과 재료 목록(빠른 순, 최대 5개)]}"""
    items = list_items("active", today, c)
    counts = {k: 0 for k in ("expired", "today", "soon", "ok", "none")}
    for r in items:
        counts[r["status"]] += 1
    urgent = [r for r in items if r["status"] in ("expired", "today", "soon")]
    return {"counts": counts, "urgent": urgent[:5], "urgent_total": len(urgent), "total": len(items)}


def expiry_groups(items: list) -> dict:
    """냉장고 목록을 화면용 세 묶음으로: soon(기한 있음, 빠른 순) / expired(기한 지남) / none(기한 없음)
    items 는 list_items() 결과 (이미 기한 빠른 순이에요)"""
    out = {"soon": [], "expired": [], "none": []}
    for r in items:
        out["expired" if r["status"] == "expired" else "none" if r["days_left"] is None else "soon"].append(r)
    return out


def planned_usage(days: int = 14, today=None, c=None) -> dict:
    """계획된 식단에서 재료별 사용 예정: 오늘부터 days 일 안, 아직 조리(재고 차감) 전인 집밥 끼니만.
    {재료 이름: [{date, meal, meal_label, menus, need, unit, qty}]} (날짜·끼니 순)
    읽기만 해요. 냉장고 수량은 바꾸지 않아요 (실제 차감은 식단 상세의 '조리 완료'를 체크할 때만)."""
    import store
    import svc_meal
    from ingredients import meal_rank
    t = _today(today)
    found = store.entries_by_date(t.isoformat(), (t + dt.timedelta(days=days)).isoformat())
    logs = svc_meal.logs_for([e["entry_id"] for es in found.values() for e in es], c)
    out = {}
    for day in sorted(found):
        for e in sorted(found[day], key=lambda x: meal_rank(x["meal"])):
            lg = logs.get(e["entry_id"])
            if lg and (lg["stock_deducted"] or lg["kind"] != "home"):
                continue
            menus = [m["name"] for m in e.get("menus", [])]
            for ing in e.get("ingredients") or []:
                out.setdefault(ing["name"], []).append({
                    "date": day, "meal": e["meal"], "meal_label": e.get("meal_label") or "", "menus": menus,
                    "need": float(ing.get("need") or 0), "unit": ing.get("unit") or "", "qty": ing.get("qty") or ""})
    return out


def names_in_stock(today=None, c=None) -> set:
    """사용 가능한(기한이 지나지 않은) 재료 이름 집합"""
    return {r["item_name"] for r in list_items("active", today, c) if r["status"] != "expired" and r["qty"] > units.EPS}


# ------------------------------------------------------------------ 재고 배정 (장보기 계산, 조리 차감이 같이 쓰는 규칙)
def lots_for(name: str, today=None, as_of=None, c=None, items=None) -> list:
    """name 재료의 사용 가능한 묶음(lot) 목록. 유통기한이 빠른 것부터(FEFO). 기한이 as_of 날짜보다 먼저 끝나는 것은 뺀다.
    as_of 를 안 주면 오늘 기준으로 '기한 경과'만 빼요.
    items: 미리 읽어 둔 list_items("active") 결과 (여러 재료를 연달아 볼 때 DB 를 매번 읽지 않으려고)"""
    limit = units.parse_date(as_of) or _today(today)
    lots = []
    for r in (items if items is not None else list_items("active", today, c)):
        if r["item_name"] != name or r["qty"] <= units.EPS:
            continue
        exp = units.parse_date(r["expires_on"])
        if exp is not None and exp < limit:
            continue
        lots.append(r)
    lots.sort(key=lambda r: (r["expires_on"] is None, r["expires_on"] or "", r["item_id"]))
    return lots


def unit_costs(c) -> dict:
    """{item_id: 단위당 가격} - 실제 구매 기록이 있으면 그 가격, 없으면 카탈로그 가격으로 계산 (조리 비용 계산용)"""
    costs = {}
    for p in repo.list_purchases(c):
        if p["fridge_item_id"] and p["qty"] > units.EPS:
            costs[p["fridge_item_id"]] = p["price"] / p["qty"]
    return costs


def catalog_unit_cost(name: str, unit: str) -> float:
    info = catalog_info(name)
    if not info:
        return 0.0
    u, pack_qty, pack_price, _cat = info
    qty_in_u = units.convert(1, unit, u)
    return 0.0 if qty_in_u is None else (pack_price / pack_qty) * qty_in_u


def consume(name: str, qty: float, unit: str, reason: str, ref_id, today=None, c=None) -> dict:
    """name 재료를 qty(unit) 만큼 냉장고에서 쓴다(유통기한 빠른 묶음부터). 가진 양이 모자라면 있는 만큼만 줄여요.
    반환: {used, short, cost, notes}  used/short 는 요청한 단위 기준, cost 는 실제 줄어든 양의 원가(원)"""
    qty = units.q(qty)
    out = {"used": 0.0, "short": qty, "cost": 0.0, "notes": []}
    if qty <= units.EPS:
        out["short"] = 0.0
        return out
    with use(c) as cc:
        costs = unit_costs(cc)
        remain = qty
        for lot in lots_for(name, today, c=cc):
            if remain <= units.EPS:
                break
            avail = units.convert(lot["qty"], lot["unit"], unit)
            if avail is None:
                out["notes"].append(f"'{name}' 은 단위가 달라서({lot['unit']}) 자동으로 줄이지 못했어요.")
                continue
            take = min(avail, remain)
            take_lot = units.convert(take, unit, lot["unit"])
            adjust(lot["item_id"], -take_lot, reason, ref_id, c=cc)
            per = costs.get(lot["item_id"])
            per = per if per is not None else catalog_unit_cost(name, lot["unit"])
            out["cost"] += per * take_lot
            remain = units.q(remain - take)
        out["used"] = units.q(qty - remain)
        out["short"] = units.q(max(0.0, remain))
    out["cost"] = int(round(out["cost"]))
    return out


def restore_by_ref(reason: str, ref_id: int, c=None) -> dict:
    """reason/ref_id 로 남긴 재고 변동을 되돌린다 (조리 체크를 풀거나 구매를 취소할 때). 반환: {restored, missing}"""
    res = {"restored": 0, "missing": 0}
    with use(c) as cc:
        for log in repo.list_fridge_logs(cc, reason, ref_id):
            row = repo.get_fridge(cc, log["item_id"])
            if row is None:
                res["missing"] += 1
                continue
            new_qty = units.q(max(0.0, row["qty"] - log["delta"]))
            repo.update_fridge(cc, row["item_id"], qty=new_qty, state="active" if new_qty > units.EPS else "depleted")
            res["restored"] += 1
        repo.delete_fridge_logs(cc, reason, ref_id)
    return res


def history(item_id: int, c=None) -> list:
    with use(c) as cc:
        return repo.list_fridge_logs_for_item(cc, item_id)
