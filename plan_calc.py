"""모먹지? 식단 결과 구조와 장보기 계산 (AI 식단에서도 그대로 쓰는 파이썬 계산 부분)

PlanResult / WeekPlan / DayPlan / ShoppingItem, 재료 합산(day_ingredients), 포장 단위 장보기(build_shopping).
v1(AI 전용) 전환 때 engine.py 에서 떼어 냈어요. (예전 원본이 있던 legacy 폴더는 2026-12-10 정리 때 지웠어요.)
"""

import math
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Optional

from ingredients import BREAKFAST, CATEGORY_ORDER, DINNER, INGREDIENTS, LUNCH, MEAL_KO, meals_label

MEAL_LABEL = dict(MEAL_KO)
MEAL_SHORT = {BREAKFAST: "아", LUNCH: "점", DINNER: "저"}
WEEKDAY_KO = "월화수목금토일"


def fmt_date(d: date) -> str:
    """date(2026, 11, 19) -> '11/19 목'"""
    return f"{d.month}/{d.day} {WEEKDAY_KO[d.weekday()]}"


def _range_label(start: date, end: date) -> str:
    if start == end:
        return f"{start.month}/{start.day}"
    return f"{start.month}/{start.day}~{end.month}/{end.day}"


# ---------------------------------------------------------------- 결과 구조
@dataclass
class ShoppingItem:
    name: str
    category: str
    qty_text: str   # 예: "500g", "10개"
    price: int      # 포장 단위로 올림한 예상가
    used_for: str   # 어디에 쓰는지
    need: float = 0.0   # 실제로 필요한 양 (포장 올림 전, 상품 비교에 사용)
    unit: str = ""      # need 의 단위 (g, 개, 모 ...)


@dataclass
class DayPlan:
    date: date
    menus: list
    meal: str = ""      # 점심·저녁을 한 식단에 담을 때 이 끼니가 무엇인지 (비우면 식단의 meal)

    @property
    def label(self) -> str:
        return fmt_date(self.date)

    @property
    def main_text(self) -> str:
        for role in ("one", "main", "soup", "side"):
            for m in self.menus:
                if m.role == role:
                    return m.name
        return ""

    @property
    def side_text(self) -> str:
        main = self.main_text
        names = [m.name for m in self.menus if m.role != "rice" and m.name != main]
        return " · ".join(names)


@dataclass
class WeekPlan:
    index: int
    start: date
    end: date
    budget: int
    plans: list
    shopping: list

    @property
    def range_label(self) -> str:
        return _range_label(self.start, self.end)

    @property
    def total_cost(self) -> int:
        return sum(i.price for i in self.shopping)


@dataclass
class PlanResult:
    meal: str
    people: int
    start: date
    end: date
    budget: int
    weeks: list = field(default_factory=list)

    @property
    def meal_label(self) -> str:
        if self.meal in MEAL_LABEL:
            return MEAL_LABEL[self.meal]
        # "both": 여러 끼니를 한 식단에 담은 경우 -> 실제로 들어 있는 끼니로 (예: 아침·저녁)
        return meals_label(getattr(d, "meal", "") for w in self.weeks for d in w.plans) or "점심·저녁"

    @property
    def days(self) -> int:
        return (self.end - self.start).days + 1

    @property
    def all_plans(self) -> list:
        return [p for w in self.weeks for p in w.plans]

    @property
    def total_cost(self) -> int:
        return sum(w.total_cost for w in self.weeks)

    @property
    def remaining(self) -> int:
        return self.budget - self.total_cost

    @property
    def title(self) -> str:
        s, e = self.start, self.end
        if s == e:
            return f"{s.month}월 {s.day}일 식단표"
        return f"{s.month}월 {s.day}일~{e.month}월 {e.day}일 식단표"


# ---------------------------------------------------------------- 장보기 목록
def _qty_text(unit: str, qty: float) -> str:
    if unit == "g" and qty >= 1000:
        return f"{qty / 1000:g}kg"
    return f"{qty:g}{unit}"


def _used_text(ing: str, names: list) -> str:
    if ing == "쌀":
        return "밥 · 덮밥류"
    if len(names) <= 3:
        return " · ".join(names)
    return " · ".join(names[:2]) + f" 외 {len(names) - 2}건"


def day_ingredients(menus: list, people: int) -> tuple:
    """하루 식단의 재료 목록과 재료비. 포장 올림 없이 '그날 쓰는 양'만 계산한다.
    반환: ([{name, need, unit, qty, category}], 재료비(원))"""
    need = {}
    for m in menus:
        for ing, qty in m.recipe.items():
            need[ing] = need.get(ing, 0) + qty * people
    items = []
    for ing, qty in need.items():
        unit, _pack_qty, _pack_price, cat = INGREDIENTS[ing]
        items.append({"name": ing, "need": round(qty, 3), "unit": unit,
                      "qty": f"{round(qty, 2):g}{unit}", "category": cat})
    items.sort(key=lambda i: (CATEGORY_ORDER.index(i["category"]), i["name"]))
    cost = int(round(sum(m.cost for m in menus) * people))
    return items, cost


def build_shopping(day_plans: list, people: int) -> list:
    """식단에서 재료를 모아 인원수만큼 곱하고, 포장 단위로 올려서 장보기 목록을 만든다."""
    need, used = {}, {}
    for p in day_plans:
        for m in p.menus:
            for ing, qty in m.recipe.items():
                need[ing] = need.get(ing, 0) + qty * people
                names = used.setdefault(ing, [])
                if m.name not in names:
                    names.append(m.name)

    items = []
    for ing, qty in need.items():
        unit, pack_qty, pack_price, cat = INGREDIENTS[ing]
        packs = math.ceil(round(qty / pack_qty, 6))
        items.append(
            ShoppingItem(
                name=ing,
                category=cat,
                qty_text=_qty_text(unit, packs * pack_qty),
                price=packs * pack_price,
                used_for=_used_text(ing, used[ing]),
                need=round(qty, 3),
                unit=unit,
            )
        )
    items.sort(key=lambda i: (CATEGORY_ORDER.index(i.category), i.name))
    return items


# ---------------------------------------------------------------- 후보 구성
