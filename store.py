"""모먹지? 데이터 저장 창구 (기존 함수 이름 그대로 유지하는 호환 계층)

v0.5 까지는 이 파일이 SQLite 를 직접 다뤘어요. 지금은 '창구' 역할만 하고, 실제 저장은
  config.py(설정) -> db.py(연결·백업) -> repo.py(SQL) 를 거쳐 Access(.accdb) 또는 SQLite 에 저장돼요.
app.py 에서 쓰던 함수 이름과 반환 모양은 그대로라서 기존 화면 코드는 바꾸지 않아도 돼요.
새 기능(냉장고, 장보기 구매, 실천 기록 등)은 services.py 에 있어요.
"""

import hashlib
import json
from pathlib import Path

import config
import db
import menu_data
import recipes
import repo
from engine import day_ingredients

_CFG = config.load()
DB_PATH = _CFG.db_path                       # 지금 쓰는 DB 파일 위치 (mogmukji.ini 에서 정해요)
EATOUT_PER_MEAL = _CFG.eatout_per_meal       # 외식 한 끼(1인) 평균 가격 가정 (mogmukji.ini)

_ready = False
STARTUP = {"created": [], "catalog": False, "legacy": None, "backup": None, "error": None}


# ------------------------------------------------------------------ 시작할 때 한 번
def catalog_hash() -> str:
    # v1(AI 전용): 재료 가격표만 맞춰요. menu·menu_ingredient·menu_step 표(기존 레시피·지난 식단 참조)는 건드리지 않아요.
    data = {"ing": menu_data.INGREDIENTS, "menus_frozen": True}
    return hashlib.md5(json.dumps(data, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")).hexdigest()


def sync_catalog_if_needed(force: bool = False) -> bool:
    """재료 가격표가 바뀌었을 때만 ingredient 표를 갱신한다(메뉴·레시피 표는 다시 쓰지 않아요). 갱신했으면 True"""
    h = catalog_hash()
    with db.session() as c:
        if not force and repo.get_info(c, "catalog_hash") == h:
            return False
        repo.sync_catalog(c, menu_data.INGREDIENTS, [], {})     # 메뉴 목록을 비워 넘겨서 메뉴·레시피 표는 그대로 둬요
        repo.set_info(c, "catalog_hash", h)
    return True


def init_db(skip_legacy: bool = False) -> None:
    """표 만들기(없는 것만) -> 재료·메뉴 데이터 맞추기 -> 옛 SQLite 데이터 가져오기 -> 하루 한 번 자동 백업.
    앱이 다시 실행될 때마다 불려도 처음 한 번만 일해요."""
    global _ready
    if _ready:
        return
    D = db.get_db()
    try:
        STARTUP["backup"] = D.auto_backup()        # 변경하기 전에 먼저 백업
        STARTUP["created"] = D.ensure_schema()
        with db.session() as c:
            repo.set_info(c, "schema_version", str(__import__("schema").SCHEMA_VERSION))
        STARTUP["catalog"] = sync_catalog_if_needed()
        try:                                       # AI 추천 메뉴를 다시 등록 (상세 화면·재료 계산용, 실패해도 앱은 켜져요)
            import ai_plan
            STARTUP["ai_menus"] = ai_plan.load_saved_menus()
        except Exception as e:  # noqa: BLE001
            print(f"[모먹지] AI 메뉴를 불러오지 못했어요: {e}")
        if not skip_legacy:
            _import_legacy_once(D)
    except db.DatabaseError as e:
        STARTUP["error"] = str(e)
        raise
    _ready = True


def _import_legacy_once(D) -> None:
    """예전 버전(SQLite, mogmukji.db)에 저장한 식단·설정이 있고 아직 안 가져왔다면 한 번만 가져온다."""
    legacy = Path(D.cfg.legacy_sqlite)
    if not legacy.exists() or legacy.resolve() == Path(D.path).resolve():
        return
    with db.session() as c:
        if repo.get_info(c, "legacy_imported"):
            return
    import migrate_sqlite_to_access as mig
    rep = mig.migrate(legacy, D, log=lambda *_: None)
    STARTUP["legacy"] = rep


def reset_for_tests() -> None:
    global _ready
    _ready = False
    STARTUP.update({"created": [], "catalog": False, "legacy": None, "backup": None, "error": None})


# ------------------------------------------------------------------ 식단 -> 딕셔너리
def plan_to_dict(result) -> dict:
    """엔진 결과(PlanResult)를 화면·저장용 딕셔너리로 바꾼다."""
    weeks = []
    for w in result.weeks:
        days = []
        for p in w.plans:
            ingredients, cost = day_ingredients(p.menus, result.people)
            days.append(
                {
                    "date": p.date.isoformat(),
                    "label": p.label,
                    "meal": p.meal or result.meal,
                    "menus": [{"name": m.name, "role": m.role} for m in p.menus if m.role != "rice"],
                    "ingredients": ingredients,
                    "cost": cost,
                }
            )
        weeks.append(
            {
                "index": w.index,
                "range": w.range_label,
                "budget": w.budget,
                "total": w.total_cost,
                "days": days,
                "shopping": [
                    {"name": i.name, "qty": i.qty_text, "price": i.price, "used": i.used_for,
                     "need": i.need, "unit": i.unit}
                    for i in w.shopping
                ],
            }
        )
    return {
        "title": result.title,
        "start": result.start.isoformat(),     # 식단 기간 (식단 기록에서 기간 안의 모든 날을 보여 줄 때 써요)
        "end": result.end.isoformat(),
        "meal": result.meal,
        "meal_label": result.meal_label,
        "people": result.people,
        "days": result.days,
        "budget": result.budget,
        "total": result.total_cost,
        "remaining": result.remaining,
        "weeks": weeks,
    }


# ------------------------------------------------------------------ 기록 + 달력
def save_plan(plan: dict) -> tuple:
    """식단을 기록에 저장하고, 날짜별로 달력에도 입력한다.
    같은 날짜 + 같은 끼니가 이미 있으면 새 식단으로 바뀐다.
    반환: (plan_id, 달력에 입력한 일수, 기존 식단을 바꾼 건수)"""
    with db.session() as c:
        return repo.save_plan(c, plan)


def entries_by_date(first_day: str, last_day: str) -> dict:
    """first_day ~ last_day (YYYY-MM-DD) 사이의 달력 항목. {날짜: [점심, 저녁 순 항목]}
    항목에는 예전 키(date, label, menus, ingredients, cost, meal, people ...)에 더해 entry_id, plan_id 가 들어 있어요."""
    with db.session() as c:
        return repo.entries_between(c, first_day, last_day)


def list_history(limit: int = 20) -> list:
    with db.session() as c:
        return repo.list_plans(c, limit)


def plan_ids_with_entries() -> set:
    """달력에 끼니가 하나라도 남아 있는 식단표 번호들 (식단 기록에서 빈 예전 식단표를 숨길 때 써요. 읽기만 해요)"""
    with db.session() as c:
        return {r["plan_id"] for r in c.all("SELECT DISTINCT plan_id FROM meal_entry WHERE plan_id IS NOT NULL")}


def latest_plan():
    with db.session() as c:
        return repo.latest_plan(c)


# ------------------------------------------------------------------ 보유 식재료 (냉장고와 같은 데이터)
def list_pantry() -> list:
    """냉장고에 남아 있는(수량이 0보다 큰) 재료 이름 목록"""
    with db.session() as c:
        return sorted({r["item_name"] for r in repo.list_fridge(c) if r["qty"] > 0})


def set_pantry(names: list) -> None:
    """'저장' 버튼으로 선택한 이름 목록에 맞춘다.
    - 목록에 새로 생긴 재료: 냉장고에 포장 1개 분량으로 추가 (수량은 냉장고 화면에서 고칠 수 있어요)
    - 목록에서 빠진 재료: 지우지 않고 '다 씀' 상태로 바꿔요 (기록은 남아요)"""
    names = list(dict.fromkeys(names))
    with db.session() as c:
        active = repo.list_fridge(c)
        have = {r["item_name"] for r in active}
        for r in active:
            if r["item_name"] not in names:
                repo.add_fridge_log(c, r["item_id"], -float(r["qty"]), "manual")
                repo.update_fridge(c, r["item_id"], qty=0, state="depleted")
        for n in names:
            if n in have:
                continue
            info = menu_data.INGREDIENTS.get(n)
            unit, qty, cat = (info[0], info[1], info[3]) if info else ("개", 1, "")
            iid = repo.add_fridge(c, n, qty, unit, cat, repo.get_ingredient_id(c, n), db.today_text(), None, "")
            repo.add_fridge_log(c, iid, qty, "manual")


# ------------------------------------------------------------------ 설정 (제외 재료, 테마, 다크 모드)
def get_setting(key: str, default=None):
    with db.session() as c:
        return repo.get_setting(c, key, default)


def set_setting(key: str, value) -> None:
    with db.session() as c:
        repo.set_setting(c, key, value)


# ------------------------------------------------------------------ 마이페이지 예상 통계 (기존 기능 유지)
def month_stats(year: int, month: int) -> dict:
    """그 달에 달력에 들어 있는 식단 수와, 외식 대비 '예상' 절약 금액.
    절약 금액 = (인원 x 외식 1끼 가격) - 그날 재료비, 마이너스는 0으로 처리
    (실제로 쓴 돈 기준의 통계는 services.py 의 spending_* 함수가 따로 계산해요)"""
    first = f"{year:04d}-{month:02d}-01"
    last = f"{year:04d}-{month:02d}-31"
    count = saved = 0
    for entries in entries_by_date(first, last).values():
        for e in entries:
            count += 1
            saved += max(0, e["people"] * EATOUT_PER_MEAL - int(e.get("cost", 0)))
    return {"count": count, "saved": saved}
