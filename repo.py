"""모먹지? 데이터 접근 함수 모음 (SQL 은 이 파일에만 있어요)

규칙
- 모든 함수의 첫 번째 인자 c 는 db.session() 이 준 연결이에요. 여러 함수를 한 session 에 묶으면 한 번에 저장(또는 전부 취소)돼요.
- 조회(get_/list_/find_), 추가(add_/insert_), 수정(update_/set_), 삭제(delete_)를 이름으로 구분해요.
- 값은 전부 ? 로 넘기고, Access 에서 안 되는 문법(LIMIT, LIKE, COALESCE, INSERT OR ...)은 쓰지 않아요.
- 두 테이블을 JOIN 하는 대신 따로 조회해서 파이썬에서 합쳐요. (Access 는 JOIN 괄호 규칙이 까다로워서)
- 지우는 순서: 자식(연결된 쪽) 먼저, 부모 나중. (ON DELETE CASCADE 를 쓰지 않아요)
"""

from ingredients import MEAL_KO, meal_rank
import json

from db import now_text, today_text


# ================================================================ 설정
def get_setting(c, key: str, default=None):
    row = c.one("SELECT setting_value FROM app_setting WHERE setting_key = ?", (key,))
    if row is None or row["setting_value"] is None:
        return default
    try:
        return json.loads(row["setting_value"])
    except ValueError:
        return default


def set_setting(c, key: str, value) -> None:
    text = json.dumps(value, ensure_ascii=False)
    if c.one("SELECT setting_key FROM app_setting WHERE setting_key = ?", (key,)):
        c.run("UPDATE app_setting SET setting_value = ? WHERE setting_key = ?", (text, key))
    else:
        c.run("INSERT INTO app_setting (setting_key, setting_value) VALUES (?, ?)", (key, text))


def get_info(c, key: str, default=None):
    row = c.one("SELECT info_value FROM schema_info WHERE info_key = ?", (key,))
    return row["info_value"] if row else default


def set_info(c, key: str, value: str) -> None:
    if c.one("SELECT info_key FROM schema_info WHERE info_key = ?", (key,)):
        c.run("UPDATE schema_info SET info_value = ? WHERE info_key = ?", (str(value), key))
    else:
        c.run("INSERT INTO schema_info (info_key, info_value) VALUES (?, ?)", (key, str(value)))


# ================================================================ 재료·메뉴·레시피 (카탈로그)
def sync_catalog(c, ingredients: dict, menus: list, info: dict) -> None:
    """파이썬 데이터(menu_data.py, recipes.py)를 DB 표에 맞춰 넣는다. 여러 번 실행해도 결과는 같아요.
    ingredients: {이름: (단위, 포장수량, 포장가격, 분류)} / menus: Menu 객체 목록 / info: {메뉴이름: {minutes, difficulty, summary, steps}}"""
    ing_ids = {}
    for name, (unit, pack_qty, pack_price, cat) in ingredients.items():
        row = c.one("SELECT ing_id FROM ingredient WHERE ing_name = ?", (name,))
        if row:
            c.run("UPDATE ingredient SET unit = ?, pack_qty = ?, pack_price = ?, category = ? WHERE ing_id = ?",
                  (unit, float(pack_qty), int(pack_price), cat, row["ing_id"]))
            ing_ids[name] = row["ing_id"]
        else:
            ing_ids[name] = c.insert(
                "INSERT INTO ingredient (ing_name, unit, pack_qty, pack_price, category) VALUES (?, ?, ?, ?, ?)",
                (name, unit, float(pack_qty), int(pack_price), cat))
    for m in menus:
        meta = info.get(m.name, {})
        vals = (m.role, m.tag, int(meta.get("minutes", 15)), int(meta.get("difficulty", 1)), meta.get("summary", ""))
        row = c.one("SELECT menu_id FROM menu WHERE menu_name = ?", (m.name,))
        if row:
            mid = row["menu_id"]
            c.run("UPDATE menu SET role = ?, tag = ?, minutes = ?, difficulty = ?, summary_text = ? WHERE menu_id = ?",
                  vals + (mid,))
            c.run("DELETE FROM menu_ingredient WHERE menu_id = ?", (mid,))
            c.run("DELETE FROM menu_step WHERE menu_id = ?", (mid,))
        else:
            mid = c.insert("INSERT INTO menu (menu_name, role, tag, minutes, difficulty, summary_text) VALUES (?, ?, ?, ?, ?, ?)",
                           (m.name,) + vals)
        for ing, qty in m.recipe.items():
            c.run("INSERT INTO menu_ingredient (menu_id, ing_id, qty) VALUES (?, ?, ?)", (mid, ing_ids[ing], float(qty)))
        for i, step in enumerate(meta.get("steps", []), start=1):
            c.run("INSERT INTO menu_step (menu_id, step_no, step_text) VALUES (?, ?, ?)", (mid, i, step[:255]))


def get_ingredient_id(c, name: str):
    row = c.one("SELECT ing_id FROM ingredient WHERE ing_name = ?", (name,))
    return row["ing_id"] if row else None


def count_rows(c, table: str) -> int:
    """테이블의 행 수 (table 은 코드에서만 넘기는 고정 이름이에요)"""
    row = c.one(f"SELECT COUNT(*) AS n FROM {table}")
    return int(row["n"])


# ================================================================ 식단 기록(plan) + 달력(entry)
def insert_plan(c, plan: dict, plan_id=None, created_at=None) -> int:
    cols = "created_at, title, meal, people, day_count, budget, total_cost, payload"
    vals = [created_at or now_text(), plan.get("title", "")[:60], plan.get("meal", "dinner"), int(plan.get("people", 1)),
            int(plan.get("days", 0)), int(plan.get("budget", 0)), int(plan.get("total", 0)),
            json.dumps(plan, ensure_ascii=False)]
    if plan_id is not None:   # 마이그레이션처럼 번호를 그대로 유지해야 할 때
        return_id = int(plan_id)
        c.run(f"INSERT INTO meal_plan (plan_id, {cols}) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", [return_id] + vals)
        return return_id
    return c.insert(f"INSERT INTO meal_plan ({cols}) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", vals)


def _entry_from_row(row: dict) -> dict:
    e = json.loads(row["payload"])
    e["entry_id"] = row["entry_id"]
    e["plan_id"] = row["plan_id"]
    e["date"] = row["meal_date"]
    e["meal"] = row["meal"]
    e["people"] = row["people"]
    return e


def find_entry(c, meal_date: str, meal: str):
    row = c.one("SELECT entry_id, plan_id, meal_date, meal, people, payload FROM meal_entry WHERE meal_date = ? AND meal = ?",
                (meal_date, meal))
    return _entry_from_row(row) if row else None


def get_entry(c, entry_id: int):
    row = c.one("SELECT entry_id, plan_id, meal_date, meal, people, payload FROM meal_entry WHERE entry_id = ?", (entry_id,))
    return _entry_from_row(row) if row else None


def set_entry_menus(c, entry_id: int, menus: list) -> None:
    """menus: [{name, role}] -> entry_menu 표를 새로 채운다"""
    c.run("DELETE FROM entry_menu WHERE entry_id = ?", (entry_id,))
    for i, m in enumerate(menus, start=1):
        c.run("INSERT INTO entry_menu (entry_id, sort_no, menu_name, role) VALUES (?, ?, ?, ?)",
              (entry_id, i, m["name"][:50], m.get("role", "")))


def upsert_entry(c, plan_id, entry: dict) -> tuple:
    """날짜+끼니가 같은 식단이 있으면 바꾸고 없으면 추가한다. 반환: (entry_id, 기존 것을 바꿨는지)"""
    payload = {k: v for k, v in entry.items() if k not in ("entry_id", "plan_id")}
    text = json.dumps(payload, ensure_ascii=False)
    row = c.one("SELECT entry_id FROM meal_entry WHERE meal_date = ? AND meal = ?", (entry["date"], entry["meal"]))
    if row:
        eid = row["entry_id"]
        c.run("UPDATE meal_entry SET plan_id = ?, people = ?, est_cost = ?, payload = ? WHERE entry_id = ?",
              (plan_id, int(entry["people"]), int(entry.get("cost", 0)), text, eid))
        replaced = True
    else:
        eid = c.insert("INSERT INTO meal_entry (plan_id, meal_date, meal, people, est_cost, payload) VALUES (?, ?, ?, ?, ?, ?)",
                       (plan_id, entry["date"], entry["meal"], int(entry["people"]), int(entry.get("cost", 0)), text))
        replaced = False
    set_entry_menus(c, eid, entry.get("menus", []))
    return eid, replaced


def update_entry_payload(c, entry_id: int, entry: dict) -> None:
    payload = {k: v for k, v in entry.items() if k not in ("entry_id", "plan_id")}
    c.run("UPDATE meal_entry SET people = ?, est_cost = ?, payload = ? WHERE entry_id = ?",
          (int(entry["people"]), int(entry.get("cost", 0)), json.dumps(payload, ensure_ascii=False), entry_id))
    set_entry_menus(c, entry_id, entry.get("menus", []))


def save_plan(c, plan: dict) -> tuple:
    """식단을 기록(meal_plan)에 저장하고, 날짜별로 달력(meal_entry)에도 넣는다. 반환: (plan_id, 입력한 일수, 바꾼 건수)"""
    plan_id = insert_plan(c, plan)
    saved = replaced = 0
    for week in plan["weeks"]:
        for day in week["days"]:
            meal = day.get("meal") or plan["meal"]          # 점심·저녁을 함께 담은 식단은 끼니가 날마다 들어 있어요
            entry = dict(day, meal=meal, meal_label=MEAL_KO.get(meal, plan["meal_label"]),
                         people=plan["people"], title=plan["title"])
            _eid, was = upsert_entry(c, plan_id, entry)
            saved += 1
            replaced += 1 if was else 0
    return plan_id, saved, replaced


def entries_between(c, first_day: str, last_day: str) -> dict:
    rows = c.all("SELECT entry_id, plan_id, meal_date, meal, people, payload FROM meal_entry "
                 "WHERE meal_date >= ? AND meal_date <= ? ORDER BY meal_date", (first_day, last_day))
    out = {}
    for r in sorted(rows, key=lambda r: (r["meal_date"], meal_rank(r["meal"]))):
        out.setdefault(r["meal_date"], []).append(_entry_from_row(r))
    return out


def list_plans(c, limit: int = 20) -> list:
    rows = c.all("SELECT plan_id, created_at, payload FROM meal_plan ORDER BY plan_id DESC")
    out = []
    for r in rows[:limit]:
        plan = json.loads(r["payload"])
        plan["plan_id"] = r["plan_id"]
        out.append({"id": r["plan_id"], "created_at": r["created_at"], "plan": plan})
    return out


def get_plan(c, plan_id: int):
    r = c.one("SELECT plan_id, payload FROM meal_plan WHERE plan_id = ?", (plan_id,))
    if not r:
        return None
    plan = json.loads(r["payload"])
    plan["plan_id"] = r["plan_id"]
    return plan


def latest_plan(c):
    rows = list_plans(c, 1)
    return rows[0]["plan"] if rows else None


def delete_entry(c, entry_id: int) -> None:
    """식단 한 끼를 지운다 (연결된 실천 기록, 메뉴 연결을 먼저 정리)"""
    c.run("DELETE FROM entry_menu WHERE entry_id = ?", (entry_id,))
    c.run("DELETE FROM meal_log WHERE entry_id = ?", (entry_id,))
    c.run("UPDATE pref_event SET entry_id = ? WHERE entry_id = ?", (None, entry_id))
    c.run("UPDATE leftover SET source_entry_id = ? WHERE source_entry_id = ?", (None, entry_id))
    c.run("UPDATE leftover SET used_entry_id = ? WHERE used_entry_id = ?", (None, entry_id))
    c.run("DELETE FROM meal_entry WHERE entry_id = ?", (entry_id,))


def entries_for_plan(c, plan_id: int) -> list:
    """한 식단(plan)에서 만들어져 지금 달력에 남아 있는 식단들 (날짜 순)"""
    rows = [r for r in c.all("SELECT entry_id, plan_id, meal_date, meal, people, payload FROM meal_entry")
            if r["plan_id"] == plan_id]
    rows.sort(key=lambda r: (r["meal_date"], meal_rank(r["meal"])))
    return [_entry_from_row(r) for r in rows]


def recent_menu_names(c, since_day: str, until_day: str) -> list:
    """since_day ~ until_day 사이 식단에 들어간 메뉴 이름들 (같은 메뉴가 반복되지 않게 할 때 써요)"""
    ids = [r["entry_id"] for r in c.all("SELECT entry_id FROM meal_entry WHERE meal_date >= ? AND meal_date <= ?",
                                       (since_day, until_day))]
    if not ids:
        return []
    names = []
    for r in c.all("SELECT entry_id, menu_name FROM entry_menu"):
        if r["entry_id"] in set(ids):
            names.append(r["menu_name"])
    return names


# ================================================================ 냉장고(보유 식재료)
FRIDGE_FIELDS = ("item_name", "category", "qty", "unit", "bought_on", "expires_on", "note_text", "state", "ing_id",
                 "storage_place")


def add_fridge(c, item_name: str, qty: float, unit: str, category: str = "", ing_id=None, bought_on=None,
               expires_on=None, note_text: str = "", storage_place=None) -> int:
    t = now_text()
    return c.insert(
        "INSERT INTO fridge_item (ing_id, item_name, category, qty, unit, bought_on, expires_on, note_text, state, created_at, "
        "updated_at, storage_place) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (ing_id, item_name, category, float(qty), unit, bought_on, expires_on, note_text, "active", t, t, storage_place))


def get_fridge(c, item_id: int):
    return c.one("SELECT * FROM fridge_item WHERE item_id = ?", (item_id,))


def list_fridge(c, states=("active",)) -> list:
    rows = c.all("SELECT * FROM fridge_item")
    rows = [r for r in rows if r["state"] in states]
    rows.sort(key=lambda r: (r["expires_on"] or "9999-12-31", r["item_name"], r["item_id"]))
    return rows


def update_fridge(c, item_id: int, **fields) -> None:
    bad = [k for k in fields if k not in FRIDGE_FIELDS]
    if bad:
        raise ValueError(f"고칠 수 없는 항목이에요: {bad}")
    if not fields:
        return
    sets = ", ".join(f"{k} = ?" for k in fields) + ", updated_at = ?"
    c.run(f"UPDATE fridge_item SET {sets} WHERE item_id = ?", list(fields.values()) + [now_text(), item_id])


def add_fridge_log(c, item_id: int, delta: float, reason: str, ref_id=None) -> int:
    return c.insert("INSERT INTO fridge_log (item_id, delta, reason, ref_id, logged_at) VALUES (?, ?, ?, ?, ?)",
                    (item_id, float(delta), reason, ref_id, now_text()))


def list_fridge_logs(c, reason: str, ref_id: int) -> list:
    return c.all("SELECT * FROM fridge_log WHERE reason = ? AND ref_id = ?", (reason, ref_id))


def list_fridge_logs_for_item(c, item_id: int) -> list:
    rows = c.all("SELECT * FROM fridge_log WHERE item_id = ?", (item_id,))
    return sorted(rows, key=lambda r: r["log_id"])


def delete_fridge_logs(c, reason: str, ref_id: int) -> None:
    c.run("DELETE FROM fridge_log WHERE reason = ? AND ref_id = ?", (reason, ref_id))


def delete_fridge(c, item_id: int) -> None:
    """냉장고 재료를 지운다 (재고 변동 기록은 함께 지우고, 구매 기록과의 연결은 끊는다)"""
    c.run("DELETE FROM fridge_log WHERE item_id = ?", (item_id,))
    c.run("UPDATE purchase SET fridge_item_id = ? WHERE fridge_item_id = ?", (None, item_id))
    c.run("DELETE FROM fridge_item WHERE item_id = ?", (item_id,))


# ================================================================ 장보기 + 구매 기록
def list_shopping(c, plan_id=None, week_idx=None) -> list:
    rows = c.all("SELECT * FROM shopping_item")
    rows = [r for r in rows if r["plan_id"] == plan_id and (week_idx is None or r["week_idx"] == week_idx)]
    rows.sort(key=lambda r: (r["week_idx"], r["ing_name"]))
    return rows


def get_shopping(c, shop_id: int):
    return c.one("SELECT * FROM shopping_item WHERE shop_id = ?", (shop_id,))


def upsert_shopping(c, plan_id, week_idx: int, ing_name: str, need_qty: float, buy_qty: float, unit: str, est_price: int) -> int:
    """(식단, 주 차, 재료, 단위)마다 '아직 안 산 줄'은 하나만 둔다 (중복 방지). 이미 산 줄은 기록으로 남기고 건드리지 않는다."""
    rows = [r for r in c.all("SELECT * FROM shopping_item WHERE ing_name = ?", (ing_name,))
            if r["plan_id"] == plan_id and r["week_idx"] == week_idx and r["unit"] == unit and not r["bought"]]
    if rows:
        r = rows[0]
        c.run("UPDATE shopping_item SET need_qty = ?, buy_qty = ?, est_price = ? WHERE shop_id = ?",
              (float(need_qty), float(buy_qty), int(est_price), r["shop_id"]))
        return r["shop_id"]
    return c.insert(
        "INSERT INTO shopping_item (plan_id, week_idx, ing_name, need_qty, buy_qty, unit, est_price, bought, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (plan_id, week_idx, ing_name, float(need_qty), float(buy_qty), unit, int(est_price), 0, now_text()))


def delete_shopping(c, shop_id: int) -> None:
    c.run("UPDATE purchase SET shop_id = ? WHERE shop_id = ?", (None, shop_id))
    c.run("DELETE FROM shopping_item WHERE shop_id = ?", (shop_id,))


def mark_bought(c, shop_id: int, price: int, bought_on: str) -> None:
    c.run("UPDATE shopping_item SET bought = ?, actual_price = ?, bought_on = ? WHERE shop_id = ?", (1, int(price), bought_on, shop_id))


def unmark_bought(c, shop_id: int) -> None:
    c.run("UPDATE shopping_item SET bought = ?, actual_price = ?, bought_on = ? WHERE shop_id = ?", (0, None, None, shop_id))


def add_purchase(c, ing_name: str, qty: float, unit: str, price: int, bought_on: str, shop_id=None,
                 fridge_item_id=None, mall: str = "") -> int:
    return c.insert(
        "INSERT INTO purchase (shop_id, fridge_item_id, ing_name, qty, unit, price, bought_on, mall) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (shop_id, fridge_item_id, ing_name, float(qty), unit, int(price), bought_on, mall))


def list_purchases(c, first_day=None, last_day=None, ing_name=None) -> list:
    rows = c.all("SELECT * FROM purchase")
    if first_day:
        rows = [r for r in rows if r["bought_on"] >= first_day]
    if last_day:
        rows = [r for r in rows if r["bought_on"] <= last_day]
    if ing_name:
        rows = [r for r in rows if r["ing_name"] == ing_name]
    return sorted(rows, key=lambda r: (r["bought_on"], r["purchase_id"]))


def get_purchase_for_shop(c, shop_id: int):
    rows = c.all("SELECT * FROM purchase WHERE shop_id = ?", (shop_id,))
    return rows[0] if rows else None


def update_purchase_price(c, purchase_id: int, price: int) -> None:
    c.run("UPDATE purchase SET price = ? WHERE purchase_id = ?", (int(price), purchase_id))


def update_purchase_fridge(c, purchase_id: int, fridge_item_id) -> None:
    c.run("UPDATE purchase SET fridge_item_id = ? WHERE purchase_id = ?", (fridge_item_id, purchase_id))


def get_purchase(c, purchase_id: int):
    return c.one("SELECT * FROM purchase WHERE purchase_id = ?", (purchase_id,))


def delete_purchase(c, purchase_id: int) -> None:
    c.run("DELETE FROM purchase WHERE purchase_id = ?", (purchase_id,))


# ================================================================ 식단 실천 기록
def get_meal_log(c, entry_id: int):
    return c.one("SELECT * FROM meal_log WHERE entry_id = ?", (entry_id,))


def upsert_meal_log(c, entry_id: int, **fields) -> dict:
    allowed = ("cooked", "eaten", "kind", "actual_menu", "actual_cost", "note_text", "stock_deducted", "cost_manual")
    bad = [k for k in fields if k not in allowed]
    if bad:
        raise ValueError(f"고칠 수 없는 항목이에요: {bad}")
    row = get_meal_log(c, entry_id)
    t = now_text()
    if row is None:
        data = {"cooked": 0, "eaten": 0, "kind": "home", "actual_menu": None, "actual_cost": None, "note_text": "",
                "stock_deducted": 0, "cost_manual": 0}
        data.update(fields)
        c.insert("INSERT INTO meal_log (entry_id, cooked, eaten, kind, actual_menu, actual_cost, note_text, stock_deducted, cost_manual, logged_at, updated_at) "
                 "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                 (entry_id, int(data["cooked"]), int(data["eaten"]), data["kind"], data["actual_menu"], data["actual_cost"],
                  data["note_text"], int(data["stock_deducted"]), int(data["cost_manual"]), t, t))
    elif fields:
        sets = ", ".join(f"{k} = ?" for k in fields) + ", updated_at = ?"
        c.run(f"UPDATE meal_log SET {sets} WHERE entry_id = ?", list(fields.values()) + [t, entry_id])
    return get_meal_log(c, entry_id)


def list_meal_logs(c, entry_ids=None) -> list:
    rows = c.all("SELECT * FROM meal_log")
    if entry_ids is not None:
        keep = set(entry_ids)
        rows = [r for r in rows if r["entry_id"] in keep]
    return rows


# ================================================================ 취향(좋아요/싫어요) 학습 데이터
def get_pref(c, menu_name: str) -> int:
    row = c.one("SELECT liked FROM menu_pref WHERE menu_name = ?", (menu_name,))
    return int(row["liked"]) if row else 0


def set_pref(c, menu_name: str, liked: int) -> None:
    if c.one("SELECT menu_name FROM menu_pref WHERE menu_name = ?", (menu_name,)):
        c.run("UPDATE menu_pref SET liked = ?, updated_at = ? WHERE menu_name = ?", (int(liked), now_text(), menu_name))
    else:
        c.run("INSERT INTO menu_pref (menu_name, liked, updated_at) VALUES (?, ?, ?)", (menu_name, int(liked), now_text()))


def all_prefs(c) -> dict:
    return {r["menu_name"]: int(r["liked"]) for r in c.all("SELECT menu_name, liked FROM menu_pref")}


def add_pref_event(c, menu_name: str, kind: str, entry_id=None) -> int:
    return c.insert("INSERT INTO pref_event (menu_name, kind, entry_id, event_at) VALUES (?, ?, ?, ?)",
                    (menu_name[:50], kind, entry_id, now_text()))


def list_pref_events(c) -> list:
    return c.all("SELECT * FROM pref_event")


def delete_pref_events_for_entry(c, entry_id: int, kinds) -> None:
    for k in kinds:
        c.run("DELETE FROM pref_event WHERE entry_id = ? AND kind = ?", (entry_id, k))


# ================================================================ 남은 음식
def add_leftover(c, item_name: str, kind: str, qty: float, unit: str, stored_on: str, eat_by: str,
                 source_entry_id=None, note_text: str = "") -> int:
    return c.insert(
        "INSERT INTO leftover (item_name, kind, qty, unit, stored_on, eat_by, source_entry_id, used_entry_id, state, note_text, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (item_name, kind, float(qty), unit, stored_on, eat_by, source_entry_id, None, "open", note_text, now_text()))


def list_leftovers(c, states=("open",)) -> list:
    rows = [r for r in c.all("SELECT * FROM leftover") if r["state"] in states]
    return sorted(rows, key=lambda r: (r["eat_by"], r["left_id"]))


def get_leftover(c, left_id: int):
    return c.one("SELECT * FROM leftover WHERE left_id = ?", (left_id,))


def update_leftover(c, left_id: int, **fields) -> None:
    allowed = ("item_name", "qty", "unit", "eat_by", "state", "used_entry_id", "note_text")
    bad = [k for k in fields if k not in allowed]
    if bad:
        raise ValueError(f"고칠 수 없는 항목이에요: {bad}")
    if fields:
        sets = ", ".join(f"{k} = ?" for k in fields)
        c.run(f"UPDATE leftover SET {sets} WHERE left_id = ?", list(fields.values()) + [left_id])


def delete_leftover(c, left_id: int) -> None:
    c.run("DELETE FROM leftover WHERE left_id = ?", (left_id,))


# ================================================================ AI 식단 추천 (ai_menu, ai_run)
def upsert_ai_menu(c, name: str, role: str, tag: str, recipe: dict, info: dict, model: str) -> None:
    """AI 메뉴를 저장한다. 같은 이름이 있으면 그 내용을 새 것으로 바꿔요 (AI 메뉴 표 안에서만)"""
    vals = (role, tag, json.dumps(recipe, ensure_ascii=False), json.dumps(info, ensure_ascii=False), (model or "")[:40])
    if c.one("SELECT ai_menu_id FROM ai_menu WHERE menu_name = ?", (name,)):
        c.run("UPDATE ai_menu SET role = ?, tag = ?, recipe_json = ?, info_json = ?, model_name = ? WHERE menu_name = ?",
              vals + (name,))
    else:
        c.run("INSERT INTO ai_menu (menu_name, role, tag, recipe_json, info_json, model_name, created_at) "
              "VALUES (?, ?, ?, ?, ?, ?, ?)", (name,) + vals + (now_text(),))


def list_ai_menus(c) -> list:
    rows = c.all("SELECT menu_name, role, tag, recipe_json, info_json, model_name FROM ai_menu ORDER BY ai_menu_id")
    out = []
    for r in rows:
        try:
            out.append({"name": r["menu_name"], "role": r["role"], "tag": r["tag"] or "",
                        "recipe": json.loads(r["recipe_json"]), "info": json.loads(r["info_json"] or "{}"),
                        "model": r["model_name"] or ""})
        except ValueError:
            continue
    return out


def add_ai_run(c, run_kind: str, status: str, cache_key: str = "", model: str = "", input_tokens: int = 0,
               output_tokens: int = 0, cost_usd: float = 0.0, attempts: int = 0, error_text: str = "",
               response=None, plan_id=None) -> int:
    return c.insert(
        "INSERT INTO ai_run (run_kind, cache_key, model_name, input_tokens, output_tokens, cost_usd, attempts, status, "
        "error_text, response_json, plan_id, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (run_kind, (cache_key or "")[:64], (model or "")[:40], int(input_tokens), int(output_tokens), float(cost_usd),
         int(attempts), status, error_text or "", json.dumps(response, ensure_ascii=False) if response is not None else "",
         plan_id, now_text()))


def set_ai_run_plan(c, run_id: int, plan_id: int) -> None:
    c.run("UPDATE ai_run SET plan_id = ? WHERE run_id = ?", (int(plan_id), int(run_id)))


def find_ai_cache(c, cache_key: str, since: str):
    """since('YYYY-MM-DD HH:MM:SS') 이후에 같은 조건으로 성공한 응답(JSON)을 돌려준다. 없으면 None"""
    rows = c.all("SELECT response_json, created_at FROM ai_run WHERE cache_key = ? AND status = ? ORDER BY run_id DESC",
                 (cache_key, "ok"))
    for r in rows:
        if (r["created_at"] or "") >= since and r["response_json"]:
            try:
                return json.loads(r["response_json"])
            except ValueError:
                continue
    return None


def list_ai_runs(c) -> list:
    return c.all("SELECT run_id, run_kind, model_name, input_tokens, output_tokens, cost_usd, attempts, status, "
                 "error_text, plan_id, created_at FROM ai_run ORDER BY run_id DESC")


__all__ = [n for n in dir() if not n.startswith("_")]
_ = today_text   # 다른 모듈에서 repo.today_text 로도 쓸 수 있게 남겨 둡니다


# ------------------------------------------------------------------ 기록 초기화 (마이페이지 > 데이터 백업·복원)
# 표끼리 연결(외래키)이 있어서, 가리키는 쪽을 먼저 지우거나 연결을 비운 뒤 지워요. 메뉴·재료·설정·AI 메뉴는 지우지 않아요.
RESET_GROUPS = {
    "meals": ["DELETE FROM purchase", "DELETE FROM shopping_item", "DELETE FROM meal_log", "DELETE FROM entry_menu",
              "UPDATE pref_event SET entry_id = NULL",
              "UPDATE leftover SET source_entry_id = NULL", "UPDATE leftover SET used_entry_id = NULL",
              "DELETE FROM meal_entry", "DELETE FROM meal_plan", "DELETE FROM ai_run"],
    "fridge": ["UPDATE purchase SET fridge_item_id = NULL", "DELETE FROM fridge_log", "DELETE FROM fridge_item",
               "DELETE FROM leftover"],
    "prefs": ["DELETE FROM pref_event", "DELETE FROM menu_pref"],
}
RESET_COUNT_TABLES = {"meals": ["meal_plan", "meal_entry", "shopping_item", "purchase", "ai_run"],
                      "fridge": ["fridge_item", "leftover"], "prefs": ["menu_pref", "pref_event"]}


def reset_records(c, groups) -> None:
    for g in ("meals", "fridge", "prefs"):          # 이 순서여야 연결이 꼬이지 않아요
        if g in groups:
            for sql in RESET_GROUPS[g]:
                c.run(sql)


# ================================================================ 기존 메뉴 레시피 읽기 (읽기 전용, v1)
def menu_recipe(c, name: str):
    """menu·menu_step 표에서 메뉴 하나의 레시피를 읽는다. 없으면 None. (표는 읽기만 하고 고치지 않아요)"""
    row = c.one("SELECT menu_id, minutes, difficulty, summary_text FROM menu WHERE menu_name = ?", (name,))
    if not row:
        return None
    steps = c.all("SELECT step_text FROM menu_step WHERE menu_id = ? ORDER BY step_no", (row["menu_id"],))
    return {"minutes": int(row["minutes"] or 20), "difficulty": int(row["difficulty"] or 2),
            "summary": row["summary_text"] or "", "steps": [r["step_text"] for r in steps]}


def menu_recipe_items(c, name: str):
    """menu·menu_ingredient 표에서 메뉴 하나의 역할·분류·1인분 재료 {재료 이름: 양}. 없으면 None (읽기만 해요)"""
    row = c.one("SELECT menu_id, role, tag FROM menu WHERE menu_name = ?", (name,))
    if not row:
        return None
    items = c.all("SELECT i.ing_name, mi.qty FROM menu_ingredient mi INNER JOIN ingredient i ON mi.ing_id = i.ing_id "
                  "WHERE mi.menu_id = ?", (row["menu_id"],))
    return {"role": row["role"], "tag": row["tag"], "recipe": {x["ing_name"]: float(x["qty"]) for x in items}}
