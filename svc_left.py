"""모먹지? 남은 음식 관리

- 남은 음식을 등록하면 보관한 날짜와 '권장 소비 기한'(음식 종류별 예상치, 직접 고칠 수 있어요)이 정해져요.
- 남은 음식으로 만들 수 있는 요리 아이디어(kb.LEFTOVER_IDEAS)와, 기한이 급한 순서를 보여줘요.
- 남은 음식을 다음 끼니에 연결하면 그 끼니 식단에 '남은 음식' 으로 표시되고, 식사 완료를 체크하면 '다 먹음'으로 바뀌어요.
  (어느 끼니에서 남았는지: source_entry_id / 어느 끼니에서 먹는지: used_entry_id 로 앞뒤 식단이 이어져요)
상태: open(남아 있음) / planned(다음 끼니에 연결됨) / used(다 먹음) / discarded(버림)
"""

import datetime as dt

import config
import kb
import menu_data
import repo
import units
from db import DatabaseError, today_text
from svc_fridge import use

_MENUS = {m.name: m for m in menu_data.MENUS}


def register(name: str, qty: float = 1, unit: str = "인분", stored_on=None, eat_by=None, source_entry_id=None,
             note: str = "", kind: str = "dish", c=None) -> int:
    name = (name or "").strip()
    if not name:
        raise ValueError("남은 음식 이름을 입력해 주세요.")
    if len(name) > 60:
        raise ValueError("남은 음식 이름은 60자 이내로 입력해 주세요.")
    unit = (unit or "인분").strip()[:10]
    qty = units.q(qty)
    if qty <= 0:
        raise ValueError("수량은 0보다 커야 해요.")
    stored = units.parse_date(stored_on) or dt.date.today()
    if eat_by in (None, ""):
        eat = stored + dt.timedelta(days=kb.leftover_shelf_days(name, config.load().leftover_days))
    else:
        eat = units.parse_date(eat_by)
        if eat is None:
            raise ValueError("소비 기한 형식이 올바르지 않아요. 예) 2026-12-24")
        if eat < stored:
            raise ValueError("소비 기한이 보관일보다 빠를 수 없어요.")
    with use(c) as cc:
        return repo.add_leftover(cc, name, kind, qty, unit, stored.isoformat(), eat.isoformat(), source_entry_id, note[:200])


def _enrich(r: dict, today=None) -> dict:
    st = units.expiry_status(r["eat_by"], today or dt.date.today(), 1)
    out = dict(r)
    out.update({"status": st["code"], "status_label": st["label"], "dday": st["text"], "days_left": st["days_left"]})
    return out


def list_items(states=("open", "planned"), today=None, c=None) -> list:
    with use(c) as cc:
        rows = [_enrich(r, today) for r in repo.list_leftovers(cc, states)]
    return rows


def update(left_id: int, c=None, **fields) -> None:
    with use(c) as cc:
        if repo.get_leftover(cc, left_id) is None:
            raise DatabaseError("이미 삭제된 항목이에요.")
        if "eat_by" in fields and units.parse_date(fields["eat_by"]) is None:
            raise ValueError("소비 기한 형식이 올바르지 않아요.")
        if "qty" in fields:
            fields["qty"] = units.q(fields["qty"])
            if fields["qty"] <= 0:
                raise ValueError("수량은 0보다 커야 해요.")
        repo.update_leftover(cc, left_id, **fields)


def mark_used(left_id: int, c=None) -> None:
    with use(c) as cc:
        repo.update_leftover(cc, left_id, state="used")


def discard(left_id: int, c=None) -> None:
    with use(c) as cc:
        repo.update_leftover(cc, left_id, state="discarded")


def remove(left_id: int, c=None) -> None:
    with use(c) as cc:
        repo.delete_leftover(cc, left_id)


def ideas(item_name: str) -> list:
    """남은 음식 이름으로 찾은 요리 아이디어 [{text, menu}] (menu 는 모먹지 메뉴 이름 또는 None)"""
    out, seen = [], set()
    for kw, rows in kb.LEFTOVER_IDEAS:
        if kw in item_name:
            for text, menu in rows:
                if text not in seen:
                    seen.add(text)
                    out.append({"text": text, "menu": menu if menu in _MENUS else None})
    return out


def recommend(today=None, c=None) -> list:
    """남은 음식(기한 급한 순)마다 활용 아이디어를 붙여서 돌려준다 [{item, ideas}]"""
    items = [r for r in list_items(("open",), today, c)]
    items.sort(key=lambda r: (r["days_left"] if r["days_left"] is not None else 9999, r["left_id"]))
    return [{"item": r, "ideas": ideas(r["item_name"])} for r in items]


# ------------------------------------------------------------------ 앞뒤 식단 연결
def assign(left_id: int, entry_id: int, c=None) -> dict:
    """남은 음식을 다음 끼니에 연결한다 (그 끼니 식단에 '남은 음식' 표시가 붙어요)"""
    with use(c) as cc:
        lo = repo.get_leftover(cc, left_id)
        entry = repo.get_entry(cc, entry_id)
        if lo is None or entry is None:
            raise DatabaseError("남은 음식이나 식단을 찾을 수 없어요.")
        if lo["source_entry_id"] == entry_id:
            raise DatabaseError("남은 음식이 나온 바로 그 끼니에는 연결할 수 없어요.")
        if units.parse_date(entry["date"]) > units.parse_date(lo["eat_by"]):
            raise DatabaseError(f"그 끼니({entry['date']})는 권장 소비 기한({lo['eat_by']})이 지난 뒤예요. 더 이른 끼니를 골라 주세요.")
        _unlink_entry_payload(cc, lo)
        lst = entry.setdefault("leftovers", [])
        lst.append({"left_id": left_id, "name": lo["item_name"], "qty": lo["qty"], "unit": lo["unit"]})
        repo.update_entry_payload(cc, entry_id, entry)
        repo.update_leftover(cc, left_id, used_entry_id=entry_id, state="planned")
        return entry


def unassign(left_id: int, c=None) -> None:
    with use(c) as cc:
        lo = repo.get_leftover(cc, left_id)
        if lo is None:
            return
        _unlink_entry_payload(cc, lo)
        repo.update_leftover(cc, left_id, used_entry_id=None, state="open")


def _unlink_entry_payload(c, lo: dict) -> None:
    if lo["used_entry_id"]:
        e = repo.get_entry(c, lo["used_entry_id"])
        if e is not None:
            e["leftovers"] = [x for x in e.get("leftovers", []) if x.get("left_id") != lo["left_id"]]
            if not e["leftovers"]:
                e.pop("leftovers")
            repo.update_entry_payload(c, e["entry_id"], e)


def on_meal_eaten(entry_id: int, eaten: bool, c=None) -> int:
    """식사 완료 체크가 바뀌면, 그 끼니에 연결해 둔 남은 음식 상태도 함께 바꾼다 (먹음 <-> 연결됨). 바뀐 개수 반환"""
    n = 0
    with use(c) as cc:
        for lo in repo.list_leftovers(cc, ("planned", "used")):
            if lo["used_entry_id"] == entry_id:
                want = "used" if eaten else "planned"
                if lo["state"] != want:
                    repo.update_leftover(cc, lo["left_id"], state=want)
                    n += 1
    return n


def links_for_entry(entry_id: int, c=None) -> dict:
    """한 끼니의 앞뒤 연결: 이 끼니에서 남은 것(생김) / 이 끼니에서 먹기로 한 것(쓰임)"""
    with use(c) as cc:
        rows = repo.list_leftovers(cc, ("open", "planned", "used", "discarded"))
    return {"made": [r for r in rows if r["source_entry_id"] == entry_id],
            "eaten_here": [r for r in rows if r["used_entry_id"] == entry_id]}
