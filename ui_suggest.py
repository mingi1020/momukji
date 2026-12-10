"""모먹지? 화면: AI 메뉴 추천 카드 (홈 '이번 건 어때요?', 냉장고 털기, 남은 음식 활용) — v1, 4단계

- AI 는 버튼을 눌렀을 때만 불러요. 결과는 화면 상태(session_state)에 두어서 다시 그려도 다시 부르지 않아요.
- 카드의 재고·부족 재료·살 양(포장 단위)·비용은 svc_cook.evaluate 가 계산한 값이에요. 가격 옆에 출처(실제 수집/추정)를 붙여요.
위젯 key 는 sg_ 로 시작해요.
"""

import datetime as dt
from html import escape

import streamlit as st

import ai_client
import ai_suggest
import svc_cook
from ui_common import badge, flash, fnum, run, video_link, won

ss = st.session_state
ROLE_KO = {"one": "한 그릇", "main": "메인", "soup": "국·찌개", "side": "반찬"}
DIFF_KO = {1: "쉬움", 2: "보통", 3: "어려움"}
SPINNER = {"home": "AI 가 냉장고와 취향을 보고 메뉴를 고르는 중이에요…",
           "cook": "AI 가 냉장고 재료로 만들 메뉴를 찾는 중이에요… (30초~1분)",
           "left": "AI 가 남은 음식 활용법을 찾는 중이에요…"}


# ---------------------------------------------------------------- 버튼 -> 실행
def request(kind: str, fresh: bool = False) -> None:
    """버튼 콜백: 다음 화면 그리기에서 AI 를 불러요 (콜백 안에서 오래 기다리지 않게)"""
    ss["sg_job"] = (kind, fresh)


def result(kind: str):
    return ss.get(f"sg_res_{kind}")


def error(kind: str):
    return ss.get(f"sg_err_{kind}")


def clear(kind: str) -> None:
    ss.pop(f"sg_res_{kind}", None)
    ss.pop(f"sg_err_{kind}", None)


def run_pending(kind: str, people: int, left_items=None) -> None:
    """이 화면의 AI 요청이 걸려 있으면 실행한다 (성공하면 결과, 실패하면 안내 문구를 남겨요)"""
    job = ss.get("sg_job")
    if not job or job[0] != kind:
        return
    ss["sg_job"] = None
    _k, fresh = job
    excluded = tuple(ss.get("excluded") or ())
    mild = bool(ss.get("v_mild"))
    with st.spinner(SPINNER[kind]):
        try:
            if kind == "left":
                res = ai_suggest.suggest_leftovers(left_items or [], people, excluded, mild, use_cache=not fresh)
            else:
                res = ai_suggest.suggest_menus(kind, people, excluded, mild, use_cache=not fresh)
        except (ai_suggest.SuggestError, ValueError) as e:
            ss[f"sg_err_{kind}"] = str(e)
            return
    ss[f"sg_err_{kind}"] = None
    ss[f"sg_res_{kind}"] = dict(res, people=people, at=dt.datetime.now().strftime("%H:%M"))


def unavailable_text() -> str:
    ok, why = ai_client.available()
    return "" if ok else why


# ---------------------------------------------------------------- 카드
def _price_tag(src: str) -> str:
    return f'<span class="mm-ptag {src}">{escape(svc_cook.PRICE_LABEL.get(src, src))}</span>'


def calc_lines(calc: dict) -> str:
    """재고 사용·부족 재료(포장 단위 구매량·비용·가격 출처)·추가 구매 합계 HTML"""
    uses = ", ".join(f'{escape(u["name"])} {fnum(u["need"])}{escape(u["unit"])}' + (" (임박)" if u["expiring"] else "")
                     for u in calc["uses"]) or "없음"
    html = f'<div class="line"><em>냉장고 재료 사용</em> {uses}</div>'
    if calc["missing"]:
        rows = []
        for m in calc["missing"]:
            if m["subs"]:
                rows.append(f'{escape(m["name"])} {fnum(m["short"])}{escape(m["unit"])} 부족 → '
                            f'가진 {escape(m["subs"][0]["name"])}(으)로 대신')
            else:
                rows.append(f'{escape(m["name"])} {fnum(m["short"])}{escape(m["unit"])} 부족 → '
                            f'{m["packs"]}포장({fnum(m["buy_qty"])}{escape(m["unit"])}) 구매 {won(m["cost"])} '
                            f'{_price_tag(m["price_source"])}')
        html += f'<div class="line miss">{"<br>".join(rows)}</div>'
    if calc["buy_cost"]:
        html += f'<div class="line"><em>추가 구매 예상</em> {won(calc["buy_cost"])}</div>'
    else:
        html += '<div class="line"><em>지금 있는 재료로 바로 만들 수 있어요</em></div>'
    return html


def menu_card(H, it: dict) -> str:
    md, calc = it["menu"], it["calc"]
    info = md["info"]
    head = badge("ok", "바로 가능") if calc["can_make_now"] else badge("soon", "조금 사면 가능")
    exp = "".join(badge("soon", f"{n} 임박") for n in calc["expiring_used"][:3])
    pct = round(calc["usage"] * 100)
    return (f'<div class="mm-reco"><div class="hd"><div class="ph">{H.art.photo_html(md["name"])}</div>'
            f'<div><b><span class="mm-aibadge">AI</span>{escape(md["name"])}</b>'
            f'<span>{ROLE_KO.get(md["role"], "")} · 약 {info["minutes"]}분 · 난이도 {DIFF_KO.get(info["difficulty"], "")}</span></div>'
            f'<div class="pct">{pct}%</div></div>'
            f'<div class="mm-meter"><i style="width:{pct}%"></i></div>'
            + (f'<div class="line"><em>추천 이유</em> {escape(it["reason"])}</div>' if it.get("reason") else "")
            + calc_lines(calc) + f'<div class="mm-chipsrow">{head}{exp}</div></div>')


def recipe_box(md: dict) -> None:
    info = md["info"]
    if info.get("summary"):
        st.markdown(f'<div class="mm-sub">{escape(info["summary"])}</div>', unsafe_allow_html=True)
    st.markdown("".join(f'<div class="mm-step"><span class="n">{n}</span><span>{escape(t)}</span></div>'
                        for n, t in enumerate(info.get("steps", []), start=1)), unsafe_allow_html=True)
    meta = []
    if info.get("storage"):
        meta.append(f"보관: {info['storage']}")
    if info.get("substitutes"):
        meta.append("대체 재료: " + ", ".join(info["substitutes"]))
    if meta:
        st.markdown(f'<div class="mm-meta">{escape(" · ".join(meta))}</div>', unsafe_allow_html=True)
    st.markdown(video_link(md["name"]), unsafe_allow_html=True)


def find_menu(kind: str, name: str):
    res = result(kind) or {}
    return next((it["menu"] for it in res.get("items", []) if it["menu"]["name"] == name), None)


def add_menu(kind: str, name: str, entry_id=None, day_iso=None, meal="dinner", people=2, ok=None):
    md = find_menu(kind, name)
    if md is None:
        flash("추천 결과가 바뀌었어요. 다시 추천을 받아 주세요.", True)
        return False, None
    return run(ai_suggest.add_to_plan, md, entry_id, day_iso, meal, people, ok=ok)


def usage_text(res: dict) -> str:
    u = res.get("usage") or {}
    if res.get("cached"):
        return f'{res.get("at", "")} · 오늘 받은 추천을 다시 보여 드려요 (요금 없음)'
    if u.get("cost_usd") is not None and u.get("model"):
        return f'{res.get("at", "")} · {u["model"]} · AI 사용료 약 ${u["cost_usd"]:.3f}'
    return res.get("at", "")
