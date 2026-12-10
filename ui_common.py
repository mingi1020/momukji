"""모먹지? 새 화면들이 같이 쓰는 도구 (알림 메시지, 상태 배지, 막대 차트 HTML)

- 서비스 함수를 부르다 오류가 나면(값 오류, DB 오류) 앱이 멈추지 않고 화면 위에 쉬운 문구로 보여줘요.
- 차트는 외부 라이브러리 없이 HTML/CSS 로 그려서 앱 디자인(라이트/다크, 테마)을 그대로 따라가요.
"""

from html import escape

import streamlit as st

import icons
from db import DatabaseError

ss = st.session_state

STATUS_ICON = {"ok": "check", "soon": "clock", "today": "clock", "expired": "x", "none": "info", "done": "check"}


def video_link(name: str) -> str:
    """레시피 아래에 붙이는 '유튜브에서 영상 보기' 링크(HTML). 새 탭으로 열려요."""
    import recipes
    url = escape(recipes.video_search_url(name), quote=True)
    return (f'<a class="mm-yt" href="{url}" target="_blank" rel="noopener noreferrer">'
            f'<span class="mm-ico">{icons.svg_markup("external", 16)}</span>유튜브에서 “{escape(name)}” 영상 찾아보기</a>')


def flash(text: str, warn: bool = False) -> None:
    """다음에 그려지는 화면 맨 위에 보여줄 알림을 쌓아 둔다 (버튼 콜백 안에서 써요)"""
    ss.setdefault("flash", []).append((text, warn))


def show_flash(H) -> None:
    for text, warn in ss.pop("flash", []):
        H.notice(text, warn)


def run(fn, *args, ok=None, **kwargs):
    """서비스 함수를 안전하게 부른다. 성공하면 (True, 결과), 쉬운 오류가 나면 알림을 쌓고 (False, None)"""
    try:
        result = fn(*args, **kwargs)
    except (ValueError, DatabaseError) as e:
        flash(str(e), True)
        return False, None
    if ok:
        flash(ok)
    return True, result


def badge(code: str, label: str, size: int = 13) -> str:
    return f'<span class="mm-st {code}"><span class="mm-ico">{icons.svg_markup(STATUS_ICON.get(code, "info"), size)}</span>{escape(label)}</span>'


def fnum(x) -> str:
    return f"{round(float(x), 2):g}"


def won(n) -> str:
    return f"{int(round(n)):,}원"


def pct(x) -> str:
    return f"{x * 100:.0f}%"


def nodata(title: str, text: str) -> None:
    st.markdown(f'<div class="mm-nodata"><b>{escape(title)}</b>{escape(text)}</div>', unsafe_allow_html=True)


# ------------------------------------------------------------------ 차트
def _nice_max(v: float) -> int:
    if v <= 0:
        return 1000
    step = 10 ** (len(str(int(v))) - 1)
    for m in (1, 2, 2.5, 5, 10):
        if v <= m * step:
            return int(m * step)
    return int(10 * step)


def won_axis(v: int) -> str:
    return f"{v:,}원" if v < 10000 else f"{v / 10000:g}만원"


def column_chart(rows: list, names=("장보기", "외식·배달"), title="", sub="") -> str:
    """세로 막대(2개 항목 쌓기). rows: [{label, tip, a, b, show_label}]  a=장보기(색1), b=외식·배달(색2)"""
    peak = _nice_max(max((r["a"] + r["b"] for r in rows), default=0))
    h = 130.0
    cols, xl = "", ""
    for r in rows:
        ha = r["a"] / peak * h
        hb = r["b"] / peak * h
        segs = ""
        if r["b"] > 0:
            segs += f'<div class="seg s2 top" style="height:{max(hb, 2):.1f}px"></div>'
        if r["a"] > 0:
            top = "" if r["b"] > 0 else " top"
            segs += f'<div class="seg s1{top}" style="height:{max(ha, 2):.1f}px"></div>'
        cols += (f'<div class="mm-col" tabindex="0" aria-label="{escape(r["tip"])}"><span class="tip">{escape(r["tip"])}</span>'
                 f'<div class="stack">{segs}</div></div>')
        xl += f'<span>{escape(r["label"]) if r.get("show_label") else ""}</span>'
    legend = (f'<div class="mm-legend2"><span><i style="background:var(--s1)"></i>{escape(names[0])}</span>'
              f'<span><i style="background:var(--s2)"></i>{escape(names[1])}</span></div>')
    table = "".join(f'<tr><td>{escape(r["tip_label"])}</td><td>{r["a"]:,}</td><td>{r["b"]:,}</td><td>{r["a"] + r["b"]:,}</td></tr>' for r in rows)
    return (f'<div class="mm-viz"><div class="ttl">{escape(title)}</div><div class="sub">{escape(sub)}</div>{legend}'
            f'<div class="mm-cols"><span class="ymax">{won_axis(peak)}</span>{cols}</div><div class="mm-xl">{xl}</div></div>'), table


def hbar_chart(items: list, title: str = "", sub: str = "") -> str:
    """가로 막대(한 가지 색). items: [{name, price, share}] - 막대 끝에는 비중(%) 한 가지 숫자만, 금액은 마우스를 올리면 나와요"""
    top = max((i["share"] for i in items), default=0) or 1
    rows = ""
    for i in items:
        w = i["share"] / top * 100
        rows += (f'<div class="mm-hbar" tabindex="0"><span class="nm">{escape(i["name"])}</span>'
                 f'<span class="tr"><i style="width:{w:.1f}%"></i></span><span class="v">{pct(i["share"])}</span>'
                 f'<span class="tip">{escape(i["name"])} {i["price"]:,}원 · {pct(i["share"])}</span></div>')
    return f'<div class="mm-viz"><div class="ttl">{escape(title)}</div><div class="sub">{escape(sub)}</div>{rows}</div>'


def value_table(headers: list, rows: list) -> str:
    head = "".join(f"<th>{escape(h)}</th>" for h in headers)
    body = "".join("<tr>" + "".join(f"<td>{escape(str(c))}</td>" for c in r) + "</tr>" for r in rows)
    return f'<table class="mm-vtable"><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>'
