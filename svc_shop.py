"""모먹지? 장보기 서비스 (식단 -> 필요 재료 -> 냉장고 확인 -> 부족분만 장보기 -> 구매·실제 가격 -> 냉장고 입고)

규칙
- 식단의 재료 필요량에서 냉장고에 있는 양(유통기한이 지나지 않은 것)을 먼저 빼고, 모자란 만큼만 장보기 목록에 올려요.
- 냉장고 재고는 날짜 순서대로 나눠 써요. (1주 차가 먼저 쓰고, 남는 것만 2주 차로 넘어가요: 같은 재고를 두 번 세지 않아요)
- 같은 (식단, 주 차, 재료, 단위)의 '아직 안 산 줄'은 항상 하나만 있어요(중복 방지). 수량이 같은 단위면 합쳐져요.
- 이미 조리했거나(재고 차감 완료) 외식·결식으로 바꾼 끼니는 필요 재료에서 빠져요.
- 구매 완료를 누르면 실제 가격이 purchase(구매 기록)에 남고, 산 재료는 냉장고에 들어가요. 구매 취소를 하면 반대로 되돌려요.
"""

import datetime as dt

import db
import menu_data
import repo
import svc_fridge as fridge
import units
from db import DatabaseError
from svc_fridge import use


# ------------------------------------------------------------------ 식단에서 필요한 재료 계산
def _week_of_date(plan: dict) -> dict:
    out = {}
    for w in plan.get("weeks", []):
        for d in w.get("days", []):
            out[d["date"]] = w["index"]
    return out


def pending_entries(c, plan_id: int) -> list:
    """아직 재료를 쓰지 않은 끼니들 (조리 완료·외식·배달·결식으로 기록된 끼니는 제외)"""
    entries = repo.entries_for_plan(c, plan_id)
    logs = {l["entry_id"]: l for l in repo.list_meal_logs(c, [e["entry_id"] for e in entries])}
    out = []
    for e in entries:
        lg = logs.get(e["entry_id"])
        if lg and (lg["stock_deducted"] or lg["kind"] != "home"):
            continue
        out.append(e)
    return out


def preview(plan_id: int, today=None, c=None) -> dict:
    """저장하지 않고 계산만 한다. 반환:
    {rows: [{week_idx, name, unit, need, have, missing, buy_qty, est_price}],  # 사야 하는 것
     covered: [{name, unit, need, have}],                                       # 냉장고만으로 충분한 것
     notes: [문구], pending_meals: n}"""
    with use(c) as cc:
        plan = repo.get_plan(cc, plan_id)
        if plan is None:
            raise DatabaseError("식단을 찾을 수 없어요. (삭제되었을 수 있어요)")
        week_of = _week_of_date(plan)
        today_d = units.parse_date(today) or units.parse_date(db.today_text())
        entries = pending_entries(cc, plan_id)
        # 재고 복사본: {재료: [ {item_id, qty, unit, expires_on} ... ]}  (유통기한 빠른 순)
        stock, notes, late = {}, [], {}
        names = {i["name"] for e in entries for i in e.get("ingredients", [])}
        active = fridge.list_items("active", today_d, cc)          # 한 번만 읽고 재료별로 나눠 써요
        for n in names:
            stock[n] = [dict(l) for l in fridge.lots_for(n, today_d, c=cc, items=active)]
        need_tot, have_tot, miss_tot = {}, {}, {}
        for e in entries:
            wk = week_of.get(e["date"], 1)
            day = units.parse_date(e["date"])
            for ing in e.get("ingredients", []):
                name, unit, need = ing["name"], ing["unit"], units.q(ing["need"])
                key = (wk, name, unit)
                need_tot[key] = units.q(need_tot.get(key, 0) + need)
                remain = need
                for lot in stock.get(name, []):
                    if remain <= units.EPS:
                        break
                    exp = units.parse_date(lot["expires_on"])
                    if exp is not None and day is not None and exp < day:
                        # 막지는 않고 안내만 해요 (유통기한은 대부분 '예상'이라서, 막으면 이미 산 재료를 또 사라고 하게 돼요)
                        late.setdefault(name, [lot["expires_on"], e["date"]])
                        late[name][1] = min(late[name][1], e["date"])
                    avail = units.convert(lot["qty"], lot["unit"], unit)
                    if avail is None or avail <= units.EPS:
                        if avail is None and f"{name}:{lot['unit']}" not in notes:
                            notes.append(f"{name}:{lot['unit']}")
                        continue
                    take = min(avail, remain)
                    lot["qty"] = units.q(lot["qty"] - units.convert(take, unit, lot["unit"]))
                    have_tot[key] = units.q(have_tot.get(key, 0) + take)
                    remain = units.q(remain - take)
                if remain > units.EPS:
                    miss_tot[key] = units.q(miss_tot.get(key, 0) + remain)
        rows, covered = [], {}
        for key, need in need_tot.items():
            wk, name, unit = key
            have = have_tot.get(key, 0.0)
            missing = miss_tot.get(key, 0.0)
            if missing > units.EPS:
                info = menu_data.INGREDIENTS.get(name)
                if info and info[0] == unit:
                    packs = units.packs_needed(missing, info[1])
                    buy_qty, price = packs * info[1], packs * info[2]
                else:
                    buy_qty, price = missing, 0
                rows.append({"week_idx": wk, "name": name, "unit": unit, "need": need, "have": have,
                             "missing": missing, "buy_qty": units.q(buy_qty), "est_price": int(price)})
            else:
                c2 = covered.setdefault((name, unit), {"name": name, "unit": unit, "need": 0.0, "have": 0.0})
                c2["need"] = units.q(c2["need"] + need)
                c2["have"] = units.q(c2["have"] + have)
        rows.sort(key=lambda r: (r["week_idx"], _cat_order(r["name"]), r["name"]))
        unit_notes = [f"'{n.split(':')[0]}' 일부는 단위({n.split(':')[1]})가 달라서 계산에 넣지 못했어요." for n in notes]
        for name, (exp, first_day) in sorted(late.items()):
            unit_notes.append(f"{name}: 유통기한({exp})이 지난 뒤({first_day} 이후)에 쓰는 끼니가 있어요. 신선도를 확인해 주세요.")
        return {"rows": rows, "covered": sorted(covered.values(), key=lambda x: x["name"]),
                "notes": unit_notes, "pending_meals": len(entries)}


def _cat_order(name: str) -> int:
    info = menu_data.INGREDIENTS.get(name)
    return menu_data.CATEGORY_ORDER.index(info[3]) if info and info[3] in menu_data.CATEGORY_ORDER else 99


def sync(plan_id: int, today=None, c=None) -> dict:
    """preview 결과를 장보기 목록(shopping_item)에 반영한다. 안 산 줄만 바꾸고, 산 줄은 기록으로 그대로 둬요.
    반환: {added, updated, removed, covered, notes}"""
    with use(c) as cc:
        pv = preview(plan_id, today, cc)
        want = {(r["week_idx"], r["name"], r["unit"]): r for r in pv["rows"]}
        existing = [r for r in repo.list_shopping(cc, plan_id) if not r["bought"]]
        res = {"added": 0, "updated": 0, "removed": 0, "covered": pv["covered"], "notes": pv["notes"]}
        seen = set()
        for r in existing:
            key = (r["week_idx"], r["ing_name"], r["unit"])
            if key in want and key not in seen:
                seen.add(key)
                w = want[key]
                if abs(r["buy_qty"] - w["buy_qty"]) > units.EPS or r["est_price"] != w["est_price"] or abs(r["need_qty"] - w["missing"]) > units.EPS:
                    repo.upsert_shopping(cc, plan_id, w["week_idx"], w["name"], w["missing"], w["buy_qty"], w["unit"], w["est_price"])
                    res["updated"] += 1
            else:                                                # 더 이상 필요 없는 줄(냉장고로 충분해졌거나 중복 줄)
                repo.delete_shopping(cc, r["shop_id"])
                res["removed"] += 1
        for key, w in want.items():
            if key not in seen:
                repo.upsert_shopping(cc, plan_id, w["week_idx"], w["name"], w["missing"], w["buy_qty"], w["unit"], w["est_price"])
                res["added"] += 1
        return res


# ------------------------------------------------------------------ 목록 조회
def list_items(plan_id=None, c=None) -> list:
    """장보기 줄 (plan_id=None 이면 직접 추가한 항목). 산 것은 아래로."""
    with use(c) as cc:
        rows = repo.list_shopping(cc, plan_id)
    rows.sort(key=lambda r: (r["bought"], r["week_idx"], _cat_order(r["ing_name"]), r["ing_name"]))
    return rows


def summary(plan_id=None, c=None) -> dict:
    """예상 금액 vs 실제 금액"""
    rows = list_items(plan_id, c)
    bought = [r for r in rows if r["bought"]]
    est_all = sum(r["est_price"] for r in rows)
    est_bought = sum(r["est_price"] for r in bought)
    actual = sum((r["actual_price"] or 0) for r in bought)
    return {"count": len(rows), "bought": len(bought), "est_all": est_all, "est_bought": est_bought,
            "actual": actual, "diff": actual - est_bought}


# ------------------------------------------------------------------ 직접 추가
def add_manual(name: str, qty: float, unit: str = None, c=None) -> int:
    """식단과 상관없이 사고 싶은 것을 추가한다. 같은 재료·단위가 이미 있으면 수량을 합쳐요(중복 줄을 만들지 않아요)."""
    name = (name or "").strip()
    if not name:
        raise ValueError("재료 이름을 입력해 주세요.")
    if len(name) > 50:
        raise ValueError("재료 이름은 50자 이내로 입력해 주세요.")
    qty = units.q(qty)
    if qty <= 0:
        raise ValueError("수량은 0보다 커야 해요.")
    info = menu_data.INGREDIENTS.get(name)
    unit = (unit or (info[0] if info else "개")).strip()[:10]
    with use(c) as cc:
        for r in repo.list_shopping(cc, None):
            if r["ing_name"] == name and r["unit"] == unit and not r["bought"]:
                total = units.q(r["need_qty"] + qty)
                buy, price = _buy_and_price(name, unit, total)
                repo.upsert_shopping(cc, None, 0, name, total, buy, unit, price)
                return r["shop_id"]
        # 식단 장보기에 이미 같은 재료가 안 산 상태로 있으면 중복으로 만들지 않아요
        dup = [r for r in _all_unbought(cc) if r["plan_id"] is not None and r["ing_name"] == name and r["unit"] == unit]
        if dup:
            raise DatabaseError(f"'{name}' 은(는) 이미 식단 장보기 목록에 있어요. 거기서 확인해 주세요.")
        buy, price = _buy_and_price(name, unit, qty)
        return repo.upsert_shopping(cc, None, 0, name, qty, buy, unit, price)


def _all_unbought(c) -> list:
    return [r for r in c.all("SELECT * FROM shopping_item") if not r["bought"]]


def _buy_and_price(name: str, unit: str, qty: float):
    info = menu_data.INGREDIENTS.get(name)
    if info and info[0] == unit:
        packs = units.packs_needed(qty, info[1])
        return units.q(packs * info[1]), packs * info[2]
    return qty, 0


def remove_item(shop_id: int, c=None) -> None:
    """안 산 줄을 목록에서 뺀다 (산 줄은 구매 취소를 먼저 해야 해요)"""
    with use(c) as cc:
        row = repo.get_shopping(cc, shop_id)
        if row is None:
            return
        if row["bought"]:
            raise DatabaseError("이미 산 항목이에요. 먼저 '구매 취소'를 해 주세요.")
        repo.delete_shopping(cc, shop_id)


# ------------------------------------------------------------------ 구매 완료 / 취소
def buy(shop_id: int, price=None, bought_on=None, qty=None, expires_on="auto", mall: str = "", c=None) -> dict:
    """구매 완료. 실제 가격(price, 안 주면 예상가)을 기록하고 산 재료를 냉장고에 넣는다. 반환: {purchase_id, fridge_item_id}"""
    with use(c) as cc:
        row = repo.get_shopping(cc, shop_id)
        if row is None:
            raise DatabaseError("장보기 항목을 찾을 수 없어요. 목록을 새로고침해 주세요.")
        if row["bought"]:
            raise DatabaseError("이미 구매 완료한 항목이에요.")
        price = row["est_price"] if price in (None, "") else price
        try:
            price = int(price)
        except (TypeError, ValueError):
            raise ValueError("가격은 숫자로 입력해 주세요.")
        if price < 0:
            raise ValueError("가격은 0원 이상이어야 해요.")
        qty = units.q(row["buy_qty"] if qty in (None, "") else qty)
        if qty <= 0:
            raise ValueError("수량은 0보다 커야 해요.")
        day = bought_on or db.today_text()
        if units.parse_date(day) is None:
            raise ValueError("구매일 형식이 올바르지 않아요. 예) 2026-12-24")
        day = units.parse_date(day).isoformat()
        info = menu_data.INGREDIENTS.get(row["ing_name"])
        purchase_id = repo.add_purchase(cc, row["ing_name"], qty, row["unit"], price, day, shop_id, None, mall)
        exp = fridge.suggest_expiry(row["ing_name"], info[3] if info else "", day) if expires_on == "auto" else expires_on
        item_id = fridge.add(row["ing_name"], qty, row["unit"], None, day, exp, "", reason="buy", ref_id=purchase_id, c=cc)
        repo.update_purchase_fridge(cc, purchase_id, item_id)
        repo.mark_bought(cc, shop_id, price, day)
        return {"purchase_id": purchase_id, "fridge_item_id": item_id}


def buy_all(shop_ids: list, prices: dict = None, bought_on=None, c=None) -> int:
    """여러 줄을 한 번에 구매 완료 (장보기 후 한 번 누르면 냉장고 입력 끝).
    prices = {shop_id: 실제 가격} (없는 줄은 예상가). 한 번에 저장해서, 중간에 실패하면 모두 취소돼요. 반환: 처리한 줄 수"""
    prices = prices or {}
    done = 0
    with use(c) as cc:
        for sid in shop_ids:
            row = repo.get_shopping(cc, sid)
            if row is None or row["bought"]:
                continue          # 이미 산 줄·사라진 줄은 건너뛰어요
            buy(sid, prices.get(sid), bought_on, c=cc)
            done += 1
    return done


def unbuy(shop_id: int, c=None) -> dict:
    """구매 취소: 구매 기록을 지우고 냉장고에 넣었던 양을 되돌린다. 이미 조리로 써서 모자라면 가진 만큼만 빼요."""
    with use(c) as cc:
        row = repo.get_shopping(cc, shop_id)
        if row is None or not row["bought"]:
            return {"restored": 0}
        p = repo.get_purchase_for_shop(cc, shop_id)
        res = {"restored": 0, "warning": ""}
        if p is not None:
            item = repo.get_fridge(cc, p["fridge_item_id"]) if p["fridge_item_id"] else None
            if item is not None and item["qty"] + units.EPS < p["qty"]:
                res["warning"] = "산 재료를 이미 일부 사용해서, 냉장고에서는 남은 양만 빼요."
            r = fridge.restore_by_ref("buy", p["purchase_id"], cc)
            res["restored"] = r["restored"]
            if item is not None:
                now = repo.get_fridge(cc, item["item_id"])
                if now is not None and now["qty"] <= units.EPS:
                    fridge.remove(item["item_id"], cc)              # 구매로 생긴 빈 묶음은 정리
            repo.delete_purchase(cc, p["purchase_id"])
        repo.unmark_bought(cc, shop_id)
        return res


def set_price(shop_id: int, price: int, c=None) -> None:
    """산 뒤에 가격을 고친다 (장보기 줄과 구매 기록 둘 다)"""
    price = int(price)
    if price < 0:
        raise ValueError("가격은 0원 이상이어야 해요.")
    with use(c) as cc:
        row = repo.get_shopping(cc, shop_id)
        if row is None or not row["bought"]:
            raise DatabaseError("구매 완료한 항목만 가격을 고칠 수 있어요.")
        repo.mark_bought(cc, shop_id, price, row["bought_on"])
        p = repo.get_purchase_for_shop(cc, shop_id)
        if p is not None:
            repo.update_purchase_price(cc, p["purchase_id"], price)


# ------------------------------------------------------------------ 장보기 탭 체크리스트 (2026-12-10): 체크 = 구매 기록 + 냉장고에 넣기
CHECK_MALL = "장보기 체크"          # 체크리스트로 산 구매 기록 표시 (purchase.mall)


def check_buy(name: str, qty: float, unit: str, price=None, bought_on=None, c=None) -> int:
    """장보기 탭에서 재료를 체크했을 때: 예상 가격으로 구매 기록(가계부)을 남기고 산 양을 냉장고에 넣어요.
    가격을 모르면 0원으로 적고, 나중에 영수증으로 고칠 수 있어요. 반환: purchase_id"""
    name = (name or "").strip()
    if not name:
        raise ValueError("재료 이름이 비어 있어요.")
    qty = units.q(qty or 0)
    if qty <= 0:
        raise ValueError("살 양이 0이라 체크할 수 없어요.")
    price = int(price or 0)
    if price < 0:
        raise ValueError("가격은 0원 이상이어야 해요.")
    day = units.parse_date(bought_on or db.today_text())
    if day is None:
        raise ValueError("구매일 형식이 올바르지 않아요. 예) 2026-12-24")
    day = day.isoformat()
    info = menu_data.INGREDIENTS.get(name)
    unit = unit or (info[0] if info else "개")
    with use(c) as cc:
        pid = repo.add_purchase(cc, name, qty, unit, price, day, None, None, CHECK_MALL)
        exp = fridge.suggest_expiry(name, info[3] if info else "", day)
        item_id = fridge.add(name, qty, unit, None, day, exp, "", reason="buy", ref_id=pid, c=cc)
        repo.update_purchase_fridge(cc, pid, item_id)
        return pid


def check_manual(shop_id: int, c=None) -> int:
    """직접 추가한 줄을 체크: 기존 '구매 완료'와 같지만 체크리스트 표시를 붙여요. 반환: purchase_id"""
    with use(c) as cc:
        return buy(shop_id, None, mall=CHECK_MALL, c=cc)["purchase_id"]


def uncheck_buy(purchase_id: int, c=None) -> dict:
    """체크 풀기: 구매 기록을 지우고 냉장고에 넣었던 양을 되돌려요 (이미 요리에 썼으면 남은 만큼만).
    반환: {name, restored, warning}"""
    with use(c) as cc:
        p = repo.get_purchase(cc, purchase_id)
        if p is None:
            return {"name": "", "restored": 0, "warning": ""}
        if p["shop_id"]:                                   # 직접 추가한 줄은 기존 '구매 취소'로
            return {"name": p["ing_name"], "warning": "", **unbuy(p["shop_id"], cc)}
        res = {"name": p["ing_name"], "restored": 0, "warning": ""}
        item = repo.get_fridge(cc, p["fridge_item_id"]) if p["fridge_item_id"] else None
        if item is not None and item["qty"] + units.EPS < p["qty"]:
            res["warning"] = "산 재료를 이미 일부 사용해서, 냉장고에서는 남은 양만 빼요."
        res["restored"] = fridge.restore_by_ref("buy", purchase_id, cc)["restored"]
        if item is not None:
            now = repo.get_fridge(cc, item["item_id"])
            if now is not None and now["qty"] <= units.EPS:
                fridge.remove(item["item_id"], cc)          # 체크로 생긴 빈 묶음은 정리
        repo.delete_purchase(cc, purchase_id)
        return res


def checked_on(day=None, c=None) -> list:
    """그날 체크리스트로 산 기록 (체크한 순서). [{purchase_id, ing_name, qty, unit, price, shop_id, ...}]"""
    day = (units.parse_date(day) or units.parse_date(db.today_text())).isoformat()
    with use(c) as cc:
        rows = repo.list_purchases(cc, day, day)
    return [r for r in rows if (r["mall"] or "") == CHECK_MALL]


def match_receipt(receipt_rows: list, purchases: list) -> list:
    """영수증에서 읽은 줄을 체크로 산 기록과 재료 이름으로 짝지어요 (한 줄은 한 번만).
    반환: [{purchase_id, name, est, price}] (영수증 금액이 있는 것만)"""
    left = [r for r in receipt_rows if r.get("name") and r.get("price") is not None]
    out = []
    for p in purchases:
        hit = next((r for r in left if r["name"] == p["ing_name"]), None)
        if hit is not None:
            left.remove(hit)
            out.append({"purchase_id": p["purchase_id"], "name": p["ing_name"], "est": int(p["price"]), "price": int(hit["price"])})
    return out


def set_purchase_prices(prices: dict, c=None) -> int:
    """{purchase_id: 실제 금액} 을 가계부(구매 기록)에 반영해요. 직접 추가한 줄이면 장보기 줄 가격도 같이. 반환: 바꾼 수"""
    n = 0
    with use(c) as cc:
        for pid, price in prices.items():
            price = int(price)
            if price < 0:
                raise ValueError("가격은 0원 이상이어야 해요.")
            p = repo.get_purchase(cc, pid)
            if p is None:
                continue
            if p["shop_id"]:
                set_price(p["shop_id"], price, cc)
            else:
                repo.update_purchase_price(cc, pid, price)
            n += 1
    return n


# ------------------------------------------------------------------ 구매 이력 / 자주 사는 품목
def price_history(name: str, c=None) -> list:
    """재료별 구매 이력 (오래된 순) [{bought_on, qty, unit, price, unit_price}]"""
    with use(c) as cc:
        rows = repo.list_purchases(cc, ing_name=name)
    return [dict(r, unit_price=(r["price"] / r["qty"]) if r["qty"] else 0) for r in rows]


def frequent_items(limit: int = 8, c=None) -> list:
    """자주 사는 품목 [{name, unit, times, last_qty, last_price, last_day, avg_unit_price}] (많이 산 순)"""
    with use(c) as cc:
        rows = repo.list_purchases(cc)
    groups = {}
    for r in rows:
        g = groups.setdefault((r["ing_name"], r["unit"]), [])
        g.append(r)
    out = []
    for (name, unit), rs in groups.items():
        last = rs[-1]
        tot_qty = sum(x["qty"] for x in rs)
        out.append({"name": name, "unit": unit, "times": len(rs), "last_qty": last["qty"], "last_price": last["price"],
                    "last_day": last["bought_on"], "avg_unit_price": (sum(x["price"] for x in rs) / tot_qty) if tot_qty else 0})
    out.sort(key=lambda g: (-g["times"], -int(g["last_day"].replace("-", ""))))
    return out[:limit]


# ------------------------------------------------------------------ 장보기 탭: 앞으로 먹을 식단의 재료 한눈에 보기 (읽기만 해요)
def upcoming_list(days: int = 7, today=None) -> dict:
    """오늘부터 days 일 동안(오늘 포함) 달력에 있는, 아직 조리 전인 집밥 끼니의 재료를 모아요.
    여러 식단표(예: 저녁 식단표 + 하루 점심 식단표)에 나뉘어 있어도 한 목록으로 합쳐요.
    반환 {items:[{name, category, unit, need, have, short, buy_qty, packs, price, uses:[{date, meal_label, menus, qty}]}],
          total, count, to_buy, start, end}
    - have: 냉장고에서 기한이 지나지 않은 같은 단위 재고
    - price: 모자란 양을 포장 단위로 올려 산 예상가 (가격표에 없거나 단위가 다르면 None)
    냉장고·장보기 기록은 바꾸지 않아요."""
    import math
    from ingredients import CATEGORY_ORDER
    t = units.parse_date(today) or dt.date.today()
    n = max(1, int(days))
    usage = fridge.planned_usage(n - 1, t)
    stock = {}
    for r in fridge.list_items("active", t):
        if r["status"] != "expired" and r["qty"] > units.EPS:
            stock[(r["item_name"], r["unit"])] = stock.get((r["item_name"], r["unit"]), 0.0) + float(r["qty"])
    items = []
    for name, uses in usage.items():
        cat = menu_data.INGREDIENTS.get(name)
        unit = cat[0] if cat else (uses[0]["unit"] if uses else "")
        same = [u for u in uses if u["unit"] == unit]
        need = round(sum(u["need"] for u in same), 3)
        have = round(stock.get((name, unit), 0.0), 3)
        short = round(max(0.0, need - have), 3)
        packs = buy_qty = price = None
        if cat and same:
            pack_qty, pack_price = float(cat[1]), int(cat[2])
            packs = math.ceil(round(short / pack_qty, 6)) if short > units.EPS and pack_qty > 0 else 0
            buy_qty, price = round(packs * pack_qty, 3), packs * pack_price
        items.append({"name": name, "category": cat[3] if cat else "가공·기타", "unit": unit, "need": need, "have": have,
                      "short": short, "packs": packs, "buy_qty": buy_qty, "price": price,
                      "uses": [{"date": u["date"], "meal_label": u["meal_label"], "menus": u["menus"], "qty": u["qty"]}
                               for u in uses]})
    order = {c: i for i, c in enumerate(CATEGORY_ORDER)}
    items.sort(key=lambda i: (order.get(i["category"], len(order)), i["name"]))
    to_buy = [i for i in items if i["short"] > units.EPS]
    return {"items": items, "total": sum(i["price"] or 0 for i in to_buy), "count": len(items), "to_buy": len(to_buy),
            "start": t.isoformat(), "end": (t + dt.timedelta(days=n - 1)).isoformat()}
