"""모먹지? DB 테이블 설계 (Access / SQLite 공통 정의)

한 번 정의해 두면 db.py 가 Access용 / SQLite용 CREATE TABLE 문을 각각 만들어 줍니다.

[컬럼 종류]
  id        자동 번호 기본키          (Access: COUNTER / SQLite: INTEGER PRIMARY KEY AUTOINCREMENT)
  int       정수                      (Access: LONG 32비트. 주의: Access 의 INTEGER 는 16비트라 쓰지 않아요)
  real      소수                      (Access: DOUBLE)
  str:N     짧은 글자 (N<=255)        (Access: TEXT(N))
  text      긴 글자(JSON 등)          (Access: LONGTEXT)
[Access 를 위한 약속]
  - 날짜는 'YYYY-MM-DD', 시각은 'YYYY-MM-DD HH:MM:SS' 글자로 저장 (드라이버마다 달라지는 날짜 형식 문제를 피함)
  - 참/거짓은 0/1 정수
  - 예약어(name, date, type, value ...)는 컬럼 이름으로 쓰지 않음 (아래 RESERVED 로 자동 검사)
  - ON DELETE CASCADE 는 쓰지 않음 (ODBC 로 연결한 Access 에서는 문법 오류가 나요) -> 지우는 순서는 repo.py 에서 지켜요
관계(외래키)
  menu_ingredient -> menu, ingredient / menu_step -> menu
  meal_entry -> meal_plan / entry_menu -> meal_entry / meal_log -> meal_entry / pref_event -> meal_entry
  fridge_item -> ingredient / fridge_log -> fridge_item
  shopping_item -> meal_plan / purchase -> shopping_item, fridge_item
  leftover -> meal_entry (만든 식단, 먹을 식단)
"""

SCHEMA_VERSION = 4   # 3: ai_menu, ai_run 표 추가 / 4: fridge_item.storage_place 칸 추가 (비워도 됨 = 미지정)

# (컬럼 이름, 종류, 옵션)  옵션: "pk" 기본키 / "nn" NOT NULL / ("fk", 테이블, 컬럼)
TABLES = [
    {"name": "schema_info", "cols": [("info_key", "str:50", "pk"), ("info_value", "str:255", "")]},
    {"name": "app_setting", "cols": [("setting_key", "str:80", "pk"), ("setting_value", "text", "")]},
    {"name": "ingredient", "cols": [
        ("ing_id", "id", ""), ("ing_name", "str:50", "nn"), ("unit", "str:10", "nn"), ("pack_qty", "real", "nn"),
        ("pack_price", "int", "nn"), ("category", "str:20", "")],
     "unique": [("ux_ingredient_name", ["ing_name"])]},
    {"name": "menu", "cols": [
        ("menu_id", "id", ""), ("menu_name", "str:50", "nn"), ("role", "str:10", "nn"), ("tag", "str:10", ""),
        ("minutes", "int", ""), ("difficulty", "int", ""), ("summary_text", "str:255", "")],
     "unique": [("ux_menu_name", ["menu_name"])]},
    {"name": "menu_ingredient", "cols": [
        ("menu_id", "int", ("fk", "menu", "menu_id")), ("ing_id", "int", ("fk", "ingredient", "ing_id")),
        ("qty", "real", "nn")], "pk": ["menu_id", "ing_id"]},
    {"name": "menu_step", "cols": [
        ("menu_id", "int", ("fk", "menu", "menu_id")), ("step_no", "int", "nn"), ("step_text", "str:255", "nn")],
     "pk": ["menu_id", "step_no"]},
    {"name": "meal_plan", "cols": [
        ("plan_id", "id", ""), ("created_at", "str:19", "nn"), ("title", "str:60", ""), ("meal", "str:10", "nn"),
        ("people", "int", "nn"), ("day_count", "int", ""), ("budget", "int", ""), ("total_cost", "int", ""),
        ("payload", "text", "")]},
    {"name": "meal_entry", "cols": [
        ("entry_id", "id", ""), ("plan_id", "int", ("fk", "meal_plan", "plan_id")), ("meal_date", "str:10", "nn"),
        ("meal", "str:10", "nn"), ("people", "int", "nn"), ("est_cost", "int", ""), ("payload", "text", "")],
     "unique": [("ux_meal_entry_day", ["meal_date", "meal"])], "index": [("ix_meal_entry_plan", ["plan_id"])]},
    {"name": "entry_menu", "cols": [
        ("entry_id", "int", ("fk", "meal_entry", "entry_id")), ("sort_no", "int", "nn"),
        ("menu_name", "str:50", "nn"), ("role", "str:10", "")], "pk": ["entry_id", "sort_no"]},
    {"name": "fridge_item", "cols": [
        ("item_id", "id", ""), ("ing_id", "int", ("fk", "ingredient", "ing_id")), ("item_name", "str:50", "nn"),
        ("category", "str:20", ""), ("qty", "real", "nn"), ("unit", "str:10", "nn"), ("bought_on", "str:10", ""),
        ("expires_on", "str:10", ""), ("note_text", "str:200", ""), ("state", "str:10", "nn"),
        ("created_at", "str:19", "nn"), ("updated_at", "str:19", ""),
        ("storage_place", "str:10", "")],      # v4: 냉장·냉동·실온 (비어 있으면 '미지정'. 기존 재료는 추측하지 않고 비워 둬요)
     "index": [("ix_fridge_name", ["item_name"])]},
    {"name": "fridge_log", "cols": [
        ("log_id", "id", ""), ("item_id", "int", ("fk", "fridge_item", "item_id")), ("delta", "real", "nn"),
        ("reason", "str:20", "nn"), ("ref_id", "int", ""), ("logged_at", "str:19", "nn")],
     "index": [("ix_fridge_log_item", ["item_id"]), ("ix_fridge_log_ref", ["reason", "ref_id"])]},
    {"name": "shopping_item", "cols": [
        ("shop_id", "id", ""), ("plan_id", "int", ("fk", "meal_plan", "plan_id")), ("week_idx", "int", "nn"),
        ("ing_name", "str:50", "nn"), ("need_qty", "real", "nn"), ("buy_qty", "real", "nn"), ("unit", "str:10", "nn"),
        ("est_price", "int", "nn"), ("bought", "int", "nn"), ("actual_price", "int", ""), ("bought_on", "str:10", ""),
        ("created_at", "str:19", "nn")],
     "index": [("ix_shopping_plan", ["plan_id"]), ("ix_shopping_name", ["ing_name"])]},
    {"name": "purchase", "cols": [
        ("purchase_id", "id", ""), ("shop_id", "int", ("fk", "shopping_item", "shop_id")),
        ("fridge_item_id", "int", ("fk", "fridge_item", "item_id")), ("ing_name", "str:50", "nn"),
        ("qty", "real", "nn"), ("unit", "str:10", "nn"), ("price", "int", "nn"), ("bought_on", "str:10", "nn"),
        ("mall", "str:20", "")],
     "index": [("ix_purchase_day", ["bought_on"]), ("ix_purchase_ing", ["ing_name"])]},
    {"name": "meal_log", "cols": [
        ("log_id", "id", ""), ("entry_id", "int", ("fk", "meal_entry", "entry_id")), ("cooked", "int", "nn"),
        ("eaten", "int", "nn"), ("kind", "str:10", "nn"), ("actual_menu", "str:100", ""), ("actual_cost", "int", ""),
        ("note_text", "str:200", ""), ("stock_deducted", "int", "nn"), ("cost_manual", "int", "nn"),
        ("logged_at", "str:19", "nn"),
        ("updated_at", "str:19", "")],
     "unique": [("ux_meal_log_entry", ["entry_id"])]},
    {"name": "menu_pref", "cols": [
        ("menu_name", "str:50", "pk"), ("liked", "int", "nn"), ("updated_at", "str:19", "")]},
    {"name": "pref_event", "cols": [
        ("event_id", "id", ""), ("menu_name", "str:50", "nn"), ("kind", "str:10", "nn"),
        ("entry_id", "int", ("fk", "meal_entry", "entry_id")), ("event_at", "str:19", "nn")],
     "index": [("ix_pref_event_menu", ["menu_name"])]},
    {"name": "leftover", "cols": [
        ("left_id", "id", ""), ("item_name", "str:60", "nn"), ("kind", "str:10", "nn"), ("qty", "real", "nn"),
        ("unit", "str:10", "nn"), ("stored_on", "str:10", "nn"), ("eat_by", "str:10", "nn"),
        ("source_entry_id", "int", ("fk", "meal_entry", "entry_id")),
        ("used_entry_id", "int", ("fk", "meal_entry", "entry_id")), ("state", "str:10", "nn"),
        ("note_text", "str:200", ""), ("created_at", "str:19", "nn")]},
    # ---- AI 식단 추천 (v3에서 추가: 이미 있는 표는 그대로 두고 이 표들만 새로 만들어요) ----
    {"name": "ai_menu", "cols": [   # AI 가 만든 메뉴 (규칙 엔진 후보에는 섞지 않아요)
        ("ai_menu_id", "id", ""), ("menu_name", "str:50", "nn"), ("role", "str:10", "nn"), ("tag", "str:10", ""),
        ("recipe_json", "text", "nn"), ("info_json", "text", ""), ("model_name", "str:40", ""),
        ("created_at", "str:19", "nn")],
     "unique": [("ux_ai_menu_name", ["menu_name"])]},
    {"name": "ai_run", "cols": [    # AI 호출 기록 (모델·토큰·비용·검증 결과·응답 캐시)
        ("run_id", "id", ""), ("run_kind", "str:10", "nn"), ("cache_key", "str:64", ""), ("model_name", "str:40", ""),
        ("input_tokens", "int", ""), ("output_tokens", "int", ""), ("cost_usd", "real", ""), ("attempts", "int", ""),
        ("status", "str:10", "nn"), ("error_text", "text", ""), ("response_json", "text", ""),
        ("plan_id", "int", ""), ("created_at", "str:19", "nn")],
     "index": [("ix_ai_run_cache", ["cache_key"])]},
]

# Access(Jet/ACE SQL)에서 컬럼·테이블 이름으로 쓰면 문제가 되는 말들 (보수적으로 넓게 잡았어요)
RESERVED = set("""
add all alter and any as asc authorization between by char check column commit constraint count create currency
date datetime day delete desc description distinct double drop else end exists float for foreign from group having
hour in index inner insert int integer into is join key left level like long memo minute month name not note null number
numeric on option or order outer percent primary real references right row second select set short single size
smallint some table text time timestamp to top transform type union unique update user value values varchar view
where with year yes no zone true false password
sql string begin default database current identity if ignore max min sum avg var guid boolean byte decimal money counter
longtext datetime binary parameters pivot procedure grant revoke exec fetch cursor action absolute cascade general
""".split())


def check_schema() -> list:
    """예약어를 이름으로 쓴 곳이 있으면 목록으로 돌려준다 (비어 있어야 정상)."""
    problems = []
    for t in TABLES:
        if t["name"] in RESERVED:
            problems.append(f"테이블 {t['name']}")
        for col, _kind, _opt in t["cols"]:
            if col in RESERVED:
                problems.append(f"{t['name']}.{col}")
        for ix, cols in t.get("unique", []) + t.get("index", []):
            if ix in RESERVED:
                problems.append(f"인덱스 {ix}")
    return problems


def column_type(kind: str, backend: str) -> str:
    base = kind.split(":")[0]
    if backend == "access":
        if base == "id":
            return "COUNTER"
        return {"int": "LONG", "real": "DOUBLE", "text": "LONGTEXT"}.get(base) or f"TEXT({int(kind.split(':')[1])})"
    if base == "id":
        return "INTEGER PRIMARY KEY AUTOINCREMENT"
    return {"int": "INTEGER", "real": "REAL", "text": "TEXT"}.get(base) or f"TEXT"


def create_statements(backend: str) -> list:
    """[(테이블 이름, CREATE TABLE 문), ...] 와 인덱스 문 목록 -> [(종류, 이름, SQL)]"""
    out = []
    for t in TABLES:
        parts, cons = [], []
        pk_cols = t.get("pk", [])
        for col, kind, opt in t["cols"]:
            piece = f"{col} {column_type(kind, backend)}"
            if kind == "id" and backend == "access":
                piece += " PRIMARY KEY"            # COUNTER = 자동 번호
            elif opt == "pk":
                piece += " NOT NULL PRIMARY KEY"   # 컬럼 하나짜리 기본키
            elif opt == "nn":
                piece += " NOT NULL"
            parts.append(piece)
            if isinstance(opt, tuple) and opt[0] == "fk":
                cons.append(f"CONSTRAINT fk_{t['name']}_{col} FOREIGN KEY ({col}) REFERENCES {opt[1]}({opt[2]})")
        if pk_cols:
            cons.insert(0, f"CONSTRAINT pk_{t['name']} PRIMARY KEY ({', '.join(pk_cols)})")
        out.append(("table", t["name"], f"CREATE TABLE {t['name']} ({', '.join(parts + cons)})"))
        for ix, cols in t.get("unique", []):
            out.append(("index", ix, f"CREATE UNIQUE INDEX {ix} ON {t['name']} ({', '.join(cols)})"))
        for ix, cols in t.get("index", []):
            out.append(("index", ix, f"CREATE INDEX {ix} ON {t['name']} ({', '.join(cols)})"))
    return out


_problems = check_schema()
if _problems:   # 설계 실수는 앱을 켜자마자 알려줘요
    raise ValueError("schema.py 오류: 예약어를 이름으로 썼어요 -> " + ", ".join(_problems))
