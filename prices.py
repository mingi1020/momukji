"""모먹지? 식재료 단가 파일(ingredient_prices.json) 읽기·쓰기

- scripts/update_prices.py 가 네이버 쇼핑 검색 API 로 시세를 모아 이 파일에 저장해요.
- 앱은 켤 때 이 파일을 한 번 읽어서 menu_data.INGREDIENTS 의 '포장 가격'을 실제 시세로 바꿔요.
  (식단 생성·장보기·조리 차감·통계가 모두 INGREDIENTS 를 쓰기 때문에 한 곳만 바꾸면 전부 같은 가격을 써요)
- 파일이 없거나 깨졌거나 어떤 재료가 빠져 있으면, 그 재료는 menu_data.py 의 '기본 추정치'를 그대로 써요.
  앱은 이 파일 때문에 멈추지 않아요.
- 파일 위치를 바꾸고 싶으면(테스트 등) 환경변수 MOGMUKJI_PRICES 에 경로를 넣어요.

파일 모양
{
  "updated_at": "2026-12-07 15:00:00",
  "items": {
    "양파": {"unit": "개", "unit_price": 650.0, "samples": 18, "source": "naver", "updated_at": "2026-12-07 15:00:00"},
    ...
  }
}
unit_price = '재료 단위(g, 개, 모 ...) 1개당 가격'. 포장 가격 = unit_price x 포장 수량 (10원 단위 반올림)
"""

import json
import os
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DEFAULT_PATH = ROOT / "ingredient_prices.json"
SOURCE_LABEL = {"naver": "네이버 쇼핑 시세"}


def price_path() -> Path:
    return Path(os.environ.get("MOGMUKJI_PRICES") or DEFAULT_PATH)


def load(path=None) -> dict:
    """가격 파일을 읽는다. 없거나 깨졌으면 빈 내용({"items": {}})을 돌려준다 (오류를 내지 않아요)."""
    p = Path(path) if path else price_path()
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"updated_at": None, "items": {}}
    if not isinstance(data, dict) or not isinstance(data.get("items"), dict):
        return {"updated_at": None, "items": {}}
    return data


def _valid(rec, unit: str) -> bool:
    if not isinstance(rec, dict) or rec.get("unit") != unit:
        return False
    try:
        return float(rec.get("unit_price", 0)) > 0
    except (TypeError, ValueError):
        return False


def apply(base: dict, data: dict) -> tuple:
    """기본 가격표(base)에 수집한 시세(data)를 덮어쓴 새 가격표와, 재료별 가격 출처를 돌려준다.
    base : {이름: (단위, 포장 수량, 포장 가격, 분류)}
    반환 : (새 가격표, {이름: {"source": "naver"|"estimate", "updated_at": ..., "unit_price": ...}})"""
    items = (data or {}).get("items") or {}
    out, status = {}, {}
    for name, (unit, pack_qty, pack_price, cat) in base.items():
        rec = items.get(name)
        if _valid(rec, unit):
            unit_price = float(rec["unit_price"])
            new_price = max(10, int(round(unit_price * pack_qty / 10.0)) * 10)
            out[name] = (unit, pack_qty, new_price, cat)
            status[name] = {"source": rec.get("source", "naver"), "updated_at": rec.get("updated_at"),
                            "unit_price": unit_price}
        else:
            out[name] = (unit, pack_qty, pack_price, cat)
            status[name] = {"source": "estimate", "updated_at": None, "unit_price": pack_price / pack_qty}
    return out, status


def summary(status: dict) -> dict:
    """화면 안내용: {"live": 시세로 바뀐 재료 수, "estimate": 추정치 재료 수, "updated_at": 가장 최근 갱신 시각}"""
    live = [s for s in status.values() if s["source"] != "estimate"]
    dates = sorted(s["updated_at"] for s in live if s.get("updated_at"))
    return {"live": len(live), "estimate": len(status) - len(live), "updated_at": dates[-1] if dates else None}


def save(data: dict, path=None) -> Path:
    """가격 파일을 안전하게 저장한다: 이전 파일은 .bak 으로 남기고, 임시 파일에 다 쓴 뒤 한 번에 바꿔요.
    (쓰는 도중 꺼져도 원래 파일이 깨지지 않아요)"""
    p = Path(path) if path else price_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    if p.exists():
        shutil.copy2(p, p.with_suffix(p.suffix + ".bak"))
    os.replace(tmp, p)
    return p
