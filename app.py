"""모먹지? (AI Meal Planner) - Streamlit 앱 v0.6 (기능 확장: 냉장고·장보기·식사 기록·소비 분석·취향)

실행:  streamlit run app.py

화면 구성
- 시작 화면 -> 홈(추천 식단, 유통기한 임박) / 식단 생성 / 이번 주 식단 / 메뉴 상세(요리 순서, 식사 기록) / 장보기 / 마이페이지
- 마이페이지 안에: 식단 달력, 식단 기록, 냉장고, 냉장고 털기, 소비 분석, 남은 음식, 취향, 제외 재료, 백업·복원, 테마(라이트/다크/시스템 설정 모드, 테마 색), 앱 정보
- 새 화면 코드는 ui_fridge / ui_shop / ui_meal / ui_stats / ui_misc.py 에 나눠 두었고, 데이터는 svc_*.py -> repo.py -> db.py 로만 다뤄요.
- 식단을 만들면 날짜별로 달력에 자동 입력되고, 달력에서 날짜를 누르면 아래에서 창이 올라와요.
- 아이콘은 이모지가 아니라 icons.py 의 라인 SVG, 메뉴 그림은 art.py 가 만든 접시 그림입니다.
"""

import calendar as pycal
import hashlib
import os
import types
from datetime import date, timedelta
from html import escape

import streamlit as st

import ai_client
import ai_plan
import art
import icons
import menu_data
import kids
import prefs
import prices
import products
import recipe_store
import recipes
import shop_guide
import store
import styles
import svc_fridge as fridge
import svc_meal
import ui_common
import ui_fridge
import ui_meal
import ui_misc
import ui_shop
import ui_stats
import db
from db import DatabaseError
from menu_data import INGREDIENTS
from ingredients import MEALS, MEAL_KO as _MEAL_KO, meal_rank
from plan_calc import fmt_date

st.set_page_config(page_title="모먹지?", layout="centered", initial_sidebar_state="collapsed")

# 아래쪽 메뉴(세그먼트 컨트롤) 항목 <-> 페이지
# 하단 메뉴 5칸. 마이페이지는 하단에서 빼고 홈 오른쪽 위 설정(톱니) 아이콘으로 들어가요
# (2026-12-10) '식단' 칸은 빼고, 식단 만들기는 홈의 '+' 버튼으로 들어가요 (식단 생성·주간 식단 화면은 아무 칸도 켜지 않아요)
NAV_OPTIONS = ["홈", "냉장고", "장보기", "가계부"]
NAV_TO_PAGE = {"홈": "home", "냉장고": "pantry", "장보기": "shoplist", "가계부": "stats"}
PAGE_TO_NAV = {"home": "홈", "shopping": "장보기", "compare": "장보기",
               "shoplist": "장보기", "pantry": "냉장고", "cook": "냉장고", "leftover": "냉장고", "stats": "가계부"}
# (마이페이지와 그 안의 화면 - 식단 달력·기록·취향·제외 재료·백업·테마·앱 정보 - 은 하단 메뉴에서 아무 칸도 켜지 않아요)
MODE_LABEL = {"light": "라이트 모드", "dark": "다크 모드", "system": "시스템 설정 모드"}
NO_NAV_PAGES = {"splash", "detail"}   # 아래쪽 메뉴를 숨기는 화면
ROLE_LABEL = {"one": "메인", "main": "메인", "soup": "국·찌개", "side": "반찬"}
WD = "월화수목금토일"
MEAL_KO = dict(_MEAL_KO)          # 아침·점심·저녁
GEN_STEPS = ["기간", "인원", "예산·끼니"]   # 식단 생성 단계 (1/3 -> 2/3 -> 3/3)
PEOPLE_MIN, PEOPLE_MAX = 1, 12              # 인원 스테퍼 범위 (식단 엔진이 1~12명까지 계산해요)
API_KEYS = ["COUPANG_ACCESS_KEY", "COUPANG_SECRET_KEY", "NAVER_CLIENT_ID", "NAVER_CLIENT_SECRET"]

try:
    store.init_db()
except DatabaseError as e:      # 데이터베이스를 못 열면 화면 전체가 깨지지 않게 쉬운 안내만 보여줘요
    st.error(str(e))
    st.caption("mogmukji.ini 의 [database] 설정과 Access 드라이버를 확인한 뒤 새로고침 해 주세요. (README 의 '문제가 생겼어요' 참고)")
    st.stop()
db.begin_run()      # 이번 화면을 그리는 동안 DB 연결 하나를 같이 써요 (맨 아래 end_run 에서 닫아요)


# ------------------------------------------------------------------ 작은 도우미
def dkey(iso: str) -> str:
    return iso.replace("-", "")


def won(n) -> str:
    return f"{int(n):,}원"


def like_hash(state_key: str) -> str:
    return hashlib.md5(state_key.encode("utf-8")).hexdigest()[:10]


def date_label(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d.month}월 {d.day}일 {WD[d.weekday()]}요일"


def range_label(start: date, end: date) -> str:
    """date(2026,12,1), date(2026,12,7) -> '12.1 (화) - 12.7 (월)'"""
    return f"{start.month}.{start.day} ({WD[start.weekday()]}) - {end.month}.{end.day} ({WD[end.weekday()]})"


def ico(name: str, size: int = 20) -> str:
    """글 사이에 넣는 작은 라인 아이콘(HTML)"""
    return f'<span class="mm-ico">{icons.svg_markup(name, size)}</span>'


def entry_parts(entry: dict) -> tuple:
    """식단 한 끼 -> (대표 메뉴, 곁들임 메뉴 또는 None). 예: ('제육볶음', '오이무침')"""
    menus = entry["menus"]
    main = next((m["name"] for role in ("one", "main", "soup", "side") for m in menus if m["role"] == role), "")
    side = next((m["name"] for m in menus if m["role"] == "side" and m["name"] != main), None)
    if side is None:
        side = next((m["name"] for m in menus if m["name"] != main), None)
    return main, side


def entry_title(entry: dict) -> str:
    main, side = entry_parts(entry)
    return f"{main} + {side}" if side else main


def notice(text: str, warn: bool = False) -> None:
    cls = "mm-notice warn" if warn else "mm-notice"
    st.markdown(f'<div class="{cls}">{escape(text)}</div>', unsafe_allow_html=True)


# ------------------------------------------------------------------ 상태 관리
def init_state() -> None:
    today = date.today()
    defaults = {
        "page": "splash", "back_to": "home",
        # 식단 생성 화면에서 고른 값 (화면을 옮겨 다녀도 남도록 v_ 로 따로 보관)
        "people": 2, "v_start": today, "v_end": today + timedelta(days=6), "v_meal": "저녁", "v_budget": 60000,
        "v_diet": False, "v_useex": bool(store.get_setting("excluded", [])), "v_usepantry": False, "gen_step": 1,
        "v_mild": False, "v_daycare": "", "v_reuse": False,     # 아이와 함께 / 어린이집 식단표 / 재료 남기지 않기
        "v_must": "",                                           # 기간 안에 꼭 나올 메뉴 (쉼표로 여러 개)
        # AI 식단 추천 (스위치를 끄면 기존과 똑같이 동작해요)
        "v_ai": False, "v_aiboth": False, "v_aibreakfast": None, "v_ailunch": None, "v_aidinner": None, "v_aiskip": [],
        "v_aimin": "상관없음", "v_aidiff": "상관없음",
        "v_aiextra": [],                                         # 이 날만 더 먹는 끼니 ["2026-12-14|lunch", ...]
        "ai_job": None, "ai_report": None, "ai_retry": None,
        # 앱을 껐다 켜도 남는 설정
        # 화면 모드: light / dark / system (예전 버전의 '다크 모드 켜짐' 설정도 이어받아요)
        "theme_mode": store.get_setting("theme_mode", "dark" if store.get_setting("dark", False) else "light"),
        "theme": store.get_setting("theme", "memo"),
        "excluded": list(store.get_setting("excluded", [])),
        # 화면 상태
        "pop_key": None, "flash": [], "last_plan": None, "notice": "", "toast": "",
        "week_start": today.isoformat(), "carousel": 0, "detail_date": None, "detail_meal": None,
        "cal_month": f"{today.year:04d}-{today.month:02d}", "sheet_date": None,
        "compare_date": None, "compare_week": 0, "shop_week": 0, "shop_state": {},
    }
    for k, v in defaults.items():
        st.session_state.setdefault(k, v)


init_state()
ss = st.session_state
today = date.today()
RUN_KEYS = {}   # 이번 실행에서 그린 하트 버튼 {state_key: 메뉴 이름} - 좋아요 표시 CSS 를 만들 때 써요
if ss.theme not in styles.THEMES:
    ss.theme = "herb"
if ss.theme_mode not in MODE_LABEL:
    ss.theme_mode = "light"

# ---- 새로고침해도 보던 화면 그대로 (2026-12-10) ----
# Streamlit 은 새로고침하면 처음 접속처럼 session_state 가 비어서 시작 화면으로 돌아가요.
# 그래서 지금 화면 이름을 주소 뒤(?page=stats)에 적어 두고, 새로 접속했을 때 그 주소를 읽어 같은 화면을 열어요.
# (식단 상세는 날짜·끼니도 함께: ?page=detail&date=2026-12-10&meal=lunch. 입력 중이던 글자·펼친 칸은 되살리지 않아요)
URL_PAGES = {"home", "generate", "week", "detail", "shopping", "compare", "mypage", "info", "calendar", "history",
             "pantry", "cook", "stats", "shoplist", "leftover", "prefs", "backup", "theme", "exclude"}


def restore_from_url() -> None:
    """이 접속에서 처음 한 번만: 주소의 page(와 상세의 date·meal)로 화면을 정해요. 이상한 값이면 무시해요"""
    if ss.get("url_restored"):
        return
    ss.url_restored = True
    qp = st.query_params
    page = qp.get("page", "")
    if page not in URL_PAGES:
        return
    if page == "detail":
        d, m = qp.get("date", ""), qp.get("meal", "")
        try:
            date.fromisoformat(d)
        except ValueError:
            page = "home"
        else:
            if m not in MEAL_KO:
                page = "home"
            else:
                ss.detail_date, ss.detail_meal, ss.back_to = d, m, "home"
    ss.page = page


def save_to_url() -> None:
    """지금 화면을 주소에 적어 둬요 (바뀐 때만). 시작 화면이면 주소를 비워요"""
    want = {}
    if ss.page in URL_PAGES:
        want["page"] = ss.page
        if ss.page == "detail" and ss.detail_date and ss.detail_meal:
            want.update(date=ss.detail_date, meal=ss.detail_meal)
    if {k: st.query_params.get(k) for k in st.query_params} != want:
        st.query_params.from_dict(want)


restore_from_url()


def val(name: str):
    """위젯의 현재 값 (위젯이 없으면 보관해 둔 값)"""
    return ss.get("w_" + name, ss.get("v_" + name))


def keep(name: str):
    """위젯 값이 바뀌면 v_ 에 보관해 두는 콜백을 만든다 (다른 화면에 갔다 와도 값이 남도록)"""
    def _cb():
        v = ss.get("w_" + name)
        if v is not None:
            ss["v_" + name] = v
    return _cb


def range_changed() -> None:
    r = ss.get("w_range")
    if isinstance(r, (tuple, list)) and len(r) == 2:   # 시작일만 고른 상태(1개)는 무시
        ss.v_start, ss.v_end = r


def preset(name: str) -> None:
    """위젯을 처음 그릴 때만 보관해 둔 값을 채운다. (사용자가 고르는 도중에는 건드리지 않음)"""
    if "w_" + name not in ss:
        ss["w_" + name] = ss["v_" + name]


# ---- 이동 ----
def go(page: str) -> None:
    ss.page = page
    ss.sheet_date = None
    if page == "shopping":
        ss.pop("shop_sync_flag", None)       # 장보기 화면을 열 때마다 냉장고 기준으로 목록을 다시 맞춰요
    if page != "compare":
        ss.compare_date = None


def nav_changed() -> None:
    """아래쪽 세그먼트 컨트롤을 눌렀을 때: 고른 항목의 페이지로 이동 (선택이 풀려도 무시)"""
    label = ss.get("bottomnav")
    if label in NAV_TO_PAGE:
        go(NAV_TO_PAGE[label])


def open_detail(iso: str, meal: str) -> None:
    if ss.page != "detail":
        ss.back_to = ss.page
    ss.detail_date, ss.detail_meal = iso, meal
    ss.sheet_date = None
    ss.page = "detail"


def close_detail() -> None:
    ss.page = ss.back_to if ss.back_to not in ("detail", "splash") else "home"


def next_entry(iso: str, meal: str) -> None:
    """상세 화면의 '다른 메뉴 보기': 달력에 있는 다음 끼니로 (끝이면 처음으로)"""
    d = date.fromisoformat(iso)
    found = store.entries_by_date((d - timedelta(days=60)).isoformat(), (d + timedelta(days=60)).isoformat())
    flat = [(day, e["meal"]) for day in sorted(found) for e in found[day]]
    flat.sort(key=lambda x: (x[0], meal_rank(x[1])))
    if (iso, meal) in flat and len(flat) > 1:
        nxt = flat[(flat.index((iso, meal)) + 1) % len(flat)]
        ss.detail_date, ss.detail_meal = nxt


def set_detail_meal() -> None:
    ss.detail_meal = {v: k for k, v in MEAL_KO.items()}.get(ss.get("w_dmeal"), ss.detail_meal)


def set_carousel(i: int) -> None:
    ss.carousel = i


def shift_week(delta: int) -> None:
    ss.week_start = (date.fromisoformat(ss.week_start) + timedelta(days=7 * delta)).isoformat()


def current_plan():
    return ss.last_plan or store.latest_plan()


def go_shopping() -> None:
    """이번 주 식단 화면의 '장보기 보기': 보고 있는 주가 속한 주 차의 장보기 목록으로"""
    plan = current_plan()
    ss.shop_week = 0
    if plan:
        ws = date.fromisoformat(ss.week_start)
        for i, w in enumerate(plan["weeks"]):
            days = [date.fromisoformat(d["date"]) for d in w["days"]]
            if days and days[0] <= ws + timedelta(days=6) and days[-1] >= ws:
                ss.shop_week = i
                break
    go("shopping")


def set_shop_week(i: int) -> None:
    ss.shop_week = i


def go_compare_week(idx: int) -> None:
    go("compare")
    ss.compare_week = idx


def compare_for_date(iso: str) -> None:
    go("compare")
    ss.compare_date = iso


def set_compare_week(idx: int) -> None:
    ss.compare_week = idx
    ss.compare_date = None


def shift_month(delta: int) -> None:
    y, m = (int(x) for x in ss.cal_month.split("-"))
    m += delta
    if m == 0:
        y, m = y - 1, 12
    elif m == 13:
        y, m = y + 1, 1
    ss.cal_month = f"{y:04d}-{m:02d}"
    ss.sheet_date = None


def open_sheet(iso: str) -> None:
    ss.sheet_date = iso


def close_sheet() -> None:
    ss.sheet_date = None


# ---- 좋아요, 설정 ----
def toggle_like(state_key: str, menu: str) -> None:
    """좋아요는 메뉴 이름 기준으로 DB(menu_pref)에 저장돼서, 앱을 다시 켜도 남고 추천에 반영돼요"""
    ok, v = ui_common.run(prefs.toggle_like, menu)
    ss.pop_key = state_key if ok and v == 1 else None


def set_theme(tid: str) -> None:
    ss.theme = tid
    store.set_setting("theme", tid)


def set_mode(mode: str) -> None:
    """화면 모드 저장: light / dark / system"""
    ss.theme_mode = mode
    store.set_setting("theme_mode", mode)


def dark_changed() -> None:
    """홈 오른쪽 위 토글: 켜면 다크 모드, 끄면 라이트 모드로 고정"""
    set_mode("dark" if ss.get("w_dark") else "light")


def set_toast(text: str) -> None:
    ss.toast = text


def excluded_changed(widget_key: str):
    def _cb():
        ss.excluded = list(ss.get(widget_key, []))
        store.set_setting("excluded", ss.excluded)
    return _cb


# ---- 식단 생성: 단계별 입력 (1 기간 -> 2 인원 -> 3 예산·끼니) ----
# 단계를 옮겨도 고른 값은 session_state 에 남아요: 기간 v_start/v_end, 인원 people, 끼니 v_meal, 예산 v_budget ...
def change_people(delta: int) -> None:
    """인원 스테퍼의 - / + 버튼 (1명 ~ 12명)"""
    ss.people = max(PEOPLE_MIN, min(PEOPLE_MAX, int(ss.people) + delta))


def set_meal(label: str) -> None:
    """(예전 단일 선택 끼니 버튼) 누른 끼니만 매일 먹는 것으로 맞춰요"""
    ss.v_meal = label
    code = {v: k for k, v in MEAL_KO.items()}.get(label, "dinner")
    for m in MEALS:
        days = list(range(7)) if m == code else []
        ss["v_ai" + m] = ss["w_ai" + m] = days


def meal_days() -> dict:
    """요일별로 집에서 먹는 끼니 {끼니: 요일 집합(0=월)}. 아직 안 골랐으면 고른 끼니(v_meal)를 매일"""
    picked = {m: val("ai" + m) for m in MEALS}
    if all(v is None for v in picked.values()):
        code = {v: k for k, v in MEAL_KO.items()}.get(ss.v_meal, "dinner")
        return {m: frozenset(range(7)) if m == code else frozenset() for m in MEALS}
    return {m: frozenset(v or ()) for m, v in picked.items()}


def toggle_meal(code: str) -> None:
    """끼니 버튼(아침/점심/저녁): 누를 때마다 '매일 먹음' <-> '안 먹음'이 바뀌어요 (여러 개 고를 수 있어요)"""
    days = meal_days()
    for m in MEALS:
        ss["v_ai" + m] = ss["w_ai" + m] = sorted(days[m])
    on = not days[code]
    ss["v_ai" + code] = ss["w_ai" + code] = list(range(7)) if on else []
    if on:
        ss.v_meal = MEAL_KO[code]


def extra_slots() -> tuple:
    """'이 날만 끼니 더하기'에서 고른 값 -> ((날짜 iso, 끼니), ...)"""
    out = []
    for x in val("aiextra") or []:
        iso, _, m = str(x).partition("|")
        if m in MEAL_KO:
            out.append((iso, m))
    return tuple(sorted(out))


def planned_meal_count(start: date, end: date) -> dict:
    """고른 기간·끼니로 짤 끼니 수 {끼니: 개수} (건너뛸 날 제외)"""
    days, extra = meal_days(), set(extra_slots())
    skip = set(val("aiskip") or [])
    out = {m: 0 for m in MEALS}
    for i in range((end - start).days + 1):
        d = start + timedelta(days=i)
        if d.isoformat() in skip:
            continue
        for m in MEALS:
            if d.weekday() in days[m] or (d.isoformat(), m) in extra:
                out[m] += 1
    return out


def gen_from_date(iso: str) -> None:
    """달력에서 고른 날짜부터 식단 만들기: 시작일을 그 날로(기간은 7일), 1단계부터"""
    d = date.fromisoformat(iso)
    ss.v_start, ss.v_end = d, d + timedelta(days=6)
    ss.pop("w_range", None)
    go("generate")
    ss.gen_step, ss.notice = 1, ""


def show_alerts() -> None:
    """홈의 종 아이콘: 지금 알려 드릴 것(유통기한 임박·경과 재료, 오늘 식단)을 한 줄로"""
    cnt = fridge.expiry_summary()["counts"]
    t = date.today().isoformat()
    n_today = len(store.entries_by_date(t, t).get(t, []))
    parts = []
    if cnt["expired"]:
        parts.append(f"기한 지난 재료 {cnt['expired']}개")
    if cnt["today"] or cnt["soon"]:
        parts.append(f"기한 임박 재료 {cnt['today'] + cnt['soon']}개")
    parts.append(f"오늘 식단 {n_today}끼" if n_today else "오늘 식단이 아직 없어요")
    ss.toast = " · ".join(parts)


def go_gen(step: int) -> None:
    """홈의 '2명' / '기간' 칩: 식단 생성의 해당 단계로 바로 이동"""
    go("generate")
    ss.gen_step, ss.notice = step, ""


def gen_prev() -> None:
    ss.gen_step, ss.notice = max(1, ss.gen_step - 1), ""


def gen_next() -> None:
    """'다음' 버튼: 지금 단계 값을 확인하고 다음 단계로 (문제가 있으면 안내만 하고 머물러요)"""
    if ss.gen_step == 1:
        rng = ss.get("w_range")
        if not (isinstance(rng, (tuple, list)) and len(rng) == 2):
            ss.notice = "시작일과 종료일을 모두 골라 주세요. (달력에서 날짜를 두 번 눌러요)"
            return
        start, end = rng
        if (end - start).days + 1 > 31:
            ss.notice = "기간은 최대 31일까지 만들 수 있어요."
            return
        ss.v_start, ss.v_end = start, end
    ss.gen_step, ss.notice = min(len(GEN_STEPS), ss.gen_step + 1), ""


def generate_clicked() -> None:
    """'식단 생성하기' 버튼: 조건을 모아 AI 식단 작업을 예약해요. 실제 생성은 화면에서 진행 상황을 보여주며 해요 (run_ai_job).
    v1 부터 식단은 AI 로만 만들어요 (기존 89개 메뉴·규칙 엔진은 쓰지 않아요)"""
    start, end = ss.v_start, ss.v_end            # 1단계에서 고른 기간 (단계를 옮겨도 남아 있어요)
    weekly = int(val("budget") or 0)
    days = (end - start).days + 1
    total = max(1000, int(round(weekly * max(days, 1) / 7 / 100)) * 100)   # 주당 예산 -> 기간 전체 예산
    meal = "lunch" if val("meal") == "점심" else "dinner"
    mild = bool(val("mild"))
    daycare = ()
    if mild and (val("daycare") or "").strip():          # 어린이집 식단표: 읽지 못한 줄이 있으면 고치도록 알려요
        avoid, problems = kids.parse_daycare(val("daycare"), start, end)
        if problems:
            ss.notice = "어린이집 식단표를 읽지 못한 줄이 있어요. " + " / ".join(problems[:3])
            return
        daycare = tuple((d.isoformat(), tuple(ms)) for d, ms in sorted(avoid.items()))
    try:
        must = ai_plan.parse_must(val("must"))           # 꼭 넣을 메뉴 (예: 카레, 김치찌개)
    except ValueError as e:
        ss.notice = str(e)
        return
    ss.ai_job = {"must": must,"start": start, "end": end, "total": total, "meal": meal, "use_ex": bool(val("useex")), "mild": mild,
                 "daycare": daycare, "reuse": bool(val("reuse")), "fridge_first": bool(val("usepantry"))}
    ss.notice = ""


# ---- AI 식단 추천 (ai_plan.py) ----
AI_MIN = {"상관없음": None, "15분 이내": 15, "20분 이내": 20, "30분 이내": 30, "45분 이내": 45}
AI_DIFF = {"상관없음": None, "쉬운 메뉴만": 1, "보통까지": 2}


def ai_meal_days(meal: str) -> tuple:
    """AI 식단의 요일별 끼니: (점심 먹는 요일, 저녁 먹는 요일). 아직 안 골랐으면 고른 끼니(meal)를 매일
    (아침까지 함께 보려면 meal_days() 를 써요)"""
    days = meal_days()
    return days["lunch"], days["dinner"]


def run_ai_job() -> None:
    """'식단 생성하기'에서 AI 를 켰을 때: 진행 상황을 보여주며 AI 식단을 만들고 저장한 뒤 '이번 주 식단'으로 이동"""
    job, ss.ai_job = ss.ai_job, None
    days = meal_days()
    eng = prefs.engine_args()
    lim = eng.get("limits") or {}
    try:
        req = ai_plan.AIRequest(
            start=job["start"], end=job["end"], people=int(ss.people), budget=int(job["total"]),
            meals=tuple(m for m in MEALS if days[m]),
            breakfast_days=days["breakfast"], lunch_days=days["lunch"], dinner_days=days["dinner"],
            extra_slots=extra_slots(),
            skip_dates=frozenset(date.fromisoformat(x) for x in (val("aiskip") or [])),
            exclude=frozenset(ss.excluded),      # 저장된 제외 재료는 항상 빼요 (체크를 깜빡해도 김치볶음밥이 나오지 않게)
            diet=bool(val("diet")), mild=bool(job["mild"]),   # (2026-12-10 고침: 예전엔 위 줄 주석에 묻혀서 전달되지 않았어요)
            must=tuple(job.get("must") or ()),
            max_minutes=AI_MIN.get(val("aimin")) or lim.get("max_minutes"),
            max_difficulty=AI_DIFF.get(val("aidiff")) or lim.get("max_difficulty"),
            banned=tuple(eng.get("banned", ())),
            liked=tuple(n for n, v in prefs.get_prefs().items() if v == 1),
            reuse=bool(job.get("reuse")), fridge_first=bool(job.get("fridge_first")), daycare=tuple(job.get("daycare") or ()))
        req.check()
    except ValueError as e:
        ss.notice = str(e)
        return
    finish_ai_result(lambda say: ai_plan.make_plan(req, progress=say), req.budget, len(req.slots()), job["start"])


def finish_ai_result(make, budget: int, meals: int, first_day: date) -> None:
    """AI 식단을 만들고(make), 검증을 통과한 주만 저장한 뒤 화면을 옮겨요. 실패한 주는 '다시 시도' 목록에 남겨요"""
    with st.status("AI 식단을 만드는 중이에요", expanded=True) as box:
        try:
            result = make(box.write)
            dicts = ai_plan.save(result) if result.plans else []
        except (ValueError, DatabaseError) as e:
            box.update(label="식단을 만들지 못했어요", state="error")
            ss.notice = str(e)
            return
        add_failed_weeks(result.failed_weeks)
        if not result.plans:
            box.update(label="식단을 저장하지 않았어요 (검증 실패)", state="error")
            reasons = " / ".join(e for f in result.failed_weeks for e in f["errors"][:1])
            ss.notice = (result.notice or "AI 식단이 검증을 통과하지 못했어요.") + (f" 이유: {reasons[:300]}" if reasons else "")
            return
        box.update(label="식단을 만들었어요" + (" (일부 주는 다시 시도 필요)" if result.failed_weeks else ""),
                   state="complete")
    u = result.usage
    ss.ai_report = {"source": result.source, "notice": result.notice, "attempts": result.attempts,
                    "tokens": int(u.get("input_tokens", 0)) + int(u.get("output_tokens", 0)),
                    "cost": float(u.get("cost_usd", 0.0)), "model": u.get("model", ""),
                    "new_menus": len(result.ai_menus), "total": result.total_cost,
                    "budget": sum(p.budget for p in result.plans), "meals": sum(len(p.all_plans) for p in result.plans),
                    "failed": len(result.failed_weeks),
                    "est_ings": sorted({i.name for p in result.plans for w in p.weeks for i in w.shopping
                                        if i.name in menu_data.AI_INGREDIENTS})}
    ss.last_plan, ss.notice = dicts[0], ""          # 점심·저녁을 함께 짜도 한 식단이에요
    ss.gen_step = 1
    ss.week_start = min(d["date"] for w in dicts[0]["weeks"] for d in w["days"]) if dicts else first_day.isoformat()
    ss.carousel, ss.shop_state, ss.shop_week = 0, {}, 0
    ss.pop("shop_sync_flag", None)
    ss.page = "week"
    st.rerun()


FAILED_KEY = "ai_failed_weeks"


def failed_weeks() -> list:
    """검증을 통과하지 못해 저장하지 않은 주 목록 (app_setting 에 남겨서 앱을 다시 켜도 다시 시도할 수 있어요)"""
    try:
        return list(store.get_setting(FAILED_KEY, []) or [])
    except DatabaseError:
        return []


def add_failed_weeks(items: list) -> None:
    if not items:
        return
    keep = [f for f in failed_weeks() if not any(f["start"] == x["start"] and f["end"] == x["end"] for x in items)]
    store.set_setting(FAILED_KEY, keep + list(items))


def drop_failed_week(start: str, end: str) -> None:
    store.set_setting(FAILED_KEY, [f for f in failed_weeks() if not (f["start"] == start and f["end"] == end)])


def retry_clicked(start: str, end: str) -> None:
    ss.ai_retry = {"start": start, "end": end}


def run_ai_retry() -> None:
    """'다시 시도': 실패했던 그 주만 같은 조건·남겨 둔 예산으로 다시 만들어요"""
    want, ss.ai_retry = ss.ai_retry, None
    item = next((f for f in failed_weeks() if f["start"] == want["start"] and f["end"] == want["end"]), None)
    if item is None:
        return
    before = len(failed_weeks())

    def make(say):
        r = ai_plan.retry_week(item, progress=say)
        if r.plans:
            drop_failed_week(item["start"], item["end"])
        return r
    finish_ai_result(make, int(item["budget"]), int(item.get("meals", 0)), date.fromisoformat(item["start"]))
    if len(failed_weeks()) >= before:       # (성공하면 finish_ai_result 가 화면을 다시 그려서 여기까지 오지 않아요)
        ss.retry_notice = ss.notice or "이 주는 아직 검증을 통과하지 못했어요. 잠시 뒤 다시 시도해 주세요."
        ss.notice = ""


def failed_weeks_card() -> None:
    items = failed_weeks()
    if not items:
        return
    st.markdown('<div class="mm-aireport warn"><b>저장하지 않은 주가 있어요</b>'
                '<span>AI 식단이 예산·재료량·중복 검증을 통과하지 못한 주예요. 통과한 주만 저장했어요.</span></div>',
                unsafe_allow_html=True)
    for f in items:
        with st.container(horizontal=True, key=f"failwk_{f['start']}"):
            st.markdown(f'<div class="mm-meta">{escape(f["start"][5:])}~{escape(f["end"][5:])} · {f.get("meals", 0)}끼 · '
                        f'예산 {won(int(f["budget"]))}<br><small>{escape((f.get("errors") or [""])[0][:140])}</small></div>',
                        unsafe_allow_html=True)
            st.button("이 주 다시 시도", key=f"retry_{f['start']}", on_click=retry_clicked, args=(f["start"], f["end"]))
            st.button("목록에서 지우기", key=f"dropfail_{f['start']}", on_click=drop_failed_week, args=(f["start"], f["end"]))


def ai_report_html(r: dict) -> str:
    """'이번 주 식단' 위에 보여주는 AI 검증 결과 카드"""
    if r["source"] == "cache":
        head = "AI 식단 · 같은 조건의 저장된 결과를 다시 썼어요 (비용 0원)"
    elif r["source"] == "partial":
        head = f'AI 식단 · 통과한 주만 저장 (AI 요청 {r["attempts"]}번)'
    else:
        head = f'AI 식단 · 검증 통과 (AI 요청 {r["attempts"]}번)'
    over = r["budget"] - r["total"]
    body = (f'{r["meals"]}끼 · 장보기 {won(r["total"])} / 예산 {won(r["budget"])}'
            f'{" · 남는 예산 " + won(over) if over >= 0 else ""}'
            f'{" · 새 AI 메뉴 " + str(r["new_menus"]) + "개" if r["new_menus"] else ""}')
    names = r.get("est_ings") or []
    est = (f'<small>가격표에 없어 AI 가 가격을 추정한 재료 {len(names)}가지: {escape(", ".join(names[:8]))}'
           f'{" 외" if len(names) > 8 else ""} (장보기에 "AI 추정 가격"으로 표시돼요)</small>' if names else "")
    cost = (f'<small>{escape(r["model"])} · 토큰 {r["tokens"]:,}개 · 약 ${r["cost"]:.4f}</small>'
            if r["source"] in ("ai", "partial") else "")
    return (f'<div class="mm-aireport"><b><span class="mm-aibadge">AI</span>{escape(head)}</b>'
            f'<span>{escape(body)}</span>{cost}'
            f'{"<small>" + escape(r["notice"]) + "</small>" if r.get("notice") else ""}'
            f'{est}<small>예산·장보기 금액·재료량은 AI 가 아니라 앱이 계산·검증했어요.</small></div>')


def ai_swap_clicked(entry_id: int, widget_key: str) -> None:
    """상세 화면: 고른 메뉴 하나만 AI 추천 메뉴로 바꿔요 (나머지 날짜·메뉴는 그대로)"""
    name = ss.get(widget_key)
    if not name:
        return
    try:
        ai_plan.swap_menu(entry_id, name)
    except (ValueError, DatabaseError) as e:
        ss.toast = str(e)
        return
    ss.toast = f"'{name}'을(를) AI 추천 메뉴로 바꿨어요."


def shop_toggled(state_key: str, widget_key: str):
    def _cb():
        ss.shop_state[state_key] = bool(ss.get(widget_key))
    return _cb


# ------------------------------------------------------------------ CSS 자리 (맨 위에 자리만 잡고, 화면을 다 그린 뒤 채워요)
css_slot = st.container(key="cssholder")


def apply_css(cal_info: dict | None = None) -> None:
    liked = {n for n, v in prefs.get_prefs().items() if v == 1} if RUN_KEYS else set()
    nav_label = PAGE_TO_NAV.get(ss.page)
    css = styles.build_css({
        "mode": ss.theme_mode, "theme": ss.theme,
        "nav_index": NAV_OPTIONS.index(nav_label) if nav_label else None,
        "splash": ss.page == "splash",
        "pop_hash": like_hash(ss.pop_key) if ss.pop_key else None,
        "liked_hashes": {like_hash(k) for k, menu in RUN_KEYS.items() if menu in liked},
        "cal": cal_info or {}, "dot_index": min(ss.carousel, 3),
        "meal_sel": [m for m, d in meal_days().items() if d],          # 식단 생성 3단계에서 켜진 끼니 버튼들
        "nav_count": len(NAV_OPTIONS),
        "nav_options": NAV_OPTIONS,                                    # 하단 메뉴 순서 (아이콘이 이름을 따라가요)
    })
    with css_slot:
        st.html("<style>" + css + "</style>")


# ------------------------------------------------------------------ 화면 조각
def month_calendar() -> dict:
    """월간 식단 달력: 이전/다음 달, 오늘 표시, 식단이 있는 날은 끼니 색 점. 날짜를 누르면 아래에서 그 날 식단 창이 열려요.
    반환: CSS 용 날짜 칸 정보 {key: {breakfast, lunch, dinner, sel, today}}"""
    cal_y, cal_m = (int(x) for x in ss.cal_month.split("-"))
    grid = pycal.Calendar(firstweekday=6).monthdatescalendar(cal_y, cal_m)   # 일요일 시작
    entries = store.entries_by_date(grid[0][0].isoformat(), grid[-1][-1].isoformat())
    info = {}
    for week in grid:
        for d in week:
            es = entries.get(d.isoformat(), [])
            info[dkey(d.isoformat())] = dict({m: any(e["meal"] == m for e in es) for m in MEALS},
                                             sel=d.isoformat() == ss.sheet_date, today=d == today)
    with st.container(horizontal=True, key="calhead"):
        st.button("이전 달", key="ic_calprev", on_click=shift_month, args=(-1,), help="이전 달")
        st.markdown(f'<div class="mm-calmonth">{cal_y}년 {cal_m}월</div>', unsafe_allow_html=True)
        st.button("다음 달", key="ic_calnext", on_click=shift_month, args=(1,), help="다음 달")
    st.markdown('<div class="mm-dow"><span>일</span><span>월</span><span>화</span><span>수</span><span>목</span><span>금</span><span>토</span></div>',
                unsafe_allow_html=True)
    with st.container(key="calgrid"):
        for week in grid:
            for d in week:
                n = sum(1 for e in entries.get(d.isoformat(), []))
                st.button(str(d.day), key=f"cal_{dkey(d.isoformat())}", on_click=open_sheet, args=(d.isoformat(),),
                          disabled=(d.month != cal_m),
                          help=f"{d.month}월 {d.day}일" + (f" · 식단 {n}끼" if n else " · 식단 없음") + (" · 오늘" if d == today else ""))
    st.markdown('<div class="mm-legend"><span><i style="background:var(--sky)"></i>아침</span>'
                '<span><i style="background:var(--yellow)"></i>점심</span>'
                '<span><i style="background:var(--purple)"></i>저녁</span><span>날짜를 누르면 식단이 열려요</span></div>',
                unsafe_allow_html=True)
    return info


def toggle_home_cal() -> None:
    ss.home_cal_month = not ss.get("home_cal_month", False)
    ss.sheet_date = None


def week_strip() -> dict:
    """홈 '이번 주' 달력 줄: 이번 주(일~토) 7일만 한 줄로. 끼니 점·오늘 표시·날짜를 누르면 그 날 식단 창은 월간 달력과 같아요.
    반환: CSS 용 날짜 칸 정보 (month_calendar 와 같은 모양)"""
    start = today - timedelta(days=(today.weekday() + 1) % 7)            # 이번 주 일요일
    days = [start + timedelta(days=i) for i in range(7)]
    entries = store.entries_by_date(days[0].isoformat(), days[-1].isoformat())
    info = {}
    for d in days:
        es = entries.get(d.isoformat(), [])
        info[dkey(d.isoformat())] = dict({m: any(e["meal"] == m for e in es) for m in MEALS},
                                         sel=d.isoformat() == ss.sheet_date, today=d == today)
    st.markdown('<div class="mm-dow"><span>일</span><span>월</span><span>화</span><span>수</span><span>목</span><span>금</span><span>토</span></div>',
                unsafe_allow_html=True)
    with st.container(key="calgrid"):
        for d in days:
            n = len(entries.get(d.isoformat(), []))
            st.button(str(d.day), key=f"cal_{dkey(d.isoformat())}", on_click=open_sheet, args=(d.isoformat(),),
                      help=f"{d.month}월 {d.day}일" + (f" · 식단 {n}끼" if n else " · 식단 없음") + (" · 오늘" if d == today else ""))
    st.markdown('<div class="mm-legend"><span><i style="background:var(--sky)"></i>아침</span>'
                '<span><i style="background:var(--yellow)"></i>점심</span>'
                '<span><i style="background:var(--purple)"></i>저녁</span></div>', unsafe_allow_html=True)
    if not any(entries.values()):
        st.button("이번 주 식단 만들기", key="home_go", type="primary", on_click=go, args=("generate",))
    return info


def home_calendar() -> dict:
    """홈 달력: 기본은 이번 주 한 줄, '월 보기'를 누르면 월간 달력 (기존 달력 그대로)"""
    month = bool(ss.get("home_cal_month"))
    with st.container(horizontal=True, key="homecalhead"):
        st.markdown(f'<div class="mm-sectitle">{"식단 달력" if month else "이번 주"}</div>', unsafe_allow_html=True)
        with st.container(horizontal=True, key="homecalbtns"):
            if not month:
                st.button("주간 식단", key="home_week_all", on_click=go, args=("week",))
            st.button("주 보기" if month else "월 보기", key="home_cal_toggle", on_click=toggle_home_cal)
    with st.container(key="homecal"):
        return month_calendar() if month else week_strip()


def home_today_card() -> None:
    """홈 '오늘의 식단': 오늘 아침·점심·저녁. 누르면 요리 순서(상세)로, 없으면 오늘부터 식단 만들기"""
    t = today.isoformat()
    es = store.entries_by_date(t, t).get(t, [])
    # 냉장고 문에 붙인 노란 메모지 한 장 (홈에서 유일하게 튀는 곳). 끼니 줄을 누르면 요리 순서(상세)로 가요
    with st.container(key="homememo"):
        st.markdown(f'<div class="mm-memohead">오늘의 식단<small>{today.month}월 {today.day}일 {WD[today.weekday()]}요일</small></div>',
                    unsafe_allow_html=True)
        if not es:
            st.markdown('<div class="mm-memoempty">오늘 식단이 아직 없어요'
                        '<small>오늘부터 식단을 만들거나, 아래에서 AI 추천을 받아 보세요.</small></div>', unsafe_allow_html=True)
            st.button("오늘부터 식단 만들기", key="home_today_gen", on_click=gen_from_date, args=(t,))
            return
        for i, e in enumerate(es):
            with st.container(key=f"todaymeal_{e['meal']}"):
                st.markdown(f'<div class="mm-memorow{" sep" if i else ""}"><span class="ml">{MEAL_KO.get(e["meal"], "")}</span>'
                            f'<b>{escape(entry_title(e))}</b><small>{e["people"]}명, 재료비 {won(e["cost"])} 정도</small></div>',
                            unsafe_allow_html=True)
                st.button(f"{MEAL_KO.get(e['meal'], '')} 식단 열기", key=f"today_open_{e['meal']}", on_click=open_detail,  # (줄 전체를 덮는 버튼)
                          args=(e["date"], e["meal"]))


def home_week_card() -> None:
    """홈 '이번 주 식단': 오늘부터 7일 안의 식단을 한 장씩 넘겨 봐요 (예전 '이번 주 추천 식단' 캐러셀)"""
    plan_entries = store.entries_by_date(today.isoformat(), (today + timedelta(days=6)).isoformat())
    flat = [e for day in sorted(plan_entries) for e in plan_entries[day]][:8]
    with st.container(horizontal=True, key="secrow"):
        st.markdown(f'<div class="mm-sectitle">이번 주 식단{ico("sparkles", 18)}</div>', unsafe_allow_html=True)
        if flat:
            st.button("더보기", key="more_btn", on_click=go, args=("week",))
    if not flat:
        st.markdown('<div class="mm-banner" style="min-height:96px"><div class="tx">이번 주 식단이 없어요<br>'
                    '<span style="font-size:14px;font-weight:500;color:var(--muted)">예산과 기간만 알려주면 짜드려요</span></div></div>',
                    unsafe_allow_html=True)
        st.button("식단 만들기", key="home_go", type="primary", on_click=go, args=("generate",))
        return
    idx = min(ss.carousel, len(flat) - 1)
    e = flat[idx]
    d = date.fromisoformat(e["date"])
    tag = f"오늘 {MEAL_KO.get(e['meal'], '')}" if d == today else f"{d.month}/{d.day} {MEAL_KO.get(e['meal'], '')}"
    with st.container(key="feat"):
        st.markdown(f'<div class="mm-feat">{art.photo_html(entry_parts(e)[0])}<span class="tag">{escape(tag)}</span>'
                    f'<div class="nm">{escape(entry_title(e))}</div></div>', unsafe_allow_html=True)
        st.button("자세히 보기", key=f"open_f{idx}", on_click=open_detail, args=(e["date"], e["meal"]))
        like_button(f'{e["date"]}|{e["meal"]}', "likep", entry_parts(e)[0])
    if len(flat) > 1:
        with st.container(horizontal=True, key="dots"):
            for i in range(len(flat)):
                st.button(f"{i + 1}번째", key=f"dot_{i}", on_click=set_carousel, args=(i,))


def gen_progress(step: int) -> str:
    """식단 생성 단계 표시: '2/3 단계 · 인원' + 3칸 진행 막대 + 단계 이름"""
    bars = "".join(f'<span class="{"on" if i <= step else ""}"></span>' for i in range(1, len(GEN_STEPS) + 1))
    names = "".join(f'<li class="{"on" if i == step else ("done" if i < step else "")}">{escape(n)}</li>'
                    for i, n in enumerate(GEN_STEPS, start=1))
    return (f'<div class="mm-steps" role="progressbar" aria-valuemin="1" aria-valuemax="{len(GEN_STEPS)}" '
            f'aria-valuenow="{step}" aria-label="식단 생성 {step}/{len(GEN_STEPS)} 단계">'
            f'<div class="lbl"><b>{step}/{len(GEN_STEPS)} 단계</b> · {escape(GEN_STEPS[step - 1])}</div>'
            f'<div class="bar">{bars}</div><ol>{names}</ol></div>')


def plan_cost_card(plan: dict) -> str:
    """방금 만든 식단의 예상 식재료비: 1인분 평균 x 인원 x 끼니 수 = 먹는 양 기준 / 포장 단위로 산 장보기 기준"""
    days = [d for w in plan["weeks"] for d in w["days"]]
    people, meals = max(int(plan["people"]), 1), len(days)
    eat = sum(int(d.get("cost", 0)) for d in days)          # 그날 먹는 양만큼의 재료비 (인원수 포함)
    per = eat / (people * meals) if meals else 0
    return (f'<div class="mm-costcard"><div class="hd">{ico("won", 18)}{people}명 · {meals}끼 예상 식재료비</div>'
            f'<div class="row"><span>1인분 평균</span><b>{won(round(per, -1))}</b></div>'
            f'<div class="row"><span>먹는 양 기준 <small>(1인분 × {people}명 × {meals}끼)</small></span><b>{won(eat)}</b></div>'
            f'<div class="row"><span>장보기 기준 <small>(포장 단위로 올림)</small></span><b>{won(plan["total"])}</b></div>'
            f'<div class="note">{escape(price_basis_text())}</div></div>')


def budget_table_html(plan: dict) -> str:
    """주별·전체 예산표: 주 차 | 끼니 | 예산 | 장보기 예상 | 1인 1끼 | 남는 돈"""
    body = ""
    for r in shop_guide.budget_rows(plan):
        cls = ' class="sum"' if r["label"] == "합계" else ""
        rng = f' <small class="muted">{escape(r["range"])}</small>' if r["range"] else ""
        neg = ' class="r neg"' if r["left"] < 0 else ' class="r"'
        body += (f'<tr{cls}><td>{escape(r["label"])}{rng}</td><td class="r">{r["meals"]}끼</td>'
                 f'<td class="r">{won(r["budget"])}</td><td class="r">{won(r["total"])}</td>'
                 f'<td class="r">{won(r["per_meal"])}</td><td{neg}>{won(r["left"])}</td></tr>')
    return ('<div class="mm-tablewrap"><table class="mm-table"><thead><tr><th>주 차</th><th class="r">끼니</th>'
            '<th class="r">예산</th><th class="r">장보기 예상</th><th class="r">1인 1끼</th><th class="r">남는 돈</th>'
            f'</tr></thead><tbody>{body}</tbody></table></div>')


def plan_guides(plan: dict, ws: date, we: date) -> None:
    """'이번 주 식단' 위: 주별 예산표(여러 주일 때)와 이번 주 재료 보관법"""
    if len(plan["weeks"]) > 1:
        with st.expander("주별 예산표 (장보기 예상 금액)"):
            st.markdown(budget_table_html(plan), unsafe_allow_html=True)
            st.caption("장보기 예상은 포장 단위로 올린 금액이에요. 냉장고에 있는 재료는 장보기 화면에서 빠져요.")
    week = next((w for w in plan["weeks"]
                 if any(ws.isoformat() <= d["date"] <= we.isoformat() for d in w["days"])), None)
    if not week or not week.get("shopping"):
        return
    with st.expander("이번 주 재료 보관법"):
        html = ""
        for cat, items in shop_guide.storage_groups([i["name"] for i in week["shopping"]]):
            rows = "".join(f'<tr><td>{escape(n)}</td><td>{escape(tip)}</td>'
                           f'<td class="r muted">{"예상 " + str(d) + "일" if d else "오래 둬도 돼요"}</td></tr>'
                           for n, tip, d in items)
            html += f'<div class="mm-h3">{escape(cat)}</div><table class="mm-table"><tbody>{rows}</tbody></table>'
        st.markdown(f'<div class="mm-tablewrap">{html}</div>', unsafe_allow_html=True)
        st.caption("보관 기간은 냉장 기준의 대략적인 예상이에요. 재료 상태를 꼭 확인해 주세요.")


def price_basis_text() -> str:
    """식재료 가격이 어디서 왔는지 한 줄 안내 (scripts/update_prices.py 로 받은 시세 / 기본 추정치)"""
    sm = prices.summary(menu_data.PRICE_STATUS)
    if not sm["live"]:
        return "가격 기준: 기본 추정치예요. (scripts\\update_prices.py 로 실제 시세를 받아올 수 있어요)"
    when = (sm["updated_at"] or "")[:10]
    rest = f", 나머지 {sm['estimate']}개는 추정치" if sm["estimate"] else ""
    return f"가격 기준: 재료 {sm['live']}개는 네이버 쇼핑 시세({when} 갱신){rest}"


def topbar(title: str, back_page: str | None = "home", right: str | None = None) -> None:
    """뒤로가기 / 가운데 제목 / 오른쪽 아이콘(없으면 빈 칸)"""
    with st.container(horizontal=True, key="topbar"):
        if back_page == "__detail__":
            st.button("뒤로", key="ic_back", on_click=close_detail, help="뒤로")
        elif back_page:
            st.button("뒤로", key="ic_back", on_click=go, args=(back_page,), help="뒤로")
        else:
            st.markdown('<div class="mm-spacer"></div>', unsafe_allow_html=True)
        st.markdown(f'<div class="mm-topbar-title">{escape(title)}</div>', unsafe_allow_html=True)
        if right:
            st.button("설정", key="ic_gear", on_click=go, args=(right,), help="마이페이지")
        else:
            st.markdown('<div class="mm-spacer"></div>', unsafe_allow_html=True)


def like_button(state_key: str, prefix: str, menu: str) -> None:
    RUN_KEYS[state_key] = menu
    h = like_hash(state_key)
    st.button("좋아요", key=f"{prefix}_{h}", on_click=toggle_like, args=(state_key, menu), help="좋아요")


def dark_toggle() -> None:
    st.toggle("다크 모드", key="w_dark", value=ss.theme_mode == "dark", on_change=dark_changed, label_visibility="collapsed")


def mode_icon(size: int = 22) -> str:
    """홈의 달/해 아이콘. 시스템 설정 모드면 둘 다 넣어 두고 CSS 가 기기 설정에 맞는 쪽만 보여줘요."""
    if ss.theme_mode == "system":
        return (f'<span class="mm-moon mm-sys-l">{icons.svg_markup("moon", size)}</span>'
                f'<span class="mm-moon mm-sys-d">{icons.svg_markup("sun", size)}</span>')
    return f'<span class="mm-moon">{icons.svg_markup("sun" if ss.theme_mode == "dark" else "moon", size)}</span>'


def mascot(size: int, cls: str = "mascot") -> str:
    return art.mascot_img(size, cls)          # 새 캐릭터 그림 (assets/mascot.png)


def shopping_table(items: list, owned: set) -> str:
    rows = ""
    for i in items:
        badge = '<span class="mm-badge">보유</span>' if i["name"] in owned else ""
        rows += (f'<tr><td>{escape(i["name"])}{badge}</td><td class="r">{escape(i["qty"])}</td>'
                 f'<td class="r">{won(i["price"])}</td><td class="muted">{escape(i["used"])}</td></tr>')
    total = sum(i["price"] for i in items)
    return ('<div class="mm-tablewrap"><table class="mm-table"><thead><tr><th>재료</th><th class="r">수량</th>'
            f'<th class="r">예상가</th><th>용도</th></tr></thead><tbody>{rows}</tbody>'
            f'<tfoot><tr><td colspan="2">합계</td><td class="r">{won(total)}</td><td></td></tr></tfoot></table></div>')


def _md_to_date(md: str, year: int) -> date | None:
    """'12/9' -> date(year, 12, 9)"""
    try:
        m, d = (int(x) for x in md.strip().split("/"))
        return date(year, m, d)
    except ValueError:
        return None


def week_dates(plan: dict, week: dict) -> list:
    """식단표 한 주의 모든 날짜 (끼니가 없는 날도). 예전 기록은 '12/9~12/15' 글자와 끼니 날짜의 연도로 계산해요"""
    days = [date.fromisoformat(d["date"]) for d in week["days"]]
    year = days[0].year if days else int(str(plan.get("start") or date.today().isoformat())[:4])
    parts = str(week.get("range") or "").split("~")
    first = _md_to_date(parts[0], year) if parts and parts[0] else None
    last = _md_to_date(parts[-1], year) if parts and parts[-1] else None
    if first and last and last < first:                      # 12/28~1/3 처럼 해가 바뀌는 주
        last = date(last.year + 1, last.month, last.day)
    if first and days and first > min(days):                 # 1월 끼니인데 주 시작이 12월이면 지난해
        first = date(first.year - 1, first.month, first.day)
    if not first or not last or (last - first).days > 31:
        return sorted(set(days))
    return [first + timedelta(days=i) for i in range((last - first).days + 1)]


def plan_meal_count(plan: dict) -> int:
    return sum(len(w["days"]) for w in plan["weeks"])


def render_plan(plan: dict, uid: str, owned: set) -> None:
    """식단 기록 화면에서 쓰는 한 번에 보기 (읽기 전용)
    uid   : 화면 안에서 겹치지 않는 번호 (같은 기간 식단이 두 개 있어도 위젯 key 가 겹치지 않게)
    owned : 냉장고에 있는 재료 이름들 (기록마다 다시 읽지 않도록 한 번만 읽어서 넘겨요)
    기간 안의 날은 모두 보여줘요: 이 식단표에 끼니가 없는 날은 '없음'과 함께 달력에 있는 다른 식단표의 끼니를 보여줘요"""
    n_meals = plan_meal_count(plan)
    st.markdown(f'<div class="mm-meta">{plan["meal_label"]} {n_meals}끼 · {plan["people"]}명 · 기간 {plan["days"]}일</div>'
                '<div class="mm-summary">'
                f'<div><small>장보기 예상 총액</small><b>{won(plan["total"])}</b></div>'
                f'<div><small>남는 예산</small><b>{won(plan["remaining"])}</b></div>'
                f'<div><small>전체 예산</small><b>{won(plan["budget"])}</b></div></div>', unsafe_allow_html=True)
    many = len(plan["weeks"]) > 1
    for wi, week in enumerate(plan["weeks"]):
        head = f'{week["index"]}주 차 - {week["range"]}' if many else f'식단표 - {week["range"]}'
        st.markdown(f'<div class="mm-h3">{head}</div><span class="mm-pill">장보기 예산 {won(week["budget"])} 이내</span>',
                    unsafe_allow_html=True)
        dates = week_dates(plan, week)
        others = {}
        if dates:                                             # 같은 기간 달력의 다른 식단표 끼니 (읽기만 해요)
            found = store.entries_by_date(dates[0].isoformat(), dates[-1].isoformat())
            for d_iso, es in found.items():
                others[d_iso] = [e for e in es if e.get("plan_id") != plan.get("plan_id")]
        by_date = {}
        for di, day in enumerate(week["days"]):
            by_date.setdefault(day["date"], []).append((di, day))
        for d in dates:
            iso_d = d.isoformat()
            if iso_d not in by_date:
                other = sorted(others.get(iso_d, []), key=lambda e: meal_rank(e["meal"]))
                extra = "".join(f'<div class="o">{MEAL_KO.get(e["meal"], "")} · '
                                f'{escape(", ".join(m["name"] for m in e.get("menus", [])))} <small>(다른 식단표)</small></div>'
                                for e in other)
                st.markdown(f'<div class="mm-dayempty"><b>{fmt_date(d)}</b> · 이 식단표에는 끼니가 없어요{extra}</div>',
                            unsafe_allow_html=True)
                continue
            for di, day in by_date[iso_d]:
                with st.container(key=f"daycard_h{uid}_{wi}_{di}"):
                    st.markdown(f'<div class="mm-day">{day["label"]} · {MEAL_KO.get(day.get("meal"), plan["meal_label"])}</div>',
                                unsafe_allow_html=True)
                    for m in day["menus"]:
                        st.markdown(f'<div class="mm-menu">{art.plate_img(m["name"], 40)}'
                                    f'<span class="mm-role">{ROLE_LABEL.get(m["role"], "")}</span>{escape(m["name"])}</div>',
                                    unsafe_allow_html=True)
        st.markdown(shopping_table(week["shopping"], owned), unsafe_allow_html=True)


def get_config() -> dict:
    cfg = {}
    for k in API_KEYS:
        v = os.environ.get(k, "")
        if not v:
            try:
                v = str(st.secrets.get(k, ""))
            except Exception:
                v = ""
        if v:
            cfg[k] = v
    return cfg


@st.cache_data(ttl=3600, show_spinner=False)
def search_products(name: str, unit: str, base_qty: float, base_price: int, cfg_items: tuple):
    providers = products.build_providers(dict(cfg_items))
    return products.find_products(name, unit, base_qty, base_price, providers)


def mall_class(mall: str) -> str:
    return {"쿠팡": "c", "마켓컬리": "k"}.get(mall, "n")


def render_compare(items: list, title: str) -> None:
    """items: [{name, need, unit}]  재료마다 상품을 찾아 몰별로 비교해서 보여준다."""
    cfg = get_config()
    cfg_items = tuple(sorted(cfg.items()))
    real = bool(products.build_providers(cfg))
    st.markdown(f'<div class="mm-meta">{escape(title)} · 재료 {len(items)}가지</div>', unsafe_allow_html=True)

    offers_by, errors = {}, []
    for it in items:
        cat = INGREDIENTS.get(it["name"])
        if not cat:
            continue
        unit, pack_qty, pack_price, _c = cat
        prods, errs = search_products(it["name"], unit, pack_qty, pack_price, cfg_items)
        errors.extend(errs)
        offers_by[it["name"]] = products.make_offers(prods, it.get("need") or pack_qty, unit)

    if not real:
        notice("지금은 '예시 가격'이에요. 실제 쿠팡·네이버 가격으로 보려면 API 키를 넣어주세요 (README 참고). "
               "마켓컬리는 공식 API가 없어 '바로가기 링크'만 제공해요.")
    for e in sorted(set(errors)):
        notice(f"불러오지 못했어요 ({e}). 예시 데이터로 대신 보여드려요.", warn=True)

    summary = products.basket_summary(offers_by)
    if summary:
        full = max(v["covered"] for v in summary.values())
        win = min((m for m, v in summary.items() if v["covered"] == full), key=lambda m: summary[m]["total"])
        cards = ""
        for mall, v in sorted(summary.items(), key=lambda kv: (-kv[1]["covered"], kv[1]["total"])):
            cls = "b win" if mall == win and len(summary) > 1 else "b"
            cards += (f'<div class="{cls}"><div class="m">{escape(mall)}</div><div class="p">{won(v["total"])}</div>'
                      f'<div class="n">재료 {v["covered"]}/{len(offers_by)}개 기준</div></div>')
        st.markdown('<div class="mm-h2 mm-display">몰별 장바구니 합계</div>'
                    f'<div class="mm-basket">{cards}</div>'
                    '<div class="mm-meta">재료마다 필요한 양을 채우는 가장 싼 상품을 담았을 때의 합계예요.</div>',
                    unsafe_allow_html=True)

    for it in items:
        offers = offers_by.get(it["name"])
        if not offers:
            continue
        unit = INGREDIENTS[it["name"]][0]
        need_txt = f'{round(it.get("need") or 0, 2):g}{unit}' if it.get("need") else ""
        rows = ""
        for o in offers[:5]:
            p = o.product
            sample = '<span class="mm-sample">예시</span>' if p.is_sample else ""
            best = '<span class="best">최저</span>' if o.best else ""
            sub = []
            if o.qty_known:
                sub.append(f'{o.packs}팩 필요 · {o.unit_label} {round(o.unit_price):,}원')
            else:
                sub.append("수량 확인 필요")
            if p.note:
                sub.append(p.note)
            link = f'<a href="{escape(p.url)}" target="_blank" rel="noopener">보러가기</a>' if p.url else ""
            rows += (f'<div class="mm-offer"><span class="mall {mall_class(p.mall)}">{escape(p.mall)}</span>'
                     f'<div class="nm">{escape(p.name)}{sample}<small>{escape(" · ".join(sub))}</small></div>'
                     f'<div class="pr"><b>{won(o.total)}{best}</b>{won(p.price)}/팩{link}</div></div>')
        links = "".join(f'<a href="{escape(u)}" target="_blank" rel="noopener">{escape(m)}에서 검색</a>'
                        for m, u in products.search_links(it["name"]))
        st.markdown(f'<div class="mm-ingcard"><div class="hd"><b>{escape(it["name"])}</b><span>필요 {need_txt}</span></div>'
                    f'{rows}<div class="mm-links">{links}</div></div>', unsafe_allow_html=True)

    if "COUPANG_ACCESS_KEY" in cfg and "COUPANG_SECRET_KEY" in cfg:
        st.markdown('<div class="mm-meta">이 서비스는 쿠팡 파트너스 활동의 일환으로, 이에 따른 일정액의 수수료를 제공받을 수 있습니다.</div>',
                    unsafe_allow_html=True)


H = types.SimpleNamespace(topbar=topbar, notice=notice, ico=ico, go=go, art=art, store=store, shopping_table=shopping_table,
                          go_compare_week=go_compare_week, open_detail=open_detail, like_button=like_button,
                          current_plan=current_plan)


# ------------------------------------------------------------------ 페이지
page = ss.page
cal_info = None

if page == "splash":
    st.markdown(f'<div class="mm-splash"><div class="logo mm-display">모먹지<b>?</b></div>'
                f'<div class="mascot">{mascot(260)}</div>'
                '<div class="tag mm-display">오늘도, 뭐 먹지?</div></div>', unsafe_allow_html=True)
    st.markdown('<div style="height:36px"></div>', unsafe_allow_html=True)
    st.button("시작하기", key="splash_go", type="primary", on_click=go, args=("home",))

elif page == "home":
    # 1) 로고 · 알림 · 설정 (인원·기간은 식단 생성에서만 바꿔요)
    with st.container(horizontal=True, key="hometop"):
        st.markdown(f'<div class="mm-brand mm-display">모먹지<b>?</b>{art.mascot_small_img(40)}</div>', unsafe_allow_html=True)
        with st.container(horizontal=True, key="homeicons"):
            st.button("알림", key="ic_bell", on_click=show_alerts, help="알림 (유통기한·오늘 식단)")
            st.button("설정", key="ic_gear", on_click=go, args=("mypage",), help="설정")
            with st.container(horizontal=True, key="darkwrap"):
                st.markdown(mode_icon(24), unsafe_allow_html=True)   # 알림·설정 아이콘과 같은 24px
                dark_toggle()
    # 2) 오늘의 식단 (매일 가장 먼저 보는 곳)
    with st.container(key="homesec_today"):
        home_today_card()
    # 3) 이번 주 달력 줄 ('월 보기'로 월간 달력, '주간 식단'으로 이번 주 식단 화면)
    with st.container(key="homesec_cal"):
        cal_info = home_calendar()
    # 4) 냉장고 요약 (카드 전체를 누르면 냉장고)
    with st.container(key="homesec_fridge"):
        ui_fridge.home_fridge_card(H)
    # 5) 남은 음식 (권장 소비 기한 급한 순, 누르면 남은 음식 관리)
    with st.container(key="homesec_left"):
        ui_misc.home_leftover_card(H)
    # 6) AI 메뉴 추천 (버튼을 눌러야 실행)
    with st.container(key="homesec_ai"):
        ui_fridge.home_tonight_card(H)
    # 7) 식단 만들기 '+' 버튼 (하단 메뉴 바로 위 오른쪽에 떠 있어요)
    st.markdown('<div class="mm-fabspace"></div>', unsafe_allow_html=True)
    st.button("+", key="home_add_meal", on_click=go, args=("generate",), help="식단 만들기")

elif page == "generate":
    topbar("식단 생성", "home", right="mypage")
    step = max(1, min(len(GEN_STEPS), int(ss.gen_step)))
    st.markdown(gen_progress(step), unsafe_allow_html=True)

    if step == 1:      # ---------------- 1단계: 기간
        st.markdown('<div class="mm-h1">언제 드실까요?</div>'
                    '<div class="mm-sub">식단을 만들 기간을 골라 주세요. (최대 31일)</div>', unsafe_allow_html=True)
        if "w_range" not in ss:   # 이 단계를 다시 열면 보관해 둔 기간을 채워요 (고르는 도중에는 건드리지 않음)
            ss["w_range"] = (ss.v_start, ss.v_end)
        st.date_input("기간", key="w_range", format="YYYY/MM/DD", label_visibility="collapsed", on_change=range_changed)
        rng = ss.get("w_range")
        if isinstance(rng, (tuple, list)) and len(rng) == 2:
            st.markdown(f'<div class="mm-hint">{ico("calendar", 20)}{range_label(*rng)} · 총 {(rng[1] - rng[0]).days + 1}일</div>',
                        unsafe_allow_html=True)

    elif step == 2:    # ---------------- 2단계: 인원 (스테퍼)
        st.markdown('<div class="mm-h1">몇 명이 드시나요?</div>'
                    '<div class="mm-sub">- / + 버튼으로 인원을 맞춰 주세요. 재료 양과 가격이 인원수만큼 계산돼요.</div>',
                    unsafe_allow_html=True)
        with st.container(horizontal=True, key="stepper"):
            st.button("인원 줄이기", key="ic_minus", on_click=change_people, args=(-1,),
                      disabled=ss.people <= PEOPLE_MIN, help="한 명 줄이기")
            st.markdown(f'<div class="mm-stepval" aria-live="polite">{ss.people}<small>명</small></div>', unsafe_allow_html=True)
            st.button("인원 늘리기", key="ic_plus", on_click=change_people, args=(1,),
                      disabled=ss.people >= PEOPLE_MAX, help="한 명 늘리기")
        st.markdown(f'<div class="mm-meta" style="text-align:center">{PEOPLE_MIN}명부터 {PEOPLE_MAX}명까지 고를 수 있어요.</div>',
                    unsafe_allow_html=True)

    else:              # ---------------- 3단계: 예산 + 끼니 + 추가 옵션
        st.markdown('<div class="mm-h1">예산과 끼니를 정해 주세요</div>'
                    f'<div class="mm-sub">{range_label(ss.v_start, ss.v_end)} · {ss.people}명</div>', unsafe_allow_html=True)
        st.markdown('<div class="mm-h3">어떤 끼니를 드시나요?</div>'
                    '<div class="mm-meta">여러 개 고를 수 있어요. 누르면 매일 먹음 / 안 먹음이 바뀌어요.</div>',
                    unsafe_allow_html=True)
        cur_days = meal_days()
        with st.container(horizontal=True, key="mealrow"):
            for code in MEALS:
                label, on = MEAL_KO[code], bool(cur_days[code])
                st.button(label, key=f"meal_{code}", on_click=toggle_meal, args=(code,),
                          help=f"{label} 켜짐 (누르면 끄기)" if on else f"{label} 더하기")

        st.markdown('<div class="mm-h3">예산은 얼마인가요?</div>', unsafe_allow_html=True)
        preset("budget")
        with st.container(horizontal=True, key="budgetrow"):
            st.markdown(f'<div class="mm-bchip">{ico("won", 20)}주당</div>', unsafe_allow_html=True)
            st.number_input("주당 예산", min_value=10000, max_value=1000000, step=1000, key="w_budget",
                            on_change=keep("budget"), label_visibility="collapsed")
            st.markdown('<div class="mm-won">원</div>', unsafe_allow_html=True)
        weekly = int(val("budget") or 0)
        per_day = weekly / 7
        n_days = (ss.v_end - ss.v_start).days + 1
        n_meals = max(1, sum(planned_meal_count(ss.v_start, ss.v_end).values()))   # 아침·점심·저녁 모두 합친 끼니 수
        per_meal = per_day * n_days / n_meals / max(ss.people, 1)
        st.markdown(f'<div class="mm-hint">{ico("lightbulb", 20)}하루 평균 약 {round(per_day, -2):,.0f}원, '
                    f'1인 한 끼 약 {round(per_meal, -2):,.0f}원이에요!</div>', unsafe_allow_html=True)
        st.markdown(f'<div class="mm-meta" style="margin-top:8px">{escape(price_basis_text())}</div>', unsafe_allow_html=True)

        st.markdown('<div class="mm-h3">더 정확한 추천을 위해<br>추가 옵션을 선택해주세요!</div>', unsafe_allow_html=True)
        for name in ("diet", "useex", "usepantry", "mild", "daycare", "reuse", "must"):   # (한 줄에 쉼표로 쓰면 Streamlit 이 'None None None' 을 화면에 찍어요)
            preset(name)
        st.text_input("꼭 넣을 메뉴 (선택)", key="w_must", on_change=keep("must"), max_chars=120,
                      placeholder="예) 카레, 김치찌개  ·  쉼표로 5개까지")
        st.markdown('<div class="mm-meta">적은 메뉴는 이 기간 안에 한 번 이상 꼭 나와요. 메뉴 이름에 이 글자가 들어가면 돼요 '
                    '(카레 → 돼지고기 카레).</div>', unsafe_allow_html=True)
        st.checkbox("아이와 함께 먹어요 (맵지 않은 메뉴만)", key="w_mild", on_change=keep("mild"))
        if val("mild"):
            st.text_area("어린이집 식단표 (선택)", key="w_daycare", on_change=keep("daycare"), height=110, max_chars=4000,
                         placeholder="한 줄에 하루씩 날짜나 요일 + 점심 메뉴\n예) 12/8 닭죽, 배추된장국\n수 카레라이스 오이무침")
            st.markdown('<div class="mm-meta">식단표 사진은 휴대폰의 글자 인식으로 복사해 붙여 넣으면 돼요. '
                        '그날 점심과 같은 메뉴·같은 주재료(닭, 생선, 두부 …)를 저녁에서 피해요.</div>', unsafe_allow_html=True)
        reuse_label = "재료를 남기지 않게 짜 주세요" + (" (1인 가구 추천)" if ss.people == 1 else "")
        st.checkbox(reuse_label, key="w_reuse", on_change=keep("reuse"),
                    help="한 번 산 대파·두부 같은 재료를 여러 메뉴에 돌려 써서, 포장 단위로 남아 버리는 재료를 줄여요.")
        st.checkbox("다이어트 중이에요", key="w_diet", on_change=keep("diet"))
        st.checkbox("특정 재료를 제외할게요", key="w_useex", on_change=keep("useex"))
        if val("useex"):
            ss["w_exg"] = [n for n in ss.excluded if n in INGREDIENTS]
            st.multiselect("제외할 재료", options=sorted(n for n in INGREDIENTS if n != "쌀"), key="w_exg",
                           on_change=excluded_changed("w_exg"), placeholder="빼고 싶은 재료를 골라주세요")
        elif ss.excluded:
            st.markdown(f'<div class="mm-meta">제외 중인 재료: <b>{escape(", ".join(ss.excluded))}</b> · 저장된 제외 재료는 '
                        '항상 빼고 만들어요. 바꾸려면 위 체크를 켜거나 마이페이지 > 제외 재료 설정에서 고쳐 주세요.</div>',
                        unsafe_allow_html=True)
        st.checkbox("냉장고 재료를 활용할게요", key="w_usepantry", on_change=keep("usepantry"))
        if val("usepantry") and not store.list_pantry():
            st.markdown('<div class="mm-meta">마이페이지 > 보관 중인 재료 관리에서 집에 있는 재료를 먼저 골라 주세요.</div>',
                        unsafe_allow_html=True)

        # ---- AI 식단 추천 (끄면 기존 추천 엔진 그대로) ----
        for name in ("ai", "aiboth", "aiskip", "aimin", "aidiff"):
            preset(name)
        st.markdown('<div class="mm-h3"><span class="mm-aibadge">AI</span>AI 가 식단을 짜요</div>'
                    '<div class="mm-meta">메뉴·레시피·재료는 AI 가 새로 만들고, 재료량·장보기 금액·예산은 앱이 계산·검증해요.</div>',
                    unsafe_allow_html=True)
        if True:          # (예전 'AI 로 식단 짜기' 체크 자리: 이제 AI 옵션은 항상 보여요)
            ok, why = ai_client.available()
            if not ok:
                st.markdown(f'<div class="mm-aireport warn"><b>지금은 AI 를 쓸 수 없어요</b><span>{escape(why)} '
                            'AI 키를 설정한 뒤 앱을 다시 켜 주세요. (키 설정 방법은 README 의 \'AI 식단\' 부분)</span></div>',
                            unsafe_allow_html=True)
            days0 = meal_days()
            for m in MEALS:
                ss.setdefault("w_ai" + m, sorted(days0[m]))
            with st.expander("요일마다 다르게 정하기 (예: 평일은 저녁만, 주말은 아침·점심·저녁)"):
                for m in MEALS:
                    st.multiselect(f"{MEAL_KO[m]}을 집에서 먹는 요일", options=list(range(7)), format_func=lambda i: WD[i],
                                   key="w_ai" + m, on_change=keep("ai" + m), placeholder=f"{MEAL_KO[m]}은 안 짜요")
            span = [ss.v_start + timedelta(days=i) for i in range((ss.v_end - ss.v_start).days + 1)]
            opts = [d.isoformat() for d in span]
            # 이 날만 끼니 더하기: 평소엔 안 먹는 끼니를 특정 날짜에만 (예: 평일 저녁만인데 12/14 일요일 점심도)
            days_now = meal_days()
            extra_opts = [f"{x.isoformat()}|{m}" for x in span for m in MEALS if x.weekday() not in days_now[m]]
            ss["w_aiextra"] = [x for x in (ss.get("w_aiextra") or ss.get("v_aiextra") or []) if x in extra_opts]
            st.multiselect("이 날만 끼니 더하기 (예: 일요일 점심도 먹어요)", options=extra_opts, key="w_aiextra",
                           on_change=keep("aiextra"), placeholder="없으면 비워 두세요",
                           format_func=lambda x: f"{date.fromisoformat(x[:10]).month}/{date.fromisoformat(x[:10]).day}"
                                                 f"({WD[date.fromisoformat(x[:10]).weekday()]}) {MEAL_KO[x[11:]]}")
            ss["w_aiskip"] = [x for x in (ss.get("w_aiskip") or []) if x in opts]
            st.multiselect("외식하거나 건너뛸 날 (식단을 비워요)", options=opts, key="w_aiskip", on_change=keep("aiskip"),
                           format_func=lambda x: f"{date.fromisoformat(x).month}/{date.fromisoformat(x).day} "
                                                 f"{WD[date.fromisoformat(x).weekday()]}",
                           placeholder="없으면 비워 두세요")
            cnt = planned_meal_count(ss.v_start, ss.v_end)
            total_meals = sum(cnt.values())
            detail_txt = " · ".join(f"{MEAL_KO[m]} {n}" for m, n in cnt.items() if n)
            st.markdown(f'<div class="mm-hint">{ico("calendar", 20)}총 {total_meals}끼를 짜요'
                        f'{(" (" + detail_txt + ")") if detail_txt else ""}. 예산은 모든 끼니의 합계예요.</div>',
                        unsafe_allow_html=True)
            with st.container(horizontal=True, key="airow"):
                st.selectbox("조리 시간", list(AI_MIN), key="w_aimin", on_change=keep("aimin"))
                st.selectbox("난이도", list(AI_DIFF), key="w_aidiff", on_change=keep("aidiff"))
            st.markdown(f'<div class="mm-meta">모델 {escape(ai_client.model_name())} · 한 번 만들 때 보통 몇 원 수준이에요. '
                        '예산과 장보기 금액은 AI 가 아니라 앱이 가격표로 계산하고, 검증을 통과한 식단만 보여줘요.</div>',
                        unsafe_allow_html=True)

    # ---------------- 아래 버튼: 이전 / 다음 (마지막 단계는 식단 생성하기)
    with st.container(horizontal=True, key="gennav"):
        if step > 1:
            st.button("이전", key="gen_prev", on_click=gen_prev)
        if step < len(GEN_STEPS):
            st.button("다음", key="gen_next", type="primary", on_click=gen_next)
        else:
            st.button("식단 생성하기", key="gen", type="primary", on_click=generate_clicked)
    if ss.ai_job:
        run_ai_job()
    if ss.notice:
        notice(ss.notice, warn=True)
    failed_weeks_card()

elif page == "week":
    topbar("이번 주 식단", "home")
    ws = date.fromisoformat(ss.week_start)
    we = ws + timedelta(days=6)
    week_entries = store.entries_by_date(ws.isoformat(), we.isoformat())
    week_logs = svc_meal.logs_for([e["entry_id"] for es in week_entries.values() for e in es])
    with st.container(horizontal=True, key="weekhead"):
        st.button("이전 주", key="ic_prev", on_click=shift_week, args=(-1,), help="이전 주")
        st.markdown(f'<div class="mm-weeklabel">{ico("calendar", 20)}{range_label(ws, we)}</div>', unsafe_allow_html=True)
        st.button("다음 주", key="ic_next", on_click=shift_week, args=(1,), help="다음 주")
    if ss.ai_retry:
        run_ai_retry()
    if ss.get("retry_notice"):
        notice(ss.pop("retry_notice"), warn=True)
    failed_weeks_card()
    plan = ss.last_plan
    if plan and any(ws.isoformat() <= d["date"] <= we.isoformat() for w in plan["weeks"] for d in w["days"]):
        if ss.ai_report:                                              # AI 식단이면 검증 결과·비용
            st.markdown(ai_report_html(ss.ai_report), unsafe_allow_html=True)
        st.markdown(plan_cost_card(plan), unsafe_allow_html=True)    # 방금 만든 식단의 예상 식재료비
        plan_guides(plan, ws, we)                                   # 주별 예산표 + 이번 주 재료 보관법
    for i in range(7):
        d = ws + timedelta(days=i)
        es = week_entries.get(d.isoformat(), [])
        dt = f'<div class="dt"><b>{WD[d.weekday()]}</b><span>{d.month}.{d.day}</span>'
        if not es:
            st.markdown(f'<div class="mm-wrow empty">{dt}</div><div class="tx">식단이 없어요</div></div>', unsafe_allow_html=True)
            continue
        for e in es:
            main, side = entry_parts(e)
            extra = f'<span>{MEAL_KO[e["meal"]]}</span>' if len(es) > 1 else ""
            sub = f"<small>+ {escape(side)}</small>" if side else ""
            stt = svc_meal.status_of(week_logs.get(e["entry_id"]))
            if stt["code"] != "planned":
                sub += f'<small>{escape(stt["label"])}</small>'
            if any(m.get("ai") for m in e["menus"]):
                sub += '<small><span class="mm-aibadge">AI</span>AI 메뉴 포함</small>'
            with st.container(key=f"wrow_{dkey(e['date'])}_{e['meal']}"):
                st.markdown(f'<div class="mm-wrow">{dt}{extra}</div><div class="ph">{art.photo_html(main)}</div>'
                            f'<div class="tx">{escape(main)}{sub}</div></div>', unsafe_allow_html=True)
                st.button("자세히 보기", key=f"open_w{dkey(e['date'])}_{e['meal']}", on_click=open_detail, args=(e["date"], e["meal"]))
                like_button(f'{e["date"]}|{e["meal"]}', "like", main)
    if not week_entries:
        st.markdown('<div class="mm-meta" style="margin-top:8px">이 주에는 저장된 식단이 없어요. 식단 생성에서 기간을 정해 만들어 보세요.</div>',
                    unsafe_allow_html=True)
    st.markdown('<div style="height:8px"></div>', unsafe_allow_html=True)
    st.button("장보기 보기", key="soft_shop", on_click=go_shopping)

elif page == "detail":
    iso = ss.detail_date
    es = store.entries_by_date(iso, iso).get(iso, []) if iso else []
    d = date.fromisoformat(iso) if iso else today
    topbar(f"{WD[d.weekday()]}요일 {d.month}월 {d.day}일", "__detail__")
    if not es:
        notice("이 날짜에는 저장된 식단이 없어요.")
        st.button("식단 만들기", key="detail_gen", type="primary", on_click=go, args=("generate",))
    else:
        if len(es) > 1:   # 그 날 끼니가 여러 개면 고르는 알약 (아침·점심·저녁 중 있는 것만)
            labels = [MEAL_KO.get(x["meal"], x["meal"]) for x in es]
            ss["w_dmeal"] = MEAL_KO.get(ss.detail_meal) if MEAL_KO.get(ss.detail_meal) in labels else labels[0]
            st.segmented_control("끼니", labels, key="w_dmeal", on_change=set_detail_meal, label_visibility="collapsed")
        e = next((x for x in es if x["meal"] == ss.detail_meal), es[0])
        ss.detail_meal = e["meal"]
        names = [m["name"] for m in e["menus"]]
        main, _side = entry_parts(e)
        with st.container(key="dphoto"):
            st.markdown(f'<div class="mm-dphoto">{art.photo_html(main)}</div>', unsafe_allow_html=True)
            like_button(f'{e["date"]}|{e["meal"]}', "likep", main)
        # (2026-12-10) 메뉴가 하나면 난이도도 이 줄에 함께 (아래에 '약 25분'이 한 번 더 나오던 것 정리)
        ai_set = {m["name"] for m in e["menus"] if m.get("ai")}
        diff = (f'<span>난이도 {ui_meal.DIFF.get(recipe_store.menu_info(names[0], names[0] in ai_set)["difficulty"], "보통")}</span>'
                if len(names) == 1 else "")
        st.markdown(f'<div class="mm-dname">{escape(" + ".join(names))}</div>'
                    f'<div class="mm-dchips"><span>{ico("clock", 20)}약 {recipe_store.cook_minutes(names, ai_set)}분</span>'
                    f'<span>{ico("utensils", 20)}{e["people"]}인분</span>{diff}</div>', unsafe_allow_html=True)
        ui_meal.detail_body(H, e, names, main)
        ai_names = [m["name"] for m in e["menus"] if m.get("ai")]
        with st.expander("AI 로 메뉴 하나만 바꾸기"):
            if ai_names:
                st.markdown(f'<div class="mm-meta"><span class="mm-aibadge">AI</span>AI 가 만든 메뉴: {escape(", ".join(ai_names))}</div>',
                            unsafe_allow_html=True)
            swap_key = f"w_aiswap_{e['entry_id']}"
            st.selectbox("바꿀 메뉴", names, key=swap_key)
            st.button("이 메뉴만 다시 추천받기", key=f"aiswap_{e['entry_id']}", on_click=ai_swap_clicked,
                      args=(e["entry_id"], swap_key))
            st.markdown('<div class="mm-meta">같은 종류(주메뉴·국·반찬)의 다른 메뉴로 바꿔요. 다른 날 식단은 그대로예요.</div>',
                        unsafe_allow_html=True)
        st.markdown('<div style="height:10px"></div>', unsafe_allow_html=True)
        st.button("다른 메뉴 보기", key="soft_next", on_click=next_entry, args=(e["date"], e["meal"]))
        st.button("이 날 재료 가격 비교", key="soft_compare", on_click=compare_for_date, args=(e["date"],))

elif page == "shopping":                     # (2026-12-10) 예전 '구매 체크' 화면은 장보기 탭 체크리스트로 합쳤어요
    ui_shop.page_shop_list(H)

elif page == "compare":
    topbar("가격 비교", "shopping")
    if ss.compare_date:
        day_entries = store.entries_by_date(ss.compare_date, ss.compare_date).get(ss.compare_date, [])
        agg = {}
        for e in day_entries:
            for ing in e["ingredients"]:
                agg[ing["name"]] = agg.get(ing["name"], 0) + ing["need"]
        items = [{"name": n, "need": q, "unit": INGREDIENTS[n][0]} for n, q in agg.items() if n in INGREDIENTS]
        if items:
            render_compare(items, date_label(ss.compare_date))
        else:
            notice("이 날짜에는 저장된 식단이 없어요.")
    else:
        plan = current_plan()
        if not plan:
            notice("식단을 먼저 만들면 재료 상품을 비교할 수 있어요.")
            st.button("식단 만들러 가기", key="cmp_go", type="primary", on_click=go, args=("generate",))
        else:
            weeks = plan["weeks"]
            idx = min(ss.compare_week, len(weeks) - 1)
            if len(weeks) > 1:
                with st.container(horizontal=True, key="weekpills"):
                    for i, w in enumerate(weeks):
                        st.button(f'{w["index"]}주 차', key=f"cmpw_{i}", on_click=set_compare_week, args=(i,),
                                  type="primary" if i == idx else "secondary")
            week = weeks[idx]
            items = [{"name": i["name"], "need": i.get("need", 0), "unit": i.get("unit", "")} for i in week["shopping"]]
            render_compare(items, f'{plan["title"]} · {week["range"]}')

elif page == "mypage":
    stats = store.month_stats(today.year, today.month)
    st.markdown(f'<div class="mm-mybanner">{mascot(124)}<div class="tx">모먹지와 함께하는<br>맛있는 하루! {ico("heart", 20)}</div></div>'
                '<div class="mm-stats">'
                f'<div>{ico("calendar", 26)}<span><small>이번 달 식단 수</small><b>{stats["count"]}회</b></span></div>'
                f'<div class="sv">{ico("won", 26)}<span><small>예상 절약 금액</small><b>약 {won(round(stats["saved"], -2))}</b></span></div></div>'
                f'<div class="mm-statnote">외식 1끼(1인) {won(store.EATOUT_PER_MEAL)} 기준으로 계산한 예상 금액이에요.</div>',
                unsafe_allow_html=True)
    with st.container(key="mylist"):
        st.button("식단 달력", key="my_calendar", on_click=go, args=("calendar",))
        st.button("식단 기록", key="my_history", on_click=go, args=("history",))
        st.button("냉장고 관리", key="my_pantry", on_click=go, args=("pantry",))
        st.button("냉장고 털기", key="my_cook", on_click=go, args=("cook",))
        st.button("가계부", key="my_stats", on_click=go, args=("stats",))
        st.button("남은 음식", key="my_left", on_click=go, args=("leftover",))
        st.button("취향 설정", key="my_prefs", on_click=go, args=("prefs",))
        st.button("제외 재료 설정", key="my_exclude", on_click=go, args=("exclude",))
        st.button("데이터 백업·복원·초기화", key="my_backup", on_click=go, args=("backup",))
        st.button("테마", key="my_theme", on_click=go, args=("theme",))
        st.button("알림 설정", key="my_alerts", on_click=set_toast, args=("알림은 앱으로 배포한 뒤에 쓸 수 있어요.",))
        st.button("앱 정보", key="my_info", on_click=go, args=("info",))

elif page == "info":
    topbar("앱 정보", "mypage")
    import config as _config
    cfg_db = _config.load()
    active = products.build_providers(get_config())
    src = ", ".join(p.label for p in active) if active else "예시 데이터 (API 키 없음)"
    kind = "Microsoft Access" if cfg_db.backend == "access" else "SQLite (테스트용)"
    st.markdown(
        '<div class="mm-notice">모먹지? v0.6</div>'
        f'<div class="mm-notice">상품 비교 데이터: {escape(src)}</div>'
        f'<div class="mm-notice">데이터베이스: {escape(kind)} · {escape(str(cfg_db.db_path))}</div>'
        '<div class="mm-notice">식단 기록, 달력, 냉장고, 장보기·구매, 식사 기록, 취향, 설정은 모두 이 데이터베이스 파일에 저장돼요.</div>'
        '<div class="mm-meta">재료비는 대략적인 추정치예요. 실제 가격은 장보기 화면에서 직접 입력하고, 가격 비교에서 확인해 주세요.</div>',
        unsafe_allow_html=True)
    if store.STARTUP.get("legacy"):
        st.markdown(f'<div class="mm-meta">이전 버전 데이터를 가져왔어요: {escape(str(store.STARTUP["legacy"]))}</div>', unsafe_allow_html=True)

elif page == "calendar":
    topbar("식단 달력", "mypage")
    cal_info = month_calendar()

elif page == "history":
    topbar("식단 기록", "mypage")
    rows = store.list_history()
    alive = store.plan_ids_with_entries()
    hidden = [r for r in rows if r["id"] not in alive]   # 같은 기간을 다시 만들어 끼니가 모두 새 식단표로 옮겨진 예전 식단표
    rows = [r for r in rows if r["id"] in alive]          # (지우지 않고 화면에서만 숨겨요)
    if not rows:
        notice("아직 만든 식단이 없어요.")
        st.button("식단 만들러 가기", key="hist_go", type="primary", on_click=go, args=("generate",))
    owned = set(store.list_pantry())
    for r in rows:
        p = r["plan"]
        with st.expander(f'{p["title"]} · {p["meal_label"]} {plan_meal_count(p)}끼 · {p["people"]}명 · 장보기 {won(p["total"])}'):
            render_plan(p, str(r["id"]), owned)
    if hidden:
        st.caption(f"같은 기간을 다시 만들어 끼니가 남지 않은 예전 식단표 {len(hidden)}개는 숨겼어요. (지우지는 않았어요)")

elif page == "pantry":
    ui_fridge.page_fridge(H)

elif page == "cook":
    ui_fridge.page_cook(H)

elif page == "stats":
    ui_stats.page_stats(H)

elif page == "shoplist":
    ui_shop.page_shop_list(H)

elif page == "leftover":
    ui_misc.page_leftover(H)

elif page == "prefs":
    ui_misc.page_prefs(H)

elif page == "backup":
    ui_misc.page_backup(H)

elif page == "theme":
    topbar("테마", "mypage")
    st.markdown('<div class="mm-h3">화면 모드</div>', unsafe_allow_html=True)
    with st.container(key="themelist_mode"):
        for mode, label in MODE_LABEL.items():
            st.button(label, key=f"tmode_{mode}", on_click=set_mode, args=(mode,))
    st.markdown('<div class="mm-cap">시스템 설정 모드는 휴대폰·컴퓨터의 라이트/다크 설정을 그대로 따라가요.</div>',
                unsafe_allow_html=True)
    st.markdown('<div class="mm-h3">테마 색</div>', unsafe_allow_html=True)
    with st.container(key="themelist_color"):
        for tid, t in styles.THEMES.items():
            st.button(t["label"], key=f"tcolor_{tid}", on_click=set_theme, args=(tid,))

elif page == "exclude":
    topbar("제외 재료 설정", "mypage")
    st.markdown('<div class="mm-sub">고른 재료가 들어간 메뉴는 식단에서 빠져요.</div>', unsafe_allow_html=True)
    ss["w_ex2"] = [n for n in ss.excluded if n in INGREDIENTS]
    st.multiselect("제외할 재료", options=sorted(n for n in INGREDIENTS if n != "쌀"), key="w_ex2",
                   on_change=excluded_changed("w_ex2"), placeholder="빼고 싶은 재료를 골라주세요")
    st.markdown('<div class="mm-meta">바꾸면 바로 저장돼요. 식단 생성·AI 메뉴 추천·냉장고 털기에 항상 적용돼요. 메뉴 이름에 들어간 것(김치볶음밥)이나 다른 이름(묵은지)도 빼요.</div>',
                unsafe_allow_html=True)


save_to_url()   # 이번에 그린 화면을 주소에 적어 둬요 (새로고침하면 이 화면으로 다시 와요)

# ------------------------------------------------------------------ 화면에 고정되는 것들 (맨 아래에 둬야 레이아웃이 밀리지 않아요)
if ss.page not in NO_NAV_PAGES:
    ss["bottomnav"] = PAGE_TO_NAV.get(ss.page)   # 현재 페이지에 맞는 항목이 항상 선택된 상태가 되도록 먼저 맞춰 둠
    st.segmented_control("하단 메뉴", NAV_OPTIONS, key="bottomnav", on_change=nav_changed,
                         label_visibility="collapsed", width="stretch")

if ss.sheet_date and ss.page in ("calendar", "home"):  # 날짜를 누르면 아래에서 올라오는 창
    iso = ss.sheet_date
    day_entries = store.entries_by_date(iso, iso).get(iso, [])
    day_logs = svc_meal.logs_for([e["entry_id"] for e in day_entries])
    st.button("창 닫기", key="sheetscrim", on_click=close_sheet)
    with st.container(key="daysheet"):
        count_txt = f"등록된 식단 {len(day_entries)}끼" if day_entries else "등록된 식단이 없어요"
        with st.container(horizontal=True, key="sheethead"):   # 날짜와 X 버튼은 항상 같은 줄, 스크롤되지 않음
            st.markdown(f'<div><div class="mm-sheet-date">{date_label(iso)}</div><div class="mm-sheet-sub">{count_txt}</div></div>',
                        unsafe_allow_html=True)
            st.button("닫기", key="ic_sheetclose", on_click=close_sheet, help="닫기")
        with st.container(key="sheetbody"):                     # 이 안쪽만 스크롤됨
            if not day_entries:
                notice("이 날은 식단이 없어요. 이 날부터 식단을 만들 수 있어요.")
                st.button("이 날부터 식단 만들기", key="sheet_gen", type="primary", on_click=gen_from_date, args=(iso,))
            for e in day_entries:
                menus = "".join(
                    f'<div class="mn">{art.plate_img(m["name"], 44)}<div><div style="font-size:11px;color:var(--muted)">{ROLE_LABEL.get(m["role"], "")}</div>'
                    f'{escape(m["name"])}</div></div>' for m in e["menus"])
                ings = "".join(f'<span class="mm-ing">{escape(i["name"])}<i>{escape(i["qty"])}</i></span>' for i in e["ingredients"])
                stt = svc_meal.status_of(day_logs.get(e["entry_id"]))
                stt_html = ui_common.badge(ui_meal.STATUS_BADGE.get(stt["code"], "none"), stt["label"], 12)
                st.markdown(f'<div class="mm-mealcard"><div class="hd"><b>{MEAL_KO[e["meal"]]} · {e["people"]}명</b>'
                            f'{stt_html}<span>재료비 약 {won(e["cost"])}</span></div>{menus}'
                            f'<div style="font-size:12px;font-weight:700;color:var(--muted);margin-top:10px">필요한 재료</div>'
                            f'<div class="mm-ings">{ings}</div></div>', unsafe_allow_html=True)
                st.button(f"{MEAL_KO[e['meal']]} 요리 순서 보기", key=f"recipe_{e['meal']}", on_click=open_detail, args=(e["date"], e["meal"]))
            if day_entries:
                st.button("이 날 재료 상품 비교", key="sheet_compare", type="primary", on_click=compare_for_date, args=(iso,))

apply_css(cal_info)

if ss.toast:
    st.toast(ss.toast)
    ss.toast = ""
ss.pop_key = None  # 애니메이션은 클릭 직후 한 번만
db.end_run()
