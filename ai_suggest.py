"""모먹지? AI 메뉴 추천 (홈 '이번 건 어때요?', 냉장고 털기, 남은 음식 활용) — v1, 4단계

흐름: 사용자가 버튼을 누름 -> 냉장고·취향·제외 재료·최근 식단을 모아 AI 에 요청 (규칙: prompts/suggest_system.md)
     -> 파이썬이 검증 (재료 이름·단위·1인분 양, 제외 재료, 싫어요·최근 메뉴, 맵기, 조리 시간·난이도, 냉장고 재료 사용)
     -> 틀린 메뉴만 이유를 붙여 한 번 더 요청 -> 통과한 메뉴만 svc_cook.evaluate 로 재고·부족 재료·포장 단위 구매량·비용 계산
- AI 를 못 쓰거나 실패하면 SuggestError (안내 문구). 89개 메뉴·규칙 엔진으로 대신하지 않아요.
- 추천만으로는 DB 에 메뉴를 저장하지 않아요. 사용자가 '식단에 넣기'를 눌렀을 때 adopt() 가 ai_menu 표에 저장해요.
- 호출 기록·결과 캐시는 ai_run 표 (run_kind = home / cook / left). 같은 조건은 하루 동안 캐시를 써요.
"""

import datetime as dt
import hashlib

import ai_client
import ai_plan
import db
import food_safety
import menu_data
import prefs
import repo
import svc_cook
from ingredients import excluded_hits
from ai_client import AIError

PROMPT = "suggest_system.md"
COUNTS = {"home": 3, "cook": 6}
RECENT_DAYS = 15
CACHE_HOURS = 24


class SuggestError(ValueError):
    """AI 추천을 만들지 못했어요 (안내 문구를 그대로 화면에 보여 줘요)"""


def system_prompt() -> str:
    try:
        return ai_plan._read_prompt(PROMPT)
    except ai_plan.AIPlanError as e:
        raise SuggestError(str(e)) from e


# ---------------------------------------------------------------- 조건 모으기
def context(today=None, people: int = 2, excluded=(), mild: bool = False) -> dict:
    """AI 에 넘길 조건: 냉장고(기한 지난 것 제외), 좋아요·싫어요, 최근·예정 대표 메뉴, 조리 시간·난이도 제한"""
    import store
    import svc_fridge
    today_d = today or dt.date.today()
    fridge, expired = [], []
    for r in svc_fridge.list_items("active", today_d):
        if float(r.get("qty") or 0) <= 0:
            continue
        dl = r.get("days_left")
        if dl is not None and dl < 0:
            expired.append(r["item_name"])
            continue
        when = f", D-{dl}" if dl is not None and dl <= 3 else (f", {dl}일 남음" if dl is not None else "")
        fridge.append(f"{r['item_name']} {float(r['qty']):g}{r.get('unit', '')}{when}")
    p = prefs.get_prefs()
    lim = prefs.get_limits()
    recent = []
    try:
        ents = store.entries_by_date((today_d - dt.timedelta(days=RECENT_DAYS)).isoformat(),
                                     (today_d + dt.timedelta(days=7)).isoformat())
        for day in sorted(ents):
            for e in ents[day]:
                h = ai_plan._entry_head(e)
                if h and h not in recent:
                    recent.append(h)
    except Exception:   # noqa: BLE001  기록을 못 읽어도 추천은 해요 (중복 검사만 약해져요)
        pass
    return {"today": today_d, "people": int(people), "fridge": fridge, "expired": expired,
            "liked": sorted(n for n, v in p.items() if v == 1), "banned": sorted(n for n, v in p.items() if v == -1),
            "recent": recent, "excluded": sorted(set(excluded)), "mild": bool(mild),
            "max_minutes": lim.get("max_minutes"), "max_difficulty": lim.get("max_difficulty")}


def _req(ctx: dict) -> ai_plan.AIRequest:
    """ai_plan 의 메뉴 검사 함수를 그대로 쓰려고 만드는 조건 묶음 (식단을 만들지는 않아요)"""
    d = ctx["today"]
    return ai_plan.AIRequest(start=d, end=d, people=ctx["people"], budget=10 ** 9, exclude=frozenset(ctx["excluded"]),
                             mild=ctx["mild"], banned=tuple(ctx["banned"]), liked=tuple(ctx["liked"]),
                             max_minutes=ctx["max_minutes"], max_difficulty=ctx["max_difficulty"])


def _cond_lines(ctx: dict) -> list:
    lines = ai_plan.conditions(_req(ctx))
    if ctx["recent"]:
        lines.append(f"- 최근에 먹었거나 이미 정해 둔 메뉴 (쓰지 마세요): {', '.join(ctx['recent'][:30])}")
    return lines


def _fridge_text(ctx: dict) -> str:
    out = "[냉장고 재료 (기한 지난 것 제외)]\n" + ("\n".join(f"- {x}" for x in ctx["fridge"]) or "- 없음")
    if ctx["expired"]:
        out += f"\n(기한이 지나 쓰면 안 되는 재료: {', '.join(ctx['expired'])})"
    return out


def menus_prompt(kind: str, ctx: dict) -> str:
    n = COUNTS[kind]
    head = ("[요청 종류] 홈 추천: 오늘 한 끼로 먹기 좋은 메뉴" if kind == "home"
            else "[요청 종류] 냉장고 털기: 냉장고 재료를 최대한 쓰는 메뉴")
    parts = [head, f"- 날짜 {ctx['today'].isoformat()} · {ctx['people']}명 · 메뉴 {n}개 (suggestions 에 {n}개)",
             _fridge_text(ctx)]
    cond = _cond_lines(ctx)
    if cond:
        parts.append("[지켜야 할 조건]\n" + "\n".join(cond))
    return "\n\n".join(parts)


# ---------------------------------------------------------------- 스키마
def menus_schema() -> dict:
    return {"type": "object", "additionalProperties": False, "required": ["suggestions"],
            "properties": {"suggestions": {"type": "array", "items": {
                "type": "object", "additionalProperties": False, "required": ["reason", "menu"],
                "properties": {"reason": {"type": "string"}, "menu": ai_plan._menu_schema()}}}}}


def leftover_schema(ids: list) -> dict:
    return {"type": "object", "additionalProperties": False, "required": ["items"],
            "properties": {"items": {"type": "array", "items": {
                "type": "object", "additionalProperties": False, "required": ["left_id", "keep_as_is", "ideas"],
                "properties": {
                    "left_id": {"type": "integer", "enum": list(ids)},
                    "keep_as_is": {"type": "boolean"},
                    "ideas": {"type": "array", "items": {
                        "type": "object", "additionalProperties": False,
                        "required": ["title", "how", "minutes", "extra_ingredients"],
                        "properties": {
                            "title": {"type": "string"}, "how": {"type": "string"}, "minutes": {"type": "integer"},
                            "extra_ingredients": {"type": "array", "items": {
                                "type": "object", "additionalProperties": False, "required": ["name", "qty", "unit"],
                                "properties": {"name": {"type": "string"}, "qty": {"type": "number"},
                                               "unit": {"type": "string"}}}}}}}}}}}}


# ---------------------------------------------------------------- 공통: 호출·캐시·기록
def _key(kind: str, system: str, prompt: str) -> str:
    return hashlib.sha256(f"{kind}|v1|{system}|{prompt}".encode("utf-8")).hexdigest()[:64]


def _cached(key: str):
    since = (dt.datetime.now() - dt.timedelta(hours=CACHE_HOURS)).strftime("%Y-%m-%d %H:%M:%S")
    try:
        with db.session() as c:
            return repo.find_ai_cache(c, key, since)
    except Exception:   # noqa: BLE001
        return None


def _log(kind: str, status: str, key: str, usage: dict, attempts: int, errors: list, response) -> None:
    try:
        with db.session() as c:
            repo.add_ai_run(c, kind, status, key if status == "ok" else "", usage.get("model", ai_client.model_name()),
                            usage.get("input_tokens", 0), usage.get("output_tokens", 0), usage.get("cost_usd", 0.0),
                            attempts, " / ".join(errors)[:2000], response)
    except Exception:   # noqa: BLE001  기록을 못 남겨도 추천은 보여 줘요
        pass


def _call(system: str, messages: list, schema: dict, usage: dict, max_tokens: int = 12000) -> tuple:
    try:
        data, u, content = ai_client.call_json(system, messages, schema, max_tokens=max_tokens)
    except AIError as e:
        raise SuggestError(f"AI 추천을 받지 못했어요: {e}") from e
    ai_plan._add_usage(usage, u)
    return data, content


def _need_ai() -> None:
    ok, why = ai_client.available()
    if not ok:
        raise SuggestError(f"지금은 AI 를 쓸 수 없어요. {why}")


# ---------------------------------------------------------------- 홈 추천 · 냉장고 털기
def _check_menu(md: dict, errs: list, ctx: dict, kind: str, seen: set, stock) -> list:
    if md is None:
        return errs or ["메뉴 정의가 비었어요"]
    if errs:
        return errs
    req = _req(ctx)
    errs = ai_plan._menu_ok_for_request(md["name"], md["role"], md["recipe"], md["info"]["minutes"],
                                        md["info"]["difficulty"], md["spicy"], req, md["info"]["method"])
    if md["name"] in ctx["recent"]:
        errs.append(f"'{md['name']}': 최근에 먹었거나 이미 정해 둔 메뉴예요")
    if md["name"] in seen:
        errs.append(f"'{md['name']}': 같은 메뉴를 두 번 추천했어요")
    if md["role"] == "side":
        errs.append(f"'{md['name']}': 반찬 말고 한 끼의 중심이 되는 메뉴(일품·주메뉴·국찌개)로 추천해 주세요")
    if expired := sorted(set(md["recipe"]) & set(ctx["expired"])):
        errs.append(f"'{md['name']}': 기한이 지난 재료({', '.join(expired)})를 쓰면 안 돼요")
    if kind == "cook" and not errs:
        for ing, spec in md["info"]["new_ings"].items():
            menu_data.register_ai_ingredient(ing, *spec)
        if not svc_cook.evaluate(md["recipe"], ctx["people"], ctx["today"], stock=stock)["uses"]:
            errs.append(f"'{md['name']}': 냉장고 재료를 하나도 쓰지 않아요")
    return errs


def suggest_menus(kind: str, people: int = 2, excluded=(), mild: bool = False, use_cache: bool = True,
                  today=None) -> dict:
    """반환 {"items": [{"menu": 메뉴 딕셔너리, "reason": str, "calc": svc_cook.evaluate 결과}],
            "usage": {...}, "cached": bool, "errors": [버린 메뉴의 이유]}
    통과한 메뉴가 하나도 없으면 SuggestError"""
    if kind not in COUNTS:
        raise ValueError("추천 종류가 올바르지 않아요.")
    _need_ai()
    ctx = context(today, people, excluded, mild)
    if kind == "cook" and not ctx["fridge"]:
        raise SuggestError("냉장고에 쓸 수 있는 재료가 없어요. 재료를 먼저 등록해 주세요.")
    system = system_prompt()
    prompt = menus_prompt(kind, ctx)
    key = _key(kind, system, prompt)
    stock = svc_cook.stock_snapshot(ctx["today"])
    cached = _cached(key) if use_cache else None
    usage, errors, attempts = {}, [], 0
    if cached is not None:
        picked = cached.get("items", [])
    else:
        messages = [{"role": "user", "content": prompt}]
        picked, seen = [], set()
        for attempt in (1, 2):
            attempts = attempt
            data, content = _call(system, messages, menus_schema(), usage)
            bad = []
            for s in (data or {}).get("suggestions", []) or []:
                md, errs = ai_plan._menu_from_ai(s.get("menu") or {})
                errs = _check_menu(md, errs, ctx, kind, seen, stock)
                if errs:
                    bad.extend(errs)
                    continue
                seen.add(md["name"])
                picked.append({"menu": md, "reason": str(s.get("reason", ""))[:160]})
            errors.extend(bad)
            missing_n = COUNTS[kind] - len(picked)
            if not bad or missing_n <= 0:
                break
            messages = messages + [{"role": "assistant", "content": content},
                                   {"role": "user", "content": (
                                       "아래 메뉴는 조건에 맞지 않아 뺐어요.\n- " + "\n- ".join(bad[:10])
                                       + f"\n\n조건에 맞는 다른 메뉴 {missing_n}개만 suggestions 에 다시 보내 주세요. "
                                       f"이미 고른 메뉴({', '.join(sorted(seen)) or '없음'})와 겹치지 않게요.")}]
        picked = picked[:COUNTS[kind]]
        _log(kind, "ok" if picked else "error", key, usage, attempts, errors, {"items": picked} if picked else None)
    items = []
    for p in picked:
        md = p["menu"]
        for ing, spec in md["info"]["new_ings"].items():       # 가격표에 없는 재료는 'AI 추정 가격'으로 (메모리에만)
            menu_data.register_ai_ingredient(ing, *spec)
        calc = svc_cook.evaluate(md["recipe"], ctx["people"], ctx["today"], ctx["excluded"], stock=stock)
        if calc["excluded_used"] or excluded_hits(md["recipe"], ctx["excluded"], md.get("name", "")):
            continue                                         # 캐시라도 제외 재료가 바뀌었으면 빼요 (메뉴 이름에 든 것도)
        items.append({"menu": md, "reason": p.get("reason", ""), "calc": calc})
    if not items:
        raise SuggestError("AI 가 조건에 맞는 메뉴를 찾지 못했어요. 잠시 뒤 다시 눌러 주세요."
                           + (f" ({errors[-1]})" if errors else ""))
    if kind == "cook":     # 바로 만들 수 있는 것 먼저, 그다음 임박 재료·활용률
        items.sort(key=lambda r: (not r["calc"]["can_make_now"], -len(r["calc"]["expiring_used"]),
                                  -r["calc"]["usage"], r["calc"]["buy_cost"]))
    return {"items": items, "usage": usage, "cached": cached is not None, "errors": errors}


def adopt(md: dict) -> str:
    """추천 메뉴를 식단에 넣기 전에 등록·저장한다 (ai_menu 표). 반환: 메뉴 이름"""
    for ing, spec in md["info"].get("new_ings", {}).items():
        menu_data.register_ai_ingredient(ing, *spec)
    menu_data.register_ai_menu(md)
    with db.session() as c:
        repo.upsert_ai_menu(c, md["name"], md["role"], md["tag"], md["recipe"], dict(md["info"], spicy=md["spicy"]),
                            ai_client.model_name())
    return md["name"]


def add_to_plan(md: dict, entry_id: int = None, day_iso: str = None, meal: str = "dinner", people: int = 2) -> dict:
    """AI 추천 메뉴를 식단에 넣는다 (기존 끼니에 더하거나 새 끼니). 재료·재료비는 기존 계산으로 다시 맞춰요"""
    name = adopt(md)
    return svc_cook.add_to_plan(name, entry_id, day_iso, meal, people)


# ---------------------------------------------------------------- 남은 음식
def leftover_prompt(items: list, ctx: dict) -> str:
    rows = "\n".join(f"- left_id {r['left_id']}: {r['item_name']} {r['qty']:g}{r['unit']} "
                     f"(보관 {r['stored_on']}, 권장 소비 {r['eat_by']}, {r['dday']})" for r in items)
    parts = ["[요청 종류] 남은 음식 활용", f"- 날짜 {ctx['today'].isoformat()} · {ctx['people']}명",
             "[남은 음식]\n" + rows, _fridge_text(ctx)]
    cond = _cond_lines(ctx)
    if cond:
        parts.append("[지켜야 할 조건]\n" + "\n".join(cond))
    return "\n\n".join(parts)


def _idea_extra(idea: dict, ctx: dict, stock) -> tuple:
    """아이디어의 추가 재료 -> (evaluate 결과, 가격표에 없어 계산에서 뺀 재료, 제외 재료)"""
    recipe, unknown = {}, []
    for it in idea.get("extra_ingredients") or []:
        ing = str(it.get("name", "")).strip()
        if not ing or ing.split("(")[0].strip() in ai_plan.PANTRY:
            continue
        try:
            qty = float(it.get("qty"))
        except (TypeError, ValueError):
            continue
        if ing not in menu_data.INGREDIENTS:
            unknown.append(ing)
            continue
        unit, factor, err = ai_plan._ingredient_unit("남은 음식", ing, it, {})
        if err or qty <= 0:
            unknown.append(ing)
            continue
        recipe[ing] = recipe.get(ing, 0) + round(qty * factor, 3)
    calc = svc_cook.evaluate(recipe, 1, ctx["today"], ctx["excluded"], stock=stock)
    return calc, unknown, calc["excluded_used"]


def suggest_leftovers(left_items: list, people: int = 2, excluded=(), mild: bool = False, use_cache: bool = True,
                      today=None) -> dict:
    """남은 음식 활용 아이디어. left_items = svc_left.list_items(("open",)) 의 항목들
    반환 {"items": [{item, safety:[안전 안내], usable, keep_as_is, ideas:[{title, how, minutes, calc, unknown}]}], usage, cached}
    - 기한이 지났거나 조리 후 너무 오래된 음식은 AI 에 보내지 않고 '버리기' 안내만 (food_safety 기준)
    - 안전 안내는 항상 food_safety 표에서 만들어요 (AI 문구가 아니에요)"""
    ctx = context(today, people, excluded, mild)
    out, ask = [], []
    for r in left_items:
        usable = food_safety.usable_for_ai(r)
        out.append({"item": r, "safety": food_safety.notes(r["item_name"], r.get("days_left")), "usable": usable,
                    "keep_as_is": False, "ideas": []})
        if usable:
            ask.append(r)
    if not ask:
        return {"items": out, "usage": {}, "cached": False}
    _need_ai()
    system = system_prompt()
    prompt = leftover_prompt(ask, ctx)
    key = _key("left", system, prompt)
    usage = {}
    data = _cached(key) if use_cache else None
    cached = data is not None
    if data is None:
        data, _content = _call(system, [{"role": "user", "content": prompt}],
                               leftover_schema([r["left_id"] for r in ask]), usage, max_tokens=8000)
        _log("left", "ok", key, usage, 1, [], data)
    stock = svc_cook.stock_snapshot(ctx["today"])
    by_id = {o["item"]["left_id"]: o for o in out}
    for row in (data or {}).get("items", []) or []:
        o = by_id.get(row.get("left_id"))
        if o is None or not o["usable"]:
            continue                       # 기한 지난 음식에 대한 아이디어는 받아도 쓰지 않아요
        o["keep_as_is"] = bool(row.get("keep_as_is"))
        for idea in (row.get("ideas") or [])[:2]:
            text = f"{idea.get('title', '')} {idea.get('how', '')}"
            if not food_safety.idea_is_safe(text):
                continue
            calc, unknown, bad = _idea_extra(idea, ctx, stock)
            if bad:
                continue                   # 제외 재료가 들어간 아이디어는 빼요
            try:
                minutes = max(5, min(120, int(idea.get("minutes", 15))))
            except (TypeError, ValueError):
                minutes = 15
            o["ideas"].append({"title": str(idea.get("title", ""))[:40], "how": str(idea.get("how", ""))[:300],
                               "minutes": minutes, "calc": calc, "unknown": unknown})
    return {"items": out, "usage": usage, "cached": cached}
