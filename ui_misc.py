"""모먹지? 화면: 남은 음식 / 취향 설정 / 데이터 백업·복원

위젯 key 는 lf_(남은 음식), pf_(취향), bk_(백업) 로 시작해요.
"""

import datetime as dt
from html import escape

import streamlit as st

import config
import db
import prefs
import repo
import svc_cook
import svc_left
import svc_reset
import ui_suggest
import units
from ui_common import badge, flash, fnum, nodata, run, show_flash

ss = st.session_state
TAG_KO = {"egg": "계란 요리", "fish": "생선·해산물", "meat": "고기 요리", "noodle": "면 요리", "rice": "밥 요리", "tofu": "두부 요리", "veg": "채소 요리"}


# ------------------------------------------------------------------ 남은 음식
def _lf_add() -> None:
    eat_by = ss.get("lf_by") if ss.get("lf_byuse") else None
    ok, _ = run(svc_left.register, (ss.get("lf_name") or "").strip(), ss.get("lf_qty") or 0, ss.get("lf_unit"),
                ss.get("lf_stored"), eat_by.isoformat() if eat_by else None, None, (ss.get("lf_note") or ""),
                ok="남은 음식을 등록했어요.")
    if ok:
        ss["lf_name"] = ""
        ss["lf_note"] = ""


def _lf_used(left_id: int) -> None:
    run(svc_left.mark_used, left_id, ok="먹은 것으로 기록했어요.")


def _lf_discard(left_id: int) -> None:
    run(svc_left.discard, left_id, ok="버린 것으로 기록했어요.")


def _lf_remove(left_id: int) -> None:
    run(svc_left.remove, left_id, ok="기록을 지웠어요.")


def _lf_assign(left_id: int, slots: list) -> None:
    label = ss.get(f"lf_slot_{left_id}")
    match = [s for s in slots if _slot_text(s) == label]
    if not match:
        flash("연결할 끼니를 골라 주세요.", True)
        return
    ok, _ = run(svc_left.assign, left_id, match[0]["entry_id"], ok="다음 끼니에 연결했어요.")
    if ok:
        ss.pop("shop_sync_flag", None)


def _lf_unassign(left_id: int) -> None:
    run(svc_left.unassign, left_id, ok="연결을 풀었어요.")


def _slot_text(s: dict) -> str:
    d = dt.date.fromisoformat(s["date"])
    return f'{d.month}/{d.day}({"월화수목금토일"[d.weekday()]}) {s["meal_label"]} · {", ".join(s["menus"][:2])}'


def _entry_text(entry_id: int) -> str:
    with db.session() as c:
        e = repo.get_entry(c, entry_id)
    if not e:
        return "삭제된 끼니"
    d = dt.date.fromisoformat(e["date"])
    return f'{d.month}/{d.day} {e.get("meal_label", "")}'


# ------------------------------------------------------------------ 남은 음식: 안전 기준 + AI 활용법 (v1)
def _leftover_safety(r: dict) -> None:
    """보관·재가열 안전 안내: food_safety 기준표에서 만들어요 (AI 판단이 아니에요)"""
    import food_safety
    lines = food_safety.notes(r["item_name"], r.get("days_left"))
    bad = r.get("days_left") is not None and r["days_left"] < 0
    st.markdown(f'<div class="mm-safety{" bad" if bad else ""}"><b>보관·재가열 안전 (식약처·USDA 기준)</b>'
                + "<br>".join(escape(t) for t in lines) + '</div>', unsafe_allow_html=True)


def _leftover_ai_section(items: list):
    """'AI 활용법 받기' 버튼과 결과. 반환: {left_id: 결과 항목} 또는 None"""
    if not items:
        return None
    ui_suggest.run_pending("left", int(ss.get("people") or 2), items)
    res, err = ui_suggest.result("left"), ui_suggest.error("left")
    why = ui_suggest.unavailable_text()
    if why:
        st.markdown(f'<div class="mm-aireport warn"><b>지금은 AI 활용법을 받을 수 없어요</b><span>{escape(why)} '
                    '아래 참고 팁과 안전 안내는 그대로 볼 수 있어요.</span></div>', unsafe_allow_html=True)
    st.button("AI 로 다시 받기" if res else "AI 활용법 받기", key="sg_left_go", type="secondary" if res else "primary",
              on_click=ui_suggest.request, args=("left", bool(res)), disabled=bool(why))
    st.markdown('<div class="mm-cap">기한이 지난 음식은 AI 에 보내지 않고 버리기를 안내해요. 어울리는 요리가 없으면 그대로 데워 드시라고 해요.</div>',
                unsafe_allow_html=True)
    if err:
        st.markdown(f'<div class="mm-aireport warn"><b>활용법을 받지 못했어요</b><span>{escape(err)}</span></div>',
                    unsafe_allow_html=True)
    if not res:
        return None
    return {o["item"]["left_id"]: o for o in res["items"]}


def _leftover_ai_ideas(o: dict) -> None:
    if not o["usable"]:
        return                           # 안전 안내(버리기)가 이미 위에 있어요
    if not o["ideas"]:
        text = "그대로 데워 드시는 게 가장 좋아요." if o["keep_as_is"] else "어울리는 새 요리를 찾지 못했어요. 그대로 데워 드세요."
        st.markdown(f'<div class="mm-rec"><h4><span class="mm-aibadge">AI</span>활용법</h4>{escape(text)}</div>',
                    unsafe_allow_html=True)
        return
    parts = []
    for idea in o["ideas"]:
        calc = idea["calc"]
        extra = ui_suggest.calc_lines(calc) if (calc["uses"] or calc["missing"]) else ""
        unk = (f'<div class="line"><em>가격표에 없어 계산에서 뺀 재료</em> {escape(", ".join(idea["unknown"]))}</div>'
               if idea["unknown"] else "")
        parts.append(f'<div class="mm-reco"><b>{escape(idea["title"])}</b> <span class="sub">약 {idea["minutes"]}분</span>'
                     f'<div class="line">{escape(idea["how"])}</div>{extra}{unk}</div>')
    st.markdown('<div class="mm-rec"><h4><span class="mm-aibadge">AI</span>이렇게 먹어 보세요</h4></div>' + "".join(parts),
                unsafe_allow_html=True)


def _home_left_ai(H) -> None:
    """홈 '남은 음식'의 AI 활용법 받기: 남은 음식 화면으로 가서 기존 AI 활용법 기능을 바로 실행해요"""
    ui_suggest.request("left", False)
    H.go("leftover")


def home_leftover_card(H) -> None:
    """홈 '남은 음식': 권장 소비 기한이 급한 순으로 대표 3개 + 보관 정보. 카드를 누르면 남은 음식 관리로 가요.
    데이터는 기존 남은 음식(leftover) 표와 안전 기준(food_safety)을 그대로 써요"""
    import food_safety
    items = svc_left.list_items(("open", "planned"))
    items.sort(key=lambda r: (r["days_left"] is None, r["days_left"] if r["days_left"] is not None else 0, r["item_name"]))
    with st.container(horizontal=True, key="lf_home_head"):
        st.markdown('<div class="mm-sectitle">남은 음식</div>', unsafe_allow_html=True)
        st.button("전체 보기", key="lf_home_all", on_click=H.go, args=("leftover",))
    if not items:
        st.markdown('<div class="mm-card"><div class="hd"><b>남은 음식이 없어요</b></div>'
                    '<div class="sub">먹고 남은 음식을 등록하면 권장 소비 기한과 안전한 보관·재가열 방법, '
                    'AI 활용법을 알려 드려요.</div></div>', unsafe_allow_html=True)
        st.button("남은 음식 등록하기", key="lf_home_add", on_click=H.go, args=("leftover",))
        return
    rows = ""
    for r in items[:3]:
        when = f'보관 {r["stored_on"][5:].replace("-", "/")} · 권장 소비 {r["eat_by"][5:].replace("-", "/")}'
        if r["state"] == "planned":
            when += " · 다음 끼니에 연결됨"
        tip = ""
        if r["days_left"] is not None and r["days_left"] <= 0:      # 오늘까지·기한 지남은 안전 안내 한 줄
            tip = f'<div class="tip{" bad" if r["days_left"] < 0 else ""}">{escape(food_safety.notes(r["item_name"], r["days_left"])[0])}</div>'
        dd = "" if r["dday"] in ("-", "D-Day") else " · " + r["dday"]
        rows += (f'<div class="row"><div class="nm"><b>{escape(r["item_name"])}</b> <small>{fnum(r["qty"])}{escape(r["unit"])}</small>'
                 f'{badge(r["status"], r["status_label"] + dd)}</div><div class="dt">{when}</div>{tip}</div>')
    more = f'<div class="more">외 {len(items) - 3}개</div>' if len(items) > 3 else ""
    with st.container(key="leftcard"):
        st.markdown(f'<div class="mm-leftcard">{rows}{more}</div>', unsafe_allow_html=True)
        st.button("남은 음식 관리 열기", key="lf_home_open", on_click=H.go, args=("leftover",))
    usable = [r for r in items if r["days_left"] is None or r["days_left"] >= 0]
    why = ui_suggest.unavailable_text()
    st.button("AI 활용법 받기", key="lf_home_ai", on_click=_home_left_ai, args=(H,), disabled=bool(why) or not usable,
              help=why or ("기한이 지난 음식만 있어요. 버려 주세요." if not usable else "남은 음식으로 만들 요리를 AI 가 추천해요"))


def page_leftover(H) -> None:
    H.topbar("남은 음식", "home")
    show_flash(H)
    st.markdown('<div class="mm-h1">남은 음식, 버리지 말고 먹어요</div>'
                '<div class="mm-sub">권장 소비 기한은 음식 종류로 짐작한 값이에요. 직접 정할 수도 있어요.</div>', unsafe_allow_html=True)
    recs = svc_left.recommend()
    planned = svc_left.list_items(("planned",))
    slots = svc_cook.upcoming_slots()
    if not recs and not planned:
        nodata("남은 음식이 없어요", "식단 상세 화면 아래에서 '남은 음식 등록하기'를 누르거나, 아래 '직접 등록'으로 넣어 보세요.")
    ai = _leftover_ai_section([rec["item"] for rec in recs])
    for rec in recs:
        r = rec["item"]
        st.markdown(f'<div class="mm-frow"><div class="top"><div class="nm">{escape(r["item_name"])}'
                    f'<small>{fnum(r["qty"])}{escape(r["unit"])}</small></div>{badge(r["status"], r["status_label"] + (" · " + r["dday"] if r["dday"] not in ("-", "D-Day") else ""))}</div>'
                    f'<div class="dt">보관 {escape(r["stored_on"])} · 권장 소비 {escape(r["eat_by"])}</div></div>', unsafe_allow_html=True)
        _leftover_safety(r)
        got = (ai or {}).get(r["left_id"])
        if got is not None:
            _leftover_ai_ideas(got)
        elif rec["ideas"]:              # AI 결과가 없을 때만: 미리 정해 둔 참고 팁 (추천 메뉴로 저장하지 않아요)
            st.markdown('<div class="mm-rec"><h4>참고 팁</h4>' + "<br>".join(escape(i["text"]) for i in rec["ideas"]) + '</div>',
                        unsafe_allow_html=True)
        with st.container(horizontal=True, key=f"lf_btns_{r['left_id']}"):
            st.button("먹었어요", key=f"lf_used_{r['left_id']}", type="primary", on_click=_lf_used, args=(r["left_id"],))
            st.button("버렸어요", key=f"lf_dis_{r['left_id']}", on_click=_lf_discard, args=(r["left_id"],))
            st.button("기록 삭제", key=f"lf_del_{r['left_id']}", on_click=_lf_remove, args=(r["left_id"],))
        usable = [s for s in slots if s["date"] <= r["eat_by"]]
        if usable:
            ss.setdefault(f"lf_slot_{r['left_id']}", _slot_text(usable[0]))
            st.selectbox("다음 끼니에 연결", [_slot_text(s) for s in usable], key=f"lf_slot_{r['left_id']}")
            st.button("이 끼니에서 먹기", key=f"lf_as_{r['left_id']}", on_click=_lf_assign, args=(r["left_id"], usable))
        else:
            st.markdown('<div class="mm-cap">권장 소비 기한 안에 조리 전인 식단이 없어요.</div>', unsafe_allow_html=True)
    if planned:
        st.markdown('<div class="mm-h3">다음 끼니에 연결해 둔 것</div>', unsafe_allow_html=True)
        for r in planned:
            where = _entry_text(r["used_entry_id"]) if r["used_entry_id"] else ""
            st.markdown(f'<div class="mm-shoprow"><div class="t"><b>{escape(r["item_name"])} {fnum(r["qty"])}{escape(r["unit"])}</b>'
                        f'<small>{escape(where)}에서 먹기로 했어요</small></div></div>', unsafe_allow_html=True)
            st.button("연결 풀기", key=f"lf_un_{r['left_id']}", on_click=_lf_unassign, args=(r["left_id"],))

    with st.expander("직접 등록"):
        ss.setdefault("lf_name", "")
        ss.setdefault("lf_qty", 1.0)
        ss.setdefault("lf_unit", "인분")
        ss.setdefault("lf_stored", dt.date.today())
        ss.setdefault("lf_byuse", False)
        ss.setdefault("lf_by", dt.date.today() + dt.timedelta(days=3))
        ss.setdefault("lf_note", "")
        st.text_input("이름", key="lf_name", placeholder="예) 제육볶음", max_chars=60)
        with st.container(horizontal=True, key="lf_qrow"):
            st.number_input("수량", min_value=0.0, step=1.0, key="lf_qty", format="%g")
            st.selectbox("단위", ["인분", "개", "g", "ml", "팩"], key="lf_unit")
        st.date_input("보관한 날", key="lf_stored", format="YYYY/MM/DD")
        st.checkbox("소비 기한을 직접 정할게요", key="lf_byuse")
        if ss.lf_byuse:
            st.date_input("소비 기한", key="lf_by", format="YYYY/MM/DD")
        st.text_input("메모 (선택)", key="lf_note", max_chars=200)
        st.button("등록", key="lf_add", type="primary", on_click=_lf_add)

    old = svc_left.list_items(("used", "discarded"))
    if old:
        with st.expander(f"지난 기록 ({len(old)}개)"):
            for r in old:
                state = "먹었어요" if r["state"] == "used" else "버렸어요"
                st.markdown(f'<div class="mm-shoprow"><div class="t"><b>{escape(r["item_name"])}</b><small>{state} · 보관 {escape(r["stored_on"])}</small></div></div>',
                            unsafe_allow_html=True)


# ------------------------------------------------------------------ 취향
def _pf_like_off(name: str) -> None:
    run(prefs.set_like, name, 0)


def _pf_dislike_add() -> None:
    typed = (ss.get("pf_dis_txt") or "").strip()[:50]
    name = typed or ss.get("pf_dis_pick")
    if name and name != "고르기":
        ok, _ = run(prefs.set_like, name, -1, ok=f"'{name}' 은(는) 이제 AI 식단·추천에서 빼요.")
        if ok:
            ss["pf_dis_txt"] = ""


def _pf_save() -> None:
    mins = {"제한 없음": None, "15분 이내": 15, "30분 이내": 30, "45분 이내": 45, "60분 이내": 60}.get(ss.get("pf_min"))
    diff = {"제한 없음": None, "쉬움만": 1, "보통까지": 2}.get(ss.get("pf_diff"))
    run(prefs.save_limits, mins, diff, bool(ss.get("pf_learn")), ok="취향 설정을 저장했어요. 다음에 만드는 식단부터 적용돼요.")


def page_prefs(H) -> None:
    H.topbar("취향 설정", "mypage")
    show_flash(H)
    st.markdown('<div class="mm-h1">내 입맛에 맞춰 추천해요</div>'
                '<div class="mm-sub">좋아요·싫어요와 조리 시간·난이도를 AI 식단과 메뉴 추천에 함께 보내요. 바꾸면 다음 추천부터 바로 반영돼요.</div>',
                unsafe_allow_html=True)
    p = prefs.get_prefs()
    liked = sorted(n for n, v in p.items() if v == 1)
    disliked = sorted(n for n, v in p.items() if v == -1)

    st.markdown(f'<div class="mm-h3">좋아요한 메뉴 {len(liked)}개</div>', unsafe_allow_html=True)
    if not liked:
        nodata("아직 없어요", "메뉴 사진의 하트를 누르면 여기에 모여요.")
    for n in liked:
        with st.container(horizontal=True, key=f"pf_lrow_{n}"):
            st.markdown(f'<div class="mm-ing">{escape(n)}</div>', unsafe_allow_html=True)
            st.button("해제", key=f"pf_loff_{n}", on_click=_pf_like_off, args=(n,))

    st.markdown(f'<div class="mm-h3">싫어요한 메뉴 {len(disliked)}개</div>', unsafe_allow_html=True)
    st.markdown('<div class="mm-cap">싫어요한 메뉴는 AI 식단·홈 추천·냉장고 털기에서 항상 빠져요.</div>', unsafe_allow_html=True)
    for n in disliked:
        with st.container(horizontal=True, key=f"pf_drow_{n}"):
            st.markdown(f'<div class="mm-ing">{escape(n)}</div>', unsafe_allow_html=True)
            st.button("해제", key=f"pf_doff_{n}", on_click=_pf_like_off, args=(n,))
    ss.setdefault("pf_dis_pick", "고르기")
    st.selectbox("싫어요에 추가 (내가 먹었거나 AI 가 만든 메뉴)", ["고르기"] + [n for n in prefs.known_menus() if n not in disliked],
                 key="pf_dis_pick")
    st.text_input("또는 메뉴 이름을 직접 입력", key="pf_dis_txt", max_chars=50, placeholder="예) 가지무침")
    st.button("추가", key="pf_dis_add", on_click=_pf_dislike_add)

    st.markdown('<div class="mm-h3">조리 시간·난이도</div>', unsafe_allow_html=True)
    lim = prefs.get_limits()
    min_opts = ["제한 없음", "15분 이내", "30분 이내", "45분 이내", "60분 이내"]
    diff_opts = ["제한 없음", "쉬움만", "보통까지"]
    if "pf_min" not in ss:
        ss["pf_min"] = {15: "15분 이내", 30: "30분 이내", 45: "45분 이내", 60: "60분 이내"}.get(lim["max_minutes"], "제한 없음")
    if "pf_diff" not in ss:
        ss["pf_diff"] = {1: "쉬움만", 2: "보통까지"}.get(lim["max_difficulty"], "제한 없음")
    if "pf_learn" not in ss:
        ss["pf_learn"] = lim["use_learning"]
    st.selectbox("조리 시간", min_opts, key="pf_min")
    st.selectbox("난이도", diff_opts, key="pf_diff")
    st.checkbox("먹은 기록으로 취향을 학습해요 (자주 먹은 메뉴·종류 가산, 최근에 먹은 메뉴 감점)", key="pf_learn")
    st.button("저장", key="pf_save", type="primary", on_click=_pf_save)

    prof = prefs.profile()
    st.markdown('<div class="mm-h3">학습된 내 기록</div>', unsafe_allow_html=True)
    done = sorted(prof["done"].items(), key=lambda kv: (-kv[1], kv[0]))[:6]
    if not done:
        nodata("먹은 기록이 아직 없어요", "식단 상세에서 조리·식사 완료를 체크하면 여기에 쌓이고 추천에 반영돼요.")
    else:
        st.markdown('<div class="mm-ings">' + "".join(f'<span class="mm-ing">{escape(n)}<i>{c}번</i></span>' for n, c in done) + '</div>',
                    unsafe_allow_html=True)
        tags = sorted(prof["tags"].items(), key=lambda kv: -kv[1])[:4]
        if tags:
            st.markdown('<div class="mm-cap">자주 고른 종류: ' + ", ".join(f"{TAG_KO.get(t, t)}({c})" for t, c in tags) + "</div>", unsafe_allow_html=True)
    with st.expander("AI 에 이렇게 전달해요"):
        st.markdown('<div class="mm-tip">식단 생성·이번 건 어때요?·냉장고 털기·남은 음식 활용을 요청할 때 '
                    '좋아요한 메뉴는 "비슷한 종류를 우선", 싫어요한 메뉴는 "절대 넣지 않기"로 AI 에 알려 줘요. '
                    '싫어요·제외 재료·조리 시간·난이도는 AI 답을 받은 뒤 앱이 한 번 더 검사해서, 어긋난 메뉴는 보여 주지 않아요. '
                    '좋아요·싫어요·먹은 기록은 지우지 않고 따로 쌓여요 (해제해도 바꾼 기록은 남아요).</div>',
                    unsafe_allow_html=True)


# ------------------------------------------------------------------ 백업·복원
def _bk_now() -> None:
    ok, path = run(lambda: db.get_db().backup("manual"))
    if ok:
        flash(f"백업했어요: {path.name}")


def _bk_restore() -> None:
    label = ss.get("bk_pick")
    if not ss.get("bk_confirm"):
        flash("'되돌리기를 이해했어요'에 체크해 주세요.", True)
        return
    files = {p.name: p for p in db.get_db().list_backups()}
    if label not in files:
        flash("복원할 백업 파일을 골라 주세요.", True)
        return
    ok, _ = run(lambda: db.get_db().restore(files[label]))
    if ok:
        for k in ("shop_sync_flag", "fr_quick", "likes"):
            ss.pop(k, None)
        ss["bk_confirm"] = False
        flash(f"{label} 으로 되돌렸어요. 되돌리기 직전 상태도 'before_restore' 백업으로 남겨 뒀어요.")


def _bk_reset() -> None:
    groups = [g for g in svc_reset.GROUP_LABELS if ss.get(f"bk_rs_{g}")]
    if not groups:
        flash("초기화할 항목을 하나 이상 골라 주세요.", True)
        return
    if (ss.get("bk_rs_word") or "").strip() != "초기화":
        flash("확인 칸에 '초기화' 라고 적어 주세요.", True)
        return
    ok, res = run(svc_reset.reset, groups)
    if ok:
        for k in ("shop_sync_flag", "fr_quick", "likes", "ai_card"):
            ss.pop(k, None)
        if "meals" in groups:
            ss["last_plan"], ss["ai_report"] = None, None
        for g in svc_reset.GROUP_LABELS:
            ss[f"bk_rs_{g}"] = False
        ss["bk_rs_word"] = ""
        flash(f"초기화했어요. 지우기 전 상태는 '{res['backup'].name}' 으로 백업해 뒀어요. (위 '이 백업으로 되돌리기'로 되살릴 수 있어요)")


def _reset_section() -> None:
    st.markdown('<div class="mm-h3">기록 초기화</div>', unsafe_allow_html=True)
    st.markdown('<div class="mm-cap">고른 기록만 지워요. 메뉴·가격표·설정(테마, 제외 재료)·AI 가 만든 메뉴는 그대로예요. '
                '지우기 전에 자동으로 백업해 두니까, 잘못 지웠으면 그 백업으로 되돌리면 돼요.</div>', unsafe_allow_html=True)
    ok, cnt = run(svc_reset.counts)
    for g, label in svc_reset.GROUP_LABELS.items():
        n = sum(cnt[g].values()) if ok else 0
        st.checkbox(f"{label} · {n}건", key=f"bk_rs_{g}")
    st.text_input("확인: 아래 칸에 '초기화' 라고 적어 주세요", key="bk_rs_word", placeholder="초기화")
    st.button("고른 기록 초기화하기", key="bk_reset", on_click=_bk_reset)


def page_backup(H) -> None:
    H.topbar("데이터 백업·복원·초기화", "mypage")
    show_flash(H)
    cfg = config.load()
    d = db.get_db()
    size = d.path.stat().st_size / 1024 if d.path.exists() else 0
    kind = "Microsoft Access (.accdb)" if cfg.backend == "access" else "SQLite (.sqlite, 테스트용)"
    st.markdown(f'<div class="mm-card"><div class="hd"><b>데이터베이스</b></div>'
                f'<div class="rowt"><span>종류</span><span>{kind}</span></div>'
                f'<div class="rowt"><span>파일</span><span style="word-break:break-all;text-align:right">{escape(str(d.path))}</span></div>'
                f'<div class="rowt"><span>크기</span><span>{size:,.0f} KB</span></div></div>', unsafe_allow_html=True)
    st.markdown('<div class="mm-cap">위치는 mogmukji.ini 의 [database] path 에서 바꿔요. 하루에 한 번 앱을 열 때 자동으로 백업해요.</div>', unsafe_allow_html=True)
    st.button("지금 백업하기", key="bk_now", type="primary", on_click=_bk_now)
    backups = d.list_backups()
    st.markdown(f'<div class="mm-h3">백업 파일 {len(backups)}개</div>', unsafe_allow_html=True)
    if not backups:
        nodata("백업이 아직 없어요", "'지금 백업하기'를 눌러 보세요.")
        _reset_section()
        return
    names = [p.name for p in backups]
    ss.setdefault("bk_pick", names[0])
    if ss.bk_pick not in names:
        ss.bk_pick = names[0]
    st.selectbox("되돌릴 백업", names, key="bk_pick")
    st.checkbox("되돌리면 지금 데이터가 이 백업의 시점으로 바뀐다는 걸 이해했어요", key="bk_confirm")
    st.button("이 백업으로 되돌리기", key="bk_restore", on_click=_bk_restore)
    st.markdown('<div class="mm-cap">되돌리기 직전의 현재 파일은 자동으로 한 번 더 백업해 둬요. Access 파일을 다른 프로그램에서 열어 둔 상태면 실패할 수 있어요.</div>',
                unsafe_allow_html=True)
    _reset_section()
