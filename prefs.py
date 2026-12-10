"""모먹지? 취향 기반 추천 (점수 방식, 머신러닝 없음)

메뉴마다 '취향 점수'를 계산해서 식단 엔진(engine.generate_plan 의 bias)에 넘겨요. 점수를 구성하는 것:
  + 좋아요 표시한 메뉴            + 자주 먹은(조리·식사 완료) 메뉴      + 좋아하는 종류(tag)의 메뉴
  + 유통기한이 임박한 재료를 쓰는 메뉴 (냉장고 활용)
  - 최근에 먹은 메뉴 (반복 방지: 7일 이내는 크게, 14일 이내는 작게)
  제외: 싫어요 메뉴, 제외 재료가 든 메뉴, 사용자가 정한 조리 시간·난이도 상한을 넘는 메뉴
'좋아요/싫어요'(menu_pref)와 '실제로 먹은 기록'(pref_event 의 done)을 따로 저장해 두었기 때문에,
나중에 이 데이터를 그대로 모아 머신러닝 모델(예: 협업 필터링)로 바꿔 끼울 수 있어요.
  -> 바꿔 끼울 곳: bias_map() 한 함수만 같은 모양({메뉴: 점수})으로 돌려주면 돼요.
"""

import datetime as dt

import db
import menu_data
import recipes
import repo
import svc_fridge as fridge
import units
from svc_fridge import use

W_LIKE = 0.35
W_FREQ_EACH, W_FREQ_MAX = 0.06, 0.30
W_TAG_EACH, W_TAG_MAX = 0.04, 0.16
W_EXPIRING_EACH, W_EXPIRING_MAX = 0.05, 0.15
P_RECENT_7, P_RECENT_14 = 0.60, 0.25

_MENUS = {m.name: m for m in menu_data.MENUS}


# ------------------------------------------------------------------ 좋아요 / 싫어요
def get_prefs(c=None) -> dict:
    with use(c) as cc:
        return repo.all_prefs(cc)


def set_like(menu_name: str, value: int, c=None) -> int:
    """value: 1 좋아요 / -1 싫어요 / 0 해제. 학습용 이벤트(like/dislike/clear)도 함께 남겨요."""
    if value not in (-1, 0, 1):
        raise ValueError("취향 값이 올바르지 않아요.")
    with use(c) as cc:
        old = repo.get_pref(cc, menu_name)
        if old == value:
            return value
        repo.set_pref(cc, menu_name, value)
        repo.add_pref_event(cc, menu_name, {1: "like", -1: "dislike", 0: "clear"}[value])
        return value


def toggle_like(menu_name: str, c=None) -> int:
    with use(c) as cc:
        return set_like(menu_name, 0 if repo.get_pref(cc, menu_name) == 1 else 1, cc)


def toggle_dislike(menu_name: str, c=None) -> int:
    with use(c) as cc:
        return set_like(menu_name, 0 if repo.get_pref(cc, menu_name) == -1 else -1, cc)


# ------------------------------------------------------------------ 설정 (조리 시간·난이도 상한)
def get_limits(c=None) -> dict:
    with use(c) as cc:
        return {"max_minutes": repo.get_setting(cc, "pref_max_minutes", None),
                "max_difficulty": repo.get_setting(cc, "pref_max_difficulty", None),
                "use_learning": bool(repo.get_setting(cc, "pref_use_learning", True))}


def save_limits(max_minutes=None, max_difficulty=None, use_learning=True, c=None) -> None:
    with use(c) as cc:
        repo.set_setting(cc, "pref_max_minutes", int(max_minutes) if max_minutes else None)
        repo.set_setting(cc, "pref_max_difficulty", int(max_difficulty) if max_difficulty else None)
        repo.set_setting(cc, "pref_use_learning", bool(use_learning))


def limits_for_engine(c=None) -> dict:
    lim = get_limits(c)
    info = {m.name: (recipes.menu_info(m.name)["minutes"], recipes.menu_info(m.name)["difficulty"]) for m in menu_data.MENUS}
    return {"info": info, "max_minutes": lim["max_minutes"], "max_difficulty": lim["max_difficulty"]}


# ------------------------------------------------------------------ 점수
def profile(today=None, c=None) -> dict:
    """취향 점수에 쓰는 재료: 좋아요/싫어요, 완료 횟수, 종류별 횟수, 최근 먹은 날짜"""
    today = units.parse_date(today) or dt.date.today()
    with use(c) as cc:
        prefs = repo.all_prefs(cc)
        events = repo.list_pref_events(cc)
        done = {}
        for ev in events:
            if ev["kind"] == "done":
                done[ev["menu_name"]] = done.get(ev["menu_name"], 0) + 1
        first = (today - dt.timedelta(days=14)).isoformat()
        entries = repo.entries_between(cc, first, today.isoformat())
        logs = {l["entry_id"]: l for l in repo.list_meal_logs(cc)}
        last_eaten = {}
        for day, es in entries.items():
            for e in es:
                lg = logs.get(e["entry_id"])
                if lg and lg["kind"] in ("skipped", "eatout", "delivery"):
                    continue
                names = [m["name"] for m in e.get("menus", [])]
                if lg and lg["actual_menu"]:
                    names = [n.strip() for n in lg["actual_menu"].replace("/", ",").split(",") if n.strip()]
                for n in names:
                    last_eaten[n] = max(last_eaten.get(n, ""), day)
        expiring = {r["item_name"] for r in fridge.list_items("active", today, cc) if r["status"] in ("soon", "today")}
    tag_count = {}
    for name, v in prefs.items():
        if v == 1 and name in _MENUS:
            tag_count[_MENUS[name].tag] = tag_count.get(_MENUS[name].tag, 0) + 2
    for name, n in done.items():
        if name in _MENUS:
            tag_count[_MENUS[name].tag] = tag_count.get(_MENUS[name].tag, 0) + n
    return {"prefs": prefs, "done": done, "tags": tag_count, "last_eaten": last_eaten, "expiring": expiring, "today": today}


def score_parts(menu_name: str, prof: dict) -> list:
    """한 메뉴의 점수 구성 [(설명, 점수)] - 추천 이유를 보여줄 때도 이 목록을 써요"""
    parts = []
    m = _MENUS.get(menu_name)
    liked = prof["prefs"].get(menu_name, 0)
    if liked == 1:
        parts.append(("좋아요 표시한 메뉴", W_LIKE))
    n = prof["done"].get(menu_name, 0)
    if n:
        parts.append((f"지금까지 {n}번 먹은 메뉴", min(W_FREQ_MAX, W_FREQ_EACH * n)))
    if m is not None and prof["tags"].get(m.tag):
        parts.append(("자주 고르는 종류의 메뉴", min(W_TAG_MAX, W_TAG_EACH * prof["tags"][m.tag])))
    if m is not None:
        n_exp = sum(1 for i in m.recipe if i in prof["expiring"])
        if n_exp:
            parts.append((f"유통기한이 임박한 재료 {n_exp}가지 사용", min(W_EXPIRING_MAX, W_EXPIRING_EACH * n_exp)))
    last = prof["last_eaten"].get(menu_name)
    if last:
        ago = (prof["today"] - units.parse_date(last)).days
        if ago <= 7:
            parts.append((f"{max(ago, 0)}일 전에 먹었어요", -P_RECENT_7))
        elif ago <= 14:
            parts.append((f"{ago}일 전에 먹었어요", -P_RECENT_14))
    return parts


def bias_map(today=None, c=None) -> dict:
    """{메뉴 이름: 취향 점수} - 식단 엔진에 넘기는 값. (머신러닝으로 바꿀 때 이 함수만 교체하면 돼요)"""
    prof = profile(today, c)
    out = {}
    for name in _MENUS:
        total = sum(v for _t, v in score_parts(name, prof))
        if abs(total) > 1e-9:
            out[name] = round(total, 3)
    return out


def reasons(menu_name: str, today=None, c=None) -> list:
    return [t for t, v in score_parts(menu_name, profile(today, c)) if v > 0]


def engine_args(today=None, c=None) -> dict:
    """generate_plan(...) 에 그대로 풀어서 넘기는 취향 인자: bias, banned, limits"""
    with use(c) as cc:
        lim = get_limits(cc)
        prefs = repo.all_prefs(cc)
        banned = [n for n, v in prefs.items() if v == -1]       # 싫어요는 학습 설정과 상관없이 항상 지켜요
        bias = bias_map(today, cc) if lim["use_learning"] else {}
        return {"bias": bias, "banned": banned, "limits": limits_for_engine(cc)}


def known_menus(c=None) -> list:
    """취향 화면 '싫어요에 추가' 목록 (v1): 식단에 나왔던 메뉴 + AI 가 만든 메뉴 + 취향에 표시한 메뉴 (89개 목록을 쓰지 않아요)"""
    names = set(menu_data.AI_MENUS)
    with use(c) as cc:
        names |= set(repo.all_prefs(cc))
        try:
            names |= {r["menu_name"] for r in cc.all("SELECT DISTINCT menu_name FROM entry_menu")}
        except Exception:      # noqa: BLE001  기록을 못 읽어도 화면은 열려요
            pass
    names.discard("밥")
    return sorted(n for n in names if n)
