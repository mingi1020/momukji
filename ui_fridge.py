"""모먹지? 화면: 냉장고 관리 / 냉장고 털기 / 홈의 유통기한 알림

app.py 가 H(도우미 모음)를 넘겨 줘요: H.topbar, H.notice, H.ico, H.go, H.art ... (app.py 의 같은 이름 함수들)
위젯 key 는 fr_(냉장고), ck_(냉장고 털기) 로 시작해요. 새 화면 코드가 기존 CSS 규칙(my_, soft_, chip_ ...)과 섞이지 않게 하려고요.
"""

import datetime as dt
from html import escape

import streamlit as st

import art
import menu_data
import store
import svc_cook
import svc_fridge as fridge
import svc_receipt
import svc_shop
import ui_suggest
import units
from ui_common import badge, flash, fnum, nodata, run, show_flash

ss = st.session_state
STEP = {"g": 50.0, "ml": 50.0, "kg": 0.5, "l": 0.5}
ROLE_KO = {"one": "한 그릇", "main": "메인", "soup": "국·찌개", "side": "반찬"}
DIFF_KO = {1: "쉬움", 2: "보통", 3: "어려움"}


def step_for(unit: str) -> float:
    return STEP.get(unit, 1.0)


# ------------------------------------------------------------------ 냉장고 관리: 콜백
def _name_picked() -> None:
    """추가 폼에서 재료를 고르면 단위와 예상 소비기한을 자동으로 채운다 (직접 고칠 수 있어요)"""
    n = ss.get("fr_name_sel")
    if n and n != "직접 입력":
        info = menu_data.INGREDIENTS.get(n)
        if info:
            ss["fr_unit"] = info[0]
        sug = fridge.suggest_expiry(n, info[3] if info else "", ss.get("fr_bought") or dt.date.today())
        ss["fr_hasexp"] = bool(sug)
        if sug:
            ss["fr_exp"] = units.parse_date(sug)


def _add_clicked() -> None:
    _stale()
    sel = ss.get("fr_name_sel")
    name = (ss.get("fr_name_txt") or "").strip() if sel == "직접 입력" else sel
    exp = ss.get("fr_exp") if ss.get("fr_hasexp") else None
    place = ss.get("fr_place") or fridge.STORAGE_UNSET
    ok, _ = run(fridge.add, name, ss.get("fr_qty") or 0, ss.get("fr_unit"), None,
                ss.get("fr_bought"), exp, ss.get("fr_note") or "", storage_place=place,
                ok=f"{name} 을(를) {place if place != fridge.STORAGE_UNSET else '냉장고'}에 넣었어요.")
    if ok:
        ss["fr_qty"] = 1.0
        ss["fr_note"] = ""
        ss["fr_name_txt"] = ""
        ss.fr_add_mode = None


def _receipt_find() -> None:
    """'재료 찾기': 붙여 넣은 영수증·주문내역 글자에서 재료를 찾아 확인 목록을 만든다"""
    rows = svc_receipt.parse(ss.get("fr_rc_text") or "")
    ss.fr_rc_rows = rows
    for i, r in enumerate(rows):
        ss[f"fr_rc_on_{i}"] = True
        ss[f"fr_rc_q_{i}"] = float(r["qty"])
    if not rows:
        flash("아는 재료 이름을 찾지 못했어요. 줄마다 '양파 1.5kg' 처럼 재료 이름과 양이 있는지 확인해 주세요.", True)


def _receipt_add() -> None:
    rows = []
    for i, r in enumerate(ss.get("fr_rc_rows") or []):
        if ss.get(f"fr_rc_on_{i}"):
            rows.append({**r, "qty": ss.get(f"fr_rc_q_{i}") or 0})
    ok, ids = run(svc_receipt.add_all, rows, ss.get("fr_rc_day"))
    if ok:
        flash(f"{len(ids)}개 재료를 냉장고에 넣었어요. 소비기한은 재료 종류로 짐작한 값이라 아래 목록에서 고칠 수 있어요.")
        ss.fr_rc_rows = []
        ss["fr_rc_text"] = ""
        ss.fr_add_mode = None
        _stale()


def _receipt_section() -> None:
    """주문 내역·영수증 글자 붙여 넣기 ('재료 넣기' 창 안)"""
    with st.container(key="fr_rcbox"):
        st.markdown('<div class="mm-cap">휴대폰 카메라의 <b>글자 인식(텍스트 복사)</b>으로 영수증 사진의 글자를 복사하거나, '
                    '쇼핑몰 주문내역의 글자를 복사해서 붙여 넣어 주세요. 줄마다 재료 이름과 양(1.5kg, 2개, 1단)을 찾아요.</div>',
                    unsafe_allow_html=True)
        ss.setdefault("fr_rc_text", "")
        ss.setdefault("fr_rc_day", dt.date.today())
        st.text_area("영수증 글자", key="fr_rc_text", height=140, max_chars=8000,
                     placeholder="예)\n국내산 양파 1.5kg   3,980\n부침두부 300g x 2   2,500\n대파 1단   2,990")
        st.button("재료 찾기", key="fr_rc_find", on_click=_receipt_find)
        rows = ss.get("fr_rc_rows") or []
        if not rows:
            return
        st.markdown(f'<div class="mm-h3">찾은 재료 {len(rows)}개 · 확인하고 넣어 주세요</div>', unsafe_allow_html=True)
        for i, r in enumerate(rows):
            with st.container(horizontal=True, key=f"fr_rc_row_{i}"):
                st.checkbox(r["name"], key=f"fr_rc_on_{i}")
                st.number_input("수량", min_value=0.0, step=step_for(r["unit"]), key=f"fr_rc_q_{i}", format="%g",
                                label_visibility="collapsed")
                st.markdown(f'<div class="mm-cap">{escape(r["unit"])}{" · 양을 못 읽어서 1팩으로 넣어요" if r["guessed"] else ""}'
                            f'<br><small>{escape(r["line"][:40])}</small></div>', unsafe_allow_html=True)
        st.date_input("구매일", key="fr_rc_day", format="YYYY/MM/DD")
        st.button("냉장고에 넣기", key="fr_rc_add", type="primary", on_click=_receipt_add)


def _photo_ask() -> None:
    """'사진 읽기' 버튼: 실제 AI 호출은 화면을 그리면서 해요 (기다리는 동안 '읽는 중' 표시)"""
    f = ss.get("fr_ph_cam") if ss.get("fr_ph_usecam") else ss.get("fr_ph_file")
    if f is None:
        flash("영수증 사진을 먼저 올리거나 찍어 주세요.", True)
        return
    ss.fr_ph_bytes = f.getvalue()
    ss.fr_ph_pending = True


def _photo_load(res: dict) -> None:
    rows = res["rows"]
    ss.fr_ph_rows = rows
    ss.fr_ph_info = {k: res.get(k) for k in ("date", "total", "store", "note")}
    for i, r in enumerate(rows):
        if r["name"]:
            ss[f"fr_ph_on_{i}"] = True
            ss[f"fr_ph_q_{i}"] = float(r["qty"])
        ss[f"fr_ph_p_{i}"] = int(r["price"] or 0)
    ss.fr_ph_other = False
    try:
        ss.fr_ph_day = dt.date.fromisoformat(res.get("date") or "")
    except ValueError:
        ss.fr_ph_day = dt.date.today()


def _photo_save() -> None:
    rows, other = [], []
    for i, r in enumerate(ss.get("fr_ph_rows") or []):
        price = int(ss.get(f"fr_ph_p_{i}") or 0)
        if r["name"]:
            if ss.get(f"fr_ph_on_{i}"):
                rows.append({**r, "qty": ss.get(f"fr_ph_q_{i}") or 0, "price": price})
        elif ss.get("fr_ph_other"):
            other.append({**r, "price": price})
    ok, res = run(svc_receipt.save_photo, rows, ss.get("fr_ph_day"), other)
    if ok:
        msg = f"{res['fridge']}개 재료를 냉장고에 넣었어요."
        if res["spent"]:
            msg += f" 가계부에 {res['spent']:,}원을 적었어요."
        flash(msg + " 소비기한은 재료 종류로 짐작한 값이라 아래 목록에서 고칠 수 있어요.")
        for k in [k for k in ss.keys() if str(k).startswith("fr_ph_") and k not in ("fr_ph_usecam",)]:
            ss.pop(k, None)
        ss.fr_add_mode = None
        _stale()


def _photo_cancel() -> None:
    for k in [k for k in ss.keys() if str(k).startswith("fr_ph_") and k not in ("fr_ph_usecam",)]:
        ss.pop(k, None)


def _photo_section() -> None:
    """영수증 사진으로 넣기: 사진 -> AI 가 품목·금액 읽기 -> 확인 표 -> 냉장고 + 가계부"""
    import ai_client
    rows = ss.get("fr_ph_rows")
    with st.container(key="fr_phbox"):
        ok, why = ai_client.available()
        st.markdown('<div class="mm-cap">사진은 글자를 읽기 위해 AI 회사(설정한 Claude 또는 GPT) 서버로 보내지고, 앱에는 저장하지 않아요. '
                    '보내기 전에 사진의 위치 정보는 지워요. <b>카드 번호·이름이 보이면 가리고</b> 찍어 주세요.</div>',
                    unsafe_allow_html=True)
        if not ok:
            st.markdown(f'<div class="mm-cap">{escape(why)} 키가 없으면 &#39;다른 방법&#39;에서 <b>주문 내역 붙여 넣기</b>를 써 주세요.</div>',
                        unsafe_allow_html=True)
            return
        if not rows:
            st.toggle("카메라로 바로 찍기", key="fr_ph_usecam")
            if ss.get("fr_ph_usecam"):
                st.camera_input("영수증 찍기", key="fr_ph_cam")
            else:
                st.file_uploader("영수증·주문내역 사진", type=["jpg", "jpeg", "png", "webp"], key="fr_ph_file")
            st.button("사진 읽기", key="fr_ph_read", type="primary", on_click=_photo_ask)
        if ss.get("fr_ph_pending"):
            ss.fr_ph_pending = False
            with st.spinner("영수증을 읽는 중이에요… (10~30초)"):
                okr, res = run(svc_receipt.read_photo, ss.pop("fr_ph_bytes", b""))
            if okr:
                _photo_load(res)
                if not res["rows"]:
                    flash("사진에서 품목을 찾지 못했어요. " + (res.get("note") or "밝은 곳에서 영수증 전체가 보이게 다시 찍어 주세요."), True)
            st.rerun()
        if not rows:
            return
        info = ss.get("fr_ph_info") or {}
        food = [(i, r) for i, r in enumerate(rows) if r["name"]]
        other = [(i, r) for i, r in enumerate(rows) if not r["name"]]
        head = f"읽은 품목 {len(rows)}개 · 재료 {len(food)}개"
        if info.get("store"):
            head += f" · {escape(info['store'])}"
        st.markdown(f'<div class="mm-h3">{head}</div><div class="mm-cap">AI 가 읽은 값이라 틀릴 수 있어요. 수량·금액을 확인하고 넣어 주세요.'
                    + (f' 영수증 합계 {info["total"]:,}원' if info.get("total") else "") + '</div>', unsafe_allow_html=True)
        for i, r in food:
            with st.container(horizontal=True, key=f"fr_ph_row_{i}"):
                st.checkbox(r["name"], key=f"fr_ph_on_{i}")
                st.number_input("수량", min_value=0.0, step=step_for(r["unit"]), key=f"fr_ph_q_{i}", format="%g",
                                label_visibility="collapsed")
                st.number_input("금액(원)", min_value=0, step=100, key=f"fr_ph_p_{i}", label_visibility="collapsed")
            st.markdown(f'<div class="mm-cap">{escape(r["unit"])}{" · 양을 못 읽어서 1팩으로 넣어요" if r["guessed"] else ""} · '
                        f'<small>{escape(r["line"][:40])}</small></div>', unsafe_allow_html=True)
        if other:
            names = ", ".join(r["line"][:16] for _, r in other[:5]) + (" 외" if len(other) > 5 else "")
            tot = sum(int(ss.get(f"fr_ph_p_{i}") or 0) for i, _ in other)
            st.checkbox(f"재료가 아닌 품목 {len(other)}개({tot:,}원)도 가계부에 적기", key="fr_ph_other")
            st.markdown(f'<div class="mm-cap">{escape(names)}</div>', unsafe_allow_html=True)
        st.date_input("구매일", key="fr_ph_day", format="YYYY/MM/DD")
        with st.container(horizontal=True, key="fr_ph_btns"):
            st.button("냉장고에 넣고 가계부에 적기", key="fr_ph_save", type="primary", on_click=_photo_save)
            st.button("취소", key="fr_ph_cancel", on_click=_photo_cancel)


def _stale() -> None:
    """냉장고 내용이 바뀌었으니 '이름만 빠르게 고르기' 선택값을 다음에 새로 불러오게 비운다"""
    ss.pop("fr_quick", None)


def _adjust(item_id: int, delta: float) -> None:
    _stale()
    run(fridge.adjust, item_id, delta)


def _deplete(item_id: int) -> None:
    _stale()
    run(fridge.deplete, item_id, ok="다 쓴 재료로 옮겼어요. ('다 쓴 재료' 탭에서 다시 채울 수 있어요)")


def _edit_open(item_id: int) -> None:
    ss.fr_edit = None if ss.get("fr_edit") == item_id else item_id
    row = [r for r in fridge.list_items("all") if r["item_id"] == item_id]
    if row:
        r = row[0]
        ss[f"fre_name_{item_id}"] = r["item_name"]
        ss[f"fre_qty_{item_id}"] = float(r["qty"])
        ss[f"fre_unit_{item_id}"] = r["unit"] if r["unit"] in units.UNIT_CHOICES else units.UNIT_CHOICES[0]
        ss[f"fre_bought_{item_id}"] = units.parse_date(r["bought_on"]) or dt.date.today()
        ss[f"fre_hasexp_{item_id}"] = bool(r["expires_on"])
        ss[f"fre_exp_{item_id}"] = units.parse_date(r["expires_on"]) or dt.date.today() + dt.timedelta(days=7)
        ss[f"fre_note_{item_id}"] = r["note_text"] or ""
        ss[f"fre_place_{item_id}"] = r.get("storage_label") or fridge.STORAGE_UNSET


def _edit_save(item_id: int) -> None:
    _stale()
    g = lambda k: ss.get(f"fre_{k}_{item_id}")
    ok, _ = run(fridge.update, item_id, item_name=g("name"), qty=g("qty"), unit=g("unit"), bought_on=g("bought"),
                expires_on=g("exp") if g("hasexp") else None, note_text=g("note"),
                storage_place=g("place") or fridge.STORAGE_UNSET, ok="저장했어요.")
    if ok:
        ss.fr_edit = None


def _delete(item_id: int) -> None:
    """확인 창에서 '지우기'를 눌렀을 때만 실제로 지워요"""
    _stale()
    run(fridge.remove, item_id, ok="냉장고에서 지웠어요.")
    ss.fr_edit = None
    ss.fr_del_ask = None


def _delete_ask(item_id: int) -> None:
    """'지우기'·'기록 삭제': 바로 지우지 않고 확인 창을 열어요"""
    ss.fr_del_ask = item_id


def _delete_cancel() -> None:
    ss.fr_del_ask = None


def _place_move(item_id: int) -> None:
    """카드의 보관 위치 고르기: 바꾸면 바로 저장 (수량·기한 등 다른 정보는 그대로)"""
    place = ss.get(f"fr_mv_{item_id}")
    if not place:              # 선택된 칸을 다시 눌러 선택이 풀린 경우: 아무것도 바꾸지 않아요
        return
    _stale()
    run(fridge.update, item_id, storage_place=place, ok=f"보관 위치를 {place}(으)로 바꿨어요.")


def _refill(item_id: int, name: str) -> None:
    _stale()
    info = menu_data.INGREDIENTS.get(name)
    run(fridge.update, item_id, qty=info[1] if info else 1, ok=f"{name} 을(를) 다시 채웠어요. (포장 1개 분량이에요. 수정에서 맞춰 주세요)")


def _quick_save() -> None:
    picked = ss.get("fr_quick") or []
    run(store.set_pantry, list(picked), ok=f"보관 재료 {len(picked)}개로 맞췄어요.")


# ------------------------------------------------------------------ 냉장고 관리: 화면
def _usage_html(r: dict, uses: list) -> str:
    """계획된 식단에서 이 재료를 쓰는 날짜·메뉴 (최대 3개 + 외 n건). 같은 단위면 필요량 합계와 보유량을 비교해요"""
    if not uses:
        return ""
    wd = "월화수목금토일"
    rows = ""
    for u in uses[:3]:
        d = dt.date.fromisoformat(u["date"])
        rows += (f'<li><b>{d.month}/{d.day}({wd[d.weekday()]}) {escape(u["meal_label"])}</b> '
                 f'{escape(", ".join(u["menus"][:2]))} <span>{escape(u["qty"])}</span></li>')
    more = f'<li class="more">외 {len(uses) - 3}건</li>' if len(uses) > 3 else ""
    same = [u for u in uses if u["unit"] == r["unit"]]
    total = ""
    if same:
        need = sum(u["need"] for u in same)
        short = need - float(r["qty"])
        total = (f'<div class="sum">식단에 필요 {fnum(need)}{escape(r["unit"])} · 이 재료 {fnum(r["qty"])}{escape(r["unit"])}'
                 + (f' · <em>{fnum(short)}{escape(r["unit"])} 부족</em>' if short > units.EPS else "") + '</div>')
    return f'<div class="mm-use"><div class="hd">식단에서 사용 예정 {len(uses)}건</div><ul>{rows}{more}</ul>{total}</div>'


URGENT = ("expired", "today", "soon")


def _days_label(r: dict) -> tuple[str, str]:
    """줄 오른쪽 글자: 기한 지남 / 오늘까지 (빨강) · n일 남음 (임박이면 굵게) · 기한 없음"""
    d = r.get("days_left")
    if d is None:
        return "기한 없음", ""
    if d < 0:
        return "기한 지남", "warn"
    if d == 0:
        return "오늘까지", "warn"
    return f"{d}일 남음", ("soon" if r["status"] == "soon" else "")


def _by_deadline(r: dict) -> tuple:
    d = r.get("days_left")
    return (d is None, d if d is not None else 0, r["item_name"])


def _date_ko(iso: str | None) -> str:
    try:
        d = dt.date.fromisoformat(str(iso)[:10])
    except ValueError:
        return ""
    return f"{d.month}월 {d.day}일"


def _toggle_open(item_id: int) -> None:
    """재료 줄을 누르면 펼치기 / 한 번 더 누르면 접기 (한 번에 하나만)"""
    if ss.get("fr_open") == item_id:
        ss.fr_open = None
        ss.fr_edit = None
    else:
        ss.fr_open = item_id


def _item_row(r: dict, uses: list) -> None:
    """재료 한 줄: 이름·양(·보관 위치) / 남은 날짜. 누르면 그 줄만 펼쳐져 -1·+1·다 씀·수정·보관 위치"""
    iid = r["item_id"]
    is_open = ss.get("fr_open") == iid or ss.get("fr_edit") == iid or ss.get("fr_del_ask") == iid
    label, cls = _days_label(r)
    place = r.get("storage_label")
    sub = f'{fnum(r["qty"])}{escape(r["unit"])}' + (f", {escape(place)}" if place and place != fridge.STORAGE_UNSET else "")
    with st.container(key=f"fr_row_{iid}"):
        st.markdown(f'<div class="mm-frow mm-line{" open" if is_open else ""}"><div class="l"><b>{escape(r["item_name"])}</b> '
                    f'<small>{sub}</small></div><em class="{cls}">{label}{"<i class=up>⌃</i>" if is_open else ""}</em></div>',
                    unsafe_allow_html=True)
        st.button(f'{r["item_name"]} {"접기" if is_open else "자세히"}', key=f"fr_open_{iid}", on_click=_toggle_open, args=(iid,))
        if is_open:
            _active_item(r, uses)


def _delete_confirm(r: dict) -> None:
    """지우기 확인 창 (되돌릴 수 없다는 안내 + 지우기 / 취소)"""
    iid = r["item_id"]
    if ss.get("fr_del_ask") != iid:
        return
    with st.container(key=f"fr_delask_{iid}"):
        st.markdown(f'<div class="mm-aireport warn"><b>\'{escape(r["item_name"])}\' 을(를) 지울까요?</b>'
                    '<span>목록과 변동 기록이 함께 지워지고 되돌릴 수 없어요. 다 먹었다면 \'다 씀\'을 눌러 주세요.</span></div>',
                    unsafe_allow_html=True)
        with st.container(horizontal=True, key=f"fr_delbtns_{iid}"):
            st.button("지우기", key=f"fr_delok_{iid}", type="primary", on_click=_delete, args=(iid,))
            st.button("취소", key=f"fr_delno_{iid}", on_click=_delete_cancel)


def _active_item(r: dict, uses: list) -> None:
    """펼친 재료 줄 안쪽: 산 날·기한·메모·식단 사용 예정 + 수량 -/+ · 다 씀 · 수정 + 보관 위치 바꾸기 + (수정 폼 / 지우기 확인)"""
    iid, unit = r["item_id"], r["unit"]
    meta = []
    if r["bought_on"]:
        meta.append(f"{_date_ko(r['bought_on'])}에 샀어요.")
    if r["expires_on"]:
        meta.append(f"유통기한은 {_date_ko(r['expires_on'])}이에요.")
    note = f'<div class="nt">{escape(r["note_text"])}</div>' if r["note_text"] else ""
    st.markdown(f'<div class="mm-itemmeta">{" ".join(meta)}{note}</div>{_usage_html(r, uses)}', unsafe_allow_html=True)
    sp = step_for(unit)
    with st.container(horizontal=True, key=f"fr_btns_{iid}"):
        st.button(f"-{fnum(sp)}{unit}", key=f"fr_m_{iid}", on_click=_adjust, args=(iid, -sp))
        st.button(f"+{fnum(sp)}{unit}", key=f"fr_p_{iid}", on_click=_adjust, args=(iid, sp))
        st.button("다 씀", key=f"fr_d_{iid}", on_click=_deplete, args=(iid,))
        st.button("수정", key=f"fr_e_{iid}", on_click=_edit_open, args=(iid,))
    ss[f"fr_mv_{iid}"] = r.get("storage_label") or fridge.STORAGE_UNSET
    with st.container(horizontal=True, key=f"fr_mvrow_{iid}"):
        st.markdown('<div class="mm-cap mm-mvlabel">보관 위치</div>', unsafe_allow_html=True)
        st.segmented_control("보관 위치 바꾸기", PLACES, key=f"fr_mv_{iid}", on_change=_place_move, args=(iid,),
                             label_visibility="collapsed")
    if ss.get("fr_edit") == iid:
        with st.container(key=f"fr_edit_{iid}"):
            st.text_input("이름", key=f"fre_name_{iid}", max_chars=50)
            with st.container(horizontal=True, key=f"fr_eq_{iid}"):
                st.number_input("수량", min_value=0.0, step=1.0, key=f"fre_qty_{iid}", format="%g")
                st.selectbox("단위", units.UNIT_CHOICES, key=f"fre_unit_{iid}")
            st.selectbox("보관 위치", PLACES, key=f"fre_place_{iid}")
            st.date_input("구매일", key=f"fre_bought_{iid}", format="YYYY/MM/DD")
            st.checkbox("유통기한이 있어요", key=f"fre_hasexp_{iid}")
            if ss.get(f"fre_hasexp_{iid}"):
                st.date_input("유통기한", key=f"fre_exp_{iid}", format="YYYY/MM/DD")
            st.text_input("메모", key=f"fre_note_{iid}", max_chars=200)
            with st.container(horizontal=True, key=f"fr_eb_{iid}"):
                st.button("저장", key=f"fr_save_{iid}", type="primary", on_click=_edit_save, args=(iid,))
                st.button("지우기", key=f"fr_del_{iid}", on_click=_delete_ask, args=(iid,))
                st.button("닫기", key=f"fr_close_{iid}", on_click=_edit_open, args=(iid,))
    _delete_confirm(r)


PLACES = list(fridge.STORAGE_PLACES) + [fridge.STORAGE_UNSET]      # 냉장 · 냉동 · 실온 · 미지정
PLACE_TABS = ["전체"] + PLACES


def _group_pick(key: str) -> None:
    """유형 타일: 누르면 그 유형만, 한 번 더 누르면 해제"""
    ss.fr_group = None if ss.get("fr_group") == key else key


def _group_tiles(items: list) -> None:
    """냉장고 위쪽 큰 유형 그림 타일 (육류·수산·채소·계란·두부·곡물·면·가공·기타). 개수와 임박 표시(빨간 점)"""
    counts, urgent = {}, set()
    for r in items:
        counts[r["group"]] = counts.get(r["group"], 0) + 1
        if r["status"] in ("expired", "today", "soon"):
            urgent.add(r["group"])
    sel = ss.get("fr_group")
    css = []
    for key, _label in fridge.FOOD_GROUPS:
        css.append(f'.st-key-fr_grp_{key} button {{ --tint: {art.GROUP_TINT[key]}; }}'
                   f'.st-key-fr_grp_{key} button::before {{ background-image: url("{art.group_uri(key)}"); }}')
        if key in urgent:
            css.append(f'.st-key-fr_grp_{key} button::after {{ display: block !important; }}')
        if key == sel:
            css.append(f'.st-key-fr_grp_{key} button {{ border-color: var(--accent) !important; box-shadow: 0 0 0 2px var(--accent) inset !important; }}')
        if not counts.get(key):
            css.append(f'.st-key-fr_grp_{key} button {{ opacity: .5; }}')
    st.markdown(f'<style>{"".join(css)}</style>', unsafe_allow_html=True)
    with st.container(key="frgrp"):
        for key, label in fridge.FOOD_GROUPS:
            st.button(f"{label} {counts.get(key, 0)}", key=f"fr_grp_{key}", on_click=_group_pick, args=(key,))


ADD_OPTS = [("direct", "직접 입력", "이름, 양, 유통기한을 적어요"),
            ("photo", "영수증 사진", "사진 한 장으로 여러 개를 한 번에"),
            ("paste", "주문 내역 붙여 넣기", "쇼핑몰 주문 내역이나 영수증 글자를 복사해서 붙여요")]
ADD_TITLE = {"choose": "재료 넣기", **{k: t for k, t, _ in ADD_OPTS}}


def _add_mode(mode: str | None) -> None:
    ss.fr_add_mode = mode


def _add_close() -> None:
    """'재료 넣기' 창 닫기: 읽다 만 사진·붙여 넣기 확인 목록도 비워요 (냉장고에는 아무것도 넣지 않아요)"""
    ss.fr_add_mode = None
    _photo_cancel()
    ss.fr_rc_rows = []


def _set_view(view: str) -> None:
    ss.fr_view = view


def _toggle_flag(key: str) -> None:
    ss[key] = not ss.get(key)


def _direct_form(items: list) -> None:
    """직접 입력 (예전 '재료 추가' 칸의 내용 그대로)"""
    ss.setdefault("fr_name_sel", "직접 입력")
    ss.setdefault("fr_qty", 1.0)
    ss.setdefault("fr_unit", "개")
    ss.setdefault("fr_bought", dt.date.today())
    ss.setdefault("fr_hasexp", False)
    ss.setdefault("fr_exp", dt.date.today() + dt.timedelta(days=7))
    ss.setdefault("fr_note", "")
    ss.setdefault("fr_name_txt", "")
    st.selectbox("재료", ["직접 입력"] + sorted(menu_data.INGREDIENTS), key="fr_name_sel", on_change=_name_picked)
    if ss.fr_name_sel == "직접 입력":
        st.text_input("재료 이름", key="fr_name_txt", placeholder="예) 우유", max_chars=50)
    with st.container(horizontal=True, key="fr_qrow"):
        st.number_input("수량", min_value=0.0, step=1.0, key="fr_qty", format="%g")
        st.selectbox("단위", units.UNIT_CHOICES, key="fr_unit")
    tab = ss.get("fr_place_tab")
    ss.setdefault("fr_place", tab if tab in fridge.STORAGE_PLACES else fridge.STORAGE_UNSET)
    st.segmented_control("보관 위치", PLACES, key="fr_place")
    st.date_input("구매일", key="fr_bought", format="YYYY/MM/DD")
    st.checkbox("유통기한이 있어요", key="fr_hasexp")
    if ss.fr_hasexp:
        st.date_input("유통기한", key="fr_exp", format="YYYY/MM/DD")
        if ss.fr_name_sel != "직접 입력":
            st.markdown('<div class="mm-cap">재료 종류로 짐작한 예상 기한이에요. 포장지의 날짜로 고쳐 주세요.</div>', unsafe_allow_html=True)
    st.text_input("메모 (선택)", key="fr_note", max_chars=200)
    st.button("냉장고에 넣기", key="fr_add", type="primary", on_click=_add_clicked)


def _add_sheet(items: list) -> None:
    """아래에서 올라오는 '재료 넣기' 창: 방법 고르기 -> 직접 입력 / 영수증 사진 / 주문 내역 붙여 넣기"""
    mode = ss.get("fr_add_mode")
    if ss.get("fr_ph_rows") or ss.get("fr_ph_pending"):      # 사진을 읽는 중이거나 확인 표가 있으면 창을 계속 열어 둬요
        mode = "photo"
    elif ss.get("fr_rc_rows"):
        mode = "paste"
    if not mode:
        return
    st.button("창 닫기", key="fr_scrim", on_click=_add_close)
    with st.container(key="fr_sheet"):
        with st.container(horizontal=True, key="fr_sheethead"):
            st.markdown(f'<div class="mm-sheet-title">{ADD_TITLE.get(mode, "재료 넣기")}</div>', unsafe_allow_html=True)
            if mode != "choose":
                st.button("다른 방법", key="fr_add_back", on_click=_add_mode, args=("choose",))
            st.button("닫기", key="ic_frsheetclose", on_click=_add_close, help="닫기")
        with st.container(key="fr_sheetbody"):
            if mode == "choose":
                for key, title, sub in ADD_OPTS:
                    with st.container(key=f"fr_opt_{key}"):
                        st.markdown(f'<div class="mm-addopt"><b>{title}</b><small>{sub}</small></div>', unsafe_allow_html=True)
                        st.button(title, key=f"fr_add_{key}", on_click=_add_mode, args=(key,))
            elif mode == "direct":
                _direct_form(items)
            elif mode == "photo":
                _photo_section()
            else:
                _receipt_section()


def _depleted_view() -> None:
    """다 쓴 재료 (예전 '보관 중 / 다 쓴 재료' 탭의 오른쪽)"""
    with st.container(horizontal=True, key="fr_gonehead"):
        st.markdown('<div class="mm-sectitle">다 쓴 재료</div>', unsafe_allow_html=True)
        st.button("보관 중 재료 보기", key="fr_view_back", on_click=_set_view, args=("보관 중",))
    gone = fridge.list_items("depleted")
    if not gone:
        nodata("다 쓴 재료가 없어요", "재료를 다 쓰면 여기에 기록이 남아요.")
    for r in gone:
        st.markdown(f'<div class="mm-frow"><div class="top"><div class="nm">{escape(r["item_name"])}</div>'
                    f'{badge("none", "다 씀")}</div><div class="dt">마지막 구매 {r["bought_on"] or "-"}</div></div>', unsafe_allow_html=True)
        with st.container(horizontal=True, key=f"fr_grow_{r['item_id']}"):
            st.button("다시 채우기", key=f"fr_refill_{r['item_id']}", on_click=_refill, args=(r["item_id"], r["item_name"]))
            st.button("기록 삭제", key=f"fr_gdel_{r['item_id']}", on_click=_delete_ask, args=(r["item_id"],))
        _delete_confirm(r)


def _more_links(items: list) -> None:
    """목록 아래 화살표 줄: 다 쓴 재료 · 재료별 보유량 · 이름만 빠르게 고르기 (덜 쓰는 것들)"""
    n_gone = len(fridge.list_items("depleted"))
    with st.container(key="fr_more"):
        st.button(f"다 쓴 재료 {n_gone}개", key="fr_more_gone", on_click=_set_view, args=("다 쓴 재료",))
        hold = fridge.holdings()
        if hold:
            st.button("재료별 보유량", key="fr_more_hold", on_click=_toggle_flag, args=("fr_show_hold",))
            if ss.get("fr_show_hold"):
                chips = "".join(f'<span class="mm-ing">{escape(h["name"])}<i>{fnum(h["qty"])}{escape(h["unit"])}</i></span>' for h in hold)
                st.markdown(f'<div class="mm-ings">{chips}</div>', unsafe_allow_html=True)
        st.button("이름만 빠르게 고르기", key="fr_more_quick", on_click=_toggle_flag, args=("fr_show_quick",))
        if ss.get("fr_show_quick"):
            options = sorted(menu_data.INGREDIENTS)
            if "fr_quick" not in ss:
                ss["fr_quick"] = [n for n in store.list_pantry() if n in options]
            st.multiselect("집에 있는 재료", options=options, key="fr_quick")
            st.button("선택대로 맞추기", key="fr_quick_save", on_click=_quick_save)
            st.markdown('<div class="mm-cap">새로 고른 재료는 포장 1개 분량으로 들어가요. 뺀 재료는 지워지지 않고 \'다 쓴 재료\'로 옮겨져요.</div>',
                        unsafe_allow_html=True)


def page_fridge(H) -> None:
    """냉장고 (2026-12-10 v2 '한 화면에 주인공 하나'): 먼저 먹을 것 -> 보관 중(종류·위치로 거르기, 줄 목록) -> 더 보기 링크,
    재료 넣기는 아래 고정 버튼 하나 -> 방법 고르기 창. 기능은 예전 화면과 같아요."""
    H.topbar("냉장고", "home")
    show_flash(H)
    items = fridge.list_items("active")
    if ss.get("fr_view") == "다 쓴 재료":
        _depleted_view()
    elif not items:
        st.markdown('<div class="mm-frempty"><b>냉장고가 비어 있어요</b><p>재료를 넣으면 유통기한이 가까운 것부터 알려 드리고, '
                    '냉장고 재료로 만들 메뉴도 추천해 드려요.</p><p class="tip">영수증 사진 한 장이면 여러 개를 한 번에 넣을 수 있어요.</p></div>',
                    unsafe_allow_html=True)
        _more_links(items)
    else:
        with st.container(horizontal=True, key="fr_head"):
            st.button("냉장고 털기", key="fr_go_cook", on_click=H.go, args=("cook",))
        grp = ss.get("fr_group")
        tab = ss.get("fr_place_tab") or "전체"
        filtering = bool(grp) or tab != "전체"
        usage = fridge.planned_usage()
        urgent = sorted([r for r in items if r["status"] in URGENT], key=_by_deadline)
        if urgent and not filtering:          # 거르는 중이 아니면 맨 위에 '먼저 먹을 것'만 크게
            with st.container(key="fr_first"):
                st.markdown('<div class="mm-frfirsth">먼저 먹을 것</div>', unsafe_allow_html=True)
                for r in urgent:
                    _item_row(r, usage.get(r["item_name"], []))
        st.markdown(f'<div class="mm-sectitle">보관 중 <small>{len(items)}개</small></div>', unsafe_allow_html=True)
        # 종류 그림 한 줄 (보관 위치 탭과 함께 걸러요: 예) 냉동 + 육류)
        _group_tiles(items if tab == "전체" else [r for r in items if r["storage_label"] == tab])
        by_group = [r for r in items if not grp or r["group"] == grp]
        counts = {t: 0 for t in PLACE_TABS}
        counts["전체"] = len(by_group)
        for r in by_group:
            counts[r["storage_label"]] = counts.get(r["storage_label"], 0) + 1
        ss.setdefault("fr_place_tab", "전체")
        st.segmented_control("보관 위치", PLACE_TABS, key="fr_place_tab", format_func=lambda t: f"{t} {counts.get(t, 0)}",
                             label_visibility="collapsed")
        shown = by_group if tab == "전체" else [r for r in by_group if r["storage_label"] == tab]
        rest = shown if filtering else [r for r in shown if r["status"] not in URGENT]
        if grp and not shown:
            nodata(f"{fridge.GROUP_LABEL[grp]} 재료가 없어요", "그림을 한 번 더 누르면 전체가 보여요.")
        elif not shown:
            nodata(f"{tab}에 보관 중인 재료가 없어요",
                   "재료 줄을 눌러 '보관 위치'에서 위치를 고를 수 있어요." if tab != fridge.STORAGE_UNSET else
                   "모든 재료의 보관 위치가 정해져 있어요.")
        elif rest:
            st.markdown('<div class="mm-cap mm-frsub">' + (f"먼저 먹을 것 {len(urgent)}개를 빼고, 기한이 가까운 순서예요."
                        if urgent and not filtering else "기한이 가까운 순서예요. 줄을 누르면 수량·보관 위치를 바꿀 수 있어요.") + "</div>",
                        unsafe_allow_html=True)
            with st.container(key="fr_list"):        # 줄 사이 간격 없이 이어지게
                for r in sorted(rest, key=_by_deadline):
                    _item_row(r, usage.get(r["item_name"], []))
        if usage and shown:
            st.markdown('<div class="mm-cap">사용 예정은 앞으로 14일 안의, 아직 조리하지 않은 식단 기준이에요. '
                        '냉장고 수량은 식단 상세에서 \'조리 완료\'를 체크할 때만 줄어요. '
                        f'유통기한이 {fridge.soon_days()}일 이내면 \'먼저 먹을 것\'에 올라와요.</div>', unsafe_allow_html=True)
        _more_links(items)
    st.markdown('<div class="mm-ctaspace"></div>', unsafe_allow_html=True)
    st.button("+ 재료 넣기", key="fr_add_open", type="primary", on_click=_add_mode, args=("choose",))
    _add_sheet(items)


# ------------------------------------------------------------------ 홈 화면: 유통기한 임박
def home_expiry_card(H) -> None:
    summ = fridge.expiry_summary()
    if summ["total"] == 0:
        st.markdown('<div class="mm-card"><div class="hd"><b>냉장고가 비어 있어요</b></div>'
                    '<div class="sub">집에 있는 재료를 등록하면 유통기한 알림과 냉장고 털기 추천을 받을 수 있어요.</div></div>',
                    unsafe_allow_html=True)
        st.button("냉장고에 재료 넣기", key="soft_fridge", on_click=H.go, args=("pantry",))
        return
    rows = ""
    for r in summ["urgent"]:
        rows += (f'<div class="rowt"><span>{escape(r["item_name"])} <small style="color:var(--muted)">{fnum(r["qty"])}{escape(r["unit"])}</small></span>'
                 f'{badge(r["status"], r["status_label"] + (" · " + r["dday"] if r["dday"] not in ("-", "D-Day") else ""))}</div>')
    if rows:
        more = f'<div class="sub">외 {summ["urgent_total"] - len(summ["urgent"])}개</div>' if summ["urgent_total"] > len(summ["urgent"]) else ""
        st.markdown(f'<div class="mm-card"><div class="hd"><b>먼저 먹어야 할 재료</b><span class="sub">{summ["urgent_total"]}개</span></div>{rows}{more}</div>',
                    unsafe_allow_html=True)
    else:
        st.markdown(f'<div class="mm-card"><div class="hd"><b>냉장고 재료 {summ["total"]}개</b></div>'
                    f'<div class="sub">유통기한이 급한 재료가 없어요.</div></div>', unsafe_allow_html=True)
    with st.container(horizontal=True, key="home_fridge_btns"):
        st.button("냉장고 관리", key="soft_fridge", on_click=H.go, args=("pantry",))
        st.button("냉장고 털기", key="soft_cook", on_click=H.go, args=("cook",))


# ------------------------------------------------------------------ 홈 화면: 냉장고 그림 + 재고 요약 (카드 전체를 누르면 냉장고 관리)
FRIDGE_ART = (
    '<svg class="mm-fridgeart" viewBox="0 0 72 92" width="72" height="92" aria-hidden="true">'
    '<rect x="6" y="3" width="60" height="86" rx="12" fill="var(--soft)" stroke="var(--accent)" stroke-width="3"/>'
    '<line x1="6" y1="34" x2="66" y2="34" stroke="var(--accent)" stroke-width="3"/>'
    '<rect x="54" y="13" width="4" height="13" rx="2" fill="var(--accent)"/>'
    '<rect x="54" y="43" width="4" height="18" rx="2" fill="var(--accent)"/>'
    '<circle cx="20" cy="22" r="6" fill="#9CCB6B"/><rect x="29" y="15" width="12" height="13" rx="3" fill="#F2B91B"/>'
    '<ellipse cx="22" cy="58" rx="8" ry="6" fill="#F28A2E"/><rect x="33" y="50" width="11" height="16" rx="3" fill="#FFFFFF" '
    'stroke="var(--accent)" stroke-width="1.5"/><circle cx="24" cy="76" r="5" fill="#E5503C"/>'
    '<rect x="33" y="72" width="14" height="8" rx="3" fill="#A58BDA"/></svg>')


def home_fridge_card(H) -> None:
    """홈 3번째 영역: 냉장고 그림 + 보관 위치별 개수 + 먼저 먹을 재료. 카드 어디를 눌러도 냉장고 관리로 가요"""
    items = fridge.list_items("active")
    summ = fridge.expiry_summary()
    groups, urgent_groups = {}, set()
    for r in items:
        groups[r["group"]] = groups.get(r["group"], 0) + 1
        if r["status"] in ("expired", "today", "soon"):
            urgent_groups.add(r["group"])
    # 머리: '냉장고' + 글자 링크 (냉장고 털기 / 재료 n개 보기)
    with st.container(horizontal=True, key="frhome_head"):
        st.markdown('<div class="mm-sectitle">냉장고</div>', unsafe_allow_html=True)
        with st.container(horizontal=True, key="frhome_links"):
            if items:
                st.button("냉장고 털기", key="soft_cook", on_click=H.go, args=("cook",))
            st.button(f"재료 {len(items)}개 보기" if items else "재료 넣기", key="home_fridge_open", on_click=H.go, args=("pantry",))
    if not items:
        st.markdown('<p class="mm-frfirst ok">냉장고가 비어 있어요. 재료를 넣으면 유통기한을 챙기고 냉장고 털기 메뉴를 추천해 드려요.</p>',
                    unsafe_allow_html=True)
        return
    urgent = summ["urgent"][:2]
    if urgent:
        def left(r):
            d = r["days_left"]
            return "기한 지남" if d is not None and d < 0 else "오늘까지" if d == 0 else f"{d}일 남음"
        first = ", ".join(f'{escape(r["item_name"])} {left(r)}' for r in urgent)
        more = f" 외 {summ['urgent_total'] - len(urgent)}개" if summ["urgent_total"] > len(urgent) else ""
        st.markdown(f'<p class="mm-frfirst">먼저 먹을 것: <b>{first}</b>{more}</p>', unsafe_allow_html=True)
    else:
        st.markdown('<p class="mm-frfirst ok">유통기한이 급한 재료가 없어요.</p>', unsafe_allow_html=True)
    # 종류별 손그림 한 줄 (급한 재료가 있는 종류는 빨간 점)
    cells = "".join(
        f'<li class="{"zero" if not groups.get(k) else ""}" title="{escape(lb)} {groups.get(k, 0)}개">{art.group_svg(k, 40)}'
        f'<span>{escape(lb.split("·")[0] if k == "etc" else lb)}</span><b>{groups.get(k, 0)}</b>'
        f'{"<i class=urg></i>" if k in urgent_groups else ""}</li>' for k, lb in fridge.FOOD_GROUPS)
    st.markdown(f'<ul class="mm-frrow">{cells}</ul>', unsafe_allow_html=True)


# ------------------------------------------------------------------ 홈 화면: 이번 건 어때요? (AI, 버튼을 눌러야 실행)
def _tonight_set(name: str) -> None:
    ok, _entry = ui_suggest.add_menu("home", name, None, dt.date.today().isoformat(), "dinner", int(ss.people),
                                     ok=f"오늘 저녁을 '{name}'(으)로 정했어요. 달력과 식사 기록에 들어갔어요.")
    if ok:
        ss.pop("shop_sync_flag", None)


def home_tonight_card(H) -> None:
    """홈 '이번 건 어때요?': 버튼을 누르면 AI 가 냉장고 재료·취향으로 메뉴 3개를 추천하고, 하나를 오늘 저녁으로 정할 수 있어요.
    (예전 '오늘 저녁 한 끼' 카드와 자동 추천을 합쳤어요. 89개 메뉴·규칙 엔진은 쓰지 않아요)"""
    ui_suggest.run_pending("home", int(ss.people))
    today_iso = dt.date.today().isoformat()
    has_dinner = any(e["meal"] == "dinner" for e in store.entries_by_date(today_iso, today_iso).get(today_iso, []))
    res, err = ui_suggest.result("home"), ui_suggest.error("home")
    why = ui_suggest.unavailable_text()
    st.markdown(f'<div class="mm-askhead">{art.mascot_small_img(36, "mm-askm")}<div><b>오늘 저녁 뭐 먹지?</b>'
                f'<small>냉장고 재료로 {ss.people}명 메뉴 3개를 추천받아요</small></div></div>',
                unsafe_allow_html=True)
    if why:
        st.markdown(f'<div class="mm-aireport warn"><b>지금은 AI 추천을 쓸 수 없어요</b><span>{escape(why)}</span></div>',
                    unsafe_allow_html=True)
    if err:
        st.markdown(f'<div class="mm-aireport warn"><b>추천을 받지 못했어요</b><span>{escape(err)}</span></div>',
                    unsafe_allow_html=True)
    with st.container(horizontal=True, key="home_tonight_btns"):
        st.button("다시 추천받기" if res else "냉장고 재료로 추천받기", key="sg_home_go", type="secondary" if res else "primary",
                  on_click=ui_suggest.request, args=("home", bool(res)), disabled=bool(why))
        if has_dinner:
            st.button("오늘 저녁 식단 보기", key="soft_tonight_open", on_click=H.open_detail, args=(today_iso, "dinner"))
    if not res:
        return
    for i, it in enumerate(res["items"]):
        name = it["menu"]["name"]
        st.markdown(ui_suggest.menu_card(H, it), unsafe_allow_html=True)
        with st.container(horizontal=True, key=f"sg_home_btns_{i}"):
            if not has_dinner:
                st.button("오늘 저녁으로 정하기", key=f"tonight_set_{i}", type="primary", on_click=_tonight_set, args=(name,))
            H.like_button(f"s|{name}", "likep", name)
        with st.expander(f"{name} 만드는 법"):
            ui_suggest.recipe_box(it["menu"])
    st.markdown(f'<div class="mm-meta">{escape(ui_suggest.usage_text(res))}</div>', unsafe_allow_html=True)


# ------------------------------------------------------------------ 냉장고 털기
def _people_picked() -> None:
    label = ss.get("ck_people")
    if label in ("1명", "2명", "3명", "4명"):
        ss.people = int(label[0])


def _pick(name: str) -> None:
    ss.ck_pick = None if ss.get("ck_pick") == name else name


def _slot_label(s: dict) -> str:
    d = dt.date.fromisoformat(s["date"])
    return f'{d.month}/{d.day}({"월화수목금토일"[d.weekday()]}) {s["meal_label"]} · {", ".join(s["menus"][:2])}'


def _confirm_add(name: str, slots: list) -> None:
    sel = ss.get("ck_slot")
    if sel == "새 끼니 만들기":
        day = ss.get("ck_newday")
        meal = "lunch" if ss.get("ck_newmeal") == "점심" else "dinner"
        ok, entry = ui_suggest.add_menu("cook", name, None, day.isoformat() if day else None, meal, int(ss.people))
    else:
        match = [s for s in slots if _slot_label(s) == sel]
        if not match:
            flash("추가할 끼니를 골라 주세요.", True)
            return
        ok, entry = ui_suggest.add_menu("cook", name, match[0]["entry_id"])
    if ok:
        msg = f"'{name}' 을(를) {entry.get('date', '')} {entry.get('meal_label', '')} 식단에 넣었어요."
        if entry.get("plan_id"):
            ok2, _res = run(svc_shop.sync, entry["plan_id"])
            if ok2:
                msg += " 장보기 목록도 새로 맞췄어요."
        else:
            msg += " 이 끼니는 식단 기록과 연결되지 않아서 부족한 재료는 장보기 화면에서 직접 추가해 주세요."
        flash(msg)
        ss.ck_pick = None


def _cook_item(H, i: int, it: dict, slots: list) -> None:
    name = it["menu"]["name"]
    st.markdown(ui_suggest.menu_card(H, it), unsafe_allow_html=True)
    with st.container(horizontal=True, key=f"ck_btns_{i}"):
        st.button("식단에 추가", key=f"ck_add_{i}", type="primary", on_click=_pick, args=(name,))
    if ss.get("ck_pick") == name:
        with st.container(key=f"ck_panel_{i}"):
            labels = [_slot_label(s) for s in slots] + ["새 끼니 만들기"]
            st.selectbox("어느 끼니에 넣을까요?", labels, key="ck_slot")
            if ss.get("ck_slot") == "새 끼니 만들기":
                ss.setdefault("ck_newday", dt.date.today())
                st.date_input("날짜", key="ck_newday", format="YYYY/MM/DD")
                ss.setdefault("ck_newmeal", "저녁")
                st.segmented_control("끼니", ["점심", "저녁"], key="ck_newmeal", label_visibility="collapsed")
            else:
                st.markdown('<div class="mm-cap">고른 끼니의 기존 메뉴는 그대로 두고 이 메뉴가 더해져요. 재료와 재료비는 다시 계산돼요.</div>', unsafe_allow_html=True)
            st.button("추가하기", key=f"ck_ok_{i}", type="primary", on_click=_confirm_add, args=(name, slots))
    with st.expander(f"{name} 만드는 법"):
        ui_suggest.recipe_box(it["menu"])


def page_cook(H) -> None:
    """냉장고 털기 (v1): 버튼을 누르면 AI 가 냉장고 재료로 메뉴를 만들고, 파이썬이 재고·부족 재료·살 양·비용을 계산해요.
    '지금 있는 재료로 바로' / '조금 사면 가능' 두 묶음으로 보여 줘요."""
    H.topbar("냉장고 털기", "pantry")
    show_flash(H)
    st.markdown('<div class="mm-h1">냉장고 재료로 뭘 만들까요?</div>'
                '<div class="mm-sub">AI 가 냉장고 재료(유통기한 급한 것 먼저)로 메뉴를 만들고, 앱이 재고·부족 재료·살 양을 계산해요.</div>',
                unsafe_allow_html=True)
    if fridge.expiry_summary()["total"] == 0:
        nodata("냉장고가 비어 있어요", "재료를 등록하면 만들 수 있는 메뉴를 찾아 드려요.")
        st.button("냉장고에 재료 넣기", key="soft_fridge", on_click=H.go, args=("pantry",))
        return
    ss["ck_people"] = f"{min(ss.people, 4)}명"
    st.segmented_control("인원", ["1명", "2명", "3명", "4명"], key="ck_people", on_change=_people_picked, label_visibility="collapsed")
    ss.setdefault("ck_exp", False)
    st.checkbox("유통기한이 임박한 재료를 쓰는 메뉴만", key="ck_exp")
    people = int(min(ss.people, 4))
    ui_suggest.run_pending("cook", people)
    res, err = ui_suggest.result("cook"), ui_suggest.error("cook")
    if res and res.get("people") != people:
        st.markdown(f'<div class="mm-cap">아래 결과는 {res.get("people")}명 기준이에요. 인원을 바꿨으면 다시 찾아 주세요.</div>',
                    unsafe_allow_html=True)
    why = ui_suggest.unavailable_text()
    if why:
        st.markdown(f'<div class="mm-aireport warn"><b>지금은 AI 를 쓸 수 없어요</b><span>{escape(why)}</span></div>',
                    unsafe_allow_html=True)
    st.button("다시 찾기" if res else "AI 로 메뉴 찾기", key="sg_cook_go", type="secondary" if res else "primary",
              on_click=ui_suggest.request, args=("cook", bool(res)), disabled=bool(why))
    st.markdown('<div class="mm-cap">쌀과 기본 양념은 집에 있다고 가정해요. 기한이 지난 재료는 쓸 수 있는 재료로 세지 않아요. '
                '제외 재료·싫어요·최근 식단도 반영돼요. 부족한 재료는 포장 단위로 올려 살 양과 비용을 계산해요.</div>',
                unsafe_allow_html=True)
    if err:
        st.markdown(f'<div class="mm-aireport warn"><b>메뉴를 찾지 못했어요</b><span>{escape(err)}</span></div>',
                    unsafe_allow_html=True)
    if not res:
        return
    items = [it for it in res["items"] if not ss.ck_exp or it["calc"]["expiring_used"]]
    if not items:
        nodata("임박 재료를 쓰는 메뉴가 없어요", "'임박 재료만' 체크를 풀어 보세요.")
    slots = svc_cook.upcoming_slots()
    now = [(i, it) for i, it in enumerate(items) if it["calc"]["can_make_now"]]
    later = [(i, it) for i, it in enumerate(items) if not it["calc"]["can_make_now"]]
    if now:
        st.markdown(f'<div class="mm-h3">지금 있는 재료로 바로 ({len(now)})</div>', unsafe_allow_html=True)
        for i, it in now:
            _cook_item(H, i, it, slots)
    if later:
        st.markdown(f'<div class="mm-h3">조금 사면 가능 ({len(later)})</div>', unsafe_allow_html=True)
        for i, it in later:
            _cook_item(H, i, it, slots)
    st.markdown(f'<div class="mm-meta">{escape(ui_suggest.usage_text(res))}</div>', unsafe_allow_html=True)
