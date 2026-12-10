"""모먹지? 식단 상세 화면 (v0.6): 레시피 + 인원별 재료 + 실천 기록 + 남은 음식

기존 화면(사진, 좋아요, 약 n분, 요리 순서, 필요한 재료, 재료 가격 비교)은 그대로 두고 아래 내용을 더했어요.
- 메뉴별 한 줄 설명, 난이도, 자세한 요리 순서(양념 양 포함), 팁
- 인원 수를 바꾸면 재료 수량과 재료비를 다시 계산 (보기용이라 저장된 식단은 바뀌지 않아요) + 냉장고 보유 표시
- 실천 기록: 조리 완료 / 식사 완료 / 집밥·외식·배달·결식 / 실제 먹은 메뉴 / 실제 금액 / 메모
  (계획은 meal_entry, 실제는 meal_log 에 따로 저장돼요. 조리 완료를 체크하면 냉장고 재료가 자동으로 줄어요.)
- 남은 음식 등록과, 이 끼니에 연결된 남은 음식
위젯 key 는 dt_ 로 시작해요.
"""

import datetime as dt
from html import escape

import streamlit as st

import recipe_store
import recipes
import svc_fridge as fridge
import svc_left
import svc_meal
import units
from ui_common import badge, flash, fnum, run, show_flash, video_link, won

ss = st.session_state
DIFF = {1: "쉬움", 2: "보통", 3: "어려움"}
KIND_OPTIONS = ["집밥", "외식", "배달", "결식"]
KIND_CODE = {"집밥": "home", "외식": "eatout", "배달": "delivery", "결식": "skipped"}
KIND_LABEL = {v: k for k, v in KIND_CODE.items()}
STATUS_BADGE = {"planned": "none", "cooked": "soon", "eaten": "done", "eatout": "ok", "delivery": "ok", "skipped": "expired"}


def _dirty() -> None:
    """재고가 바뀌었으니 장보기 목록과 '빠르게 고르기' 선택값을 다음에 새로 맞추게 한다"""
    ss.pop("shop_sync_flag", None)
    ss.pop("fr_quick", None)


# ------------------------------------------------------------------ 실천 기록 콜백 (on_change 는 인자를 못 받는 경우가 있어서 함수를 만들어 넘겨요)
def _save(entry_id: int, **kwargs) -> None:
    ok, res = run(svc_meal.set_log, entry_id, **kwargs)
    if ok:
        for n in res["notices"]:
            flash(n, True)
        _dirty()


def cooked_cb(entry_id: int):
    def _cb():
        _save(entry_id, cooked=bool(ss.get(f"dt_cooked_{entry_id}")))
    return _cb


def eaten_cb(entry_id: int):
    def _cb():
        _save(entry_id, eaten=bool(ss.get(f"dt_eaten_{entry_id}")))
    return _cb


def kind_cb(entry_id: int):
    def _cb():
        label = ss.get(f"dt_kind_{entry_id}")
        if label in KIND_CODE:
            _save(entry_id, kind=KIND_CODE[label])
    return _cb


def detail_save(entry_id: int) -> None:
    cost_txt = (ss.get(f"dt_cost_{entry_id}") or "").replace(",", "").replace("원", "").strip()
    ok, res = run(svc_meal.set_log, entry_id, actual_menu=ss.get(f"dt_menu_{entry_id}") or "", actual_cost=cost_txt,
                  note=ss.get(f"dt_note_{entry_id}") or "")
    if ok:
        for n in res["notices"]:
            flash(n, True)
        flash("실천 기록을 저장했어요.")
        _dirty()


# ------------------------------------------------------------------ 남은 음식 콜백
def left_register(entry_id: int, default_name: str) -> None:
    name = (ss.get(f"dt_ln_{entry_id}") or default_name).strip()
    eat_by = ss.get(f"dt_lb_{entry_id}") if ss.get(f"dt_lbuse_{entry_id}") else None
    run(svc_left.register, name, ss.get(f"dt_lq_{entry_id}") or 1, ss.get(f"dt_lu_{entry_id}") or "인분",
        None, eat_by.isoformat() if eat_by else None, entry_id, ok=f"{name} 을(를) 남은 음식으로 등록했어요.")


def left_assign(left_id: int, entry_id: int) -> None:
    ok, _ = run(svc_left.assign, left_id, entry_id, ok="이 끼니에 연결했어요.")
    if ok:
        _dirty()


def left_unassign(left_id: int) -> None:
    run(svc_left.unassign, left_id, ok="연결을 풀었어요.")


# ------------------------------------------------------------------ 화면 조각
def _stock_badge(need: float, unit: str, hold: dict) -> str:
    have = 0.0
    for n_unit, qty in hold.items():
        v = units.convert(qty, n_unit, unit)
        if v is not None:
            have += v
    if have + units.EPS >= need:
        return badge("ok", "냉장고에 있어요", 12)
    if have > units.EPS:
        return badge("soon", f"{fnum(units.q(need - have))}{unit} 부족", 12)
    return badge("none", "냉장고에 없어요", 12)


def _ing_rows(items: list) -> str:
    stock = {}
    for h in fridge.holdings():
        stock.setdefault(h["name"], {})[h["unit"]] = h["qty"]
    rows = ""
    for i in items:
        tag = '<span class="mm-cap">기본 재료</span>' if i["name"] == "쌀" else _stock_badge(i["need"], i["unit"], stock.get(i["name"], {}))
        rows += f'<div class="rowt"><span>{escape(i["name"])} <small style="color:var(--muted)">{escape(i["qty"])}</small></span>{tag}</div>'
    return f'<div class="mm-card">{rows}</div>'


def practice_card(e: dict) -> None:
    """식사 기록 카드: 계획과 실제를 따로 보여주고, 체크하는 즉시 저장해요"""
    eid = e["entry_id"]
    log = svc_meal.get(eid)
    stt = svc_meal.status_of(log)
    cmp_ = svc_meal.compare(eid)
    kind = (log or {}).get("kind", "home")
    st.markdown('<div class="mm-h3">식사 기록</div>', unsafe_allow_html=True)
    st.markdown(f'<div class="mm-chipsrow">{badge(STATUS_BADGE.get(stt["code"], "none"), stt["label"])}</div>', unsafe_allow_html=True)
    # 체크 상태는 저장된 기록에서 매번 맞춰요 (직접 입력 중인 글자 칸은 건드리지 않아요)
    ss[f"dt_kind_{eid}"] = KIND_LABEL[kind]
    ss[f"dt_cooked_{eid}"] = bool((log or {}).get("cooked"))
    ss[f"dt_eaten_{eid}"] = bool((log or {}).get("eaten"))
    st.segmented_control("먹은 방법", KIND_OPTIONS, key=f"dt_kind_{eid}", on_change=kind_cb(eid), label_visibility="collapsed")
    if kind == "home":
        st.checkbox("조리 완료 (체크하면 냉장고 재료가 줄어요)", key=f"dt_cooked_{eid}", on_change=cooked_cb(eid))
        st.checkbox("식사 완료", key=f"dt_eaten_{eid}", on_change=eaten_cb(eid))
    elif kind in ("eatout", "delivery"):
        st.markdown(f'<div class="mm-cap">{KIND_LABEL[kind]}으로 기록했어요. 냉장고 재료는 줄지 않고, 금액은 지출에 들어가요.</div>', unsafe_allow_html=True)
    else:
        st.markdown('<div class="mm-cap">이 끼니는 먹지 않았어요. 냉장고 재료는 그대로예요.</div>', unsafe_allow_html=True)

    ss.setdefault(f"dt_menu_{eid}", (log or {}).get("actual_menu") or "")
    ss.setdefault(f"dt_cost_{eid}", "" if (log or {}).get("actual_cost") is None else str((log or {}).get("actual_cost")))
    ss.setdefault(f"dt_note_{eid}", (log or {}).get("note_text") or "")
    if kind == "home":
        st.text_input("실제로 먹은 메뉴 (계획과 다르면 쉼표로 적어요)", key=f"dt_menu_{eid}", placeholder="예) 계란볶음밥, 계란국", max_chars=100)
        st.markdown('<div class="mm-cap">모먹지 메뉴 이름이면 그 재료만큼 냉장고에서 줄어요. 없는 이름이면 재료는 줄이지 않아요.</div>', unsafe_allow_html=True)
    else:
        st.text_input("먹은 곳·메뉴 (선택)", key=f"dt_menu_{eid}", max_chars=100)
    if kind != "skipped":
        label = "실제 들어간 금액 (비워 두면 재료 원가로 자동 계산)" if kind == "home" else "실제 금액 (원)"
        st.text_input(label, key=f"dt_cost_{eid}", placeholder="예) 12000", max_chars=12)
    st.text_input("메모 (선택)", key=f"dt_note_{eid}", max_chars=200)
    st.button("기록 저장", key=f"dt_save_{eid}", type="primary", on_click=detail_save, args=(eid,))

    plan_txt = ", ".join(cmp_.get("planned_menus", []))
    act = cmp_.get("actual_menu") or "계획과 같음"
    cost = cmp_.get("actual_cost")
    st.markdown(
        '<div class="mm-card"><div class="hd"><b>계획 vs 실제</b></div>'
        f'<div class="rowt"><span>계획 메뉴</span><span>{escape(plan_txt)}</span></div>'
        f'<div class="rowt"><span>실제 메뉴</span><span>{escape(act)}</span></div>'
        f'<div class="rowt"><span>계획 재료비</span><span>{won(cmp_.get("planned_cost", 0))}</span></div>'
        f'<div class="rowt"><span>실제 금액</span><span>{won(cost) if cost is not None else "기록 없음"}</span></div></div>',
        unsafe_allow_html=True)


def leftover_card(e: dict, default_name: str) -> None:
    eid = e["entry_id"]
    links = svc_left.links_for_entry(eid)
    st.markdown('<div class="mm-h3">남은 음식</div>', unsafe_allow_html=True)
    for r in links["eaten_here"]:
        st.markdown(f'<div class="mm-shoprow"><div class="t"><b>{escape(r["item_name"])}</b><small>이 끼니에서 먹기로 했어요</small></div></div>',
                    unsafe_allow_html=True)
        if r["state"] == "planned":
            st.button("연결 풀기", key=f"dt_unas_{r['left_id']}", on_click=left_unassign, args=(r["left_id"],))
    for r in links["made"]:
        label = {"open": "보관 중", "planned": "다음 끼니 연결됨", "used": "먹었어요", "discarded": "버렸어요"}.get(r["state"], r["state"])
        st.markdown(f'<div class="mm-shoprow"><div class="t"><b>{escape(r["item_name"])} {fnum(r["qty"])}{escape(r["unit"])}</b>'
                    f'<small>{label} · 권장 소비 {escape(r["eat_by"])}</small></div></div>', unsafe_allow_html=True)
    usable = [r for r in svc_left.list_items(("open",)) if r["source_entry_id"] != eid and r["eat_by"] >= e["date"]]
    if usable:
        st.markdown('<div class="mm-cap">보관 중인 남은 음식을 이 끼니에서 먹을 수 있어요.</div>', unsafe_allow_html=True)
        for r in usable[:4]:
            st.button(f'{r["item_name"]} {fnum(r["qty"])}{r["unit"]} 이 끼니에 연결', key=f"dt_as_{r['left_id']}",
                      on_click=left_assign, args=(r["left_id"], eid))
    with st.expander("남은 음식 등록하기"):
        ss.setdefault(f"dt_ln_{eid}", default_name)
        ss.setdefault(f"dt_lq_{eid}", 1.0)
        ss.setdefault(f"dt_lu_{eid}", "인분")
        ss.setdefault(f"dt_lbuse_{eid}", False)
        ss.setdefault(f"dt_lb_{eid}", dt.date.today() + dt.timedelta(days=3))
        st.text_input("이름", key=f"dt_ln_{eid}", max_chars=60)
        with st.container(horizontal=True, key=f"dt_lrow_{eid}"):
            st.number_input("수량", min_value=0.0, step=1.0, key=f"dt_lq_{eid}", format="%g")
            st.selectbox("단위", ["인분", "개", "g", "ml", "팩"], key=f"dt_lu_{eid}")
        st.checkbox("소비 기한을 직접 정할게요 (안 하면 음식 종류로 짐작해요)", key=f"dt_lbuse_{eid}")
        if ss.get(f"dt_lbuse_{eid}"):
            st.date_input("소비 기한", key=f"dt_lb_{eid}", format="YYYY/MM/DD")
        st.button("남은 음식으로 등록", key=f"dt_lreg_{eid}", type="primary", on_click=left_register, args=(eid, default_name))


# ------------------------------------------------------------------ 상세 화면 본문 (사진·이름·좋아요는 app.py 가 그대로 그려요)
def detail_body(H, e: dict, names: list, main: str) -> None:
    eid = e["entry_id"]
    show_flash(H)
    ai_names = {m["name"] for m in e.get("menus", []) if m.get("ai")}
    for name in names:
        info = recipe_store.menu_info(name, name in ai_names)
        if len(names) > 1:
            st.markdown(f'<div class="mm-stepgroup">{escape(name)}</div>', unsafe_allow_html=True)
        if info["summary"]:
            st.markdown(f'<div class="mm-sub" style="margin-bottom:4px">{escape(info["summary"])}</div>', unsafe_allow_html=True)
        if len(names) > 1:   # 메뉴가 하나면 시간·난이도는 이름 아래 줄에 이미 있어요 (2026-12-10)
            st.markdown(f'<div class="mm-dchips"><span>{H.ico("clock", 18)}약 {info["minutes"]}분</span>'
                        f'<span>난이도 {DIFF.get(info["difficulty"], "보통")}</span></div>', unsafe_allow_html=True)
    st.markdown('<div class="mm-h3">이렇게 만들어보세요!</div>', unsafe_allow_html=True)
    for name in names:
        info = recipe_store.menu_info(name, name in ai_names)
        if len(names) > 1:
            st.markdown(f'<div class="mm-stepgroup">{escape(name)}</div>', unsafe_allow_html=True)
        st.markdown("".join(f'<div class="mm-step"><span class="n">{i}</span><span>{escape(t)}</span></div>'
                            for i, t in enumerate(info["steps"], start=1)), unsafe_allow_html=True)
        st.markdown(video_link(name), unsafe_allow_html=True)
        if info["tip"]:
            st.markdown(f'<div class="mm-tip">{H.ico("lightbulb", 18)}{escape(info["tip"])}</div>', unsafe_allow_html=True)
        extra = []
        if info.get("storage"):
            extra.append(f"보관: {info['storage']}")
        if info.get("substitutes"):
            extra.append("대체 재료: " + ", ".join(info["substitutes"]))
        if extra:
            st.markdown(f'<div class="mm-meta">{escape(" · ".join(extra))}</div>', unsafe_allow_html=True)
    st.markdown('<div class="mm-cap">양념 양은 2인분 기준이에요. 처음엔 적게 넣고 맛을 보며 맞춰 보세요.</div>', unsafe_allow_html=True)

    # 인원별 재료 (보기용: 저장된 식단은 바뀌지 않아요)
    st.markdown('<div class="mm-h3">필요한 재료</div>', unsafe_allow_html=True)
    key = f"dt_people_{eid}"
    opts = ["1명", "2명", "3명", "4명", "6명"]
    cur = f'{e["people"]}명'
    ss.setdefault(key, cur if cur in opts else "2명")
    st.segmented_control("인원", opts, key=key, label_visibility="collapsed")
    n = int(ss[key][0]) if ss.get(key) else e["people"]
    items, cost = svc_meal.scaled_ingredients(e, n)
    st.markdown(_ing_rows(items), unsafe_allow_html=True)
    note = "" if n == e["people"] else f' (식단에 저장된 인원은 {e["people"]}명이에요. 이 화면은 보기용이에요.)'
    st.markdown(f'<div class="mm-meta">{n}인분 재료비 약 {won(cost)} · 기본 양념은 집에 있다고 가정했어요.{note}</div>', unsafe_allow_html=True)
    if e.get("leftovers"):
        H.notice("이 끼니에는 남은 음식(" + ", ".join(x["name"] for x in e["leftovers"]) + ")이 연결되어 있어요.")

    practice_card(e)
    leftover_card(e, main)
