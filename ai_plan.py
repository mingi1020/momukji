"""모먹지? AI 식단 (v1: AI 전용. 기존 89개 메뉴·규칙 엔진은 쓰지 않아요)

흐름
  1) 입력(AIRequest) -> 캐시 확인 (같은 조건으로 24시간 안에 '모든 주가 통과한' 응답이 있으면 재사용)
  2) [전체 전략] 기간 전체를 한 번에 보고 주별 장보기 계획(살 재료·구매일·쓰는 곳)·대표 메뉴 후보·남는 재료 계획을 받아요
  3) [주별 식단] 시작일부터 7일씩, 전략의 그 주 계획 + 앞 주 식단 + 앞 주에 남은 재료 + 지난 기록 + 냉장고 + 취향을 주고 메뉴·레시피·재료를 받아요
  4) 파이썬이 검증·계산: 날짜·끼니, 메뉴 구성, 재료 단위·1인분 양, 제외 재료, 매운 메뉴, 중복(15일), 어린이집 메뉴,
     인원수 곱하기 -> 재료 합산 -> 포장 단위 올림 -> 가격 -> 예산 (plan_calc.build_shopping)
  5) 틀린 끼니만 이유를 붙여 다시 요청 (최대 2번 더). 예산을 넘으면 비싼 끼니·남는 재료를 알려 주고 고치게 해요
  6) 끝내 통과하지 못한 주는 저장하지 않고 '다시 시도' 목록(failed_weeks)으로 돌려줘요. 통과한 주만 저장해요.
     AI 를 못 쓰면(키 없음·인터넷) 식단을 만들지 않고 이유를 알려 줘요. 규칙 엔진으로 대신 만들지 않아요.
시스템 프롬프트는 prompts/ 폴더의 .md 파일이에요 (코드를 고치지 않고 규칙만 바꿀 수 있어요).
가격표 재료는 가격표 값으로, 가격표에 없는 재료는 AI 가 적어 준 포장·가격을 'AI 추정 가격'으로 구분해 계산해요.
이전 버전(legacy 폴더)은 2026-12-10 정리 때 지웠어요 (휴지통).
"""

import hashlib
import json
import math
import queue
import re
from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from pathlib import Path

import ai_client
import db
import menu_data
import repo
from ai_client import AIError
from menu_data import DINNER, INGREDIENTS, LUNCH, RICE
from ingredients import BREAKFAST, MEALS, excluded_hits, meal_rank
from plan_calc import WEEKDAY_KO, DayPlan, PlanResult, WeekPlan, build_shopping, day_ingredients

MAX_RETRIES = 3                 # 검증 실패 시 다시 요청하는 횟수 (첫 요청 + 3번)
MAX_PARALLEL_WEEKS = 5          # 여러 주를 동시에 AI 에 요청할 때 한 번에 보내는 최대 주 수
WASTE_STRICT_TRIES = 2          # '재료 남기지 않게' 검사는 앞의 두 번까지만 (그 뒤엔 예산·중복을 먼저 맞춰요)
CACHE_HOURS = 24
MAX_DAYS = 31
MAX_PEOPLE = 12
ROLES = ("one", "main", "soup", "side")
TAGS = ("meat", "fish", "tofu", "egg", "veg", "noodle", "rice")
MEAL_KO = {BREAKFAST: "아침", LUNCH: "점심", DINNER: "저녁"}
ROLE_KO = {"one": "일품", "main": "주메뉴", "soup": "국·찌개", "side": "반찬"}
QTY_RANGE = {"g": (2, 350), "개": (0.01, 5), "단": (0.01, 0.5), "캔": (0.1, 1), "봉": (0.05, 1),
             "모": (0.05, 1), "마리": (0.1, 1), "ml": (2, 500), "팩": (0.05, 1), "장": (0.1, 6)}
DEFAULT_RANGE = (0.02, 3)
MAX_AI_ING_PER_SERVING = 6000      # AI 추정 가격 재료 하나의 1인분 값 상한 (이보다 크면 포장·가격을 잘못 적은 것)
MAINS = ("돼지고기", "소고기", "닭고기", "생선", "해산물", "두부·콩", "계란", "햄·가공육", "채소·버섯", "면·떡", "기타")
CUISINES = ("한식", "중식", "일식", "양식", "분식", "퓨전")
METHODS = ("구이", "볶음", "찜", "조림", "덮밥", "국물", "전·부침", "면", "무침", "튀김", "비빔", "기타")
RECENT_DAYS = 15                # 최근 15일 안에 먹은 대표 메뉴는 다시 쓰지 않아요 (지난 기록 포함)
SOFT_DAYS = 45                  # 그보다 앞(지난달)은 '가급적 피하기'로만 알려 줘요
SIMILAR_DAYS = 7                # 7일 안에 주재료+조리법이 같은 대표 메뉴는 비슷한 메뉴로 봐요
ALL_DAYS = frozenset(range(7))
# 주재료·조리법이 이어서 같은지 / 비슷한 메뉴 검사로 다시 요청할지. 꼬리표(main_ingredient·method)를 AI 가 자주 틀리게 붙여서
# (예: 김치찌개 = 전·부침) 멀쩡한 식단이 떨어지는 일이 많아 기본은 꺼 둬요. 프롬프트로는 계속 다양하게 짜라고 해요
STRICT_VARIETY = False
WASTE_MIN_WON = 1000            # '재료 남기지 않게': 이보다 큰 값어치가 남고
WASTE_MIN_SHARE = 0.5           # 포장값의 절반 넘게 남으면 다시 요청해요
MUST_MAX = 5                    # '꼭 넣을 메뉴'는 5개까지
MUST_LEN = 20                   # 메뉴 하나 이름 길이
PROMPT_DIR = Path(__file__).resolve().parent / "prompts"
PLAN_PROMPT = "meal_plan_system.md"
STRATEGY_PROMPT = "meal_strategy_system.md"


class AIPlanError(ValueError):
    """AI 식단을 만들 수 없을 때 (키 없음, 인터넷, 프롬프트 파일 없음 …). 화면에 그대로 보여 줄 안내 문구"""


# ---- 꼭 넣을 메뉴 (2026-12-10) ----
def parse_must(text) -> tuple:
    """'카레, 김치찌개' 같은 입력 -> ('카레', '김치찌개'). 쉼표·줄바꿈으로 나누고, 같은 이름은 한 번만.
    너무 길거나 많으면 ValueError"""
    out = []
    for part in re.split(r"[,\n，、]+", str(text or "")):
        name = " ".join(part.split())
        if not name:
            continue
        if len(name) > MUST_LEN:
            raise ValueError(f"꼭 넣을 메뉴 이름은 {MUST_LEN}자 이내로 적어 주세요. ('{name[:10]}…')")
        if name not in out:
            out.append(name)
    if len(out) > MUST_MAX:
        raise ValueError(f"꼭 넣을 메뉴는 {MUST_MAX}개까지 적어 주세요.")
    return tuple(out)


def _norm(name: str) -> str:
    return re.sub(r"\s+", "", str(name or ""))


def must_hit(must: str, menu_name: str) -> bool:
    """메뉴 이름에 꼭 넣을 메뉴 글자가 들어 있는지 (띄어쓰기 무시). 예: '카레' -> '돼지고기 카레라이스' 통과"""
    m = _norm(must)
    return bool(m) and m in _norm(menu_name)


def _is_must(req, name: str) -> bool:
    return any(must_hit(x, name) for x in req.must)


def _check_must(by_slot: dict, req, bad: set) -> list:
    """이 요청(주)에 맡긴 '꼭 넣을 메뉴'가 실제로 들어갔는지. 빠졌으면 다시 짤 끼니를 하나 골라 bad 에 넣어요
    (꼭 넣을 메뉴가 들어간 끼니·이미 다시 짜는 끼니는 건드리지 않고, 뒤쪽 저녁부터)"""
    errors = []
    names = {k: [m.name for m in menus] for k, menus in by_slot.items()}
    missing = [x for x in req.must if not any(must_hit(x, n) for ns in names.values() for n in ns)]
    if not missing:
        return errors
    keep = {k for k, ns in names.items() if any(_is_must(req, n) for n in ns)}
    free = sorted((k for k in by_slot if k not in keep and k not in bad),
                  key=lambda k: (k[1] == DINNER, k[0]), reverse=True)
    for x in missing:
        slot = free.pop(0) if free else None
        where = f" {slot[0]} {MEAL_KO.get(slot[1], slot[1])} 끼니를" if slot else " 다시 짜는 끼니 중 하나를"
        errors.append(f"꼭 넣을 메뉴 '{x}'이(가) 식단에 없어요.{where} '{x}'(이)가 들어간 메뉴를 대표 메뉴로 해서 다시 짜 주세요")
        if slot:
            bad.add(slot)
    return errors


def _assign_must(req, windows: list) -> list:
    """꼭 넣을 메뉴를 주(7일 묶음)마다 나눠 맡겨요: 끼니가 많은 주부터 하나씩 돌아가며. 반환: must 를 채운 주 요청 목록"""
    if not req.must or not windows:
        return [replace(w, must=()) for w in windows]
    order = sorted(range(len(windows)), key=lambda i: (-len(windows[i].slots()), i))
    share = {i: [] for i in range(len(windows))}
    for j, x in enumerate(req.must):
        for k in range(len(order)):                     # 끼니 수보다 많이 맡기지 않아요
            i = order[(j + k) % len(order)]
            if len(share[i]) < len(windows[i].slots()):
                share[i].append(x)
                break
    return [replace(w, must=tuple(share[i])) for i, w in enumerate(windows)]
# 집에 늘 있다고 보는 기본 양념 (장보기·예산에서 빼요)
PANTRY = {"간장", "진간장", "국간장", "양조간장", "소금", "설탕", "참기름", "들기름", "식용유", "올리브유", "고춧가루",
          "마늘", "다진마늘", "다진 마늘", "후추", "깨", "통깨", "참깨", "깨소금", "식초", "맛술", "물엿", "올리고당", "고추장",
          "된장", "굴소스", "케첩", "마요네즈", "버터", "물", "전분", "밀가루", "생강", "다진생강", "참치액", "멸치액젓", "액젓"}


# ================================================================ 입력·결과
@dataclass
class AIRequest:
    start: date
    end: date
    people: int
    budget: int                         # 기간 전체·모든 끼니 합계 예산 (원)
    meals: tuple = (DINNER,)            # 매주 먹는 끼니: breakfast / lunch / dinner 중 고른 것
    skip_dates: frozenset = frozenset() # 외식·건너뛰는 날 (식단을 비워요)
    exclude: frozenset = frozenset()    # 빼고 싶은 재료
    diet: bool = False
    mild: bool = False                  # 아이와 함께 (맵지 않게)
    max_minutes: int | None = None
    max_difficulty: int | None = None
    banned: tuple = ()                  # 싫어요 메뉴
    liked: tuple = ()                   # 좋아요 메뉴 (참고만)
    lunch_days: frozenset = ALL_DAYS    # 점심을 집에서 먹는 요일 (0=월 ... 6=일)
    dinner_days: frozenset = ALL_DAYS   # 저녁을 집에서 먹는 요일
    reuse: bool = False                 # 재료를 남기지 않게 (포장째 사서 남는 재료를 줄여요)
    fridge_first: bool = False          # 냉장고 재료를 꼭 먼저 쓰기 (끄면 '참고'로만 알려 줘요)
    daycare: tuple = ()                 # 어린이집 점심 ((날짜 iso, (메뉴, ...)), ...) -> 그날 저녁에 겹치지 않게
    avoid_heads: tuple = ()             # 이미 정해진 뒤쪽 날짜의 대표 메뉴 (다시 시도할 때 겹치지 않게)
    breakfast_days: frozenset = ALL_DAYS  # 아침을 집에서 먹는 요일 (meals 에 breakfast 가 있을 때만)
    extra_slots: tuple = ()             # 이 날만 더 먹는 끼니 ((날짜 iso, 끼니), ...) 예: 평일 저녁만인데 12/14 점심도
    must: tuple = ()                    # 기간 안에 꼭 한 번은 나올 메뉴 (예: ("카레",)). 메뉴 이름에 이 글자가 들어가면 통과

    def dates(self) -> list:
        n = (self.end - self.start).days + 1
        return [self.start + timedelta(days=i) for i in range(n) if self.start + timedelta(days=i) not in self.skip_dates]

    def slots(self) -> list:
        """식단을 짤 (날짜, 끼니). 외식·건너뛰는 날과 그 끼니를 안 먹는 요일은 빠져요"""
        days = {BREAKFAST: self.breakfast_days, LUNCH: self.lunch_days, DINNER: self.dinner_days}
        extra = {(x, m) for x, m in self.extra_slots}
        return [(d, m) for d in self.dates() for m in MEALS
                if (m in self.meals and d.weekday() in days[m]) or (d.isoformat(), m) in extra]

    def slot_meals(self) -> list:
        """실제로 짜는 끼니 종류 (아침·점심·저녁 순서)"""
        return sorted({m for _d, m in self.slots()}, key=meal_rank)

    def check(self) -> None:
        if (not self.meals and not self.extra_slots) or any(m not in MEAL_KO for m in self.meals):
            raise ValueError("끼니는 아침·점심·저녁 중에서 골라 주세요.")
        for x, m in self.extra_slots:
            if m not in MEAL_KO:
                raise ValueError("끼니는 아침·점심·저녁 중에서 골라 주세요.")
            try:
                d = date.fromisoformat(x)
            except (TypeError, ValueError):
                raise ValueError("추가 끼니의 날짜 형식이 올바르지 않아요.") from None
            if not self.start <= d <= self.end:
                raise ValueError(f"추가 끼니 날짜({x})가 식단 기간 밖이에요.")
        if not 1 <= self.people <= MAX_PEOPLE:
            raise ValueError(f"인원은 1명에서 {MAX_PEOPLE}명 사이로 입력해 주세요.")
        if self.budget <= 0:
            raise ValueError("예산은 0원보다 크게 입력해 주세요.")
        if self.end < self.start:
            raise ValueError("종료일은 시작일과 같거나 이후여야 해요.")
        if (self.end - self.start).days + 1 > MAX_DAYS:
            raise ValueError(f"기간은 최대 {MAX_DAYS}일까지 만들 수 있어요.")
        if not self.slots():
            raise ValueError("고른 요일·끼니에서 외식·건너뛰는 날을 빼면 식단을 짤 끼니가 없어요.")
        if len(self.must) > MUST_MAX:
            raise ValueError(f"꼭 넣을 메뉴는 {MUST_MAX}개까지 적어 주세요.")
        if len(self.must) > len(self.slots()):
            raise ValueError(f"꼭 넣을 메뉴({len(self.must)}개)가 식단을 짤 끼니 수({len(self.slots())}끼)보다 많아요.")

    def cache_key(self) -> str:
        d = {"start": self.start.isoformat(), "end": self.end.isoformat(), "people": self.people, "budget": self.budget,
             "meals": sorted(self.meals), "skip": sorted(x.isoformat() for x in self.skip_dates),
             "exclude": sorted(self.exclude), "diet": self.diet, "mild": self.mild, "max_minutes": self.max_minutes,
             "max_difficulty": self.max_difficulty, "banned": sorted(self.banned), "liked": sorted(self.liked),
             "lunch_days": sorted(self.lunch_days), "dinner_days": sorted(self.dinner_days),
             "reuse": self.reuse, "fridge_first": self.fridge_first,
             "daycare": [[d, list(ms)] for d, ms in self.daycare], "avoid": sorted(self.avoid_heads),
             "breakfast_days": sorted(self.breakfast_days), "extra": sorted([x, m] for x, m in self.extra_slots),
             "must": sorted(self.must), "model": ai_client.model_name(), "v": 4}
        return hashlib.sha256(json.dumps(d, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()

    def daycare_by_date(self) -> dict:
        return {d: list(ms) for d, ms in self.daycare}

    def to_dict(self) -> dict:
        """다시 시도용으로 저장할 수 있는 모양 (날짜는 글자, 집합은 목록)"""
        return {"start": self.start.isoformat(), "end": self.end.isoformat(), "people": self.people,
                "budget": self.budget, "meals": list(self.meals), "skip": sorted(x.isoformat() for x in self.skip_dates),
                "exclude": sorted(self.exclude), "diet": self.diet, "mild": self.mild, "max_minutes": self.max_minutes,
                "max_difficulty": self.max_difficulty, "banned": list(self.banned), "liked": list(self.liked),
                "lunch_days": sorted(self.lunch_days), "dinner_days": sorted(self.dinner_days), "reuse": self.reuse,
                "fridge_first": self.fridge_first, "daycare": [[d, list(ms)] for d, ms in self.daycare],
                "avoid_heads": list(self.avoid_heads), "breakfast_days": sorted(self.breakfast_days),
                "extra_slots": sorted([x, m] for x, m in self.extra_slots), "must": list(self.must)}

    @classmethod
    def from_dict(cls, d: dict) -> "AIRequest":
        return cls(start=date.fromisoformat(d["start"]), end=date.fromisoformat(d["end"]), people=int(d["people"]),
                   budget=int(d["budget"]), meals=tuple(d.get("meals") or (DINNER,)),
                   skip_dates=frozenset(date.fromisoformat(x) for x in d.get("skip") or ()),
                   exclude=frozenset(d.get("exclude") or ()), diet=bool(d.get("diet")), mild=bool(d.get("mild")),
                   max_minutes=d.get("max_minutes"), max_difficulty=d.get("max_difficulty"),
                   banned=tuple(d.get("banned") or ()), liked=tuple(d.get("liked") or ()),
                   lunch_days=frozenset(d.get("lunch_days", range(7))), dinner_days=frozenset(d.get("dinner_days", range(7))),
                   reuse=bool(d.get("reuse")), fridge_first=bool(d.get("fridge_first")),
                   daycare=tuple((x, tuple(ms)) for x, ms in d.get("daycare") or ()),
                   avoid_heads=tuple(d.get("avoid_heads") or ()),
                   breakfast_days=frozenset(d.get("breakfast_days", range(7))),
                   extra_slots=tuple((x, m) for x, m in d.get("extra_slots") or ()),
                   must=tuple(d.get("must") or ()))


@dataclass
class AIResult:
    plans: list                       # 검증을 통과한 주만 담은 PlanResult 목록 (통과한 주가 없으면 빈 목록)
    source: str                       # "ai"(모든 주 통과) | "partial"(일부 주만 통과) | "failed" | "cache"
    notice: str = ""                  # 화면에 보여줄 안내
    usage: dict = field(default_factory=dict)
    attempts: int = 0
    errors: list = field(default_factory=list)
    run_id: int | None = None
    ai_menus: dict = field(default_factory=dict)   # 이번 식단에 새로 나온 AI 메뉴 {이름: 메뉴 딕셔너리}
    failed_weeks: list = field(default_factory=list)  # 통과하지 못한 주 [{start, end, budget, errors, request}] (다시 시도용)
    strategy: dict = field(default_factory=dict)      # 전체 전략 응답 (화면 안내·기록용)

    @property
    def total_cost(self) -> int:
        return sum(p.total_cost for p in self.plans)


# ================================================================ 프롬프트·스키마
def _unit_price(name: str) -> float:
    unit, pack_qty, pack_price, _cat = INGREDIENTS[name]
    return pack_price / pack_qty


def _menu_schema() -> dict:
    return {
        "type": "object", "additionalProperties": False,
        "required": ["name", "role", "tag", "spicy", "main_ingredient", "cuisine", "method", "minutes", "difficulty",
                     "summary", "steps", "storage", "substitutes", "ingredients"],
        "properties": {
            "name": {"type": "string"},
            "role": {"type": "string", "enum": list(ROLES)},
            "tag": {"type": "string", "enum": list(TAGS)},
            "spicy": {"type": "boolean"},
            "main_ingredient": {"type": "string", "enum": list(MAINS)},
            "cuisine": {"type": "string", "enum": list(CUISINES)},
            "method": {"type": "string", "enum": list(METHODS)},
            "minutes": {"type": "integer"},
            "difficulty": {"type": "integer"},
            "summary": {"type": "string"},
            "steps": {"type": "array", "items": {"type": "string"}},
            "storage": {"type": "string"},                                   # 만든 음식 보관 방법
            "substitutes": {"type": "array", "items": {"type": "string"}},  # '원래 재료 -> 대체 재료'
            "ingredients": {"type": "array", "items": {
                "type": "object", "additionalProperties": False,
                "required": ["name", "qty", "unit", "pack_qty", "pack_price", "category"],
                "properties": {"name": {"type": "string"}, "qty": {"type": "number"},
                               "unit": {"type": "string", "enum": list(menu_data.AI_UNITS)},
                               "pack_qty": {"type": "number"}, "pack_price": {"type": "integer"},
                               "category": {"type": "string", "enum": list(menu_data.CATEGORY_ORDER)}}}},
        },
    }


def plan_schema(req: AIRequest) -> dict:
    return {
        "type": "object", "additionalProperties": False, "required": ["key_ingredients", "menus", "meals"],
        "properties": {
            # 메뉴를 정하기 전에 먼저 이번 주에 사서 돌려 쓸 주요 재료를 정해요 (앱은 계산에 쓰지 않고, 계획을 먼저 세우게 하는 칸)
            "key_ingredients": {"type": "array", "items": {
                "type": "object", "additionalProperties": False, "required": ["name", "use_in"],
                "properties": {"name": {"type": "string"}, "use_in": {"type": "string"}}}},
            "menus": {"type": "array", "items": _menu_schema()},
            "meals": {"type": "array", "items": {
                "type": "object", "additionalProperties": False, "required": ["date", "meal", "head", "others"],
                "properties": {
                    "date": {"type": "string", "enum": sorted({d.isoformat() for d, _m in req.slots()})},
                    "meal": {"type": "string", "enum": req.slot_meals()},
                    "head": {"type": "string"},                                   # 일품(one) 또는 주메뉴(main) 1개
                    "others": {"type": "array", "items": {"type": "string"}},     # 국·반찬 0~2개
                }}},
        },
    }


def swap_schema() -> dict:
    return {"type": "object", "additionalProperties": False, "required": ["menu"], "properties": {"menu": _menu_schema()}}


def _ingredient_table() -> str:
    lines = []
    for name in sorted(INGREDIENTS):
        if name in menu_data.AI_INGREDIENTS:
            continue
        unit, pack_qty, pack_price, _cat = INGREDIENTS[name]
        lines.append(f"- {name}: {unit} 단위 · 포장 {pack_qty:g}{unit} {pack_price:,}원")
    return "\n".join(lines)


def strategy_schema(req: AIRequest, n_weeks: int) -> dict:
    """전체 전략: 주별 장보기 계획(살 재료·구매일·쓰는 곳·보관 일수)·대표 메뉴 후보·남는 재료 처리"""
    days = [req.start + timedelta(days=i) for i in range((req.end - req.start).days + 1)]
    return {
        "type": "object", "additionalProperties": False, "required": ["overview", "weeks"],
        "properties": {
            "overview": {"type": "string"},
            "weeks": {"type": "array", "items": {
                "type": "object", "additionalProperties": False,
                "required": ["week", "focus", "buy", "head_ideas", "carry_over"],
                "properties": {
                    "week": {"type": "integer", "enum": list(range(1, n_weeks + 1))},
                    "focus": {"type": "string"},
                    "buy": {"type": "array", "items": {
                        "type": "object", "additionalProperties": False,
                        "required": ["name", "buy_on", "use_in", "keep_days"],
                        "properties": {"name": {"type": "string"},
                                       "buy_on": {"type": "string", "enum": [d.isoformat() for d in days]},
                                       "use_in": {"type": "string"}, "keep_days": {"type": "integer"}}}},
                    "head_ideas": {"type": "array", "items": {"type": "string"}},
                    "carry_over": {"type": "string"},
                }}},
        },
    }


def _read_prompt(file_name: str) -> str:
    """prompts/ 의 .md 파일을 읽어 주석(<!-- -->)을 빼고 재료 가격표를 넣는다. 매번 읽어서 고치면 바로 반영돼요"""
    path = PROMPT_DIR / file_name
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as e:
        raise AIPlanError(f"AI 규칙 파일({path.name})을 읽지 못했어요. prompts 폴더를 확인해 주세요. ({e})") from e
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S).strip()
    if "{{INGREDIENT_TABLE}}" not in text:
        raise AIPlanError(f"AI 규칙 파일({path.name})에 {{{{INGREDIENT_TABLE}}}} 자리가 없어요. 지우지 말고 남겨 주세요.")
    return text.replace("{{INGREDIENT_TABLE}}", _ingredient_table())


def system_prompt() -> str:
    """주별 식단·메뉴 바꾸기 규칙 (prompts/meal_plan_system.md)"""
    return _read_prompt(PLAN_PROMPT)


def strategy_prompt() -> str:
    """전체 전략 규칙 (prompts/meal_strategy_system.md)"""
    return _read_prompt(STRATEGY_PROMPT)


def user_prompt(req: AIRequest, ctx: dict | None = None) -> str:
    """주 하나(또는 기간 전체)를 짜 달라는 요청 글. ctx: 앞 끼니 기록·냉장고 재고 등 (_context, _week_ctx 참고)"""
    ctx = ctx or {}
    slots = req.slots()
    per = req.budget * 0.7 / max(1, len(slots) * req.people)      # 포장 올림으로 늘어나는 몫을 남겨 둬요
    days = [f"{d.isoformat()}({WEEKDAY_KO[d.weekday()]}) {MEAL_KO[m]}({m})" for d, m in slots]
    head = "아래 조건으로 식단을 짜 주세요."
    if ctx.get("week"):
        head = f"전체 {ctx['weeks']}주 식단 중 {ctx['week']}주차를 짜 주세요. 앞 주 식단은 이미 정해졌어요."
        if ctx.get("parallel"):
            head = (f"전체 {ctx['weeks']}주 식단 중 {ctx['week']}주차를 짜 주세요. 다른 주는 동시에 짜고 있어요. "
                    "주끼리 대표 메뉴가 겹치지 않게 [이번 주 계획]의 대표 메뉴 후보를 먼저 써 주세요.")
    season = {12: "겨울", 1: "겨울", 2: "겨울", 3: "봄", 4: "봄", 5: "봄",
              6: "여름", 7: "여름", 8: "여름"}.get(req.start.month, "가을")
    cond = [
        f"- 시기: {req.start.month}월({season}). 이 계절 제철 재료를 활용하면 좋아요",
        f"- 인원: {req.people}명 (재료 양은 1인분 기준으로 쓰면 파이썬이 인원수를 곱해요)",
        f"- 이번 예산: {req.budget:,}원 (장보기 포장 단위 기준). 1인 한 끼 재료비 목표는 약 {per:,.0f}원 이하",
        f"- 식단을 짤 날짜·끼니 ({len(slots)}끼):\n  " + "\n  ".join(days),
    ]
    prior = ctx.get("prior") or []
    recent = sorted({p["head"] for p in prior if (req.start - date.fromisoformat(p["date"])).days < RECENT_DAYS})
    if recent:
        cond.append(f"- 최근 15일 안에 먹은 대표 메뉴 (다시 쓰지 마세요): {', '.join(recent)}")
    if prior:
        last = prior[-3:]
        cond.append("- 바로 앞 끼니 (주재료·조리법이 이어서 겹치지 않게): "
                    + ", ".join(f"{p['date'][5:]} {MEAL_KO.get(p['meal'], '')} {p['head']}({p['main']}·{p['method']})"
                                for p in last))
    if ctx.get("soft"):
        cond.append(f"- 지난달에 먹은 메뉴 (가급적 피하고 새 메뉴를 섞어 주세요): {', '.join(ctx['soft'][:30])}")
    if ctx.get("fridge"):
        how = "이번 주에 꼭 먼저 써 주세요. 임박 표시는 첫 2~3일 안에" if req.fridge_first else "참고하고, 임박 표시는 먼저 써 주세요"
        cond.append(f"- 냉장고에 있는 재료 ({how}): " + ", ".join(ctx["fridge"][:25]))
    if ctx.get("leftover"):
        cond.append("- 앞 주에 포장째 사서 남은 재료 (사지 말고 먼저 써 주세요): " + ", ".join(ctx["leftover"][:15]))
    plan = ctx.get("strategy_week")
    if plan:
        lines = ["[전체 전략] " + (ctx.get("overview") or "").strip()]
        if plan.get("focus"):
            lines.append("[이번 주 계획] " + plan["focus"])
        if plan.get("buy"):
            lines.append("- 살 재료(구매일 · 쓰는 곳 · 며칠 안에): " + "; ".join(
                f"{b['name']}({b['buy_on'][5:]} · {b['use_in']} · {b['keep_days']}일)" for b in plan["buy"][:20]))
        if plan.get("head_ideas"):
            lines.append("- 대표 메뉴 후보: " + ", ".join(plan["head_ideas"][:21]))
        if plan.get("carry_over"):
            lines.append("- 남는 재료 계획: " + plan["carry_over"])
        cond.append("\n".join(lines))
    return head + "\n" + "\n".join(cond + conditions(req))


def conditions(req: AIRequest) -> list:
    """제외 재료·맵기·다이어트·조리 시간·싫어요 같은 지켜야 할 조건 문장 목록"""
    cond = []
    if req.must:
        cond.append(f"- 꼭 넣을 메뉴 (이 기간 안에 각각 한 번 이상, 끼니의 대표 메뉴로): {', '.join(req.must)}. "
                    "메뉴 이름에 이 글자가 그대로 들어가게 지어 주세요 (예: '카레' -> '돼지고기 카레'). "
                    "최근에 먹었거나 다이어트·좋아요 같은 '가급적' 조건보다 우선이에요. 단, 제외 재료·맵지 않게는 지켜요")
    if req.exclude:
        cond.append(f"- 이 재료는 절대 쓰지 마세요: {', '.join(sorted(req.exclude))}")
    if req.mild:
        cond.append("- 아이와 함께 먹어요: 맵거나 자극적인 메뉴(spicy)는 넣지 마세요. 고추장·고춧가루·청양고추가 들어가면 매운 메뉴예요.")
    if req.diet:
        cond.append("- 다이어트 중이에요: 튀김(method=튀김)·기름지고 단 메뉴(삼겹살구이, 짜장, 카레, 소시지볶음 등)는 피하고, "
                    "채소·단백질 위주로 짜 주세요.")
    if req.max_minutes:
        cond.append(f"- 조리 시간은 메뉴마다 {req.max_minutes}분 이하")
    if req.max_difficulty:
        cond.append(f"- 난이도는 {req.max_difficulty} 이하")
    if req.banned:
        cond.append(f"- 싫어하는 메뉴(넣지 마세요): {', '.join(req.banned)}")
    if req.liked:
        cond.append(f"- 좋아하는 메뉴(가끔 넣어 주세요): {', '.join(req.liked[:15])}")
    if req.reuse:
        cond.append("- 재료를 남기지 않게 짜 주세요: 포장째 산 재료(대파·두부·양배추·고기 팩 등)를 여러 끼니에 나눠 다 쓰고, "
                    "한 번만 조금 쓰는 재료는 피해요. 앱이 남는 재료를 계산해서 많이 남으면 다시 요청해요.")
    dc = [(d, ms) for d, ms in req.daycare if req.start.isoformat() <= d <= req.end.isoformat()]
    if dc:
        cond.append("- 어린이집 점심 (그날 저녁은 같은 메뉴를 넣지 말고, 같은 주재료도 피해 주세요): "
                    + "; ".join(f"{d[5:]} {', '.join(ms)}" for d, ms in dc[:31]))
    if req.avoid_heads:
        cond.append(f"- 이미 정해진 뒤쪽 날짜의 대표 메뉴 (겹치지 마세요): {', '.join(req.avoid_heads[:30])}")
    return cond


# ================================================================ 검증
_NOTE_RE = re.compile(r"\s*[(\[][^()\[\]]*[)\]]\s*$")


def clean_name(name) -> str:
    """메뉴 이름 끝의 괄호 메모를 뗀다: '계란말이(간단 반찬)' -> '계란말이'. 떼면 비는 이름은 그대로"""
    name = str(name or "").strip()
    out = _NOTE_RE.sub("", name).strip()
    return out or name


def _menu_from_ai(d: dict) -> tuple:
    """AI 메뉴 정의 -> (menu_data 등록용 딕셔너리, 문제 목록)"""
    errors = []
    name = clean_name(d.get("name", ""))
    if not name or len(name) > 30:
        return None, [f"메뉴 이름이 비었거나 너무 길어요: '{name[:40]}'"]
    recipe, new_ings = {}, {}
    for it in d.get("ingredients", []):
        ing, qty = str(it.get("name", "")).strip(), it.get("qty")
        if ing.split("(")[0].strip() in PANTRY and ing not in INGREDIENTS:
            continue                     # 기본 양념은 집에 있다고 보고 장보기에서 빼요 (AI 가 넣어도 다시 묻지 않아요)
        try:
            qty = float(qty)
        except (TypeError, ValueError):
            errors.append(f"'{name}': '{ing}' 양이 숫자가 아니에요")
            continue
        unit, factor, err = _ingredient_unit(name, ing, it, new_ings)
        qty = round(qty * factor, 3)
        if err:
            errors.append(err)
            continue
        lo, hi = QTY_RANGE.get(unit, DEFAULT_RANGE)
        if 0 < qty < lo and factor != 1:
            qty = lo                     # g 를 단·개로 바꾸면 아주 작아질 수 있어요 (대파 5g = 0.006단). 최소량으로 올려요
        if not lo <= qty <= hi:
            errors.append(f"'{name}': '{ing}' 1인분 양 {qty:g}{unit} 이(가) 범위({lo:g}~{hi:g}) 밖이에요")
            continue
        if ing in new_ings:
            spec = new_ings[ing]
            one = qty / spec[1] * spec[2]
            if one > MAX_AI_ING_PER_SERVING:
                errors.append(f"'{name}': '{ing}' 1인분 값이 {one:,.0f}원이에요. 포장 수량·가격을 다시 확인해 주세요")
                continue
        recipe[ing] = recipe.get(ing, 0) + qty
    if not recipe:
        errors.append(f"'{name}': 재료가 하나도 없어요")
    if d.get("role") not in ROLES or d.get("tag") not in TAGS:
        errors.append(f"'{name}': 역할(role) 또는 분류(tag)가 올바르지 않아요")
    try:
        minutes = max(5, min(180, int(d.get("minutes", 20))))
        difficulty = max(1, min(3, int(d.get("difficulty", 2))))
    except (TypeError, ValueError):
        minutes, difficulty = 20, 2
    steps = [str(s).strip()[:255] for s in d.get("steps", []) if str(s).strip()]
    if len(steps) < 2:
        errors.append(f"'{name}': 조리 순서가 너무 짧아요")
    out = {"name": name, "role": d.get("role"), "tag": d.get("tag"), "recipe": recipe, "spicy": bool(d.get("spicy")),
           "info": {"minutes": minutes, "difficulty": difficulty, "summary": str(d.get("summary", ""))[:200],
                    "steps": steps[:8], "tip": "", "new_ings": new_ings,
                    "storage": str(d.get("storage", ""))[:200],
                    "substitutes": [str(x)[:60] for x in (d.get("substitutes") or []) if str(x).strip()][:3],
                    **_attrs_of(d)}}
    return out, errors


def _attrs_of(d: dict) -> dict:
    """메뉴 정의에서 주재료·음식 종류·조리법 (모르는 값은 '기타')"""
    return {"main": d.get("main_ingredient") if d.get("main_ingredient") in MAINS else "기타",
            "cuisine": d.get("cuisine") if d.get("cuisine") in CUISINES else "",
            "method": d.get("method") if d.get("method") in METHODS else "기타"}


def _attrs_for(name: str, data: dict | None = None) -> dict:
    """메뉴 이름 -> 주재료·조리법. 이번 응답의 정의 -> 저장된 AI 메뉴 순서로 찾고, 모르면 '기타'"""
    for d in (data or {}).get("menus") or []:
        if clean_name(d.get("name", "")) == name:
            return _attrs_of(d)
    info = menu_data.AI_INFO.get(name) or {}
    return {"main": info.get("main", "기타"), "cuisine": info.get("cuisine", ""), "method": info.get("method", "기타")}


def _ingredient_unit(menu: str, ing: str, it: dict, new_ings: dict) -> tuple:
    """재료 하나의 단위를 정한다. 가격표 재료는 가격표 단위, 없는 재료는 AI 가 적어 준 포장·가격을 검사해 new_ings 에 넣어요.
    반환: (단위, 양에 곱할 수, 문제 문구 또는 "")  예) 대파 80g -> 가격표 단위 '단'(1단 약 800g) -> 0.1단"""
    if not ing or len(ing) > 20:
        return "", 1, f"'{menu}': 재료 이름이 비었거나 너무 길어요 ('{ing[:30]}')"
    if ing in INGREDIENTS and ing not in menu_data.AI_INGREDIENTS:        # 가격표 재료
        unit, got = INGREDIENTS[ing][0], it.get("unit")
        if not got or got == unit:
            return unit, 1, ""
        per = _grams_per_unit(ing) if got in ("g", "ml") else None
        if per:                                   # g 로 적었으면 가격표 단위로 바꿔요 (1개·1단 평균 무게, 추정치)
            return unit, 1 / per, ""
        return "", 1, f"'{menu}': '{ing}'은(는) 가격표 단위 '{unit}'로 써 주세요 (지금 '{got}')"
    unit, cat = it.get("unit"), it.get("category")
    try:
        pack_qty, pack_price = float(it.get("pack_qty") or 0), int(it.get("pack_price") or 0)
    except (TypeError, ValueError):
        pack_qty, pack_price = 0, 0
    if unit not in menu_data.AI_UNITS or cat not in menu_data.CATEGORY_ORDER:
        return "", 1, f"'{menu}': 가격표에 없는 재료 '{ing}'의 단위(unit)나 분류(category)가 올바르지 않아요"
    if not 0 < pack_qty <= 10000 or not 100 <= pack_price <= 100000 or (unit in ("g", "ml") and pack_qty < 20):
        return "", 1, (f"'{menu}': 가격표에 없는 재료 '{ing}'의 포장 수량(pack_qty)·가격(pack_price)을 "
                    f"실제 마트 기준으로 적어 주세요 (가격은 100~100,000원, g·ml 이면 포장 무게 그대로 예: 200g 포장 -> 200)")
    new_ings[ing] = (unit, pack_qty, pack_price, cat)
    return unit, 1, ""


_EXTRA_G_PER_UNIT = {"계란": 55, "라면사리": 110}     # 시세 규칙에 무게가 없는 재료 (추정치)


def _grams_per_unit(ing: str):
    """개·단·모·마리 단위 재료 1단위의 평균 무게(g). 모르면 None"""
    if ing in _EXTRA_G_PER_UNIT:
        return _EXTRA_G_PER_UNIT[ing]
    try:
        import svc_receipt
        return (svc_receipt._load_rules().SEARCH.get(ing) or {}).get("g_per_unit")
    except Exception:          # 시세 규칙 파일을 못 읽어도 검증은 계속해요 (그 재료만 단위 오류로 다시 요청)
        return None


def _menu_ok_for_request(name: str, role: str, recipe: dict, minutes: int, difficulty: int, spicy: bool,
                         req: AIRequest, method: str = "기타") -> list:
    errors = []
    bad = excluded_hits(recipe, req.exclude, name)       # 재료 이름 + 메뉴 이름(김치볶음밥) + 다른 이름(묵은지)
    if bad:
        errors.append(f"'{name}': 제외 재료({', '.join(bad)})가 들어 있어요")
    if req.mild and spicy:
        errors.append(f"'{name}': 매운 메뉴는 넣지 않기로 했어요")
    if req.diet and method == "튀김":
        errors.append(f"'{name}': 다이어트 중에는 튀김 메뉴를 피하기로 했어요")
    if name in req.banned:
        errors.append(f"'{name}': 싫어요 표시한 메뉴예요")
    if req.max_minutes and minutes > req.max_minutes:
        errors.append(f"'{name}': 조리 시간 {minutes}분이 상한 {req.max_minutes}분보다 길어요")
    if req.max_difficulty and difficulty > req.max_difficulty:
        errors.append(f"'{name}': 난이도 {difficulty}가 상한 {req.max_difficulty}보다 높아요")
    return errors


def _resolve_menus(data: dict, req: AIRequest) -> tuple:
    """응답의 메뉴 정의를 확인한다. 반환: ({이름: Menu}, {이름: 새 AI 메뉴 딕셔너리}, {메뉴 이름: 문제 목록})
    문제가 있는 메뉴는 등록하지 않아요. 그 메뉴를 쓰는 끼니만 '다시 짜기'가 돼요 (안 쓰는 메뉴면 무시)."""
    menu_errs, defined, new_ai = {}, {}, {}
    for d in data.get("menus", []) or []:
        md, errs = _menu_from_ai(d)
        if md is None:
            continue
        if not errs and md["name"] in defined:
            errs = [f"'{md['name']}' 메뉴를 두 번 정의했어요"]
        if not errs:
            errs = _menu_ok_for_request(md["name"], md["role"], md["recipe"], md["info"]["minutes"],
                                        md["info"]["difficulty"], md["spicy"], req, md["info"]["method"])
        if errs:
            menu_errs.setdefault(md["name"], []).extend(errs)
            continue
        defined[md["name"]] = md
    menus = {}
    for name, md in defined.items():
        for ing, spec in md["info"]["new_ings"].items():        # 가격표에 없는 재료는 'AI 추정 가격'으로 등록
            menu_data.register_ai_ingredient(ing, *spec)
        menus[name] = menu_data.Menu(name, md["role"], md["tag"], md["recipe"])
        new_ai[name] = md
    return menus, new_ai, menu_errs


def _lookup(name: str, ai_menus: dict):
    return ai_menus.get(name)


def _old_menu(name: str):
    """지난 식단에 있던 기존 메뉴를 DB(menu·menu_ingredient 표)에서 읽어 Menu 로 만든다 (메뉴 바꾸기용, 읽기만 해요)"""
    with db.session() as c:
        row = repo.menu_recipe_items(c, name)
    if not row or not row["recipe"] or any(k not in INGREDIENTS for k in row["recipe"]):
        return None
    return menu_data.Menu(name, row["role"], row["tag"] or "veg", row["recipe"])


def _trim_extras(menus: list) -> list:
    """앱이 고칠 수 있는 구성 문제는 다시 묻지 않고 정리해요 (앞에 적힌 것부터 남겨요)
    - 같은 메뉴가 두 번이면 한 번만, 일품·주메뉴가 둘 이상이면 첫 번째만
    - 일품은 곁들이 1개, 주메뉴·찌개 정식·반찬 정식은 2개, 국·찌개는 1개까지"""
    seen, uniq = set(), []
    for m in menus:
        if m.name not in seen:
            seen.add(m.name)
            uniq.append(m)
    menus = uniq
    heads = [m for m in menus if m.role in ("one", "main")]
    head = heads[0] if heads else (next((m for m in menus if m.role == "soup"), None) or (menus[0] if menus else None))
    if head is None:
        return menus
    rest, soup_used = [], head.role == "soup"
    for m in menus:
        if m is head or m.role in ("one", "main"):
            continue
        if m.role == "soup":
            if soup_used:
                continue
            soup_used = True
        rest.append(m)
    limit = 1 if head.role == "one" else 2
    return [head] + rest[:limit]


def _check_combo(label: str, menus: list) -> list:
    """_trim_extras 로 정리한 뒤의 구성 검사. 주메뉴만(밥 + 주메뉴), 국·찌개만, 반찬 2~3개 정식도 집밥으로 괜찮아서 받아요"""
    if not menus:
        return [f"{label}: 메뉴가 비었어요"]
    roles = [m.role for m in menus]
    if not any(r in ("one", "main") for r in roles):
        return []                       # 찌개 정식(국·찌개 + 반찬) 또는 반찬 정식: _trim_extras 가 개수를 맞춰요
    if roles.count("one") + roles.count("main") == 1 and len(roles) <= 3 and roles.count("soup") <= 1:
        return []
    heads = [r for r in roles if r in ("one", "main")]
    now = ", ".join(f"{m.name}={ROLE_KO.get(m.role, m.role)}" for m in menus)
    if len(heads) > 1:
        return [f"{label}: 일품·주메뉴는 1개만 넣어요 (지금 {now}). 하나는 다른 날로 옮겨 주세요"]
    if not heads:                       # 찌개 정식: 밥 + 국·찌개 1개 + 반찬 1~2개
        if roles.count("soup") == 1 and 1 <= roles.count("side") <= 2 and len(roles) <= 3:
            return [] if len(set(m.name for m in menus)) == len(menus) else [f"{label}: 같은 메뉴가 두 번 들어 있어요"]
        return [f"{label}: 주메뉴 없이 차리려면 국·찌개 1개 + 반찬 1~2개여야 해요 (지금 {now})"]
    rest = [r for r in roles if r not in ("one", "main")]
    if heads[0] == "one" and len(rest) > 1:
        return [f"{label}: 일품에는 국·반찬을 1개까지만 곁들여요"]
    if heads[0] == "main" and not 1 <= len(rest) <= 2:
        return [f"{label}: 주메뉴에는 국·반찬이 1~2개 필요해요"]
    if rest.count("soup") > 1:
        return [f"{label}: 국·찌개는 1개만 넣어요"]
    if len(set(m.name for m in menus)) != len(menus):
        return [f"{label}: 같은 메뉴가 두 번 들어 있어요"]
    return []


def validate(data: dict, req: AIRequest, bad: set | None = None, prior: list | None = None,
             detail: dict | None = None, strict_waste: bool = False) -> tuple:
    """AI 응답을 검증하고 식단(PlanResult 목록)으로 바꾼다.
    반환: (plans 또는 None, 문제 목록, 새 AI 메뉴 {이름: 딕셔너리})
    bad 에 집합을 넘기면 다시 짜야 할 (날짜, 끼니) 를 모아 줘요 (틀린 끼니만 다시 요청할 때 써요)
    prior: 앞 끼니 기록 [{date, meal, head, main, method}] (최근 15일 중복·연속 주재료 검사)
    detail 에 딕셔너리를 넘기면 통과한 끼니 by_slot 를 담아 줘요
    strict_waste: '재료 남기지 않게'일 때 포장째 사서 많이 남는 재료가 있으면 다시 요청해요"""
    bad = set() if bad is None else bad
    if not isinstance(data, dict):
        bad.update((d.isoformat(), m) for d, m in req.slots())
        return None, ["응답이 JSON 객체가 아니에요"], {}
    ai_menus, new_ai, menu_errs = _resolve_menus(data, req)
    errors = []
    want = {(d.isoformat(), m) for d, m in req.slots()}
    daycare = req.daycare_by_date()
    avoid = set(req.avoid_heads)
    by_slot = {}
    for row in data.get("meals", []) or []:
        key = (str(row.get("date", "")), str(row.get("meal", "")))
        label = f"{key[0]} {MEAL_KO.get(key[1], key[1])}"
        if key not in want:
            errors.append(f"{label}: 요청하지 않은 날짜·끼니예요")
            continue
        if key in by_slot:
            continue                          # 같은 끼니가 또 있으면 앞의 것을 써요
        menus, missing = [], []
        names = ([row["head"]] + list(row.get("others") or [])) if "head" in row else (row.get("menus") or [])
        for i, n in enumerate(names):
            raw = str(n).strip()
            m = _lookup(raw, ai_menus) or _lookup(clean_name(raw), ai_menus)
            if m:
                menus.append(m)
            elif i == 0 or menu_errs.get(clean_name(raw)) or menu_errs.get(raw):
                missing.append(clean_name(raw))      # 대표 메뉴가 없거나, 정의는 했는데 틀린 메뉴면 다시 물어요
            # 정의하지 않은 곁들이(국·반찬)는 빼고 차려요 (다시 묻지 않아요)
        errs = []
        for n in missing:
            errs += menu_errs.get(n) or [f"{label}: '{n}'은(는) menus 에 정의되지 않은 메뉴예요"]
        if not errs:
            menus = _trim_extras(menus)
            errs = _check_combo(label, menus)
            head = _head(menus) if menus else ""
            if head in avoid and not _is_must(req, head):
                errs.append(f"{label}: '{head}'은(는) 뒤쪽 날짜 식단에 이미 있어요. 다른 메뉴로 바꿔 주세요")
            for dm in daycare.get(key[0], []):
                if key[1] == DINNER and any(_same_dish(m.name, dm) for m in menus):
                    errs.append(f"{label}: 그날 어린이집 점심({dm})과 같은 메뉴예요. 다른 메뉴로 바꿔 주세요")
                    break
        if errs:
            errors.extend(errs)
            bad.add(key)
            continue
        by_slot[key] = menus
    missing_slots = sorted(want - set(by_slot) - bad)
    if missing_slots:
        errors.append("식단이 빠진 날짜·끼니: " + ", ".join(f"{d} {MEAL_KO[m]}" for d, m in missing_slots[:10]))
        bad.update(missing_slots)
    errors.extend(_check_repeats(by_slot, req, bad, prior or [], data))
    errors.extend(_check_must(by_slot, req, bad))
    errors = list(dict.fromkeys(errors))     # 같은 문구는 한 번만
    if errors:
        return None, errors, new_ai
    plans = _build_plans(by_slot, req)
    cost = sum(p.total_cost for p in plans)
    if cost > req.budget:
        top = _expensive_menus(plans)
        waste = _wasted(plans)
        waste_names = {w[0] for w in waste[:3]}
        bad.update(k for k, menus in by_slot.items()
                   if any(m.name in top or set(m.recipe) & waste_names for m in menus))
        per = ", ".join(f"{n} {_menu_cost(n, ai_menus):,}원" for n in top)
        shop = sorted((i for p in plans for w in p.weeks for i in w.shopping), key=lambda i: -i.price)
        msg = [f"장보기 합계가 {cost:,}원으로 예산 {req.budget:,}원을 넘어요. 최소 {cost - req.budget:,}원을 줄여야 해요. "
               f"비싼 메뉴(1인분 재료비: {per})가 든 끼니를 더 싼 메뉴로 바꿔 주세요.",
               "지금 장보기 목록(앱 계산, 비싼 순): " + "; ".join(f"{i.name} {i.qty_text} {i.price:,}원({i.used_for})"
                                                         for i in shop[:12])
               + ". 비싼 재료를 줄이고, 이미 사는 재료를 다른 끼니에 돌려 쓰면 장보기 합계가 줄어요."]
        if waste:
            msg.append("포장째 사서 많이 남는 재료예요. 다른 끼니에도 이 재료를 쓰거나, 이 재료를 빼 주세요: "
                       + "; ".join(f"{n} {qty} {price:,}원 중 {left:,}원어치 남음 (쓰는 곳: {used})"
                                   for n, qty, price, left, used in waste[:5]))
        return None, msg, new_ai
    if strict_waste:
        waste = [w for w in _wasted(plans) if w[3] >= WASTE_MIN_WON and w[3] >= w[2] * WASTE_MIN_SHARE]
        if waste:
            names = {w[0] for w in waste[:3]}
            bad.update(k for k, menus in by_slot.items() if any(set(m.recipe) & names for m in menus))
            return None, ["재료를 남기지 않기로 했는데 포장째 사서 많이 남는 재료가 있어요. 이 재료를 다른 끼니에도 쓰거나 "
                          "다른 재료로 바꿔 주세요: " + "; ".join(f"{n} {qty} {price:,}원 중 {left:,}원어치 남음 (쓰는 곳: {used})"
                                                         for n, qty, price, left, used in waste[:3])], new_ai
    used = {m.name for p in plans for day in p.all_plans for m in day.menus}
    if detail is not None:
        detail["by_slot"] = by_slot
    return plans, [], {n: d for n, d in new_ai.items() if n in used}


def _same_dish(a: str, b: str) -> bool:
    """메뉴 이름이 같은 음식인지 (띄어쓰기 무시, 한쪽이 다른 쪽을 품으면 같다고 봐요: '닭죽' / '닭죽(유아)')"""
    x, y = re.sub(r"\s+", "", a or ""), re.sub(r"\s+", "", b or "")
    return bool(x and y) and (x == y or (len(y) >= 2 and y in x) or (len(x) >= 2 and x in y))


def _leftovers(plans: list) -> list:
    """포장 단위로 사서 남는 재료 (다음 주 요청에 '먼저 쓰기'로 알려 줘요): ['양파 약 1.5개', ...]"""
    out = []
    for p in plans:
        for w in p.weeks:
            for i in w.shopping:
                info = INGREDIENTS.get(i.name)
                if not info or not i.need:
                    continue
                unit, pack_qty = info[0], float(info[1])
                left = math.ceil(round(i.need / pack_qty, 6)) * pack_qty - i.need
                if left >= pack_qty * 0.25:
                    out.append(f"{i.name} 약 {round(left, 1):g}{unit}")
    return out


def _wasted(plans: list) -> list:
    """포장 올림으로 남는 재료값이 큰 순서: [(재료, 사는 양, 가격, 남는 값, 쓰는 곳)]"""
    out = []
    for p in plans:
        for w in p.weeks:
            for i in w.shopping:
                info = INGREDIENTS.get(i.name)
                if not info or not i.need:
                    continue
                left = int(i.price - i.need / info[1] * info[2])
                if left >= 500:
                    out.append((i.name, i.qty_text, i.price, left, i.used_for))
    return sorted(out, key=lambda x: -x[3])


def _menu_cost(name: str, ai_menus: dict) -> int:
    m = _lookup(name, ai_menus)
    return m.cost if m else 0


def _week_index(req: AIRequest, d: date) -> int:
    return (d - req.start).days // 7


def _head(menus: list) -> str:
    """한 끼의 대표 메뉴: 일품·주메뉴, 없으면(찌개 정식) 국·찌개"""
    return next((m.name for m in menus if m.role in ("one", "main")), None) \
        or next(m.name for m in menus if m.role in ("soup", "side"))


def _check_repeats(by_slot: dict, req: AIRequest, bad: set | None = None, prior: list | None = None,
                   data: dict | None = None) -> list:
    """대표 메뉴 중복·비슷한 메뉴·연속 주재료 검사. 앞 끼니 기록(prior)도 함께 봐요"""
    errors = []
    bad = set() if bad is None else bad
    seq = [dict(p, now=False) for p in (prior or [])]
    for (day, meal), menus in by_slot.items():
        h = _head(menus)
        a = _attrs_for(h, data)
        seq.append({"date": day, "meal": meal, "head": h, "main": a["main"], "method": a["method"], "now": True})
    seq.sort(key=lambda x: (x["date"], meal_rank(x["meal"])))
    for i, cur in enumerate(seq):
        if not cur["now"]:
            continue
        d = date.fromisoformat(cur["date"])
        key, label = (cur["date"], cur["meal"]), f"{cur['date']} {MEAL_KO.get(cur['meal'], '')}"
        before = seq[:i]
        same = [b for b in before if b["head"] == cur["head"] and (d - date.fromisoformat(b["date"])).days < RECENT_DAYS]
        if same and _is_must(req, cur["head"]) and not any(b["now"] for b in same):
            same = []                       # 꼭 넣을 메뉴는 지난 기록과 겹쳐도 괜찮아요 (이번 식단 안에서 두 번은 안 돼요)
        if same:
            errors.append(f"{label}: '{cur['head']}'은(는) {same[-1]['date']}에 먹었어요. 15일 안에는 다른 메뉴로 바꿔 주세요")
            bad.add(key)
            continue
        if not STRICT_VARIETY or cur["main"] == "기타" or cur["method"] == "기타":
            continue
        prev = before[-1] if before else None
        if prev and prev["main"] == cur["main"] and prev["method"] == cur["method"]:
            errors.append(f"{label}: 바로 앞 끼니({prev['head']})와 주재료({cur['main']})·조리법({cur['method']})이 같아요")
            bad.add(key)
            continue
        if len(before) >= 2 and before[-1]["main"] == before[-2]["main"] == cur["main"]:
            errors.append(f"{label}: 주재료 '{cur['main']}'이(가) 세 끼 연속이에요")
            bad.add(key)
            continue
        like = [b for b in before if b["main"] == cur["main"] and b["method"] == cur["method"]
                and (d - date.fromisoformat(b["date"])).days < SIMILAR_DAYS]
        if like:
            errors.append(f"{label}: '{cur['head']}'이(가) {like[-1]['date']}의 '{like[-1]['head']}'와 비슷해요 "
                          f"(주재료 {cur['main']}·조리법 {cur['method']}). 다른 주재료나 조리법으로 바꿔 주세요")
            bad.add(key)
    return errors


def _build_plans(by_slot: dict, req: AIRequest, week_budgets: dict | None = None) -> list:
    """검증된 식단 -> PlanResult 1개 (점심·저녁을 함께 짜면 한 식단에 담아서 장보기도 한 번에 계산해요.
    그래야 점심·저녁이 같은 재료를 나눠 쓰고, 일요일 점심 1끼만 따로 포장째 사는 일이 없어요)"""
    total_slots = max(1, len(by_slot))
    meals = sorted({m for _d, m in by_slot} or set(req.slot_meals()), key=meal_rank)
    meal = meals[0] if len(meals) == 1 else "both"
    result = PlanResult(meal=meal, people=req.people, start=req.start, end=req.end, budget=req.budget)
    weeks = {}
    for (day, m), menus in sorted(by_slot.items(), key=lambda kv: (kv[0][0], meal_rank(kv[0][1]))):
        d = date.fromisoformat(day)
        full = list(menus) if any(x.role == "one" for x in menus) else [RICE] + list(menus)
        weeks.setdefault(_week_index(req, d), []).append(DayPlan(date=d, menus=full, meal=m))
    for widx, days in sorted(weeks.items()):
        ws = req.start + timedelta(days=widx * 7)
        we = min(req.end, ws + timedelta(days=6))
        share = (week_budgets or {}).get(widx)
        if share is None:
            share = int(req.budget * len(days) / total_slots) // 100 * 100
        result.weeks.append(WeekPlan(index=widx + 1, start=ws, end=we, budget=int(share), plans=days,
                                     shopping=build_shopping(days, req.people)))
    if week_budgets is not None:
        result.budget = sum(w.budget for w in result.weeks)     # 통과한 주의 예산만
    return [result]


def _expensive_menus(plans: list) -> list:
    costs = {}
    for p in plans:
        for day in p.all_plans:
            for m in day.menus:
                if m.role != "rice":
                    costs[m.name] = m.cost
    return [n for n, _c in sorted(costs.items(), key=lambda x: -x[1])[:3]]


# ================================================================ 만들기 (AI -> 검증 -> 재시도 -> 대체)
def _add_usage(total: dict, u: dict) -> None:
    total["model"] = u.get("model", total.get("model", ""))
    for k in ("input_tokens", "output_tokens"):
        total[k] = total.get(k, 0) + int(u.get(k, 0))
    total["cost_usd"] = round(total.get("cost_usd", 0.0) + float(u.get("cost_usd", 0.0)), 6)


def make_plan(req: AIRequest, seed: int | None = None, use_cache: bool = True, progress=None) -> AIResult:
    """AI 식단을 만든다: 전체 전략 -> 주별 식단(7일씩) -> 파이썬 검증·계산.
    통과한 주만 plans 에 담고, 끝내 통과하지 못한 주는 failed_weeks 로 돌려줘요 (저장하지 않아요).
    AI 를 쓸 수 없으면 AIPlanError. 기존 규칙 엔진으로 대신 만들지 않아요.
    progress: 진행 상황 문구를 받는 함수 (화면 표시용, 없어도 돼요). seed 는 예전 호출과 맞추려고 남겨 둔 인자예요"""
    req.check()
    say = progress or (lambda _t: None)
    ctx = _context(req)
    if ctx["after"]:
        req = replace(req, avoid_heads=tuple(dict.fromkeys(list(req.avoid_heads) + ctx["after"])))
    key = req.cache_key()

    if use_cache:
        since = (datetime.now() - timedelta(hours=CACHE_HOURS)).strftime("%Y-%m-%d %H:%M:%S")
        with db.session() as c:
            cached = repo.find_ai_cache(c, key, since)
        if cached is not None:
            plans, _errors, new_ai = validate(cached.get("plan", cached), req, prior=ctx["prior"])
            if plans is not None:
                say("저장해 둔 AI 식단을 다시 썼어요 (비용 0원)")
                _register(new_ai)
                return AIResult(plans, "cache", "같은 조건으로 만든 AI 식단을 다시 사용했어요.", {}, 0, [], None, new_ai,
                                [], cached.get("strategy") or {})

    ok, why = ai_client.available()
    if not ok:
        _log_run("error", why)
        raise AIPlanError(f"AI 를 쓸 수 없어서 식단을 만들지 못했어요. {why}")
    plan_system, strat_system = system_prompt(), strategy_prompt()

    windows = _assign_must(req, [w for w in _week_requests(req) if w.slots()])   # 꼭 넣을 메뉴는 주마다 나눠 맡겨요
    usage, all_errors = {}, []
    say("AI 가 기간 전체의 식단 전략과 장보기 계획을 세우는 중이에요")
    try:
        strategy, _n = _make_strategy(req, windows, ctx, strat_system, usage, all_errors)   # 토큰·비용은 합산해요
        attempts = 0      # 주별 식단 요청 횟수 (전략 요청은 따로)
    except AIError as e:
        _log_run("error", str(e), usage)
        raise AIPlanError(f"AI 호출에 실패해서 식단을 만들지 못했어요. {e}") from e

    # 여러 주는 동시에 요청해서 기다리는 시간을 줄여요. '재료 남기지 않게'는 앞 주에 남은 재료를 다음 주에 넘겨야 해서 차례로 짜요
    if len(windows) > 1 and not req.reuse:
        by_slot, new_ai, data_all, failed, week_budgets, attempts = _make_weeks_parallel(
            req, windows, ctx, strategy, plan_system, say, usage, all_errors)
    else:
        by_slot, new_ai, data_all, failed, week_budgets = {}, {}, {"menus": [], "meals": []}, [], {}
        prior, leftover = list(ctx["prior"]), []
        left_budget, left_slots = req.budget, len(req.slots())
        plan_weeks = {int(w.get("week", 0)): w for w in strategy.get("weeks", [])}
        for wi, w in enumerate(windows, start=1):
            n = len(w.slots())
            w = replace(w, budget=max(1000, int(left_budget * n / max(1, left_slots))))   # 앞 주에 남긴 예산은 다음 주로
            wctx = {"week": wi, "weeks": len(windows), "prior": prior, "soft": ctx["soft"],
                    "fridge": ctx["fridge"] if wi == 1 else [], "leftover": leftover,
                    "overview": strategy.get("overview", ""), "strategy_week": plan_weeks.get(wi)}
            label = f"{wi}/{len(windows)}주차" if len(windows) > 1 else ""
            try:
                got = _make_week(w, plan_system, wctx, label, say, usage, all_errors)
            except AIError as e:          # AI 호출이 끊기면 이 주와 남은 주를 '다시 시도'로 돌려요 (앞의 통과한 주는 살려요)
                all_errors.append(str(e))
                for wj, rest in enumerate(windows[wi - 1:], start=wi):
                    rb = w.budget if wj == wi else max(1000, int(left_budget * len(rest.slots()) / max(1, left_slots)))
                    failed.append(_failed_week(wj, replace(rest, budget=rb), [f"AI 호출 실패: {e}"]))
                break
            attempts += got[0]
            if got[1] is None:            # 끝내 검증을 통과하지 못한 주: 저장하지 않고 이 주 예산은 남겨 둬요
                say(f"{label or '이번'} 식단은 검증을 통과하지 못했어요. 나중에 이 주만 다시 시도할 수 있어요")
                failed.append(_failed_week(wi, w, got[4]))
                left_budget -= w.budget
                left_slots -= n
                leftover = []
                continue
            wslots, wnew, wdata = got[1], got[2], got[3]
            new_ai.update(wnew)
            data_all = _merge(data_all, wdata)
            _register(wnew)
            by_slot.update(wslots)
            for (day, meal), menus in sorted(wslots.items(), key=lambda kv: (kv[0][0], meal_rank(kv[0][1]))):
                h = _head(menus)
                a = _attrs_for(h, data_all)
                prior.append({"date": day, "meal": meal, "head": h, "main": a["main"], "method": a["method"]})
            wplans = _build_plans(wslots, w)
            week_budgets[_week_index(req, w.start)] = w.budget
            left_budget -= sum(p.total_cost for p in wplans)
            left_slots -= n
            leftover = _leftovers(wplans)

    plans = _build_plans(by_slot, req, week_budgets) if by_slot else []
    status = "ok" if not failed else ("partial" if plans else "failed")
    with db.session() as c:
        run_id = repo.add_ai_run(c, "plan", status, key if status == "ok" else "", usage.get("model", ai_client.model_name()),
                                 usage.get("input_tokens", 0), usage.get("output_tokens", 0), usage.get("cost_usd", 0.0),
                                 attempts, " / ".join(all_errors)[:2000], {"plan": data_all, "strategy": strategy})
    notice = ""
    if failed:
        names = ", ".join(f"{f['week']}주차({f['start'][5:]}~{f['end'][5:]})" for f in failed)
        notice = (f"{names} 식단은 검증을 통과하지 못해서 저장하지 않았어요. 그 주만 다시 시도할 수 있어요."
                  if plans else "AI 식단이 검증을 통과하지 못해서 저장하지 않았어요. 다시 시도해 주세요.")
    used = {m.name for p in plans for day in p.all_plans for m in day.menus}
    return AIResult(plans, {"ok": "ai"}.get(status, status), notice, usage, attempts, all_errors, run_id,
                    {n: d for n, d in new_ai.items() if n in used}, failed, strategy)


def _failed_week(week: int, w: AIRequest, errors: list) -> dict:
    return {"week": week, "start": w.start.isoformat(), "end": w.end.isoformat(), "budget": w.budget,
            "meals": len(w.slots()), "errors": [str(e)[:300] for e in errors[:5]], "request": w.to_dict()}


def _make_weeks_parallel(req: AIRequest, windows: list, ctx: dict, strategy: dict, system: str, say,
                         usage: dict, all_errors: list) -> tuple:
    """여러 주를 동시에 AI 에 요청하고, 다 받은 뒤 1주차부터 차례로 앞 주와 겹치는지 다시 검사한다.
    - 각 주 예산은 끼니 수에 비례해 미리 나눠요 (동시에 짜서 앞 주가 남긴 예산을 넘길 수 없어요)
    - 주끼리 메뉴를 맞추는 건 전체 전략의 '주별 대표 메뉴 후보'에 맡기고, 겹치면 파이썬 검사가 잡아 그 끼니만 다시 요청해요
    - 화면 표시(say)는 이 함수를 부른 스레드에서만 해요 (Streamlit 은 다른 스레드에서 화면을 못 바꿔요)
    반환: (by_slot, new_ai, data_all, failed, week_budgets, 요청 횟수)"""
    total_slots = max(1, len(req.slots()))
    plan_weeks = {int(w.get("week", 0)): w for w in strategy.get("weeks", [])}
    jobs = []
    for wi, w in enumerate(windows, start=1):
        w = replace(w, budget=max(1000, int(req.budget * len(w.slots()) / total_slots)))
        wctx = {"week": wi, "weeks": len(windows), "prior": list(ctx["prior"]), "soft": ctx["soft"],
                "fridge": ctx["fridge"] if wi == 1 else [], "leftover": [], "parallel": True,
                "overview": strategy.get("overview", ""), "strategy_week": plan_weeks.get(wi)}
        jobs.append((wi, w, wctx, f"{wi}/{len(windows)}주차"))

    notes = queue.Queue()

    def run(job):
        _wi, w, wctx, label = job
        u, errs = {}, []
        try:
            return _make_week(w, system, wctx, label, notes.put, u, errs), u, errs, None
        except AIError as e:
            return None, u, errs, e

    say(f"AI 가 {len(jobs)}주 식단을 동시에 짜는 중이에요")
    with ThreadPoolExecutor(max_workers=min(MAX_PARALLEL_WEEKS, len(jobs))) as ex:
        futs = {ex.submit(run, j): j[0] for j in jobs}
        pending, n_done = set(futs), 0
        while pending:
            done, pending = wait(pending, timeout=0.5)
            n_done += len(done)
            last = None
            while not notes.empty():
                last = notes.get_nowait()
            if last or done:
                say(f"{last or 'AI 가 식단을 짜는 중이에요'} · {n_done}/{len(jobs)}주 끝")
        results = {futs[f]: f.result() for f in futs}

    by_slot, new_ai, data_all, failed, week_budgets, attempts = {}, {}, {"menus": [], "meals": []}, [], {}, 0
    prior = list(ctx["prior"])
    for wi, w, wctx, label in jobs:
        got, u, errs, err = results[wi]
        _add_usage(usage, u)
        all_errors.extend(errs)
        if err is not None:            # 이 주만 AI 호출이 끊겼어요: 이 주만 '다시 시도'로 돌려요
            all_errors.append(str(err))
            failed.append(_failed_week(wi, w, [f"AI 호출 실패: {err}"]))
            continue
        attempts += got[0]
        if got[1] is not None and wi > 1:
            say(f"파이썬이 {label} 식단이 앞 주와 겹치지 않는지 확인하는 중이에요")
            try:
                again = _make_week(w, system, dict(wctx, prior=list(prior)), label, say, usage, all_errors, resume=got[5])
            except AIError as e:
                all_errors.append(str(e))
                failed.append(_failed_week(wi, w, [f"AI 호출 실패: {e}"]))
                continue
            attempts += again[0] - got[0]
            got = again
        if got[1] is None:             # 끝내 검증을 통과하지 못한 주: 저장하지 않아요
            say(f"{label} 식단은 검증을 통과하지 못했어요. 나중에 이 주만 다시 시도할 수 있어요")
            failed.append(_failed_week(wi, w, got[4]))
            continue
        wslots, wnew, wdata = got[1], got[2], got[3]
        new_ai.update(wnew)
        data_all = _merge(data_all, wdata)
        _register(wnew)
        by_slot.update(wslots)
        for (day, meal), menus in sorted(wslots.items(), key=lambda kv: (kv[0][0], meal_rank(kv[0][1]))):
            h = _head(menus)
            a = _attrs_for(h, data_all)
            prior.append({"date": day, "meal": meal, "head": h, "main": a["main"], "method": a["method"]})
        week_budgets[_week_index(req, w.start)] = w.budget
    return by_slot, new_ai, data_all, failed, week_budgets, attempts


def _log_run(status: str, message: str, usage: dict | None = None) -> None:
    usage = usage or {}
    try:
        with db.session() as c:
            repo.add_ai_run(c, "plan", status, "", usage.get("model", ai_client.model_name()), usage.get("input_tokens", 0),
                            usage.get("output_tokens", 0), usage.get("cost_usd", 0.0), 0, message[:2000])
    except Exception:  # noqa: BLE001  기록을 못 남겨도 안내는 해요
        pass


def strategy_user_prompt(req: AIRequest, windows: list, ctx: dict) -> str:
    """전체 전략 요청 글: 기간·끼니·주별 끼니 수와 예산 배분, 지난 기록, 냉장고, 조건"""
    slots = req.slots()
    season = {12: "겨울", 1: "겨울", 2: "겨울", 3: "봄", 4: "봄", 5: "봄",
              6: "여름", 7: "여름", 8: "여름"}.get(req.start.month, "가을")
    lines = [f"{req.start.isoformat()} ~ {req.end.isoformat()} 식단({len(windows)}주, 모두 {len(slots)}끼)의 "
             "전체 전략과 주별 장보기 계획을 세워 주세요. 날짜별 메뉴는 다음 단계에서 짜요.",
             f"- 시기: {req.start.month}월({season})",
             f"- 인원: {req.people}명",
             f"- 전체 예산: {req.budget:,}원 (장보기 포장 단위 기준, 앱이 계산해요). "
             f"1인 한 끼 재료비 목표 약 {req.budget * 0.7 / max(1, len(slots) * req.people):,.0f}원 이하"]
    total = max(1, len(slots))
    for i, w in enumerate(windows, start=1):
        ws = w.slots()
        when = ", ".join(f"{d.isoformat()[5:]}({WEEKDAY_KO[d.weekday()]}){MEAL_KO[m]}" for d, m in ws)
        lines.append(f"- {i}주차 {w.start.isoformat()}~{w.end.isoformat()}: {len(ws)}끼, 예산 약 "
                     f"{int(req.budget * len(ws) / total):,}원 / {when}")
    prior = ctx.get("prior") or []
    recent = sorted({p["head"] for p in prior})
    if recent:
        lines.append(f"- 최근 15일 안에 먹은 대표 메뉴 (다시 쓰지 마세요): {', '.join(recent)}")
    if ctx.get("soft"):
        lines.append(f"- 지난달에 먹은 메뉴 (가급적 피하기): {', '.join(ctx['soft'][:30])}")
    if ctx.get("fridge"):
        how = "꼭 먼저 쓰기" if req.fridge_first else "참고, 임박 재료는 먼저"
        lines.append(f"- 냉장고 재료 ({how}): " + ", ".join(ctx["fridge"][:25]))
    return "\n".join(lines + conditions(req))


def _make_strategy(req: AIRequest, windows: list, ctx: dict, system: str, usage: dict, all_errors: list) -> tuple:
    """전체 전략을 받는다 (형식이 틀리면 한 번 더). 반환: (정리한 전략, 요청 횟수). AI 호출 오류는 AIError"""
    messages = [{"role": "user", "content": strategy_user_prompt(req, windows, ctx)}]
    strategy = {"overview": "", "weeks": []}
    for attempt in (1, 2):
        data, u, content = ai_client.call_json(system, messages, strategy_schema(req, len(windows)))
        _add_usage(usage, u)
        strategy, warns = check_strategy(data, req, len(windows), ctx)
        all_errors.extend(f"[전략] {w}" for w in warns)
        if strategy["weeks"]:
            return strategy, attempt
        messages = messages + [{"role": "assistant", "content": content},
                               {"role": "user", "content": "weeks 에 주차마다 계획을 하나씩 넣어서 다시 보내 주세요."}]
    all_errors.append("[전략] 주별 계획을 받지 못해서 전략 없이 주별 식단을 짰어요")
    return strategy, 2


def check_strategy(data, req: AIRequest, n_weeks: int, ctx: dict) -> tuple:
    """전략 응답을 파이썬이 정리한다: 제외 재료가 든 장보기 항목, 최근·싫어요·뒤쪽 메뉴와 겹치는 후보는 빼요.
    전략은 '계획'이라 여기서 빼고 넘어가고, 실제 지켜졌는지는 주별 식단 검증이 확인해요. 반환: (전략, 안내 목록)"""
    warns = []
    if not isinstance(data, dict):
        return {"overview": "", "weeks": []}, ["전략 응답이 JSON 객체가 아니에요"]
    blocked = {p["head"] for p in ctx.get("prior") or []} | set(req.banned) | set(req.avoid_heads)
    weeks, seen = {}, set()
    for w in data.get("weeks") or []:
        try:
            wi = int(w.get("week"))
        except (TypeError, ValueError):
            continue
        if not 1 <= wi <= n_weeks or wi in weeks:
            continue
        buy = []
        for b in w.get("buy") or []:
            name = str(b.get("name", "")).strip()
            if not name:
                continue
            if excluded_hits([name], req.exclude, name):
                warns.append(f"{wi}주차 장보기에서 제외 재료가 든 '{name}'을(를) 뺐어요")
                continue
            try:
                keep = max(1, min(60, int(b.get("keep_days") or 3)))
            except (TypeError, ValueError):
                keep = 3
            buy.append({"name": name[:30], "buy_on": str(b.get("buy_on", req.start.isoformat())),
                        "use_in": str(b.get("use_in", ""))[:80], "keep_days": keep})
        ideas = []
        for h in w.get("head_ideas") or []:
            h = clean_name(h)
            if not h or h in ideas:
                continue
            if h in blocked:
                warns.append(f"{wi}주차 메뉴 후보에서 최근·싫어요 메뉴 '{h}'을(를) 뺐어요")
                continue
            if h in seen:          # 2주 안에 같은 대표 메뉴는 안 돼요 (앞 주차 후보와 겹침)
                warns.append(f"{wi}주차 메뉴 후보에서 앞 주차와 겹치는 '{h}'을(를) 뺐어요")
                continue
            ideas.append(h[:30])
        seen.update(ideas)
        weeks[wi] = {"week": wi, "focus": str(w.get("focus", ""))[:300], "buy": buy, "head_ideas": ideas,
                     "carry_over": str(w.get("carry_over", ""))[:200]}
    missing = [i for i in range(1, n_weeks + 1) if i not in weeks]
    if weeks and missing:
        warns.append(f"전략에 {', '.join(map(str, missing))}주차 계획이 없어요 (그 주는 전략 없이 짜요)")
    return {"overview": str(data.get("overview", ""))[:600], "weeks": [weeks[i] for i in sorted(weeks)]}, warns


def _make_week(w: AIRequest, system: str, wctx: dict, label: str, say, usage: dict, all_errors: list,
               resume: dict | None = None) -> tuple:
    """주 하나를 AI 로 짠다 (틀린 끼니만 다시 요청, 최대 MAX_RETRIES 번 더).
    resume: 앞서 통과했던 응답 상태(반환값 6번째). 주어지면 AI 를 다시 부르지 않고 지금 wctx 로 먼저 검사하고,
            틀린 끼니가 있으면 그 대화에 이어서 다시 요청해요 (여러 주를 동시에 짠 뒤 앞 주와 겹치는지 볼 때)
    반환: (요청 횟수, by_slot 또는 None, 새 AI 메뉴, 합친 응답, 마지막 문제 목록, 이어서 쓸 상태).
    AI 호출 오류는 AIError 로 올려요"""
    tag = f"{label} " if label else ""
    if resume is None:
        messages = [{"role": "user", "content": user_prompt(w, wctx)}]
        merged, content, first, last = None, None, 1, MAX_RETRIES + 1
    else:
        messages, merged, content = resume["messages"], resume["merged"], resume["content"]
        first = resume["attempt"]
        last = max(MAX_RETRIES + 1, first + 1)      # 이어서 검사할 때도 한 번은 다시 요청할 수 있게
    errors = []
    for attempt in range(first, last + 1):
        if resume is None or attempt > first:
            say(f"AI 가 {tag}식단을 짜는 중이에요 ({attempt}/{last}번째)")
            data, u, content = ai_client.call_json(system, messages, plan_schema(w))
            _add_usage(usage, u)
            merged = _merge(merged, data)
        say(f"파이썬이 {tag}식단의 재료량·가격·예산을 검증하는 중이에요")
        bad, detail = set(), {}
        # '재료 남기지 않게'는 마지막 시도에서는 다시 묻지 않아요 (남는 재료는 장보기 안내에 그대로 보여요)
        plans, errors, new_ai = validate(merged, w, bad, wctx["prior"], detail,
                                         strict_waste=w.reuse and attempt <= WASTE_STRICT_TRIES)
        if plans is not None:
            return attempt, detail["by_slot"], new_ai, merged, [], {"messages": messages, "merged": merged,
                                                                     "content": content, "attempt": attempt}
        all_errors.extend(f"[{tag}{attempt}차] {e}" for e in errors[:15])
        merged["meals"] = [r for r in merged.get("meals", []) if (r.get("date"), r.get("meal")) not in bad]
        redo = ", ".join(f"{d} {MEAL_KO.get(m, m)}({m})" for d, m in sorted(bad)) or "문제가 된 끼니"
        used = list(dict.fromkeys([p["head"] for p in wctx["prior"]]
                                  + [clean_name(r.get("head") or (r.get("menus") or [""])[0]) for r in merged["meals"]]))
        keep = ", ".join(f"{r['date']} {MEAL_KO.get(r['meal'], r['meal'])}: "
                         f"{' + '.join(([r['head']] + list(r.get('others') or [])) if 'head' in r else r.get('menus', []))}"
                         for r in merged["meals"])
        messages = messages + [
            {"role": "assistant", "content": content},
            {"role": "user", "content": ("검증에서 아래 문제가 나왔어요.\n- " + "\n- ".join(errors[:15])
                                         + f"\n\n다음 끼니만 다시 짜서 보내 주세요: {redo}\n"
                                         "meals 에는 이 끼니들만 넣고, menus 에는 새로 쓰거나 고친 메뉴만 정의해요."
                                         + (f"\n(그대로 두는 끼니 — 대표 메뉴·주재료가 겹치지 않게: {keep})" if keep else "")
                                         + (f"\n이미 쓴 대표 메뉴 (다시 쓰지 마세요. 다시 짜는 끼니끼리도 서로 달라야 해요): {', '.join(used)}"
                                            if used else ""))},
        ]
    return last, None, {}, merged, errors, None


def _week_requests(req: AIRequest) -> list:
    """기간을 시작일부터 7일씩 나눈 요청 목록 (예산은 나중에 정해요)"""
    out, ws = [], req.start
    while ws <= req.end:
        out.append(replace(req, start=ws, end=min(req.end, ws + timedelta(days=6))))
        ws += timedelta(days=7)
    return out


def _context(req: AIRequest) -> dict:
    """DB 에서 앞 기록(최근 15일 대표 메뉴, 지난달 메뉴), 뒤쪽에 이미 정해진 대표 메뉴, 냉장고 재고를 읽어요. 못 읽으면 빈 값"""
    import store
    import svc_fridge
    prior, soft, fridge, after = [], [], [], []
    lo = req.start - timedelta(days=SOFT_DAYS)
    try:
        entries = store.entries_by_date(lo.isoformat(), (req.start - timedelta(days=1)).isoformat())
        later = store.entries_by_date((req.end + timedelta(days=1)).isoformat(),
                                      (req.end + timedelta(days=RECENT_DAYS)).isoformat())
    except Exception:          # 기록을 못 읽어도 식단은 만들어요 (중복 검사만 약해져요)
        entries, later = {}, {}
    for day in sorted(entries):
        for e in entries[day]:
            head = _entry_head(e)
            if not head:
                continue
            if (req.start - date.fromisoformat(day)).days < RECENT_DAYS:
                a = _attrs_for(head)
                prior.append({"date": day, "meal": e.get("meal", DINNER), "head": head, "main": a["main"],
                              "method": a["method"]})
            elif head not in soft:
                soft.append(head)
    for day in sorted(later):
        for e in later[day]:
            head = _entry_head(e)
            if head and head not in after:
                after.append(head)
    try:
        for r in svc_fridge.list_items("active"):
            if float(r.get("qty") or 0) <= 0:
                continue
            dl = r.get("days_left")
            when = f", D-{dl}" if dl is not None and 0 <= dl <= 3 else (", 기한 지남" if dl is not None and dl < 0 else "")
            if dl is not None and dl < 0:
                continue                       # 기한 지난 재료는 쓰라고 하지 않아요
            fridge.append(f"{r['item_name']} {float(r['qty']):g}{r.get('unit', '')}{when}")
    except Exception:
        pass
    return {"prior": prior, "soft": soft, "fridge": fridge, "after": after}


def _entry_head(e: dict):
    names = [(m.get("name"), m.get("role")) for m in e.get("menus") or [] if m.get("role") != "rice"]
    return next((n for n, r in names if r in ("one", "main")), None) or next((n for n, _r in names), None)


def _merge(prev: dict | None, data: dict) -> dict:
    """이전까지 통과한 끼니 + 새 응답을 합친다. 메뉴 정의는 새 것이 이겨요"""
    if not isinstance(data, dict):
        data = {}
    if prev is None:
        return {"menus": list(data.get("menus") or []), "meals": list(data.get("meals") or [])}
    names = {str(m.get("name", "")).strip() for m in data.get("menus") or []}
    menus = [m for m in prev["menus"] if str(m.get("name", "")).strip() not in names] + list(data.get("menus") or [])
    slots = {(r.get("date"), r.get("meal")) for r in data.get("meals") or []}
    meals = [r for r in prev["meals"] if (r.get("date"), r.get("meal")) not in slots] + list(data.get("meals") or [])
    return {"menus": menus, "meals": meals}


def retry_week(failed: dict, progress=None) -> AIResult:
    """make_plan 이 돌려준 failed_weeks 항목 하나(그 주만)를 다시 만든다. 예산은 그 주에 남겨 둔 몫 그대로예요.
    뒤쪽에 이미 저장된 주의 메뉴와 겹치지 않게 해요(_context). 반환은 make_plan 과 같아요"""
    req = AIRequest.from_dict(failed["request"])
    return make_plan(req, use_cache=False, progress=progress)


def _register(new_ai: dict) -> None:
    for d in new_ai.values():
        menu_data.register_ai_menu(d)


# ================================================================ 저장
def plan_dicts(result: AIResult) -> list:
    """AIResult -> 저장용 식단 딕셔너리 목록 (AI 메뉴에는 "ai": True 표시)"""
    import store
    out = []
    ai_names = set(result.ai_menus)
    for p in result.plans:
        d = store.plan_to_dict(p)
        d["source"] = result.source
        for w in d["weeks"]:
            for day in w["days"]:
                for m in day["menus"]:
                    if m["name"] in ai_names:
                        m["ai"] = True
        out.append(d)
    return out


def save(result: AIResult) -> list:
    """식단을 기록·달력에 저장하고, 새 AI 메뉴를 ai_menu 표에 남긴다. 반환: 저장한 식단 딕셔너리 목록(plan_id 포함)"""
    import store
    dicts = plan_dicts(result)
    model = result.usage.get("model", ai_client.model_name())
    with db.session() as c:
        for d in result.ai_menus.values():
            repo.upsert_ai_menu(c, d["name"], d["role"], d["tag"], d["recipe"], dict(d["info"], spicy=d["spicy"]), model)
    for d in dicts:
        d["plan_id"], _saved, _replaced = store.save_plan(d)
    if result.run_id and dicts:
        with db.session() as c:
            repo.set_ai_run_plan(c, result.run_id, dicts[0]["plan_id"])
    return dicts


def load_saved_menus() -> int:
    """앱을 켤 때 ai_menu 표의 메뉴를 다시 등록한다 (상세 화면·재료 계산용). 반환: 등록한 수"""
    with db.session() as c:
        rows = repo.list_ai_menus(c)
    n = 0
    for r in rows:
        info = dict(r["info"])
        try:
            menu_data.register_ai_menu({"name": r["name"], "role": r["role"], "tag": r["tag"], "recipe": r["recipe"],
                                        "info": info, "spicy": info.get("spicy", False)})
            n += 1
        except (KeyError, TypeError, ValueError):
            continue     # 가격표가 바뀌어 재료가 사라진 메뉴 등은 건너뛰어요
    return n


# ================================================================ 메뉴 하나만 다시 추천
def swap_menu(entry_id: int, old_name: str, req: AIRequest | None = None) -> dict:
    """식단 한 끼에서 메뉴 하나만 AI 추천 메뉴로 바꾼다. 나머지 날짜·메뉴는 그대로예요. 반환: 바뀐 entry
    실패하면 ValueError(안내 문구)"""
    ok, why = ai_client.available()
    if not ok:
        raise ValueError(why)
    with db.session() as c:
        entry = repo.get_entry(c, entry_id)
        log = repo.get_meal_log(c, entry_id) if entry else None
    if entry is None:
        raise ValueError("식단을 찾을 수 없어요.")
    if log and (log["stock_deducted"] or log["kind"] != "home"):
        raise ValueError("이미 조리했거나 외식·배달로 기록한 끼니는 바꿀 수 없어요.")
    names = [m["name"] for m in entry.get("menus", [])]
    if old_name not in names:
        raise ValueError("바꿀 메뉴가 이 끼니에 없어요.")
    old = _lookup(old_name, menu_data.AI_MENUS) or _old_menu(old_name)
    role = old.role if old else next(m.get("role") for m in entry["menus"] if m["name"] == old_name)
    d = date.fromisoformat(entry["date"])
    req = req or AIRequest(start=d, end=d, people=int(entry["people"]), budget=10 ** 9, meals=(entry["meal"],))
    others = [n for n in names if n != old_name]
    prompt = (f"{d.isoformat()} {MEAL_KO.get(entry['meal'], '')} 식단({', '.join(names)})에서 '{old_name}'만 다른 메뉴로 바꾸고 싶어요.\n"
              f"- 새 메뉴의 role 은 반드시 '{role}'({ROLE_KO.get(role, role)})이에요.\n"
              f"- 함께 먹는 메뉴: {', '.join(others) or '없음'} (이것들과 겹치지 않게)\n"
              f"- '{old_name}'와(과) 다른 메뉴로, 재료비는 '{old_name}'과 비슷하거나 더 싸게 해 주세요.\n"
              f"- 메뉴 이름·재료·조리 순서를 전부 채워 주세요.")
    extra = conditions(req)
    if extra:
        prompt += "\n[지켜야 할 조건]\n" + "\n".join(extra)
    messages = [{"role": "user", "content": prompt}]
    usage, errors, menu = {}, [], None
    for attempt in range(1, MAX_RETRIES + 2):
        try:
            data, u, content = ai_client.call_json(system_prompt(), messages, swap_schema(), max_tokens=8000)
        except AIError as e:
            errors.append(str(e))
            break
        _add_usage(usage, u)
        md, errs = _menu_from_ai(data.get("menu", {}) if isinstance(data, dict) else {})
        if md is not None and not errs:
            if md["role"] != role:
                errs.append(f"role 이 '{role}'이어야 해요")
            if md["name"] == old_name or md["name"] in others:
                errs.append("기존 메뉴와 다른 메뉴로 바꿔 주세요")
            errs += _menu_ok_for_request(md["name"], md["role"], md["recipe"], md["info"]["minutes"],
                                         md["info"]["difficulty"], md["spicy"], req, md["info"]["method"])
        if md is not None and not errs:
            menu = md
            break
        errors.extend(errs)
        messages = messages + [{"role": "assistant", "content": content},
                               {"role": "user", "content": "아래 문제를 고쳐서 다시 보내 주세요.\n- " + "\n- ".join(errs[:10])}]
    with db.session() as c:
        repo.add_ai_run(c, "swap", "ok" if menu else "error", "", usage.get("model", ai_client.model_name()),
                        usage.get("input_tokens", 0), usage.get("output_tokens", 0), usage.get("cost_usd", 0.0),
                        attempt, " / ".join(errors)[:2000], {"menu": menu} if menu else None, entry.get("plan_id"))
    if menu is None:
        raise ValueError("AI 가 조건에 맞는 메뉴를 찾지 못했어요. " + (errors[-1] if errors else ""))

    new = menu_data.register_ai_menu(menu)
    ai_flags = {m["name"]: bool(m.get("ai")) for m in entry.get("menus", [])}
    with db.session() as c:
        repo.upsert_ai_menu(c, menu["name"], menu["role"], menu["tag"], menu["recipe"],
                            dict(menu["info"], spicy=menu["spicy"]), usage.get("model", ""))
    with db.session() as c:
        objs = []
        for n in names:
            m = new if n == old_name else ((_lookup(n, menu_data.AI_MENUS) if ai_flags.get(n) else None)
                                           or _old_menu(n) or _lookup(n, menu_data.AI_MENUS))
            if m is None:
                raise ValueError(f"'{n}' 메뉴의 재료 정보를 찾을 수 없어 바꿀 수 없어요.")
            objs.append(m)
        if any(i["name"] == "쌀" for i in entry.get("ingredients", [])) and not any(m.role == "one" for m in objs):
            objs = [RICE] + objs
        items, cost = day_ingredients(objs, int(entry["people"]))
        entry["menus"] = []
        for m in objs:
            if m.role == "rice":
                continue
            item = {"name": m.name, "role": m.role}
            if m is new or ai_flags.get(m.name):          # AI 메뉴 표시 (배지)
                item["ai"] = True
            entry["menus"].append(item)
        entry["ingredients"], entry["cost"] = items, cost
        repo.update_entry_payload(c, entry_id, entry)
    return entry


def spent_summary() -> dict:
    """마이페이지 표시용: AI 호출 횟수·토큰·비용 합계"""
    with db.session() as c:
        rows = repo.list_ai_runs(c)
    return {"runs": len(rows), "ok": sum(1 for r in rows if r["status"] == "ok"),
            "input_tokens": sum(int(r["input_tokens"] or 0) for r in rows),
            "output_tokens": sum(int(r["output_tokens"] or 0) for r in rows),
            "cost_usd": round(sum(float(r["cost_usd"] or 0) for r in rows), 4)}
