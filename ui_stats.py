"""모먹지? 가계부 화면 (v0.6, 예전 소비 분석)

숫자는 전부 DB 에 저장된 기록(구매 완료, 외식·배달 금액, 조리한 끼니)에서만 계산해요. 기록이 없으면 '데이터 없음'을 보여주고
가짜 통계를 만들지 않아요. (계산 규칙은 svc_stats.py 맨 위 설명을 보세요.)
위젯 key 는 sa_ 로 시작해요.
"""

import calendar
import datetime as dt
from html import escape

import streamlit as st

import svc_stats
from ui_common import column_chart, fnum, hbar_chart, nodata, pct, show_flash, value_table, won

ss = st.session_state
MODES = ["일별", "주별", "월별"]


def _shift(delta: int) -> None:
    y, m = (int(x) for x in ss.sa_month.split("-"))
    m += delta
    if m == 0:
        y, m = y - 1, 12
    elif m == 13:
        y, m = y + 1, 1
    ss.sa_month = f"{y:04d}-{m:02d}"


def _line(label: str, value: str, sub: str = "") -> str:
    """(2026-12-10 심플) 요약 한 줄: 왼쪽 이름(+작은 설명), 오른쪽 값"""
    return (f'<div class="rowl"><span>{escape(label)}{f"<small>{escape(sub)}</small>" if sub else ""}</span>'
            f'<b>{escape(value)}</b></div>')


def _empty(title: str, sub: str) -> None:
    """(2026-12-10 심플) 큰 회색 상자 대신 한 줄 안내 (페이지 전체가 빈 경우는 nodata 를 그대로 써요)"""
    st.markdown(f'<div class="mm-emptyline"><b>{escape(title)}</b>{escape(sub)}</div>', unsafe_allow_html=True)


def _rows_for(mode: str, y: int, m: int) -> tuple:
    """차트에 넣을 막대들 [{label, tip, tip_label, a, b, show_label}] 와 제목"""
    first, last = svc_stats.month_range(y, m)
    if mode == "일별":
        data = {r["key"]: r for r in svc_stats.series(first, last, "day")}
        n = calendar.monthrange(y, m)[1]
        rows = []
        for d in range(1, n + 1):
            iso = f"{y:04d}-{m:02d}-{d:02d}"
            r = data.get(iso, {"grocery": 0, "dining": 0})
            rows.append({"label": str(d), "tip_label": f"{m}/{d}", "a": r["grocery"], "b": r["dining"],
                         "tip": f'{m}/{d} 장보기 {r["grocery"]:,}원 · 외식·배달 {r["dining"]:,}원', "show_label": d == 1 or d % 5 == 0})
        return rows, f"{y}년 {m}월 일별 지출"
    if mode == "주별":
        d0 = dt.date(y, m, 1)
        start = d0 - dt.timedelta(days=d0.weekday())
        end = dt.date(y, m, calendar.monthrange(y, m)[1])
        data = {r["key"]: r for r in svc_stats.series(start.isoformat(), end.isoformat(), "week")}
        rows, cur = [], start
        while cur <= end:
            r = data.get(cur.isoformat(), {"grocery": 0, "dining": 0})
            lab = f"{cur.month}/{cur.day}~"
            rows.append({"label": lab, "tip_label": f"{lab} 주", "a": r["grocery"], "b": r["dining"],
                         "tip": f'{lab} 주 장보기 {r["grocery"]:,}원 · 외식·배달 {r["dining"]:,}원', "show_label": True})
            cur += dt.timedelta(days=7)
        return rows, f"{y}년 {m}월 주별 지출 (월요일 시작)"
    months = []
    yy, mm = y, m
    for _ in range(6):
        months.append((yy, mm))
        yy, mm = (yy - 1, 12) if mm == 1 else (yy, mm - 1)
    months.reverse()
    first = svc_stats.month_range(*months[0])[0]
    data = {r["key"]: r for r in svc_stats.series(first, svc_stats.month_range(*months[-1])[1], "month")}
    rows = []
    for (yy, mm) in months:
        r = data.get(f"{yy:04d}-{mm:02d}", {"grocery": 0, "dining": 0})
        rows.append({"label": f"{mm}월", "tip_label": f"{yy}년 {mm}월", "a": r["grocery"], "b": r["dining"],
                     "tip": f'{yy}년 {mm}월 장보기 {r["grocery"]:,}원 · 외식·배달 {r["dining"]:,}원', "show_label": True})
    return rows, "최근 6개월 월별 지출"


def page_stats(H) -> None:
    H.topbar("가계부", "home")
    show_flash(H)
    today = dt.date.today()
    ss.setdefault("sa_month", f"{today.year:04d}-{today.month:02d}")
    y, m = (int(x) for x in ss.sa_month.split("-"))
    with st.container(horizontal=True, key="calhead"):
        st.button("이전 달", key="ic_calprev", on_click=_shift, args=(-1,), help="이전 달")
        st.markdown(f'<div class="mm-calmonth">{y}년 {m}월</div>', unsafe_allow_html=True)
        st.button("다음 달", key="ic_calnext", on_click=_shift, args=(1,), help="다음 달")

    ov = svc_stats.month_overview(y, m)
    if not ov["has_data"]:
        nodata("이 달에는 가계부 기록이 없어요",
               "장보기에서 '구매 완료'를 누르거나, 영수증으로 재료를 넣거나, 식단 상세에서 외식·배달을 기록하면 여기에 쌓여요.")
        st.button("장보기로 가기", key="sa_go_shop", type="primary", on_click=H.go, args=("shoplist",))
        return

    sp, mb, sv = ov["spend"], ov["meal"], ov["savings"]
    # 1) 이번 달 쓴 돈 (큰 숫자) + 예산 막대
    bar = ""
    if sp["budget"]:
        used = max(0.0, min(1.0, (sp["actual"] or 0) / sp["budget"]))
        left = sp["budget"] - (sp["actual"] or 0)
        bar = (f'<div class="mm-ledbar"><i style="width:{used * 100:.0f}%" class="{"over" if left < 0 else ""}"></i></div>'
               f'<div class="mm-ledsub">예산 {won(sp["budget"])} 중 {pct(used)} 썼어요 · '
               + (f'남은 돈 <b>{won(left)}</b>' if left >= 0 else f'<b class="over">{won(-left)} 넘었어요</b>') + '</div>')
    st.markdown(f'<div class="mm-ledtop"><small>{m}월에 쓴 돈</small><b>{won(sp["actual"] or 0)}</b>'
                f'<div class="mm-ledsub">장보기 {won(sp["grocery"])} · 외식·배달 {won(sp["dining"])}</div>{bar}</div>',
                unsafe_allow_html=True)
    # 2) 지출 내역 (날짜별, 최신 순)
    rows = svc_stats.ledger(ov["first"], ov["last"])
    st.markdown(f'<div class="mm-h3">지출 내역 <small>{len(rows)}건</small></div>', unsafe_allow_html=True)
    html, day = "", None
    wd = "월화수목금토일"
    for r in rows:
        if r["date"] != day:
            day = r["date"]
            d = dt.date.fromisoformat(day)
            html += f'<div class="mm-ledday">{d.month}월 {d.day}일 {wd[d.weekday()]}요일</div>'
        amt = won(r["amount"]) if r["amount"] is not None else '<span class="na">금액 미입력</span>'
        html += (f'<div class="mm-ledrow k-{r["kind"]}"><span class="tg">{escape(r["label"])}</span>'
                 f'<span class="tt"><b>{escape(r["title"])}</b>'
                 + (f'<small>{escape(r["detail"])}</small>' if r["detail"] and r["count"] > 1 else "")
                 + f'</span><span class="am">{amt}</span></div>')
    st.markdown(f'<div class="mm-ledger">{html}</div>' if html else "", unsafe_allow_html=True)
    if not rows:
        _empty("이 달에는 지출 내역이 없어요.", "끼니 기록만 있고 금액이 있는 지출은 아직 없어요.")

    # 3) 이번 달 요약 (예전 통계: 한 끼에 쓴 돈, 기간별 지출, 재료별 비중, 지난달 비교, 아낀 돈)
    st.markdown('<div class="mm-h3">이번 달 요약</div>', unsafe_allow_html=True)
    # (2026-12-10 심플) 숫자 상자 두 개 -> 선 하나짜리 줄 두 개
    st.markdown('<div class="mm-ledsum">'
                + _line("한 끼에 쓴 돈", won(mb["per_meal"]) if mb["per_meal"] is not None else "금액 기록 없음",
                        f'금액을 아는 {mb["known"]}끼 기준')
                + _line("1인 한 끼", won(mb["per_person"]) if mb["per_person"] is not None else "금액 기록 없음", "한 끼, 1인 기준")
                + '</div>', unsafe_allow_html=True)
    if mb["unknown"]:
        st.markdown(f'<div class="mm-cap">금액을 알 수 없는 끼니 {mb["unknown"]}건은 평균에서 뺐어요. (식단 상세에서 실제 금액을 입력하면 반영돼요.)</div>',
                    unsafe_allow_html=True)
    st.markdown(f'<div class="mm-cap">끼니 {mb["meals"]}번 · 집밥 {mb["home"]}번 · 외식·배달 {mb["dining"]}번</div>', unsafe_allow_html=True)

    # 기간별 지출 차트
    ss.setdefault("sa_mode", "일별")
    st.segmented_control("기간 단위", MODES, key="sa_mode", label_visibility="collapsed")
    rows, title = _rows_for(ss.sa_mode if ss.sa_mode in MODES else "일별", y, m)
    html, table = column_chart(rows, title=title, sub="장보기는 구매일, 외식·배달은 먹은 날 기준이에요. 막대를 누르거나 올리면 금액이 보여요.")
    if sum(r["a"] + r["b"] for r in rows) == 0:
        _empty("이 기간에는 지출 기록이 없어요.", "다른 기간 단위를 골라 보세요.")
    else:
        st.markdown(html, unsafe_allow_html=True)
        with st.expander("표로 보기"):
            st.markdown('<table class="mm-vtable"><thead><tr><th>기간</th><th>장보기</th><th>외식·배달</th><th>합계</th></tr></thead>'
                        f'<tbody>{table}</tbody></table>', unsafe_allow_html=True)

    # 재료별 비중
    sh = ov["share"]
    if sh["total"]:
        st.markdown(hbar_chart(sh["items"], "재료별 지출 비중", f'장보기 {won(sh["total"])} 중 (구매 기록 기준)'), unsafe_allow_html=True)
        with st.expander("분류별 비중 보기"):
            st.markdown(value_table(["분류", "금액", "비중"], [(c["name"], won(c["price"]), pct(c["share"])) for c in sh["categories"]]), unsafe_allow_html=True)
    else:
        _empty("재료별 비중 데이터 없음.", "'구매 완료'로 기록한 재료가 있어야 계산해요.")

    # 지난달 비교
    st.markdown('<div class="mm-h3">지난달과 비교</div>', unsafe_allow_html=True)
    diff = ov["month_diff"]
    if diff is None:
        _empty("지난달 기록이 없어요.", "지난달 지출 기록이 있어야 비교할 수 있어요.")
    else:
        more = diff["amount"] > 0
        word = "더 썼어요" if more else "덜 썼어요" if diff["amount"] < 0 else "같아요"
        st.markdown('<div class="mm-ledsum">' + _line("지난달 지출", won(ov["prev_spend"]["actual"]))
                    + _line("이번 달 지출", won(sp["actual"]))
                    + _line("차이", f'{won(abs(diff["amount"]))} {word} ({pct(abs(diff["rate"]))})') + '</div>',
                    unsafe_allow_html=True)

    # 절약
    st.markdown('<div class="mm-h3">얼마나 아꼈을까요?</div>', unsafe_allow_html=True)
    lines = ""
    if sv["vs_budget"] is not None:
        word = "아꼈어요" if sv["vs_budget"] >= 0 else "넘겼어요"
        rate = f' ({pct(abs(sv["vs_budget_rate"]))})' if sv["vs_budget_rate"] is not None else ""
        lines += _line("예산 대비", f'{won(abs(sv["vs_budget"]))} {word}{rate}')
    if sv["vs_eatout"] is not None:
        word = "아꼈어요" if sv["vs_eatout"] >= 0 else "더 들었어요"
        rate = f' ({pct(abs(sv["vs_eatout_rate"]))})' if sv["vs_eatout_rate"] is not None else ""
        lines += _line(f'외식 대비 (집밥 {sv["home_meals"]}끼)', f'{won(abs(sv["vs_eatout"]))} {word}{rate}')
    if lines:
        st.markdown(f'<div class="mm-ledsum">{lines}</div>', unsafe_allow_html=True)
        st.markdown(f'<div class="mm-cap">외식 대비는 1인 한 끼 {won(sv["eatout_price"])}을 외식 가격으로 가정한 값이에요. '
                    '집밥으로 먹고 금액을 아는 끼니만 계산해요. 가정 금액은 mogmukji.ini 의 eatout_per_meal 에서 바꿀 수 있어요.</div>', unsafe_allow_html=True)
    else:
        _empty("절약 금액을 계산할 기록이 없어요.", "집밥을 조리·식사로 기록하거나, 식단에 연결된 끼니의 지출이 있어야 계산해요.")
