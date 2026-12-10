"""okfood 식단 생성 엔진 (v0.2, 규칙 기반)

입력 : 전체 예산, 인원, 끼니(lunch/dinner), 시작일, 종료일
출력 : 날짜별 식단 + 주차별 장보기 목록(재료·수량·예상가·용도) + 남는 예산

핵심 규칙
- 기간을 7일씩 '주 차'로 나누고, 주 차마다 장보기 목록을 만듭니다.
- 장보기 예상가는 '포장 단위로 올림'해서 계산하고, 그 합계가 주 차 예산을 넘지 않게 합니다.
- 앞 주에 남은 예산은 다음 주 예산에 합쳐집니다.
"""

import math
import random
from dataclasses import dataclass, field
from datetime import date, timedelta
from itertools import combinations, product
from typing import Optional

import numpy as np

from ingredients import excluded_hits
from menu_data import CATEGORY_ORDER, DINNER, INGREDIENTS, LUNCH, MENUS, RICE, SPICY, Menu

from plan_calc import (MEAL_LABEL, MEAL_SHORT, WEEKDAY_KO, DayPlan, PlanResult, ShoppingItem,  # noqa: F401
                       WeekPlan, _qty_text, _range_label, _used_text, build_shopping, day_ingredients, fmt_date)

TARGET_FILL = 0.85     # 한 끼 예산의 85% 정도를 쓰는 구성을 선호
OVERLAP_BONUS = 0.06   # 이미 산 재료를 다시 쓰면 가산점 (장보기 낭비 줄이기)
MAX_DAYS = 31
MAX_PEOPLE = 12        # 인원 상한 (AI 식단 추천과 함께 10명 -> 12명으로 늘렸어요)
MAX_ATTEMPTS = 12      # 예산을 넘으면 한 끼 예산을 줄여 다시 시도하는 최대 횟수
SCALE_STEP = 0.9       # 다시 시도할 때마다 한 끼 예산을 90%로 줄임
PANTRY_BONUS = 0.08    # 집에 있는 재료를 쓰는 메뉴에 주는 가산점 (냉장고 재료 활용)
BIAS_LIMIT = 1.5       # 취향 점수(가산·감점)가 한 메뉴에 줄 수 있는 최대 크기
# '재료 남기지 않기' 옵션: 이미 산 재료를 다시 쓰는 구성을 훨씬 더 고르고, 새 재료를 늘리는 구성은 덜 골라요
REUSE_BONUS = 0.25     # 이미 산 재료 1개를 다시 쓸 때마다 (상한 없음)
NEW_ING_PENALTY = 0.12 # 새로 사야 하는 재료 1개마다
# 어린이집 식단표와 겹칠 때 감점
DAYCARE_SAME_MENU = 3.0   # 같은 메뉴 (사실상 안 나와요)
DAYCARE_SAME_TAG = 0.6    # 주재료 분류가 같음 (예: 점심에 닭 -> 저녁에 고기 메뉴를 덜 고름)
# 어린이집 식단표 글자에서 주재료 분류를 짐작하는 낱말
DAYCARE_TAG_WORDS = {
    "meat": ["닭", "돼지", "돈육", "제육", "소고기", "쇠고기", "불고기", "돈까스", "돈가스", "함박", "미트", "햄", "소시지", "갈비"],
    "fish": ["생선", "고등어", "삼치", "꽁치", "갈치", "동태", "명태", "코다리", "오징어", "새우", "어묵", "참치", "멸치", "연어"],
    "tofu": ["두부"],
    "egg": ["계란", "달걀", "메추리"],
    "noodle": ["국수", "우동", "스파게티", "파스타", "짜장면", "떡볶이"],
}

# '다이어트 중' 옵션을 켜면 빼는 메뉴 (튀기거나 기름지고 단 메뉴, 칼로리 계산이 아니라 단순 규칙이에요)
DIET_AVOID = {"삼겹살구이", "오므라이스", "짜장밥", "카레라이스", "소시지야채볶음",
              "우동", "제육덮밥", "제육볶음", "김치볶음밥", "닭볶음탕",
              # v0.7 추가 메뉴 중 부치거나 기름지고 짠 메뉴
              "떡볶이", "볶음우동", "돼지고기 수육", "동그랑땡", "부추전", "김치전", "부대찌개", "애호박전"}


@dataclass
class _Cand:
    menus: list
    cost: int           # 1인분 단가 합계
    ings: frozenset     # 쌀을 뺀 재료 이름들
    main_tag: Optional[str]
    names: tuple        # 밥을 뺀 메뉴 이름들


def _make_cand(menus: list) -> _Cand:
    main_tag = None
    for m in menus:
        if m.role in ("one", "main"):
            main_tag = m.tag
            break
    return _Cand(
        menus=menus,
        cost=sum(m.cost for m in menus),
        ings=frozenset(i for m in menus for i in m.recipe if i != "쌀"),
        main_tag=main_tag,
        names=tuple(m.name for m in menus if m.role != "rice"),
    )


def _build_candidates(menus: list) -> list:
    """한 끼에 나올 수 있는 모든 구성을 만든다."""
    r = {"one": [], "main": [], "soup": [], "side": []}
    for m in menus:
        r[m.role].append(m)

    combos = []
    for one in r["one"]:
        combos.append([one])                                   # 일품
    for one, side in product(r["one"], r["side"]):
        combos.append([one, side])                             # 일품 + 반찬
    for main, soup, side in product(r["main"], r["soup"], r["side"]):
        combos.append([RICE, main, soup, side])                # 밥 + 주메뉴 + 국 + 반찬
    for main in r["main"]:
        for s1, s2 in combinations(r["side"], 2):
            combos.append([RICE, main, s1, s2])                # 밥 + 주메뉴 + 반찬 2
    for main, soup in product(r["main"], r["soup"]):
        combos.append([RICE, main, soup])                      # 밥 + 주메뉴 + 국
    for soup in r["soup"]:
        for s1, s2 in combinations(r["side"], 2):
            combos.append([RICE, soup, s1, s2])                # 밥 + 국 + 반찬 2 (가장 저렴)
    return [_make_cand(c) for c in combos]


# ---------------------------------------------------------------- 한 주 계획
class _CandIndex:
    """후보 구성 목록을 숫자 배열로 바꿔 둔 것 (점수를 한꺼번에 빠르게 계산하려고).

    메뉴가 89개로 늘면서 한 끼 후보가 2만 개가 넘어요. 후보마다 파이썬 반복문으로 점수를 매기면
    한 달치 식단이 20초까지 걸려서, 같은 점수 규칙을 numpy 배열 계산으로 바꿨어요. (규칙 자체는 그대로예요)
    by_name / by_ing / by_tag : 메뉴 이름·재료·주재료 분류 -> 그것을 포함한 후보 번호 배열"""

    def __init__(self, cands: list, pantry=frozenset(), bias=None, reuse=False, avoid=None):
        self.cands = cands
        self.n = len(cands)
        self.cost = np.array([c.cost for c in cands], dtype=float)
        self.n_ings = np.array([len(c.ings) for c in cands], dtype=float)
        self.reuse = bool(reuse)
        by_name, by_ing, by_tag = {}, {}, {}
        for i, c in enumerate(cands):
            for name in c.names:
                by_name.setdefault(name, []).append(i)
            for ing in c.ings:
                by_ing.setdefault(ing, []).append(i)
            by_tag.setdefault(c.main_tag, []).append(i)
        self.by_name = {k: np.array(v) for k, v in by_name.items()}
        self.by_ing = {k: np.array(v) for k, v in by_ing.items()}
        self.by_tag = {k: np.array(v) for k, v in by_tag.items()}
        # 날짜와 상관없이 늘 같은 점수: 집에 있는 재료 활용 가산점 + 취향 점수
        self.extra = np.zeros(self.n)
        if pantry:
            hits = np.zeros(self.n)
            for ing in pantry:
                if ing in self.by_ing:
                    hits[self.by_ing[ing]] += 1
            self.extra += PANTRY_BONUS * np.minimum(3, hits)
        for name, v in (bias or {}).items():
            if v and name in self.by_name:
                self.extra[self.by_name[name]] += v
        # 날짜별 감점 (어린이집 식단표와 겹치는 구성) {date: 감점 배열}
        self.avoid = {d: self._avoid_penalty(items) for d, items in (avoid or {}).items() if items}

    def _avoid_penalty(self, items) -> np.ndarray:
        """어린이집 식단표 한 날짜의 메뉴 글자들 -> 후보별 감점 배열
        같은 메뉴(이름이 서로 포함되면)는 크게, 주재료 분류가 같으면 조금 감점해요."""
        pen = np.zeros(self.n)
        texts = [_norm_menu(t) for t in items if _norm_menu(t)]
        tags = set()
        for name, rows in self.by_name.items():
            key = _norm_menu(name)
            if any(len(t) >= 2 and (key in t or t in key) for t in texts):
                pen[rows] -= DAYCARE_SAME_MENU
                tag = next((m.tag for m in MENUS if m.name == name), None)
                if tag:
                    tags.add(tag)
        for t in texts:
            for tag, words in DAYCARE_TAG_WORDS.items():
                if any(w in t for w in words):
                    tags.add(tag)
        for tag in tags:
            if tag in self.by_tag:
                pen[self.by_tag[tag]] -= DAYCARE_SAME_TAG
        return pen


def _norm_menu(text: str) -> str:
    """메뉴 이름 비교용: 띄어쓰기를 없애고 흔한 다른 표기를 맞춰요 (쇠고기 -> 소고기, 달걀 -> 계란)"""
    t = "".join(str(text).split())
    for a, b in (("쇠고기", "소고기"), ("달걀", "계란"), ("돈가스", "돈까스")):
        t = t.replace(a, b)
    return t


def _plan_days(idx: _CandIndex, dates, target, state, rng):
    """한 끼 예산(target) 안에서 날짜별 식단을 고른다. 고를 수 없으면 None.
    점수 = -|재료비/목표 - 85%|  - 이미 나온 메뉴 수 x 1.0  - (전날과 같은 주재료면 0.5)
           + 이미 산 재료 재사용 x 0.06(최대 3개) + 집에 있는 재료·취향 점수 + 작은 무작위 값"""
    affordable = idx.cost <= target
    if not affordable.any():
        return None

    used_names, prev_tag, used_ings = set(state[0]), state[1], set(state[2])
    static = -np.abs(idx.cost / target - TARGET_FILL) + idx.extra
    static[~affordable] = -np.inf                       # 예산을 넘는 후보는 절대 뽑히지 않게
    name_pen, overlap = np.zeros(idx.n), np.zeros(idx.n)
    for name in used_names:                             # 앞 주에서 이어받은 상태도 반영
        if name in idx.by_name:
            name_pen[idx.by_name[name]] -= 1.0
    for ing in used_ings:
        if ing in idx.by_ing:
            overlap[idx.by_ing[ing]] += 1
    noise = np.random.default_rng(rng.getrandbits(64))  # seed 가 같으면 결과도 같아요

    plans = []
    for d in dates:
        if idx.reuse:   # 재료 남기지 않기: 산 재료 재사용은 크게 더하고, 새 재료 수만큼 빼요
            reuse = REUSE_BONUS * overlap - NEW_ING_PENALTY * (idx.n_ings - overlap)
        else:
            reuse = OVERLAP_BONUS * np.minimum(3, overlap)
        score = static + name_pen + reuse + noise.uniform(0, 0.05, idx.n)
        if d in idx.avoid:
            score = score + idx.avoid[d]
        if prev_tag is not None and prev_tag in idx.by_tag:
            score[idx.by_tag[prev_tag]] -= 0.5
        best = idx.cands[int(np.argmax(score))]
        plans.append(DayPlan(date=d, menus=list(best.menus)))
        for name in best.names:
            if name not in used_names:
                used_names.add(name)
                name_pen[idx.by_name[name]] -= 1.0
        for ing in best.ings:
            if ing not in used_ings:
                used_ings.add(ing)
                overlap[idx.by_ing[ing]] += 1
        prev_tag = best.main_tag
    return plans, (used_names, prev_tag, used_ings)


def _plan_week(cands, dates, people, week_budget, state, rng):
    """장보기 합계가 week_budget 이하가 될 때까지 한 끼 예산을 줄이며 다시 시도한다.
    성공: (plans, shopping, 새 state, None) / 실패: (None, None, None, 시도 중 최저 금액 또는 None)"""
    scale, best_total = 1.0, None
    for _ in range(MAX_ATTEMPTS):
        target = week_budget * scale / (len(dates) * people)
        out = _plan_days(cands, dates, target, state, rng)
        if out is None:
            break
        plans, new_state = out
        shopping = build_shopping(plans, people)
        total = sum(i.price for i in shopping)
        if best_total is None or total < best_total:
            best_total = total
        if total <= week_budget:
            return plans, shopping, new_state, None
        scale *= SCALE_STEP
    return None, None, None, best_total


# ---------------------------------------------------------------- 공개 함수
def _validate(budget: int, people: int, meal: str, start: date, end: date) -> None:
    if meal not in MEAL_LABEL:
        raise ValueError("끼니는 점심 또는 저녁 중에서 선택해 주세요.")
    if not 1 <= people <= MAX_PEOPLE:
        raise ValueError(f"인원은 1명에서 {MAX_PEOPLE}명 사이로 입력해 주세요.")
    if budget <= 0:
        raise ValueError("예산은 0원보다 크게 입력해 주세요.")
    if end < start:
        raise ValueError("종료일은 시작일과 같거나 이후여야 해요.")
    if (end - start).days + 1 > MAX_DAYS:
        raise ValueError(f"기간은 최대 {MAX_DAYS}일까지 만들 수 있어요.")


def _try_generate(cands, min_unit, chunks, budget, people, meal, start, end, rng, spend_factor):
    """주 차별로 식단을 만든다. spend_factor < 1 이면 앞 주가 예산을 덜 써서 뒷주 몫을 남겨 둔다."""
    n_days = (end - start).days + 1
    result = PlanResult(meal=meal, people=people, start=start, end=end, budget=budget)
    state = (set(), None, set())
    remaining_budget, remaining_days = budget, n_days

    for idx, dates in enumerate(chunks, start=1):
        if idx == len(chunks):
            week_budget = remaining_budget
        else:  # 남은 예산을 남은 일수로 나눈 몫 x spend_factor, 100원 단위 내림
            fair = remaining_budget * len(dates) / remaining_days
            week_budget = int(fair * spend_factor) // 100 * 100

        plans, shopping, new_state, best_total = _plan_week(
            cands, dates, people, week_budget, state, rng
        )
        if plans is None:
            need = best_total if best_total is not None else min_unit * len(dates) * people
            need = math.ceil(need / 1000) * 1000
            where = "" if len(chunks) == 1 else f"{idx}주 차({_range_label(dates[0], dates[-1])}) "
            return None, (
                f"예산이 조금 부족해요. {where}장보기에 최소 약 {need:,}원이 필요해요. "
                f"예산을 늘리거나 기간·인원을 줄여 보세요."
            )

        week = WeekPlan(index=idx, start=dates[0], end=dates[-1],
                        budget=week_budget, plans=plans, shopping=shopping)
        result.weeks.append(week)
        state = new_state
        remaining_budget -= week.total_cost
        remaining_days -= len(dates)
    return result, None


def _usable_menus(meal: str, exclude: frozenset, diet: bool, banned=frozenset(), limits=None, mild: bool = False) -> list:
    """끼니에 맞고, 제외 재료가 들어가지 않고, (다이어트면) 기름진 메뉴가 아닌 메뉴만 남긴다.
    banned : 싫어요로 표시해서 빼는 메뉴 이름들 / limits : {메뉴 이름: (조리 분, 난이도)} 와 최대값 (max_minutes, max_difficulty)
    mild   : True 면 매운 메뉴(menu_data.SPICY)를 뺀다 (아이와 함께 먹어요)"""
    out = []
    for m in MENUS:
        if meal not in m.meals:
            continue
        if excluded_hits(m.recipe, exclude, m.name):
            continue
        if diet and m.name in DIET_AVOID:
            continue
        if mild and m.name in SPICY:
            continue
        if m.name in banned:
            continue
        if limits and not _within_limits(m, limits):
            continue
        out.append(m)
    return out


def _within_limits(m, limits) -> bool:
    """limits = {"info": {메뉴: (분, 난이도)}, "max_minutes": 분 또는 None, "max_difficulty": 1~3 또는 None}"""
    minutes, diff = limits.get("info", {}).get(m.name, (0, 1))
    if limits.get("max_minutes") and minutes > limits["max_minutes"]:
        return False
    if limits.get("max_difficulty") and diff > limits["max_difficulty"]:
        return False
    return True


def recommend(count: int, seed: int, meal: str = DINNER, exclude=(), mild: bool = False) -> list:
    """홈 화면 '이번 건 어때요?'용 추천 메뉴 이름 목록 (메인 메뉴 중에서 seed 에 따라 고정으로 뽑음)"""
    pool = [m.name for m in _usable_menus(meal, frozenset(exclude), False, mild=mild) if m.role in ("one", "main")]
    rng = random.Random(seed)
    rng.shuffle(pool)
    return pool[:count]


def generate_plan(budget: int, people: int, meal: str, start: date, end: date,
                  seed: Optional[int] = None, exclude=(), diet: bool = False, pantry=(),
                  bias=None, banned=(), limits=None, mild: bool = False, avoid=None,
                  reuse: bool = False) -> PlanResult:
    """식단을 만든다. 예산 안에서 만들 수 없으면 ValueError(안내 문구).

    exclude : 빼고 싶은 재료 이름들 (그 재료가 들어간 메뉴는 나오지 않아요)
    diet    : True 면 기름지고 단 메뉴를 뺍니다
    pantry  : 집에 있는 재료 이름들 (그 재료를 쓰는 메뉴를 조금 더 골라요)
    bias    : {메뉴 이름: 점수} 취향 점수. 좋아요·자주 먹음은 +, 최근에 먹음은 - (prefs.py 가 계산해요)
    banned  : 싫어요 메뉴 이름들 (나오지 않아요)
    limits  : 조리 시간·난이도 상한 (_within_limits 참고)
    mild    : True 면 매운 메뉴를 뺍니다 (아이와 함께 먹어요)
    avoid   : {date: [어린이집 식단표 메뉴 글자, ...]} 그날 같은 메뉴·같은 주재료를 피해요 (kids.parse_daycare)
    reuse   : True 면 한 번 산 재료를 여러 메뉴에 돌려 써서 포장 단위로 남는 재료를 줄여요 (1인 가구용)"""
    _validate(budget, people, meal, start, end)

    rng = random.Random(seed)
    exclude = frozenset(exclude) - {"쌀"}
    bias = {k: max(-BIAS_LIMIT, min(BIAS_LIMIT, v)) for k, v in (bias or {}).items()}
    cands = _build_candidates(_usable_menus(meal, exclude, diet, frozenset(banned), limits, mild))
    if not cands:
        raise ValueError("고른 조건(제외 재료·다이어트·맵지 않은 메뉴)에 맞는 메뉴가 부족해요. 제외 재료를 조금 줄여 보세요.")
    min_unit = min(c.cost for c in cands)
    index = _CandIndex(cands, frozenset(pantry), bias, reuse, avoid)   # 점수 계산용 배열 (한 번만 만들어요)

    n_days = (end - start).days + 1
    all_dates = [start + timedelta(days=i) for i in range(n_days)]
    chunks = [all_dates[i:i + 7] for i in range(0, n_days, 7)]

    # 한 주짜리면 한 번만, 여러 주면 앞 주가 예산을 다 써서 마지막 주가 막히지 않도록
    # 앞 주 지출을 100% -> 92% -> 85% ... 로 줄여가며 다시 시도한다.
    factors = [1.0] if len(chunks) == 1 else [1.0, 0.92, 0.85, 0.78, 0.7, 0.6]
    error = None
    for factor in factors:
        result, error = _try_generate(index, min_unit, chunks, budget, people, meal,
                                      start, end, rng, factor)
        if result is not None:
            return result
    raise ValueError(error)
