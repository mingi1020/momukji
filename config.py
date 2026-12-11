"""모먹지? 설정 읽기 (mogmukji.ini)

- DB 파일 위치, DB 종류(access / sqlite), 백업 폴더 같은 값은 코드가 아니라 mogmukji.ini 에서 관리합니다.
- 환경변수로 덮어쓸 수도 있어요 (테스트용):
    MOGMUKJI_CONFIG  다른 ini 파일 경로
    MOGMUKJI_BACKEND access 또는 sqlite
    MOGMUKJI_DB      DB 파일 경로
"""

import configparser
import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent

DEFAULTS = {
    "database": {
        "backend": "access", "path": "data\\mogmukji.accdb", "sqlite_path": "data\\mogmukji.sqlite",
        "legacy_sqlite": "mogmukji.db", "driver": "Microsoft Access Driver (*.mdb, *.accdb)",
    },
    "backup": {"dir": "backup", "auto_daily": "1", "keep": "14"},
    "app": {"expiry_soon_days": "3", "eatout_per_meal": "9000", "leftover_days": "3"},
}


def _path(value: str, base: Path) -> Path:
    p = Path(value.replace("\\", os.sep).replace("/", os.sep))
    return p if p.is_absolute() else (base / p)


@dataclass(frozen=True)
class Config:
    backend: str
    db_path: Path          # 실제로 쓰는 DB 파일 (backend 에 따라 accdb 또는 sqlite)
    accdb_path: Path
    sqlite_path: Path
    legacy_sqlite: Path
    driver: str
    backup_dir: Path
    auto_daily_backup: bool
    backup_keep: int
    soon_days: int
    eatout_per_meal: int
    leftover_days: int
    source: str            # 어떤 설정 파일을 읽었는지 (화면 안내용)


def load(ini_path=None) -> Config:
    ini = Path(ini_path or os.environ.get("MOGMUKJI_CONFIG") or ROOT / "mogmukji.ini")
    cp = configparser.ConfigParser(interpolation=None)
    cp.read_dict(DEFAULTS)
    if ini.exists():
        cp.read(ini, encoding="utf-8")
    base = ini.parent if ini.exists() else ROOT

    backend = (os.environ.get("MOGMUKJI_BACKEND") or cp["database"]["backend"]).strip().lower()
    if backend == "access" and os.name != "nt" and not os.environ.get("MOGMUKJI_BACKEND"):
        backend = "sqlite"      # Access 는 Windows 에서만 돼요. 리눅스 서버(배포)에서는 자동으로 SQLite 를 써요.
    if backend not in ("access", "sqlite"):
        raise ValueError(f"mogmukji.ini 의 backend 는 access 또는 sqlite 여야 해요. (지금 값: {backend})")
    accdb = _path(cp["database"]["path"], base)
    sqlite = _path(cp["database"]["sqlite_path"], base)
    override = os.environ.get("MOGMUKJI_DB")
    if override:
        if backend == "access":
            accdb = Path(override)
        else:
            sqlite = Path(override)
    return Config(
        backend=backend,
        db_path=accdb if backend == "access" else sqlite,
        accdb_path=accdb, sqlite_path=sqlite,
        legacy_sqlite=_path(cp["database"]["legacy_sqlite"], base),
        driver=cp["database"]["driver"].strip(),
        backup_dir=_path(cp["backup"]["dir"], base),
        auto_daily_backup=cp["backup"].getboolean("auto_daily"),
        backup_keep=cp["backup"].getint("keep"),
        soon_days=cp["app"].getint("expiry_soon_days"),
        eatout_per_meal=cp["app"].getint("eatout_per_meal"),
        leftover_days=cp["app"].getint("leftover_days"),
        source=str(ini) if ini.exists() else "기본값(mogmukji.ini 없음)",
    )
