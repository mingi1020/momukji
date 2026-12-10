"""모먹지? 수량·날짜 계산 도구 (냉장고, 장보기, 통계가 모두 이 규칙을 같이 써서 수량이 어긋나지 않아요)

- 단위가 같으면 그대로 더하고 빼요. kg<->g, l<->ml 만 자동으로 바꿔요. 그 밖의 다른 단위(예: 개 <-> g)는
  바꿀 수 없으니 '다른 재료'처럼 따로 취급하고, 화면에서 안내해요. (추측해서 계산하지 않아요)
- 소수 오차(0.1+0.2 같은 값)를 막기 위해 수량은 항상 round(x, 3) 으로 다뤄요.
"""

import datetime as dt
import math

CONVERT = {("kg", "g"): 1000.0, ("g", "kg"): 0.001, ("l", "ml"): 1000.0, ("ml", "l"): 0.001}
UNIT_CHOICES = ["g", "kg", "ml", "l", "개", "단", "마리", "모", "봉", "캔", "팩", "줄"]
EPS = 1e-6


def q(x) -> float:
    """수량을 소수 셋째 자리까지로 맞춘다"""
    return round(float(x) + 0.0, 3)


def convert(qty: float, from_unit: str, to_unit: str):
    """qty 를 to_unit 으로 바꾼 값. 바꿀 수 없으면 None"""
    if from_unit == to_unit:
        return q(qty)
    k = CONVERT.get((from_unit, to_unit))
    return None if k is None else q(qty * k)


def fmt_qty(qty: float, unit: str) -> str:
    return f"{round(float(qty), 2):g}{unit}"


def packs_needed(qty: float, pack_qty: float) -> int:
    return int(math.ceil(round(qty / pack_qty, 6))) if qty > EPS else 0


# ------------------------------------------------------------------ 날짜 / 유통기한
def parse_date(text):
    if not text:
        return None
    if isinstance(text, dt.datetime):
        return text.date()
    if isinstance(text, dt.date):
        return text
    try:
        return dt.date.fromisoformat(str(text)[:10])
    except ValueError:
        return None


def expiry_status(expires_on, today=None, soon_days: int = 3) -> dict:
    """유통기한 상태. 반환: {code, label, days_left, text}
    code: ok(여유 있음) / soon(임박) / today(오늘까지) / expired(기한 경과) / none(기한 미입력)"""
    today = today or dt.date.today()
    d = parse_date(expires_on)
    if d is None:
        return {"code": "none", "label": "기한 미입력", "days_left": None, "text": "-"}
    left = (d - today).days
    if left < 0:
        return {"code": "expired", "label": "기한 경과", "days_left": left, "text": f"D+{-left}"}
    if left == 0:
        return {"code": "today", "label": "오늘까지", "days_left": 0, "text": "D-Day"}
    if left <= soon_days:
        return {"code": "soon", "label": "임박", "days_left": left, "text": f"D-{left}"}
    return {"code": "ok", "label": "여유 있음", "days_left": left, "text": f"D-{left}"}


def add_days(day, n: int) -> str:
    return ((parse_date(day) or dt.date.today()) + dt.timedelta(days=n)).isoformat()
