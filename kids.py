"""아이 있는 집 모드: 어린이집(유치원) 식단표 글자를 날짜별 메뉴로 바꿔요.

식단표는 사진 대신 글자로 넣어요. (휴대폰 카메라의 '글자 인식/텍스트 복사' 로 식단표 사진에서 글자를 복사해 붙여 넣으면 돼요)
한 줄에 하루씩, 맨 앞에 날짜나 요일, 뒤에 메뉴를 쉼표·띄어쓰기·/ 로 나눠 써요.

    12/8 닭죽, 배추된장국, 깍두기
    2026-12-09 돈까스 / 미역국
    수 카레라이스 오이무침        <- 요일만 쓰면 식단 기간 안의 첫 번째 그 요일

간식(오전/오후 간식) 줄은 빼고 점심만 넣는 걸 권해요. 저녁 식단에서 그날 점심과 같은 메뉴·같은 주재료를 피해요.
"""

import re
from datetime import date, timedelta

WEEKDAYS = "월화수목금토일"
_DATE_FULL = re.compile(r"^\s*(\d{4})[-./](\d{1,2})[-./](\d{1,2})\s*(?:\([월화수목금토일]\))?")
_DATE_MD = re.compile(r"^\s*(\d{1,2})\s*[/.월]\s*(\d{1,2})\s*일?\s*(?:\(?[월화수목금토일]\)?(?:요일)?)?")
_WEEKDAY = re.compile(r"^\s*\(?([월화수목금토일])\)?(?:요일)?(?=[\s:,)]|$)")
_SPLIT = re.compile(r"[,/·|\s]+")
_SKIP_WORDS = ("간식", "우유")   # 이런 낱말은 메뉴로 보지 않아요


def _year_for(month: int, day: int, start: date) -> int:
    """연도 없이 쓴 날짜(12/8)의 연도: 식단 시작일과 가장 가까운 해"""
    best = start.year
    for y in (start.year - 1, start.year, start.year + 1):
        try:
            if abs((date(y, month, day) - start).days) < abs((date(best, month, day) - start).days):
                best = y
        except ValueError:
            continue
    return best


def parse_daycare(text: str, start: date, end: date) -> tuple:
    """식단표 글자 -> ({date: [메뉴, ...]}, [읽지 못한 줄 안내, ...])
    식단 기간(start~end) 밖의 날짜는 조용히 건너뛰어요."""
    out, problems = {}, []
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line or line.startswith(("간식", "오전간식", "오후간식", "오전 간식", "오후 간식")):
            continue
        day, rest = None, line
        try:
            m = _DATE_FULL.match(line)
            if m:
                day = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
                rest = line[m.end():]
            else:
                m = _DATE_MD.match(line)
                if m:
                    mo, d = int(m.group(1)), int(m.group(2))
                    day = date(_year_for(mo, d, start), mo, d)
                    rest = line[m.end():]
                else:
                    m = _WEEKDAY.match(line)
                    if m:
                        wd = WEEKDAYS.index(m.group(1))
                        day = start + timedelta(days=(wd - start.weekday()) % 7)
                        rest = line[m.end():]
        except ValueError:
            problems.append(f"'{line}' : 없는 날짜예요.")
            continue
        if day is None:
            problems.append(f"'{line}' : 맨 앞에 날짜(12/8)나 요일(월)을 써 주세요.")
            continue
        if not start <= day <= end:
            continue        # 식단 기간 밖의 날짜 (한 달치 식단표를 통째로 붙여 넣어도 되도록 조용히 건너뛰어요)
        items = [w.strip(" :()[]") for w in _SPLIT.split(rest)]
        items = [w for w in items if len(w) >= 2 and not any(s in w for s in _SKIP_WORDS)]
        if not items:
            problems.append(f"'{line}' : 메뉴를 찾지 못했어요.")
            continue
        out.setdefault(day, []).extend(items)
    return out, problems
