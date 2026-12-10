"""모먹지? 데이터 접근 계층(맨 아래 층): DB 연결, 쿼리 실행, 테이블 만들기, 백업

- 설정(mogmukji.ini)의 backend 가 access 이면 pyodbc + Microsoft Access(.accdb), sqlite 이면 SQLite 를 씁니다.
- 앱의 다른 코드는 이 파일의 session() 만 쓰고, SQL 은 repo.py 에만 있어요. (DB를 바꿔도 repo.py/db.py 만 손보면 돼요)
- 연결은 '쓸 때 열고 쓰고 나면 바로 닫는' 방식이에요. (Access 파일 잠금과 Streamlit 의 다중 실행 대비)
- SQL 은 항상 ? 자리표시자로 값을 넘기고(SQL 주입 방지), Access 에서 안 되는 문법은 check_portable() 이 막아요.
"""

import datetime as dt
import re
import shutil
import threading
import time
from contextlib import contextmanager
from pathlib import Path

import config
import schema

try:
    import pyodbc
except ImportError:   # Access 를 안 쓰는 환경(SQLite 테스트)에서는 없어도 돼요
    pyodbc = None
import sqlite3


class DatabaseError(Exception):
    """사용자에게 그대로 보여줘도 되는 쉬운 한국어 오류"""


# ---------------------------------------------------------------- Access 호환 문법 검사
_FORBIDDEN = [
    (r"\bLIMIT\b", "LIMIT 대신 파이썬에서 잘라 쓰세요 (Access 는 TOP 을 써요)"),
    (r"\bOFFSET\b", "OFFSET 은 Access 에 없어요"),
    (r"INSERT\s+OR\b", "INSERT OR REPLACE/IGNORE 는 Access 에 없어요 (먼저 조회한 뒤 INSERT 또는 UPDATE)"),
    (r"IF\s+NOT\s+EXISTS", "IF NOT EXISTS 는 Access 에 없어요 (테이블 존재 여부를 먼저 확인)"),
    (r"\bAUTOINCREMENT\b", "AUTOINCREMENT 는 Access 에 없어요 (COUNTER)"),
    (r"\bCOALESCE\b|\bIFNULL\b|\bNVL\b", "COALESCE/IFNULL 은 Access 에 없어요 (파이썬에서 None 처리)"),
    (r"\bRETURNING\b", "RETURNING 은 Access 에 없어요 (SELECT @@IDENTITY)"),
    (r"\|\|", "문자열 이어붙이기(||)는 Access 에 없어요 (&)"),
    (r"\bLIKE\b", "LIKE 와일드카드가 드라이버 설정마다 달라서 쓰지 않아요 (파이썬에서 거르기)"),
    (r"\bCAST\s*\(", "CAST 는 Access 에서 달라요"),
    (r"\bPRAGMA\b", "PRAGMA 는 SQLite 전용이에요"),
    (r"\bTRUE\b|\bFALSE\b", "TRUE/FALSE 대신 1/0 을 쓰세요"),
    (r"\bstrftime\s*\(|\bdatetime\s*\(|\bdate\s*\(", "날짜 함수는 쓰지 않아요 (날짜는 파이썬에서 계산)"),
    (r"[`\"]", "따옴표로 감싼 이름은 쓰지 않아요"),
    (r"\bGROUP_CONCAT\b|\bOVER\s*\(|\bWITH\b", "Access 에 없는 문법이에요"),
]
_FORBIDDEN_RE = [(re.compile(p, re.IGNORECASE), msg) for p, msg in _FORBIDDEN]


def check_portable(sql: str) -> None:
    """Access 에서 안 되는 문법이 들어 있으면 바로 오류를 낸다 (개발 중 실수를 빨리 잡기 위한 검사)."""
    body = re.sub(r"'[^']*'", "''", sql)   # 문자열 리터럴 안은 검사하지 않음
    for rx, msg in _FORBIDDEN_RE:
        if rx.search(body):
            raise ValueError(f"Access 에서 쓸 수 없는 SQL 이에요: {msg}\n  SQL: {sql}")


def now_text() -> str:
    return dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def today_text() -> str:
    return dt.date.today().isoformat()


# ---------------------------------------------------------------- 연결 한 번(= 한 트랜잭션)
class Conn:
    """연결 + 커서를 감싼 작은 도구. 값은 항상 ? 로 넘기고, 결과 행은 {컬럼: 값} 딕셔너리예요."""

    def __init__(self, raw, backend: str):
        self.raw, self.backend = raw, backend

    @staticmethod
    def _clean(params):
        out = []
        for p in params:
            if isinstance(p, bool):
                p = int(p)
            elif isinstance(p, (dt.date, dt.datetime)):
                p = p.isoformat(sep=" ", timespec="seconds") if isinstance(p, dt.datetime) else p.isoformat()
            out.append(p)
        return out

    def _prepare(self, sql: str, params):
        """None 값은 ? 대신 NULL 로 바꿔서 보냅니다. (Access ODBC 드라이버의 None 바인딩 문제를 피하려고)"""
        check_portable(sql)
        params = self._clean(params)
        if None not in params:
            return sql, params
        pieces, keep, it = sql.split("?"), [], iter(params)
        out = [pieces[0]]
        for piece in pieces[1:]:
            v = next(it)
            if v is None:
                out.append("NULL")
            else:
                out.append("?")
                keep.append(v)
            out.append(piece)
        return "".join(out), keep

    def _exec(self, sql, params):
        sql, params = self._prepare(sql, params)
        last = None
        for attempt in range(4):           # 다른 사람이 쓰는 중이라 잠겼을 때 잠깐 기다렸다 다시 시도
            try:
                cur = self.raw.cursor()
                cur.execute(sql, params)
                return cur
            except Exception as e:         # pyodbc.Error / sqlite3.Error
                last = e
                if _is_locked(e) and attempt < 3:
                    time.sleep(0.25 * (attempt + 1))
                    continue
                raise _friendly(e, sql) from e
        raise _friendly(last, sql)

    def all(self, sql: str, params=()) -> list:
        cur = self._exec(sql, params)
        try:
            cols = [d[0].lower() for d in cur.description]
            return [dict(zip(cols, row)) for row in cur.fetchall()]
        finally:
            cur.close()

    def one(self, sql: str, params=()):
        rows = self.all(sql, params)
        return rows[0] if rows else None

    def run(self, sql: str, params=()) -> int:
        """INSERT/UPDATE/DELETE 실행 -> 영향받은 행 수"""
        cur = self._exec(sql, params)
        try:
            return cur.rowcount
        finally:
            cur.close()

    def insert(self, sql: str, params=()) -> int:
        """INSERT 실행 -> 새로 생긴 자동 번호"""
        cur = self._exec(sql, params)
        try:
            if self.backend == "sqlite":
                return cur.lastrowid
        finally:
            cur.close()
        cur2 = self.raw.cursor()
        try:
            cur2.execute("SELECT @@IDENTITY")       # Access: 같은 연결에서 방금 만든 번호
            return int(cur2.fetchone()[0])
        finally:
            cur2.close()


def _is_locked(e: Exception) -> bool:
    msg = str(e).lower()
    return any(w in msg for w in ("locked", "could not update", "currently locked", "database is busy", "잠",
                                  "already in use", "opened exclusively", "prevents it from being opened", "being used by"))


def _friendly(e: Exception, sql: str = "") -> DatabaseError:
    msg = str(e)
    low = msg.lower()
    if _is_locked(e):
        return DatabaseError("다른 프로그램(또는 Access 창)이 데이터베이스를 쓰고 있어요. Access 에서 파일을 열어 두었다면 닫고 다시 시도해 주세요.")
    if "unique" in low or "duplicate" in low or "중복" in msg or "would create duplicate" in low:
        return DatabaseError("이미 같은 데이터가 있어요. (중복 등록은 할 수 없어요)")
    if "foreign key" in low or "related record" in low or "관련" in msg:
        return DatabaseError("다른 데이터와 연결되어 있어서 처리할 수 없어요.")
    if "syntax error" in low or "no such" in low:
        return DatabaseError(f"데이터베이스 명령에 문제가 있어요(개발자 확인 필요): {msg[:160]}")
    return DatabaseError(f"데이터베이스 처리 중 오류가 났어요: {msg[:200]}")


# ---------------------------------------------------------------- 데이터베이스
IDLE_SECONDS = 30.0      # 다 쓴 Access 연결을 다시 쓰려고 보관하는 시간(초)


def _close_quietly(raw) -> None:
    try:
        raw.close()
    except Exception:
        pass


class Database:
    def __init__(self, cfg: config.Config):
        self.cfg = cfg
        self.backend = cfg.backend
        self.path = Path(cfg.db_path)
        # Access 연결을 여는 데 0.2초쯤 걸려서, 다 쓴 연결 하나를 잠깐(IDLE_SECONDS) 보관했다가 다시 써요.
        # (SQLite 는 여는 게 빠르고 스레드끼리 연결을 나눠 쓸 수 없어서 보관하지 않아요)
        self._idle = None            # (연결, 넣은 시각) 또는 None
        self._idle_lock = threading.Lock()
        self._idle_timer = None

    # ---- 파일 준비 ----
    def ensure_file(self) -> None:
        if self.path.exists():
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.backend == "sqlite":
            return                                  # SQLite 는 연결할 때 파일이 자동으로 생겨요
        err = []
        try:
            import msaccessdb                        # 순수 파이썬으로 빈 .accdb 를 만들어 줌 (pip install msaccessdb)
            msaccessdb.create(str(self.path))
            return
        except ImportError:
            err.append("msaccessdb 가 설치되어 있지 않아요 (pip install msaccessdb)")
        except Exception as e:
            err.append(f"msaccessdb 로 만들지 못했어요: {e}")
        try:
            import win32com.client                   # Windows 에 pywin32 가 있으면 ADOX 로 만들 수 있어요
            cat = win32com.client.Dispatch("ADOX.Catalog")
            cat.Create(f"Provider=Microsoft.ACE.OLEDB.12.0;Data Source={self.path};")
            return
        except Exception as e:
            err.append(f"ADOX 로 만들지 못했어요: {e}")
        raise DatabaseError(
            f"Access 파일이 없어요: {self.path}\n"
            "해결 방법 중 하나를 골라 주세요.\n"
            "  1) CMD 에서  pip install msaccessdb  실행 후 앱을 다시 켜기 (자동으로 빈 파일을 만들어요)\n"
            "  2) Access 를 열어 '새 빈 데이터베이스'를 위 경로에 저장하기\n"
            f"  (시도 기록: {' / '.join(err)})")

    def _open_raw(self):
        if self.backend == "sqlite":
            raw = sqlite3.connect(str(self.path), timeout=10)
            raw.execute("PRAGMA foreign_keys = ON")   # 테스트에서도 외래키 위반을 잡기 위해
            return raw
        if pyodbc is None:
            raise DatabaseError("pyodbc 가 설치되어 있지 않아요. CMD 에서  pip install pyodbc  를 실행해 주세요.")
        if not getattr(self, "_driver_ok", False):
            drivers = [d for d in pyodbc.drivers() if d.startswith("Microsoft Access Driver")]
            if self.cfg.driver in pyodbc.drivers():
                self._driver_ok = True
            else:
                self._raise_no_driver(drivers)
        try:
            return pyodbc.connect(f"DRIVER={{{self.cfg.driver}}};DBQ={self.path};", autocommit=False)
        except pyodbc.Error as e:
            raise DatabaseError(f"Access 파일에 연결하지 못했어요: {self.path}\n원인: {str(e)[:200]}\n"
                                "파일이 다른 곳에서 열려 있거나 경로가 틀렸을 수 있어요.") from e

    def _raise_no_driver(self, drivers) -> None:
        raise DatabaseError(
            f"Access ODBC 드라이버('{self.cfg.driver}')를 찾지 못했어요. 지금 보이는 Access 드라이버: {drivers or '없음'}\n"
            "Microsoft Access Database Engine(ACE) 재배포 패키지를 설치하고, Python 과 같은 비트(32/64)인지 확인해 주세요. "
            "드라이버 이름이 다르면 mogmukji.ini 의 driver 를 고쳐 주세요.")

    # ---- 연결 빌리기 / 돌려주기 (Access 만 잠깐 보관해서 다시 써요) ----
    def _acquire(self):
        if self.backend == "access":
            with self._idle_lock:
                idle, self._idle = self._idle, None
            if idle is not None:
                raw, since = idle
                if time.monotonic() - since < IDLE_SECONDS:
                    return raw
                _close_quietly(raw)
        return self._open_raw()

    def _release(self, raw, healthy: bool = True) -> None:
        if self.backend != "access" or not healthy:
            _close_quietly(raw)
            return
        with self._idle_lock:
            old, self._idle = self._idle, (raw, time.monotonic())
            if self._idle_timer is not None:
                self._idle_timer.cancel()
            # 한동안 안 쓰면 닫아서 Access 잠금 파일(.laccdb)이 남지 않게 해요
            self._idle_timer = threading.Timer(IDLE_SECONDS, self.close_idle)
            self._idle_timer.daemon = True
            self._idle_timer.start()
        if old is not None:
            _close_quietly(old[0])

    def close_idle(self) -> None:
        """보관 중인 연결을 닫는다 (백업·복구 전, 테스트 정리, 한동안 안 쓸 때)"""
        with self._idle_lock:
            idle, self._idle = self._idle, None
            if self._idle_timer is not None:
                self._idle_timer.cancel()
                self._idle_timer = None
        if idle is not None:
            _close_quietly(idle[0])

    @contextmanager
    def session(self):
        """한 번의 작업 단위. 정상 종료하면 커밋, 오류가 나면 되돌려요.
        화면 한 번을 그리는 동안(begin_run ~ end_run)에는 연결 하나를 같이 쓰고,
        그 밖(버튼 콜백 등)에서는 보관해 둔 연결을 빌려 쓰거나 새로 열어요.
        (Access 는 연결을 여는 데 0.2초쯤 걸려서, 매번 새로 열면 화면이 느려져요.)"""
        self.ensure_file()
        shared = getattr(_local, "raw", None)
        if shared is not None and getattr(_local, "owner", None) is self:
            raw, owned = shared, False
        else:
            raw, owned = self._acquire(), True
        conn = Conn(raw, self.backend)
        healthy = True
        try:
            yield conn
            raw.commit()
        except Exception:
            try:
                raw.rollback()
            except Exception:
                healthy = False             # 되돌리기도 실패한 연결은 다시 쓰지 않아요
            raise
        finally:
            if owned:
                self._release(raw, healthy)

    def begin_run(self) -> None:
        """화면을 그리기 시작할 때 부르면, end_run 까지 이 스레드의 모든 session() 이 같은 연결을 써요."""
        self.end_run()
        _local.raw, _local.owner = self._acquire(), self

    def end_run(self) -> None:
        raw = getattr(_local, "raw", None)
        _local.raw, _local.owner = None, None
        if raw is not None:
            self._release(raw)

    # ---- 테이블 만들기 ----
    def _existing_tables(self, conn: Conn) -> set:
        if self.backend == "sqlite":
            return {r["name"].lower() for r in conn.all("SELECT name FROM sqlite_master WHERE type = 'table'")}
        cur = conn.raw.cursor()
        try:
            return {row.table_name.lower() for row in cur.tables(tableType="TABLE")}
        finally:
            cur.close()

    def _existing_indexes(self, conn: Conn) -> set:
        if self.backend == "sqlite":
            return {r["name"].lower() for r in conn.all("SELECT name FROM sqlite_master WHERE type = 'index'")}
        found = set()
        cur = conn.raw.cursor()
        try:
            for t in schema.TABLES:
                try:
                    for row in cur.statistics(t["name"]):
                        if row.index_name:
                            found.add(row.index_name.lower())
                except Exception:
                    pass
        finally:
            cur.close()
        return found

    def ensure_schema(self) -> list:
        """없는 테이블/인덱스만 만든다 (있는 것은 그대로 둠 = 기존 데이터 보존). 새로 만든 테이블 이름 목록을 돌려줌."""
        created = []
        with self.session() as conn:
            have = self._existing_tables(conn)
            indexes = self._existing_indexes(conn)
            # Access 에서 인덱스 목록을 읽지 못하는 환경이면(권한 등) 기존 표에는 인덱스를 다시 만들려 하지 않아요
            can_see_indexes = self.backend == "sqlite" or bool(indexes)
            new_tables = set()
            for kind, name, sql in schema.create_statements(self.backend):
                if kind == "table":
                    if name.lower() not in have:
                        self._ddl(conn, sql)
                        created.append(name)
                        new_tables.add(name)
                    else:
                        created += self._add_missing_columns(conn, name)
                    continue
                table = re.search(r"\bON\s+(\w+)", sql).group(1)
                if table in new_tables or (can_see_indexes and name.lower() not in indexes):
                    try:
                        self._ddl(conn, sql)
                    except DatabaseError:
                        if self.backend == "sqlite":
                            raise
        return created

    def _existing_columns(self, conn: Conn, table: str) -> set:
        cur = conn.raw.cursor()          # (PRAGMA 는 SQLite 전용이라 공용 conn.all 검사를 거치지 않고 직접 읽어요)
        try:
            if self.backend == "sqlite":
                cur.execute(f"PRAGMA table_info({table})")
                return {row[1].lower() for row in cur.fetchall()}
            return {row.column_name.lower() for row in cur.columns(table=table)}
        finally:
            cur.close()

    def _add_missing_columns(self, conn: Conn, table: str) -> list:
        """이미 있는 표에 schema.py 에서 새로 생긴 칸만 더한다 (ALTER TABLE ... ADD COLUMN).
        - 있는 칸은 건드리지 않고, 기존 행의 값도 바꾸지 않아요 (새 칸은 비어 있음 = NULL).
        - 비워 둘 수 없는 칸(NOT NULL·기본키·연결)은 기존 행에 값을 지어내야 해서 자동으로 더하지 않고 오류로 알려요.
        반환: ["표.칸", ...]"""
        spec = next(t for t in schema.TABLES if t["name"] == table)
        have = self._existing_columns(conn, table)
        added = []
        for col, kind, opt in spec["cols"]:
            if col.lower() in have:
                continue
            if opt or kind == "id":
                raise DatabaseError(f"{table}.{col} 칸은 비워 둘 수 없는 칸이라 자동으로 더하지 않았어요. 개발자에게 알려 주세요.")
            self._ddl(conn, f"ALTER TABLE {table} ADD COLUMN {col} {schema.column_type(kind, self.backend)}")
            added.append(f"{table}.{col}")
        return added

    def _ddl(self, conn: Conn, sql: str) -> None:
        try:
            cur = conn.raw.cursor()
            cur.execute(sql)
            cur.close()
            if self.backend == "access":
                conn.raw.commit()          # Access 는 DDL 뒤에 바로 커밋해 두는 편이 안전해요
        except Exception as e:
            raise DatabaseError(f"테이블 만들기에 실패했어요: {str(e)[:160]}  (SQL: {sql[:120]})") from e

    # ---- 백업 / 복구 ----
    def backup(self, label: str = "") -> Path:
        """DB 파일을 backup 폴더로 복사한다. 반환: 백업 파일 경로"""
        if not self.path.exists():
            raise DatabaseError("백업할 데이터베이스 파일이 아직 없어요.")
        self.close_idle()                   # 보관 중인 연결을 닫고 복사해요
        d = Path(self.cfg.backup_dir)
        d.mkdir(parents=True, exist_ok=True)
        stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
        base = f"{self.path.stem}_{stamp}{('_' + label) if label else ''}"
        dest, n = d / f"{base}{self.path.suffix}", 2
        while dest.exists():                # 같은 초에 두 번 백업해도 앞의 백업을 덮어쓰지 않아요
            dest, n = d / f"{base}_{n}{self.path.suffix}", n + 1
        shutil.copy2(self.path, dest)
        if dest.stat().st_size != self.path.stat().st_size:
            raise DatabaseError("백업 파일 크기가 원본과 달라요. 다시 시도해 주세요.")
        return dest

    def auto_backup(self) -> Path | None:
        """하루에 한 번만 자동 백업하고 오래된 백업은 정리한다."""
        if not self.cfg.auto_daily_backup or not self.path.exists():
            return None
        d = Path(self.cfg.backup_dir)
        d.mkdir(parents=True, exist_ok=True)
        tag = dt.date.today().strftime("%Y%m%d")
        if any(p.name.startswith(f"{self.path.stem}_{tag}") for p in d.glob(f"{self.path.stem}_*{self.path.suffix}")):
            return None
        dest = self.backup("auto")
        olds = sorted(d.glob(f"{self.path.stem}_*{self.path.suffix}"))
        for p in olds[:-max(self.cfg.backup_keep, 1)]:
            try:
                p.unlink()
            except OSError:
                pass
        return dest

    def list_backups(self) -> list:
        d = Path(self.cfg.backup_dir)
        return sorted(d.glob(f"{self.path.stem}_*{self.path.suffix}"), reverse=True) if d.exists() else []

    def restore(self, backup_file) -> Path:
        """백업 파일로 되돌린다. 되돌리기 직전의 현재 파일은 'before_restore' 로 한 번 더 백업해 둔다."""
        src = Path(backup_file)
        if not src.exists():
            raise DatabaseError("선택한 백업 파일을 찾을 수 없어요.")
        saved = self.backup("before_restore") if self.path.exists() else None
        self.close_idle()
        shutil.copy2(src, self.path)
        return saved or src


# ---------------------------------------------------------------- 전역 하나만 쓰기
_db = None
_local = threading.local()      # 화면 한 번 그리는 동안 쓰는 공유 연결 (스레드마다 따로)


def get_db() -> Database:
    global _db
    if _db is None:
        _db = Database(config.load())
    return _db


def reset(cfg: config.Config | None = None) -> Database:
    """테스트나 설정 변경 때 DB 객체를 새로 만든다."""
    global _db
    if _db is not None:
        _db.close_idle()
    _db = Database(cfg or config.load())
    return _db


def session():
    return get_db().session()


def begin_run() -> None:
    get_db().begin_run()


def end_run() -> None:
    get_db().end_run()
