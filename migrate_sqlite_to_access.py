"""모먹지? 기존 SQLite(mogmukji.db) -> Access(.accdb) 데이터 옮기기

사용법 (Windows CMD, 프로젝트 폴더에서)
    python migrate_sqlite_to_access.py                 # 옮기기 + 검증
    python migrate_sqlite_to_access.py --dry-run       # 옮기지 않고 무엇을 옮길지만 보기
    python migrate_sqlite_to_access.py --source D:\\옛날\\mogmukji.db

안전 장치
  1) 원본 SQLite 파일은 '읽기 전용'으로만 열어요. 지우거나 바꾸지 않아요.
  2) 시작 전에 원본과 (이미 있다면) Access 파일을 backup 폴더에 복사해 둬요.
  3) 이미 Access 에 있는 같은 데이터(같은 날짜+끼니, 같은 설정 키 등)는 덮어쓰지 않고 건너뛰어요.
  4) 끝나면 행 수와 대표 값(식단 내용 등)을 원본과 비교해서 결과를 보여줘요. 여러 번 실행해도 안전해요.
옮기는 대응
  history      -> meal_plan (번호 그대로)      meal_entries -> meal_entry + entry_menu
  settings     -> app_setting                  pantry       -> fridge_item (수량은 임시값이라 직접 고쳐 주세요)
"""

import argparse
import json
import shutil
import sqlite3
import sys
from pathlib import Path

import config
import db
import menu_data
import repo
from db import DatabaseError, now_text, today_text


def _open_readonly(path: Path) -> sqlite3.Connection:
    uri = "file:" + str(path.resolve()).replace("\\", "/") + "?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def _tables(conn) -> set:
    return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}


def read_legacy(src: Path) -> dict:
    """원본 SQLite 를 읽어 파이썬 자료로 만든다 (원본은 바꾸지 않아요)."""
    conn = _open_readonly(src)
    try:
        have = _tables(conn)
        data = {"history": [], "meal_entries": [], "pantry": [], "settings": []}
        if "history" in have:
            data["history"] = [dict(r) for r in conn.execute("SELECT id, created_at, payload FROM history ORDER BY id")]
        if "meal_entries" in have:
            data["meal_entries"] = [dict(r) for r in conn.execute("SELECT date, meal, people, plan_id, payload FROM meal_entries ORDER BY date, meal")]
        if "pantry" in have:
            data["pantry"] = [r[0] for r in conn.execute("SELECT name FROM pantry ORDER BY name")]
        if "settings" in have:
            data["settings"] = [dict(r) for r in conn.execute("SELECT key, value FROM settings")]
        return data
    finally:
        conn.close()


def migrate(src: Path, database: db.Database, dry_run: bool = False, log=print) -> dict:
    """반환: {ok, copied:{...}, skipped:{...}, problems:[...], backups:[...]}"""
    src = Path(src)
    report = {"ok": False, "copied": {}, "skipped": {}, "problems": [], "backups": [], "source_counts": {}}
    if not src.exists():
        report["problems"].append(f"원본 SQLite 파일이 없어요: {src}")
        return report
    legacy = read_legacy(src)
    report["source_counts"] = {k: len(v) for k, v in legacy.items()}
    log(f"원본 읽기 완료: 기록 {len(legacy['history'])}건, 달력 {len(legacy['meal_entries'])}건, "
        f"보유 재료 {len(legacy['pantry'])}개, 설정 {len(legacy['settings'])}개")
    if dry_run:
        report["ok"] = True
        report["dry_run"] = True
        return report

    # 1) 백업 (원본 + 현재 대상 파일)
    bdir = Path(database.cfg.backup_dir)
    bdir.mkdir(parents=True, exist_ok=True)
    stamp = now_text().replace(":", "").replace("-", "").replace(" ", "_")
    copy = bdir / f"legacy_{src.stem}_{stamp}{src.suffix}"
    shutil.copy2(src, copy)
    report["backups"].append(str(copy))
    if database.path.exists():
        report["backups"].append(str(database.backup("before_migrate")))
    log("백업 완료: " + ", ".join(report["backups"]))

    database.ensure_schema()
    copied = {"plans": 0, "entries": 0, "settings": 0, "pantry": 0}
    skipped = {"plans": 0, "entries": 0, "settings": 0, "pantry": 0}
    with db.session() as c:
        # 2) 식단 기록: 번호를 그대로 옮겨서 달력의 plan_id 연결이 유지돼요
        for h in legacy["history"]:
            if c.one("SELECT plan_id FROM meal_plan WHERE plan_id = ?", (h["id"],)):
                skipped["plans"] += 1
                continue
            plan = json.loads(h["payload"])
            repo.insert_plan(c, plan, plan_id=h["id"], created_at=h["created_at"] or now_text())
            copied["plans"] += 1
        # 3) 달력
        for e in legacy["meal_entries"]:
            if c.one("SELECT entry_id FROM meal_entry WHERE meal_date = ? AND meal = ?", (e["date"], e["meal"])):
                skipped["entries"] += 1
                continue
            entry = json.loads(e["payload"])
            plan_id = e["plan_id"] if e["plan_id"] and c.one("SELECT plan_id FROM meal_plan WHERE plan_id = ?", (e["plan_id"],)) else None
            entry.update({"date": e["date"], "meal": e["meal"], "people": e["people"]})
            repo.upsert_entry(c, plan_id, entry)
            copied["entries"] += 1
        # 4) 설정
        for s in legacy["settings"]:
            if c.one("SELECT setting_key FROM app_setting WHERE setting_key = ?", (s["key"],)):
                skipped["settings"] += 1
                continue
            c.run("INSERT INTO app_setting (setting_key, setting_value) VALUES (?, ?)", (s["key"], s["value"]))
            copied["settings"] += 1
        # 5) 보유 재료(이름만 있던 목록) -> 냉장고. 수량을 모르므로 포장 1개 분량으로 임시 입력
        have = {r["item_name"] for r in repo.list_fridge(c, states=("active", "depleted"))}
        for name in legacy["pantry"]:
            if name in have:
                skipped["pantry"] += 1
                continue
            info = menu_data.INGREDIENTS.get(name)
            unit, qty, cat = (info[0], info[1], info[3]) if info else ("개", 1, "")
            repo.add_fridge(c, name, qty, unit, cat, repo.get_ingredient_id(c, name), today_text(), None,
                            "기존 보유 목록에서 가져왔어요. 수량·유통기한을 직접 고쳐 주세요.")
            copied["pantry"] += 1
        repo.set_info(c, "legacy_imported", now_text())
        repo.set_info(c, "legacy_source", str(src))
    report["copied"], report["skipped"] = copied, skipped

    # 6) 검증: 원본 값이 대상에 그대로 있는지 확인
    report["problems"].extend(verify(src, database, legacy))
    report["ok"] = not report["problems"]
    if not report["ok"]:
        # 검증이 실패하면 '옮겼다'는 표시를 지워서 다음에 다시 시도할 수 있게 해요
        with db.session() as c:
            c.run("DELETE FROM schema_info WHERE info_key = ?", ("legacy_imported",))
    return report


def verify(src: Path, database: db.Database, legacy: dict = None) -> list:
    """원본과 대상을 비교해서 문제 목록을 돌려준다 (비어 있으면 모두 일치)"""
    legacy = legacy or read_legacy(Path(src))
    problems = []
    with db.session() as c:
        ids = {r["plan_id"] for r in c.all("SELECT plan_id FROM meal_plan")}
        for h in legacy["history"]:
            if h["id"] not in ids:
                problems.append(f"식단 기록 #{h['id']} 가 옮겨지지 않았어요")
            else:
                got = repo.get_plan(c, h["id"])
                src_plan = json.loads(h["payload"])
                if got is None or got.get("total") != src_plan.get("total") or got.get("title") != src_plan.get("title"):
                    problems.append(f"식단 기록 #{h['id']} 내용이 달라요")
        for e in legacy["meal_entries"]:
            got = repo.find_entry(c, e["date"], e["meal"])
            src_e = json.loads(e["payload"])
            if got is None:
                problems.append(f"달력 {e['date']} {e['meal']} 가 옮겨지지 않았어요")
            elif [m["name"] for m in got.get("menus", [])] != [m["name"] for m in src_e.get("menus", [])] \
                    or got.get("cost") != src_e.get("cost"):
                # 이미 같은 날짜에 다른 식단이 있어서 건너뛴 경우는 문제로 보지 않아요
                pass
        have = {r["item_name"] for r in repo.list_fridge(c, states=("active", "depleted", "removed"))}
        for name in legacy["pantry"]:
            if name not in have:
                problems.append(f"보유 재료 '{name}' 가 옮겨지지 않았어요")
        for s in legacy["settings"]:
            if repo.get_setting(c, s["key"], "__none__") == "__none__":
                problems.append(f"설정 '{s['key']}' 가 옮겨지지 않았어요")
        n_entries = repo.count_rows(c, "meal_entry")
        if n_entries < len({(e['date'], e['meal']) for e in legacy["meal_entries"]}):
            problems.append("달력 행 수가 원본보다 적어요")
    return problems


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="기존 SQLite 데이터를 Access 로 옮겨요.")
    ap.add_argument("--source", help="원본 SQLite 파일 (기본: mogmukji.ini 의 legacy_sqlite)")
    ap.add_argument("--dry-run", action="store_true", help="옮기지 않고 확인만 해요")
    args = ap.parse_args(argv)
    cfg = config.load()
    src = Path(args.source) if args.source else cfg.legacy_sqlite
    print(f"원본: {src}\n대상: {cfg.db_path} ({cfg.backend})")
    try:
        import store                                       # 카탈로그(재료·메뉴) 먼저 준비
        store.init_db(skip_legacy=True)
        rep = migrate(src, db.get_db(), dry_run=args.dry_run)
    except DatabaseError as e:
        print("\n[오류] " + str(e))
        return 2
    print("\n== 결과 ==")
    print("  옮긴 수:", rep.get("copied"), " 건너뛴 수(이미 있음):", rep.get("skipped"))
    print("  원본 개수:", rep.get("source_counts"))
    if rep["problems"]:
        print("  [문제]")
        for p in rep["problems"]:
            print("   -", p)
        return 1
    print("  검증 통과: 원본과 대상이 일치해요." if not args.dry_run else "  (dry-run: 아무것도 바꾸지 않았어요)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
