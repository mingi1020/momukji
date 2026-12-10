"""모먹지? 식단 실천 기록 서비스 (조리했는지, 먹었는지, 메뉴를 바꿨는지, 외식·배달·결식, 실제 지출)

'계획'과 '실제'는 따로 저장해요.
  계획 = meal_entry (식단을 만들 때 정해진 메뉴·재료·예상 재료비)  /  실제 = meal_log (사용자가 체크한 결과)
조리 완료를 체크하면 그 끼니에 쓴 재료만큼 냉장고에서 자동으로 줄어들고(유통기한 빠른 것부터),
체크를 풀거나 외식·배달·결식으로 바꾸면 줄였던 재고를 그대로 되돌려요.
"""

from collections import ChainMap

from ingredients import MEAL_KO
import db
import menu_data
import repo
import svc_fridge as fridge
import units
from db import DatabaseError
from engine import day_ingredients
from svc_fridge import use

KINDS = {"home": "집밥", "eatout": "외식", "delivery": "배달", "skipped": "결식"}
# 카탈로그 메뉴를 먼저 찾고, 없으면 AI 추천 메뉴(menu_data.AI_MENUS, 앱 실행 중에 늘어나요)에서 찾아요
_MENU_BY_NAME = ChainMap({m.name: m for m in menu_data.MENUS}, menu_data.AI_MENUS)


def status_of(log) -> dict:
    """한 끼의 상태 표시. 반환: {code, label}"""
    if log is None:
        return {"code": "planned", "label": "예정"}
    kind = log["kind"]
    if kind == "skipped":
        return {"code": "skipped", "label": "결식"}
    if kind == "eatout":
        return {"code": "eatout", "label": "외식"}
    if kind == "delivery":
        return {"code": "delivery", "label": "배달"}
    if log["eaten"]:
        return {"code": "eaten", "label": "식사 완료"}
    if log["cooked"]:
        return {"code": "cooked", "label": "조리 완료"}
    return {"code": "planned", "label": "예정"}


def get(entry_id: int, c=None):
    with use(c) as cc:
        return repo.get_meal_log(cc, entry_id)


def logs_for(entry_ids, c=None) -> dict:
    """{entry_id: 로그} - 달력·주간 화면에서 한 번에 상태를 보여줄 때"""
    with use(c) as cc:
        return {l["entry_id"]: l for l in repo.list_meal_logs(cc, list(entry_ids))}


def parse_actual_menu(text: str):
    """'계란볶음밥, 계란국' -> 카탈로그 메뉴 목록. 모르는 이름이 하나라도 있으면 None"""
    names = [n.strip() for n in (text or "").replace("/", ",").split(",") if n.strip()]
    if not names:
        return None
    menus = [_MENU_BY_NAME.get(n) for n in names]
    return None if any(m is None for m in menus) else menus


def _ingredients_for(entry: dict, log_menu_text) -> tuple:
    """(재료 목록, 메모). 메뉴를 바꿨고 카탈로그 메뉴면 그 메뉴로, 아니면 계획대로. 모르는 메뉴면 (None, 안내)"""
    if log_menu_text:
        menus = parse_actual_menu(log_menu_text)
        if menus is None:
            return None, "직접 입력한 메뉴라서 어떤 재료를 썼는지 몰라 냉장고를 자동으로 줄이지 못했어요. 냉장고에서 직접 고쳐 주세요."
        had_rice = any(i["name"] == "쌀" for i in entry.get("ingredients", []))
        only_one = any(m.role == "one" for m in menus)
        if had_rice and not only_one:
            menus = [menu_data.RICE] + menus
        items, _cost = day_ingredients(menus, entry["people"])
        return items, ""
    return list(entry.get("ingredients", [])), ""


def set_log(entry_id: int, cooked=None, eaten=None, kind=None, actual_menu=None, actual_cost=None,
            note=None, today=None, c=None) -> dict:
    """실천 기록을 저장한다 (None 은 '바꾸지 않음').
    actual_menu="" 는 '메뉴 변경 없음'으로 되돌리기, actual_cost="" 는 금액 지우기(자동 계산으로 되돌림).
    반환: {log, notices:[안내 문구], used_cost}"""
    if kind is not None and kind not in KINDS:
        raise ValueError("식사 종류가 올바르지 않아요.")
    with use(c) as cc:
        entry = repo.get_entry(cc, entry_id)
        if entry is None:
            raise DatabaseError("식단을 찾을 수 없어요. (다른 식단으로 바뀌었을 수 있어요)")
        old = repo.get_meal_log(cc, entry_id)
        o = dict(old) if old else {"cooked": 0, "eaten": 0, "kind": "home", "actual_menu": None, "actual_cost": None,
                                   "note_text": "", "stock_deducted": 0, "cost_manual": 0}
        notices = []
        new_kind = kind or o["kind"]
        new_cooked = o["cooked"] if cooked is None else int(bool(cooked))
        new_eaten = o["eaten"] if eaten is None else int(bool(eaten))
        if kind is not None and kind != o["kind"]:
            if kind in ("eatout", "delivery") and eaten is None:
                new_eaten = 1                                   # 외식·배달은 고르는 순간 먹은 것으로 봐요
            if kind in ("skipped", "eatout", "delivery"):
                new_cooked = 0
            if kind == "skipped":
                new_eaten = 0
        if new_kind != "home":
            new_cooked = 0
        if new_kind == "skipped":
            new_eaten = 0
        menu_text = o["actual_menu"] if actual_menu is None else (actual_menu.strip()[:100] or None)
        fields = {"kind": new_kind, "eaten": new_eaten, "cooked": new_cooked, "actual_menu": menu_text}
        if note is not None:
            fields["note_text"] = note[:200]

        # --- 재고: 조리 체크 켜짐 -> 차감 / 꺼짐(또는 외식 등으로 변경) -> 되돌림 ---
        used_cost = 0
        menu_changed = actual_menu is not None and (actual_menu.strip() or None) != o["actual_menu"]
        if o["stock_deducted"] and (not new_cooked or new_kind != "home" or menu_changed):
            r = fridge.restore_by_ref("cook", entry_id, cc)
            fields["stock_deducted"] = 0
            if r["missing"]:
                notices.append("조리로 줄였던 재료 중 일부는 이미 삭제되어 되돌리지 못했어요.")
            if not o["cost_manual"]:
                fields["actual_cost"] = None
            o["stock_deducted"] = 0
        if new_cooked and new_kind == "home" and not o["stock_deducted"]:
            items, why = _ingredients_for(entry, menu_text)
            if items is None:
                notices.append(why)
            else:
                short = []
                for it in items:
                    res = fridge.consume(it["name"], it["need"], it["unit"], "cook", entry_id, today, cc)
                    used_cost += res["cost"]
                    notices.extend(res["notes"])
                    if res["short"] > units.EPS:
                        short.append(f"{it['name']} {units.fmt_qty(res['short'], it['unit'])}")
                fields["stock_deducted"] = 1
                if short:
                    notices.append("냉장고에 없거나 모자라서 일부만 줄였어요: " + ", ".join(short))
                if used_cost > 0 and not o["cost_manual"] and actual_cost is None:
                    fields["actual_cost"] = used_cost

        # --- 금액 ---
        if actual_cost is not None:
            if actual_cost == "":
                fields["actual_cost"], fields["cost_manual"] = None, 0
                if fields.get("stock_deducted", o["stock_deducted"]) and used_cost:
                    fields["actual_cost"] = used_cost
            else:
                try:
                    val = int(actual_cost)
                except (TypeError, ValueError):
                    raise ValueError("금액은 숫자로 입력해 주세요.")
                if val < 0:
                    raise ValueError("금액은 0원 이상이어야 해요.")
                fields["actual_cost"], fields["cost_manual"] = val, 1
        log = repo.upsert_meal_log(cc, entry_id, **fields)

        # --- 남은 음식 연결 (이 끼니에서 먹기로 한 남은 음식의 상태를 맞춰요) ---
        import svc_left
        svc_left.on_meal_eaten(entry_id, bool(new_eaten and new_kind == "home"), cc)

        # --- 취향 학습 데이터: 끝까지 한 끼(조리 또는 식사)만 'done' 으로 남겨요 ---
        repo.delete_pref_events_for_entry(cc, entry_id, ("done",))
        if new_kind in ("home", "eatout", "delivery") and (new_cooked or new_eaten):
            for name in _event_names(entry, menu_text):
                repo.add_pref_event(cc, name, "done", entry_id)
        return {"log": log, "notices": notices, "used_cost": used_cost}


def _event_names(entry: dict, menu_text) -> list:
    if menu_text:
        return [n.strip() for n in menu_text.replace("/", ",").split(",") if n.strip()]
    return [m["name"] for m in entry.get("menus", [])]


def compare(entry_id: int, c=None) -> dict:
    """계획 vs 실제 (따로 저장된 값을 나란히 보여줄 때)"""
    with use(c) as cc:
        entry = repo.get_entry(cc, entry_id)
        log = repo.get_meal_log(cc, entry_id)
    if entry is None:
        return {}
    planned_menus = [m["name"] for m in entry.get("menus", [])]
    return {"planned_menus": planned_menus, "planned_cost": int(entry.get("cost", 0)),
            "actual_menu": (log or {}).get("actual_menu"), "actual_cost": (log or {}).get("actual_cost"),
            "status": status_of(log)}


def day_summary(day_iso: str, c=None) -> list:
    """그날의 끼니별 상태 [{entry, log, status}]"""
    with use(c) as cc:
        entries = repo.entries_between(cc, day_iso, day_iso).get(day_iso, [])
        logs = {l["entry_id"]: l for l in repo.list_meal_logs(cc, [e["entry_id"] for e in entries])}
    return [{"entry": e, "log": logs.get(e["entry_id"]), "status": status_of(logs.get(e["entry_id"]))} for e in entries]


def add_to_entry(entry_id: int, menu_names: list, c=None) -> dict:
    """기존 끼니에 메뉴를 추가한다 ('냉장고 털기'에서 '식단에 추가'). 재료와 재료비를 새로 계산해요.
    이미 조리가 끝난 끼니에는 추가할 수 없어요(재고가 이미 줄었기 때문). 반환: 바뀐 entry"""
    with use(c) as cc:
        entry = repo.get_entry(cc, entry_id)
        if entry is None:
            raise DatabaseError("식단을 찾을 수 없어요.")
        log = repo.get_meal_log(cc, entry_id)
        if log and (log["stock_deducted"] or log["kind"] != "home"):
            raise DatabaseError("이미 조리했거나 외식·배달로 기록한 끼니에는 메뉴를 추가할 수 없어요.")
        have = [m["name"] for m in entry.get("menus", [])]
        add = [n for n in menu_names if n not in have and n in _MENU_BY_NAME]
        if not add:
            raise ValueError("추가할 메뉴가 없어요. (이미 들어 있거나 없는 메뉴예요)")
        names = have + add
        menus = [_MENU_BY_NAME[n] for n in names if n in _MENU_BY_NAME]
        had_rice = any(i["name"] == "쌀" for i in entry.get("ingredients", []))
        if had_rice:
            menus = [menu_data.RICE] + menus
        items, cost = day_ingredients(menus, entry["people"])
        entry["menus"] = [{"name": m.name, "role": m.role} for m in menus if m.role != "rice"]
        entry["ingredients"], entry["cost"] = items, cost
        repo.update_entry_payload(cc, entry_id, entry)
        return entry


def create_entry(day_iso: str, meal: str, people: int, menu_names: list, title: str = "냉장고 털기", c=None) -> dict:
    """식단이 비어 있는 날짜·끼니에 새 끼니를 만든다 (식단 기록(plan)과는 연결되지 않아요)"""
    if meal not in MEAL_KO:
        raise ValueError("끼니는 아침·점심·저녁 중 하나예요.")
    menus = [_MENU_BY_NAME[n] for n in menu_names if n in _MENU_BY_NAME]
    if not menus:
        raise ValueError("추가할 메뉴가 없어요.")
    if units.parse_date(day_iso) is None:
        raise ValueError("날짜 형식이 올바르지 않아요.")
    with use(c) as cc:
        if repo.find_entry(cc, day_iso, meal):
            raise DatabaseError("그 날짜·끼니에는 이미 식단이 있어요. '기존 식단에 추가'를 써 주세요.")
        use_menus = list(menus)
        if not any(m.role == "one" for m in use_menus):
            use_menus = [menu_data.RICE] + use_menus
        items, cost = day_ingredients(use_menus, people)
        d = units.parse_date(day_iso)
        entry = {"date": day_iso, "label": f"{d.month}/{d.day}", "menus": [{"name": m.name, "role": m.role} for m in menus],
                 "ingredients": items, "cost": cost, "meal": meal, "meal_label": MEAL_KO[meal],
                 "people": int(people), "title": title}
        eid, _ = repo.upsert_entry(cc, None, entry)
        return repo.get_entry(cc, eid)


def scaled_ingredients(entry: dict, people: int) -> tuple:
    """식단 한 끼를 people 명 기준으로 다시 계산한 (재료 목록, 재료비). 식단 자체는 바뀌지 않아요 (레시피 화면의 인원 조절용).
    쌀이 들어 있던 식단이면 밥도 같이 계산해요."""
    names = [m["name"] for m in entry.get("menus", [])]
    menus = [_MENU_BY_NAME[n] for n in names if n in _MENU_BY_NAME]
    if not menus:
        return list(entry.get("ingredients", [])), int(entry.get("cost", 0))
    if any(i["name"] == "쌀" for i in entry.get("ingredients", [])) and not any(m.role == "one" for m in menus):
        menus = [menu_data.RICE] + menus
    return day_ingredients(menus, max(1, int(people)))
