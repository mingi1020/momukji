"""모먹지? 장보기 화면 (2026-12-10 체크리스트 한 화면)

- 하단 '장보기' 탭을 누르면 이 화면 하나만 나와요. 더 들어가는 화면이 없어요.
- 앞으로 7·14·31일 동안 조리 전인 끼니의 재료에서 냉장고에 있는 만큼을 빼고, 모자란 것만 줄로 보여줘요.
- 줄 왼쪽(체크박스·이름)을 누르면 체크 = 예상 가격으로 가계부에 적고 + 산 양을 냉장고에 넣어요. 다시 누르면 되돌려요.
- 오른쪽(가격·⌄)을 누르면 수량·용도·구매 링크가 펼쳐져요.
- 가격 입력 칸은 없어요. 다 사고 나서 영수증 사진을 찍으면 실제 금액으로 고쳐요(선택).
- 위젯 key 는 sl_ 로 시작해요.
"""

import datetime as dt
from html import escape

import streamlit as st

import icons
import menu_data
import products
import svc_shop
import units
from ui_common import fnum, flash, nodata, run, show_flash, value_table, won

ss = st.session_state

SHOP_RANGES = {"앞으로 7일": 7, "앞으로 14일": 14, "앞으로 31일": 31}
MALL_SHORT = {"쿠팡": "쿠팡", "마켓컬리": "컬리", "네이버쇼핑": "네이버"}


# ------------------------------------------------------------------ 콜백
def _toast(text: str, pid=None) -> None:
    """아래쪽에 잠깐 뜨는 알림 (pid 가 있으면 '되돌리기' 버튼)"""
    ss.sl_toast = {"text": text, "pid": pid}


def _check(item: dict) -> None:
    """식단 재료 체크: 가계부(예상가) + 냉장고"""
    ok, pid = run(svc_shop.check_buy, item["name"], item["qty"], item["unit"], item["price"])
    if ok:
        _toast(f'{item["name"]}을(를) 냉장고에 넣었어요', pid)


def _check_manual(shop_id: int, name: str) -> None:
    ok, pid = run(svc_shop.check_manual, shop_id)
    if ok:
        _toast(f"{name}을(를) 냉장고에 넣었어요", pid)


def _uncheck(pid: int) -> None:
    ok, res = run(svc_shop.uncheck_buy, pid)
    if ok:
        if res.get("warning"):
            flash(res["warning"], True)
        _toast(f'{res.get("name") or "재료"} 체크를 풀고 냉장고에서 뺐어요')


def _undo(pid: int) -> None:
    _uncheck(pid)
    ss.pop("sl_toast", None)


def _add_manual() -> None:
    sel = ss.get("sl_name_sel")
    name = (ss.get("sl_name_txt") or "").strip() if sel == "직접 입력" else sel
    ok, _ = run(svc_shop.add_manual, name, ss.get("sl_qty") or 0, ss.get("sl_unit"), ok=f"{name}을(를) 장보기에 넣었어요.")
    if ok:
        ss["sl_name_txt"] = ""


def _remove_manual(shop_id: int, name: str) -> None:
    run(svc_shop.remove_item, shop_id, ok=f"{name}을(를) 목록에서 뺐어요.")


def _add_frequent(name: str, qty: float, unit: str) -> None:
    run(svc_shop.add_manual, name, qty, unit, ok=f"{name}을(를) 장보기에 넣었어요.")


# ------------------------------------------------------------------ 줄 그리기
def _buy_links_html(name: str) -> str:
    """재료 한 줄 아래의 구매 링크 (쿠팡·컬리·네이버 검색 결과가 새 창으로 열려요)"""
    links = "".join(f'<a href="{escape(url)}" target="_blank" rel="noopener noreferrer">{escape(MALL_SHORT.get(mall, mall))}</a>'
                    for mall, url in products.buy_links(name))
    return f'<div class="mm-buylinks"><span>구매</span>{links}</div>'


def _uses_text(uses: list) -> str:
    wd = "월화수목금토일"
    out = []
    for u in uses[:3]:
        d = dt.date.fromisoformat(u["date"])
        out.append(f'{d.month}/{d.day}({wd[d.weekday()]}) {u["meal_label"]} {", ".join(u["menus"][:2])}')
    more = f" 외 {len(uses) - 3}건" if len(uses) > 3 else ""
    return " · ".join(out) + more


CHEV = icons.svg_markup("chevron-down", 18)


def _ck_html(name: str, amount: str, price: str, meta: str = "", done: bool = False, ai: bool = False) -> str:
    """체크 줄의 글자 부분. 체크박스는 Streamlit 위젯이 왼쪽 위에 겹쳐 올라가요 (CSS: st-key-slck_)"""
    small = '<small class="ai">AI 추정</small>' if ai else ""
    head = (f'<span class="l"><b>{escape(name)}</b><small>{escape(amount)}</small></span>'
            f'<em>{escape(price)}{small}</em><i class="cv">{CHEV}</i>')
    cls = "mm-sline mm-ckline" + (" done" if done else "")
    if not meta:
        return f'<div class="{cls}"><div class="sum">{head}</div></div>'
    return f'<details class="{cls}"><summary>{head}</summary><div class="mm-slmeta">{meta}</div></details>'


def _item_meta(i: dict) -> str:
    u = escape(i["unit"])
    qty = f'필요 {fnum(i["need"])}{u}' + (f', 냉장고 {fnum(i["have"])}{u}' if i["have"] > units.EPS else "")
    if i["buy_qty"]:
        qty += f', 살 양 {fnum(i["buy_qty"])}{u}'
    return (f'<div class="ln"><span>수량</span>{qty}</div>'
            f'<div class="ln"><span>용도</span>{escape(_uses_text(i["uses"]))}</div>' + _buy_links_html(i["name"]))


def _todo_row(i: dict, n: int) -> None:
    """식단 재료 한 줄 (아직 안 삼)"""
    qty = i["buy_qty"] if i["buy_qty"] else i["short"]
    price = won(i["price"]) if i["price"] is not None else "가격 정보 없음"
    key = f"sl_ck_t{n}"
    ss[key] = False
    with st.container(key=f"slck_t{n}"):
        st.checkbox(f'{i["name"]} 샀어요', key=key, label_visibility="collapsed", on_change=_check,
                    args=({"name": i["name"], "qty": qty, "unit": i["unit"], "price": i["price"] or 0},))
        st.markdown(_ck_html(i["name"], f'{fnum(qty)}{i["unit"]}', price, _item_meta(i),
                             ai=i["name"] in menu_data.AI_INGREDIENTS), unsafe_allow_html=True)


def _manual_row(r: dict) -> None:
    """직접 추가한 재료 한 줄 (아직 안 삼)"""
    sid = r["shop_id"]
    key = f"sl_ck_m{sid}"
    ss[key] = False
    with st.container(key=f"slck_m{sid}"):
        st.checkbox(f'{r["ing_name"]} 샀어요', key=key, label_visibility="collapsed", on_change=_check_manual,
                    args=(sid, r["ing_name"]))
        meta = '<div class="ln"><span>메모</span>직접 추가한 재료예요</div>' + _buy_links_html(r["ing_name"])
        st.markdown(_ck_html(r["ing_name"], f'{fnum(r["buy_qty"])}{r["unit"]}',
                             won(r["est_price"]) if r["est_price"] else "가격 정보 없음", meta), unsafe_allow_html=True)


def _done_row(p: dict) -> None:
    """오늘 체크한 줄 (체크를 풀면 냉장고·가계부에서 되돌려요)"""
    pid = p["purchase_id"]
    key = f"sl_ck_d{pid}"
    ss[key] = True
    with st.container(key=f"slck_d{pid}"):
        st.checkbox(f'{p["ing_name"]} 체크 풀기', key=key, label_visibility="collapsed", on_change=_uncheck, args=(pid,))
        st.markdown(_ck_html(p["ing_name"], f'{fnum(p["qty"])}{p["unit"]}', won(p["price"]), done=True),
                    unsafe_allow_html=True)


def _have_html(have: list) -> str:
    fr = icons.svg_markup("refrigerator", 18)
    rows = "".join(f'<li>{fr}<b>{escape(i["name"])}</b>{fnum(i["have"])}{escape(i["unit"])} 있음'
                   f'<em>필요 {fnum(i["need"])}{escape(i["unit"])}</em></li>' for i in have)
    return (f'<details class="mm-slhave mm-ckhave"><summary>{icons.svg_markup("refrigerator", 20)}'
            f'<span>집에 있어서 안 사도 돼요 {len(have)}개</span><i class="cv">{CHEV}</i></summary><ul>{rows}</ul></details>')


# ------------------------------------------------------------------ 영수증으로 실제 금액 (선택)
def _rc_ask() -> None:
    f = ss.get("sl_rc_cam") if ss.get("sl_rc_usecam") else ss.get("sl_rc_file")
    if f is None:
        flash("영수증 사진을 먼저 올리거나 찍어 주세요.", True)
        return
    ss.sl_rc_bytes = f.getvalue()
    ss.sl_rc_pending = True


def _rc_open() -> None:
    ss.sl_rc_open = True


def _rc_close() -> None:
    for k in [k for k in ss.keys() if str(k).startswith("sl_rc_") and k != "sl_rc_usecam"]:
        ss.pop(k, None)


def _rc_save() -> None:
    prices = {m["purchase_id"]: int(ss.get(f'sl_rc_p_{m["purchase_id"]}') or 0) for m in ss.get("sl_rc_match") or []}
    ok, n = run(svc_shop.set_purchase_prices, prices)
    if ok:
        flash(f"{n}개 재료의 가계부 금액을 영수증 금액으로 바꿨어요.")
        _rc_close()


def _receipt_section(done: list) -> None:
    import ai_client
    import svc_receipt
    with st.container(key="sl_rcbox"):
        ok, why = ai_client.available()
        if not ok:
            st.markdown(f'<div class="mm-cap">{escape(why)} AI 키가 있어야 영수증 사진을 읽을 수 있어요.</div>', unsafe_allow_html=True)
            st.button("닫기", key="sl_rc_x", on_click=_rc_close)
            return
        match = ss.get("sl_rc_match")
        if match is None:
            st.markdown('<div class="mm-cap">사진은 글자를 읽기 위해 AI 회사 서버로 보내지고, 앱에는 저장하지 않아요. '
                        '<b>카드 번호·이름이 보이면 가리고</b> 찍어 주세요.</div>', unsafe_allow_html=True)
            st.toggle("카메라로 바로 찍기", key="sl_rc_usecam")
            if ss.get("sl_rc_usecam"):
                st.camera_input("영수증 찍기", key="sl_rc_cam")
            else:
                st.file_uploader("영수증 사진", type=["jpg", "jpeg", "png", "webp"], key="sl_rc_file")
            with st.container(horizontal=True, key="sl_rc_btns"):
                st.button("사진 읽기", key="sl_rc_read", type="primary", on_click=_rc_ask)
                st.button("닫기", key="sl_rc_x", on_click=_rc_close)
        if ss.get("sl_rc_pending"):
            ss.sl_rc_pending = False
            with st.spinner("영수증을 읽는 중이에요… (10~30초)"):
                okr, res = run(svc_receipt.read_photo, ss.pop("sl_rc_bytes", b""))
            if okr:
                m = svc_shop.match_receipt(res["rows"], done)
                ss.sl_rc_match = m
                ss.sl_rc_other = len([r for r in res["rows"] if r.get("name")]) - len(m)
                for x in m:
                    ss[f'sl_rc_p_{x["purchase_id"]}'] = x["price"]
                if not m:
                    flash("영수증에서 오늘 체크한 재료를 찾지 못했어요. 밝은 곳에서 영수증 전체가 보이게 다시 찍어 주세요.", True)
                    ss.pop("sl_rc_match", None)
            st.rerun()
        if not match:
            return
        st.markdown('<div class="mm-cap">영수증에서 읽은 금액이에요. AI 가 읽은 값이라 틀릴 수 있으니 확인해 주세요.</div>', unsafe_allow_html=True)
        for x in match:
            with st.container(horizontal=True, key=f'sl_rc_row_{x["purchase_id"]}'):
                st.markdown(f'<div class="mm-rcname"><b>{escape(x["name"])}</b><small>예상 {won(x["est"])}</small></div>',
                            unsafe_allow_html=True)
                st.number_input("실제 금액(원)", min_value=0, step=100, key=f'sl_rc_p_{x["purchase_id"]}', label_visibility="collapsed")
        if ss.get("sl_rc_other"):
            st.markdown(f'<div class="mm-cap">영수증의 다른 재료 {ss.sl_rc_other}개는 냉장고 화면의 &#39;영수증 사진으로 넣기&#39;로 넣을 수 있어요.</div>',
                        unsafe_allow_html=True)
        with st.container(horizontal=True, key="sl_rc_btns2"):
            st.button("가계부 금액 바꾸기", key="sl_rc_save", type="primary", on_click=_rc_save)
            st.button("취소", key="sl_rc_x2", on_click=_rc_close)


# ------------------------------------------------------------------ 더 보기: 직접 추가 · 자주 사는 품목
def _add_section(manual: list) -> None:
    with st.expander("재료 직접 추가"):
        ss.setdefault("sl_name_sel", "직접 입력")
        ss.setdefault("sl_qty", 1.0)
        ss.setdefault("sl_unit", "개")
        ss.setdefault("sl_name_txt", "")
        st.selectbox("재료", ["직접 입력"] + sorted(menu_data.INGREDIENTS), key="sl_name_sel")
        if ss.sl_name_sel == "직접 입력":
            st.text_input("재료 이름", key="sl_name_txt", max_chars=50)
        with st.container(horizontal=True, key="sl_qrow"):
            st.number_input("수량", min_value=0.0, step=1.0, key="sl_qty", format="%g")
            st.selectbox("단위", units.UNIT_CHOICES, key="sl_unit")
        st.button("목록에 넣기", key="sl_add", type="primary", on_click=_add_manual)
        for r in manual:
            with st.container(horizontal=True, key=f'sl_mrow_{r["shop_id"]}'):
                st.markdown(f'<div class="mm-rcname"><b>{escape(r["ing_name"])}</b><small>{fnum(r["buy_qty"])}{escape(r["unit"])}</small></div>',
                            unsafe_allow_html=True)
                st.button("빼기", key=f'sl_mrm_{r["shop_id"]}', on_click=_remove_manual, args=(r["shop_id"], r["ing_name"]))


def _frequent_section() -> None:
    freq = svc_shop.frequent_items(8)
    with st.expander("자주 사는 품목 · 다시 담기"):
        if not freq:
            nodata("구매 기록이 아직 없어요", "재료를 체크하면 여기에 쌓여요.")
        for i, f in enumerate(freq):
            st.markdown(f'<div class="mm-shoprow"><div class="t"><b>{escape(f["name"])}</b><small>{f["times"]}번 구매 · 마지막 {escape(f["last_day"])}</small></div>'
                        f'<div class="t"><small>마지막 {fnum(f["last_qty"])}{escape(f["unit"])} · {won(f["last_price"])}</small></div></div>',
                        unsafe_allow_html=True)
            st.button("다시 장보기에 넣기", key=f"sl_freq_{i}", on_click=_add_frequent, args=(f["name"], f["last_qty"], f["unit"]))
        if freq:
            names = sorted({f["name"] for f in freq})
            pick = st.selectbox("가격 변화를 볼 재료", names, key="sl_hist_pick")
            hist = svc_shop.price_history(pick)
            st.markdown(value_table(["구매일", "수량", "금액", "단위당"],
                                    [(h["bought_on"], f'{fnum(h["qty"])}{h["unit"]}', won(h["price"]), f'{h["unit_price"]:,.1f}원') for h in hist]),
                        unsafe_allow_html=True)


# ------------------------------------------------------------------ 장보기 탭 (하단 메뉴)
def page_shop_list(H) -> None:
    """하단 '장보기' 탭: 사야 할 재료 체크리스트 한 화면"""
    H.topbar("장보기", "home")
    show_flash(H)
    ss.setdefault("shop_range", "앞으로 7일")
    st.segmented_control("기간", list(SHOP_RANGES), key="shop_range", label_visibility="collapsed")
    days = SHOP_RANGES.get(ss.get("shop_range") or "앞으로 7일", 7)
    ok, data = run(svc_shop.upcoming_list, days)
    if not ok:
        return
    done = svc_shop.checked_on()
    manual = svc_shop.list_items(None)
    todo_manual = [r for r in manual if not r["bought"]]
    s, e = dt.date.fromisoformat(data["start"]), dt.date.fromisoformat(data["end"])
    if not data["items"] and not done and not todo_manual:
        nodata("이 기간에 장 볼 재료가 없어요", "식단을 만들면 사야 할 재료가 여기에 체크리스트로 모여요.")
        st.button("식단 만들러 가기", key="sl_gen", type="primary", on_click=H.go, args=("generate",))
        _add_section(todo_manual)
        return
    todo = [i for i in data["items"] if i["short"] > units.EPS]
    checked = {p["ing_name"] for p in done}
    have = [i for i in data["items"] if i["short"] <= units.EPS and i["name"] not in checked]
    left = data["total"] + sum(r["est_price"] or 0 for r in todo_manual)
    n_todo, n_done = len(todo) + len(todo_manual), len(done)

    # 맨 위: 아직 안 산 금액 + 진행 막대
    if n_todo == 0 and n_done:
        spent = sum(int(p["price"]) for p in done)
        st.markdown(f'<div class="mm-ckdone"><b>이번 장보기 끝!</b><p>{n_done}개를 냉장고에 넣고, 예상 가격 <strong>{won(spent)}</strong>으로 '
                    '가계부에 적었어요.</p></div>', unsafe_allow_html=True)
    else:
        sub = (f"{n_todo + n_done}개 중 {n_done}개 샀어요" if n_done else
               f"{s.month}/{s.day}~{e.month}/{e.day} 식단에 {n_todo}개 사면 돼요")
        pct = int(round(100 * n_done / (n_todo + n_done))) if n_todo + n_done else 0
        st.markdown(f'<div class="mm-slhead"><b>{won(left)}</b><span>{sub}</span></div>'
                    f'<div class="mm-ckbar"><i style="width:{pct}%"></i></div>', unsafe_allow_html=True)

    # 사야 할 재료 (분류별)
    cat = None
    for n, i in enumerate(todo):
        if i["category"] != cat:
            cat = i["category"]
            st.markdown(f'<div class="mm-slcat mm-ckcat">{escape(cat)}</div>', unsafe_allow_html=True)
        _todo_row(i, n)
    if todo_manual:
        st.markdown('<div class="mm-slcat mm-ckcat">직접 추가</div>', unsafe_allow_html=True)
        for r in todo_manual:
            _manual_row(r)

    # 오늘 산 것
    if done:
        st.markdown(f'<div class="mm-slcat mm-ckcat">샀어요 {n_done}개 · 냉장고에 넣었어요</div>', unsafe_allow_html=True)
        for p in done:
            _done_row(p)
        if ss.get("sl_rc_open"):
            _receipt_section(done)
        else:
            st.button("영수증 찍어서 실제 금액으로 바꾸기", key="sl_rcgo", type="primary" if n_todo == 0 else "secondary",
                      on_click=_rc_open)
            st.markdown('<div class="mm-cap">안 찍어도 괜찮아요. 찍으면 할인된 실제 금액으로 가계부가 고쳐져요.</div>',
                        unsafe_allow_html=True)

    # 집에 있는 재료 (접어 두기)
    if have:
        st.markdown(_have_html(have), unsafe_allow_html=True)

    # 더 보기
    _add_section(todo_manual)
    _frequent_section()
    plan = H.current_plan() if hasattr(H, "current_plan") else None
    if plan and plan.get("plan_id"):
        st.button("쿠팡·컬리·네이버 가격 비교", key="sl_compare", on_click=H.go_compare_week, args=(0,))
    st.markdown('<div class="mm-meta mm-slnote">아직 조리하지 않은 끼니의 재료예요. 냉장고에 있는 만큼은 빼고, 모자란 양을 포장 단위로 '
                '계산했어요. 체크하면 바로 냉장고에 들어가고, 예상 가격으로 가계부에 적혀요.</div>', unsafe_allow_html=True)

    # 아래쪽 알림 (한 번만)
    t = ss.pop("sl_toast", None)
    if t:
        with st.container(horizontal=True, key="sl_toastbar"):
            st.markdown(f'<div class="mm-cktoast">{escape(t["text"])}</div>', unsafe_allow_html=True)
            if t.get("pid"):
                st.button("되돌리기", key="sl_undo", on_click=_undo, args=(t["pid"],))
