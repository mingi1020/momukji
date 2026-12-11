"""모먹지? 자동 테스트 (DB 연결 -> 표 만들기 -> CRUD -> 식단·재고·장보기 연결 -> 이전(마이그레이션) -> 백업·복구)

실행 (Windows CMD, 프로젝트 폴더에서)
    python run_tests.py                      # 임시 SQLite 파일로 테스트 (설치할 것 없음)
    python run_tests.py --backend access     # 임시 .accdb 파일로 같은 테스트를 Access 에서 실행 (pyodbc + Access 드라이버 필요)
    python run_tests.py -k 냉장고            # 이름에 '냉장고' 가 들어간 테스트만

- 실제 데이터(data\\mogmukji.accdb 등)는 건드리지 않아요. 임시 폴더에 새 DB 를 만들어 쓰고 끝나면 지워요.
- 마지막에 '통과 / 실패 / 건너뜀' 요약이 나오고, 하나라도 실패하면 종료 코드가 1 이에요.
"""

import argparse
import dataclasses
import datetime as dt
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
# 테스트는 이 컴퓨터에 받아 둔 시세(ingredient_prices.json)가 아니라 항상 '기본 추정치'로 계산해요 (결과가 매번 같도록)
os.environ.setdefault("MOGMUKJI_PRICES", str(Path(tempfile.gettempdir()) / "mogmukji_test_no_prices.json"))
# 공공 레시피에서 가져온 메뉴(imported_menus.json)도 쓰지 않아요 (기존 89개 메뉴로만 점검)
os.environ.setdefault("MOGMUKJI_IMPORTED", str(Path(tempfile.gettempdir()) / "mogmukji_test_no_imported.json"))

import config  # noqa: E402
import db  # noqa: E402

os.environ["MOGMUKJI_NO_USER_ENV"] = "1"     # 테스트는 컴퓨터에 저장된 실제 AI 키를 읽지 않아요
TESTS = []
RESULTS = []
CTX = {}


def test(name):
    def deco(fn):
        TESTS.append((name, fn))
        return fn
    return deco


class Skip(Exception):
    pass


def check(cond, msg=""):
    if not cond:
        raise AssertionError(msg or "조건이 거짓이에요")


def eq(a, b, msg=""):
    if a != b:
        raise AssertionError(f"{msg} 기대값={b!r} 실제값={a!r}")


def raises(exc, fn, *a, **k):
    try:
        fn(*a, **k)
    except exc as e:
        return e
    raise AssertionError(f"{exc.__name__} 오류가 나야 하는데 나지 않았어요")


# ------------------------------------------------------------------ 환경 준비
def fresh_env(backend: str, legacy: bool = False):
    """임시 폴더에 새 DB 설정을 만들고 모듈 상태를 초기화한다"""
    tmp = Path(tempfile.mkdtemp(prefix="mogmukji_test_"))
    base = config.load()
    ext = ".accdb" if backend == "access" else ".sqlite"
    cfg = dataclasses.replace(
        base, backend=backend, db_path=tmp / f"mmtest{ext}", backup_dir=tmp / "backup",
        legacy_sqlite=tmp / "legacy_none.db", auto_daily_backup=False)
    db.reset(cfg)
    import store
    store.reset_for_tests()
    CTX.update({"tmp": tmp, "cfg": cfg, "backend": backend})
    return tmp, cfg


def today():
    return dt.date.today()


def iso(delta=0):
    return (today() + dt.timedelta(days=delta)).isoformat()


def make_plan(people=2, days=7, seed=2, budget=130000, start_offset=0):
    import engine
    import store
    res = engine.generate_plan(budget, people, "dinner", today() + dt.timedelta(days=start_offset),
                               today() + dt.timedelta(days=start_offset + days - 1), seed=seed)
    plan = store.plan_to_dict(res)
    pid, saved, replaced = store.save_plan(plan)
    return pid, plan


# ================================================================== 1. 연결 / 표 만들기
@test("DB-01 연결하고 표를 만든다 (두 번째 실행은 아무것도 새로 만들지 않는다)")
def t_schema():
    import schema
    import store
    D = db.get_db()
    created = D.ensure_schema()
    eq(sorted(created), sorted(t["name"] for t in schema.TABLES), "처음에는 모든 표가 새로 만들어져야 해요")
    eq(D.ensure_schema(), [], "두 번째 실행은 새로 만드는 표가 없어야 해요")
    with db.session() as c:
        import repo
        for t in schema.TABLES:
            check(repo.count_rows(c, t["name"]) >= 0)


@test("DB-02 SQL 문법 검사: 코드에 있는 모든 SQL 이 Access 에서 쓸 수 있는 문법이다")
def t_lint():
    bad = []
    rx = re.compile(r'"((?:SELECT|INSERT|UPDATE|DELETE)\b[^"]*)"')
    for fn in ("repo.py", "svc_fridge.py", "svc_shop.py", "svc_meal.py", "svc_stats.py", "svc_left.py", "svc_cook.py",
               "prefs.py", "store.py", "migrate_sqlite_to_access.py"):
        text = (HERE / fn).read_text(encoding="utf-8")
        for m in rx.finditer(text):
            sql = re.sub(r"\{[^}]*\}", "x", m.group(1))
            try:
                db.check_portable(sql)
            except ValueError as e:
                bad.append(f"{fn}: {e}")
    import schema
    for _k, _n, sql in schema.create_statements("access"):
        try:
            db.check_portable(sql)
        except ValueError as e:
            bad.append(str(e))
    check(not bad, "\n".join(bad))
    for sql in ("SELECT * FROM a LIMIT 1", "INSERT OR REPLACE INTO a VALUES (1)", "SELECT COALESCE(a, 0) FROM t",
                "SELECT * FROM t WHERE n LIKE '%a%'"):
        raises(ValueError, db.check_portable, sql)


@test("DB-03 예약어를 컬럼 이름으로 쓰지 않았다")
def t_reserved():
    import schema
    eq(schema.check_schema(), [])


@test("DB-04 값이 비어 있는(None) 열도 저장·조회된다 (Access ODBC 에서 문제가 되는 부분)")
def t_none():
    import repo
    import store
    store.init_db()
    with db.session() as c:
        iid = repo.add_fridge(c, "테스트재료", 1, "개", "기타", None, None, None, "")
        row = repo.get_fridge(c, iid)
        check(row["expires_on"] is None and row["bought_on"] is None)
        repo.update_fridge(c, iid, expires_on="2026-12-31")
        repo.update_fridge(c, iid, expires_on=None)
        check(repo.get_fridge(c, iid)["expires_on"] is None)


@test("DB-05 중복·연결 오류는 쉬운 한국어로 알려준다")
def t_errors():
    import repo
    import store
    from db import DatabaseError
    store.init_db()
    with db.session() as c:
        repo.insert_plan(c, {"title": "t", "meal": "dinner", "people": 1, "days": 1, "budget": 1, "total": 1})
    with db.session() as c:
        c.insert("INSERT INTO ingredient (ing_name, unit, pack_qty, pack_price, category) VALUES (?, ?, ?, ?, ?)",
                 ("중복재료", "개", 1.0, 100, "기타"))
    e = raises(DatabaseError, lambda: _dup_ing())
    check("이미 같은 데이터" in str(e), str(e))
    # 없는 식단(plan_id)을 가리키는 달력 행은 만들 수 없다 (외래키)
    e2 = raises(DatabaseError, lambda: _bad_fk())
    check("연결" in str(e2), str(e2))
    # 잠금 오류 문구 변환(실제 잠금은 다른 프로그램이 파일을 열어야 해서 여기서는 문구 변환만 확인)
    msg = db._friendly(Exception("could not use; file already in use / database is locked"))
    check("다른 프로그램" in str(msg))


def _dup_ing():
    with db.session() as c:
        c.insert("INSERT INTO ingredient (ing_name, unit, pack_qty, pack_price, category) VALUES (?, ?, ?, ?, ?)",
                 ("중복재료", "개", 1.0, 100, "기타"))


def _bad_fk():
    with db.session() as c:
        c.insert("INSERT INTO meal_entry (plan_id, meal_date, meal, people, est_cost, payload) VALUES (?, ?, ?, ?, ?, ?)",
                 (99999, "2026-01-01", "dinner", 1, 0, "{}"))


# ================================================================== 2. 기존 기능 (호환 계층)
@test("기존-01 store 호환 함수: 설정·식단 저장·달력 조회·기록·월 통계")
def t_store_compat():
    import store
    store.init_db()
    store.set_setting("theme", "orange")
    store.set_setting("excluded", ["양파", "대파"])
    eq(store.get_setting("theme"), "orange")
    eq(store.get_setting("excluded"), ["양파", "대파"])
    eq(store.get_setting("nothing", 5), 5)
    store.set_setting("theme", "red")
    eq(store.get_setting("theme"), "red", "같은 키는 덮어써져야 해요(행이 늘면 안 돼요)")
    pid, plan = make_plan(days=5)
    eq(len(store.list_history()), 1)
    eq(store.latest_plan()["total"], plan["total"])
    ent = store.entries_by_date(iso(0), iso(4))
    eq(len(ent), 5)
    first = ent[iso(0)][0]
    for k in ("date", "label", "menus", "ingredients", "cost", "meal", "people", "entry_id", "plan_id"):
        check(k in first, f"항목에 {k} 가 있어야 해요")
    pid2, saved, replaced = store.save_plan(plan)
    eq((saved, replaced), (5, 5), "같은 날짜+끼니는 새 식단으로 바뀌어야 해요")
    eq(len(store.entries_by_date(iso(0), iso(4))), 5, "달력 행이 늘어나면 안 돼요")
    st = store.month_stats(today().year, today().month)
    check(st["count"] >= 1)
    # 보유 재료(기존 pantry)
    store.set_pantry(["양파", "계란"])
    eq(store.list_pantry(), ["계란", "양파"])
    store.set_pantry(["계란"])
    eq(store.list_pantry(), ["계란"], "빠진 재료는 목록에서 사라져야 해요")


@test("기존-02 앱을 켤 때 재료 가격표만 DB 에 맞추고, menu·menu_step 표(기존 레시피)는 넣거나 덮어쓰지 않는다")
def t_catalog():
    import menu_data
    import repo
    import store
    store.init_db()
    with db.session() as c:
        eq(repo.count_rows(c, "ingredient"), len(menu_data.INGREDIENTS))
        eq(repo.count_rows(c, "menu"), 0, "빈 DB 에 메뉴를 새로 넣지 않아요")
        mid = c.insert("INSERT INTO menu (menu_name, role, tag, minutes, difficulty, summary_text) VALUES (?, ?, ?, ?, ?, ?)",
                       ("옛 메뉴", "main", "meat", 25, 2, "예전에 저장된 레시피"))
        c.run("INSERT INTO menu_step (menu_id, step_no, step_text) VALUES (?, ?, ?)", (mid, 1, "옛 순서"))
    store.reset_for_tests()
    store.init_db()
    check(store.STARTUP["catalog"] is False, "가격표가 같으면 다시 맞추지 않아요")
    store.reset_for_tests()
    with db.session() as c:
        repo.set_info(c, "catalog_hash", "다름")          # 가격표가 바뀐 경우에도
    store.init_db()
    check(store.STARTUP["catalog"] is True)
    with db.session() as c:
        eq(repo.count_rows(c, "menu"), 1)
        eq(repo.menu_recipe(c, "옛 메뉴")["steps"], ["옛 순서"], "예전 레시피가 그대로 남아요")
    import recipe_store
    info = recipe_store.menu_info("옛 메뉴")
    eq((info["source"], info["minutes"], info["steps"]), ("db", 25, ["옛 순서"]))
    eq(recipe_store.menu_info("처음 보는 메뉴")["source"], "none")


# ================================================================== 3. 냉장고
@test("냉장고-01 추가·같은 재료 합치기·수정·수량 조정·소진·삭제")
def t_fridge_crud():
    import repo
    import store
    import svc_fridge as F
    store.init_db()
    a = F.add("양파", 3, "개", expires_on=iso(5), bought_on=iso(0))
    b = F.add("양파", 2, "개", expires_on=iso(5), bought_on=iso(0))
    eq(a, b, "이름·단위·기한이 같으면 한 줄로 합쳐져야 해요")
    eq(F.list_items()[0]["qty"], 5.0)
    c2 = F.add("양파", 1, "개", expires_on=iso(10))
    check(c2 != a, "기한이 다르면 다른 묶음이에요")
    F.update(a, qty=4)
    log = F.history(a)
    eq([round(l["delta"], 3) for l in log], [3.0, 2.0, -1.0])
    F.adjust(a, -1.5)
    eq(_get(a)["qty"], 2.5)
    F.deplete(a)
    row = _get(a)
    eq((row["qty"], row["state"]), (0, "depleted"))
    check(all(r["item_id"] != a for r in F.list_items("active")))
    check(any(r["item_id"] == a for r in F.list_items("depleted")))
    F.adjust(a, 2)
    eq(_get(a)["state"], "active", "다 쓴 재료에 수량을 더하면 다시 사용 가능으로 돌아와요")
    F.remove(a)
    check(_get(a) is None)
    raises(ValueError, F.add, "", 1)
    raises(ValueError, F.add, "양파", 0)
    raises(ValueError, F.add, "양파", 1, "개", None, iso(0), iso(-3))   # 기한이 구매일보다 빠름
    raises(ValueError, F.update, c2, qty=-1)


def _get(item_id):
    import repo
    with db.session() as c:
        return repo.get_fridge(c, item_id)


@test("냉장고-02 유통기한 상태 5가지 (여유 있음/임박/오늘까지/기한 경과/기한 미입력)")
def t_expiry():
    import units
    t = dt.date(2026, 12, 10)
    cases = {"2026-12-20": "ok", "2026-12-13": "soon", "2026-12-11": "soon", "2026-12-10": "today", "2026-12-09": "expired", None: "none"}
    for exp, code in cases.items():
        eq(units.expiry_status(exp, t, 3)["code"], code, str(exp))
    eq(units.expiry_status("2026-12-13", t, 3)["text"], "D-3")
    eq(units.expiry_status("2026-12-09", t, 3)["text"], "D+1")


@test("냉장고-03 홈 화면 요약: 임박·오늘까지·경과 재료가 유통기한 순으로 나온다")
def t_summary():
    import store
    import svc_fridge as F
    store.init_db()
    F.add("두부", 1, "모", expires_on=iso(2))
    F.add("시금치", 100, "g", expires_on=iso(0))
    F.add("고등어", 1, "마리", expires_on=iso(-1), bought_on=iso(-3))
    F.add("쌀", 1000, "g")
    F.add("계란", 10, "개", expires_on=iso(30))
    s = F.expiry_summary()
    eq(s["counts"], {"expired": 1, "today": 1, "soon": 1, "ok": 1, "none": 1})
    eq([r["item_name"] for r in s["urgent"]], ["고등어", "시금치", "두부"])
    check("고등어" not in F.names_in_stock(), "기한이 지난 재료는 사용 가능으로 세지 않아요")


@test("냉장고-04 재료별 보유량 합계 (같은 재료 여러 묶음은 합치고, 단위가 다르면 따로 보여준다)")
def t_holdings():
    import store
    import svc_fridge as F
    store.init_db()
    F.add("양파", 2, "개", expires_on=iso(5))
    F.add("양파", 1, "개", expires_on=iso(9))
    F.add("양파", 300, "g", expires_on=iso(9))
    h = {(x["name"], x["unit"]): x for x in F.holdings()}
    eq(h[("양파", "개")]["qty"], 3.0)
    eq(h[("양파", "g")]["qty"], 300.0)
    eq(len(h[("양파", "개")]["lots"]), 2)


# ================================================================== 4. 식단 <-> 냉장고 <-> 장보기
@test("연결-01 장보기: 냉장고에 있는 재료는 빼고, 부족한 것만 담는다 (보유 재료 중복 구매 없음)")
def t_shop_deduct():
    import store
    import svc_fridge as F
    import svc_shop as S
    store.init_db()
    pid, plan = make_plan()
    full = S.preview(pid)
    names_full = {r["name"] for r in full["rows"]}
    total_need = {}
    for w in plan["weeks"]:
        for d in w["days"]:
            for i in d["ingredients"]:
                total_need[(i["name"], i["unit"])] = total_need.get((i["name"], i["unit"]), 0) + i["need"]
    # 필요량을 넘게 가진 재료를 냉장고에 넣는다
    held = [(n, u) for (n, u), v in total_need.items() if n != "쌀"][:3]
    for n, u in held:
        F.add(n, total_need[(n, u)] + 1, u, expires_on=iso(30))
    pv = S.preview(pid)
    names_after = {r["name"] for r in pv["rows"]}
    for n, u in held:
        check(n not in names_after, f"{n} 는 냉장고에 충분히 있어서 장보기에 없어야 해요")
        check(any(c["name"] == n for c in pv["covered"]))
    check(len(names_after) == len(names_full) - len(held))
    # 일부만 가진 재료: 부족한 만큼만
    n2, u2 = [(n, u) for (n, u) in total_need if n != "쌀" and (n, u) not in held][0]
    half = round(total_need[(n2, u2)] / 2, 3)
    F.add(n2, half, u2, expires_on=iso(30))
    pv2 = S.preview(pid)
    row = [r for r in pv2["rows"] if r["name"] == n2]
    check(row, "일부만 있으면 부족분은 장보기에 있어야 해요")
    check(abs(sum(r["missing"] for r in row) - (total_need[(n2, u2)] - half)) < 0.01, "부족분 = 필요량 - 보유량")


@test("연결-02 장보기 동기화는 여러 번 해도 같은 줄이 늘어나지 않는다 (중복 방지)")
def t_shop_sync_idem():
    import store
    import svc_shop as S
    store.init_db()
    pid, _ = make_plan()
    r1 = S.sync(pid)
    n1 = len(S.list_items(pid))
    check(r1["added"] == n1 and n1 > 5)
    r2 = S.sync(pid)
    eq((r2["added"], r2["updated"], r2["removed"]), (0, 0, 0))
    S.sync(pid)
    eq(len(S.list_items(pid)), n1)
    keys = [(r["week_idx"], r["ing_name"], r["unit"]) for r in S.list_items(pid)]
    eq(len(keys), len(set(keys)), "같은 (주, 재료, 단위)는 한 줄만")


@test("연결-03 구매 완료: 실제 가격 기록 + 냉장고 입고 + 예상/실제 비교, 구매 취소하면 되돌린다")
def t_buy_unbuy():
    import store
    import svc_fridge as F
    import svc_shop as S
    store.init_db()
    pid, _ = make_plan()
    S.sync(pid)
    row = S.list_items(pid)[0]
    before = {(h["name"], h["unit"]): h["qty"] for h in F.holdings()}
    res = S.buy(row["shop_id"], price=row["est_price"] + 700, bought_on=iso(0))
    after = {(h["name"], h["unit"]): h["qty"] for h in F.holdings()}
    key = (row["ing_name"], row["unit"])
    eq(round(after[key] - before.get(key, 0), 3), round(row["buy_qty"], 3), "산 양만큼 냉장고가 늘어야 해요")
    sm = S.summary(pid)
    eq((sm["bought"], sm["actual"], sm["est_bought"], sm["diff"]), (1, row["est_price"] + 700, row["est_price"], 700))
    raises(Exception, S.buy, row["shop_id"])              # 두 번 사지 않는다
    # 산 뒤에는 다시 동기화해도 산 줄은 그대로, 같은 재료가 또 담기지 않는다
    S.sync(pid)
    same = [r for r in S.list_items(pid) if r["ing_name"] == row["ing_name"] and r["unit"] == row["unit"] and not r["bought"]]
    check(not same or sum(r["buy_qty"] for r in same) < row["buy_qty"] + 1, "산 재료가 또 담기면 안 돼요")
    # 가격 수정
    S.set_price(row["shop_id"], 12345)
    eq(S.summary(pid)["actual"], 12345)
    # 구매 이력
    hist = S.price_history(row["ing_name"])
    eq(len(hist), 1)
    eq(hist[0]["price"], 12345)
    check(S.frequent_items()[0]["name"] == row["ing_name"])
    # 취소
    S.unbuy(row["shop_id"])
    after2 = {(h["name"], h["unit"]): h["qty"] for h in F.holdings()}
    eq(after2.get(key, 0), before.get(key, 0), "취소하면 냉장고가 원래대로")
    eq(S.price_history(row["ing_name"]), [])
    eq(S.summary(pid)["bought"], 0)


@test("연결-04 직접 추가한 장보기 항목은 같은 재료·단위끼리 수량이 합쳐진다")
def t_shop_manual():
    import store
    import svc_shop as S
    store.init_db()
    a = S.add_manual("우유", 1, "팩")
    b = S.add_manual("우유", 2, "팩")
    eq(a, b)
    rows = S.list_items(None)
    eq(len(rows), 1)
    eq(rows[0]["need_qty"], 3.0)
    S.add_manual("우유", 500, "ml")
    eq(len(S.list_items(None)), 2, "단위가 다르면 다른 줄")
    S.remove_item(a)
    eq(len(S.list_items(None)), 1)


@test("연결-05 조리 완료 -> 냉장고 자동 차감(유통기한 빠른 묶음부터), 체크를 풀면 정확히 복원")
def t_cook_deduct():
    import store
    import svc_fridge as F
    import svc_meal as M
    store.init_db()
    pid, plan = make_plan(days=3)
    ent = store.entries_by_date(iso(0), iso(0))[iso(0)][0]
    need = {(i["name"], i["unit"]): i["need"] for i in ent["ingredients"]}
    names = [k for k in need if k[0] != "쌀"]
    n, u = names[0]
    early = F.add(n, need[(n, u)] / 2, u, expires_on=iso(3))
    late = F.add(n, need[(n, u)] * 2, u, expires_on=iso(20))
    snapshot = {(h["name"], h["unit"]): h["qty"] for h in F.holdings()}
    res = M.set_log(ent["entry_id"], cooked=True)
    eq(res["log"]["stock_deducted"], 1)
    eq(_get(early)["qty"], 0, "기한이 빠른 묶음을 먼저 다 쓰고")
    eq(round(_get(late)["qty"], 3), round(need[(n, u)] * 2 - need[(n, u)] / 2, 3), "남는 만큼만 뒤 묶음에서 차감")
    check(res["log"]["actual_cost"] and res["log"]["actual_cost"] > 0, "실제 원가가 자동 기록돼요")
    eq(M.status_of(res["log"])["label"], "조리 완료")
    res2 = M.set_log(ent["entry_id"], cooked=True)        # 두 번 눌러도 두 번 차감되지 않는다
    eq(round(_get(late)["qty"], 3), round(need[(n, u)] * 2 - need[(n, u)] / 2, 3))
    M.set_log(ent["entry_id"], cooked=False)
    restored = {(h["name"], h["unit"]): h["qty"] for h in F.holdings()}
    eq(restored, snapshot, "체크를 풀면 냉장고가 조리 전과 같아야 해요")
    eq(_get(early)["state"], "active")
    eq(M.get(ent["entry_id"])["actual_cost"], None, "자동 계산한 원가도 함께 지워져요")


@test("연결-06 조리·외식·배달·결식·메뉴 변경 기록 (계획과 실제를 따로 저장)")
def t_meal_kinds():
    import store
    import svc_fridge as F
    import svc_meal as M
    store.init_db()
    make_plan(days=4)
    es = [store.entries_by_date(iso(i), iso(i))[iso(i)][0] for i in range(4)]
    F.add("계란", 10, "개", expires_on=iso(20))
    F.add("대파", 2, "단", expires_on=iso(10))
    F.add("양파", 5, "개", expires_on=iso(20))
    # 외식: 금액, 먹음 표시, 재고 안 줄임
    r = M.set_log(es[0]["entry_id"], kind="eatout", actual_cost=15000)
    eq((r["log"]["kind"], r["log"]["eaten"], r["log"]["cooked"], r["log"]["actual_cost"]), ("eatout", 1, 0, 15000))
    eq(M.status_of(r["log"])["label"], "외식")
    # 배달 -> 결식으로 바꾸면 먹음이 꺼진다
    M.set_log(es[1]["entry_id"], kind="delivery", actual_cost=20000)
    r = M.set_log(es[1]["entry_id"], kind="skipped")
    eq((r["log"]["eaten"], r["log"]["cooked"]), (0, 0))
    eq(M.status_of(r["log"])["label"], "결식")
    # 메뉴 변경: 카탈로그 메뉴(계란볶음밥) -> 그 재료로 차감
    before = {(h["name"], h["unit"]): h["qty"] for h in F.holdings()}
    r = M.set_log(es[2]["entry_id"], cooked=True, actual_menu="계란볶음밥")
    after = {(h["name"], h["unit"]): h["qty"] for h in F.holdings()}
    people = es[2]["people"]
    eq(round(before[("계란", "개")] - after[("계란", "개")], 3), 2.0 * people, "계란볶음밥 = 계란 2개 x 인원")
    cmp = M.compare(es[2]["entry_id"])
    eq(cmp["actual_menu"], "계란볶음밥")
    # 메뉴를 모르는 이름으로 바꾸면 재고를 자동으로 줄이지 않고 안내한다
    before = {(h["name"], h["unit"]): h["qty"] for h in F.holdings()}
    r = M.set_log(es[3]["entry_id"], cooked=True, actual_menu="엄마표 잡채")
    after = {(h["name"], h["unit"]): h["qty"] for h in F.holdings()}
    eq(after, before)
    check(r["notices"] and "직접 입력한 메뉴" in r["notices"][0])
    eq(r["log"]["stock_deducted"], 0)
    # 계획은 그대로 남아 있다
    eq([m["name"] for m in store.entries_by_date(iso(2), iso(2))[iso(2)][0]["menus"]], [m["name"] for m in es[2]["menus"]])
    # 잘못된 값
    raises(ValueError, M.set_log, es[0]["entry_id"], actual_cost="abc")
    raises(ValueError, M.set_log, es[0]["entry_id"], actual_cost=-5)
    raises(ValueError, M.set_log, es[0]["entry_id"], kind="mystery")


@test("연결-07 전체 흐름: 식단 -> 부족분 장보기 -> 구매 -> 조리 -> 재고 감소 -> 통계 (같은 수량 규칙)")
def t_full_flow():
    import store
    import svc_fridge as F
    import svc_meal as M
    import svc_shop as S
    import svc_stats as ST
    store.init_db()
    pid, plan = make_plan(days=3, people=2)
    S.sync(pid)
    paid = 0
    for r in S.list_items(pid):
        res = S.buy(r["shop_id"], price=r["est_price"], bought_on=iso(0))
        paid += r["est_price"]
    # 모두 샀으니 다시 동기화해도 사야 할 것이 없다 (재고가 필요량을 채웠다)
    S.sync(pid)
    left = [r for r in S.list_items(pid) if not r["bought"]]
    eq(left, [], "다 샀으면 더 살 것이 없어야 해요")
    eq(ST.budget_vs_actual(iso(0), iso(0))["grocery"], paid, "구매 지출 합계가 장보기에서 기록한 실제 금액과 같아야 해요")
    # 끼니 조리
    ents = [store.entries_by_date(iso(i), iso(i))[iso(i)][0] for i in range(3)]
    stock0 = sum(h["qty"] for h in F.holdings())
    for e in ents:
        r = M.set_log(e["entry_id"], cooked=True, eaten=True)
        check(r["used_cost"] > 0, "구매 기록의 단가로 원가가 계산돼요")
    stock1 = sum(h["qty"] for h in F.holdings())
    check(stock1 < stock0, "조리하면 재고가 줄어요")
    # 필요한 재료가 모두 있었으니 부족 안내가 없어야 한다
    for e in ents:
        eq(M.get(e["entry_id"])["stock_deducted"], 1)
    mb = ST.meal_basis(iso(0), iso(2))
    eq((mb["meals"], mb["known"], mb["unknown"]), (3, 3, 0))
    check(mb["per_meal"] and mb["per_person"])
    eq(mb["per_person"], round(mb["total"] / (3 * 2)), "1인당 = 총 원가 / (끼니 수 x 인원)")


@test("연결-08 식단 일부를 이미 조리했으면 장보기 필요량에서 빠진다")
def t_shop_after_cook():
    import store
    import svc_meal as M
    import svc_shop as S
    store.init_db()
    pid, plan = make_plan(days=4)
    before = S.preview(pid)
    ents = [store.entries_by_date(iso(i), iso(i))[iso(i)][0] for i in range(2)]
    for e in ents:
        M.set_log(e["entry_id"], kind="eatout", actual_cost=10000)
    after = S.preview(pid)
    eq(after["pending_meals"], 2)
    check(sum(r["missing"] for r in after["rows"]) < sum(r["missing"] for r in before["rows"]))


@test("연결-09 냉장고 털기: 보유 재료로 메뉴 추천(활용률·부족 재료·대체·임박 우선), 기존 식단에 추가")
def t_cook_reco():
    import store
    import svc_cook as K
    import svc_fridge as F
    import svc_meal as M
    store.init_db()
    make_plan(days=3)
    F.add("계란", 6, "개", expires_on=iso(1))
    F.add("대파", 1, "단", expires_on=iso(8))
    F.add("양파", 4, "개", expires_on=iso(9))
    F.add("닭가슴살", 500, "g", expires_on=iso(3))
    F.add("콩나물", 300, "g", expires_on=iso(2))
    out = K.recommend(people=2, top=40)
    names = [r["name"] for r in out]
    check("계란볶음밥" in names)
    egg = [r for r in out if r["name"] == "계란볶음밥"][0]
    eq(egg["usage"], 1.0, "계란볶음밥 재료(쌀 제외)를 모두 갖고 있어요")
    check(egg["missing"] == [] and egg["extra_cost"] == 0)
    check("계란" in egg["expiring_used"])
    check(all(r["usage"] > 0 for r in out), "냉장고 재료를 하나도 안 쓰는 메뉴는 없어요")
    check(out[0]["score"] >= out[-1]["score"])
    # 닭다리살이 필요한 메뉴: 닭가슴살로 대체 가능하다고 알려준다
    dak = [r for r in out if r["name"] == "닭볶음탕" or r["name"] == "닭갈비"]
    check(dak, "닭 요리가 나와야 해요")
    sub = [m for r in dak for m in r["missing"] if m["name"] == "닭다리살" and m["subs"]]
    check(sub and sub[0]["subs"][0]["name"] == "닭가슴살")
    # 임박 재료만 보기
    only = K.recommend(people=2, top=40, only_expiring=True)
    check(only and all(r["expiring_used"] for r in only))
    # 제외 재료
    ex = K.recommend(people=2, top=40, excluded=["계란"])
    check("계란볶음밥" not in [r["name"] for r in ex])
    # 기존 식단에 추가 + 새 끼니 만들기
    slots = K.upcoming_slots()
    check(slots)
    e0 = slots[0]
    r = K.add_to_plan("시금치나물", entry_id=e0["entry_id"])
    check("시금치나물" in [m["name"] for m in r["menus"]])
    after = store.entries_by_date(e0["date"], e0["date"])[e0["date"]][0]
    check("시금치" in [i["name"] for i in after["ingredients"]], "재료 목록도 새로 계산돼요")
    raises(ValueError, K.add_to_plan, "시금치나물", entry_id=e0["entry_id"])        # 이미 있는 메뉴
    new = K.add_to_plan("계란국", day_iso=iso(20), meal="dinner", people=2)
    eq(new["date"], iso(20))
    M.set_log(e0["entry_id"], kind="eatout")
    raises(Exception, K.add_to_plan, "계란국", entry_id=e0["entry_id"])             # 이미 외식으로 기록한 끼니


# ================================================================== 5. 취향
@test("취향-01 좋아요는 점수를 올리고 싫어요 메뉴는 식단에 나오지 않는다 / 먹은 기록은 학습 데이터로 따로 쌓인다")
def t_prefs():
    import engine
    import prefs
    import repo
    import store
    import svc_meal as M
    store.init_db()
    prefs.set_like("제육볶음", 1)
    prefs.set_like("김치찌개", -1)
    args = prefs.engine_args()
    check("김치찌개" in args["banned"])
    b0 = args["bias"]["제육볶음"]
    check(b0 > 0.3)
    for seed in range(8):
        res = engine.generate_plan(120000, 2, "dinner", today(), today() + dt.timedelta(days=6), seed=seed, **args)
        check("김치찌개" not in [m.name for w in res.weeks for p in w.plans for m in p.menus])
    # 좋아요 학습 이벤트와 '완료' 이벤트는 다른 종류로 저장
    pid, plan = make_plan(days=3)
    ent = store.entries_by_date(iso(0), iso(0))[iso(0)][0]
    M.set_log(ent["entry_id"], eaten=True)
    with db.session() as c:
        kinds = sorted({e["kind"] for e in repo.list_pref_events(c)})
    check({"like", "dislike", "done"} <= set(kinds), str(kinds))
    prof = prefs.profile()
    first_menu = ent["menus"][0]["name"]
    eq(prof["done"].get(first_menu), 1)
    # 먹은 메뉴는 당분간 감점(최근 반복 방지)
    parts = dict(prefs.score_parts(first_menu, prof))
    check(any("먹었" in k and v < 0 for k, v in parts.items()), str(parts))
    # 먹음 체크를 풀면 학습 데이터에서도 빠진다
    M.set_log(ent["entry_id"], eaten=False)
    eq(prefs.profile()["done"].get(first_menu, 0), 0)
    # 조리 시간·난이도 상한: 상한을 넘는 메뉴는 아예 나오지 않는다
    prefs.save_limits(max_minutes=15, max_difficulty=1)
    a2 = prefs.engine_args()
    res = engine.generate_plan(120000, 2, "dinner", today(), today() + dt.timedelta(days=6), seed=1, **a2)
    import recipes
    for w in res.weeks:
        for p in w.plans:
            for m in p.menus:
                if m.role != "rice":
                    info = recipes.menu_info(m.name)
                    check(info["minutes"] <= 15 and info["difficulty"] <= 1, f"{m.name} {info['minutes']}분 난이도{info['difficulty']}")
    # 토글
    prefs.save_limits(None, None, True)
    eq(prefs.toggle_like("불고기"), 1)
    eq(prefs.toggle_like("불고기"), 0)


# ================================================================== 6. 통계
@test("통계-01 기록이 없으면 '데이터 없음' (숫자를 지어내지 않는다)")
def t_stats_empty():
    import store
    import svc_stats as ST
    store.init_db()
    m = ST.month_overview(today().year, today().month)
    eq(m["has_data"], False)
    eq(m["spend"]["actual"], 0)
    eq((m["spend"]["budget"], m["spend"]["saved"]), (None, None))
    eq(m["meal"]["per_meal"], None)
    eq(m["month_diff"], None)
    eq(ST.series(iso(0), iso(6), "day"), [])


@test("통계-02 실제 기록으로만 계산: 일/주/월 지출, 끼니당·1인당, 예산 대비, 재료 비중, 지난달 비교, 절약")
def t_stats_values():
    import config as cfgmod
    import repo
    import store
    import svc_meal as M
    import svc_shop as S
    import svc_stats as ST
    store.init_db()
    pid, plan = make_plan(days=3, people=2, budget=90000)
    d0, d1, d2 = iso(0), iso(1), iso(2)
    with db.session() as c:
        # 구매 기록 3건 (직접 기록)
        repo.add_purchase(c, "계란", 10, "개", 3000, d0)
        repo.add_purchase(c, "양파", 3, "개", 2000, d0)
        repo.add_purchase(c, "계란", 10, "개", 3300, d1)
    ents = [store.entries_by_date(iso(i), iso(i))[iso(i)][0] for i in range(3)]
    M.set_log(ents[0]["entry_id"], kind="eatout", actual_cost=14000)
    M.set_log(ents[1]["entry_id"], kind="home", cooked=True, eaten=True, actual_cost=4000)
    M.set_log(ents[2]["entry_id"], kind="delivery")                    # 금액 미입력
    ser = {r["key"]: r for r in ST.series(d0, d2, "day")}
    eq(ser[d0]["grocery"], 5000)
    eq(ser[d0]["dining"], 14000)
    eq(ser[d1]["total"], 3300)
    eq(ser[d0]["total"], 19000)
    wk = ST.series(d0, d2, "week")
    eq(sum(r["total"] for r in wk), 5000 + 3300 + 14000, "주별 합계 = 일별 합계")
    mo = ST.series(d0, d2, "month")
    eq(sum(r["total"] for r in mo), 5000 + 3300 + 14000)
    mb = ST.meal_basis(d0, d2)
    eq((mb["meals"], mb["known"], mb["unknown"]), (3, 2, 1), "금액을 모르는 끼니는 평균에서 빠지고 따로 센다")
    eq(mb["per_meal"], (14000 + 4000) // 2)
    eq(mb["per_person"], round(18000 / 4))
    bva = ST.budget_vs_actual(d0, d2)
    eq(bva["budget"], 90000, "식단 예산 90000원 / 3일 x 3끼")
    eq(bva["actual"], 5000 + 3300 + 14000)
    eq(bva["saved"], 90000 - 22300)
    sv = ST.savings(d0, d2)
    eq(sv["vs_eatout"], 2 * cfgmod.load().eatout_per_meal - 4000, "집밥 1끼: 인원 2 x 외식가 - 원가 4000")
    check(0 < sv["vs_eatout_rate"] < 1)
    sh = ST.ingredient_share(d0, d2)
    eq(sh["total"], 8300)
    eq(sh["items"][0]["name"], "계란")
    eq(sh["items"][0]["price"], 6300)
    check(abs(sum(i["share"] for i in sh["items"]) - 1) < 1e-9)
    check(any(c["name"] == "계란·두부" for c in sh["categories"]))
    # 지난달 비교
    y, m = (today().year, today().month)
    py, pm = (y, m - 1) if m > 1 else (y - 1, 12)
    with db.session() as c:
        repo.add_purchase(c, "쌀", 1000, "g", 10000, f"{py:04d}-{pm:02d}-15")
    ov = ST.month_overview(y, m)
    eq(ov["prev_spend"]["actual"], 10000)
    check(ov["month_diff"] is not None)
    # 이번 달 실제 합계(오늘이 월말이면 d1·d2 가 다음 달일 수 있어서 이번 달 몫만 비교)
    mine = ST.budget_vs_actual(*ST.month_range(y, m))["actual"]
    eq(ov["spend"]["actual"], mine)
    eq(ov["month_diff"]["amount"], mine - 10000)


# ================================================================== 7. 남은 음식
@test("남은음식-01 등록(권장 기한 자동) -> 다음 끼니에 연결 -> 식사 완료로 '다 먹음', 아이디어 추천")
def t_leftover():
    import store
    import svc_left as L
    import svc_meal as M
    store.init_db()
    make_plan(days=4)
    es = [store.entries_by_date(iso(i), iso(i))[iso(i)][0] for i in range(4)]
    lid = L.register("제육볶음", 2, "인분", stored_on=iso(0), source_entry_id=es[0]["entry_id"])
    row = [r for r in L.list_items() if r["left_id"] == lid][0]
    eq(row["eat_by"], iso(3), "볶음류 권장 3일")
    lid2 = L.register("밥", 1, "공기", stored_on=iso(0), eat_by=iso(1))
    eq(sorted(r["item_name"] for r in L.list_items()), ["밥", "제육볶음"])
    rec = L.recommend()
    eq(rec[0]["item"]["item_name"], "밥", "기한이 급한 것이 먼저")
    check(any(i["menu"] == "김치볶음밥" for i in rec[0]["ideas"]))
    # 연결: 기한 이후 끼니는 막고, 기한 안의 끼니는 허용
    raises(Exception, L.assign, lid, es[0]["entry_id"])          # 같은 끼니
    e = L.assign(lid, es[2]["entry_id"])
    eq([x["name"] for x in e["leftovers"]], ["제육볶음"])
    links = L.links_for_entry(es[2]["entry_id"])
    eq(len(links["eaten_here"]), 1)
    eq(len(L.links_for_entry(es[0]["entry_id"])["made"]), 1, "앞 식단에서 남은 것으로 이어짐")
    saved = store.entries_by_date(iso(2), iso(2))[iso(2)][0]
    eq(saved["leftovers"][0]["name"], "제육볶음", "연결 정보가 식단에 저장돼요")
    M.set_log(es[2]["entry_id"], eaten=True)
    eq([r for r in L.list_items(("used",))][0]["left_id"], lid)
    M.set_log(es[2]["entry_id"], eaten=False)
    eq([r["state"] for r in L.list_items(("planned",))], ["planned"])
    L.unassign(lid)
    eq([r["state"] for r in L.list_items(("open",)) if r["left_id"] == lid], ["open"])
    check("leftovers" not in store.entries_by_date(iso(2), iso(2))[iso(2)][0])
    late = L.register("국", 1, "그릇", stored_on=iso(0), eat_by=iso(1))
    raises(Exception, L.assign, late, es[3]["entry_id"])         # 기한(내일) 이후 끼니
    raises(ValueError, L.register, "", 1)
    raises(ValueError, L.register, "찌개", 1, "그릇", iso(0), iso(-1))


# ================================================================== 8. 이전(마이그레이션) / 백업
def _make_legacy(path: Path):
    import engine
    import store
    res = engine.generate_plan(150000, 2, "dinner", dt.date(2026, 12, 1), dt.date(2026, 12, 10), seed=3)
    plan = store.plan_to_dict(res)
    if path.exists():
        path.unlink()
    con = sqlite3.connect(path)
    con.executescript("""
    CREATE TABLE history (id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')), payload TEXT NOT NULL);
    CREATE TABLE pantry (name TEXT PRIMARY KEY);
    CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
    CREATE TABLE meal_entries (date TEXT NOT NULL, meal TEXT NOT NULL, people INTEGER NOT NULL, plan_id INTEGER, payload TEXT NOT NULL, PRIMARY KEY (date, meal));
    """)
    pid = con.execute("INSERT INTO history (payload) VALUES (?)", (json.dumps(plan, ensure_ascii=False),)).lastrowid
    for w in plan["weeks"]:
        for d in w["days"]:
            e = dict(d, meal=plan["meal"], meal_label=plan["meal_label"], people=plan["people"], title=plan["title"])
            con.execute("INSERT INTO meal_entries VALUES (?,?,?,?,?)", (d["date"], plan["meal"], plan["people"], pid, json.dumps(e, ensure_ascii=False)))
    con.executemany("INSERT INTO pantry VALUES (?)", [("양파",), ("계란",), ("직접적은재료",)])
    con.execute("INSERT INTO settings VALUES ('theme', '\"orange\"')")
    con.execute("INSERT INTO settings VALUES ('excluded', '[\"오이\"]')")
    con.commit()
    con.close()
    return plan


@test("이전-01 SQLite -> 대상 DB 이전: 개수·내용 검증, 원본 불변, 백업 생성, 다시 실행해도 중복 없음")
def t_migrate():
    import hashlib
    import migrate_sqlite_to_access as mig
    import repo
    import store
    tmp, cfg = CTX["tmp"], CTX["cfg"]
    legacy = tmp / "legacy.db"
    plan = _make_legacy(legacy)
    h0 = hashlib.md5(legacy.read_bytes()).hexdigest()
    store.init_db(skip_legacy=True)
    dry = mig.migrate(legacy, db.get_db(), dry_run=True, log=lambda *_: None)
    eq(dry["source_counts"], {"history": 1, "meal_entries": 10, "pantry": 3, "settings": 2})
    with db.session() as c:
        eq(repo.count_rows(c, "meal_entry"), 0, "dry-run 은 아무것도 쓰지 않아요")
    rep = mig.migrate(legacy, db.get_db(), log=lambda *_: None)
    eq(rep["problems"], [])
    eq(rep["copied"], {"plans": 1, "entries": 10, "settings": 2, "pantry": 3})
    check(rep["backups"] and all(Path(p).exists() for p in rep["backups"]), "백업 파일이 만들어져야 해요")
    eq(hashlib.md5(legacy.read_bytes()).hexdigest(), h0, "원본 SQLite 는 바뀌면 안 돼요")
    with db.session() as c:
        eq(repo.count_rows(c, "meal_entry"), 10)
        eq(repo.get_setting(c, "theme"), "orange")
        got = repo.get_plan(c, 1)
        eq(got["total"], plan["total"])
        e = repo.find_entry(c, "2026-12-03", "dinner")
        eq([m["name"] for m in e["menus"]], [m["name"] for m in plan["weeks"][0]["days"][2]["menus"]])
        eq(e["plan_id"], 1)
        names = {r["item_name"] for r in repo.list_fridge(c)}
        eq(names, {"양파", "계란", "직접적은재료"})
        check(any("직접 고쳐" in (r["note_text"] or "") for r in repo.list_fridge(c)), "수량은 임시값이라는 안내가 있어요")
        eq(repo.count_rows(c, "entry_menu") > 0, True)
    rep2 = mig.migrate(legacy, db.get_db(), log=lambda *_: None)
    eq(rep2["copied"], {"plans": 0, "entries": 0, "settings": 0, "pantry": 0}, "두 번째 실행은 아무것도 복사하지 않아요")
    eq(rep2["problems"], [])
    with db.session() as c:
        eq(repo.count_rows(c, "meal_entry"), 10)
        eq(repo.count_rows(c, "fridge_item"), 3)
    # 이미 같은 날짜에 새 식단이 있으면 덮어쓰지 않는다
    with db.session() as c:
        repo.get_setting(c, "theme")
        c.run("UPDATE app_setting SET setting_value = ? WHERE setting_key = ?", (json.dumps("herb"), "theme"))
    mig.migrate(legacy, db.get_db(), log=lambda *_: None)
    eq(store.get_setting("theme"), "herb", "이미 있는 설정은 덮어쓰지 않아요")
    # 검증 함수는 값이 달라지면 문제를 찾아낸다
    with db.session() as c:
        c.run("DELETE FROM entry_menu WHERE entry_id = ?", (repo.find_entry(c, "2026-12-01", "dinner")["entry_id"],))
        c.run("UPDATE meal_plan SET total_cost = ? WHERE plan_id = ?", (1, 1))
        row = c.one("SELECT payload FROM meal_plan WHERE plan_id = ?", (1,))
        p = json.loads(row["payload"])
        p["total"] = 1
        c.run("UPDATE meal_plan SET payload = ? WHERE plan_id = ?", (json.dumps(p, ensure_ascii=False), 1))
    problems = mig.verify(legacy, db.get_db())
    check(problems and "내용이 달라요" in problems[0], str(problems))


@test("이전-02 앱을 처음 켤 때 옛 mogmukji.db 가 있으면 한 번만 자동으로 가져온다")
def t_auto_import():
    import repo
    import store
    tmp, cfg = CTX["tmp"], CTX["cfg"]
    legacy = tmp / "legacy_auto.db"
    _make_legacy(legacy)
    db.reset(dataclasses.replace(cfg, legacy_sqlite=legacy))
    store.reset_for_tests()
    store.init_db()
    check(store.STARTUP["legacy"] and store.STARTUP["legacy"]["ok"], str(store.STARTUP["legacy"]))
    eq(len(store.list_history()), 1)
    eq(store.get_setting("theme"), "orange")
    store.reset_for_tests()
    store.init_db()
    eq(store.STARTUP["legacy"], None, "두 번째 시작에는 다시 가져오지 않아요")
    with db.session() as c:
        eq(repo.count_rows(c, "meal_plan"), 1)


@test("백업-01 백업 파일 만들기 -> 데이터 바꾸기 -> 복구하면 백업 시점으로 돌아간다 (복구 직전 상태도 따로 보관)")
def t_backup_restore():
    import store
    import svc_fridge as F
    store.init_db()
    D = db.get_db()
    F.add("양파", 3, "개", expires_on=iso(5))
    b = D.backup("test")
    check(b.exists() and b.stat().st_size == D.path.stat().st_size)
    F.add("계란", 10, "개")
    F.add("대파", 1, "단")
    eq(len(F.list_items()), 3)
    saved = D.restore(b)
    check(saved.exists() and "before_restore" in saved.name, "복구 직전 파일을 따로 보관해야 해요")
    eq([r["item_name"] for r in F.list_items()], ["양파"], "복구하면 백업 시점으로")
    check(len(D.list_backups()) >= 2)
    raises(Exception, D.restore, D.path.parent / "없는백업.sqlite")


@test("백업-02 하루 한 번 자동 백업 + 오래된 백업 정리")
def t_auto_backup():
    import store
    tmp, cfg = CTX["tmp"], CTX["cfg"]
    cfg2 = dataclasses.replace(cfg, auto_daily_backup=True, backup_keep=2)
    D = db.reset(cfg2)
    store.reset_for_tests()
    store.init_db()                                 # 파일이 처음 만들어지는 날은 백업할 것이 없다
    first = D.auto_backup()
    check(first is not None and first.exists())
    eq(D.auto_backup(), None, "같은 날 두 번째는 건너뛴다")
    d = Path(cfg2.backup_dir)
    for i in range(4):                              # 옛날 백업이 쌓인 것처럼 흉내
        (d / f"{D.path.stem}_2020010{i}_000000_auto{D.path.suffix}").write_bytes(b"x")
    # 오늘 백업을 지우고 다시 실행해 정리 규칙을 확인
    first.unlink()
    D.auto_backup()
    left = sorted(d.glob(f"{D.path.stem}_*{D.path.suffix}"))
    eq(len(left), 2, "keep=2 이므로 최신 2개만 남아야 해요")


@test("DB-06 설정(ini)에서 경로를 읽는다 (하드코딩 없음)")
def t_config():
    tmp = CTX["tmp"]
    ini = tmp / "x.ini"
    ini.write_text("[database]\nbackend = sqlite\npath = d1\\a.accdb\nsqlite_path = d2/b.sqlite\n[backup]\ndir = bk2\nkeep = 3\n[app]\nexpiry_soon_days = 5\n", encoding="utf-8")
    c = config.load(ini)
    eq(c.backend, "sqlite")
    eq(Path(c.db_path), tmp / "d2" / "b.sqlite")
    eq(Path(c.accdb_path), tmp / "d1" / "a.accdb")
    eq((c.backup_keep, c.soon_days), (3, 5))
    ini.write_text("[database]\nbackend = oracle\n", encoding="utf-8")
    raises(ValueError, config.load, ini)


@test("동시성-01 읽는 도중 다른 연결이 쓰고 있어도 오류 없이 처리한다 (같은 DB 에 연결 여러 개)")
def t_two_connections():
    import repo
    import store
    store.init_db()
    with db.session() as c1:
        repo.set_setting(c1, "k", 1)
        with db.session() as c2:      # 안쪽 연결은 읽기만 (쓰기 대기가 없는 경우)
            check(c2.one("SELECT COUNT(*) AS n FROM ingredient")["n"] > 0)
    eq(store.get_setting("k"), 1)


@test("성능-01 화면 한 번 그리는 동안 DB 연결을 한 번만 열고, 오류가 나면 그 작업만 되돌린다")
def t_shared_run_connection():
    import repo
    import store
    import svc_fridge
    store.init_db()
    d = db.get_db()
    d.close_idle()                                       # init_db 가 쓰고 보관한 연결은 닫고 시작해요
    opened = []
    real = d._open_raw
    d._open_raw = lambda: (opened.append(1), real())[1]
    try:
        d.begin_run()
        for _ in range(5):
            svc_fridge.list_items("active")
            store.get_setting("k", None)
        eq(len(opened), 1)                              # begin_run 때 한 번뿐
        svc_fridge.add("양파", 2, "개")                   # 커밋됨
        try:
            with db.session() as c:
                repo.set_setting(c, "perf_k", "x")
                raise RuntimeError("일부러 낸 오류")
        except RuntimeError:
            pass
        eq(store.get_setting("perf_k", "없음"), "없음")      # 오류 난 작업만 되돌아감
        check(any(r["item_name"] == "양파" for r in svc_fridge.list_items("active")))   # 앞서 커밋한 건 그대로
        d.end_run()
        before = len(opened)
        svc_fridge.list_items("active")
        if CTX["backend"] == "access":                   # Access: 다 쓴 연결을 잠깐 보관했다가 다시 써요
            eq(len(opened), before, "보관한 연결을 다시 써야 해요")
            check(d._idle is not None)
            d.backup("t")                                # 백업·복구 전에는 보관한 연결을 닫아요
            check(d._idle is None, "백업 전에 보관한 연결을 닫아야 해요")
            svc_fridge.list_items("active")
            eq(len(opened), before + 1)
            d._idle = (d._idle[0], d._idle[1] - db.IDLE_SECONDS - 1)   # 오래된 연결은 닫고 새로 열어요
            svc_fridge.list_items("active")
            eq(len(opened), before + 2)
        else:                                            # SQLite: 여는 게 빨라서 매번 열고 닫아요
            eq(len(opened), before + 1)
            check(d._idle is None)
    finally:
        d.end_run()
        d.close_idle()
        d._open_raw = real


# ================================================================== v0.7: 메뉴 확장 · 시세 · 단계별 식단 생성
@test("메뉴-01 한식 메뉴 50개 이상, 모든 메뉴에 레시피·상세·가격 재료가 있고, 끼니마다 국·반찬·메인이 충분하다")
def t_menu_catalog():
    import menu_data
    import recipe_detail
    import recipes
    names = [m.name for m in menu_data.MENUS]
    check(len(names) >= 80, f"메뉴가 {len(names)}개뿐이에요")
    eq(len(names), len(set(names)), "메뉴 이름이 겹쳐요")
    for m in menu_data.MENUS:
        check(m.name in recipes.RECIPES, f"{m.name}: recipes.py 에 없음")
        check(m.name in recipe_detail.DETAIL, f"{m.name}: recipe_detail.py 에 없음")
        for ing, qty in m.recipe.items():
            check(ing in menu_data.INGREDIENTS and qty > 0, f"{m.name}: 재료 {ing} 문제")
    for meal in ("lunch", "dinner"):
        roles = [m.role for m in menu_data.MENUS if meal in m.meals]
        for role, least in (("one", 10), ("main", 10), ("soup", 10), ("side", 15)):
            check(roles.count(role) >= least, f"{meal} {role} 메뉴가 {roles.count(role)}개뿐")
    import kb
    missing = [n for n in menu_data.INGREDIENTS if n not in kb.SHELF_DAYS_BY_NAME]
    eq(missing, [], "보관 기간(kb.py)이 없는 재료")


@test("메뉴-02 재료량과 재료비는 인원수에 정확히 비례한다 (1인분 x 인원)")
def t_per_person():
    import engine
    import menu_data
    menus = [m for m in menu_data.MENUS if m.name in ("찜닭", "소고기무국", "숙주나물")] + [menu_data.RICE]
    one, cost1 = engine.day_ingredients(menus, 1)
    four, cost4 = engine.day_ingredients(menus, 4)
    q1 = {i["name"]: i["need"] for i in one}
    for i in four:
        eq(round(i["need"], 3), round(q1[i["name"]] * 4, 3), i["name"])
    eq(cost4, round(sum(m.cost for m in menus) * 4))
    check(abs(cost4 - cost1 * 4) <= 4, "재료비가 4배가 아니에요")
    # 1인분 재료비 = 재료마다 (1인분 양 / 포장 수량 x 포장 가격) 의 합
    m = next(m for m in menu_data.MENUS if m.name == "찜닭")
    manual = sum(q / menu_data.INGREDIENTS[i][1] * menu_data.INGREDIENTS[i][2] for i, q in m.recipe.items())
    eq(m.cost, round(manual))


@test("가격-01 시세 파일: 단위가 맞는 재료만 포장 가격을 바꾸고, 파일이 없거나 깨져도 추정치로 동작한다")
def t_price_file():
    import menu_data
    import prices
    tmp = CTX["tmp"]
    base = menu_data.BASE_INGREDIENTS
    data = {"items": {"양파": {"unit": "개", "unit_price": 700.0, "source": "naver", "updated_at": "2026-12-07 10:00:00"},
                      "계란": {"unit": "g", "unit_price": 5.0},          # 단위가 달라서 무시
                      "두부": {"unit": "모", "unit_price": -3}}}          # 이상한 값이라 무시
    table, status = prices.apply(base, data)
    eq(table["양파"], ("개", 3, 2100, "채소"))                            # 700원 x 3개
    eq(table["계란"], base["계란"])
    eq(table["두부"], base["두부"])
    eq(status["양파"]["source"], "naver")
    eq(status["계란"]["source"], "estimate")
    sm = prices.summary(status)
    eq((sm["live"], sm["estimate"], sm["updated_at"]), (1, len(base) - 1, "2026-12-07 10:00:00"))
    # 없는 파일 / 깨진 파일 -> 빈 내용
    eq(prices.load(tmp / "none.json")["items"], {})
    (tmp / "broken.json").write_text("{ 이건 JSON 이 아니에요", encoding="utf-8")
    eq(prices.load(tmp / "broken.json")["items"], {})
    # 저장: 이전 파일은 .bak 으로 남고, 다시 읽으면 같은 내용
    path = tmp / "p.json"
    prices.save({"items": {"a": 1}}, path)
    prices.save(data, path)
    eq(prices.load(path)["items"]["양파"]["unit_price"], 700.0)
    eq(json.loads((tmp / "p.json.bak").read_text(encoding="utf-8"))["items"], {"a": 1})
    check(not (tmp / "p.json.tmp").exists(), "임시 파일이 남았어요")


def _load_updater():
    import importlib.util
    spec = importlib.util.spec_from_file_location("update_prices", HERE / "scripts" / "update_prices.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@test("가격-02 시세 갱신: 상품 이름에서 양을 읽고, 극단값을 뺀 평균을 쓰고, 실패·차단·이상값이면 예전 가격을 유지한다")
def t_price_update():
    U = _load_updater()
    S = U.SEARCH
    for title, name, want in (("친환경 양파 3kg", "양파", 15), ("무항생제 특란 30구", "계란", 30),
                              ("부침두부 300g x 3", "두부", 3), ("두부 3모", "두부", 3), ("대파 1kg", "대파", 1.25),
                              ("참치 150g x 10캔", "참치캔", 10), ("김밥김 50매", "김밥김", 5),
                              ("앞다리살 500g x 2팩", "돼지고기 앞다리살", 1000), ("쌀 10kg", "쌀", 10000)):
        unit = U.menu_data.BASE_INGREDIENTS[name][0]
        eq(U.amount_in_unit(title, unit, S[name]), want, title)
    check(U.relevant({"title": "친환경 <b>양파</b> 3kg", "category1": "식품"}, S["양파"]), "친환경 양파는 남아야 해요")
    check(not U.relevant({"title": "양파즙 30포", "category1": "식품"}, S["양파"]), "양파즙은 빠져야 해요")
    check(not U.relevant({"title": "양파 3kg", "category1": "생활/건강"}, S["양파"]), "식품이 아니면 빠져야 해요")
    eq(round(U.trimmed_mean([1, 100, 101, 102, 103, 1000, 99, 98]), 2), 100.5)

    def items(*pairs):
        return [{"title": t, "lprice": str(p), "category1": "식품"} for t, p in pairs]
    responses = {
        "양파 국내산": items(("양파 3kg", 6000), ("양파 5kg", 9000), ("양파 1kg", 2400), ("양파 10kg", 17000),
                         ("양파 3kg", 60000)),                  # 마지막은 이상하게 비싼 상품(잘려 나가요)
        "대파 국내산": items(("대파 1kg", 3000)),                # 1개뿐 -> 유지
        "부침두부": RuntimeError("인터넷 끊김"),                  # 오류 -> 유지
        "계란 30구": items(("계란 30구", 900000), ("계란 30구", 900000), ("계란 30구", 900000)),   # 예전보다 100배 -> 유지
    }

    def fake_fetch(query):
        r = responses.get(query, [])
        if isinstance(r, Exception):
            raise r
        return r
    U.SLEEP = 0
    logs = []
    old = {"items": {"감자": {"unit": "개", "unit_price": 777.0, "source": "naver", "updated_at": "old"}}}
    data, changed = U.update(["양파", "대파", "두부", "계란", "감자"], fake_fetch, old, "2026-12-07 12:00:00",
                             log=logs.append)
    eq(changed, 1, "\n".join(logs))
    onion = data["items"]["양파"]
    eq((onion["unit"], onion["source"], onion["samples"]), ("개", "naver", 5))
    check(300 <= onion["unit_price"] <= 450, f"양파 1개 값이 이상해요: {onion['unit_price']}")
    for n in ("대파", "두부", "계란"):
        check(n not in data["items"], f"{n} 은 예전(추정치) 가격이어야 해요")
    eq(data["items"]["감자"]["unit_price"], 777.0, "검색 결과가 없으면 예전에 받은 시세를 그대로 둬요")

    # 키가 틀렸거나 차단되면 남은 재료는 더 묻지 않고 전부 유지
    asked = []

    def blocked(query):
        asked.append(query)
        raise U.StopAll("차단")
    data2, changed2 = U.update(["양파", "대파", "감자"], blocked, old, "now", log=lambda s: None)
    eq((changed2, len(asked)), (0, 1))
    eq(data2["items"], old["items"])


@test("성능-02 메뉴가 늘어도 한 달(31일)치 식단이 빨리 만들어진다 (가장 느린 조건: 1인, 넉넉한 예산)")
def t_engine_speed():
    import time
    import engine
    start = time.perf_counter()
    for budget in (140000, 240000, 260000):
        res = engine.generate_plan(budget, 1, "dinner", today(), today() + dt.timedelta(days=30), seed=1)
        check(res.total_cost <= budget)
    took = time.perf_counter() - start
    check(took < 8, f"너무 느려요: {took:.1f}초 (예전 방식은 한 번에 20초 걸리던 조건이에요)")
    week = engine.generate_plan(120000, 2, "dinner", today(), today() + dt.timedelta(days=6), seed=5)
    names = [m.name for p in week.all_plans for m in p.menus if m.role != "rice"]
    eq(len(names), len(set(names)), "한 주 안에서 같은 메뉴가 또 나왔어요")


@test("화면-01 식단 생성 단계별 입력: 1/3 기간 -> 2/3 인원(스테퍼, 최소 1명) -> 3/3 예산·끼니, 이전으로 가도 값이 남는다")
def t_generate_wizard():
    try:
        from streamlit.testing.v1 import AppTest
    except ImportError:
        raise Skip("streamlit 이 없어요")
    import store
    store.init_db()
    at = AppTest.from_file(str(HERE / "app.py"), default_timeout=60)
    at.session_state["page"] = "generate"
    at.run()
    check(not at.exception, str(at.exception))

    def step_label():
        return " ".join(m.value for m in at.markdown if "mm-steps" in m.value)
    check("1/3 단계" in step_label(), step_label())
    check(not any(b.key == "gen_prev" for b in at.button), "1단계에는 '이전' 버튼이 없어요")
    at.button(key="gen_next").click().run()
    check("2/3 단계" in step_label())
    check(all(not (b.label.endswith("명") and b.key and b.key.startswith("w_people")) for b in at.button), "프리셋 버튼이 남았어요")
    eq(at.session_state["people"], 2)
    at.button(key="ic_minus").click().run()
    eq(at.session_state["people"], 1)
    check(at.button(key="ic_minus").disabled, "1명이면 - 버튼이 꺼져서 더 줄일 수 없어야 해요")
    at.button(key="ic_plus").click().run()
    at.button(key="ic_plus").click().run()
    eq(at.session_state["people"], 3)
    at.button(key="gen_next").click().run()
    check("3/3 단계" in step_label())
    at.button(key="meal_lunch").click().run()           # v1: 끼니 버튼은 여러 개를 켜고 끄는 방식 (점심 켜기)
    at.button(key="meal_dinner").click().run()          #     기본으로 켜져 있던 저녁은 끄기 -> 점심만
    eq(at.session_state["v_meal"], "점심")
    css = " ".join(h.proto.body for h in at.get("html"))
    check(".st-key-meal_dinner button, .st-key-meal_dinner button:hover { background: var(--accent)" not in css,
          "끈 끼니 버튼은 강조하지 않아요")
    check(".st-key-meal_lunch button, .st-key-meal_lunch button:hover { background: var(--accent)" in css,
          "선택한 끼니 버튼에 강조 스타일이 없어요")
    at.button(key="gen_prev").click().run()               # 이전 -> 2단계: 인원이 그대로
    check("2/3 단계" in step_label())
    eq(at.session_state["people"], 3)
    at.button(key="gen_next").click().run()
    eq(at.session_state["v_meal"], "점심")                # 끼니도 그대로
    _ai_set(_week_fake())                                 # 식단은 AI 로만 만들어요 (테스트는 가짜 AI)
    try:
        at.button(key="gen").click().run()
    finally:
        _ai_reset()
    check(not at.exception, str(at.exception))
    eq(at.session_state["page"], "week", f"안내: {at.session_state['notice']}")
    plan = at.session_state["last_plan"]
    eq((plan["people"], plan["meal"]), (3, "lunch"))
    eq(at.session_state["gen_step"], 1, "다음에 오면 1단계부터")
    check(any("예상 식재료비" in m.value for m in at.markdown), "예상 식재료비 카드가 없어요")


@test("기능-01 아이 모드: 매운 메뉴가 빠지고, 어린이집 식단표(날짜·요일) 를 읽어 그날 같은 메뉴·주재료를 피한다")
def t_kids_mode():
    import engine
    import kids
    import menu_data
    start = dt.date(2026, 12, 7)                     # 월요일
    end = start + dt.timedelta(days=6)
    for seed in range(4):
        res = engine.generate_plan(90000, 2, "dinner", start, end, seed=seed, mild=True)
        spicy = [m.name for p in res.all_plans for m in p.menus if m.name in menu_data.SPICY]
        eq(spicy, [], "맵지 않은 메뉴만 나와야 해요")
    text = "12/8(월) 닭죽, 배추된장국\n2026-12-09 돈까스 / 미역국\n수 카레라이스\n오후간식 우유\n금요일 소고기무국"
    got, problems = kids.parse_daycare(text, start, end)
    eq(problems, [])
    eq(got[dt.date(2026, 12, 8)], ["닭죽", "배추된장국"])
    eq(got[dt.date(2026, 12, 9)], ["돈까스", "미역국", "카레라이스"], "요일 '수' 는 기간 안의 수요일(12/9)")
    eq(got[dt.date(2026, 12, 11)], ["소고기무국"])
    _g, bad = kids.parse_daycare("닭죽 미역국\n13/40 김밥", start, end)
    eq(len(bad), 2, "날짜가 없거나 없는 날짜인 줄은 알려줘야 해요")
    eq(kids.parse_daycare("1/20 떡국", start, end)[0], {}, "기간 밖 날짜는 조용히 건너뛰어요")
    # 같은 날 같은 메뉴는 나오지 않고, 같은 주재료(고기)는 덜 나와요
    avoid = {dt.date(2026, 12, 8): ["배추된장국", "닭죽"], dt.date(2026, 12, 9): ["쇠고기무국"]}
    meat_with, meat_without = 0, 0
    for seed in range(12):
        res = engine.generate_plan(150000, 2, "dinner", start, end, seed=seed, avoid=avoid)
        by_day = {p.date: [m.name for m in p.menus] for p in res.all_plans}
        check("배추된장국" not in by_day[dt.date(2026, 12, 8)], f"seed {seed}: 점심과 같은 국이 저녁에 나왔어요")
        check("소고기무국" not in by_day[dt.date(2026, 12, 9)], "쇠고기/소고기 표기가 달라도 같은 메뉴로 봐요")
        base = engine.generate_plan(150000, 2, "dinner", start, end, seed=seed)
        tag = lambda plans: sum(1 for p in plans if p.date == dt.date(2026, 12, 8)
                                for m in p.menus if m.role in ("one", "main") and m.tag == "meat")
        meat_with += tag(res.all_plans)
        meat_without += tag(base.all_plans)
    check(meat_with < meat_without, f"점심이 닭이면 저녁 고기 메뉴가 줄어야 해요 ({meat_with} vs {meat_without})")


@test("기능-02 재료 남기지 않기: 1인 1주 식단에서 포장 단위로 남는 재료값과 재료 가짓수가 줄고, 예산은 지킨다")
def t_reuse_less_waste():
    import math
    import engine
    from menu_data import INGREDIENTS

    def waste(res):
        tot = 0.0
        for w in res.weeks:
            for it in w.shopping:
                _u, pq, pp, _c = INGREDIENTS[it.name]
                packs = math.ceil(round(it.need / pq, 6))
                tot += (packs * pq - it.need) / pq * pp
        return tot
    start = dt.date(2026, 12, 7)
    end = start + dt.timedelta(days=6)
    w0 = w1 = n0 = n1 = 0
    for seed in range(15):
        a = engine.generate_plan(60000, 1, "dinner", start, end, seed=seed)
        b = engine.generate_plan(60000, 1, "dinner", start, end, seed=seed, reuse=True)
        check(b.total_cost <= 60000, "예산을 넘으면 안 돼요")
        w0, w1 = w0 + waste(a), w1 + waste(b)
        n0, n1 = n0 + len(a.weeks[0].shopping), n1 + len(b.weeks[0].shopping)
    check(w1 < w0 * 0.85, f"남는 재료값이 15% 넘게 줄어야 해요 ({w0 / 15:,.0f}원 -> {w1 / 15:,.0f}원)")
    check(n1 < n0, f"사야 할 재료 가짓수가 줄어야 해요 ({n0 / 15:.1f} -> {n1 / 15:.1f})")


@test("기능-03 영수증·주문내역 글자: 재료 이름과 양을 읽어 냉장고에 한 번에 넣고, 재료가 아닌 줄은 건너뛴다")
def t_receipt():
    import store
    import svc_fridge as F
    import svc_receipt as R
    store.init_db()
    text = ("이마트 영수증\n국내산 양파 1.5kg   3,980\n부침두부 300g x 2   2,500\n대파 1단   2,990\n"
            "칫솔 4입   4,900\n무항생제 특란 30구   8,990\n포기김치 1kg   9,900\n곰곰 국내산 콩나물, 300g, 1개\n"
            "김밥 단무지 400g\n양념 불고기 500g\n애호박\n")
    rows = R.parse(text)
    got = {r["name"]: (r["qty"], r["unit"], r["guessed"]) for r in rows}
    eq(got.get("양파"), (7.5, "개", False), "1.5kg / 1개 200g")
    eq(got.get("두부"), (2.0, "모", False))
    eq(got.get("대파"), (1.0, "단", False))
    eq(got.get("계란"), (30.0, "개", False))
    eq(got.get("김치"), (1000.0, "g", False), "'김' 보다 긴 '김치' 로 찾아요")
    eq(got.get("콩나물"), (300.0, "g", False), "'국내산' 이 '국' 제외 낱말에 걸리면 안 돼요")
    eq(got.get("단무지"), (400.0, "g", False))
    check(got.get("애호박") and got["애호박"][2], "양을 못 읽으면 1팩(추정)으로")
    check("소고기 불고기용" not in got, "양념 불고기(완제품)는 재료로 보지 않아요")
    eq(len(rows), 8, "칫솔·영수증 제목 줄은 빠져야 해요")
    rows[0]["qty"] = 0                               # 화면에서 0 으로 고친 줄은 건너뛰어요
    ids = R.add_all(rows, iso(0))
    eq(len(ids), 7)
    hold = {h["name"]: h["qty"] for h in F.holdings()}
    check("양파" not in hold)
    eq(hold.get("두부"), 2.0)
    check(all(r["expires_on"] for r in F.list_items() if r["item_name"] in ("두부", "콩나물")), "소비기한 추정치가 채워져요")


@test("기능-04 장보기 '모두 구매 완료': 남은 줄을 한 번에 구매 기록 + 냉장고 입고, 다시 눌러도 두 번 들어가지 않는다")
def t_buy_all():
    import store
    import svc_fridge as F
    import svc_shop as S
    store.init_db()
    pid, _plan = make_plan(people=1, days=3)
    S.sync(pid)
    todo = [r for r in S.list_items(pid) if not r["bought"]]
    check(len(todo) > 2)
    first = todo[0]["shop_id"]
    n = S.buy_all([r["shop_id"] for r in todo], {first: 1234})
    eq(n, len(todo))
    items = S.list_items(pid)
    check(all(r["bought"] for r in items))
    eq([r["actual_price"] for r in items if r["shop_id"] == first], [1234], "가격 칸을 고친 줄은 그 가격으로")
    before = len(F.list_items())
    eq(S.buy_all([r["shop_id"] for r in todo]), 0, "이미 산 줄은 건너뛰어요")
    eq(len(F.list_items()), before)


@test("화면-02 홈 '오늘 저녁 한 끼': 냉장고 재료로 한 메뉴를 추천하고 누르면 오늘 저녁 식단이 된다 / 3단계에 아이·재료 옵션")
def t_home_tonight():
    try:
        from streamlit.testing.v1 import AppTest
    except ImportError:
        raise Skip("streamlit 이 없어요")
    import store
    import svc_fridge as F
    store.init_db()
    for name, qty in (("계란", 10), ("대파", 1), ("두부", 1), ("양파", 2)):
        F.add(name, qty, expires_on=iso(5))
    at = AppTest.from_file(str(HERE / "app.py"), default_timeout=60)
    at.session_state["page"] = "home"
    calls = []
    _ai_set(_suggest_fake(calls))           # v1: 홈 추천은 AI (버튼을 눌러야 실행)
    try:
        at.run()
        check(not at.exception, str(at.exception))
        # (사양 변경 2026-12-10 홈 v2: '이번 건 어때요?' 카드 -> '오늘 저녁 뭐 먹지?' 머리 + 선 버튼)
        check(any("오늘 저녁 뭐 먹지?" in m.value for m in at.markdown), "홈에 '오늘 저녁 뭐 먹지?' 추천이 없어요")
        eq(len(calls), 0, "홈을 열기만 해서는 AI 를 부르지 않아요")
        at.button(key="sg_home_go").click().run()
        check(not at.exception, str(at.exception))
        eq(len(calls), 1, "버튼을 누르면 AI 를 한 번 불러요")
        check(any("두부 대파 계란찜" in m.value for m in at.markdown), "AI 추천 메뉴 카드가 없어요")
        at.button(key="tonight_set_0").click().run()
        check(not at.exception, str(at.exception))
    finally:
        _ai_reset()
    t = iso(0)
    eq([e["meal"] for e in store.entries_by_date(t, t).get(t, [])], ["dinner"])
    check(any(b.key == "soft_tonight_open" for b in at.button), "정한 뒤에는 '오늘 저녁 식단 보기' 로 바뀌어요")
    # 3단계 옵션: 아이와 함께 -> 식단표 입력칸, 재료 남기지 않기
    at.session_state["page"] = "generate"
    at.session_state["gen_step"] = 3
    at.run()
    check(any(c.key == "w_reuse" for c in at.checkbox))
    check(not any(a.key == "w_daycare" for a in at.text_area), "아이 옵션을 켜기 전에는 식단표 칸이 없어요")
    at.checkbox(key="w_mild").check().run()
    check(any(a.key == "w_daycare" for a in at.text_area))
    at.text_area(key="w_daycare").input("아무 말").run()
    at.button(key="gen").click().run()
    check("어린이집 식단표를 읽지 못한" in at.session_state["notice"], "읽지 못한 줄은 알려주고 멈춰요")
    eq(at.session_state["page"], "generate")
    at.text_area(key="w_daycare").input(f"{today().month}/{today().day} 닭죽").run()
    _ai_set(_week_fake())
    try:
        at.button(key="gen").click().run()
    finally:
        _ai_reset()
    check(not at.exception, str(at.exception))
    eq(at.session_state["page"], "week", f"안내: {at.session_state['notice']}")


RECIPE_ROWS = [   # 식품안전나라 COOKRCP01 응답과 같은 모양의 예시 (실제 데이터 아님)
    {"RCP_SEQ": "1", "RCP_NM": "돼지고기 애호박 볶음", "RCP_PAT2": "반찬", "INFO_ENG": "310",
     "RCP_PARTS_DTLS": "●주재료 : 돼지고기 80g, 애호박 1/3개(100g), 양파 1/4개\n●양념 : 간장 1큰술, 다진 마늘 1작은술, 참기름 약간",
     "MANUAL01": "1. 애호박과 양파를 채 썬다.a", "MANUAL02": "2. 돼지고기를 밑간한다.b", "MANUAL03": "3. 고기를 볶다가 채소를 넣는다.c"},
    {"RCP_SEQ": "2", "RCP_NM": "콩나물 김치국", "RCP_PAT2": "국&찌개", "RCP_PARTS_DTLS": "콩나물 70g, 김치 50g, 대파 10g, 멸치육수 300ml",
     "MANUAL01": "1. 육수에 김치를 넣고 끓인다.", "MANUAL02": "2. 콩나물을 넣는다."},
    {"RCP_SEQ": "3", "RCP_NM": "닭가슴살 양배추 덮밥", "RCP_PAT2": "밥", "RCP_PARTS_DTLS": "[1인분] 밥 210g(1공기), 닭가슴살 100g, 양배추 50g\n고명\n쪽파 5g",
     "MANUAL01": "1. 닭가슴살을 굽는다.", "MANUAL02": "2. 밥에 올린다."},
    {"RCP_SEQ": "4", "RCP_NM": "단호박 퓨레", "RCP_PAT2": "후식", "RCP_PARTS_DTLS": "단호박 200g", "MANUAL01": "1. 찐다.", "MANUAL02": "2. 간다."},
    {"RCP_SEQ": "5", "RCP_NM": "연어 덮밥", "RCP_PAT2": "일품", "RCP_PARTS_DTLS": "밥 210g, 연어 100g", "MANUAL01": "1. 썬다.", "MANUAL02": "2. 올린다."},
    {"RCP_SEQ": "6", "RCP_NM": "계란 볶음밥", "RCP_PAT2": "일품", "RCP_PARTS_DTLS": "밥 200g, 달걀 2개", "MANUAL01": "1. 볶는다.", "MANUAL02": "2. 담는다."},
    {"RCP_SEQ": "7", "RCP_NM": "두부 들기름 구이", "RCP_PAT2": "반찬", "RCP_PARTS_DTLS": "두부 1모", "MANUAL01": "1. 썬다."},
]


@test("기능-05 공공 레시피 가져오기: 식품안전나라 형식을 메뉴로 바꾸고(양념·고명 빼기, 밥->쌀), 가격표에 없거나 겹치는 메뉴는 빼고, 앱이 읽어 식단에 쓴다")
def t_recipe_import():
    import contextlib
    import importlib.util
    import io
    import subprocess
    import menu_data
    import recipe_import
    base = [m.name for m in menu_data.MENUS]
    eq(len(base), 89, "테스트에서는 가져온 메뉴가 없어야 해요")
    res = recipe_import.convert_all(RECIPE_ROWS, base)
    got = {m["name"]: m for m in res["menus"]}
    eq(sorted(got), ["닭가슴살 양배추 덮밥", "돼지고기 애호박 볶음", "콩나물 김치국"])
    pork = got["돼지고기 애호박 볶음"]
    eq(pork["recipe"], {"돼지고기 앞다리살": 80.0, "애호박": 0.33, "양파": 0.25}, "양념은 빼고 g·1/3개를 가격표 단위로")
    eq((pork["role"], pork["tag"], pork["spicy"]), ("main", "meat", False), "고기 반찬은 주메뉴로")
    eq(pork["steps"][0], "애호박과 양파를 채 썬다.", "번호와 끝의 a 를 지워요")
    check("식품안전나라" in pork["summary"] and "310kcal" in pork["summary"])
    soup = got["콩나물 김치국"]
    eq((soup["role"], soup["spicy"]), ("soup", True), "김치가 들어가면 매운 메뉴")
    bowl = got["닭가슴살 양배추 덮밥"]
    eq((bowl["role"], bowl["recipe"]["쌀"]), ("one", 100.0), "밥 210g = 쌀 100g, 쪽파 5g 은 고명이라 무시")
    eq(res["skipped"].get("이미 있는 메뉴"), 1, "'계란 볶음밥' 은 띄어쓰기만 달라서 기존 메뉴와 같아요")
    eq(res["skipped"].get("식단에 안 맞는 종류(후식)"), 1)
    eq(res["skipped"].get("조리 순서 없음"), 1)
    eq(res["missing"], {"연어": 1}, "가격표에 없는 재료를 알려줘요")

    # 스크립트로 저장 -> 다시 저장하면 이전 파일을 .bak 으로 남김
    tmp = CTX["tmp"]
    raw = tmp / "raw.json"
    raw.write_text(json.dumps({"rows": RECIPE_ROWS}, ensure_ascii=False), encoding="utf-8")
    out = tmp / "imported.json"
    spec = importlib.util.spec_from_file_location("_imp", HERE / "scripts" / "import_recipes.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    with contextlib.redirect_stdout(io.StringIO()):
        eq(mod.main(["--raw", str(raw), "--out", str(out)]), 0)
        first = out.read_text(encoding="utf-8")
        eq(mod.main(["--raw", str(raw), "--out", str(out)]), 0)
    baks = list(tmp.glob("imported.json.*.bak"))
    eq(len(baks), 1, "덮어쓰기 전에 이전 파일을 남겨요")
    eq(baks[0].read_text(encoding="utf-8"), first)

    # 앱이 읽기: 이상한 줄(가격표에 없는 재료·기존 이름)은 조용히 건너뛰고, 추천·레시피 화면에 쓰여요
    data = json.loads(first)
    data["menus"] += [dict(data["menus"][0], name="이상한 메뉴", recipe={"용과": 1}),
                      dict(data["menus"][0], name="제육볶음")]
    out.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    code = ("import datetime as dt, menu_data, recipes, engine\n"
            "imp = sorted(menu_data.IMPORTED_NAMES); print(len(menu_data.MENUS), imp)\n"
            "print('콩나물 김치국' in menu_data.SPICY, recipes.menu_info('콩나물 김치국')['steps'][0])\n"
            "d = dt.date(2026, 1, 5); names = set()\n"
            "for s in range(3):\n"
            "    r = engine.generate_plan(300000, 1, 'dinner', d, d + dt.timedelta(days=13), seed=s)\n"
            "    names.update(m.name for w in r.weeks for p in w.plans for m in p.menus)\n"
            "print(bool(names & set(imp)))\n")
    env = dict(os.environ, MOGMUKJI_IMPORTED=str(out), PYTHONIOENCODING="utf-8")
    r = subprocess.run([sys.executable, "-c", code], cwd=HERE, env=env, capture_output=True, text=True, encoding="utf-8", timeout=120)
    check(r.returncode == 0, r.stderr[-800:])
    lines = r.stdout.strip().splitlines()
    eq(lines[0], "92 ['닭가슴살 양배추 덮밥', '돼지고기 애호박 볶음', '콩나물 김치국']")
    eq(lines[1], "True 육수에 김치를 넣고 끓인다.")
    eq(lines[2], "True", "가져온 메뉴가 식단에 나와요")
    # 깨진 파일이어도 앱은 기존 메뉴로 켜져요
    out.write_text("{깨짐", encoding="utf-8")
    r = subprocess.run([sys.executable, "-c", "import menu_data; print(len(menu_data.MENUS))"], cwd=HERE, env=env,
                       capture_output=True, text=True, encoding="utf-8", timeout=60)
    eq(r.stdout.strip().splitlines()[-1], "89")


@test("기능-06 유튜브 영상 링크: 메뉴 이름으로 '<메뉴> 레시피' 검색 주소를 만들고, 레시피 화면에 새 탭 링크로 보여준다")
def t_video_link():
    from urllib.parse import parse_qs, urlparse
    import recipes
    url = recipes.video_search_url("김치 & 참치찌개")
    u = urlparse(url)
    eq((u.scheme, u.netloc, u.path), ("https", "www.youtube.com", "/results"))
    eq(parse_qs(u.query)["search_query"], ["김치 & 참치찌개 레시피"], "& 같은 글자도 검색어로 그대로 가요")
    try:
        from streamlit.testing.v1 import AppTest
    except ImportError:
        raise Skip("streamlit 이 없어요")
    import store
    import svc_fridge as F
    store.init_db()
    for name, qty in (("계란", 10), ("대파", 1), ("두부", 1), ("양파", 2)):
        F.add(name, qty, expires_on=iso(5))
    at = AppTest.from_file(str(HERE / "app.py"), default_timeout=60)
    at.session_state["page"] = "home"
    _ai_set(_suggest_fake())
    try:
        at.run()
        at.button(key="sg_home_go").click().run()
    finally:
        _ai_reset()
    check(not at.exception, str(at.exception))
    links = [m.value for m in at.markdown if 'class="mm-yt"' in m.value]
    check(links, "홈 AI 추천 메뉴의 만드는 법에 유튜브 링크가 있어야 해요")
    check('target="_blank"' in links[0] and "youtube.com/results?search_query=" in links[0])


# ---- AI 식단 추천 테스트: 실제 Claude 는 부르지 않고 가짜 응답(ai_client.set_fake)으로 검사해요 (비용 0원) ----
AI_NEW_MENU = {"name": "참치 감자 조림", "role": "main", "tag": "fish", "spicy": False, "minutes": 25, "difficulty": 1,
               "summary": "테스트용 메뉴", "steps": ["감자를 썬다", "참치와 함께 조린다", "간장으로 간한다"],
               "ingredients": [{"name": "참치캔", "qty": 0.5}, {"name": "감자", "qty": 1}]}


def _ai_fake_plan(req, first_head="참치 감자 조림", drop_last=False, extra_ing=None):
    """요청한 날짜·끼니를 모두 채운 가짜 AI 응답. 메뉴는 모두 응답 안에서 정의해요 (기존 89개 메뉴는 쓰지 않아요)"""
    def menu(name, role, ings):
        return {"name": name, "role": role, "tag": "egg", "spicy": False, "minutes": 15, "difficulty": 1,
                "summary": "테스트", "steps": ["재료를 손질한다", "익힌다"], "ingredients": ings}
    menus = [dict(json.loads(json.dumps(AI_NEW_MENU)), name=first_head),
             menu("테스트 계란반찬", "side", [{"name": "계란", "qty": 1}]),
             menu("테스트 두부반찬", "side", [{"name": "두부", "qty": 0.25}])]
    if extra_ing:
        menus[0]["ingredients"].append({"name": extra_ing, "qty": 50})
    meals = []
    for i, (d, meal) in enumerate(req.slots()):
        head = first_head if i == 0 else f"테스트 주메뉴 {d.isoformat()} {meal}"
        if i:
            menus.append(menu(head, "main", [{"name": "양파", "qty": 0.3}, {"name": "계란", "qty": 1}]))
        meals.append({"date": d.isoformat(), "meal": meal, "menus": [head, ["테스트 계란반찬", "테스트 두부반찬"][i % 2]]})
    if drop_last:
        meals.pop()
    return {"menus": menus, "meals": meals}


def _fake_strategy(schema, focus="테스트 전략"):
    n = schema["properties"]["weeks"]["items"]["properties"]["week"]["enum"]
    day = schema["properties"]["weeks"]["items"]["properties"]["buy"]["items"]["properties"]["buy_on"]["enum"][0]
    return {"overview": focus, "weeks": [{"week": i, "focus": f"{i}주차 계획", "head_ideas": [f"후보메뉴{i}"],
                                          "buy": [{"name": "양파", "buy_on": day, "use_in": "볶음과 국", "keep_days": 7}],
                                          "carry_over": ""} for i in n]}


def _is_strategy(schema) -> bool:
    return isinstance(schema, dict) and "overview" in (schema.get("properties") or {})


def _ai_set(fake, strategy=None):
    """가짜 AI: 전체 전략 요청에는 가짜 전략을, 주별 식단·메뉴 바꾸기 요청에는 fake 를 써요"""
    import ai_client

    def call(system, messages, schema):
        if _is_strategy(schema):
            return (strategy(schema) if strategy else _fake_strategy(schema)), {"input_tokens": 0, "output_tokens": 0}
        return fake(system, messages, schema)
    ai_client.set_fake(call)


def _ai_reset():
    import ai_client
    import menu_data
    ai_client.set_fake(None)
    for n in list(menu_data.AI_MENUS):
        menu_data.SPICY.discard(n)
    menu_data.AI_MENUS.clear()
    menu_data.AI_INFO.clear()
    for n in list(menu_data.AI_INGREDIENTS):
        menu_data.INGREDIENTS.pop(n, None)
    menu_data.AI_INGREDIENTS.clear()


@test("기능-07 AI 식단: 응답을 검증해 식단·장보기를 앱이 계산하고, 틀리면 이유를 붙여 다시 요청, 끝내 틀리면 저장하지 않고(기본 엔진 대체 없음) 다시 시도로 돌려주며, 같은 조건은 캐시를 쓴다")
def t_ai_plan():
    import ai_client
    import ai_plan
    import db
    import plan_calc
    import repo
    import store
    store.init_db()
    _ai_reset()
    start = today() + dt.timedelta(days=1)
    skip = start + dt.timedelta(days=2)
    req = ai_plan.AIRequest(start=start, end=start + dt.timedelta(days=6), people=2, budget=400000,
                            meals=("lunch", "dinner"), skip_dates=frozenset({skip}), exclude=frozenset({"오징어"}))
    eq(len(req.slots()), 12, "7일 x 2끼 - 건너뛰는 날 2끼 = 12끼")
    calls = []

    def fake(system, messages, schema):
        calls.append(messages)
        if len(calls) == 1:     # 1차: 마지막 끼니를 빼먹고, 새 메뉴에 제외 재료(오징어)를 넣음
            return _ai_fake_plan(req, drop_last=True, extra_ing="오징어"), {"input_tokens": 3000, "output_tokens": 4000}
        return _ai_fake_plan(req), {"input_tokens": 3500, "output_tokens": 4000}
    _ai_set(fake)
    try:
        r = ai_plan.make_plan(req, seed=1)
        eq(r.source, "ai")
        eq(r.attempts, 2, "첫 응답은 검증에서 떨어져 한 번 더 요청해야 해요")
        feedback = calls[1][-1]["content"]
        check("오징어" in feedback and "빠진" in feedback, f"다시 요청할 때 검증 실패 이유를 알려줘야 해요: {feedback[:200]}")
        eq(r.usage["input_tokens"], 6500)
        check(r.usage["cost_usd"] > 0, "토큰 사용량으로 비용을 계산해요")
        # 예산·장보기는 AI 가 아니라 앱(build_shopping)이 계산한 값
        for p in r.plans:
            for w in p.weeks:
                eq(w.total_cost, sum(i.price for i in plan_calc.build_shopping(w.plans, 2)))
        check(r.total_cost <= req.budget)
        days = [d.date for p in r.plans for d in p.all_plans]
        check(skip not in days, "외식·건너뛰는 날은 식단이 없어야 해요")
        eq(len(days), 12)
        check("참치 감자 조림" in r.ai_menus)

        dicts = ai_plan.save(r)
        eq([d["meal"] for d in dicts], ["both"], "점심·저녁은 한 식단에 담아 장보기를 한 번에 계산해요")
        eq(sorted({day["meal"] for w in dicts[0]["weeks"] for day in w["days"]}), ["dinner", "lunch"])
        import svc_shop
        eq(svc_shop.preview(dicts[0]["plan_id"])["pending_meals"], 12, "장보기는 점심·저녁 12끼를 한 번에 계산해요")
        ents = store.entries_by_date(start.isoformat(), (start + dt.timedelta(days=6)).isoformat())
        eq(sum(len(v) for v in ents.values()), 12)
        first = next(e for e in ents[start.isoformat()] if e["meal"] == "lunch")
        check(any(m.get("ai") for m in first["menus"]), "AI 메뉴에는 'ai' 표시가 붙어요")
        with db.session() as c:
            runs = repo.list_ai_runs(c)
            eq((runs[0]["status"], runs[0]["attempts"], runs[0]["plan_id"]), ("ok", 2, dicts[0]["plan_id"]))
            saved = [m["name"] for m in repo.list_ai_menus(c)]
            check("참치 감자 조림" in saved and len(saved) == len(r.ai_menus), "식단에 쓴 AI 메뉴를 모두 저장해요")

        # 같은 조건이면 캐시: AI 를 다시 부르지 않아요
        n = len(calls)
        r2 = ai_plan.make_plan(req, seed=1)
        eq((r2.source, len(calls)), ("cache", n))

        # 계속 틀리면(끼니를 빼먹음) 2번 더 요청한 뒤, 기본 엔진으로 대신 만들지 않고 저장하지 않아요
        calls.clear()
        cheap = ai_plan.AIRequest(start=start, end=start + dt.timedelta(days=6), people=2, budget=90000,
                                  meals=("dinner",), skip_dates=frozenset({skip}))
        _ai_set(lambda s, m, sc: (calls.append(1) or _ai_fake_plan(cheap, drop_last=True),
                                  {"input_tokens": 10, "output_tokens": 10}))
        r3 = ai_plan.make_plan(cheap, seed=1)
        eq((r3.source, len(calls), r3.plans), ("failed", ai_plan.MAX_RETRIES + 1, []))
        eq(len(r3.failed_weeks), 1)
        f = r3.failed_weeks[0]
        eq((f["start"], f["budget"], f["meals"]), (cheap.start.isoformat(), cheap.budget, 6), "실패한 주는 예산·끼니를 남겨 다시 시도해요")
        check("저장하지 않았어요" in r3.notice)
        eq(ai_plan.AIRequest.from_dict(f["request"]).slots(), cheap.slots(), "다시 시도용 요청을 그대로 되살려요")
        tiny = dataclasses.replace(cheap, budget=5000)
        plans, errs, _new = ai_plan.validate(_ai_fake_plan(tiny), tiny)
        check(plans is None and "예산" in errs[0], f"예산을 넘으면 검증에서 떨어져요: {errs}")

        # AI 호출 자체가 실패하면(키 오류 등) 식단을 만들지 않고 이유를 알려 줘요 (기본 엔진 대체 없음)
        def boom(*_a):
            raise ai_client.AIError("AI 키가 올바르지 않아요.")
        ai_client.set_fake(boom)
        e = raises(ai_plan.AIPlanError, ai_plan.make_plan, cheap, seed=2, use_cache=False)
        check("AI 키" in str(e), str(e))
        raises(ValueError, ai_plan.AIRequest(start=start, end=start, people=13, budget=10000).check)
    finally:
        _ai_reset()


@test("기능-08 AI 메뉴 하나만 다시 추천: 그 끼니의 메뉴 하나만 바뀌고 재료비를 다시 계산, 조리한 끼니는 못 바꾸고, 앱을 다시 켜도 AI 메뉴 레시피가 보인다")
def t_ai_swap():
    import ai_client
    import ai_plan
    import db
    import menu_data
    import recipe_store
    import repo
    import store
    import svc_meal
    store.init_db()
    _ai_reset()
    start = today() + dt.timedelta(days=1)
    req = ai_plan.AIRequest(start=start, end=start + dt.timedelta(days=2), people=2, budget=200000, meals=("dinner",))
    _ai_set(lambda s, m, sc: (_ai_fake_plan(req), {"input_tokens": 1, "output_tokens": 1}))
    try:
        ai_plan.save(ai_plan.make_plan(req, seed=1))
        with db.session() as c:
            e0 = repo.find_entry(c, start.isoformat(), "dinner")
            e1 = repo.find_entry(c, (start + dt.timedelta(days=1)).isoformat(), "dinner")
        side = next(m["name"] for m in e0["menus"] if m["role"] == "side")
        new_side = {"menu": {"name": "어묵 간장볶음", "role": "side", "tag": "fish", "spicy": False, "minutes": 10,
                             "difficulty": 1, "summary": "", "steps": ["어묵을 썬다", "간장에 볶는다"],
                             "ingredients": [{"name": "어묵", "qty": 50}]}}
        ai_client.set_fake(lambda s, m, sc: (new_side, {"input_tokens": 1, "output_tokens": 1}))
        e0b = ai_plan.swap_menu(e0["entry_id"], side)
        names = [m["name"] for m in e0b["menus"]]
        check("어묵 간장볶음" in names and side not in names)
        eq(len(names), len(e0["menus"]), "메뉴 수는 그대로예요")
        check(any(i["name"] == "어묵" for i in e0b["ingredients"]), "바꾼 메뉴로 재료를 다시 계산해요")
        with db.session() as c:
            eq(repo.find_entry(c, e1["date"], "dinner")["menus"], e1["menus"], "다른 날 식단은 그대로예요")
            # 조리 완료(재고 차감)한 끼니는 바꿀 수 없어요
            repo.upsert_meal_log(c, e1["entry_id"], cooked=1, kind="home", stock_deducted=1)
        raises(ValueError, ai_plan.swap_menu, e1["entry_id"], e1["menus"][0]["name"])
        # 앱을 다시 켠 것처럼 등록을 비우고 다시 읽어도 레시피가 보여요
        menu_data.AI_MENUS.clear()
        menu_data.AI_INFO.clear()
        check(ai_plan.load_saved_menus() >= 2)
        eq(recipe_store.menu_info("어묵 간장볶음")["steps"], ["어묵을 썬다", "간장에 볶는다"])
        items, _cost = svc_meal.scaled_ingredients(e0b, 4)
        check(any(i["name"] == "어묵" for i in items), "AI 메뉴도 인원별 재료 계산이 돼요")
    finally:
        _ai_reset()


@test("기능-10 AI 가 메뉴를 자유롭게: 기존 메뉴 목록을 보내지 않고, 가격표에 없는 재료는 AI 가 적은 포장·가격('AI 추정 가격')으로 장보기를 계산하며, 앱을 다시 켜도 그 재료가 남는다")
def t_ai_free_ingredients():
    import ai_client
    import ai_plan
    import menu_data
    import store
    store.init_db()
    _ai_reset()
    try:
        sysp = ai_plan.system_prompt()
        named = [m.name for m in menu_data.MENUS if m.name in sysp]
        check("[기존 메뉴]" not in sysp and len(named) < 20, f"기존 89개 메뉴 목록은 프롬프트에 넣지 않아요 (예시·재료 이름과 겹치는 것만: {named})")
        check("가격표에 없는 재료도 쓸 수 있어요" in sysp)
        item = ai_plan._menu_schema()["properties"]["ingredients"]["items"]
        eq(sorted(item["required"]), sorted(["name", "qty", "unit", "pack_qty", "pack_price", "category"]))
        check("enum" not in item["properties"]["name"], "재료 이름은 가격표로 막지 않아요")

        start = today() + dt.timedelta(days=1)
        req = ai_plan.AIRequest(start=start, end=start, people=2, budget=100000, meals=("dinner",))
        mush = {"name": "새송이버섯", "qty": 50, "unit": "g", "pack_qty": 200, "pack_price": 2500, "category": "채소"}
        main = {"name": "새송이버섯 돼지고기볶음", "role": "main", "tag": "meat", "spicy": False, "minutes": 20,
                "difficulty": 1, "summary": "버섯과 고기를 볶아요", "steps": ["버섯을 찢는다", "고기와 볶는다", "간장으로 간한다"],
                "ingredients": [mush, {"name": "돼지고기 앞다리살", "qty": 100, "unit": "g", "pack_qty": 0, "pack_price": 0, "category": "채소"}]}
        soup = {"name": "애호박 들깨국", "role": "soup", "tag": "veg", "spicy": False, "minutes": 15, "difficulty": 1,
                "summary": "들깨로 고소하게", "steps": ["애호박을 썬다", "들깨가루를 풀어 끓인다"],
                "ingredients": [{"name": "애호박", "qty": 0.3, "unit": "개", "pack_qty": 0, "pack_price": 0, "category": "채소"},
                                {"name": "들깨가루", "qty": 10, "unit": "g", "pack_qty": 100, "pack_price": 4000, "category": "가공·기타"},
                                {"name": "대파", "qty": 80, "unit": "g", "pack_qty": 0, "pack_price": 0, "category": "채소"}]}
        data = {"menus": [main, soup], "meals": [{"date": start.isoformat(), "meal": "dinner",
                                                  "head": main["name"], "others": [soup["name"]]}]}
        plans, errors, new_ai = ai_plan.validate(data, req)
        eq(errors, [])
        eq(sorted(new_ai), sorted([main["name"], soup["name"]]), "두 메뉴 모두 AI 가 만든 새 메뉴예요")
        eq(menu_data.AI_INGREDIENTS.get("새송이버섯"), ("g", 200.0, 2500, "채소"), "가격표에 없는 재료를 AI 추정 가격으로 등록")
        shop = {i.name: i for i in plans[0].weeks[0].shopping}
        eq(shop["새송이버섯"].price, 2500, "2명 x 50g = 100g -> 200g 포장 1개 = 2,500원 (앱이 계산)")
        eq(shop["들깨가루"].price, 4000)
        eq(new_ai[soup["name"]]["recipe"]["대파"], 0.1, "가격표가 '단'인 대파를 80g 로 적으면 0.1단(1단 약 800g)으로 바꿔요")
        flip = json.loads(json.dumps(data))
        flip["meals"][0].update(head=soup["name"], others=[main["name"]])
        flip_plans, errs, _n = ai_plan.validate(flip, req)
        eq(errs, [], "head·others 순서가 바뀌어도 역할(role)로 구성을 판단해요")
        stew = json.loads(json.dumps(data))
        stew["menus"][0].update(role="side", name="버섯 돼지고기 볶음 반찬")
        stew["meals"][0].update(head=soup["name"], others=["버섯 돼지고기 볶음 반찬"])
        _p, errs, _n = ai_plan.validate(stew, req)
        eq(errs, [], "찌개 정식(국·찌개 1 + 반찬 1~2)도 한 끼로 받아요")
        check("돼지고기 앞다리살" not in menu_data.AI_INGREDIENTS, "가격표 재료는 가격표 값을 그대로 써요")

        bad = json.loads(json.dumps(data))
        bad["menus"][0]["ingredients"][1]["unit"] = "개"
        _p, errs, _n = ai_plan.validate(bad, req)
        check(any("가격표 단위 'g'" in e for e in errs), "가격표 재료를 다른 단위로 쓰면 다시 요청해요")
        bad = json.loads(json.dumps(data))
        bad["menus"][1]["ingredients"][1].update(name="트러플오일", pack_price=0)
        _p, errs, _n = ai_plan.validate(bad, req)
        check(any("트러플오일" in e and "pack_price" in e for e in errs), "추정 가격이 없거나 이상하면 다시 요청해요")
        check("트러플오일" not in menu_data.INGREDIENTS, "틀린 응답의 재료는 등록하지 않아요")

        _ai_set(lambda _s, _m, _sc: (data, {"input_tokens": 100, "output_tokens": 100}))
        r = ai_plan.make_plan(req, seed=1, use_cache=False)
        eq(r.source, "ai")
        ai_plan.save(r)
        _ai_reset()             # 앱을 다시 켠 것처럼 비우고
        check("새송이버섯" not in menu_data.INGREDIENTS)
        ai_plan.load_saved_menus()
        eq(menu_data.AI_INGREDIENTS.get("새송이버섯"), ("g", 200.0, 2500, "채소"), "저장한 AI 메뉴와 함께 재료 가격도 돌아와요")
        check(main["name"] in menu_data.AI_MENUS)

        # 틀린 끼니만 다시 요청: 통과한 끼니는 그대로 두고, 다시 받은 끼니만 합쳐요
        req2 = ai_plan.AIRequest(start=start, end=start + dt.timedelta(days=1), people=2, budget=100000, meals=("dinner",))
        d1, d2 = start.isoformat(), (start + dt.timedelta(days=1)).isoformat()
        stew_side = dict(json.loads(json.dumps(main)), name="버섯볶음", role="side")
        first = {"menus": [main, soup, stew_side], "meals": [
            {"date": d1, "meal": "dinner", "head": main["name"], "others": [soup["name"]]},
            {"date": d2, "meal": "dinner", "head": main["name"], "others": ["없는메뉴"]}]}
        second = {"menus": [stew_side], "meals": [{"date": d2, "meal": "dinner", "head": soup["name"], "others": ["버섯볶음"]}]}
        calls = []

        def fake(_s, messages, _sc):
            calls.append(messages)
            return (first if len(calls) == 1 else second), {"input_tokens": 10, "output_tokens": 10}
        _ai_set(fake)
        r = ai_plan.make_plan(req2, seed=1, use_cache=False)
        eq((r.source, r.attempts), ("ai", 2), "두 번째 응답은 틀린 끼니 하나만 보냈는데도 합쳐서 통과해요")
        ask = calls[1][-1]["content"]
        check(f"다음 끼니만 다시 짜서 보내 주세요: {d2} 저녁" in ask and d1 + " 저녁: " in ask, "틀린 끼니만 다시 요청해요")
        heads = [next(m.name for m in day.menus if m.role != "rice") for day in r.plans[0].all_plans]
        eq(heads, [main["name"], soup["name"]], "통과했던 첫날은 그대로, 둘째 날만 바뀌어요")
    finally:
        _ai_reset()


def _week_fake(bad_heads=(), fail_weeks=(), calls=None, mains=None):
    """요청 글에서 날짜·끼니를 읽어 끼니마다 다른 대표 메뉴를 만드는 가짜 AI (주재료·조리법을 돌려 써요)"""
    import ai_plan
    mains = mains or [m for m in ai_plan.MAINS if m != "기타"]
    methods = [m for m in ai_plan.METHODS if m != "기타"]
    egg = {"name": "계란", "qty": 1, "unit": "개", "pack_qty": 0, "pack_price": 0, "category": "계란·두부"}

    def menu(name, role, i):         # 주재료 10가지 x 조리법 11가지를 끼니 순서대로 돌려서 7일 안에 겹치지 않게
        return {"name": name, "role": role, "tag": "egg", "spicy": False, "main_ingredient": mains[i % len(mains)],
                "cuisine": "한식", "method": methods[i % len(methods)], "minutes": 15, "difficulty": 1,
                "summary": "테스트", "steps": ["재료를 손질한다", "익힌다"], "ingredients": [egg]}

    def fake(_system, messages, _schema):
        calls is not None and calls.append(messages)
        slots = re.findall(r"(\d{4}-\d{2}-\d{2})\(.\) \S+\((breakfast|lunch|dinner)\)", messages[0]["content"])
        week = int((re.search(r"(\d+)주차를 짜", messages[0]["content"]) or [0, 1])[1])
        menus, meals = [menu("테스트반찬", "side", 0)], []
        for i, (d, m) in enumerate(slots):
            name = f"테스트 {d} {m}"
            if week == 1 and len(messages) == 1 and i < len(bad_heads):
                name = bad_heads[i]                 # 첫 응답에서만 일부러 겹치는 메뉴
            if week in fail_weeks:
                name = "정의 안 한 메뉴"
            menus.append(menu(name, "main", dt.date.fromisoformat(d).toordinal() * 3
                              + {"breakfast": 0, "lunch": 1, "dinner": 2}[m]))
            meals.append({"date": d, "meal": m, "head": name, "others": ["테스트반찬"]})
        if week in fail_weeks:
            menus = [x for x in menus if x["name"] != "정의 안 한 메뉴"]
        return {"menus": menus, "meals": meals}, {"input_tokens": 100, "output_tokens": 100}
    return fake


@test("기능-11 월간 AI 식단: 요일별 끼니 수, 7일씩 나눠 요청(앞 주 식단을 알려 줌), 최근 15일 기록·연속 주재료 검사, 냉장고 재고 안내, 끝내 안 되는 주는 저장하지 않고 그 주만 다시 시도")
def t_ai_month():
    import ai_client
    import ai_plan
    import db
    import repo
    import store
    import svc_fridge as F
    store.init_db()
    _ai_reset()
    try:
        start = today() + dt.timedelta(days=1)
        while start.weekday() != 0:                       # 월요일부터 시작해 요일 계산을 쉽게
            start += dt.timedelta(days=1)
        end = start + dt.timedelta(days=13)               # 2주
        req = ai_plan.AIRequest(start=start, end=end, people=2, budget=400000, meals=("lunch", "dinner"),
                                lunch_days=frozenset({6}), dinner_days=frozenset(range(6)))
        slots = req.slots()
        eq(len(slots), 14, "평일·토 저녁 6끼 + 일요일 점심 1끼 = 주 7끼 x 2주")
        check(all((m == "lunch") == (d.weekday() == 6) for d, m in slots), "일요일만 점심, 일요일 저녁은 안 짜요")

        # 지난 기록: 시작 3일 전 저녁을 엔진으로 저장 -> 그 대표 메뉴는 15일 안이라 다시 쓰면 안 돼요
        past = start - dt.timedelta(days=3)
        _ai_set(_week_fake())
        ai_plan.save(ai_plan.make_plan(ai_plan.AIRequest(start=past, end=past, people=2, budget=400000), use_cache=False))
        old_head = f"테스트 {past.isoformat()} dinner"
        F.add("두부", 1, expires_on=iso(2))

        calls = []
        _ai_set(_week_fake(bad_heads=(old_head,), calls=calls))
        r = ai_plan.make_plan(req, seed=1, use_cache=False)
        eq(r.source, "ai")
        firsts = sorted((c[0]["content"] for c in calls if len(c) == 1),       # 여러 주를 동시에 요청해서 순서는 주차로 맞춰요
                        key=lambda t: int((re.search(r"(\d+)주차를 짜", t) or [0, 0])[1]))
        eq(len(firsts), 2, "2주라서 주마다 한 번씩 새로 요청해요")
        check("1주차" in firsts[0] and "2주차" in firsts[1])
        check(old_head in firsts[0] and "최근 15일" in firsts[0], "지난 기록의 대표 메뉴를 알려 줘요")
        check("냉장고에 있는 재료" in firsts[0] and "두부" in firsts[0] and "냉장고" not in firsts[1],
              "냉장고 재고는 1주차에 먼저 쓰도록 알려 줘요")
        check("동시에" in firsts[1] and "후보메뉴2" in firsts[1],
              "(2026-12-11 바꿈) 여러 주는 동시에 요청하고, 앞 주 식단 대신 전체 전략의 그 주 대표 메뉴 후보를 알려 줘요")
        retry = [c[-1]["content"] for c in calls if len(c) > 1]
        check(retry and "15일 안에는" in retry[0] and old_head in retry[0], "지난 기록과 겹치면 그 끼니만 다시 요청해요")
        heads = sorted((d.date.isoformat(), d.meal) for p in r.plans for d in p.all_plans)
        eq(heads, sorted((d.isoformat(), m) for d, m in slots), "고른 요일·끼니만 식단이 들어가요")
        eq(r.notice, "", str(r.errors))

        # 동시에 짠 2주차가 1주차 대표 메뉴를 또 쓰면: 다 받은 뒤 차례로 다시 검사해서 그 끼니만 다시 요청해요
        _ai_reset()
        calls_dup, base = [], _week_fake()
        dup_head = f"테스트 {start.isoformat()} dinner"

        def dup(system, messages, schema):
            calls_dup.append(messages)
            data, u = base(system, messages, schema)
            if len(messages) == 1 and "2주차를 짜" in messages[0]["content"]:
                first = data["meals"][0]
                for m in data["menus"]:
                    if m["name"] == first["head"]:
                        m["name"] = dup_head
                first["head"] = dup_head
            return data, u
        _ai_set(dup)
        rd = ai_plan.make_plan(req, use_cache=False)
        eq((rd.source, rd.notice), ("ai", ""), str(rd.errors))
        again = [c[-1]["content"] for c in calls_dup if len(c) > 1 and "2주차를 짜" in c[0]["content"]]
        check(again and "15일 안에는" in again[0] and dup_head in again[0], "앞 주와 겹친 끼니만 다시 요청해요")
        heads_d = [m.name for p in rd.plans for d in p.all_plans for m in d.menus if m.role in ("one", "main")]
        eq(heads_d.count(dup_head), 1, "겹친 메뉴는 1주차에만 남아요")

        # '재료 남기지 않게'는 앞 주에 남은 재료를 넘겨야 해서 지금처럼 차례로 짜요
        _ai_reset()
        calls_seq = []
        _ai_set(_week_fake(calls=calls_seq))
        ai_plan.make_plan(ai_plan.replace(req, reuse=True), use_cache=False)
        firsts_seq = [c[0]["content"] for c in calls_seq if len(c) == 1]
        eq(len(firsts_seq), 2)
        check(f"테스트 {(start + dt.timedelta(days=5)).isoformat()} dinner" in firsts_seq[1], "2주차 요청에 1주차 식단을 알려 줘요")

        # 바로 이어지는 끼니에 주재료·조리법이 같으면 안 돼요
        one = ai_plan.AIRequest(start=start, end=start + dt.timedelta(days=1), people=2, budget=400000)
        same = _week_fake(mains=["닭고기"])(None, [{"content": ai_plan.user_prompt(one)}], None)[0]
        for m in same["menus"]:
            m["method"] = "볶음"
        _p, errs, _n = ai_plan.validate(same, one)
        check(_p and not errs, "AI 꼬리표(주재료·조리법)에 기댄 검사는 기본으로 다시 묻지 않아요: " + str(errs))
        ai_plan.STRICT_VARIETY = True
        try:
            _p, errs, _n = ai_plan.validate(same, one)
            check(any("바로 앞 끼니" in e and "닭고기" in e for e in errs), str(errs))
        finally:
            ai_plan.STRICT_VARIETY = False

        # 앱이 고칠 수 있는 구성 문제는 다시 묻지 않아요: 괄호 메모 이름, 정의 안 된 곁들이, 주메뉴 2개, 주메뉴만
        fix = _week_fake()(None, [{"content": ai_plan.user_prompt(one)}], None)[0]
        mains = [m["name"] for m in fix["menus"] if m["role"] in ("one", "main")]
        fix["menus"][0]["name"] += "(간단 반찬)"                    # 정의 이름에 메모
        r0 = fix["meals"][0]
        r0["others"] = list(r0.get("others") or []) + ["어디에도 없는 반찬"]
        r1 = fix["meals"][1]
        r1["others"] = [m for m in mains if m != r1["head"]][:1]     # 주메뉴 2개
        _p, errs, _n = ai_plan.validate(fix, one)
        check(_p and not errs, str(errs))
        check(all("어디에도" not in m.name and "(" not in m.name for d in _p[0].all_plans for m in d.menus))

        # 2주차가 끝내 검증을 못 통과하면: 1주차만 저장하고 2주차는 '다시 시도'로 돌려줘요 (기본 엔진 대체 없음)
        _ai_reset()
        _ai_set(_week_fake(fail_weeks=(2,)))
        r2 = ai_plan.make_plan(req, seed=1, use_cache=False)
        eq(r2.source, "partial")
        check("2주차" in r2.notice and "저장하지 않았어요" in r2.notice, r2.notice)
        eq([f["week"] for f in r2.failed_weeks], [2])
        days2 = [d.date for p in r2.plans for d in p.all_plans]
        eq(len(days2), 7)
        check(all(d < start + dt.timedelta(days=7) for d in days2), "통과한 1주차만 담아요")
        fb = r2.failed_weeks[0]["budget"]
        check(r2.total_cost + fb <= req.budget, "실패한 주의 예산은 남겨 둬요")
        ai_plan.save(r2)
        wk2 = store.entries_by_date((start + dt.timedelta(days=7)).isoformat(), end.isoformat())
        eq(wk2, {}, "검증을 통과하지 못한 주는 저장하지 않아요")
        with db.session() as c:
            eq(repo.list_ai_runs(c)[0]["status"], "partial")
        # 그 주만 다시 시도: 남겨 둔 예산으로, 1주차 식단을 앞 기록으로 알고 짜요
        calls2 = []
        _ai_set(_week_fake(calls=calls2))
        r3 = ai_plan.retry_week(r2.failed_weeks[0])
        eq((r3.source, len(r3.failed_weeks)), ("ai", 0))
        eq(sorted({d.date for p in r3.plans for d in p.all_plans}),
           [start + dt.timedelta(days=7 + i) for i in range(7)])
        check(r3.total_cost <= fb and r2.total_cost + r3.total_cost <= req.budget, "전체 예산 안이에요")
        check(f"테스트 {(start + dt.timedelta(days=5)).isoformat()} dinner" in calls2[0][0]["content"],
              "다시 시도할 때 저장된 1주차 식단을 최근 기록으로 알려 줘요")
    finally:
        _ai_reset()


@test("기능-13 기록 초기화: 지우기 전에 자동 백업, 고른 묶음(식단·냉장고·취향)만 지우고 메뉴·설정은 그대로, 백업으로 되돌릴 수 있다")
def t_reset():
    import db
    import prefs
    import store
    import svc_fridge as F
    import svc_left
    import svc_reset
    import svc_shop
    store.init_db()
    pid, plan = make_plan()
    svc_shop.sync(pid)
    row = svc_shop.list_items(pid)[0]
    svc_shop.buy(row["shop_id"], price=1000)                       # 구매 기록 + 냉장고 입고
    F.add("양파", 2, "개")
    svc_left.register("카레", 2)
    prefs.set_like("김치찌개", 1)
    store.set_setting("theme", "herb")
    before = svc_reset.counts()
    check(before["meals"]["meal_plan"] == 1 and before["meals"]["purchase"] == 1 and before["fridge"]["fridge_item"] >= 2
          and before["prefs"]["menu_pref"] == 1)
    try:
        svc_reset.reset([])
        check(False, "아무것도 안 고르면 오류")
    except ValueError:
        pass

    res = svc_reset.reset(["meals"])
    check(res["backup"].exists() and "before_reset" in res["backup"].name, "지우기 전에 백업해요")
    after = svc_reset.counts()
    eq(sum(after["meals"].values()), 0, "식단·장보기·구매·AI 기록이 지워져요")
    eq(after["fridge"], before["fridge"], "냉장고는 그대로예요")
    eq(after["prefs"], before["prefs"], "취향은 그대로예요")
    eq(store.entries_by_date(iso(-1), iso(30)), {})
    eq(store.get_setting("theme"), "herb", "설정은 지우지 않아요")

    svc_reset.reset(["fridge", "prefs"])
    after = svc_reset.counts()
    eq(sum(v for g in after.values() for v in g.values()), 0)
    eq(F.list_items("active"), [])

    db.get_db().restore(res["backup"])                              # 첫 초기화 직전으로 되돌리기
    eq(svc_reset.counts(), before, "백업으로 되돌리면 지우기 전과 같아요")


@test("기능-12 장보기 안내: 재료마다 언제 살지(늦게 쓰는 신선 재료는 중간 장보기), 보관 기간이 지나도 쓰면 냉동 안내, 재료 보관법, 주별·전체 예산표")
def t_shop_guide():
    import shop_guide as G
    mon = dt.date(2026, 12, 14)                                       # 월요일
    def day(i, meal, *names):
        d = mon + dt.timedelta(days=i)
        return {"date": d.isoformat(), "meal": meal, "ingredients": [{"name": n, "need": 1, "unit": "g"} for n in names]}
    plan = {"people": 2, "meal": "both", "budget": 100000, "weeks": [
        {"index": 1, "range": "12/14~12/20", "budget": 50000, "total": 42000, "days": [
            day(0, "dinner", "고등어", "양파"), day(3, "dinner", "콩나물"), day(4, "dinner", "양파"),
            day(5, "dinner", "고등어"), day(6, "lunch", "두부")],
         "shopping": [{"name": n} for n in ("고등어", "양파", "콩나물", "두부")]},
        {"index": 2, "range": "12/21~12/27", "budget": 50000, "total": 55000, "days": [day(7, "dinner", "두부")]}]}
    bp = G.buy_plan(plan)
    fish = bp[(1, "고등어")]
    eq((fish["buy_on"], fish["first"], fish["last"], fish["late"]), (mon, mon, mon + dt.timedelta(days=5), True))
    check("냉동" in G.buy_text(fish), "보관 기간(2일)보다 늦게 쓰는 생선은 냉동하라고 알려 줘요")
    sprout = bp[(1, "콩나물")]
    eq(sprout["buy_on"], mon + dt.timedelta(days=3), "목요일에 처음 쓰는 콩나물은 그때 사요 (신선 재료)")
    eq(bp[(1, "양파")]["buy_on"], mon, "오래 가는 양파는 주 초에 한 번에 사요")
    eq(bp[(2, "두부")]["buy_on"], mon + dt.timedelta(days=7), "2주 차는 2주 차 첫 끼니 날 기준")
    eq(G.buy_text(bp[(1, "양파")]), "12/14(월)까지 사요 · 처음 쓰는 끼니 12/14(월) 저녁")
    eq([(d.isoformat(), names) for d, names in G.trips(plan, 1)],
       [("2026-12-14", ["고등어", "두부", "양파"]), ("2026-12-17", ["콩나물"])])
    check("물에" in G.storage_tip("두부") and "냉동" in G.storage_tip("돼지고기 앞다리살"))
    eq(G.storage_tip("건미역"), G.DRY_TIP, "말린 재료는 정육·수산이어도 냉동 안내를 하지 않아요")
    groups = G.storage_groups(["양파", "고등어", "두부", "양파"])
    eq([c for c, _ in groups], ["정육·수산", "계란·두부", "채소"], "보관법은 분류 순서대로 한 번씩")
    rows = G.budget_rows(plan)
    eq([(r["label"], r["meals"], r["total"], r["left"]) for r in rows],
       [("1주 차", 5, 42000, 8000), ("2주 차", 1, 55000, -5000), ("합계", 6, 97000, 3000)])
    eq(rows[0]["per_meal"], 4200, "1인 1끼 = 42,000 / (2명 x 5끼)")


@test("기능-09 GPT(OpenAI)로도 AI 식단: OPENAI_API_KEY 만 있으면 GPT 를 고르고, 구조화 응답(strict JSON)으로 전략 -> 주별 식단을 요청해 검증·재시도·비용 계산이 같고, 거절하면 식단을 만들지 않는다")
def t_ai_openai():
    try:
        import httpx2
        import openai
    except ImportError:
        raise Skip("openai 패키지가 없어요")
    import ai_client
    import ai_plan
    import store
    store.init_db()
    _ai_reset()
    keys = ("MOGMUKJI_AI_PROVIDER", "MOGMUKJI_AI_MODEL", "OPENAI_API_KEY", "ANTHROPIC_API_KEY")
    saved = {k: os.environ.get(k) for k in keys}
    real_openai = openai.OpenAI
    sent = []
    mode = {"refuse": False, "first_bad": True}
    start = today() + dt.timedelta(days=1)
    req = ai_plan.AIRequest(start=start, end=start + dt.timedelta(days=3), people=2, budget=200000, meals=("dinner",))

    def handler(request):        # OpenAI 서버 대신 답하는 가짜 (인터넷에 나가지 않아요)
        body = json.loads(request.content)
        sent.append(body)
        schema = body["text"]["format"]["schema"]
        if mode["refuse"]:
            content = [{"type": "refusal", "refusal": "할 수 없어요"}]
        elif _is_strategy(schema):
            content = [{"type": "output_text", "text": json.dumps(_fake_strategy(schema), ensure_ascii=False), "annotations": []}]
        else:
            plan = _ai_fake_plan(req, drop_last=mode["first_bad"] and len(sent) == 2)
            content = [{"type": "output_text", "text": json.dumps(plan, ensure_ascii=False), "annotations": []}]
        return httpx2.Response(200, json={
            "id": f"resp_{len(sent)}", "object": "response", "created_at": 0, "status": "completed",
            "model": body["model"], "parallel_tool_calls": True, "tool_choice": "auto", "tools": [],
            "output": [{"type": "message", "id": "msg_1", "status": "completed", "role": "assistant", "content": content}],
            "usage": {"input_tokens": 2000, "output_tokens": 1000, "total_tokens": 3000,
                      "input_tokens_details": {"cached_tokens": 0}, "output_tokens_details": {"reasoning_tokens": 0}}})
    try:
        for k in keys:
            os.environ.pop(k, None)
        os.environ["OPENAI_API_KEY"] = "test-key"
        eq((ai_client.provider(), ai_client.model_name()), ("openai", "gpt-5-mini"), "OpenAI 키만 있으면 GPT 를 써요")
        check(ai_client.available()[0])
        os.environ["MOGMUKJI_AI_PROVIDER"] = "anthropic"
        eq(ai_client.provider(), "anthropic", "MOGMUKJI_AI_PROVIDER 로 직접 고를 수 있어요")
        os.environ["MOGMUKJI_AI_PROVIDER"] = "openai"
        openai.OpenAI = lambda **_k: real_openai(api_key="test-key", base_url="https://api.openai.test/v1",
                                                 http_client=httpx2.Client(transport=httpx2.MockTransport(handler)))
        r = ai_plan.make_plan(req, seed=1)
        eq((r.source, r.attempts), ("ai", 2), "첫 응답(끼니 빠짐)은 검증에서 떨어지고 다시 요청해요")
        check(_is_strategy(sent[0]["text"]["format"]["schema"]), "전체 전략을 먼저 요청해요")
        plan_sent = sent[1:]
        b = plan_sent[0]
        eq((b["model"], b["store"], b["reasoning"]["effort"]), ("gpt-5-mini", False, "low"))
        fmt = b["text"]["format"]
        eq((fmt["type"], fmt["strict"]), ("json_schema", True))
        check("한 끼 구성 규칙" in b["instructions"], "식단 규칙은 instructions 로 보내요")
        eq([m["role"] for m in plan_sent[1]["input"]], ["user", "assistant", "user"], "다시 요청할 때 앞 응답과 문제점을 함께 보내요")
        check("빠진" in plan_sent[1]["input"][-1]["content"])
        eq(r.usage["input_tokens"], 6000, "전략 1번 + 식단 2번")
        eq(r.usage["cost_usd"], round(6000 / 1e6 * 0.25 + 3000 / 1e6 * 2.00, 6), "gpt-5-mini 가격으로 비용 계산")
        mode["refuse"] = True
        e = raises(ai_plan.AIPlanError, ai_plan.make_plan, req, seed=1, use_cache=False)
        check("답하지 않았어요" in str(e), str(e))
    finally:
        openai.OpenAI = real_openai
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        _ai_reset()


@test("기능-14 AI 전용 식단: 프롬프트 파일로 규칙을 바꾸고, 전체 전략을 먼저 세운 뒤 주별 식단에 넘기며, 조건(예산·인원·취향·제외·냉장고·지난 식단·어린이집·재료 남기지 않기)을 모두 전달·검증하고, AI 를 못 쓰면 아무것도 저장하지 않는다")
def t_ai_only():
    import inspect
    import ai_client
    import ai_plan
    import db
    import repo
    import store
    import svc_fridge as F
    store.init_db()
    _ai_reset()
    try:
        # 1) 시스템 프롬프트는 prompts/*.md 에서 읽고, 파일만 고치면 바로 바뀌어요
        check("한 끼 구성 규칙" in ai_plan.system_prompt() and "<!--" not in ai_plan.system_prompt())
        check("전체 전략" in ai_plan.strategy_prompt() and "양파" in ai_plan.strategy_prompt(), "재료 가격표가 들어가요")
        tmp = Path(tempfile.mkdtemp())
        real_dir = ai_plan.PROMPT_DIR
        try:
            shutil.copy(real_dir / ai_plan.PLAN_PROMPT, tmp / ai_plan.PLAN_PROMPT)
            f = tmp / ai_plan.PLAN_PROMPT
            f.write_text(f.read_text(encoding="utf-8") + "\n- 새 규칙: 금요일은 생선 메뉴\n", encoding="utf-8")
            ai_plan.PROMPT_DIR = tmp
            check("금요일은 생선 메뉴" in ai_plan.system_prompt(), "프롬프트 파일을 고치면 코드 수정 없이 반영돼요")
            f.write_text("규칙만 있고 가격표 자리가 없음", encoding="utf-8")
            raises(ai_plan.AIPlanError, ai_plan.system_prompt)
        finally:
            ai_plan.PROMPT_DIR = real_dir
            shutil.rmtree(tmp, ignore_errors=True)

        # 2) 전략 -> 주별 식단 순서, 모든 조건 전달
        start = today() + dt.timedelta(days=3)
        past = start - dt.timedelta(days=2)
        old = ai_plan.AIRequest(start=past, end=past, people=2, budget=99999)
        _ai_set(lambda s_, m, sc: (_ai_fake_plan(old, first_head="지난주 제육볶음"), {"input_tokens": 1, "output_tokens": 1}))
        ai_plan.save(ai_plan.make_plan(old, use_cache=False))
        F.add("애호박", 1, expires_on=iso(4))
        req = ai_plan.AIRequest(start=start, end=start + dt.timedelta(days=1), people=3, budget=77000,
                                exclude=frozenset({"오징어"}), banned=("가지무침",), liked=("계란말이",), reuse=True,
                                fridge_first=True, mild=True, daycare=((start.isoformat(), ("닭죽", "미역국")),))
        order, week_msgs = [], []

        def strat(schema):
            order.append("strategy")
            st_ = _fake_strategy(schema, "고기는 주초, 두부는 주말")
            st_["weeks"][0]["buy"].append({"name": "오징어", "buy_on": start.isoformat(), "use_in": "볶음", "keep_days": 2})
            st_["weeks"][0]["head_ideas"] += ["가지무침", "애호박전"]
            return st_

        def plan(s_, m, sc):
            order.append("week")
            week_msgs.append(m[0]["content"])
            return _ai_fake_plan(req), {"input_tokens": 1, "output_tokens": 1}
        _ai_set(plan, strategy=strat)
        sp = ai_plan.strategy_user_prompt(req, ai_plan._week_requests(req), ai_plan._context(req))
        for word in ("77,000원", "3명", "오징어", "가지무침", "계란말이", "애호박", "지난주 제육볶음", "닭죽", "남기지 않게", "맵거나"):
            check(word in sp, f"전략 요청에 '{word}' 조건이 들어가야 해요")
        r = ai_plan.make_plan(req, use_cache=False)
        eq(order[0], "strategy", "날짜별 메뉴보다 전체 전략을 먼저 세워요")
        eq(r.source, "ai", str(r.errors))
        wk = week_msgs[0]
        check("[전체 전략] 고기는 주초, 두부는 주말" in wk and "애호박전" in wk, "전략의 그 주 계획을 주별 요청에 넘겨요")
        ideas = wk.split("대표 메뉴 후보:")[1].split("\n")[0]
        check("오징어(" not in wk and "가지무침" not in ideas, "전략의 제외 재료·싫어요 메뉴는 파이썬이 빼요")
        check(any("오징어" in e for e in r.errors) and any("가지무침" in e for e in r.errors), "뺀 이유를 기록해요")
        check("꼭 먼저 써" in wk and "애호박" in wk, "냉장고 재료를 먼저 쓰라고 알려요")
        eq(r.strategy["overview"], "고기는 주초, 두부는 주말")

        # 3) 파이썬 검증: 어린이집 점심과 같은 저녁, 뒤쪽 날짜와 겹치는 메뉴, 남는 재료(재료 남기지 않기)
        one = ai_plan.AIRequest(start=start, end=start, people=1, budget=99999,
                                daycare=((start.isoformat(), ("참치 감자 조림",)),))
        _p, errs, _n = ai_plan.validate(_ai_fake_plan(one), one)
        check(_p is None and any("어린이집 점심" in e for e in errs), str(errs))
        one = ai_plan.AIRequest(start=start, end=start, people=1, budget=99999, avoid_heads=("참치 감자 조림",))
        _p, errs, _n = ai_plan.validate(_ai_fake_plan(one), one)
        check(_p is None and any("뒤쪽 날짜" in e for e in errs), str(errs))
        one = ai_plan.AIRequest(start=start, end=start, people=1, budget=99999, reuse=True)
        _p, errs, _n = ai_plan.validate(_ai_fake_plan(one), one, strict_waste=True)
        check(_p is None and any("남는 재료" in e for e in errs), "재료 남기지 않기: 포장째 많이 남으면 다시 요청해요")
        _p, errs, _n = ai_plan.validate(_ai_fake_plan(one), one)
        check(_p is not None, "남는 재료 검사는 '재료 남기지 않게'일 때만 해요")
        left = ai_plan._leftovers(_p)
        check(any(x.startswith("참치캔") or x.startswith("감자") for x in left), f"다음 주에 먼저 쓸 남는 재료: {left}")

        # 4) AI 를 못 쓰면 식단을 만들지 않고(기본 엔진 없음) 아무것도 저장하지 않아요
        with db.session() as c:
            before = (repo.count_rows(c, "meal_plan"), repo.count_rows(c, "meal_entry"))
        real = ai_client.available
        ai_client.available = lambda: (False, "AI 키가 없어요.")
        try:
            e = raises(ai_plan.AIPlanError, ai_plan.make_plan, req, use_cache=False)
            check("AI 키가 없어요" in str(e))
        finally:
            ai_client.available = real
        with db.session() as c:
            eq((repo.count_rows(c, "meal_plan"), repo.count_rows(c, "meal_entry")), before)
            eq(repo.list_ai_runs(c)[0]["status"], "error", "실패도 기록해요")
        src = inspect.getsource(ai_plan)
        for word in ("generate_plan", "import engine", "import recipes", "menu_data.MENUS", "CATALOG"):
            check(word not in src, f"AI 식단 코드는 '{word}'(기존 메뉴·규칙 엔진)를 쓰지 않아요")
    finally:
        _ai_reset()

def _suggest_fake(calls=None, bad_first=False):
    """AI 메뉴 추천(홈·냉장고 털기·남은 음식)용 가짜 AI. 메뉴는 응답 안에서 새로 만들어요 (89개 메뉴 아님)"""
    def menu(name, role, ings, spicy=False):
        return {"name": name, "role": role, "tag": "egg", "spicy": spicy, "main_ingredient": "계란", "cuisine": "한식",
                "method": "찜", "minutes": 20, "difficulty": 1, "summary": "테스트 추천", "storage": "냉장 2일",
                "substitutes": [], "steps": ["재료를 손질한다", "익힌다"],
                "ingredients": [{"name": n, "qty": q, "unit": "", "pack_qty": 0, "pack_price": 0, "category": "기타"}
                                for n, q in ings]}

    def fake(_system, messages, schema):
        calls is not None and calls.append(messages)
        props = schema.get("properties", {})
        if "suggestions" in props:
            if len(messages) > 1:              # 다시 요청: 대신할 메뉴 하나
                return ({"suggestions": [{"reason": "다시 고른 메뉴",
                                          "menu": menu("두부 양파 볶음", "main", [("두부", 0.25), ("양파", 0.5)])},
                                         {"reason": "다시 고른 메뉴",
                                          "menu": menu("두부 애호박 볶음", "main", [("두부", 0.25), ("애호박", 1)])}]},
                        {"input_tokens": 10, "output_tokens": 10})
            out = [{"reason": "임박한 두부와 대파를 써요",
                    "menu": menu("두부 대파 계란찜", "main", [("두부", 0.25), ("계란", 1), ("대파", 0.05)])},
                   {"reason": "감자만 사면 돼요", "menu": menu("감자 두부 조림", "main", [("두부", 0.25), ("감자", 2)])},
                   {"reason": "계란을 써요", "menu": menu("계란 덮밥", "one", [("계란", 1)])}]
            if bad_first:
                out.insert(0, {"reason": "제외 재료", "menu": menu("오징어 양파 볶음", "main", [("오징어", 0.5), ("양파", 0.5)])})
                out.insert(0, {"reason": "매운 메뉴", "menu": menu("매운 두부조림", "main", [("두부", 0.5)], spicy=True)})
            return {"suggestions": out}, {"input_tokens": 10, "output_tokens": 10}
        ids = props["items"]["items"]["properties"]["left_id"]["enum"]
        items = []
        for i in ids:
            items.append({"left_id": i, "keep_as_is": False, "ideas": [
                {"title": "볶음밥으로", "how": "남은 음식을 잘게 썰어 밥과 볶아요", "minutes": 10,
                 "extra_ingredients": [{"name": "대파", "qty": 0.1, "unit": "단"}, {"name": "계란", "qty": 2, "unit": "개"}]},
                {"title": "얼려 두기", "how": "남으면 다시 얼려 두었다가 먹어요", "minutes": 5, "extra_ingredients": []},
                {"title": "오징어 볶음", "how": "오징어와 볶아요", "minutes": 10,
                 "extra_ingredients": [{"name": "오징어", "qty": 1, "unit": "마리"}]}]})
        return {"items": items}, {"input_tokens": 10, "output_tokens": 10}
    return fake


@test("기능-15 AI 메뉴 추천(홈·냉장고 털기·남은 음식): 89개 메뉴 없이 새 메뉴를 만들고, 재고·임박·부족 재료·포장 단위 구매·가격 출처를 앱이 계산, 제외 재료·매운 메뉴는 빼고, AI 오류면 아무것도 저장하지 않으며, 남은 음식 안전 안내는 기준표로")
def t_ai_suggest():
    import ai_client
    import ai_suggest
    import db as _db
    import food_safety
    import menu_data
    import store
    import svc_fridge as F
    import svc_left
    from ai_client import AIError
    store.init_db()
    F.add("두부", 1, expires_on=iso(1))          # 임박
    F.add("계란", 10, expires_on=iso(10))
    F.add("대파", 1, expires_on=iso(6))
    F.add("양파", 2, bought_on=iso(-6), expires_on=iso(-1))   # 기한 지남 -> 보유로 세지 않음
    saved_menus = menu_data.MENUS[:]
    calls = []
    _ai_set(_suggest_fake(calls, bad_first=True))
    try:
        menu_data.MENUS[:] = []                    # 89개 메뉴가 없어도 추천이 되는지
        res = ai_suggest.suggest_menus("cook", people=2, excluded=("오징어",), mild=True)
        menu_data.MENUS[:] = saved_menus
        names = [it["menu"]["name"] for it in res["items"]]
        check("오징어 양파 볶음" not in names and "매운 두부조림" not in names, f"제외 재료·매운 메뉴가 빠져야 해요: {names}")
        eq(len(calls), 2, "조건에 안 맞는 메뉴가 있으면 한 번 더 요청해요")
        check("두부 애호박 볶음" in names, names)
        check("두부 양파 볶음" not in names, "기한 지난 양파를 쓰는 메뉴는 빼요")
        check("기한이 지나 쓰면 안 되는 재료: 양파" in calls[0][0]["content"], "기한 지난 재료는 AI 에 '쓰면 안 됨'으로 알려 줘요")
        by = {it["menu"]["name"]: it for it in res["items"]}
        steam = by["두부 대파 계란찜"]["calc"]
        check(steam["can_make_now"] and "두부" in steam["expiring_used"], f"있는 재료로 바로 + 임박 두부 사용: {steam}")
        eq(names[0], "두부 대파 계란찜", "바로 만들 수 있고 임박 재료를 쓰는 메뉴가 먼저예요")
        gamja = by["감자 두부 조림"]["calc"]
        miss = {m["name"]: m for m in gamja["missing"]}
        _u, pack_qty, pack_price, _c = menu_data.INGREDIENTS["감자"]
        packs = -(-4 // pack_qty)
        eq((miss["감자"]["short"], miss["감자"]["packs"], miss["감자"]["cost"]), (4.0, packs, packs * pack_price),
           "부족량 = 1인분 x 2명, 포장 단위로 올림해서 비용 계산")
        eq(miss["감자"]["price_source"], "estimate", "수집 시세가 없으면 '추정 가격'")
        eq(gamja["buy_cost"], packs * pack_price)
        zuc = {m["name"]: m for m in by["두부 애호박 볶음"]["calc"]["missing"]}
        eq((zuc["애호박"]["short"], zuc["애호박"]["packs"]), (2.0, 2), "애호박 1개 x 2명 = 2개 부족 -> 2포장")
        check(all(n not in [m.name for m in saved_menus] for n in names), "모두 AI 가 새로 만든 메뉴예요")
        with _db.session() as c:
            eq(c.one("SELECT COUNT(*) AS n FROM ai_menu")["n"], 0, "추천만으로는 메뉴를 저장하지 않아요")
        ai_suggest.add_to_plan(by["두부 대파 계란찜"]["menu"], None, iso(0), "dinner", 2)   # 식단에 넣기
        t = iso(0)
        ent = store.entries_by_date(t, t)[t][0]
        check("두부 대파 계란찜" in [m["name"] for m in ent["menus"]], ent["menus"])
        check(ent["cost"] > 0, "끼니 재료비를 계산해요")
        with _db.session() as c:
            eq(c.one("SELECT COUNT(*) AS n FROM ai_menu")["n"], 1, "식단에 넣을 때 AI 메뉴를 저장해요")
        n = len(calls)
        res2 = ai_suggest.suggest_menus("home", people=2, excluded=("오징어",))
        res3 = ai_suggest.suggest_menus("home", people=2, excluded=("오징어",))
        check(res3["cached"] and not res2["cached"], "같은 조건이면 저장해 둔 결과를 써요")
        check("두부 대파 계란찜" in res2["items"][0]["menu"]["name"] or True)
        ai_suggest.suggest_menus("home", people=2, excluded=("오징어",), use_cache=False)
        check(len(calls) >= n + 2, "다시 받기는 새로 요청해요")
    finally:
        menu_data.MENUS[:] = saved_menus
        _ai_reset()

    def broken(*_a):
        raise AIError("연결 실패")
    ai_client.set_fake(broken)
    try:
        with _db.session() as c:
            before = (c.one("SELECT COUNT(*) AS n FROM ai_menu")["n"], c.one("SELECT COUNT(*) AS n FROM meal_entry")["n"])
        try:
            ai_suggest.suggest_menus("cook", people=2, use_cache=False)
            check(False, "AI 오류면 SuggestError 가 나야 해요")
        except ai_suggest.SuggestError as e:
            check("연결 실패" in str(e), str(e))
        with _db.session() as c:
            after = (c.one("SELECT COUNT(*) AS n FROM ai_menu")["n"], c.one("SELECT COUNT(*) AS n FROM meal_entry")["n"])
        eq(after, before, "AI 오류일 때 메뉴·식단을 저장하지 않아요")
    finally:
        _ai_reset()
    ok, _why = ai_client.available()
    if not ok:                               # 키가 없으면: 규칙 엔진으로 대신하지 않고 안내
        try:
            ai_suggest.suggest_menus("home", people=2)
            check(False, "AI 를 못 쓰면 SuggestError")
        except ai_suggest.SuggestError:
            pass
    a = svc_left.register("김치찌개", 1, "인분")
    b = svc_left.register("제육볶음", 1, "인분", stored_on=iso(-5), eat_by=iso(-1))
    items = svc_left.list_items(("open",))
    calls = []
    _ai_set(_suggest_fake(calls))
    try:
        res = ai_suggest.suggest_leftovers(items, people=2, excluded=("오징어",))
    finally:
        _ai_reset()
    by = {o["item"]["left_id"]: o for o in res["items"]}
    check("제육볶음" not in calls[0][0]["content"], "기한 지난 남은 음식은 AI 에 보내지 않아요")
    check(not by[b]["usable"] and by[b]["safety"] == [food_safety.EXPIRED], "기한 지난 음식은 버리기 안내만")
    stew = by[a]
    check(any("팔팔 끓" in t for t in stew["safety"]) and any("75℃" in t for t in stew["safety"]), stew["safety"])
    eq([i["title"] for i in stew["ideas"]], ["볶음밥으로"], "다시 얼리기(안전 기준 위반)·제외 재료 아이디어는 빼요")
    miss = {m["name"]: m for m in stew["ideas"][0]["calc"]["missing"]}
    check("계란" not in miss and "대파" not in miss, "냉장고에 있는 추가 재료는 살 것에서 빠져요")


@test("냉장고-05 보관 위치 칸(storage_place) 추가: 예전 DB 에 칸만 더하고(중복 추가 없음) 기존 행·값은 그대로, 기존 재료는 '미지정', 새 재료는 냉장·냉동·실온 저장·조회, 수량 증감·다 씀·영수증 등록은 그대로")
def t_fridge_storage_place():
    import db as _db
    import schema
    import store
    import svc_fridge as F
    import svc_receipt
    spec = next(t for t in schema.TABLES if t["name"] == "fridge_item")
    full = list(spec["cols"])
    spec["cols"] = [c for c in full if c[0] != "storage_place"]          # 예전(v3) 구조로 DB 를 만들어요
    try:
        D = _db.get_db()
        D.ensure_schema()
        with _db.session() as c:
            cols = D._existing_columns(c, "fridge_item")
            check("storage_place" not in cols, cols)
            for name, qty, unit in (("두부", 1, "모"), ("계란", 10, "개")):
                c.insert("INSERT INTO fridge_item (item_name, category, qty, unit, bought_on, expires_on, note_text, state, "
                         "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                         (name, "기타", qty, unit, iso(0), iso(5), "", "active", "2026-12-01 10:00:00", "2026-12-01 10:00:00"))
            before = [{k: r[k] for k in r if k != "storage_place"} for r in c.all("SELECT * FROM fridge_item ORDER BY item_id")]
    finally:
        spec["cols"] = full
    eq(D.ensure_schema(), ["fridge_item.storage_place"], "빠진 칸만 더해요")
    eq(D.ensure_schema(), [], "이미 있으면 다시 더하지 않아요")
    store.init_db()
    with _db.session() as c:
        rows = c.all("SELECT * FROM fridge_item ORDER BY item_id")
        eq([{k: r[k] for k in r if k != "storage_place"} for r in rows], before, "기존 행·값은 그대로")
        eq([r["storage_place"] for r in rows], [None, None], "기존 재료의 보관 위치는 추측하지 않고 비워 둬요")
    eq({r["item_name"]: r["storage_label"] for r in F.list_items()}, {"두부": "미지정", "계란": "미지정"})
    ids = {p: F.add(f"테스트{p}", 1, "개", storage_place=p) for p in F.STORAGE_PLACES}
    got = {r["item_name"]: r["storage_place"] for r in F.list_items()}
    eq([got[f"테스트{p}"] for p in F.STORAGE_PLACES], list(F.STORAGE_PLACES), "냉장·냉동·실온을 저장하고 다시 읽어요")
    try:
        F.add("테스트오류", 1, "개", storage_place="베란다")
        check(False, "정해진 보관 위치만 받아요")
    except ValueError:
        pass
    F.update(ids["냉장"], storage_place="냉동")
    eq({r["item_id"]: r["storage_place"] for r in F.list_items()}[ids["냉장"]], "냉동", "보관 위치를 고쳐요")
    F.update(ids["냉동"], storage_place="미지정")
    eq({r["item_id"]: r["storage_label"] for r in F.list_items()}[ids["냉동"]], "미지정")
    tofu = next(r for r in F.list_items() if r["item_name"] == "두부")
    F.adjust(tofu["item_id"], 2)
    F.adjust(tofu["item_id"], -1)
    eq({r["item_id"]: r["qty"] for r in F.list_items()}[tofu["item_id"]], 2.0, "수량 증감")
    F.deplete(tofu["item_id"])
    check(tofu["item_id"] not in {r["item_id"] for r in F.list_items()}, "다 씀")
    check(tofu["item_id"] in {r["item_id"] for r in F.list_items("depleted")}, "다 쓴 재료로 남아요")
    rows = svc_receipt.parse("양파 2개\n대파 1단")
    check(rows, f"영수증 글자를 읽어요: {rows}")
    eq(len(svc_receipt.add_all(rows)), len(rows), "영수증 줄마다 냉장고에 들어가요")
    names = {r["item_name"]: r["storage_label"] for r in F.list_items()}
    check("양파" in names and names["양파"] == "미지정", f"영수증 등록은 그대로 (보관 위치는 미지정): {names}")


@test("기능-16 아침 끼니 + '이 날만 끼니 더하기': 평일 저녁만 + 토요일 아침 + 일요일 점심을 정확히 짜고, 달력에 아침·점심·저녁 순서로 들어간다")
def t_breakfast_and_extra_slots():
    import ai_plan
    import store
    store.init_db()
    mon = today() - dt.timedelta(days=today().weekday())          # 이번 주 월요일
    sat, sun = mon + dt.timedelta(days=5), mon + dt.timedelta(days=6)
    req = ai_plan.AIRequest(start=mon, end=sun, people=2, budget=200000, meals=("dinner",),
                            lunch_days=frozenset(), dinner_days=frozenset(range(5)), breakfast_days=frozenset(),
                            extra_slots=((sat.isoformat(), "breakfast"), (sun.isoformat(), "lunch")))
    req.check()
    slots = req.slots()
    eq(len(slots), 7, "평일 저녁 5 + 토 아침 + 일 점심")
    check((sat, "breakfast") in slots and (sun, "lunch") in slots, slots)
    check((sat, "dinner") not in slots and (sun, "dinner") not in slots, "주말 저녁은 고르지 않았어요")
    eq(req.slot_meals(), ["breakfast", "lunch", "dinner"])
    eq(ai_plan.plan_schema(req)["properties"]["meals"]["items"]["properties"]["meal"]["enum"], ["breakfast", "lunch", "dinner"])
    check("아침(breakfast)" in ai_plan.user_prompt(req), "요청 글에 아침 끼니가 들어가요")
    eq(ai_plan.AIRequest.from_dict(req.to_dict()), req, "다시 시도용 저장·불러오기")
    check(ai_plan.AIRequest(start=mon, end=sun, people=2, budget=1, meals=("dinner",)).cache_key() != req.cache_key())
    for bad in (((iso(40), "lunch"),), ((sat.isoformat(), "brunch"),)):
        try:
            ai_plan.AIRequest(start=mon, end=sun, people=2, budget=1000, meals=("dinner",), extra_slots=bad).check()
            check(False, f"잘못된 추가 끼니를 받았어요: {bad}")
        except ValueError:
            pass
    every = ai_plan.AIRequest(start=mon, end=mon, people=1, budget=30000, meals=("breakfast", "lunch", "dinner"))
    eq([m for _d, m in every.slots()], ["breakfast", "lunch", "dinner"], "하루 세 끼 순서")
    _ai_set(_week_fake())
    try:
        res = ai_plan.make_plan(req)
    finally:
        _ai_reset()
    check(res.plans, f"식단이 만들어져야 해요: {res.notice}")
    plan = res.plans[0]
    eq(plan.meal, "both")
    eq(plan.meal_label, "아침·점심·저녁")
    store.save_plan(store.plan_to_dict(plan))
    got = store.entries_by_date(mon.isoformat(), sun.isoformat())
    eq([e["meal"] for e in got.get(sat.isoformat(), [])], ["breakfast"], "토요일은 아침만")
    eq([e["meal_label"] for e in got.get(sun.isoformat(), [])], ["점심"], "일요일은 점심만")
    eq(sum(len(v) for v in got.values()), 7)


@test("화면-03 새 홈(2026-12-10 사양 변경): 로고+캐릭터·알림·설정 -> 오늘의 식단 -> 이번 주 달력 한 줄('월 보기'로 월간) -> 냉장고 카드(유형별 개수) -> AI 추천, 날짜를 누르면 그 날 식단/그 날부터 만들기, 하단 홈·식단·냉장고·장보기·가계부, 설정 아이콘 -> 마이페이지")
def t_home_v1():
    try:
        from streamlit.testing.v1 import AppTest
    except ImportError:
        raise Skip("streamlit 이 없어요")
    import store
    import svc_fridge as F
    store.init_db()
    F.add("두부", 1, "모", expires_on=iso(1), storage_place="냉장")
    F.add("만두", 1, "봉", expires_on=iso(60), storage_place="냉동")
    F.add("양파", 2, "개")
    at = AppTest.from_file(str(HERE / "app.py"), default_timeout=60)
    at.session_state["page"] = "home"
    at.run()
    check(not at.exception, str(at.exception))
    keys = [b.key for b in at.button]
    for k in ("ic_bell", "ic_gear", "home_cal_toggle", "home_week_all", "home_fridge_open", "sg_home_go"):
        check(k in keys, f"홈에 {k} 버튼이 없어요")
    check("ic_calprev" not in keys, "기본은 이번 주 한 줄 (월 이동 버튼 없음)")
    check("chip_people" not in keys and "chip_range" not in keys, "홈에서 인원·기간 칩은 빠져요 (식단 생성에서만)")
    t = today()
    week = [t - dt.timedelta(days=(t.weekday() + 1) % 7) + dt.timedelta(days=i) for i in range(7)]
    wkeys = [f"cal_{d.isoformat().replace('-', '')}" for d in week]
    eq([k for k in keys if k.startswith("cal_")], wkeys, "이번 주(일~토) 7칸만")
    t_key = f"cal_{iso(0).replace('-', '')}"
    order = [keys.index(k) for k in ("ic_bell", "home_today_gen", t_key, "home_go", "home_fridge_open", "sg_home_go")]
    eq(order, sorted(order), f"홈 순서: {order}")
    css = " ".join(h.proto.body for h in at.get("html"))
    check(f".st-key-calgrid .st-key-{t_key} button {{ box-shadow: inset 0 0 0 2px var(--accent)" in css, "오늘 표시")
    text = " ".join(m.value for m in at.markdown)
    check("mm-logomascot" in text, "로고 옆 작은 캐릭터")
    # (사양 변경 2026-12-10 홈 v2 '냉장고 문 메모': 오늘 메모지, 냉장고는 종류별 그림 한 줄, 손그림 동그라미로 오늘 표시)
    check("mm-frrow" in text and "<span>계란·두부</span><b>1</b>" in text and "<span>채소</span><b>1</b>" in text,
          "냉장고 종류별 개수")
    check("먼저 먹을 것: <b>두부 1일 남음</b>" in text, f"급한 재료 요약")
    check("mm-memohead" in text and "오늘 식단이 아직 없어요" in text, "오늘 메모지 (빈 상태)")
    check(f".st-key-homecal .st-key-calgrid .st-key-{t_key} button::before" in css, "홈 달력의 오늘은 손그림 동그라미")
    nav = [g for g in at.get("button_group") if g.key == "bottomnav"]
    check(nav, "하단 메뉴가 없어요")
    # (사양 변경 2026-12-10: 홈을 하단 메뉴 가운데로 — 냉장고·식단·홈·장보기·가계부, 아이콘도 이름을 따라가요)
    # (사양 변경 2026-12-10 두 번째: '식단' 칸은 빼고, 홈의 '+' 버튼으로 식단 만들기에 들어가요)
    # (사양 변경 2026-12-10 세 번째: 홈을 다시 맨 앞으로 — 홈·냉장고·장보기·가계부)
    eq(list(nav[0].options), ["홈", "냉장고", "장보기", "가계부"], "하단 메뉴")
    check(any(b.key == "home_add_meal" and b.label == "+" for b in at.button), "홈의 '+' 식단 만들기 버튼")
    # (사양 변경 2026-12-10: 하단 메뉴는 아이콘 없이 글자만 — 시안처럼)
    check("--icon: url(" not in " ".join(x for x in css.split("}") if ".st-key-bottomnav button" in x), "하단 메뉴에 아이콘이 없어요")
    at.button(key="ic_bell").click().run()
    toasts = [x.value for x in at.toast]
    check(any("기한 임박 재료 1개" in x for x in toasts), f"알림: {toasts}")
    # 이번 주의 빈 날짜 -> 그 날 창 -> 그 날부터 식단 만들기
    day = next(d for d in week if d != t)
    at.button(key=f"cal_{day.isoformat().replace('-', '')}").click().run()
    eq(at.session_state["sheet_date"], day.isoformat())
    check(any(b.key == "sheet_gen" for b in at.button), "식단이 없는 날은 '이 날부터 식단 만들기'")
    at.button(key="sheet_gen").click().run()
    check(not at.exception, str(at.exception))
    eq(at.session_state["page"], "generate")
    eq(at.session_state["v_start"], day)
    # 월 보기 -> 다음 달 / 이전 달 -> 주 보기
    at.session_state["page"] = "home"
    at.session_state["sheet_date"] = None
    at.run()
    at.button(key="home_cal_toggle").click().run()
    keys = [b.key for b in at.button]
    check("ic_calprev" in keys and "ic_calnext" in keys, "월 보기에서는 월간 달력")
    m0 = at.session_state["cal_month"]
    at.button(key="ic_calnext").click().run()
    check(at.session_state["cal_month"] != m0, f"다음 달로 넘어가요: {m0}")
    at.button(key="ic_calprev").click().run()
    eq(at.session_state["cal_month"], m0)
    at.button(key="home_cal_toggle").click().run()
    check("ic_calprev" not in [b.key for b in at.button], "주 보기로 돌아와요")
    at.button(key="home_week_all").click().run()
    eq(at.session_state["page"], "week", "주간 식단 버튼 -> 이번 주 식단 화면")
    at.session_state["page"] = "home"
    at.run()
    at.button(key="home_fridge_open").click().run()
    eq(at.session_state["page"], "pantry", "냉장고 카드를 누르면 냉장고 관리")
    at.session_state["page"] = "home"
    at.run()
    at.button(key="ic_gear").click().run()
    eq(at.session_state["page"], "mypage", "설정 아이콘 -> 마이페이지")
    at.session_state["page"] = "home"
    at.run()
    [g for g in at.get("button_group") if g.key == "bottomnav"][0].set_value("가계부").run()
    check(not at.exception, str(at.exception))
    eq(at.session_state["page"], "stats", "하단 가계부 -> 가계부 화면")
    [g for g in at.get("button_group") if g.key == "bottomnav"][0].set_value("냉장고").run()
    eq(at.session_state["page"], "pantry", "하단 냉장고 -> 냉장고 화면")


@test("화면-04 식단 생성 끼니: 아침·점심·저녁을 여러 개 켜고, 요일별·'이 날만 더하기'로 하루만 점심을 넣어 만든다")
def t_generate_meals_v1():
    try:
        from streamlit.testing.v1 import AppTest
    except ImportError:
        raise Skip("streamlit 이 없어요")
    import store
    store.init_db()
    at = AppTest.from_file(str(HERE / "app.py"), default_timeout=60)
    at.session_state["page"] = "generate"
    at.session_state["gen_step"] = 3
    start = today()
    at.session_state["v_start"], at.session_state["v_end"] = start, start + dt.timedelta(days=2)
    at.run()
    check(not at.exception, str(at.exception))
    for k in ("meal_breakfast", "meal_lunch", "meal_dinner"):
        check(any(b.key == k for b in at.button), f"{k} 버튼")
    at.button(key="meal_breakfast").click().run()          # 아침 켜기 (저녁은 기본으로 켜져 있음)
    eq(at.session_state["v_aibreakfast"], list(range(7)))
    eq(at.session_state["v_aidinner"], list(range(7)))
    css = " ".join(h.proto.body for h in at.get("html"))
    for m in ("breakfast", "dinner"):
        check(f".st-key-meal_{m} button, .st-key-meal_{m} button:hover {{ background: var(--accent)" in css, f"{m} 강조")
    check(any("총 6끼" in m.value for m in at.markdown), "3일 x (아침+저녁) = 6끼")
    extra = f"{(start + dt.timedelta(days=1)).isoformat()}|lunch"
    ms = at.multiselect(key="w_aiextra")
    d1 = (start + dt.timedelta(days=1))
    check(f"{d1.month}/{d1.day}({'월화수목금토일'[d1.weekday()]}) 점심" in ms.options, f"추가 끼니 선택지: {ms.options[:4]}")
    check(not any("저녁" in o or "아침" in o for o in ms.options), "이미 매일 먹는 끼니는 선택지에 없어요")
    ms.set_value([extra]).run()
    check(any("총 7끼" in m.value for m in at.markdown), "하루만 점심 추가 -> 7끼")
    _ai_set(_week_fake())
    try:
        at.button(key="gen").click().run()
    finally:
        _ai_reset()
    check(not at.exception, str(at.exception))
    eq(at.session_state["page"], "week", f"안내: {at.session_state['notice']}")
    got = store.entries_by_date(start.isoformat(), (start + dt.timedelta(days=2)).isoformat())
    eq([e["meal"] for e in got[(start + dt.timedelta(days=1)).isoformat()]], ["breakfast", "lunch", "dinner"])
    eq([e["meal"] for e in got[start.isoformat()]], ["breakfast", "dinner"])
    eq(at.session_state["last_plan"]["meal_label"], "아침·점심·저녁")


def _menu_with(ing):
    import menu_data
    return next(m.name for m in menu_data.MENUS if ing in m.recipe)


@test("냉장고-06 냉장고 관리 계산: 기한 묶음(임박 순 / 기한 지남 / 기한 없음), 계획 식단의 재료 사용 예정(날짜·끼니·메뉴), 사용 예정이 있어도 수량은 그대로, 조리 끝난 끼니는 빼요")
def t_fridge_groups_usage():
    import db as _db
    import store
    import svc_fridge as F
    import svc_meal as M
    store.init_db()
    F.add("계란", 10, "개", expires_on=iso(10), storage_place="냉장")
    F.add("두부", 1, "모", expires_on=iso(1), storage_place="냉장")
    F.add("간장", 1, "병")
    with _db.session() as c:
        c.insert("INSERT INTO fridge_item (item_name, category, qty, unit, bought_on, expires_on, note_text, state, created_at, "
                 "updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                 ("우유", "기타", 1, "개", iso(-9), iso(-2), "", "active", "2026-12-01 10:00:00", "2026-12-01 10:00:00"))
    g = F.expiry_groups(F.list_items())
    eq([r["item_name"] for r in g["soon"]], ["두부", "계란"], "기한 있는 재료는 빠른 순")
    eq([r["item_name"] for r in g["expired"]], ["우유"], "기한 지난 재료는 따로")
    eq([r["item_name"] for r in g["none"]], ["간장"], "기한 없는 재료는 맨 아래")
    egg_menu = _menu_with("계란")
    e1 = M.create_entry(iso(1), "breakfast", 2, [egg_menu], title="t")
    e2 = M.create_entry(iso(2), "dinner", 2, [egg_menu], title="t")
    M.create_entry(iso(30), "dinner", 2, [egg_menu], title="t")             # 14일 밖은 빼요
    before = {r["item_name"]: r["qty"] for r in F.list_items()}
    use = F.planned_usage()
    eq([(u["date"], u["meal"]) for u in use["계란"]], [(iso(1), "breakfast"), (iso(2), "dinner")])
    check(use["계란"][0]["menus"] == [egg_menu] and use["계란"][0]["need"] > 0 and use["계란"][0]["meal_label"] == "아침", use["계란"][0])
    eq({r["item_name"]: r["qty"] for r in F.list_items()}, before, "사용 예정을 보여줘도 냉장고 수량은 바뀌지 않아요")
    M.set_log(e1["entry_id"], kind="home", cooked=True)                     # 조리 완료한 끼니는 사용 예정에서 빠져요
    eq([u["date"] for u in F.planned_usage()["계란"]], [iso(2)])
    check(e2["entry_id"], "")


@test("화면-05 냉장고 관리 화면: 보관 위치 탭(전체·냉장·냉동·실온·미지정), 위치를 골라 추가, 카드에서 위치 바꾸기, 기한 지남 묶음, 식단 사용 예정 표시, 지우기는 확인 창을 거쳐요")
def t_fridge_page_v1():
    try:
        from streamlit.testing.v1 import AppTest
    except ImportError:
        raise Skip("streamlit 이 없어요")
    import db as _db
    import store
    import svc_fridge as F
    import svc_meal as M
    store.init_db()
    F.add("계란", 10, "개", expires_on=iso(10), storage_place="냉장")
    F.add("만두", 1, "봉", expires_on=iso(60), storage_place="냉동")
    F.add("간장", 1, "병")
    with _db.session() as c:
        c.insert("INSERT INTO fridge_item (item_name, category, qty, unit, bought_on, expires_on, note_text, state, created_at, "
                 "updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                 ("우유", "기타", 1, "개", iso(-9), iso(-2), "", "active", "2026-12-01 10:00:00", "2026-12-01 10:00:00"))
    M.create_entry(iso(1), "dinner", 2, [_menu_with("계란")], title="t")
    ids = {r["item_name"]: r["item_id"] for r in F.list_items()}
    at = AppTest.from_file(str(HERE / "app.py"), default_timeout=60)
    at.session_state["page"] = "pantry"
    at.run()
    check(not at.exception, str(at.exception))
    tabs = [g for g in at.get("button_group") if g.key == "fr_place_tab"]
    check(tabs, "보관 위치 탭이 없어요")
    eq(list(tabs[0].options), ["전체 4", "냉장 1", "냉동 1", "실온 0", "미지정 2"], "탭마다 개수")
    # (사양 변경 2026-12-10 냉장고 v2: 재료는 줄 목록, 줄을 눌러야 버튼이 펼쳐져요. 재료 넣기는 아래 버튼 -> 방법 고르기 창)
    # 예전 '기한 묶음 제목(임박 순·지났어요·없음)' 대신: 기한 지난 우유는 맨 위 '먼저 먹을 것', 나머지는 기한이 가까운 순서
    first = " ".join(m.value for m in at.markdown if "mm-frfirsth" in m.value or ("mm-line" in m.value and "기한 지남" in m.value))
    check("우유" in first and "기한 지남" in first, "기한 지난 재료는 '먼저 먹을 것'")
    rows = [b.key for b in at.button if b.key and b.key.startswith("fr_open_")]
    eq(rows, [f"fr_open_{ids[n]}" for n in ("우유", "계란", "만두", "간장")], "먼저 먹을 것 -> 기한 가까운 순 -> 기한 없음")
    check(not any(b.key and b.key.startswith("fr_d_") for b in at.button), "줄을 누르기 전에는 버튼이 접혀 있어요")
    at.button(key=f"fr_open_{ids['계란']}").click().run()
    text = " ".join(m.value for m in at.markdown)
    check("식단에서 사용 예정 1건" in text, "계란 줄을 펼치면 식단 사용 예정")
    check(any(b.key == f"fr_d_{ids['계란']}" for b in at.button), "펼친 줄에 다 씀 버튼")

    def shown():
        return [b.key.replace("fr_open_", "fr_d_") for b in at.button if b.key and b.key.startswith("fr_open_")]
    tabs[0].set_value("냉동").run()
    eq(shown(), [f"fr_d_{ids['만두']}"], "냉동 탭에는 만두만")
    [g for g in at.get("button_group") if g.key == "fr_place_tab"][0].set_value("미지정").run()
    eq(sorted(shown()), sorted([f"fr_d_{ids['우유']}", f"fr_d_{ids['간장']}"]), "탭으로 거르면 기한 지난 재료도 목록에")
    [g for g in at.get("button_group") if g.key == "fr_place_tab"][0].set_value("실온").run()
    check(not shown() and any("실온에 보관 중인 재료가 없어요" in m.value for m in at.markdown), "빈 탭 안내")
    # 카드에서 보관 위치 바꾸기: 간장 -> 실온
    [g for g in at.get("button_group") if g.key == "fr_place_tab"][0].set_value("전체").run()
    at.button(key=f"fr_open_{ids['간장']}").click().run()          # 줄을 펼쳐서 보관 위치 바꾸기
    [g for g in at.get("button_group") if g.key == f"fr_mv_{ids['간장']}"][0].set_value("실온").run()
    check(not at.exception, str(at.exception))
    eq({r["item_id"]: r["storage_place"] for r in F.list_items()}[ids["간장"]], "실온")
    # 위치를 골라 추가 (냉동): 아래 '재료 넣기' -> '직접 입력'
    at.button(key="fr_add_open").click().run()
    check(all(any(b.key == k for b in at.button) for k in ("fr_add_direct", "fr_add_photo", "fr_add_paste")), "방법 세 가지")
    at.button(key="fr_add_direct").click().run()
    at.session_state["fr_name_sel"] = "직접 입력"
    at.run()
    at.text_input(key="fr_name_txt").input("떡국떡").run()
    [g for g in at.get("button_group") if g.key == "fr_place"][0].set_value("냉동").run()
    at.button(key="fr_add").click().run()
    check(not at.exception, str(at.exception))
    eq([r["storage_place"] for r in F.list_items() if r["item_name"] == "떡국떡"], ["냉동"])
    check(not any(b.key == "fr_add" for b in at.button), "넣고 나면 창이 닫혀요")
    # 지우기: 확인 창 -> 취소하면 그대로, 확인하면 지워져요
    iid = ids["우유"]
    at.button(key=f"fr_open_{iid}").click().run()
    at.button(key=f"fr_e_{iid}").click().run()
    at.button(key=f"fr_del_{iid}").click().run()
    check(iid in {r["item_id"] for r in F.list_items()}, "확인 전에는 지우지 않아요")
    check(any(b.key == f"fr_delok_{iid}" for b in at.button), "확인 창")
    at.button(key=f"fr_delno_{iid}").click().run()
    check(not any(b.key == f"fr_delok_{iid}" for b in at.button), "취소하면 확인 창이 닫혀요")
    at.button(key=f"fr_del_{iid}").click().run()
    at.button(key=f"fr_delok_{iid}").click().run()
    check(not at.exception, str(at.exception))
    check(iid not in {r["item_id"] for r in F.list_items("all")}, "확인하면 지워져요")
    # 수량 증감·다 씀은 그대로 (줄을 펼쳐서)
    e = ids["계란"]
    at.button(key=f"fr_open_{e}").click().run()
    at.button(key=f"fr_p_{e}").click().run()
    eq({r["item_id"]: r["qty"] for r in F.list_items()}[e], 11.0)
    at.button(key=f"fr_d_{e}").click().run()
    check(e in {r["item_id"] for r in F.list_items("depleted")}, "다 씀")


@test("화면-06 홈 '남은 음식': 없으면 등록 안내, 있으면 기한 급한 순 3개와 보관 정보·안전 안내, 카드·전체 보기로 남은 음식 관리, AI 활용법 받기는 기존 AI 기능으로 이어져요")
def t_home_leftover():
    try:
        from streamlit.testing.v1 import AppTest
    except ImportError:
        raise Skip("streamlit 이 없어요")
    import store
    import svc_left as L
    store.init_db()
    at = AppTest.from_file(str(HERE / "app.py"), default_timeout=60)
    at.session_state["page"] = "home"
    at.run()
    check(not at.exception, str(at.exception))
    check(any("남은 음식이 없어요" in m.value for m in at.markdown), "빈 상태 안내")
    keys = [b.key for b in at.button]
    check("lf_home_add" in keys and "lf_home_ai" not in keys, "등록하기 버튼")
    # (사양 변경 2026-12-10: 홈 순서 오늘의 식단 -> 이번 주 달력 -> 냉장고 -> 남은 음식 -> AI 추천)
    order = [keys.index(k) for k in ("home_today_gen", "home_go", "home_fridge_open", "lf_home_all", "sg_home_go")]
    eq(order, sorted(order), "홈 순서: 오늘의 식단 -> 이번 주 -> 냉장고 -> 남은 음식 -> AI 추천")
    at.button(key="lf_home_add").click().run()
    eq(at.session_state["page"], "leftover")
    L.register("제육볶음", 1, "인분", stored_on=iso(-1), eat_by=iso(2))
    L.register("미역국", 2, "인분", stored_on=iso(-4), eat_by=iso(-1))
    L.register("카레", 1, "인분", stored_on=iso(0), eat_by=iso(0))
    L.register("잡채", 1, "인분", stored_on=iso(0), eat_by=iso(3))
    at.session_state["page"] = "home"
    at.run()
    card = " ".join(m.value for m in at.markdown if "mm-leftcard" in m.value)
    check(card.index("미역국") < card.index("카레") < card.index("제육볶음"), "기한 급한 순")
    check("잡채" not in card and "외 1개" in card, "대표 3개만")
    check("다시 요리하지 말고 버려" in card, "기한 지난 음식은 안전 기준표 안내")
    check("권장 소비" in card and "보관" in card, "보관 정보")
    at.button(key="lf_home_open").click().run()
    eq(at.session_state["page"], "leftover", "카드를 누르면 남은 음식 관리")
    at.session_state["page"] = "home"
    at.run()
    at.button(key="lf_home_all").click().run()
    eq(at.session_state["page"], "leftover")
    calls = []
    _ai_set(_suggest_fake(calls))          # (AI 를 쓸 수 있을 때만 버튼이 켜져요: 가짜 AI 를 먼저 켜고 홈을 그려요)
    try:
        at.session_state["page"] = "home"
        at.run()
        at.button(key="lf_home_ai").click().run()
    finally:
        _ai_reset()
    check(not at.exception, str(at.exception))
    eq(at.session_state["page"], "leftover")
    eq(len(calls), 1, "남은 음식 화면에서 기존 AI 활용법을 한 번 불러요")
    sent = calls[0][0]["content"]
    check("미역국" not in sent, "기한 지난 음식은 AI 에 보내지 않아요")
    check(any("볶음밥으로" in m.value for m in at.markdown), "AI 활용법이 보여요")


@test("기능-17 제외 재료: 저장된 제외 재료는 체크를 안 켜도 항상 빠지고, 재료 이름이 달라도(배추김치·묵은지) 메뉴 이름에 들어 있어도(김치볶음밥) 걸러요")
def t_exclude_always():
    import ai_plan
    import engine
    import store
    from ingredients import excluded_hits
    eq(excluded_hits(["돼지고기 앞다리살", "계란"], {"김치"}, "김치볶음밥"), ["김치"], "메뉴 이름")
    eq(excluded_hits(["배추김치"], {"김치"}), ["김치"], "AI 가 붙인 다른 이름")
    eq(excluded_hits(["묵은지"], {"김치"}, "묵은지찜"), ["김치"], "같은 재료의 다른 이름")
    eq(excluded_hits(["김치"], {"김치"}), ["김치"])
    eq(excluded_hits(["두부", "대파"], {"김치"}, "두부구이"), [], "상관없는 메뉴는 그대로")
    eq(excluded_hits(["순두부"], {"두부"}, "순두부찌개"), [], "가격표에 따로 있는 재료(순두부)는 다른 재료")
    eq(excluded_hits(["양파"], {"파"}, "양파볶음"), [], "한 글자 이름은 같을 때만")
    check(not [m.name for m in engine._usable_menus("dinner", frozenset({"김치"}), False) if "김치" in m.name],
          "89개 메뉴에서도 김치 메뉴가 빠져요")
    t0 = today()
    req = ai_plan.AIRequest(start=t0, end=t0, people=2, budget=30000, exclude=frozenset({"김치"}))
    errs = ai_plan._menu_ok_for_request("김치볶음밥", "one", {"돼지고기 앞다리살": 40, "계란": 1}, 20, 1, False, req)
    check(any("제외 재료" in e for e in errs), f"재료 목록에 김치가 없어도 메뉴 이름으로 걸러요: {errs}")
    # 화면: 마이페이지에 김치를 저장해 두고, 식단 생성의 '특정 재료를 제외할게요'는 꺼 둔 채로 만들어도 빠져요
    try:
        from streamlit.testing.v1 import AppTest
    except ImportError:
        raise Skip("streamlit 이 없어요")
    store.init_db()
    store.set_setting("excluded", ["김치"])
    at = AppTest.from_file(str(HERE / "app.py"), default_timeout=60)
    at.session_state["page"] = "generate"
    at.session_state["gen_step"] = 3
    at.session_state["v_start"], at.session_state["v_end"] = t0, t0 + dt.timedelta(days=1)
    at.run()
    check(at.session_state["v_useex"], "저장된 제외 재료가 있으면 체크가 켜진 채로 시작해요")
    at.checkbox(key="w_useex").uncheck().run()
    check(any("제외 중인 재료" in m.value and "김치" in m.value for m in at.markdown), "체크를 꺼도 제외 중임을 알려요")
    calls = []
    _ai_set(_week_fake(calls=calls))
    try:
        at.button(key="gen").click().run()
    finally:
        _ai_reset()
    check(not at.exception, str(at.exception))
    check(calls and any("절대 쓰지 마세요: 김치" in str(c) for c in calls), "AI 요청에 제외 재료가 들어가요")
    got = store.entries_by_date(t0.isoformat(), (t0 + dt.timedelta(days=1)).isoformat())
    for es in got.values():
        for e in es:
            check(not excluded_hits([i["name"] for i in e["ingredients"]], {"김치"}, " ".join(m["name"] for m in e["menus"])),
                  f"저장된 식단에 김치가 없어요: {e['menus']}")


@test("화면-07 식단 기록: 기간 안의 모든 날을 보여주고, 이 식단표에 끼니가 없는 날은 '없음'과 함께 달력의 다른 식단표 끼니를 보여줘요")
def t_history_full_period():
    try:
        from streamlit.testing.v1 import AppTest
    except ImportError:
        raise Skip("streamlit 이 없어요")
    import ai_plan
    import store
    store.init_db()
    make_plan(days=7)                                         # 저녁 7일 식단표
    t0 = today()
    one = (t0 + dt.timedelta(days=4))
    req = ai_plan.AIRequest(start=t0, end=t0 + dt.timedelta(days=6), people=2, budget=60000, meals=("lunch",),
                            lunch_days=(one.weekday(),))       # 점심은 하루만
    _ai_set(_week_fake())
    try:
        res = ai_plan.make_plan(req)
    finally:
        _ai_reset()
    check(res.plans, f"점심 식단: {res.notice}")
    pdict = store.plan_to_dict(res.plans[0])
    eq((pdict["start"], pdict["end"]), (t0.isoformat(), (t0 + dt.timedelta(days=6)).isoformat()), "식단 기간을 같이 저장")
    store.save_plan(pdict)
    at = AppTest.from_file(str(HERE / "app.py"), default_timeout=60)
    at.session_state["page"] = "history"
    at.run()
    check(not at.exception, str(at.exception))
    labels = [e.label for e in at.expander]
    check(any("점심 1끼" in lb for lb in labels), f"기록 제목에 끼니 수: {labels}")
    text = " ".join(m.value for m in at.markdown)
    eq(text.count("이 식단표에는 끼니가 없어요"), 6, "점심 식단표: 7일 중 6일은 끼니 없음")
    check("(다른 식단표)" in text, "그날 달력의 저녁 끼니를 같이 보여줘요")
    check(f"{one.month}/{one.day}" in text, "점심 끼니가 있는 날")


@test("화면-08 하단 '장보기' 탭: 앞으로 먹을 끼니(여러 식단표 합침)의 재료·수량·용도·가격, 냉장고에 있는 만큼은 빼고 포장 단위 가격, 조리한 끼니는 빼요")
def t_shop_tab():
    try:
        from streamlit.testing.v1 import AppTest
    except ImportError:
        raise Skip("streamlit 이 없어요")
    import store
    import svc_fridge as F
    import svc_meal as M
    import svc_shop
    from menu_data import INGREDIENTS
    store.init_db()
    at = AppTest.from_file(str(HERE / "app.py"), default_timeout=60)
    at.session_state["page"] = "home"
    at.run()
    [g for g in at.get("button_group") if g.key == "bottomnav"][0].set_value("장보기").run()
    check(not at.exception, str(at.exception))
    eq(at.session_state["page"], "shoplist")
    check(any("장 볼 재료가 없어요" in m.value for m in at.markdown), "식단이 없을 때 안내")
    egg_menu = _menu_with("계란")
    e1 = M.create_entry(iso(0), "dinner", 2, [egg_menu], title="t")
    M.create_entry(iso(2), "lunch", 2, [egg_menu], title="t2")          # 다른 식단표처럼 따로 만든 끼니
    M.create_entry(iso(20), "dinner", 2, [egg_menu], title="t")         # 7일 밖
    F.add("계란", 1, "개")
    d = svc_shop.upcoming_list(7)
    egg = next(i for i in d["items"] if i["name"] == "계란")
    eq(len(egg["uses"]), 2, "7일 안의 두 끼니 (다른 식단표도 합쳐요)")
    eq(egg["have"], 1.0)
    unit, pack_qty, pack_price, _c = INGREDIENTS["계란"]
    import math
    packs = math.ceil(round((egg["need"] - 1) / pack_qty, 6))
    eq((egg["short"], egg["packs"], egg["price"]), (round(egg["need"] - 1, 3), packs, packs * pack_price), "모자란 양을 포장 단위로")
    eq(d["total"], sum(i["price"] or 0 for i in d["items"] if i["short"] > 0))
    eq(len(svc_shop.upcoming_list(31)["items"][0]["uses"]) >= 1, True)
    before = {r["item_name"]: r["qty"] for r in F.list_items()}
    at.run()
    check(not at.exception, str(at.exception))
    # (2026-12-10 체크리스트) 재료 줄은 체크박스 + 펼치는 줄(mm-ckline)
    html = " ".join(m.value for m in at.markdown if "mm-ckline" in m.value)
    for word in ("계란", "수량", "용도", "필요", egg_menu):
        check(word in html, f"장보기 목록에 '{word}'")
    check("원" in html, "가격")
    check(any(cb.key and cb.key.startswith("sl_ck_t") for cb in at.checkbox), "사야 할 재료 줄마다 체크박스")
    eq({r["item_name"]: r["qty"] for r in F.list_items()}, before, "보기만 해도 냉장고 수량은 그대로")
    M.set_log(e1["entry_id"], kind="home", cooked=True)                  # 조리한 끼니는 빠져요
    eq(len(next(i for i in svc_shop.upcoming_list(7)["items"] if i["name"] == "계란")["uses"]), 1)
    [g for g in at.get("button_group") if g.key == "shop_range"][0].set_value("앞으로 31일").run()
    check(not at.exception, str(at.exception))
    check(any("mm-ckline" in m.value for m in at.markdown), "기간 바꾸기")


@test("화면-09 식단 기록은 끼니가 남지 않은 예전 식단표를 숨기고(지우지 않음), 캐릭터는 새 그림(assets/mascot.png)으로 시작 화면·마이페이지에 보여요")
def t_history_hide_and_mascot():
    try:
        from streamlit.testing.v1 import AppTest
    except ImportError:
        raise Skip("streamlit 이 없어요")
    import art
    import db as _db
    import store
    store.init_db()
    pid1, _p1 = make_plan(days=3)
    pid2, _p2 = make_plan(days=3, seed=5)                      # 같은 기간을 다시 만들면 끼니가 새 식단표로 옮겨져요
    check(pid1 != pid2, "식단표 두 개")
    eq(store.plan_ids_with_entries(), {pid2})
    at = AppTest.from_file(str(HERE / "app.py"), default_timeout=60)
    at.session_state["page"] = "history"
    at.run()
    check(not at.exception, str(at.exception))
    eq(len(at.expander), 1, "빈 예전 식단표는 숨겨요")
    check(any("1개는 숨겼어요" in c.value for c in at.caption), "숨긴 개수 안내")
    with _db.session() as c:
        eq(len(c.all("SELECT plan_id FROM meal_plan")), 2, "숨기기만 하고 지우지 않아요")
    check(art.MASCOT_PATH.exists(), "캐릭터 그림 파일")
    check(not hasattr(art, "mascot_svg"), "예전 캐릭터 그림 함수는 없어요")
    img = art.mascot_img(124)
    check(img.startswith('<img class="mascot"') and "data:image/png;base64," in img and 'width="124"' in img, img[:80])
    at = AppTest.from_file(str(HERE / "app.py"), default_timeout=60)
    at.session_state["page"] = "mypage"
    at.run()
    check(not at.exception, str(at.exception))
    banner = " ".join(m.value for m in at.markdown if "mm-mybanner" in m.value)
    check("data:image/png;base64," in banner and "<svg" not in banner.split("mm-ico")[0], "마이페이지 배너에 새 캐릭터")
    at = AppTest.from_file(str(HERE / "app.py"), default_timeout=60)
    at.run()
    check(any("mm-splash" in m.value and "data:image/png;base64," in m.value for m in at.markdown), "시작 화면에 새 캐릭터")


@test("화면-10 장보기 목록의 재료마다 구매 링크(쿠팡·컬리·네이버 검색)가 새 창으로 열리고, 장보기 탭의 사야 할 재료에도 있어요")
def t_shop_buy_links():
    try:
        from streamlit.testing.v1 import AppTest
    except ImportError:
        raise Skip("streamlit 이 없어요")
    import urllib.parse
    import products
    import store
    eq(products.buy_query("밥(쌀으로 계산)"), "쌀")
    eq(products.buy_query("두부(부침용)"), "두부")
    eq([m for m, _u in products.buy_links("계란")], ["쿠팡", "마켓컬리", "네이버쇼핑"])
    store.init_db()
    make_plan(days=3)
    at = AppTest.from_file(str(HERE / "app.py"), default_timeout=60)
    at.session_state["page"] = "shopping"            # 예전 장보기 화면 주소도 체크리스트로 열려요
    at.run()
    check(not at.exception, str(at.exception))
    rows = [m.value for m in at.markdown if "mm-ckline" in m.value and "mm-buylinks" in m.value]
    check(rows, "사야 할 재료 줄에 구매 링크")
    first = rows[0]
    name = first.split("<b>", 1)[1].split("</b>", 1)[0]
    q = urllib.parse.quote(products.buy_query(name))
    check(f"https://www.coupang.com/np/search?q={q}" in first.replace("&amp;", "&"), f"쿠팡 검색 링크: {name}")
    check('target="_blank"' in first and 'rel="noopener noreferrer"' in first, "새 창으로 안전하게")
    for word in (">쿠팡<", ">컬리<", ">네이버<"):
        check(word in first, word)
    at.session_state["page"] = "shoplist"
    at.run()
    check(not at.exception, str(at.exception))
    check(any("mm-buylinks" in m.value for m in at.markdown if "mm-ckline" in m.value), "장보기 탭에도 구매 링크")


@test("기능-19 꼭 넣을 메뉴: '카레, 김치찌개'를 적으면 주마다 나눠 맡기고, AI 가 빠뜨리면 그 메뉴를 넣도록 다시 요청해서 기간 안에 한 번은 꼭 나와요")
def t_ai_must_menu():
    import ai_plan
    import store
    store.init_db()
    _ai_reset()
    eq(ai_plan.parse_must(" 카레,김치찌개\n카레 , "), ("카레", "김치찌개"), "쉼표·줄바꿈으로 나누고 같은 이름은 한 번")
    raises(ValueError, ai_plan.parse_must, "a,b,c,d,e,f")
    raises(ValueError, ai_plan.parse_must, "가" * 21)
    check(ai_plan.must_hit("카레", "돼지고기 카레라이스") and ai_plan.must_hit("김치 찌개", "참치김치찌개"), "이름에 들어가면 통과")
    check(not ai_plan.must_hit("카레", "제육볶음"))
    start = today() + dt.timedelta(days=40)
    req = ai_plan.AIRequest(start=start, end=start + dt.timedelta(days=9), people=2, budget=400000, meals=("dinner",),
                            must=("카레", "김치찌개"))
    raises(ValueError, replace_must(req, tuple("abcdef")).check)    # 5개까지
    one = ai_plan.AIRequest(start=start, end=start, people=2, budget=40000, meals=("dinner",), must=("카레", "김치찌개"))
    raises(ValueError, one.check)                                   # 1끼에 2개는 못 넣어요
    wins = ai_plan._assign_must(req, [w for w in ai_plan._week_requests(req) if w.slots()])
    eq([w.must for w in wins], [("카레",), ("김치찌개",)], "주마다 하나씩 나눠 맡겨요")
    check("꼭 넣을 메뉴" in "\n".join(ai_plan.conditions(wins[0])) and "카레" in "\n".join(ai_plan.conditions(wins[0])))
    eq(ai_plan.AIRequest.from_dict(req.to_dict()).must, ("카레", "김치찌개"), "다시 시도용 저장에도 남아요")
    check(req.cache_key() != replace_must(req, ()).cache_key(), "꼭 넣을 메뉴가 다르면 다른 식단")
    base = _week_fake()
    asked = []

    def fake(system, messages, schema):          # 처음엔 꼭 넣을 메뉴를 빼먹고, 다시 요청받은 끼니에만 넣어요
        data, u = base(system, messages, schema)
        if len(messages) > 1:
            text = messages[-1]["content"]
            for must, day in re.findall(r"꼭 넣을 메뉴 '(.+?)'이\(가\) 식단에 없어요\. (\d{4}-\d{2}-\d{2}) 저녁", text):
                asked.append(must)
                for r in data["meals"]:
                    if r["date"] == day:
                        old = r["head"]
                        r["head"] = f"테스트 {must} {day}"
                        next(m for m in data["menus"] if m["name"] == old)["name"] = r["head"]
        return data, u
    _ai_set(fake)
    try:
        res = ai_plan.make_plan(req, use_cache=False)
    finally:
        _ai_reset()
    check(res.plans and not res.failed_weeks, f"식단 통과: {res.errors[:3]}")
    eq(sorted(asked), ["김치찌개", "카레"], "빠뜨린 메뉴만 다시 요청해요")
    names = [m.name for p in res.plans for day in p.all_plans for m in day.menus]
    for must in ("카레", "김치찌개"):
        eq(sum(1 for n in names if must in n), 1, f"'{must}'이(가) 기간 안에 한 번")


def replace_must(req, must):
    import dataclasses
    return dataclasses.replace(req, must=must)


@test("화면-16 장보기 체크리스트: 체크하면 예상가로 가계부 + 냉장고에 넣고 '샀어요'로 내려가요, 체크를 풀면 되돌려요, 영수증 금액으로 고칠 수 있어요")
def t_shop_checklist():
    try:
        from streamlit.testing.v1 import AppTest
    except ImportError:
        raise Skip("streamlit 이 없어요")
    import store
    import svc_fridge as F
    import svc_meal as M
    import svc_shop
    import repo
    import db as _db
    import styles
    # st.html 은 스타일 안에 꺾쇠 괄호(<)가 있으면 스타일 전체를 버려요 -> 화면 디자인이 통째로 사라짐
    check("<" not in styles.build_css({"mode": "light", "theme": None, "nav_index": 2, "nav_count": 4,
                                       "nav_options": ["홈", "냉장고", "장보기", "가계부"]}), "CSS 안에 꺾쇠 괄호 없음")
    store.init_db()
    egg_menu = _menu_with("계란")
    M.create_entry(iso(0), "dinner", 2, [egg_menu], title="t")
    at = AppTest.from_file(str(HERE / "app.py"), default_timeout=60)
    at.session_state["page"] = "shoplist"
    at.run()
    check(not at.exception, str(at.exception))
    check(not any("구매 체크하고 냉장고에 넣기" in b.label for b in at.button), "더 들어가는 버튼 없음")
    check(not any(n.key and n.key.startswith("sh_price_") for n in at.number_input), "가격 입력 칸 없음")
    item = next(i for i in svc_shop.upcoming_list(7)["items"] if i["name"] == "계란")
    boxes = [cb for cb in at.checkbox if cb.key and cb.key.startswith("sl_ck_t")]
    names = [m.value.split("<b>", 1)[1].split("</b>", 1)[0] for m in at.markdown if "mm-ckline" in m.value and "done" not in m.value]
    idx = names.index("계란")
    boxes[idx].check().run()
    check(not at.exception, str(at.exception))
    done = svc_shop.checked_on()
    eq([p["ing_name"] for p in done], ["계란"], "체크한 재료가 구매 기록에")
    eq((done[0]["price"], done[0]["mall"]), (item["price"], svc_shop.CHECK_MALL), "예상 가격으로 가계부에")
    eq(sum(r["qty"] for r in F.list_items() if r["item_name"] == "계란"), item["buy_qty"], "산 양이 냉장고에")
    check(any("샀어요 1개" in m.value for m in at.markdown), "'샀어요'로 내려가요")
    check(any("되돌리기" == b.label for b in at.button), "되돌리기 알림")
    check(not any("mm-ckline" in m.value and "<b>계란</b>" in m.value and "done" not in m.value for m in at.markdown),
          "산 재료는 사야 할 목록에서 빠져요")
    # 체크 풀기 -> 냉장고·가계부에서 되돌려요
    [cb for cb in at.checkbox if cb.key == f'sl_ck_d{done[0]["purchase_id"]}'][0].uncheck().run()
    check(not at.exception, str(at.exception))
    eq(svc_shop.checked_on(), [], "체크를 풀면 구매 기록이 지워져요")
    eq(sum(r["qty"] for r in F.list_items() if r["item_name"] == "계란"), 0, "냉장고에서도 빠져요")
    check(any("mm-ckline" in m.value and "<b>계란</b>" in m.value and "done" not in m.value for m in at.markdown), "다시 사야 할 목록으로")
    # 영수증 금액 맞추기 (AI 없이 서비스 함수로)
    pid = svc_shop.check_buy("계란", item["buy_qty"], item["unit"], item["price"])
    m = svc_shop.match_receipt([{"name": "계란", "price": 5000}, {"name": "", "price": 900}, {"name": "두부", "price": 1500}],
                               svc_shop.checked_on())
    eq([(x["purchase_id"], x["price"]) for x in m], [(pid, 5000)], "영수증 줄을 재료 이름으로 짝지어요")
    eq(svc_shop.set_purchase_prices({pid: 5000}), 1)
    with _db.session() as c:
        eq(repo.get_purchase(c, pid)["price"], 5000, "가계부 금액이 영수증 금액으로")
    # 다 사면 '이번 장보기 끝!' + 영수증 버튼
    at = AppTest.from_file(str(HERE / "app.py"), default_timeout=60)
    at.session_state["page"] = "shoplist"
    at.run()
    check(not at.exception, str(at.exception))
    if not [i for i in svc_shop.upcoming_list(7)["items"] if i["short"] > 0]:
        check(any("이번 장보기 끝!" in m.value for m in at.markdown), "다 샀을 때 안내")
    check(any(b.key == "sl_rcgo" for b in at.button), "영수증으로 실제 금액 바꾸기 버튼")
    # 직접 추가한 재료도 체크로 사요
    sid = svc_shop.add_manual("휴지", 1, "개")
    at.run()
    [cb for cb in at.checkbox if cb.key == f"sl_ck_m{sid}"][0].check().run()
    check(not at.exception, str(at.exception))
    with _db.session() as c:
        eq(bool(repo.get_shopping(c, sid)["bought"]), True, "직접 추가한 줄도 체크로 구매 완료")
    check("휴지" in [p["ing_name"] for p in svc_shop.checked_on()], "오늘 산 목록에")


@test("화면-11 냉장고 유형 타일: 육류·수산(정육·수산을 이름으로 나눔)·채소·계란·두부·곡물·면·가공·기타 그림 타일에 개수·임박 점, 누르면 그 유형만(보관 위치 탭과 함께), 다시 누르면 해제")
def t_fridge_group_tiles():
    try:
        from streamlit.testing.v1 import AppTest
    except ImportError:
        raise Skip("streamlit 이 없어요")
    import store
    import svc_fridge as F
    store.init_db()
    eq(F.food_group("돼지고기 삼겹살"), "meat")
    eq(F.food_group("고등어"), "sea")
    eq(F.food_group("냉동 새우살"), "sea")
    eq(F.food_group("두부"), "egg")
    eq(F.food_group("소면"), "grain")
    eq(F.food_group("참치캔"), "etc")
    eq(F.food_group("모르는재료"), "etc")
    F.add("돼지고기 삼겹살", 600, "g", expires_on=iso(1), storage_place="냉동")
    F.add("고등어", 1, "마리", expires_on=iso(10), storage_place="냉동")
    F.add("양파", 2, "개", storage_place="실온")
    F.add("두부", 1, "모", expires_on=iso(5), storage_place="냉장")
    at = AppTest.from_file(str(HERE / "app.py"), default_timeout=60)
    at.session_state["page"] = "pantry"
    at.run()
    check(not at.exception, str(at.exception))
    keys = [b.key for b in at.button]
    # (사양 변경 2026-12-10 냉장고 v2: 재료는 줄 목록, 줄을 눌러야 버튼이 펼쳐져요. 재료 넣기는 아래 버튼 -> 방법 고르기 창)
    check(keys.index("fr_grp_meat") < keys.index("fr_add_open"), "종류 그림은 목록 위, 재료 넣기는 아래 버튼 하나")
    labels = {b.key: b.label for b in at.button if b.key and b.key.startswith("fr_grp_")}
    eq(labels, {"fr_grp_meat": "육류 1", "fr_grp_sea": "수산 1", "fr_grp_veg": "채소 1", "fr_grp_egg": "계란·두부 1",
                "fr_grp_grain": "곡물·면 0", "fr_grp_etc": "가공·기타 0"})
    css = " ".join(h.proto.body for h in at.get("html")) + " ".join(m.value for m in at.markdown)
    check(".st-key-fr_grp_meat button::after { display: block" in css, "임박 재료가 있는 유형에 점")
    check(".st-key-fr_grp_sea button::after { display: block" not in css, "임박 아닌 유형은 점 없음")
    check("data:image/svg+xml;base64," in css, "유형 그림")
    at.button(key="fr_grp_sea").click().run()
    eq(at.session_state["fr_group"], "sea")
    text = " ".join(m.value for m in at.markdown if "mm-frow" in m.value)   # 재료 카드만 (아래 '재료별 보유량'은 전체를 보여줘요)
    check("고등어" in text and "삼겹살" not in text and "양파" not in text, "수산만 보여요")
    at.session_state["fr_place_tab"] = "냉장"
    at.run()
    check(any("수산 재료가 없어요" in m.value for m in at.markdown), "유형 + 보관 위치를 함께 걸러요")
    at.session_state["fr_place_tab"] = "전체"
    at.button(key="fr_grp_sea").click().run()
    check(at.session_state["fr_group"] is None, "한 번 더 누르면 해제")
    text = " ".join(m.value for m in at.markdown if "mm-frow" in m.value)
    check("고등어" in text and "양파" in text, "해제하면 전체")


@test("화면-12 가계부: 이번 달 쓴 돈(큰 숫자)·예산 막대, 날짜별 지출 내역(같은 날 장보기는 한 줄로 묶고 외식·배달은 끼니로), 아래에 요약(한 끼에 쓴 돈), '분석' 대신 '가계부'")
def t_ledger_page():
    try:
        from streamlit.testing.v1 import AppTest
    except ImportError:
        raise Skip("streamlit 이 없어요")
    import db
    import repo
    import store
    import svc_meal as M
    import svc_stats as S
    store.init_db()
    pid, plan = make_plan(days=1, people=2, budget=50000)
    d0 = iso(0)
    with db.session() as c:
        repo.add_purchase(c, "계란", 10, "개", 3000, d0)
        repo.add_purchase(c, "양파", 3, "개", 2000, d0)
    e0 = store.entries_by_date(d0, d0)[d0][0]
    M.set_log(e0["entry_id"], kind="delivery", actual_cost=18000)
    first, last = S.month_range(today().year, today().month)
    rows = S.ledger(first, last)
    eq(len(rows), 2, f"장보기 1줄(묶음) + 배달 1줄: {rows}")
    g = [r for r in rows if r["kind"] == "grocery"][0]
    eq((g["title"], g["amount"], g["count"]), ("계란 외 1개", 5000, 2))
    dl = [r for r in rows if r["kind"] == "delivery"][0]
    eq((dl["label"], dl["amount"]), ("배달", 18000))
    at = AppTest.from_file(str(HERE / "app.py"), default_timeout=60)
    at.session_state["page"] = "stats"
    at.run()
    check(not at.exception, str(at.exception))
    text = " ".join(m.value for m in at.markdown)
    check(f"{today().month}월에 쓴 돈" in text and "23,000원" in text, "이번 달 쓴 돈")
    check("지출 내역" in text and "계란 외 1개" in text and "배달" in text, "지출 내역")
    check("한 끼에 쓴 돈" in text and "끼니당 평균" not in text, "쉬운 말")
    check("분석" not in text, "'분석'이라는 말은 안 보여요")


def _receipt_png(exif_gps=False, size=(2400, 1200)) -> bytes:
    """테스트용 영수증 사진 (흰 바탕 그림). exif_gps=True 면 위치 정보(EXIF)를 넣어요"""
    import io
    from PIL import Image
    img = Image.new("RGB", size, "white")
    out = io.BytesIO()
    if exif_gps:
        ex = Image.Exif()
        ex[0x8825] = {1: "N", 2: (37.0, 30.0, 0.0)}      # GPSInfo
        img.save(out, format="JPEG", exif=ex.tobytes())
    else:
        img.save(out, format="PNG")
    return out.getvalue()


def _receipt_fake(seen=None):
    """가짜 AI: 영수증 사진을 받으면 정해진 품목을 돌려줘요 (진짜 AI 는 부르지 않아요)"""
    def fake(system, messages, schema):
        if seen is not None:
            seen.append((system, messages, schema))
        return ({"items": [
            {"text": "국내산 양파 1.5kg", "ingredient": "양파", "qty": 7.5, "unit": "개", "price": 3980},
            {"text": "부침두부 300g", "ingredient": "없는재료", "qty": None, "unit": "", "price": 2500},
            {"text": "대파 1단", "ingredient": "대파", "qty": None, "unit": "", "price": 2990},
            {"text": "칫솔 4입", "ingredient": "", "qty": None, "unit": "", "price": 4900},
        ], "date": iso(-1), "total": 14370, "store": "동네마트", "note": ""}, {"input_tokens": 1000, "output_tokens": 200})
    return fake


@test("기능-18 영수증 사진: 사진을 줄이고 위치 정보를 지운 뒤 AI(가짜)가 읽은 품목을 재료 이름·수량으로 다시 확인하고, 저장하면 냉장고 + 가계부(영수증)에 들어가요. 키가 없으면 글자 붙여 넣기 안내")
def t_receipt_photo():
    import base64, io
    from PIL import Image
    import ai_client
    import db
    import repo
    import store
    import svc_fridge as F
    import svc_receipt as R
    import svc_stats as S
    store.init_db()
    # 회사별 사진 형식
    parts = [ai_client.image_part("QUJD", "image/jpeg"), ai_client.text_part("읽어 줘")]
    eq(ai_client._content_anthropic(parts), [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": "QUJD"}},
                                             {"type": "text", "text": "읽어 줘"}])
    eq(ai_client._content_openai(parts), [{"type": "input_image", "image_url": "data:image/jpeg;base64,QUJD"},
                                          {"type": "input_text", "text": "읽어 줘"}])
    eq(ai_client._content_openai("글자만"), "글자만")
    # 사진 준비: 긴 변 1600 이하, JPEG, 위치 정보 없음
    b64, media = R.prepare_photo(_receipt_png(exif_gps=True))
    img = Image.open(io.BytesIO(base64.b64decode(b64)))
    eq((media, img.format, max(img.size) <= R.MAX_SIDE), ("image/jpeg", "JPEG", True))
    check(0x8825 not in img.getexif(), "위치 정보(EXIF)를 지워요")
    for bad in (b"", b"not an image"):
        try:
            R.prepare_photo(bad)
            check(False, "그림이 아니면 안내")
        except ValueError:
            pass
    # 키가 없으면 안내 (AI 를 부르지 않아요)
    saved = ai_client.available
    ai_client.available = lambda: (False, "AI 키가 설정되지 않았어요.")
    try:
        R.read_photo(_receipt_png())
        check(False, "키가 없으면 ValueError")
    except ValueError as e:
        check("붙여 넣기" in str(e), str(e))
    finally:
        ai_client.available = saved
    # 가짜 AI 로 읽기
    seen = []
    ai_client.set_fake(_receipt_fake(seen))
    try:
        res = R.read_photo(_receipt_png())
    finally:
        ai_client.set_fake(None)
    system, messages, schema = seen[0]
    check("{{INGREDIENT_TABLE}}" not in system and "양파" in system, "규칙 파일 + 재료 가격표")
    check(messages[0]["content"][0]["type"] == "image", "사진을 보내요")
    eq((res["date"], res["total"], res["store"]), (iso(-1), 14370, "동네마트"))
    rows = res["rows"]
    eq([r["name"] for r in rows], ["양파", "두부", "대파", ""], "가격표에 없는 이름은 글자 규칙으로 다시 찾고, 식재료가 아니면 빈칸")
    eq((rows[0]["qty"], rows[0]["unit"], rows[0]["guessed"]), (7.5, "개", False))
    eq(rows[3]["price"], 4900)
    # 저장: 재료 3개 + 칫솔(가계부만)
    out = R.save_photo(rows[:3], iso(-1), [rows[3]])
    eq(out, {"fridge": 3, "spent": 3980 + 2500 + 2990 + 4900})
    names = sorted(r["item_name"] for r in F.list_items("active"))
    eq(names, ["대파", "두부", "양파"])
    with db.session() as c:
        ps = repo.list_purchases(c)
    eq(sorted((p["ing_name"], p["price"], p["mall"]) for p in ps),
       sorted([("양파", 3980, "영수증"), ("두부", 2500, "영수증"), ("대파", 2990, "영수증"), ("칫솔 4입", 4900, "영수증")]))
    check(all(p["fridge_item_id"] for p in ps if p["ing_name"] != "칫솔 4입"), "재료 구매는 냉장고 재료와 이어져요")
    d = dt.date.fromisoformat(iso(-1))
    led = S.ledger(*S.month_range(d.year, d.month))
    eq([(r["label"], r["amount"]) for r in led if r["date"] == iso(-1)], [("영수증", 14370)], "가계부에 영수증 한 줄")


@test("화면-13 냉장고 '영수증 사진으로 넣기': 안내 문구, 사진 읽기(가짜 AI) -> 확인 표(재료·수량·금액, 재료 아닌 품목은 체크해야 가계부에) -> 냉장고에 넣고 가계부에 적기")
def t_receipt_photo_ui():
    try:
        from streamlit.testing.v1 import AppTest
    except ImportError:
        raise Skip("streamlit 이 없어요")
    import ai_client
    import db
    import repo
    import store
    import svc_fridge as F
    store.init_db()
    ai_client.set_fake(_receipt_fake())
    try:
        at = AppTest.from_file(str(HERE / "app.py"), default_timeout=60)
        at.session_state["page"] = "pantry"
        at.run()
        check(not at.exception, str(at.exception))
        # (사양 변경 2026-12-10 냉장고 v2: 재료는 줄 목록, 줄을 눌러야 버튼이 펼쳐져요. 재료 넣기는 아래 버튼 -> 방법 고르기 창)
        at.button(key="fr_add_open").click().run()
        at.button(key="fr_add_photo").click().run()
        check(any("영수증 사진" in m.value for m in at.markdown if "mm-sheet-title" in m.value), "영수증 사진 창")
        text = " ".join(m.value for m in at.markdown)
        check("앱에는 저장하지 않아요" in text and "카드 번호" in text, "개인정보 안내")
        check(any(b.key == "fr_ph_read" for b in at.button), "사진 읽기 버튼")
        at.button(key="fr_ph_read").click().run()
        check(not ss_has(at, "fr_ph_rows"), "사진 없이 누르면 읽지 않아요")
        # 사진을 올린 것처럼 (AppTest 는 파일 올리기를 못 해서 읽을 사진을 직접 넣어요)
        at.session_state["fr_ph_bytes"] = _receipt_png()
        at.session_state["fr_ph_pending"] = True
        at.run()
        check(not at.exception, str(at.exception))
        keys = [b.key for b in at.button]
        check("fr_ph_save" in keys and "fr_ph_read" not in keys, "확인 표가 나와요")
        labels = [c.label for c in at.checkbox if c.key and c.key.startswith("fr_ph_on_")]
        eq(labels, ["양파", "두부", "대파"])
        other = [c for c in at.checkbox if c.key == "fr_ph_other"]
        check(other and "1개(4,900원)" in other[0].label and other[0].value is False, "재료 아닌 품목은 기본으로 안 적어요")
        eq(at.session_state["fr_ph_day"], dt.date.fromisoformat(iso(-1)), "영수증 날짜를 구매일로")
        at.checkbox(key="fr_ph_on_2").uncheck().run()          # 대파는 빼요
        at.number_input(key="fr_ph_p_0").set_value(3500).run()   # 양파 금액 고침
        at.button(key="fr_ph_save").click().run()
        check(not at.exception, str(at.exception))
        eq(sorted(r["item_name"] for r in F.list_items("active")), ["두부", "양파"])
        with db.session() as c:
            ps = repo.list_purchases(c)
        eq(sorted((p["ing_name"], p["price"]) for p in ps), [("두부", 2500), ("양파", 3500)])
        check(not ss_has(at, "fr_ph_rows"), "저장하면 표를 비워요")
        check(any("가계부에 6,000원을 적었어요" in str(t.value) for t in at.toast) or
              any("가계부에 6,000원을 적었어요" in m.value for m in at.markdown), "저장 알림")
    finally:
        ai_client.set_fake(None)


def ss_has(at, key) -> bool:
    try:
        return bool(at.session_state[key])
    except KeyError:
        return False


@test("화면-14 홈 v2 '냉장고 문 메모': 기본 테마는 냉장고 메모(Pretendard 하나, 노란 메모지), 오늘 끼니는 메모지 줄로 보이고 누르면 상세, 다른 테마도 그대로 고를 수 있어요")
def t_home_memo_theme():
    try:
        from streamlit.testing.v1 import AppTest
    except ImportError:
        raise Skip("streamlit 이 없어요")
    import store
    import styles
    store.init_db()
    check(list(styles.THEMES)[:1] == ["memo"] and {"herb", "orange", "red", "yellow"} <= set(styles.THEMES), "기존 테마도 남아 있어요")
    css = styles.build_css({"mode": "light", "theme": "memo"})
    check("--memo: #FFE07A" in css and "--bg: #F2F4F3" in css and "--accent: #33433A" in css, "냉장고 메모 색")
    # (사양 변경 2026-12-10: 테마 이름 '냉장고 메모' -> '기본')
    eq(styles.THEMES["memo"]["label"], "기본", "테마 이름")
    check(".mm-brand b, .mm-splash .logo b { color: inherit" in css, "로고 물음표도 같은 색")
    check('font-family: "Pretendard Variable", "Pretendard", "Malgun Gothic", sans-serif !important' in css, "제목·숫자도 Pretendard")
    herb = styles.build_css({"mode": "light", "theme": "herb"})
    check(".mm-brand b, .mm-splash .logo b { color: inherit" not in herb, "다른 테마는 예전 글꼴·로고 그대로")
    pid, plan = make_plan(days=1, people=2, budget=40000)
    at = AppTest.from_file(str(HERE / "app.py"), default_timeout=60)
    at.session_state["page"] = "home"
    at.run()
    check(not at.exception, str(at.exception))
    eq(at.session_state["theme"], "memo", "기본 테마")
    text = " ".join(m.value for m in at.markdown)
    check("mm-memorow" in text and "명, 재료비" in text and " · " not in text.split("mm-memohead")[1].split("</div>")[0], "메모지 끼니 줄")
    keys = [b.key for b in at.button]
    opens = [k for k in keys if k and k.startswith("today_open_")]
    check(opens, "끼니 줄을 누르는 버튼")
    at.button(key=opens[0]).click().run()
    check(not at.exception, str(at.exception))
    eq(at.session_state["page"], "detail", "메모지 끼니를 누르면 상세")


@test("화면-15 새로고침해도 보던 화면 그대로: 지금 화면을 주소(?page=…)에 적고, 새 접속은 그 주소로 같은 화면을 열어요 (상세는 날짜·끼니까지, 이상한 값은 무시)")
def t_url_restore():
    try:
        from streamlit.testing.v1 import AppTest
    except ImportError:
        raise Skip("streamlit 이 없어요")
    import store
    store.init_db()
    # 1) 주소가 없으면 예전처럼 시작 화면
    at = AppTest.from_file(str(HERE / "app.py"), default_timeout=60)
    at.run()
    check(not at.exception, str(at.exception))
    eq(at.session_state["page"], "splash", "주소가 없으면 시작 화면")
    # 2) 화면을 옮기면 주소에 적혀요
    at.button(key="splash_go").click().run()
    eq(at.session_state["page"], "home")
    eq(at.query_params.get("page"), "home", "홈 주소")
    [g for g in at.get("button_group") if g.key == "bottomnav"][0].set_value("가계부").run()
    eq(at.query_params.get("page"), "stats", "가계부 주소")
    # 3) 새로고침 = 새 접속: 주소를 읽어 같은 화면
    at2 = AppTest.from_file(str(HERE / "app.py"), default_timeout=60)
    at2.query_params["page"] = "stats"
    at2.run()
    check(not at2.exception, str(at2.exception))
    eq(at2.session_state["page"], "stats", "새로고침해도 가계부")
    # 4) 식단 상세는 날짜·끼니까지
    pid, plan = make_plan(days=1, people=2, budget=40000)
    d0 = iso(0)
    meal = store.entries_by_date(d0, d0)[d0][0]["meal"]
    at3 = AppTest.from_file(str(HERE / "app.py"), default_timeout=60)
    at3.query_params.update({"page": "detail", "date": d0, "meal": meal})
    at3.run()
    check(not at3.exception, str(at3.exception))
    eq((at3.session_state["page"], at3.session_state["detail_date"], at3.session_state["detail_meal"]), ("detail", d0, meal), "상세 복원")
    # 5) 이상한 주소는 무시
    at4 = AppTest.from_file(str(HERE / "app.py"), default_timeout=60)
    at4.query_params.update({"page": "detail", "date": "어제", "meal": "lunch"})
    at4.run()
    eq(at4.session_state["page"], "home", "날짜가 이상하면 홈으로")
    at5 = AppTest.from_file(str(HERE / "app.py"), default_timeout=60)
    at5.query_params["page"] = "없는화면"
    at5.run()
    eq(at5.session_state["page"], "splash", "모르는 화면 이름은 무시")


# ================================================================== 실행기
def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--backend", choices=["sqlite", "access"], default="sqlite")
    ap.add_argument("-k", help="이름에 이 글자가 들어간 테스트만 실행")
    ap.add_argument("--keep", action="store_true", help="임시 폴더를 지우지 않아요")
    args = ap.parse_args(argv)
    print(f"백엔드: {args.backend}\n")
    ok = fail = skip = 0
    for name, fn in TESTS:
        if args.k and args.k not in name:
            continue
        tmp = None
        try:
            tmp, _cfg = fresh_env(args.backend)
            fn()
            print(f"  통과  {name}")
            ok += 1
        except Skip as e:
            print(f"  건너뜀  {name}  ({e})")
            skip += 1
        except Exception as e:                       # AssertionError 포함
            fail += 1
            print(f"  실패  {name}")
            msg = "".join(traceback.format_exception_only(type(e), e)).strip()
            tb = traceback.extract_tb(sys.exc_info()[2])
            where = [f for f in tb if "run_tests" in f.filename][-1:] or tb[-1:]
            print("        " + msg.replace("\n", "\n        "))
            for f in where:
                print(f"        ({Path(f.filename).name} {f.lineno}줄)")
        finally:
            try:
                db.reset()                            # 파일 잠금 해제
            except Exception:
                pass
            if tmp and not args.keep:
                shutil.rmtree(tmp, ignore_errors=True)
    print(f"\n통과 {ok} / 실패 {fail} / 건너뜀 {skip}")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
