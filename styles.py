"""모먹지? 화면 꾸미기(CSS) - 연한 허브 그린 + 둥근 카드 스타일 (v0.5, 새 목업)

- 색을 바꾸고 싶으면 아래 THEMES(포인트 색 4가지) 와 LIGHT / DARK(기본 색) 값만 바꾸세요.
- 위젯마다 key 를 붙이면 Streamlit이 .st-key-<key> 라는 CSS 클래스를 자동으로 달아줘요.
  이 파일의 CSS는 그 클래스(st-key-...)로 특정 버튼·상자를 찾아서 꾸밉니다.
- 아이콘은 icons.py 의 SVG를 mask 로 입혀서, 글자색을 따라 색이 바뀌어요.
"""

from icons import data_uri

# ---------------------------------------------------------------- 색
LIGHT = {
    "bg": "#F6FAF2", "card": "#FFFFFF", "text": "#1F2A22", "muted": "#5F6E63", "line": "#E4ECDD",
    "deep": "#2B4A33", "like": "#F0524F", "yellow": "#F2B91B", "purple": "#A58BDA", "sky": "#4FA3D9",
    "warn-bg": "#FDE7E1", "warn-text": "#B33A28", "shadow": "rgba(40, 70, 45, .10)", "ink": "#2F3B31",
    # 상태 색: caution=주의(임박 D-2~3, 예산 90% 이상), ok=여유 (글자/바탕 대비 4.5 이상)
    "caution-bg": "#FEF3C7", "caution-text": "#92400E", "ok-bg": "#E1F1D4", "ok-text": "#2F6B3A",
    "s1": "#257de0", "s2": "#f47230",
    "memo": "#FFE07A", "memoink": "#33433A",      # 홈 '오늘' 메모지
}
DARK = {
    "bg": "#1A1D1A", "card": "#262A26", "text": "#F2F6F1", "muted": "#9AA79D", "line": "#353B36",
    "deep": "#CFE8D3", "like": "#FF7A66", "yellow": "#F2B91B", "purple": "#A58BDA", "sky": "#6BB8EA",
    "warn-bg": "#3B2420", "warn-text": "#FF9A86", "shadow": "rgba(0, 0, 0, .35)", "ink": "#DCE8DD",
    "caution-bg": "#3A2F14", "caution-text": "#FBBF24", "ok-bg": "#2F4A36", "ok-text": "#9BE0A6",
    "s1": "#338ced", "s2": "#e76624",
    "memo": "#E9C75C", "memoink": "#2A2E22",
}

# 테마 화면의 테마 색 4가지. dot=점 색, 나머지는 라이트/다크 모드별 (accent=포인트, soft=연한 바탕, on=포인트 위 글자)
THEMES = {
    # 냉장고 문 메모 (2026-12-10 시안): 차가운 흰 바탕 + 짙은 잉크 + 노란 메모지 한 곳, 글꼴은 Pretendard 하나
    "memo":   {"label": "기본", "dot": "#FFE07A",
               "light": {"accent": "#33433A", "soft": "#E4E9E6", "on": "#FFFFFF",
                         "bg": "#F2F4F3", "card": "#FFFFFF", "text": "#33433A", "muted": "#646F69", "line": "#DCE2DE",
                         "deep": "#33433A", "ink": "#33433A", "warn-text": "#B4472F", "shadow": "rgba(40, 55, 45, .08)",
                         "s1": "#33433A", "s2": "#D29A1E"},
               "dark":  {"accent": "#E3E9E5", "soft": "#2F3833", "on": "#1D2421",
                         "bg": "#1D2421", "card": "#252D29", "text": "#E3E9E5", "muted": "#A3ADA7", "line": "#343D38",
                         "deep": "#E3E9E5", "ink": "#E3E9E5", "warn-text": "#F08A6C", "shadow": "rgba(0, 0, 0, .35)",
                         "s1": "#C9D3CD", "s2": "#E9C75C"}},
    "herb":   {"label": "허브 그린", "dot": "#4F9D5C",
               "light": {"accent": "#3F7F4C", "soft": "#E1F1D4", "on": "#FFFFFF"},
               "dark":  {"accent": "#6CC27C", "soft": "#2F4A36", "on": "#10200F"}},
    "orange": {"label": "오렌지", "dot": "#F28A2E",
               "light": {"accent": "#E9791C", "soft": "#FDE8D0", "on": "#FFFFFF"},
               "dark":  {"accent": "#F5A04D", "soft": "#4B3723", "on": "#2A1805"}},
    "red":    {"label": "토마토", "dot": "#E5503C",
               "light": {"accent": "#DC4630", "soft": "#FCE0D9", "on": "#FFFFFF"},
               "dark":  {"accent": "#F07A68", "soft": "#4B2C28", "on": "#2E0F0A"}},
    "yellow": {"label": "레몬", "dot": "#F2C21B",
               "light": {"accent": "#D9A400", "soft": "#FFF2BF", "on": "#2B2400"},
               "dark":  {"accent": "#F2CF4A", "soft": "#4A4322", "on": "#2B2400"}},
}

# Jua=제목·로고, Do Hyeon=큰 숫자(식비·개수), Pretendard=본문 (Pretendard 는 Google Fonts 에 없어서 jsDelivr 에서 받아요)
FONT_IMPORT = ('@import url("https://fonts.googleapis.com/css2?family=Do+Hyeon&family=Jua&display=swap");'
               '@import url("https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/variable/pretendardvariable-dynamic-subset.min.css");')

# 아이콘 버튼: 위젯 key -> 아이콘 이름 (key 가 ic_ 로 시작하면 '글자 없는 동그란 아이콘 버튼'이 됩니다)
ICON_BUTTONS = {
    "ic_back": "chevron-left", "ic_gear": "settings", "ic_prev": "chevron-left", "ic_next": "chevron-right",
    "ic_calprev": "chevron-left", "ic_calnext": "chevron-right", "ic_sheetclose": "x", "ic_frsheetclose": "x",
    "ic_minus": "minus", "ic_plus": "plus", "ic_bell": "bell",
}
# 마이페이지 목록 줄: 위젯 key -> 아이콘 이름
LIST_ROWS = {
    "my_calendar": "calendar", "my_history": "clock", "my_pantry": "package", "my_exclude": "ban",
    "my_alerts": "bell", "my_info": "info",
    "my_cook": "chef-hat", "my_stats": "chart", "my_left": "package", "my_prefs": "sliders", "my_backup": "database",
    "my_theme": "palette",
    # 테마 화면의 화면 모드 줄
    "tmode_light": "sun", "tmode_dark": "moon", "tmode_system": "monitor",
}
# 보관 중인 재료 줄은 냉장고 아이콘으로 바꿔요 (my_pantry)
LIST_ROWS["my_pantry"] = "refrigerator"
# 작은 알약 버튼(soft_) 중 앞에 아이콘이 붙는 것: key -> 아이콘 이름
SOFT_ICONS = {"soft_fridge": "refrigerator", "soft_cook": "chef-hat", "soft_shop2": "cart", "soft_stats": "chart",
              "soft_left": "package", "soft_refresh": "refresh"}
NAV_ICONS = ["home", "utensils", "refrigerator", "cart", "wallet"]   # 홈 / 식단 / 냉장고 / 장보기 / 가계부 (순서를 안 넘겨줄 때)

BASE_CSS = """
/* ---------- 기본 화면 ---------- */
header[data-testid="stHeader"], [data-testid="stToolbar"], #MainMenu, footer { display: none !important; }
html, body, .stApp, [data-testid="stAppViewContainer"], [data-testid="stMain"], section.main { scrollbar-width: none; -ms-overflow-style: none; }
html::-webkit-scrollbar, body::-webkit-scrollbar, .stApp::-webkit-scrollbar, [data-testid="stAppViewContainer"]::-webkit-scrollbar,
[data-testid="stMain"]::-webkit-scrollbar, section.main::-webkit-scrollbar { display: none; width: 0; }
.stApp { background: var(--bg) !important; font-family: "Pretendard Variable", "Pretendard", "Noto Sans KR", "Malgun Gothic", sans-serif; }
.block-container, [data-testid="stMainBlockContainer"] { max-width: 520px; padding: 18px 18px 130px !important; }
.st-key-cssholder { display: none !important; }
.st-key-bottomnav, .st-key-daysheet, .st-key-sheethead, .st-key-sheetbody { box-sizing: border-box; }
.stApp h1, .stApp h2, .stApp h3, .stApp p, .stApp label, .stApp li,
.stApp [data-testid="stMarkdownContainer"], .stApp [data-testid="stWidgetLabel"] * { color: var(--text); }
.stApp [data-testid="stElementContainer"] { min-width: 0; }

/* ---------- 글자 ---------- */
.mm-display { font-family: "Jua", "Malgun Gothic", sans-serif; font-weight: 400; letter-spacing: -0.3px; }
/* 큰 숫자(식비·개수): Do Hyeon + 숫자 폭 고정(tabular-nums) 으로 금액이 세로로 반듯하게 줄 서요 */
.mm-stats b, .mm-kpi b, .mm-count b { font-family: "Do Hyeon", "Pretendard Variable", "Malgun Gothic", sans-serif; font-weight: 400 !important;
  font-size: 22px !important; letter-spacing: 0; font-variant-numeric: tabular-nums; }
.mm-hbar .v, .mm-vtable td, .mm-cols .ymax { font-variant-numeric: tabular-nums; }
/* 상태 글자 색: 색만으로 구분하지 말고 D-1, 초과 같은 글자와 함께 써요 */
.mm-ok { color: var(--ok-text); } .mm-caution { color: var(--caution-text); } .mm-over { color: var(--warn-text); }
.mm-h1 { font-size: 24px; font-weight: 800; line-height: 1.3; color: var(--text); margin: 14px 0 2px; }
.mm-sub { font-size: 15px; color: var(--muted); margin-bottom: 14px; }
.mm-h3 { font-size: 17px; font-weight: 800; color: var(--text); margin: 24px 0 10px; }
.mm-meta { font-size: 13px; color: var(--muted); margin-bottom: 12px; }
.mm-ico { display: inline-flex; vertical-align: -3px; }
.mm-notice { background: var(--soft); color: var(--text); border-radius: 16px; padding: 12px 16px; margin: 10px 0; font-size: 14px; font-weight: 700; }
.mm-notice.warn { background: var(--warn-bg); color: var(--warn-text); }

/* ---------- 위쪽 바: 뒤로가기 / 제목 / 오른쪽 아이콘 ---------- */
.st-key-topbar, .st-key-hometop { align-items: center !important; flex-wrap: nowrap !important; gap: 0 !important; min-height: 46px; margin-bottom: 4px; }
.st-key-topbar > div:nth-child(2), .st-key-hometop > div:nth-child(2) { flex: 1 1 auto !important; }
.st-key-topbar > div:nth-child(1), .st-key-topbar > div:nth-child(3) { flex: none !important; }
.mm-topbar-title { text-align: center; font-size: 18px; font-weight: 800; color: var(--text); }
.mm-spacer { width: 42px; height: 42px; }
.mm-brand { font-size: 32px; color: var(--deep); line-height: 1; }
.mm-brand b { color: var(--accent); font-weight: 400; }

/* ---------- 아이콘 버튼 공통: 글자 칸은 숨기고 아이콘은 버튼 한가운데에 ---------- */
[class*="st-key-ic_"] button > *, [class*="st-key-like"] button > * { display: none !important; }
[class*="st-key-ic_"] button, [class*="st-key-like"] button { position: relative; padding: 0 !important; line-height: 0; }
[class*="st-key-ic_"] button::before, [class*="st-key-like"] button::before {
  content: ""; position: absolute; inset: 0; margin: auto; width: 24px; height: 24px; background-color: currentColor;
  -webkit-mask: var(--icon) center / contain no-repeat; mask: var(--icon) center / contain no-repeat; }
[class*="st-key-ic_"] button { width: 42px; height: 42px; min-height: 42px; border-radius: 50% !important; border: 0 !important;
  background: transparent !important; color: var(--text) !important; box-shadow: none !important; }
[class*="st-key-ic_"] button:hover { background: var(--soft) !important; }
[class*="st-key-ic_"] button:disabled { opacity: .3; }
.st-key-ic_sheetclose button, .st-key-ic_frsheetclose button { background: var(--soft) !important; }

/* ---------- 버튼 공통 ---------- */
.stApp .stButton button { border-radius: 14px; border: 1px solid var(--line); background: var(--card); color: var(--text); font-weight: 700; }
.stApp .stButton button:hover { border-color: var(--accent); color: var(--accent); }
.stApp .stButton button[kind="primary"], .stApp .stButton button[data-testid="stBaseButton-primary"] {
  background: var(--accent); border-color: var(--accent); color: var(--on); border-radius: 999px; padding: 10px 22px; }
.stApp .stButton button[kind="primary"]:hover, .stApp .stButton button[data-testid="stBaseButton-primary"]:hover { color: var(--on); filter: brightness(1.06); }
.stApp button p, .stApp button [data-testid="stMarkdownContainer"] { color: inherit !important; }
.stApp .stButton, .stApp [data-testid="stButton"] { width: 100%; }

/* 연한 초록 큰 버튼 (장보기 보기, 다른 메뉴 보기 등) */
[class*="st-key-soft_"] button { width: 100%; height: 54px; border: 0 !important; border-radius: 999px !important; background: var(--soft) !important;
  color: var(--text) !important; font-size: 16px; font-weight: 800; gap: 8px; }
[class*="st-key-soft_"] button::before, [class*="st-key-soft_"] button::after { content: ""; width: 20px; height: 20px; background-color: currentColor;
  -webkit-mask: var(--icon) center / contain no-repeat; mask: var(--icon) center / contain no-repeat; flex: none; display: none; }
.st-key-soft_shop button::before { display: block; }
.st-key-soft_next button::after, .st-key-soft_compare button::after { display: block; }
.st-key-soft_shop button { order: 0; }

/* ---------- 스플래시 (첫 화면) ---------- */
.mm-splash { text-align: center; padding: 56px 0 0; }
.mm-splash .logo { font-size: 74px; color: var(--deep); line-height: 1.1; transform: rotate(-4deg); margin: 8px 0 18px; text-shadow: 0 3px 0 rgba(255, 255, 255, .6); }
.mm-splash .logo b { color: var(--accent); font-weight: 400; }
.mm-splash .tag { font-size: 20px; color: var(--text); margin-top: 14px; }
.mm-splash .mascot { display: flex; justify-content: center; }
.st-key-splash_go button { width: 100%; height: 56px; border-radius: 999px !important; font-size: 17px; font-weight: 800; }
/* (2026-12-10) 시작하기 버튼을 가운데로: 칸을 꽉 채우고, 버튼은 최대 320px 로 가운데 */
.st-key-splash_go { width: 100% !important; display: flex !important; justify-content: center !important; }
.st-key-splash_go .stButton, .st-key-splash_go > div { width: min(320px, 100%) !important; }
.st-key-splash_go button { width: 100% !important; }

/* ---------- 홈 ---------- */
.mm-banner { position: relative; display: flex; align-items: center; justify-content: space-between; gap: 8px; min-height: 104px; overflow: hidden;
  background: var(--soft); border-radius: 22px; padding: 16px 12px 16px 20px; margin: 10px 0 14px; }
.mm-banner .tx { font-size: 17px; font-weight: 700; line-height: 1.5; color: var(--text); }
.mm-banner .tx .mm-ico { color: var(--accent); }
.mm-banner svg.mascot, .mm-banner img.mascot { flex: none; }
.st-key-homechips { gap: 10px !important; flex-wrap: nowrap !important; }
[class*="st-key-chip_"] button { height: 50px; border-radius: 999px !important; background: var(--card) !important; border: 1px solid var(--line) !important;
  color: var(--text) !important; font-size: 15px; font-weight: 700; gap: 8px; justify-content: center; padding: 0 14px !important; }
[class*="st-key-chip_"] button::before, [class*="st-key-chip_"] button::after { content: ""; width: 20px; height: 20px; background-color: currentColor; flex: none;
  -webkit-mask: var(--icon) center / contain no-repeat; mask: var(--icon) center / contain no-repeat; }
[class*="st-key-chip_"] button::after { width: 18px; height: 18px; opacity: .65; -webkit-mask-image: var(--chev); mask-image: var(--chev); }
.st-key-chip_people { flex: 0 0 auto; width: auto !important; }
.st-key-chip_range { flex: 1 1 auto; }
.st-key-secrow { align-items: center !important; justify-content: space-between !important; flex-wrap: nowrap !important; gap: 0 !important; margin: 22px 0 8px; }
.st-key-secrow > div { width: auto !important; flex: none !important; }
.mm-sectitle { font-size: 19px; font-weight: 800; color: var(--text); }
.mm-sectitle .mm-ico { color: var(--accent); margin-left: 4px; }
.st-key-more_btn button { border: 0 !important; background: transparent !important; color: var(--muted) !important; font-size: 13px; font-weight: 600; padding: 4px 0 4px 8px !important; gap: 2px; width: auto; }
.st-key-more_btn button::after { content: ""; width: 16px; height: 16px; background-color: currentColor; -webkit-mask: var(--chev) center / contain no-repeat; mask: var(--chev) center / contain no-repeat; }

.mm-photo { position: relative; overflow: hidden; width: 100%; height: 100%; border-radius: 16px; }
.mm-photo img { position: absolute; left: 50%; top: 50%; height: 150%; width: auto; aspect-ratio: 1; transform: translate(-50%, -50%); }
.st-key-feat { position: relative; gap: 0 !important; }
.mm-feat { position: relative; height: 176px; border-radius: 22px; overflow: hidden; }
.mm-feat .mm-photo { position: absolute; inset: 0; border-radius: 0; }
.mm-feat::after { content: ""; position: absolute; inset: 0; background: linear-gradient(180deg, rgba(0,0,0,0) 35%, rgba(0,0,0,.38) 100%); }
.mm-feat .tag { position: absolute; left: 12px; bottom: 12px; z-index: 2; background: rgba(255, 255, 255, .92); color: #2B4A33; font-size: 13px; font-weight: 800;
  border: 2px solid #3F7F4C; border-radius: 999px; padding: 4px 12px; }
.mm-feat .nm { position: absolute; right: 14px; bottom: 12px; z-index: 2; max-width: 62%; text-align: right; color: #FFFFFF; font-size: 18px; word-break: keep-all; font-weight: 800; line-height: 1.3;
  text-shadow: 0 2px 8px rgba(0, 0, 0, .55); }
.st-key-feat [class*="st-key-open_"] { position: absolute !important; inset: 0; z-index: 3; width: 100% !important; margin: 0 !important; }
.st-key-feat [class*="st-key-open_"] button, .st-key-feat [class*="st-key-open_"] > div { width: 100%; height: 100%; }
[class*="st-key-open_"] button { opacity: 0; width: 100%; height: 100%; min-height: 0; cursor: pointer; }
.st-key-feat [class*="st-key-likep_"], [class*="st-key-sugg_"] [class*="st-key-likep_"], .st-key-dphoto [class*="st-key-likep_"] {
  position: absolute !important; right: 8px; top: 8px; z-index: 5; width: auto !important; }
[class*="st-key-likep_"] button { width: 40px; height: 40px; min-height: 40px; border: 0 !important; background: transparent !important; box-shadow: none !important; }
[class*="st-key-likep_"] button::before { background-color: #FFFFFF; filter: drop-shadow(0 1px 3px rgba(0, 0, 0, .45)); }
.st-key-dots { justify-content: center !important; gap: 0 !important; flex-wrap: nowrap !important; margin-top: 8px; }
.st-key-dots > div { width: auto !important; flex: none !important; }
[class*="st-key-dot_"] button { width: 24px; height: 24px; min-height: 24px; padding: 0 !important; border: 0 !important; background: transparent !important; position: relative; }
[class*="st-key-dot_"] button > * { display: none !important; }
[class*="st-key-dot_"] button::before { content: ""; position: absolute; inset: 0; margin: auto; width: 9px; height: 9px; border-radius: 50%; background: var(--line); transition: all .2s ease; }
.st-key-suggrow { gap: 10px !important; flex-wrap: nowrap !important; }
[class*="st-key-sugg_"] { position: relative; flex: 1 1 0 !important; width: auto !important; min-width: 0; gap: 0 !important; }
.mm-sugg .ph { height: 92px; }
.mm-sugg .nm { font-size: 14px; font-weight: 700; color: var(--text); line-height: 1.35; margin-top: 6px; }

/* ---------- 식단 생성 ---------- */
.stApp [data-testid="stDateInput"] input { height: 52px; font-size: 16px; font-weight: 700; }
.stApp [data-baseweb="input"], .stApp [data-baseweb="base-input"] { border-radius: 14px !important; }
.stApp [data-baseweb="input"] { border: 1px solid var(--line) !important; background: var(--card) !important; }
.stApp [data-testid="stNumberInput"] input { font-size: 18px; font-weight: 800; height: 50px; background: var(--card) !important; }
.stApp [data-testid="stNumberInputStepUp"], .stApp [data-testid="stNumberInputStepDown"] { display: none !important; }
/* ---------- 식단 생성: 단계 표시 (1/3 단계 + 진행 막대 + 단계 이름) ---------- */
.mm-steps { margin: 6px 0 4px; }
.mm-steps .lbl { font-size: 14px; color: var(--muted); font-weight: 600; }
.mm-steps .lbl b { color: var(--accent); font-weight: 800; }
.mm-steps .bar { display: flex; gap: 6px; margin: 8px 0 6px; }
.mm-steps .bar span { flex: 1 1 0; height: 6px; border-radius: 999px; background: var(--line); transition: background .25s ease; }
.mm-steps .bar span.on { background: var(--accent); }
.mm-steps ol { display: flex; list-style: none; margin: 0; padding: 0; }
.mm-steps li { flex: 1 1 0; text-align: center; font-size: 12px; color: var(--muted); margin: 0; }
.mm-steps li.done { color: var(--text); }
.mm-steps li.on { color: var(--accent); font-weight: 800; }
/* 아래 '이전 / 다음' 버튼 줄 */
.st-key-gennav { flex-wrap: nowrap !important; gap: 10px !important; margin-top: 22px; }
.st-key-gennav > div { flex: 1 1 0 !important; width: auto !important; min-width: 0; }
.st-key-gennav button { width: 100%; height: 56px; min-height: 56px; border-radius: 999px !important; font-size: 17px; font-weight: 800; }
.st-key-gennav .st-key-gen_prev button { background: var(--card) !important; border: 1px solid var(--line) !important; color: var(--text) !important; }
.st-key-gennav .st-key-gen button { margin-top: 0; }
/* 끼니 선택 (점심 / 저녁): 고른 쪽은 포인트 색으로 채우고 체크 표시, 안 고른 쪽은 흰 바탕 + 흐린 글자
   (Streamlit 의 segmented_control 은 버전마다 '선택됨' 표시 방식이 달라서, 직접 만든 버튼 + 선택 상태 CSS 로 바꿨어요.
    어떤 버튼이 선택됐는지는 build_css 의 meal_sel 이 정해요) */
.st-key-mealrow { flex-wrap: nowrap !important; gap: 10px !important; }
.st-key-mealrow > div { flex: 1 1 0 !important; width: auto !important; min-width: 0; }
.st-key-mealrow button { width: 100%; height: 52px; min-height: 52px; border-radius: 999px !important; gap: 6px;
  border: 2px solid var(--line) !important; background: var(--card) !important; color: var(--muted) !important;
  font-size: 16px; font-weight: 700; box-shadow: none !important; transition: background .15s ease, border-color .15s ease, color .15s ease; }
.st-key-mealrow button:hover { border-color: var(--accent) !important; color: var(--text) !important; }
.st-key-mealrow button::before { content: ""; display: none; width: 18px; height: 18px; background-color: currentColor;
  -webkit-mask: var(--check) center / contain no-repeat; mask: var(--check) center / contain no-repeat; }
/* 인원 스테퍼: [ - ]  2명  [ + ] */
.st-key-stepper { align-items: center !important; justify-content: center !important; flex-wrap: nowrap !important; gap: 22px !important; margin: 26px 0 10px; }
.st-key-stepper > div { width: auto !important; flex: none !important; }
.st-key-stepper [class*="st-key-ic_"] button { width: 56px; height: 56px; min-height: 56px; background: var(--soft) !important; color: var(--accent) !important; }
.st-key-stepper [class*="st-key-ic_"] button:hover { filter: brightness(.96); }
.st-key-stepper [class*="st-key-ic_"] button:disabled { background: var(--line) !important; color: var(--muted) !important; opacity: .55; }
.mm-stepval { font-size: 40px; font-weight: 800; color: var(--text); text-align: center; min-width: 96px; line-height: 1; }
.mm-stepval small { font-size: 18px; font-weight: 700; color: var(--muted); margin-left: 4px; }
/* AI 식단 추천: 'AI' 배지와 검증 결과 카드 */
.mm-aibadge { display: inline-flex; align-items: center; justify-content: center; min-width: 26px; height: 20px;
  padding: 0 6px; margin-right: 6px; border-radius: 999px; background: var(--accent); color: var(--on);
  font-size: 11px; font-weight: 800; letter-spacing: .02em; vertical-align: middle; }
.mm-aireport { display: flex; flex-direction: column; gap: 4px; background: var(--soft); border: 1px solid var(--line);
  border-radius: 18px; padding: 12px 16px; margin: 6px 0 10px; font-size: 14px; color: var(--text); }
.mm-aireport b { display: flex; align-items: center; font-size: 15px; }
.mm-aireport small { color: var(--muted); font-size: 12px; }
.mm-aireport.warn { flex-direction: row; align-items: center; gap: 6px; background: var(--caution-bg); color: var(--caution-text); }
/* 식단을 만든 뒤 '이번 주 식단' 위에 나오는 예상 식재료비 카드 */
.mm-costcard { background: var(--card); border: 1px solid var(--line); border-radius: 18px; padding: 14px 16px; margin: 6px 0 14px; }
.mm-costcard .hd { display: flex; align-items: center; gap: 6px; font-size: 15px; font-weight: 800; color: var(--text); margin-bottom: 6px; }
.mm-costcard .hd .mm-ico { color: var(--accent); }
.mm-costcard .row { display: flex; justify-content: space-between; align-items: baseline; gap: 10px; padding: 5px 0; font-size: 14px; color: var(--text); }
.mm-costcard .row small { color: var(--muted); font-size: 12px; }
.mm-costcard .row b { font-size: 16px; font-weight: 800; white-space: nowrap; }
.mm-costcard .note { font-size: 12px; color: var(--muted); margin-top: 6px; }
.st-key-budgetrow { align-items: center !important; flex-wrap: nowrap !important; gap: 8px !important; }
.st-key-budgetrow > div:nth-child(2) { flex: 1 1 auto; min-width: 0; }
.st-key-budgetrow > div { width: auto; }
.mm-bchip { display: flex; align-items: center; gap: 6px; height: 50px; padding: 0 16px; border-radius: 999px; background: var(--soft); color: var(--text); font-size: 15px; font-weight: 700; white-space: nowrap; }
.mm-bchip .mm-ico { color: var(--accent); }
.mm-won { font-size: 16px; font-weight: 700; color: var(--text); }
.mm-hint { display: flex; align-items: center; gap: 8px; background: var(--soft); border-radius: 14px; padding: 12px 14px; margin-top: 10px; font-size: 14px; font-weight: 700; color: var(--text); }
.mm-hint .mm-ico { color: #E0A800; flex: none; }
.stApp [data-testid="stCheckbox"] label { gap: 10px; }
.stApp [data-testid="stCheckbox"] label p { font-size: 16px; font-weight: 600; }
[data-testid="stCheckbox"] label:has(input:checked) > span:first-child { background: var(--accent) !important; border-color: var(--accent) !important; }
[data-testid="stToggle"] label:has(input:checked) > div:first-child { background: var(--accent) !important; }
.st-key-gen button { width: 100%; height: 56px; min-height: 56px; margin-top: 8px; border-radius: 999px !important; font-size: 17px; font-weight: 800; gap: 8px;
  background: var(--accent) !important; border-color: var(--accent) !important; color: var(--on) !important; }
.st-key-gen button::after { content: ""; width: 20px; height: 20px; background-color: currentColor; -webkit-mask: var(--icon) center / contain no-repeat; mask: var(--icon) center / contain no-repeat; }

/* ---------- 이번 주 식단 ---------- */
.st-key-weekhead { align-items: center !important; justify-content: space-between !important; flex-wrap: nowrap !important; gap: 4px !important;
  background: var(--soft); border-radius: 16px; padding: 2px 4px; margin-bottom: 8px; }
.st-key-weekhead > div { width: auto !important; flex: none !important; }
.st-key-weekhead > div:nth-child(2) { flex: 1 1 auto !important; }
.mm-weeklabel { text-align: center; font-size: 16px; font-weight: 700; color: var(--text); }
.mm-weeklabel .mm-ico { color: var(--accent); margin-right: 6px; }
[class*="st-key-wrow_"] { position: relative; gap: 0 !important; margin: 7px 0; }
.mm-wrow { display: flex; align-items: center; gap: 12px; background: var(--card); border-radius: 18px; padding: 8px 52px 8px 14px; box-shadow: 0 1px 6px var(--shadow); min-height: 70px; }
.mm-wrow .dt { width: 34px; flex: none; text-align: center; line-height: 1.25; }
.mm-wrow .dt b { display: block; font-size: 17px; font-weight: 800; color: var(--text); }
.mm-wrow .dt span { font-size: 12px; color: var(--muted); }
.mm-wrow .ph { width: 62px; height: 52px; flex: none; }
.mm-wrow .tx { min-width: 0; font-size: 15px; font-weight: 800; color: var(--text); line-height: 1.35; }
.mm-wrow .tx small { display: block; font-size: 13px; font-weight: 500; color: var(--muted); }
.mm-wrow.empty { box-shadow: none; border: 1px dashed var(--line); background: transparent; }
.mm-wrow.empty .tx { color: var(--muted); font-weight: 600; }
[class*="st-key-wrow_"] [class*="st-key-open_"] { position: absolute !important; inset: 0 56px 0 0; z-index: 3; width: auto !important; margin: 0 !important; }
[class*="st-key-wrow_"] [class*="st-key-like_"] { position: absolute !important; right: 6px; top: 50%; transform: translateY(-50%); z-index: 5; width: auto !important; }
[class*="st-key-like_"] button { width: 40px; height: 40px; min-height: 40px; border: 0 !important; background: transparent !important; box-shadow: none !important; color: var(--muted); }
[class*="st-key-like_"] button:hover { color: var(--like); }
@keyframes mm-pop { 0% { transform: scale(1); } 35% { transform: scale(1.55); } 65% { transform: scale(.88); } 100% { transform: scale(1); } }
@keyframes mm-burst { 0% { transform: scale(.4); opacity: .8; } 100% { transform: scale(1.9); opacity: 0; } }

/* ---------- 메뉴 상세 ---------- */
.st-key-dphoto { position: relative; gap: 0 !important; }
.mm-dphoto { height: 214px; border-radius: 24px; overflow: hidden; position: relative; }
.mm-dphoto .mm-photo { border-radius: 0; }
.mm-dname { font-size: 24px; font-weight: 800; line-height: 1.35; color: var(--text); margin: 18px 0 12px; }
.mm-dchips { display: flex; gap: 10px; }
.mm-dchips span { display: inline-flex; align-items: center; gap: 8px; background: var(--soft); border-radius: 999px; padding: 11px 20px; font-size: 16px; font-weight: 700; color: var(--text); }
.mm-dchips .mm-ico { color: var(--text); }
.mm-step { display: flex; align-items: flex-start; gap: 12px; margin: 12px 0; font-size: 16px; line-height: 1.5; color: var(--text); }
.mm-step .n { width: 26px; height: 26px; border-radius: 50%; background: var(--soft); color: var(--accent); font-size: 13px; font-weight: 800; display: grid; place-items: center; flex: none; margin-top: 1px; }
.mm-stepgroup { font-size: 14px; font-weight: 800; color: var(--accent); margin: 18px 0 0; }
.mm-ings { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 8px; }
.mm-ing { background: var(--card); border: 1px solid var(--line); border-radius: 999px; padding: 6px 12px; font-size: 13px; color: var(--text); }
.mm-ing i { font-style: normal; color: var(--muted); margin-left: 4px; }
.st-key-mealpills { margin: 10px 0 0; }
.st-key-mealpills button { height: 40px; border-radius: 999px !important; }

/* ---------- 장보기 ---------- */
.mm-shophead { display: grid; grid-template-columns: 1fr 66px 86px; background: var(--soft); border-radius: 12px; padding: 10px 12px; font-size: 14px; font-weight: 700; color: var(--text); margin: 10px 0 4px; }
.mm-shophead span:nth-child(1) { padding-left: 34px; }
.mm-shophead span:nth-child(2) { text-align: center; }
.mm-shophead span:nth-child(3) { text-align: right; }
[class*="st-key-srow_"] { align-items: center !important; flex-wrap: nowrap !important; gap: 0 !important; border-bottom: 1px solid var(--line); padding: 2px 12px; min-height: 52px; }
[class*="st-key-srow_"] > div:nth-child(1) { flex: 1 1 auto !important; min-width: 0; width: auto !important; }
[class*="st-key-srow_"] > div:nth-child(2) { flex: none !important; width: 66px !important; }
[class*="st-key-srow_"] > div:nth-child(3) { flex: none !important; width: 86px !important; }
.mm-cell { font-size: 15px; color: var(--text); text-align: center; white-space: nowrap; }
.mm-cell.r { text-align: right; }
.mm-cell.done { color: var(--muted); text-decoration: line-through; }
[class*="st-key-srow_"] [data-testid="stCheckbox"] label p { font-size: 15px; font-weight: 500; }
.mm-total .l { font-size: 17px; font-weight: 800; color: var(--text); }
.mm-total .v { font-size: 26px; font-weight: 800; color: var(--accent); margin-top: 2px; }
.mm-total .c { font-size: 12px; color: var(--muted); margin-top: 2px; }
.st-key-totalrow { align-items: center !important; justify-content: space-between !important; flex-wrap: nowrap !important; gap: 8px !important; margin: 14px 0 6px; }
.st-key-totalrow > div { width: auto !important; flex: none !important; }
a.mm-coupang { display: inline-flex; align-items: center; justify-content: center; gap: 6px; height: 46px; padding: 0 18px; border-radius: 999px; background: var(--soft);
  color: var(--text) !important; font-size: 14px; font-weight: 700; text-decoration: none !important; white-space: nowrap; }
a.mm-coupang .mm-ico { color: var(--text); }
/* 장보기 목록: 재료별 구매 링크 */
.mm-buylinks { display: flex; align-items: center; flex-wrap: wrap; gap: 6px; margin-top: 8px; font-size: 12px; }
.mm-buylinks span { color: var(--muted); font-weight: 700; margin-right: 2px; }
.mm-buylinks a { display: inline-flex; align-items: center; min-height: 30px; padding: 0 12px; border-radius: 999px; background: var(--soft);
  color: var(--text) !important; text-decoration: none !important; font-weight: 700; }
.mm-buylinks a:hover { background: var(--line); }
.st-key-weekpills { margin: 4px 0 0; }
.st-key-weekpills button { height: 40px; border-radius: 999px !important; }

/* ---------- 마이페이지 ---------- */
.mm-mybanner { position: relative; display: flex; align-items: center; justify-content: space-between; background: var(--soft); border-radius: 24px; padding: 14px 18px 14px 12px; margin: 4px 0 14px; overflow: hidden; }
.mm-mybanner .tx { font-size: 19px; font-weight: 800; line-height: 1.5; color: var(--text); text-align: right; }
.mm-mybanner .tx .mm-ico { color: var(--accent); }
.mm-mybanner img.mascot { flex: none; display: block; }
.mm-splash img.mascot { display: block; max-width: 80vw; }
.mm-stats { display: grid; grid-template-columns: 1fr 1fr; background: var(--card); border-radius: 22px; padding: 18px 8px; box-shadow: 0 2px 10px var(--shadow); margin-bottom: 14px; }
.mm-stats > div { display: flex; align-items: center; gap: 12px; padding: 0 12px; }
.mm-stats > div + div { border-left: 1px solid var(--line); }
.mm-stats .mm-ico { color: var(--text); flex: none; }
.mm-stats small { display: block; font-size: 13px; color: var(--muted); }
.mm-stats b { font-size: 19px; font-weight: 800; color: var(--text); white-space: nowrap; }
.mm-stats .sv b { color: var(--accent); }
.mm-statnote { font-size: 12px; color: var(--muted); margin: 0 4px 14px; }
.st-key-mylist, [class*="st-key-themelist_"] { background: var(--card); border-radius: 22px; padding: 4px 6px; box-shadow: 0 2px 10px var(--shadow); gap: 0 !important; }
[class*="st-key-my_"] button, [class*="st-key-tmode_"] button, [class*="st-key-tcolor_"] button { position: relative;
  width: 100%; justify-content: flex-start; gap: 16px; height: 58px; padding: 0 14px !important; border: 0 !important; border-radius: 16px !important;
  background: transparent !important; color: var(--text) !important; font-size: 16px; font-weight: 500; text-align: left; }
[class*="st-key-my_"] button::before, [class*="st-key-tmode_"] button::before { content: ""; width: 24px; height: 24px; background-color: currentColor;
  -webkit-mask: var(--icon) center / contain no-repeat; mask: var(--icon) center / contain no-repeat; flex: none; }
[class*="st-key-my_"] button::after { content: ""; margin-left: auto; width: 20px; height: 20px; background-color: currentColor; opacity: .75;
  -webkit-mask: var(--chev) center / contain no-repeat; mask: var(--chev) center / contain no-repeat; flex: none; }
[class*="st-key-my_"] button:hover, [class*="st-key-tmode_"] button:hover, [class*="st-key-tcolor_"] button:hover { background: var(--soft) !important; }
/* 테마 화면: 색 줄 앞은 색깔 동그라미, 고른 줄 끝에는 체크 표시 */
[class*="st-key-tcolor_"] button::before { content: ""; width: 22px; height: 22px; margin: 0 1px; border-radius: 50%; background: var(--dot); flex: none; }
[class*="st-key-tmode_"] button::after, [class*="st-key-tcolor_"] button::after { content: ""; margin-left: auto; width: 22px; height: 22px; background-color: var(--accent);
  -webkit-mask: var(--check) center / contain no-repeat; mask: var(--check) center / contain no-repeat; flex: none; opacity: 0; }
/* 시스템 설정 모드일 때 홈의 달/해 아이콘: 기기 설정에 맞는 쪽만 보여요 */
.mm-sys-d { display: none !important; }
@media (prefers-color-scheme: dark) { .mm-sys-l { display: none !important; } .mm-sys-d { display: inline-flex !important; } }

/* ---------- 달력 + 날짜를 누르면 올라오는 창(바텀 시트) ---------- */
@keyframes mm-fade { from { opacity: 0; } to { opacity: 1; } }
@keyframes mm-sheet-up { from { transform: translate(-50%, 105%); } to { transform: translate(-50%, 0); } }
.st-key-calhead { justify-content: space-between !important; align-items: center !important; flex-wrap: nowrap !important; margin-bottom: 4px; }
.st-key-calhead > div { width: auto !important; flex: none !important; }
.mm-calmonth { font-family: "Jua", "Malgun Gothic", sans-serif; font-size: 24px; color: var(--text); text-align: center; }
.mm-dow { display: grid; grid-template-columns: repeat(7, 1fr); text-align: center; font-size: 12px; font-weight: 700; color: var(--muted); margin: 6px 0 4px; }
.st-key-calgrid { display: grid !important; grid-template-columns: repeat(7, 1fr); gap: 6px !important; }
.st-key-calgrid > div { min-width: 0; width: 100% !important; }
.st-key-calgrid .stButton button { width: 100%; height: 100%; aspect-ratio: 1 / 1.1; min-height: 0; padding: 0 0 10px !important; position: relative;
  border: 0 !important; border-radius: 16px !important; background: var(--card) !important; color: var(--text) !important; font-size: 14px; font-weight: 700; }
.st-key-calgrid .stButton button:disabled { background: transparent !important; opacity: .35; }
.st-key-calgrid .stButton button::after { content: ""; position: absolute; bottom: 8px; left: 50%; width: 6px; height: 6px; border-radius: 50%; transform: translateX(-50%); background: transparent; }
/* ---------- 홈 (v1 개편): 로고·알림·설정 / 달력 / 냉장고 카드 / 오늘의 식단 ---------- */
.st-key-homeicons { align-items: center !important; justify-content: flex-end !important; flex-wrap: nowrap !important; gap: 2px !important; width: auto !important; flex: none !important; }
.st-key-homeicons > div { width: auto !important; flex: none !important; }
.st-key-hometop > div:first-child { flex: 1 1 auto !important; min-width: 0; }
.st-key-hometop > div:nth-child(2) { flex: 0 0 auto !important; width: auto !important; }   /* 오른쪽 아이콘 묶음은 필요한 만큼만 */
.st-key-hometop .mm-brand { white-space: nowrap; }
.st-key-homecal { background: var(--card); border-radius: 22px; padding: 12px 10px 14px; box-shadow: 0 6px 18px var(--shadow); margin: 4px 0 8px; }
.st-key-homecal .mm-legend { margin: 10px 2px 2px; }
.st-key-homecal .mm-calmonth { font-size: 21px; }
/* 홈 로고 옆 작은 캐릭터 */
.mm-brand { display: inline-flex; align-items: center; }
.mm-logomascot { margin-left: 6px; transform: rotate(6deg) translateY(-2px); flex: none; }
/* 홈 달력 머리: '이번 주' 제목 + 주간 식단 / 월 보기 버튼 */
.st-key-homecalhead { align-items: center !important; justify-content: space-between !important; flex-wrap: nowrap !important; }
.st-key-homecalhead > div { width: auto !important; flex: none !important; }
.st-key-homecalbtns { gap: 6px !important; flex-wrap: nowrap !important; }
.st-key-homecalbtns button { min-height: 32px; height: 32px; padding: 0 12px !important; border-radius: 999px !important; font-size: 13px;
  background: var(--card) !important; border: 1px solid var(--line) !important; color: var(--text) !important; }
.mm-secsub { font-size: 13px; font-weight: 600; color: var(--muted); margin-left: 8px; }
.st-key-fridgecard { position: relative; gap: 0 !important; margin-bottom: 6px; }
.mm-fridgecard { display: flex; align-items: center; gap: 14px; background: var(--card); border-radius: 22px; padding: 14px 14px 14px 16px;
  box-shadow: 0 6px 18px var(--shadow); min-height: 112px; }
.mm-fridgecard .mm-fridgeart { flex: none; }
.mm-fridgecard .tx { display: flex; flex-direction: column; gap: 6px; flex: 1 1 auto; min-width: 0; }
.mm-fridgecard .ttl { font-size: 17px; color: var(--text); }
.mm-fridgecard .ttl small { font-size: 13px; color: var(--muted); font-weight: 600; margin-left: 4px; }
.mm-fridgecard .chips { display: flex; flex-wrap: wrap; gap: 6px; }
.mm-fridgecard .pl { background: var(--soft); color: var(--text); border-radius: 999px; padding: 3px 10px; font-size: 13px; }
.mm-fridgecard .pl b { color: var(--accent); }
.mm-fridgecard .warn { font-size: 13px; color: var(--warn-text); font-weight: 700; line-height: 1.45; }
.mm-fridgecard .ok, .mm-fridgecard .sub { font-size: 13px; color: var(--muted); line-height: 1.45; }
.mm-fridgecard .go { color: var(--muted); flex: none; }
/* 카드 전체를 덮는 투명 버튼 (냉장고 카드 · 남은 음식 카드 · 오늘의 식단 줄): 카드 어디를 눌러도 이동해요.
   Streamlit 이 버튼 칸을 글자 크기(fit-content)로 잡아서, 칸 너비·높이를 카드에 맞춰 늘려요 */
.st-key-fridgecard, .st-key-leftcard, [class*="st-key-todaymeal_"] { position: relative; gap: 0 !important; }
.st-key-home_fridge_open, .st-key-lf_home_open, [class*="st-key-today_open_"] {
  position: absolute !important; top: 0; left: 0; right: 0; bottom: 0; width: auto !important; height: auto !important;
  max-width: none !important; margin: 0 !important; z-index: 3; }
.st-key-home_fridge_open > *, .st-key-lf_home_open > *, [class*="st-key-today_open_"] > *,
.st-key-home_fridge_open button, .st-key-lf_home_open button, [class*="st-key-today_open_"] button {
  width: 100% !important; height: 100% !important; max-width: none !important; }
.st-key-home_fridge_open button, .st-key-lf_home_open button, [class*="st-key-today_open_"] button {
  background: transparent !important; border: 0 !important; color: transparent !important; box-shadow: none !important;
  border-radius: 22px !important; cursor: pointer; padding: 0 !important; min-height: 0 !important; }
.st-key-home_fridge_open button:hover, .st-key-lf_home_open button:hover, [class*="st-key-today_open_"] button:hover { background: rgba(0, 0, 0, .03) !important; }
.st-key-home_fridge_open button:focus-visible, .st-key-lf_home_open button:focus-visible,
[class*="st-key-today_open_"] button:focus-visible { outline: 3px solid var(--accent) !important; outline-offset: 2px; }
.st-key-fridgecard { margin-bottom: 6px; }
.st-key-fridgecard [data-testid="stMarkdownContainer"], .st-key-leftcard [data-testid="stMarkdownContainer"],
[class*="st-key-todaymeal_"] [data-testid="stMarkdownContainer"] { margin-bottom: 0 !important; }   /* 덮는 버튼이 카드 끝까지 닿게 */
[class*="st-key-todaymeal_"] { margin-bottom: 8px; }
.mm-todayrow { display: flex; align-items: center; gap: 12px; background: var(--card); border-radius: 18px; padding: 10px 12px;
  box-shadow: 0 4px 14px var(--shadow); }
.mm-todayrow .tx { display: flex; flex-direction: column; min-width: 0; }
.mm-todayrow .ml { font-size: 12px; font-weight: 800; color: var(--accent); }
.mm-todayrow b { font-size: 15px; color: var(--text); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.mm-todayrow small { font-size: 12px; color: var(--muted); }
[class*="st-key-today_open_"] button { border-radius: 18px !important; }
/* 홈 섹션 간격: 섹션마다 같은 위쪽 여백 */
[class*="st-key-homesec_"] { margin-top: 14px; gap: 8px !important; }
.st-key-lf_home_head { align-items: center !important; justify-content: space-between !important; flex-wrap: nowrap !important; }
.st-key-lf_home_head > div { width: auto !important; flex: none !important; }
/* 홈 섹션 제목: Streamlit 글 칸의 -16px 아래 여백 때문에 아래 카드와 겹치지 않게 */
[class*="st-key-homesec_"] [data-testid="stMarkdownContainer"]:has(> .mm-sectitle) { margin-bottom: 0 !important; }
[class*="st-key-homesec_"] .mm-sectitle { line-height: 1.4; }
.st-key-lf_home_all button { background: transparent !important; border: 0 !important; color: var(--muted) !important; font-size: 13px; min-height: 32px; }
.mm-leftcard { background: var(--card); border-radius: 22px; padding: 6px 16px; box-shadow: 0 6px 18px var(--shadow); }
.mm-leftcard .row { padding: 10px 0; border-bottom: 1px solid var(--line); }
.mm-leftcard .row:last-of-type { border-bottom: 0; }
.mm-leftcard .nm { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
.mm-leftcard .nm b { font-size: 15px; color: var(--text); }
.mm-leftcard .nm small { color: var(--muted); font-size: 12px; margin-right: auto; }
.mm-leftcard .dt { font-size: 12px; color: var(--muted); margin-top: 3px; }
.mm-leftcard .tip { font-size: 12px; color: var(--caution-text); background: var(--caution-bg); border-radius: 10px; padding: 5px 8px; margin-top: 6px; }
.mm-leftcard .tip.bad { color: var(--warn-text); background: var(--warn-bg); }
.mm-leftcard .more { font-size: 12px; color: var(--muted); padding: 4px 0 8px; }
/* 홈 위쪽 아이콘 3개(알림·설정·다크모드): 같은 40px 칸, 24px 아이콘, 같은 가운데 줄 */
.st-key-homeicons { height: 42px; align-items: center !important; gap: 4px !important; }
.st-key-homeicons > div, .st-key-homeicons .stElementContainer, .st-key-darkwrap > div {
  display: flex !important; align-items: center !important; height: 42px; margin: 0 !important; }
.st-key-homeicons [class*="st-key-ic_"] button { width: 40px; height: 40px; min-height: 40px; }
.st-key-homeicons .stButton { display: flex; align-items: center; height: 40px; line-height: 0; }
.st-key-homeicons .stButton > div { height: 40px; line-height: 0; }   /* (display 는 건드리지 않아요: 숨겨 둔 복제 버튼이 보이게 돼요) */
.st-key-homeicons [class*="st-key-ic_"] button::before { width: 24px; height: 24px; }
.st-key-darkwrap { height: 42px; gap: 2px !important; }
.st-key-darkwrap .mm-moon { width: 40px; height: 40px; align-items: center; justify-content: center; }
.st-key-darkwrap .mm-moon:not(.mm-sys-d) { display: inline-flex; }
.st-key-darkwrap [data-testid="stMarkdownContainer"], .st-key-darkwrap [data-testid="stMarkdownContainer"] p { margin: 0 !important; line-height: 0; }
.st-key-darkwrap .stCheckbox, .st-key-darkwrap [data-testid="stCheckbox"], .st-key-darkwrap label {
  margin: 0 !important; padding: 0 !important; min-height: 0 !important; display: flex !important; align-items: center !important; }
/* 냉장고 관리: 보관 위치 표시, 묶음 제목, 식단 사용 예정 */
.mm-place { display: inline-block; font-size: 11px; font-weight: 800; color: var(--accent); background: var(--soft); border-radius: 999px;
  padding: 2px 8px; margin-right: 6px; vertical-align: 2px; }
.mm-place.unset { color: var(--muted); background: var(--line); }
/* 냉장고 큰 유형 그림 타일 (3칸 x 2줄) */
.st-key-frgrp { display: grid !important; grid-template-columns: repeat(3, 1fr); gap: 8px !important; margin: 4px 0 10px; }
.st-key-frgrp > div { width: 100% !important; min-width: 0; }
.st-key-frgrp button { width: 100%; height: 92px; display: flex; flex-direction: column; align-items: center; justify-content: flex-end;
  gap: 2px; padding: 8px 4px 10px !important; border-radius: 20px !important; background: var(--tint) !important;
  border: 1px solid transparent !important; color: var(--text) !important; font-weight: 800; font-size: 13px; position: relative; }
.st-key-frgrp button::before { content: ""; display: block !important; width: 46px; height: 46px; background-size: contain;
  background-repeat: no-repeat; background-position: center; background-color: transparent !important; flex: none;
  -webkit-mask: none !important; mask: none !important; }
.st-key-frgrp button::after { content: ""; display: none; position: absolute; top: 9px; right: 11px; width: 9px; height: 9px;
  border-radius: 50%; background: var(--warn-text); }
.st-key-frgrp button p { font-size: 13px; font-weight: 800; white-space: nowrap; }
.mm-fridgecard .pl.gp { display: inline-flex; align-items: center; gap: 3px; }
.mm-fridgecard .pl.gp svg { flex: none; }
/* 가계부 */
.mm-ledtop { background: var(--card); border-radius: 22px; padding: 16px 18px; box-shadow: 0 6px 18px var(--shadow); margin: 6px 0 12px; }
.mm-ledtop small { color: var(--muted); font-weight: 700; font-size: 13px; }
.mm-ledtop > b { display: block; font-size: 34px; font-weight: 900; color: var(--deep); line-height: 1.2; margin: 2px 0 4px; }
.mm-ledsub { color: var(--muted); font-size: 13px; }
.mm-ledsub b { color: var(--deep); } .mm-ledsub b.over { color: var(--warn-text); }
.mm-ledbar { height: 10px; border-radius: 99px; background: var(--line); overflow: hidden; margin: 10px 0 6px; }
.mm-ledbar i { display: block; height: 100%; border-radius: 99px; background: var(--accent); }
.mm-ledbar i.over { background: var(--warn-text); }
.mm-ledger { background: var(--card); border-radius: 18px; padding: 4px 14px 10px; box-shadow: 0 4px 14px var(--shadow); margin-bottom: 12px; }
.mm-ledday { font-size: 12px; font-weight: 800; color: var(--muted); padding: 12px 0 4px; border-bottom: 1px solid var(--line); }
.mm-ledrow { display: flex; align-items: center; gap: 10px; padding: 10px 0; border-bottom: 1px dashed var(--line); }
.mm-ledrow:last-child { border-bottom: 0; }
.mm-ledrow .tg { flex: none; font-size: 11px; font-weight: 800; padding: 3px 8px; border-radius: 99px; background: var(--soft); color: var(--deep); }
.mm-ledrow.k-eatout .tg, .mm-ledrow.k-delivery .tg { background: rgba(180,168,220,.3); }
.mm-ledrow .tt { flex: 1; min-width: 0; display: flex; flex-direction: column; }
.mm-ledrow .tt b { font-size: 14px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.mm-ledrow .tt small { color: var(--muted); font-size: 12px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.mm-ledrow .am { flex: none; font-weight: 800; font-size: 14px; }
.mm-ledrow .am .na { color: var(--muted); font-weight: 600; font-size: 12px; }
.mm-h3 small { color: var(--muted); font-size: 13px; font-weight: 600; margin-left: 4px; }
[class*="st-key-fr_mvrow_"] { align-items: center !important; flex-wrap: nowrap !important; gap: 8px !important; margin-bottom: 6px; }
[class*="st-key-fr_mvrow_"] > div { width: auto !important; flex: none !important; }
/* 보관 위치 탭 줄: 남은 폭을 나눠 쓰고, 좁은 폰에서도 카드 밖으로 나가지 않게 줄어들어요 */
[class*="st-key-fr_mvrow_"] > div:last-child { flex: 1 1 0 !important; min-width: 0 !important; }
[class*="st-key-fr_mvrow_"] [data-testid="stButtonGroup"] { width: 100% !important; }
[class*="st-key-fr_mvrow_"] [data-testid="stMarkdownContainer"] { margin-bottom: 0 !important; }
.mm-mvlabel { margin: 0 !important; white-space: nowrap; }
@media (max-width: 360px) {      /* 아주 좁은 폰: '보관 위치' 글자를 버튼 위 한 줄로 */
  [class*="st-key-fr_mvrow_"] { flex-wrap: wrap !important; gap: 4px !important; }
  [class*="st-key-fr_mvrow_"] > div:last-child { flex: 1 1 100% !important; }
}
.mm-frgroup { margin: 16px 2px 6px; font-size: 14px; color: var(--muted); }
.mm-frgroup b { font-size: 16px; color: var(--text); margin-right: 4px; }
.mm-frgroup span { display: block; font-size: 12px; margin-top: 2px; }
.mm-frgroup.bad b { color: var(--warn-text); }
.mm-use { margin-top: 8px; background: var(--soft); border-radius: 12px; padding: 8px 10px; font-size: 12px; color: var(--text); }
.mm-use .hd { font-weight: 800; color: var(--accent); margin-bottom: 2px; }
.mm-use ul { margin: 0; padding-left: 16px; }
.mm-use li span { color: var(--muted); }
.mm-use li.more { color: var(--muted); list-style: none; margin-left: -16px; }
.mm-use .sum { margin-top: 4px; color: var(--muted); }
.mm-use .sum em { color: var(--warn-text); font-style: normal; font-weight: 700; }
.mm-legend { display: flex; gap: 14px; font-size: 12px; color: var(--muted); margin: 8px 2px; flex-wrap: wrap; }
.mm-legend i { display: inline-block; width: 8px; height: 8px; border-radius: 50%; margin-right: 5px; }
.st-key-drawerscrim, .st-key-sheetscrim, .st-key-fr_scrim { position: fixed !important; inset: 0; z-index: 1200; width: 100vw !important; animation: mm-fade .2s ease; }
.st-key-sheetscrim button, .st-key-fr_scrim button { width: 100vw; height: 100vh; border: 0 !important; border-radius: 0 !important; background: rgba(12, 30, 18, .5) !important; cursor: default; }
.st-key-sheetscrim button p, .st-key-fr_scrim button p { display: none; }
.st-key-daysheet, .st-key-fr_sheet { position: fixed !important; left: 50%; bottom: 0; transform: translateX(-50%); width: min(520px, 100vw); max-height: 88vh; overflow: hidden;
  display: flex; flex-direction: column; background: var(--bg); border-radius: 30px 30px 0 0; padding: 20px 18px 0; z-index: 1201; gap: 0 !important;
  animation: mm-sheet-up .32s cubic-bezier(.2, .8, .2, 1); box-shadow: 0 -18px 50px rgba(0, 0, 0, .3); }
.st-key-sheethead, .st-key-fr_sheethead { align-items: center !important; justify-content: space-between !important; flex-wrap: nowrap !important; gap: 8px !important; flex: none; padding-bottom: 4px; }
.st-key-sheethead > div, .st-key-fr_sheethead > div { width: auto !important; }
.st-key-sheetbody, .st-key-fr_sheetbody { overflow-y: auto; flex: 1 1 auto; min-height: 0; padding-bottom: 34px; }
/* 새 Streamlit 은 내용 칸을 한 겹 더 감싸요. 그 겹도 줄어들어야 창 안에서 스크롤되고 맨 아래 버튼이 잘리지 않아요 */
.st-key-daysheet div:has(.st-key-sheetbody), .st-key-fr_sheet div:has(.st-key-fr_sheetbody) { min-height: 0; flex: 1 1 auto; display: flex; flex-direction: column; }
.st-key-daysheet, .st-key-fr_sheet { max-height: 88dvh; }
.mm-sheet-date { font-family: "Jua", "Malgun Gothic", sans-serif; font-size: 28px; color: var(--text); }
.mm-sheet-sub { font-size: 13px; color: var(--muted); margin-bottom: 8px; }
.mm-mealcard { background: var(--card); border: 1px solid var(--line); border-radius: 24px; padding: 16px; margin: 10px 0; }
.mm-mealcard .hd { display: flex; align-items: center; justify-content: space-between; margin-bottom: 6px; }
.mm-mealcard .hd b { font-size: 16px; color: var(--text); }
.mm-mealcard .hd span { font-size: 12px; font-weight: 800; background: var(--soft); color: var(--text); border-radius: 999px; padding: 3px 10px; }
.mm-mealcard .mn { display: flex; align-items: center; gap: 10px; padding: 6px 0; font-weight: 600; font-size: 15px; color: var(--text); }
.mm-thumb { border-radius: 50%; display: block; flex: none; }

/* ---------- 식단 기록(예전 카드 모양) ---------- */
.mm-summary { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; background: var(--soft); border-radius: 22px; padding: 14px 16px; margin: 8px 0 4px; }
.mm-summary small { display: block; font-size: 12px; color: var(--muted); }
.mm-summary b { font-size: 16px; color: var(--text); }
.mm-pill { display: inline-block; background: var(--soft); color: var(--text); font-size: 12px; font-weight: 800; padding: 4px 12px; border-radius: 999px; margin-bottom: 10px; }
.mm-day { font-size: 13px; font-weight: 800; color: var(--accent); padding: 8px 0 4px; }
/* 식단 기록: 이 식단표에 끼니가 없는 날 (다른 식단표 끼니가 있으면 같이) */
.mm-dayempty { font-size: 13px; color: var(--muted); background: var(--card); border: 1px dashed var(--line); border-radius: 14px;
  padding: 8px 12px; margin: 6px 0; }
.mm-dayempty b { color: var(--text); }
.mm-dayempty .o { color: var(--text); margin-top: 3px; }
.mm-dayempty .o small { color: var(--muted); }
/* 장보기 탭: 재료 · 수량 · 용도 · 가격 */
.mm-shoplist { margin-top: 6px; }
.mm-slcat { font-size: 13px; font-weight: 800; color: var(--muted); margin: 14px 2px 6px; }
.mm-slrow { background: var(--card); border-radius: 16px; padding: 10px 14px; margin-bottom: 8px; box-shadow: 0 3px 10px var(--shadow); }
.mm-slrow .top { display: flex; align-items: center; gap: 6px; }
.mm-slrow .top b { font-size: 15px; color: var(--text); }
.mm-slrow .top .pr { margin-left: auto; font-weight: 800; color: var(--text); white-space: nowrap; }
.mm-slrow.have .top .pr { color: var(--muted); font-weight: 600; font-size: 13px; }
.mm-slrow .ln { display: flex; gap: 8px; font-size: 12px; color: var(--text); margin-top: 4px; line-height: 1.45; }
.mm-slrow .ln span { flex: none; width: 30px; color: var(--muted); font-weight: 700; }
.mm-slrow .ln b { color: var(--accent); }
.mm-menu { display: flex; align-items: center; gap: 10px; font-size: 15px; font-weight: 600; color: var(--text); padding: 6px 0; }
.mm-role { font-size: 11px; font-weight: 700; color: var(--muted); min-width: 46px; }
.mm-badge { font-size: 11px; background: var(--soft); color: var(--text); border-radius: 6px; padding: 1px 6px; margin-left: 6px; font-weight: 700; }
.mm-tablewrap { overflow-x: auto; background: var(--card); border: 1px solid var(--line); border-radius: 20px; padding: 6px 12px; }
.mm-table { width: 100%; border-collapse: collapse; font-size: 14px; color: var(--text); }
.mm-table th { text-align: left; font-size: 12px; color: var(--muted); padding: 10px 6px; border-bottom: 2px solid var(--line); white-space: nowrap; }
.mm-table td { padding: 10px 6px; border-bottom: 1px solid var(--line); vertical-align: top; }
.mm-table tr:last-child td { border-bottom: 0; }
.mm-table .r { text-align: right; white-space: nowrap; }
.mm-table .muted { color: var(--muted); font-size: 13px; }
.mm-table tfoot td { font-weight: 800; border-top: 2px solid var(--line); }

/* ---------- 상품 비교 ---------- */
.mm-basket { display: grid; grid-template-columns: repeat(auto-fit, minmax(130px, 1fr)); gap: 8px; margin: 6px 0 4px; }
.mm-basket .b { background: var(--card); border: 1px solid var(--line); border-radius: 20px; padding: 14px; }
.mm-basket .b.win { background: var(--soft); border-color: var(--accent); }
.mm-basket .m { font-size: 12px; font-weight: 800; color: var(--muted); }
.mm-basket .p { font-size: 20px; font-weight: 800; color: var(--text); }
.mm-basket .n { font-size: 11px; color: var(--muted); }
.mm-ingcard { background: var(--card); border: 1px solid var(--line); border-radius: 24px; padding: 16px; margin: 10px 0; }
.mm-ingcard .hd { display: flex; align-items: baseline; justify-content: space-between; margin-bottom: 8px; }
.mm-ingcard .hd b { font-size: 17px; color: var(--text); }
.mm-ingcard .hd span { font-size: 12px; color: var(--muted); }
.mm-offer { display: flex; align-items: center; gap: 10px; padding: 9px 0; border-top: 1px solid var(--line); }
.mm-offer .mall { font-size: 11px; font-weight: 800; padding: 3px 9px; border-radius: 999px; white-space: nowrap; }
.mm-offer .mall.c { background: #FFE4DB; color: #C2300A; }
.mm-offer .mall.k { background: #E8DDFF; color: #5B35B5; }
.mm-offer .mall.n { background: #DDF7C8; color: #2C7A12; }
.mm-offer .nm { flex: 1; min-width: 0; font-size: 13px; font-weight: 600; color: var(--text); line-height: 1.35; }
.mm-offer .nm small { display: block; font-weight: 500; color: var(--muted); font-size: 11px; }
.mm-offer .pr { text-align: right; white-space: nowrap; font-size: 13px; color: var(--text); }
.mm-offer .pr b { display: block; font-size: 15px; }
.mm-offer .best { background: var(--accent); color: var(--on); font-size: 10px; font-weight: 800; border-radius: 6px; padding: 2px 6px; margin-left: 6px; }
.mm-offer a { color: var(--accent); font-size: 12px; font-weight: 700; text-decoration: none; margin-left: 4px; }
.mm-links { display: flex; gap: 8px; flex-wrap: wrap; margin-top: 10px; }
.mm-links a { font-size: 12px; font-weight: 700; color: var(--text); background: var(--bg); border-radius: 999px; padding: 6px 12px; text-decoration: none; }
.mm-sample { display: inline-block; background: var(--yellow); color: #1F3A2B; font-size: 10px; font-weight: 800; border-radius: 6px; padding: 1px 6px; margin-left: 6px; }
[class*="st-key-daycard_"] { background: var(--card); border: 1px solid var(--line); border-radius: 24px; padding: 12px 18px; margin-bottom: 12px; gap: 0 !important; }
[class*="st-key-menurow_"] { position: relative; gap: 0 !important; border-top: 1px solid var(--line); }

/* ---------- 아래쪽 메뉴: 세그먼트 컨트롤 (홈 / 식단생성 / 마이페이지) ---------- */
.st-key-bottomnav { position: fixed !important; left: 50%; bottom: 0; transform: translateX(-50%); width: min(520px, 100vw) !important;
  background: var(--card); border-radius: 26px 26px 0 0; padding: 8px 14px calc(8px + env(safe-area-inset-bottom)); z-index: 1000;
  box-shadow: 0 -6px 24px var(--shadow); }
/* 미끄러지는 선택 칸: 선택한 순서(--nav-i)에 따라 left 가 바뀌고, 그 변화가 부드럽게 움직임 */
.st-key-bottomnav::before { content: ""; position: absolute; top: 8px; bottom: calc(8px + env(safe-area-inset-bottom)); border-radius: 18px; background: var(--soft); z-index: 0;
  left: calc(14px + (100% - 28px) * var(--nav-i, 0) / var(--nav-n, 4)); width: calc((100% - 28px) / var(--nav-n, 4)); opacity: var(--nav-on, 1);
  transition: left .38s cubic-bezier(.3, .85, .3, 1), opacity .2s ease; }
.st-key-bottomnav > * { position: relative; z-index: 1; }
.st-key-bottomnav [data-baseweb="button-group"], .st-key-bottomnav .stButtonGroup, .st-key-bottomnav [data-testid="stButtonGroup"] {
  display: flex; width: 100% !important; background: transparent !important; gap: 0 !important; flex-wrap: nowrap !important; padding: 0 !important; }
.st-key-bottomnav button { flex: 1 1 0; min-width: 0; min-height: 52px; padding: 6px 2px !important; border: 0 !important; border-radius: 18px !important; flex-direction: column; gap: 3px;
  background: transparent !important; box-shadow: none !important; color: var(--muted) !important; font-size: 12px; font-weight: 600; white-space: nowrap; transition: color .25s ease; }
/* (2026-12-10) 아이콘 없이 글자만: 시안처럼 이름 다섯 개만 또렷하게 */
.st-key-bottomnav button[kind="segmented_controlActive"], .st-key-bottomnav button[data-testid="stBaseButton-segmented_controlActive"] { color: var(--accent) !important; font-weight: 800; }
.st-key-bottomnav button p { font-size: 14px; margin: 0; }

/* 글자와 아이콘이 있는 버튼은 가로로 가운데 정렬 (아래쪽 메뉴는 세로) */
.st-key-bottomnav button, [class*="st-key-chip_"] button, [class*="st-key-soft_"] button, [class*="st-key-my_"] button,
.st-key-gen button, .st-key-more_btn button, [class*="st-key-tmode_"] button, [class*="st-key-tcolor_"] button { display: flex !important; align-items: center; justify-content: center; }
[class*="st-key-my_"] button, [class*="st-key-tmode_"] button, [class*="st-key-tcolor_"] button { justify-content: flex-start !important; }
.st-key-bottomnav button { flex-direction: column !important; }

/* 다크 모드 토글 + 달/해 아이콘 */
.st-key-darkwrap { align-items: center !important; justify-content: flex-end !important; flex-wrap: nowrap !important; gap: 8px !important; }
.st-key-darkwrap > div { width: auto !important; flex: none !important; }
.mm-moon { color: var(--text); display: inline-flex; }
"""

EXTRA_CSS = """
/* ---------- v0.6 새 화면: 냉장고, 냉장고 털기, 소비 분석, 장보기, 남은 음식 ---------- */
.mm-card { background: var(--card); border: 1px solid var(--line); border-radius: 22px; padding: 14px 16px; margin: 10px 0; color: var(--text); }
.mm-card .hd { display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 4px; }
.mm-card .hd b { font-size: 16px; color: var(--text); }
.mm-card .sub { font-size: 13px; color: var(--muted); }
.mm-card .rowt { display: flex; align-items: center; justify-content: space-between; gap: 8px; padding: 6px 0; font-size: 14px; color: var(--text); }
.mm-card .rowt + .rowt { border-top: 1px solid var(--line); }
.mm-st { display: inline-flex; align-items: center; gap: 4px; border-radius: 999px; padding: 3px 10px; font-size: 12px; font-weight: 800; white-space: nowrap; background: var(--soft); color: var(--text); }
.mm-st .mm-ico svg { width: 13px; height: 13px; }
.mm-st.soon { background: var(--caution-bg); color: var(--caution-text); }
.mm-st.today, .mm-st.expired { background: var(--warn-bg); color: var(--warn-text); }
.mm-st.none { background: transparent; border: 1px solid var(--line); color: var(--muted); }
.mm-st.done { background: var(--accent); color: var(--on); }
.mm-chipsrow { display: flex; flex-wrap: wrap; gap: 8px; margin: 8px 0; }
.mm-count { flex: 1 1 0; min-width: 62px; background: var(--card); border: 1px solid var(--line); border-radius: 18px; padding: 10px 12px; text-align: center; color: var(--text); }
.mm-count b { display: block; font-size: 22px; font-weight: 800; }
.mm-count small { font-size: 12px; color: var(--muted); }
.mm-count.warn b { color: var(--warn-text); }
.mm-frow { background: var(--card); border: 1px solid var(--line); border-radius: 18px; padding: 12px 14px 4px; margin: 10px 0 0; color: var(--text); }
.mm-frow .top { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.mm-frow .nm { font-size: 16px; font-weight: 800; }
.mm-frow .nm small { font-weight: 500; color: var(--muted); font-size: 12px; margin-left: 6px; }
.mm-frow .qt { font-size: 15px; font-weight: 700; color: var(--text); }
.mm-frow .dt { font-size: 12px; color: var(--muted); margin: 2px 0 6px; }
.mm-meter { height: 8px; border-radius: 999px; background: var(--soft); overflow: hidden; margin: 8px 0 4px; }
.mm-meter i { display: block; height: 100%; border-radius: 999px; background: var(--accent); }
.mm-reco { background: var(--card); border: 1px solid var(--line); border-radius: 24px; padding: 14px 16px; margin: 12px 0 4px; color: var(--text); }
.mm-reco .hd { display: flex; align-items: center; gap: 12px; }
.mm-reco .hd .ph { width: 60px; height: 60px; border-radius: 16px; overflow: hidden; flex: none; }
.mm-reco .hd .ph > * { width: 100%; height: 100%; }
.mm-tonight { border: 2px solid var(--accent); }
.mm-tonight .tn { display: flex; align-items: center; gap: 12px; margin-top: 6px; }
.mm-tonight .tn .ph { width: 72px; height: 72px; border-radius: 16px; overflow: hidden; flex: none; }
.mm-tonight .tn .ph > * { width: 100%; height: 100%; }
.mm-tonight .tn .nm { font-size: 19px; font-weight: 800; color: var(--text); margin-bottom: 2px; }
[class*="st-key-fr_rc_row_"] { align-items: center; gap: 10px; }
[class*="st-key-fr_rc_row_"] > div:nth-child(2) { max-width: 120px; }
.mm-reco .hd b { font-size: 17px; display: block; }
.mm-reco .hd span { font-size: 12px; color: var(--muted); }
.mm-reco .pct { margin-left: auto; font-size: 20px; font-weight: 800; color: var(--accent); }
.mm-reco .line { font-size: 13px; margin-top: 6px; color: var(--text); }
.mm-reco .line em { font-style: normal; color: var(--muted); }
.mm-ptag { display: inline-block; font-size: 11px; font-weight: 700; padding: 1px 6px; border-radius: 6px; margin-left: 4px;
  background: var(--line); color: var(--muted); }
.mm-ptag.collected { background: var(--ok-bg); color: var(--ok-text); }
.mm-ptag.ai { background: var(--caution-bg); color: var(--caution-text); }
.mm-safety { background: var(--card); border: 1px solid var(--line); border-left: 4px solid var(--accent); border-radius: 14px;
  padding: 10px 12px; margin: 8px 0; font-size: 13px; color: var(--text); }
.mm-safety b { display: block; font-size: 13px; margin-bottom: 4px; }
.mm-safety.bad { border-left-color: var(--warn-text); background: var(--warn-bg); }
.mm-reco .miss { color: var(--warn-text); font-weight: 700; }
.mm-tabcards { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; margin: 8px 0; }
.mm-kpi { flex: 1 1 0; min-width: 0; background: var(--card); border: 1px solid var(--line); border-radius: 18px; padding: 12px 14px; color: var(--text); }
.mm-kpi small { display: block; font-size: 12px; color: var(--muted); }
.mm-kpi b { font-size: 19px; font-weight: 800; white-space: nowrap; }
.mm-kpi span { display: block; font-size: 12px; color: var(--muted); margin-top: 2px; }
.mm-kpi.good b { color: var(--accent); }
.mm-viz { background: var(--card); border: 1px solid var(--line); border-radius: 22px; padding: 14px 14px 10px; margin: 10px 0; color: var(--text); }
.mm-viz .ttl { font-size: 15px; font-weight: 800; }
.mm-viz .sub { font-size: 12px; color: var(--muted); margin-bottom: 8px; }
.mm-legend2 { display: flex; gap: 14px; font-size: 12px; color: var(--muted); margin: 4px 0 8px; }
.mm-legend2 i { display: inline-block; width: 10px; height: 10px; border-radius: 3px; margin-right: 6px; vertical-align: -1px; }
.mm-cols { display: flex; align-items: flex-end; gap: 4px; height: 150px; border-bottom: 1px solid var(--line); position: relative; padding-top: 14px; }
.mm-cols .ymax { position: absolute; top: 0; left: 0; font-size: 11px; color: var(--muted); }
.mm-col { flex: 1 1 0; min-width: 0; display: flex; flex-direction: column; justify-content: flex-end; align-items: center; height: 100%; position: relative; outline: none; }
.mm-col .stack { width: 100%; max-width: 24px; display: flex; flex-direction: column; justify-content: flex-end; }
.mm-col .seg { width: 100%; }
.mm-col .seg + .seg { margin-top: 2px; }
.mm-col .seg.top { border-radius: 4px 4px 0 0; }
.mm-col .seg.s1 { background: var(--s1); }
.mm-col .seg.s2 { background: var(--s2); }
.mm-col:hover, .mm-col:focus { background: var(--soft); border-radius: 6px; }
.mm-col .tip { display: none; position: absolute; bottom: 100%; left: 50%; transform: translateX(-50%); z-index: 5; background: var(--deep); color: var(--bg); font-size: 12px; font-weight: 700; padding: 6px 9px; border-radius: 8px; white-space: nowrap; pointer-events: none; }
.mm-col:hover .tip, .mm-col:focus .tip { display: block; }
.mm-xl { display: flex; gap: 4px; margin-top: 4px; }
.mm-xl span { flex: 1 1 0; min-width: 0; text-align: center; font-size: 10px; color: var(--muted); overflow: visible; white-space: nowrap; }
.mm-hbar { display: grid; grid-template-columns: 84px 1fr 44px; align-items: center; gap: 8px; margin: 7px 0; font-size: 13px; color: var(--text); position: relative; outline: none; }
.mm-hbar .nm { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.mm-hbar .tr { height: 14px; border-radius: 0 4px 4px 0; background: transparent; }
.mm-hbar .tr i { display: block; height: 100%; max-width: 100%; background: var(--accent); border-radius: 0 4px 4px 0; }
.mm-hbar .v { text-align: right; font-weight: 700; }
.mm-hbar .tip { display: none; position: absolute; right: 0; bottom: 100%; background: var(--deep); color: var(--bg); font-size: 12px; font-weight: 700; padding: 6px 9px; border-radius: 8px; white-space: nowrap; z-index: 5; pointer-events: none; }
.mm-hbar:hover .tip, .mm-hbar:focus .tip { display: block; }
.mm-vtable { width: 100%; border-collapse: collapse; font-size: 12px; color: var(--text); }
.mm-vtable th, .mm-vtable td { text-align: right; padding: 4px 6px; border-bottom: 1px solid var(--line); }
.mm-vtable th:first-child, .mm-vtable td:first-child { text-align: left; }
.mm-nodata { text-align: center; padding: 26px 12px; color: var(--muted); font-size: 14px; line-height: 1.6; background: var(--soft); border-radius: 22px; margin: 12px 0; }
.mm-nodata b { display: block; color: var(--text); font-size: 16px; margin-bottom: 4px; }
.mm-shoprow { background: var(--card); border: 1px solid var(--line); border-radius: 16px; padding: 8px 12px 2px; margin: 8px 0 0; color: var(--text); }
.mm-shoprow .t { display: flex; align-items: center; justify-content: space-between; gap: 8px; font-size: 14px; }
.mm-shoprow .t small { color: var(--muted); }
.mm-shoprow .t small.mm-when { color: var(--accent); font-weight: 600; }
.mm-table td.neg { color: var(--warn-text); font-weight: 600; }
.mm-table tr.sum td { font-weight: 700; border-top: 2px solid var(--line); }
.mm-shoprow.done .t b { color: var(--muted); text-decoration: line-through; }
.mm-flow { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 6px; font-size: 12px; color: var(--muted); margin: 6px 0 10px; }
.mm-flow b { color: var(--text); background: var(--soft); border-radius: 999px; padding: 2px 9px; font-weight: 700; }
.mm-rec { background: var(--soft); border-radius: 22px; padding: 12px 16px; margin: 12px 0; color: var(--text); }
.mm-rec h4 { margin: 0 0 6px; font-size: 15px; }
.mm-diff { display: inline-block; font-size: 12px; font-weight: 800; padding: 2px 9px; border-radius: 999px; background: var(--soft); color: var(--text); margin-left: 6px; }
/* 유튜브 검색 링크: 손가락으로 누르기 쉽게 44px 높이 */
.mm-yt { display: inline-flex; align-items: center; gap: 6px; min-height: 44px; padding: 0 14px; margin: 6px 0 2px; border: 1px solid var(--line);
  border-radius: 999px; background: var(--card); color: var(--accent) !important; font-size: 14px; font-weight: 700; text-decoration: none !important; }
.mm-yt:hover { background: var(--soft); }
.mm-tip { background: var(--soft); border-radius: 16px; padding: 10px 14px; font-size: 14px; color: var(--text); margin: 10px 0; }
.mm-sumline { font-size: 14px; color: var(--muted); margin: 2px 0 8px; }
.mm-stp { display: flex; gap: 8px; font-size: 12px; color: var(--muted); }
.mm-cap { font-size: 12px; color: var(--muted); margin: 2px 0 6px; }

/* 장보기·냉장고 줄 안의 입력칸: 가격 입력 + 버튼들이 한 줄에 들어오게 */
[class*="st-key-sh_row_"], [class*="st-key-sh_brow_"], [class*="st-key-fr_btns_"] { flex-wrap: nowrap !important; align-items: center; gap: 8px !important; }
[class*="st-key-sh_row_"] [data-testid="stNumberInput"], [class*="st-key-sh_brow_"] [data-testid="stNumberInput"] { width: 112px; min-width: 96px; }
[class*="st-key-sh_row_"] button, [class*="st-key-sh_brow_"] button, [class*="st-key-fr_btns_"] button { white-space: nowrap; padding: 0 12px; }
"""

DARK_CSS = """
/* ---------- 다크 모드: 스트림릿 기본 위젯 색 덮어쓰기 ---------- */
.stApp, [data-testid="stAppViewContainer"] { background: var(--bg) !important; color: var(--text) !important; }
.stApp input, .stApp textarea { background: var(--card) !important; color: var(--text) !important; }
.stApp [data-baseweb="input"], .stApp [data-baseweb="base-input"], .stApp [data-baseweb="select"] > div {
  background: var(--card) !important; border-color: var(--line) !important; }
.stApp [data-baseweb="tag"] { background: var(--soft) !important; }
.stApp [data-testid="stExpander"] details { background: var(--card) !important; border-color: var(--line) !important; }
.stApp [data-testid="stExpander"] summary * { color: var(--text) !important; }
[data-baseweb="popover"], [data-baseweb="popover"] *, [data-baseweb="calendar"], [data-baseweb="calendar"] * {
  background-color: var(--card) !important; color: var(--text) !important; }
.mm-feat .tag { background: rgba(255, 255, 255, .92); }
"""

SPLASH_CSS = """
.stApp { background:
  radial-gradient(ellipse 70% 38% at 88% -4%, var(--soft) 55%, transparent 56%),
  radial-gradient(ellipse 90% 36% at 12% 108%, var(--soft) 55%, transparent 56%),
  radial-gradient(ellipse 60% 26% at 100% 96%, var(--soft) 55%, transparent 56%), var(--bg) !important; }
"""


# ---------------------------------------------------------------- 홈 v2: 냉장고 문 메모 (2026-12-10 시안 적용)
import base64 as _b64


def _svg_mask(svg: str) -> str:
    return "data:image/svg+xml;base64," + _b64.b64encode(svg.encode("utf-8")).decode("ascii")


# 손으로 그린 듯한 선과 동그라미 (mask 로 써서 글자색을 따라가요: 밝은/어두운 화면 모두)
HAND_RULE = _svg_mask('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 340 8" preserveAspectRatio="none">'
                      '<path d="M2 5c40-3 70 1 110-1s80-3 120 0 70 2 106-1" fill="none" stroke="#000" stroke-width="1.6" stroke-linecap="round"/></svg>')
HAND_CIRCLE = _svg_mask('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 44"><path d="M25 3c11 0 20 7 20 18 0 12-10 20-22 20'
                        'C11 41 3 33 3 22 3 11 12 4 27 5" fill="none" stroke="#000" stroke-width="2.4" stroke-linecap="round"/></svg>')

HOME_V2_CSS = """
/* 1) 오늘 메모지: 화면에서 유일하게 튀는 곳 */
.st-key-homememo { background: var(--memo) !important; border-radius: 3px 3px 10px 4px; padding: 24px 18px 12px !important;
  margin: 16px 4px 18px; transform: rotate(-1.2deg); position: relative; overflow: visible !important; gap: 0 !important;
  box-shadow: 0 1px 0 rgba(0, 0, 0, .05), 0 14px 18px -14px rgba(60, 50, 10, .45); }
.st-key-homememo::before { content: ""; position: absolute; top: -9px; left: 50%; width: 22px; height: 22px; margin-left: -11px; border-radius: 50%;
  background: radial-gradient(circle at 35% 30%, #6E8A76 0 18%, #33433A 60%); box-shadow: 0 3px 4px rgba(0, 0, 0, .25); z-index: 2; }
.mm-memohead, .mm-memohead *, .mm-memorow, .mm-memorow *, .mm-memoempty, .mm-memoempty * { color: var(--memoink) !important; }
.mm-memohead { font-size: 15px; font-weight: 800; margin-bottom: 6px; }
.mm-memohead small { font-size: 13px; font-weight: 600; margin-left: 6px; opacity: .75; }
.mm-memorow { display: grid; grid-template-columns: 44px 1fr; align-items: baseline; padding: 8px 0; }
.mm-memorow.sep { border-top: 1.5px dashed rgba(42, 46, 34, .3); }
.mm-memorow .ml { font-size: 14px; font-weight: 700; opacity: .75; }
.mm-memorow b { font-size: 23px; font-weight: 800; letter-spacing: -.035em; line-height: 1.25; overflow-wrap: anywhere; }
.mm-memorow small { grid-column: 2; font-size: 13px; opacity: .78; margin-top: 2px; }
.mm-memoempty { font-size: 16px; font-weight: 700; padding: 4px 0 2px; }
.mm-memoempty small { display: block; font-size: 13px; font-weight: 500; opacity: .78; margin-top: 4px; }
/* (2026-12-11) 메모 칸은 간격이 0이라 글 상자의 기본 아래 여백(-16px)만큼 '오늘부터 식단 만들기'가 안내 글과 겹쳤어요 */
.st-key-homememo [data-testid="stMarkdownContainer"]:has(.mm-memoempty) { margin-bottom: 0 !important; }
.st-key-homememo [class*="st-key-todaymeal_"] { margin-bottom: 0; }
.st-key-homememo [class*="st-key-today_open_"] button { border-radius: 6px !important; }
.st-key-homememo [class*="st-key-today_open_"] button:hover { background: rgba(0, 0, 0, .04) !important; }
.st-key-home_today_gen button { background: transparent !important; border: 0 !important; padding: 4px 0 !important; min-height: 0 !important;
  color: var(--memoink) !important; font-weight: 800; text-decoration: underline; text-underline-offset: 3px; }

/* 섹션 머리: 제목 + 밑줄 글자 링크 */
[class*="st-key-homesec_"] .mm-sectitle { font-size: 20px; font-weight: 800; letter-spacing: -.035em; }
.st-key-homecalbtns button, .st-key-lf_home_all button, .st-key-frhome_links button {
  background: transparent !important; border: 0 !important; box-shadow: none !important; min-height: 0 !important; height: auto !important;
  padding: 4px 2px !important; color: var(--muted) !important; font-size: 14px !important; font-weight: 600 !important;
  text-decoration: underline; text-underline-offset: 3px; border-radius: 6px !important; width: auto !important; }
.st-key-homecalbtns button:hover, .st-key-lf_home_all button:hover, .st-key-frhome_links button:hover { color: var(--text) !important; }
.st-key-frhome_links .stButton button::before { display: none !important; }
.st-key-frhome_head, .st-key-frhome_links { align-items: center !important; justify-content: space-between !important; flex-wrap: nowrap !important; }
.st-key-frhome_head > div, .st-key-frhome_links > div { width: auto !important; flex: none !important; }
.st-key-frhome_links { gap: 10px !important; }
/* 예전 '카드 전체를 덮는 버튼' 규칙이 링크에 붙지 않게 (지금은 글자 링크) */
.st-key-frhome_links .st-key-home_fridge_open { position: static !important; width: auto !important; height: auto !important; z-index: auto; }
.st-key-frhome_links .st-key-home_fridge_open > *, .st-key-frhome_links .st-key-home_fridge_open button { width: auto !important; height: auto !important; }
.st-key-frhome_links .st-key-home_fridge_open button { color: var(--muted) !important; }

/* 손으로 그은 구분선 */
.st-key-homesec_fridge::before, .st-key-homesec_left::before, .st-key-homesec_ai::before {
  content: ""; display: block; height: 8px; margin: 2px 0 12px; background-color: var(--text); opacity: .3;
  -webkit-mask: url("{rule}") center / 100% 100% no-repeat; mask: url("{rule}") center / 100% 100% no-repeat; }

/* 2) 이번 주: 상자 없이 날짜만 */
.st-key-homecal { background: transparent !important; box-shadow: none !important; padding: 0 !important; margin: 0 0 4px !important; }
.st-key-homecal .st-key-calgrid .stButton button { background: transparent !important; font-size: 17px; font-variant-numeric: tabular-nums; }
.st-key-homecal .st-key-calgrid .stButton button:hover { background: var(--soft) !important; }
.st-key-homecal .st-key-calgrid .stButton button p { font-size: 17px !important; font-weight: 700; font-variant-numeric: tabular-nums; }

/* 3) 냉장고: 종류별 그림 한 줄 */
.mm-frfirst { font-size: 14px; color: var(--text); margin: 0 0 4px; }
.mm-frfirst b { color: var(--warn-text); }
.mm-frfirst.ok { color: var(--muted); }
[data-testid="stMarkdownContainer"] > ul.mm-frrow, .mm-frrow { list-style: none; display: grid !important; grid-template-columns: repeat(6, 1fr); gap: 2px; margin: 6px 0 0 !important; padding: 0 !important; text-align: center; }
.mm-frrow li { position: relative; display: flex; flex-direction: column; align-items: center; gap: 2px; margin: 0 !important; padding: 0 !important; }
.mm-frrow li::marker { content: none; }
.mm-frrow svg { background: var(--iconbg, transparent); border-radius: 50%; }
.mm-frrow span { font-size: 12px; color: var(--muted); white-space: nowrap; }
.mm-frrow b { font-size: 15px; font-weight: 800; color: var(--text); font-variant-numeric: tabular-nums; }
.mm-frrow li.zero { opacity: .38; }
.mm-frrow .urg { position: absolute; top: 0; right: 4px; width: 8px; height: 8px; border-radius: 50%; background: var(--warn-text); }

/* 4) 남은 음식: 줄 공책 */
.mm-leftcard { background: transparent !important; box-shadow: none !important; padding: 0 !important; border-radius: 0 !important; }
.mm-leftcard .row { border-bottom: 1px solid var(--line) !important; }
.mm-leftcard .row:last-of-type { border-bottom: 1px solid var(--line) !important; }
.st-key-lf_home_open button { border-radius: 6px !important; }

/* 5) 오늘 저녁 뭐 먹지 (AI): 선 하나짜리 큰 버튼 */
.mm-askhead { display: flex; align-items: center; gap: 10px; margin-bottom: 10px; }
[data-testid="stMarkdownContainer"]:has(> .mm-askhead), [data-testid="stMarkdownContainer"]:has(> .mm-frfirst),
[data-testid="stMarkdownContainer"]:has(> .mm-frrow) { margin-bottom: 0 !important; }
.mm-askhead img { flex: none; }
.mm-askhead b { display: block; font-size: 16px; font-weight: 800; color: var(--text); }
.mm-askhead small { display: block; font-size: 13px; color: var(--muted); margin-top: 1px; }
.st-key-home_tonight_btns .st-key-sg_home_go button { background: transparent !important; color: var(--text) !important;
  border: 1.8px solid var(--text) !important; border-radius: 14px !important; min-height: 48px; font-weight: 800; }
.st-key-home_tonight_btns .st-key-sg_home_go button:hover { background: var(--soft) !important; }
.st-key-home_tonight_btns .st-key-sg_home_go button:disabled { opacity: .45; }
""".replace("{rule}", HAND_RULE)

# ---------------------------------------------------------------- 냉장고 v2 (2026-12-10 시안 '한 화면에 주인공 하나')
FRIDGE_V2_CSS = """
/* 오른쪽 위 글자 링크 (냉장고 털기) */
.st-key-fr_head { justify-content: flex-end !important; margin: -6px 0 -4px; }
.st-key-fr_head button, .st-key-fr_gonehead button, .st-key-fr_add_back button {
  background: transparent !important; border: 0 !important; box-shadow: none !important; min-height: 0 !important; padding: 4px 2px !important;
  color: var(--muted) !important; font-size: 14px !important; font-weight: 600 !important; text-decoration: underline; text-underline-offset: 3px; }
.st-key-fr_gonehead { align-items: center !important; justify-content: space-between !important; flex-wrap: nowrap !important; }
.st-key-fr_gonehead > div { width: auto !important; flex: none !important; }
.mm-sectitle small { font-size: 13px; font-weight: 600; color: var(--muted); margin-left: 4px; }
/* 먼저 먹을 것: 흰 종이 한 장 */
.st-key-fr_first { background: var(--card); border: 1px solid var(--line); border-radius: 12px; padding: 8px 14px 2px !important; gap: 0 !important; margin: 6px 0 16px; }
.mm-frfirsth { font-size: 17px; font-weight: 800; letter-spacing: -.035em; color: var(--text); margin: 4px 0 0; }
/* 재료 한 줄 */
[class*="st-key-fr_row_"] { position: relative; gap: 0 !important; }
.st-key-fr_list { gap: 0 !important; }
.mm-frfirsth { margin-bottom: 2px !important; }
[class*="st-key-fr_row_"] [data-testid="stMarkdownContainer"] { margin-bottom: 0 !important; }
.mm-frow.mm-line { display: flex; justify-content: space-between; align-items: baseline; gap: 10px; padding: 12px 2px !important; margin: 0 !important;
  background: transparent !important; border: 0 !important; border-bottom: 1px solid var(--line) !important; border-radius: 0 !important; box-shadow: none !important; }
.st-key-fr_first [class*="st-key-fr_row_"]:last-child .mm-line { border-bottom: 0 !important; }
.mm-line .l { min-width: 0; }
.mm-line b { font-size: 16px; font-weight: 700; color: var(--text); }
.mm-line small { font-size: 13px; color: var(--muted); }
.mm-line em { font-style: normal; font-size: 14px; color: var(--muted); white-space: nowrap; font-variant-numeric: tabular-nums; }
.mm-line em.warn { color: var(--warn-text); font-weight: 700; }
.mm-line em.soon { color: var(--text); font-weight: 700; }
.mm-line .up { font-style: normal; font-size: 12px; margin-left: 4px; color: var(--muted); }
[class*="st-key-fr_open_"] { position: absolute !important; top: 0; left: 0; right: 0; height: 48px; width: auto !important; z-index: 3; margin: 0 !important; }
[class*="st-key-fr_open_"] > div, [class*="st-key-fr_open_"] button { width: 100% !important; height: 100% !important; max-width: none !important; }
[class*="st-key-fr_open_"] button { background: transparent !important; border: 0 !important; color: transparent !important; box-shadow: none !important;
  min-height: 0 !important; padding: 0 !important; border-radius: 8px !important; cursor: pointer; }
[class*="st-key-fr_open_"] button:hover { background: rgba(0, 0, 0, .03) !important; }
[class*="st-key-fr_open_"] button:focus-visible { outline: 3px solid var(--accent) !important; outline-offset: 1px; }
/* 펼친 줄 */
[class*="st-key-fr_row_"]:has(.mm-line.open) { background: var(--card); border: 1px solid var(--line); border-radius: 12px; padding: 0 12px 12px !important;
  margin: 8px 0; gap: 6px !important; }
.st-key-fr_first [class*="st-key-fr_row_"]:has(.mm-line.open) { margin: 4px -6px; }
.mm-line.open { border-bottom-style: dashed !important; }
.mm-itemmeta { font-size: 13px; color: var(--muted); margin: 2px 0 6px; line-height: 1.5; }
.mm-itemmeta .nt { color: var(--text); margin-top: 2px; }
/* 종류 그림 한 줄 (예전 큰 색 타일) */
.st-key-frgrp { grid-template-columns: repeat(6, 1fr) !important; gap: 2px !important; margin: 2px 0 6px !important; }
.st-key-frgrp button { height: auto !important; min-height: 0 !important; padding: 2px 0 4px !important; background: transparent !important;
  border: 0 !important; border-radius: 10px !important; box-shadow: none !important; justify-content: flex-start !important; }
.st-key-frgrp button::before { width: 34px !important; height: 34px !important; border-radius: 50%; }
.st-key-frgrp button::after { top: 2px !important; right: calc(50% - 20px) !important; width: 8px !important; height: 8px !important; }
.st-key-frgrp button p { font-size: 12px !important; font-weight: 600 !important; color: var(--muted); white-space: normal !important; line-height: 1.25; word-break: keep-all; }
/* 보관 위치 탭: 밑줄 글자 탭 (모양은 맨 아래 SLIDE_TABS_CSS 가 모든 탭에 같이 입혀요) */
.mm-frsub { margin: 8px 0 0 !important; }
/* 목록 아래 화살표 줄 */
.st-key-fr_more { border-top: 1px solid var(--line); gap: 0 !important; margin-top: 14px; }
.st-key-fr_more .stButton, .st-key-fr_more [class*="st-key-fr_more_"] { width: 100% !important; }
.st-key-fr_more [class*="st-key-fr_more_"] button { width: 100% !important; justify-content: flex-start !important; background: transparent !important;
  border: 0 !important; border-bottom: 1px solid var(--line) !important; border-radius: 0 !important; padding: 12px 2px !important; min-height: 0 !important;
  color: var(--text) !important; font-weight: 600 !important; box-shadow: none !important; }
.st-key-fr_more [class*="st-key-fr_more_"] button::after { content: "\\203A"; margin-left: auto; color: var(--muted); font-size: 20px; line-height: 1; }
.st-key-fr_more .mm-ings { margin: 8px 0; }
.st-key-fr_more [class*="st-key-fr_more_"] button > div { flex: 1 1 auto; justify-content: flex-start !important; text-align: left; }
.st-key-fr_more [class*="st-key-fr_more_"] button p { text-align: left; font-weight: 600; }
.st-key-fr_add_open button p { font-weight: 800 !important; font-size: 16px !important; }
/* 빈 냉장고 */
.mm-frempty { padding: 40px 4px 8px; }
.mm-frempty b { display: block; font-size: 22px; font-weight: 800; letter-spacing: -.035em; color: var(--text); margin-bottom: 10px; }
.mm-frempty p { font-size: 14.5px; line-height: 1.6; color: var(--muted); margin: 0; }
.mm-frempty .tip { margin-top: 14px; padding-left: 10px; border-left: 3px solid var(--accent); color: var(--text); }
/* 아래 고정 '재료 넣기' 버튼 (하단 메뉴 바로 위) */
.mm-ctaspace { height: 64px; }
.st-key-fr_add_open { position: fixed !important; left: 50%; transform: translateX(-50%); bottom: calc(88px + env(safe-area-inset-bottom));
  width: min(488px, calc(100vw - 32px)) !important; z-index: 900; }
.st-key-fr_add_open button { width: 100% !important; height: 52px; border-radius: 12px !important; font-size: 16px !important; font-weight: 800 !important;
  box-shadow: 0 10px 16px -12px rgba(0, 0, 0, .55) !important; }
/* 홈 '+' 식단 만들기 버튼: 하단 메뉴 바로 위 오른쪽에 떠 있는 동그라미 (2026-12-10) */
.mm-fabspace { height: 40px; }
.st-key-home_add_meal { position: fixed !important; bottom: calc(88px + env(safe-area-inset-bottom)); width: 56px !important; z-index: 900;
  right: max(16px, calc(50vw - 244px)); }
.st-key-home_add_meal button { width: 56px !important; height: 56px !important; min-height: 0 !important; padding: 0 !important; border-radius: 50% !important;
  background: var(--accent) !important; color: var(--on) !important; border: 0 !important; box-shadow: 0 10px 18px -10px rgba(0, 0, 0, .6) !important; }
.st-key-home_add_meal button p { font-size: 30px !important; font-weight: 500 !important; line-height: 1 !important; color: var(--on) !important; margin: 0 0 3px; }
.st-key-home_add_meal button:focus-visible { outline: 3px solid var(--memo) !important; outline-offset: 2px; }
.stApp .st-key-home_add_meal button { background: var(--memo) !important; }
.stApp .st-key-home_add_meal button p { color: var(--memoink) !important; }
/* 재료 넣기 창 */
.mm-sheet-title { font-size: 19px; font-weight: 800; letter-spacing: -.035em; color: var(--text); }
.st-key-fr_sheet { background: var(--card) !important; border-radius: 18px 18px 0 0 !important; }
.st-key-fr_sheethead { padding-bottom: 8px; }
.st-key-fr_sheethead > div:first-child { flex: 1 1 auto !important; }
[class*="st-key-fr_opt_"] { position: relative; gap: 0 !important; }
[class*="st-key-fr_opt_"] [data-testid="stMarkdownContainer"] { margin-bottom: 0 !important; }
.mm-addopt { display: flex; flex-direction: column; gap: 2px; padding: 15px 2px; border-bottom: 1px solid var(--line); }
.st-key-fr_opt_paste .mm-addopt { border-bottom: 0; }
.mm-addopt b { font-size: 16px; font-weight: 800; color: var(--text); }
.mm-addopt small { font-size: 13px; color: var(--muted); }
.st-key-fr_add_direct, .st-key-fr_add_photo, .st-key-fr_add_paste { position: absolute !important; inset: 0; width: auto !important; height: auto !important; z-index: 3; margin: 0 !important; }
.st-key-fr_add_direct > div, .st-key-fr_add_photo > div, .st-key-fr_add_paste > div,
.st-key-fr_add_direct button, .st-key-fr_add_photo button, .st-key-fr_add_paste button { width: 100% !important; height: 100% !important; max-width: none !important; }
.st-key-fr_add_direct button, .st-key-fr_add_photo button, .st-key-fr_add_paste button { background: transparent !important; border: 0 !important;
  color: transparent !important; box-shadow: none !important; min-height: 0 !important; border-radius: 8px !important; }
.st-key-fr_add_direct button:hover, .st-key-fr_add_photo button:hover, .st-key-fr_add_paste button:hover { background: rgba(0, 0, 0, .03) !important; }
"""

# 냉장고 메모 테마에서만: 글꼴을 Pretendard 하나로, 로고 물음표도 같은 색, 하단 메뉴는 노란 밑줄
MEMO_THEME_CSS = """
.mm-display, .mm-brand, .mm-splash .logo, .mm-stats b, .mm-kpi b, .mm-count b, .mm-calmonth {
  font-family: "Pretendard Variable", "Pretendard", "Malgun Gothic", sans-serif !important; font-weight: 800 !important; letter-spacing: -.035em; }
.mm-brand b, .mm-splash .logo b { color: inherit !important; font-weight: 800 !important; }
.mm-brand { font-size: 29px; }
.st-key-bottomnav { box-shadow: none !important; border-top: 1px solid var(--line); border-radius: 0 !important; }
.st-key-bottomnav::before { top: auto !important; bottom: calc(10px + env(safe-area-inset-bottom)) !important; height: 5px; border-radius: 3px !important;
  width: 22px !important; background: var(--memo) !important;
  left: calc(14px + (100% - 28px) * (var(--nav-i, 0) + .5) / var(--nav-n, 4) - 11px) !important; }
.st-key-bottomnav button[kind="segmented_controlActive"], .st-key-bottomnav button[data-testid="stBaseButton-segmented_controlActive"] { color: var(--text) !important; }
"""
# 냉장고 메모 테마: 다른 화면도 같은 느낌으로 (2026-12-10) — 그림자 진 둥근 카드 -> 선 하나짜리 종이,
# 초록 탭 -> 잉크색 탭, 알약 모양 큰 버튼 -> 모서리 12px
MEMO_THEME_CSS += """
.mm-costcard, .mm-wrow, .mm-stats, .st-key-mylist, [class*="st-key-themelist_"], .mm-ledtop, .mm-ledger, .mm-mealcard,
.mm-slrow, .mm-tablewrap, .mm-basket .b, .mm-ingcard, [class*="st-key-daycard_"], .mm-card, .mm-count, .mm-frow, .mm-reco,
.mm-kpi, .mm-viz, .mm-shoprow, .mm-safety {
  box-shadow: none !important; border: 1px solid var(--line) !important; border-radius: 12px !important; }
.mm-safety { border-left: 4px solid var(--text) !important; }
.stApp .st-key-fr_add_open button { background: var(--memo) !important; color: var(--memoink) !important; border: 0 !important; }
.stApp .st-key-fr_add_open button * { color: var(--memoink) !important; }
.mm-frempty .tip { border-left-color: var(--memo) !important; }
.st-key-frgrp button::before { background-color: var(--iconbg, transparent) !important; }
.st-key-frgrp button { border-radius: 12px !important; }
.stApp .stButton button[kind="primary"], .stApp .stButton button[data-testid="stBaseButton-primary"],
.stApp .stFormSubmitButton button { border-radius: 12px !important; }
.stApp [data-testid="stExpander"] details { border-radius: 12px !important; }
/* 접시 그림 빼기 (시안: '접시 그림은 없애줘'): 이번 주 식단 줄, 상세 위 큰 그림, 추천 카드, 작은 접시 */
.mm-wrow .ph, .mm-dphoto, .mm-reco .ph, img.mm-thumb { display: none !important; }
.mm-wrow { min-height: 58px; }
.st-key-dphoto { height: 0; min-height: 0; overflow: visible; gap: 0 !important; }
.st-key-dphoto [class*="st-key-likep_"] { top: 6px; right: 0; }
.mm-dname { padding-right: 44px; margin-top: 6px; letter-spacing: -.035em; }
/* 상세의 '약 25분 · 2인분': 큰 회색 알약 -> 작은 글자 줄 */
.mm-dchips { gap: 14px; flex-wrap: wrap; }
.mm-dchips span { background: transparent !important; padding: 0 !important; font-size: 15px !important; font-weight: 600 !important; color: var(--muted) !important; gap: 5px !important; }
.mm-dchips .mm-ico { color: var(--muted) !important; }
.mm-tip { border-radius: 12px !important; }
/* 그림이 없으니 하트는 흰색 대신 잉크색 (좋아요 누른 빨간 하트 규칙이 뒤에 와서 이겨요) */
:where(.st-key-dphoto, [class*="st-key-sugg_"]) [class*="st-key-likep_"] button::before { background-color: var(--text); filter: none; }
/* 안 고른 탭: 바탕을 화면색에 맞추기 (어두운 화면에서 흰 칸으로 보이던 것) */
.stApp button:is([data-variant="segmented_control"], [data-variant="pills"]):not([data-selected="true"]):not(.st-key-bottomnav button) {
  background: var(--card) !important; border-color: var(--line) !important; color: var(--text) !important; }
.stApp button:is([data-variant="segmented_control"], [data-variant="pills"]):not([data-selected="true"]):not(.st-key-bottomnav button) * { color: var(--text) !important; }
/* 탭(구간 고르기)과 알약 고르기: 고른 것은 잉크색으로 채우기 (하단 메뉴는 빼고) */
.stApp button[kind="segmented_controlActive"]:not(.st-key-bottomnav button),
.stApp button[data-testid="stBaseButton-segmented_controlActive"]:not(.st-key-bottomnav button),
.stApp button[kind="pillsActive"], .stApp button[data-testid="stBaseButton-pillsActive"],
.stApp button[data-variant][data-selected="true"]:not(.st-key-bottomnav button) {
  background: var(--text) !important; border-color: var(--text) !important; color: var(--card) !important; }
.stApp button[kind="segmented_controlActive"]:not(.st-key-bottomnav button) *,
.stApp button[data-testid="stBaseButton-segmented_controlActive"]:not(.st-key-bottomnav button) *,
.stApp button[kind="pillsActive"] *, .stApp button[data-testid="stBaseButton-pillsActive"] *,
.stApp button[data-variant][data-selected="true"]:not(.st-key-bottomnav button) * { color: var(--card) !important; }
"""
# 장보기·가계부 심플 (2026-12-10): 큰 금액 한 줄 + 선 하나짜리 재료 줄(<details>로 펼침), 기간은 밑줄 글자 탭
SIMPLE_V2_CSS = """
.mm-slhead { display: flex; flex-direction: column; gap: 2px; margin: 10px 2px 4px; }
.mm-slhead b { font-size: 30px; font-weight: 800; letter-spacing: -.04em; color: var(--text); font-variant-numeric: tabular-nums; line-height: 1.15; }
.mm-slhead span { font-size: 14px; color: var(--muted); }
.mm-shoplist .mm-slcat { font-size: 13px; font-weight: 700; color: var(--muted); margin: 18px 2px 0; padding-bottom: 6px; border-bottom: 1px solid var(--text); }
.mm-sline { border-bottom: 1px solid var(--line); }
.mm-sline > summary { list-style: none; display: flex; justify-content: space-between; align-items: baseline; gap: 10px; padding: 12px 2px; cursor: pointer; }
.mm-sline > summary::-webkit-details-marker { display: none; }
.mm-sline > summary:hover { background: rgba(0, 0, 0, .025); }
.mm-sline > summary:focus-visible { outline: 3px solid var(--accent); outline-offset: 1px; border-radius: 6px; }
.mm-sline .l { min-width: 0; display: flex; align-items: baseline; gap: 8px; }
.mm-sline b { font-size: 16px; font-weight: 700; color: var(--text); }
.mm-sline small { font-size: 13px; color: var(--muted); }
.mm-sline em { font-style: normal; font-size: 15px; font-weight: 700; color: var(--text); white-space: nowrap; font-variant-numeric: tabular-nums; }
.mm-sline.have em { font-weight: 500; color: var(--muted); font-size: 13px; }
.mm-sline[open] > summary { border-bottom: 1px dashed var(--line); }
.mm-slmeta { padding: 8px 2px 12px; font-size: 13px; color: var(--muted); line-height: 1.55; }
.mm-slmeta .ln span { display: inline-block; min-width: 34px; font-weight: 700; color: var(--text); margin-right: 6px; }
.mm-slmeta .mm-buylinks { margin-top: 8px; }
.mm-slhave { margin-top: 18px; border-top: 1px solid var(--line); }
.mm-slhave > summary { list-style: none; padding: 14px 2px; font-size: 15px; font-weight: 600; color: var(--text); cursor: pointer; display: flex; justify-content: space-between; }
.mm-slhave > summary::-webkit-details-marker { display: none; }
.mm-slhave > summary::after { content: "\\203A"; color: var(--muted); font-size: 20px; line-height: 1; transition: transform .2s ease; }
.mm-slhave[open] > summary::after { transform: rotate(90deg); }
.mm-slhave .mm-sline:last-child { border-bottom: 0; }
.mm-slnote { margin-top: 14px !important; font-size: 12px !important; }
/* 장보기 체크리스트 (2026-12-10): 줄 = [체크박스 위젯(왼쪽·이름 위에 겹침)] + details 펼침(가격·⌄ 누르면). 주의: CSS 안에 꺾쇠 괄호를 쓰면 st.html 이 스타일 전체를 버려요 */
.mm-ckbar { height: 6px; border-radius: 3px; background: var(--line); margin: 10px 2px 6px; overflow: hidden; }
.mm-ckbar i { display: block; height: 100%; background: var(--text); border-radius: 3px; transition: width .3s ease; }
.mm-ckcat { margin-top: 16px !important; margin-bottom: 0 !important; }
[class*="st-key-slck_"] { position: relative; gap: 0 !important; }
[class*="st-key-slck_"] > div:has([data-testid="stCheckbox"]) { position: absolute !important; left: 0; top: 0; z-index: 3;
  width: calc(100% - 120px) !important; height: 50px; }
[class*="st-key-slck_"] [data-testid="stCheckbox"], [class*="st-key-slck_"] [data-testid="stCheckbox"] label {
  width: 100% !important; height: 50px !important; margin: 0 !important; display: flex !important; align-items: center !important; cursor: pointer; }
/* 체크 상자: 새 Streamlit 은 label 첫 칸이 span, 예전 버전은 div. 첫 칸만 꾸미고 글자 칸(stWidgetLabel 감싼 div)은 숨겨요 (2026-12-11 겹침 수정) */
[class*="st-key-slck_"] [data-testid="stCheckbox"] label > span:first-child,
[class*="st-key-slck_"] [data-testid="stCheckbox"] label > div:first-child { width: 22px !important; height: 22px !important; border-radius: 7px !important;
  border: 2px solid var(--text) !important; margin: 0 0 0 2px !important; background-color: transparent !important; }
[class*="st-key-slck_"] [data-testid="stCheckbox"] label:has(input:checked) > span:first-child,
[class*="st-key-slck_"] [data-testid="stCheckbox"] label:has(input:checked) > div:first-child { background-color: var(--text) !important; }
[class*="st-key-slck_"] [data-testid="stCheckbox"] label > div:has([data-testid="stWidgetLabel"]) { display: none !important; }
[class*="st-key-slck_"] [data-testid="stMarkdownContainer"] { margin-bottom: 0 !important; }
.mm-ckline > summary, .mm-ckline > .sum { display: flex; align-items: center !important; gap: 10px; min-height: 50px; padding: 8px 2px 8px 38px !important; }
.mm-ckline .l { flex: 1; }
.mm-ckline em small.ai { display: block; text-align: right; font-size: 11px; font-weight: 500; color: var(--muted); }
.mm-ckline .cv { flex: none; width: 22px; display: grid; place-items: center; color: var(--muted); font-style: normal; transition: transform .2s ease; }
.mm-ckline[open] .cv { transform: rotate(180deg); }
.mm-ckline > .sum .cv { visibility: hidden; }
.mm-ckline .mm-slmeta { padding-left: 38px; }
.mm-ckline.done b, .mm-ckline.done em { color: var(--muted); text-decoration: line-through; text-decoration-thickness: 1.5px; }
.mm-ckhave > summary { justify-content: flex-start !important; align-items: center; gap: 10px; }
.mm-ckhave > summary::after { content: none !important; }
.mm-ckhave > summary > span { flex: 1; }
.mm-ckhave > summary .mm-ico, .mm-ckhave > summary > svg { color: var(--muted); }
.mm-ckhave .cv { color: var(--muted); display: grid; transition: transform .2s ease; }
.mm-ckhave[open] .cv { transform: rotate(180deg); }
.mm-ckhave ul { list-style: none; margin: 0; padding: 0; }
.mm-ckhave li { display: flex; align-items: center; gap: 10px; padding: 10px 2px; border-bottom: 1px solid var(--line); font-size: 14px; color: var(--muted); margin: 0; }
.mm-ckhave li b { color: var(--text); font-weight: 600; }
.mm-ckhave li em { margin-left: auto; font-style: normal; font-size: 13px; }
.mm-ckdone { background: var(--card); border: 1px solid var(--line); border-radius: 12px; padding: 16px; margin: 12px 0 4px; }
.mm-ckdone b { display: block; font-size: 18px; font-weight: 800; letter-spacing: -.03em; color: var(--text); margin-bottom: 4px; }
.mm-ckdone p { font-size: 13.5px; color: var(--muted); line-height: 1.55; margin: 0; }
.mm-ckdone strong { color: var(--text); }
.mm-rcname { display: flex; flex-direction: column; min-width: 0; }
.mm-rcname b { font-size: 15px; color: var(--text); }
.mm-rcname small { font-size: 12px; color: var(--muted); }
.st-key-sl_toastbar { position: fixed !important; left: 50%; transform: translateX(-50%); bottom: calc(88px + env(safe-area-inset-bottom));
  width: min(492px, calc(100vw - 28px)) !important; z-index: 1001; background: var(--text); border-radius: 12px; padding: 8px 10px 8px 14px !important;
  align-items: center !important; box-shadow: 0 10px 18px -10px rgba(0, 0, 0, .6); animation: mmToastOut .3s ease 3s forwards; }
.st-key-sl_toastbar > div:first-child { flex: 1 1 0 !important; min-width: 0; }
.mm-cktoast { color: var(--card); font-size: 14px; font-weight: 600; }
.st-key-sl_toastbar button { background: transparent !important; border: 0 !important; color: var(--card) !important; font-weight: 800 !important;
  text-decoration: underline; text-underline-offset: 3px; min-height: 32px !important; padding: 0 6px !important; }
.st-key-sl_toastbar button * { color: var(--card) !important; }
@keyframes mmToastOut { to { opacity: 0; pointer-events: none; } }
/* 가계부: 카드 없이 큰 숫자 + 선 하나짜리 줄 */
.stApp .mm-ledtop, .stApp .mm-ledger { background: transparent !important; border: 0 !important; box-shadow: none !important; border-radius: 0 !important; }
.stApp .mm-ledtop { padding: 4px 2px 0 !important; margin: 4px 0 6px !important; }
.stApp .mm-ledtop small { font-size: 14px; font-weight: 600; }
.stApp .mm-ledtop > b { font-size: 30px; font-weight: 800; color: var(--text); letter-spacing: -.04em; font-variant-numeric: tabular-nums; line-height: 1.15; }
.stApp .mm-ledger { padding: 0 !important; margin-bottom: 8px !important; }
.mm-ledger .mm-ledday { font-size: 13px; font-weight: 700; color: var(--muted); padding: 16px 2px 6px; border-bottom: 1px solid var(--text); }
.mm-ledger .mm-ledrow { padding: 12px 2px; border-bottom: 1px solid var(--line); }
.mm-ledger .mm-ledrow .tg, .mm-ledger .mm-ledrow.k-eatout .tg, .mm-ledger .mm-ledrow.k-delivery .tg { background: transparent; padding: 0; min-width: 42px;
  font-size: 13px; font-weight: 600; color: var(--muted); border-radius: 0; }
.mm-ledger .mm-ledrow .tt b { font-size: 16px; font-weight: 700; }
.mm-ledger .mm-ledrow .tt small { font-size: 13px; }
.mm-ledger .mm-ledrow .am { font-size: 15px; font-weight: 700; font-variant-numeric: tabular-nums; }
.mm-ledsum { margin: 2px 0 6px; }
.mm-ledsum .rowl { display: flex; justify-content: space-between; align-items: baseline; gap: 10px; padding: 12px 2px; border-bottom: 1px solid var(--line); }
.mm-ledsum .rowl span { font-size: 15px; color: var(--text); }
.mm-ledsum .rowl small { display: block; font-size: 12px; color: var(--muted); margin-top: 1px; }
.mm-ledsum .rowl b { font-size: 15px; font-weight: 700; color: var(--text); white-space: nowrap; font-variant-numeric: tabular-nums; }
.mm-emptyline { font-size: 13px; color: var(--muted); line-height: 1.55; padding: 4px 2px 6px; }
.mm-emptyline b { display: block; font-size: 15px; font-weight: 600; color: var(--text); }
"""


# 미끄러지는 밑줄 탭 (2026-12-10): 하단 메뉴처럼, 고른 칸 아래 밑줄이 옆으로 미끄러져 가요.
# 하단 메뉴를 뺀 모든 segmented_control(보관 위치, 기간, 끼니, 인원 ...)에 같이 적용돼요.
# 몇 번째 칸을 골랐는지는 CSS :has() 로 세서 --seg-i / --seg-n 에 넣고, 밑줄의 left 가 그 값을 따라 움직여요.
_SEG = ('.stApp [data-testid="stButtonGroup"] > div:has(> button[data-variant="segmented_control"])'
        ':not(.st-key-bottomnav div)')
SLIDE_TABS_CSS = f"""
.stApp .stElementContainer:has(> [data-testid="stButtonGroup"] > div > button[data-variant="segmented_control"]):not(.st-key-bottomnav),
.stApp [data-testid="stButtonGroup"]:has(> div > button[data-variant="segmented_control"]):not(.st-key-bottomnav *) {{ width: 100% !important; }}
{_SEG}:has(> button:nth-child(5)) > button[data-variant][data-variant]:not([data-zz]) * {{ font-size: 13px; letter-spacing: -.02em; }}
{_SEG} {{ position: relative; display: flex !important; flex-wrap: nowrap !important; gap: 0 !important; width: 100% !important; max-width: none !important;
  border-bottom: 1px solid var(--line); background: transparent !important; padding: 0 !important; overflow: visible !important; }}
{_SEG} > button[data-variant][data-variant]:not([data-zz]) {{ flex: 1 1 0 !important; min-width: 0 !important; min-height: 0 !important;
  padding: 9px 2px !important; background: transparent !important; border: 0 !important; border-radius: 0 !important; box-shadow: none !important;
  color: var(--muted) !important; font-weight: 600; white-space: nowrap; transition: color .25s ease; }}
{_SEG} > button[data-variant][data-variant]:not([data-zz]) * {{ color: inherit !important; font-size: 14px; }}
{_SEG} > button[data-variant][data-selected="true"]:not([data-zz]) {{ color: var(--text) !important; font-weight: 800; }}
{_SEG}::after {{ content: ""; position: absolute; bottom: -1px; height: 2.5px; border-radius: 2px; background: var(--text); pointer-events: none;
  left: calc(100% * var(--seg-i, 0) / var(--seg-n, 1)); width: calc(100% / var(--seg-n, 1)); opacity: var(--seg-on, 0);
  transition: left .38s cubic-bezier(.3, .85, .3, 1), opacity .2s ease; }}
@media (prefers-reduced-motion: reduce) {{ {_SEG}::after {{ transition: none; }} }}
""" + "\n".join(f"{_SEG}:has(> button:nth-child({n}):last-child) {{ --seg-n: {n}; }}" for n in range(2, 9)) \
    + "\n" + "\n".join(f'{_SEG}:has(> button:nth-child({i})[data-selected="true"]) {{ --seg-i: {i - 1}; --seg-on: 1; }}'
                       for i in range(1, 9))


MEMO_THEME_DARK_CSS = (".mm-frrow svg, .mm-logomascot, .mm-askhead img { background: #E3E9E5; border-radius: 50%; }"
                       " .st-key-frgrp button::before { background-color: #E3E9E5 !important; }")


def _vars(palette: dict) -> str:
    return ":root { " + "; ".join(f"--{k}: {v}" for k, v in palette.items()) + "; }"


def build_css(s: dict) -> str:
    """현재 상태에 맞는 CSS 전체를 만든다.

    s 에 들어있는 값
      mode          화면 모드 (light / dark / system)
      theme         THEMES 의 키 (herb / orange / red / yellow)
      nav_index     하단 메뉴에서 선택된 칸의 순서(0~2), 없으면 None
      splash        첫 화면(스플래시)인지
      pop_hash      방금 좋아요를 누른 항목의 해시 (이것만 팝 애니메이션)
      liked_hashes  좋아요 상태인 항목들의 해시
      cal           {key: {lunch, dinner, sel, today}}  달력의 날짜 칸
      dot_index     홈 캐러셀에서 선택된 점의 순서(0~3)
    """
    mode = s.get("mode", "light")
    theme_id = s.get("theme") if s.get("theme") in THEMES else "herb"
    theme = THEMES[theme_id]

    def palette(dark: bool) -> dict:
        p = dict(DARK if dark else LIGHT)
        p.update(theme["dark" if dark else "light"])
        return p

    # 시스템 설정 모드: 라이트 색을 기본으로 깔고, 기기가 다크면 @media 안의 다크 색이 덮어써요
    parts = [FONT_IMPORT, _vars(palette(mode == "dark")), BASE_CSS]

    # --- 아이콘 모양 ---
    for key, icon in ICON_BUTTONS.items():
        parts.append(f'.st-key-{key} button {{ --icon: url("{data_uri(icon)}"); }}')
    for key, icon in LIST_ROWS.items():
        parts.append(f'.st-key-{key} button {{ --icon: url("{data_uri(icon)}"); }}')
    chev = data_uri("chevron-right")
    parts.append(
        f'[class*="st-key-my_"] button, .st-key-more_btn button {{ --chev: url("{chev}"); }}\n'
        f'.st-key-chip_people button {{ --icon: url("{data_uri("users")}"); --chev: url("{data_uri("chevron-down")}"); }}\n'
        f'.st-key-chip_range button {{ --icon: url("{data_uri("calendar")}"); --chev: url("{data_uri("chevron-down")}"); }}\n'
        f'.st-key-gen button {{ --icon: url("{data_uri("sparkles")}"); }}\n'
        f'.st-key-soft_shop button {{ --icon: url("{data_uri("cart")}"); }}\n'
        f'.st-key-soft_next button, .st-key-soft_compare button {{ --icon: url("{chev}"); }}\n'
        f'[class*="st-key-like"] button {{ --icon: url("{data_uri("heart")}"); }}'
    )
    for key, icon in SOFT_ICONS.items():
        parts.append(f'.st-key-{key} button {{ --icon: url("{data_uri(icon)}"); }}\n.st-key-{key} button::before {{ display: block; }}')
    parts.append(EXTRA_CSS)
    parts.append(HOME_V2_CSS)
    parts.append(FRIDGE_V2_CSS)
    parts.append(SIMPLE_V2_CSS)
    if theme_id == "memo":
        parts.append(MEMO_THEME_CSS)
        if mode == "dark":
            parts.append(MEMO_THEME_DARK_CSS)
        elif mode == "system":
            parts.append("@media (prefers-color-scheme: dark) { " + MEMO_THEME_DARK_CSS + " }")

    # --- 하단 메뉴: 아이콘(칸 순서대로)과 선택 칸의 위치. 버튼이 바로 들어있든, 한 겹 감싸져 있든 둘 다 맞게 ---
    # (버튼 세 개는 서로 형제라서 nth-of-type 으로 순서를 세요. 예전 nth-child 방식은 라벨 칸까지 세는 바람에
    #  세 칸 모두 두 번째 아이콘(포크·나이프)이 들어가는 문제가 있었어요)
    idx = s.get("nav_index")
    parts.append(f".st-key-bottomnav {{ --nav-i: {idx if idx is not None else 0}; --nav-on: {1 if idx is not None else 0}; "
                 f"--nav-n: {int(s.get('nav_count') or len(NAV_ICONS))}; }}")

    # --- 식단 생성 3단계: 선택된 끼니 버튼은 포인트 색 바탕 + 굵은 테두리 + 대비 글자 + 체크 ---
    # (여러 끼니를 함께 고를 수 있어요: 켜진 끼니마다 강조. 예전처럼 글자 하나를 넘겨도 돼요)
    sel = s.get("meal_sel")
    sel = [sel] if isinstance(sel, str) else list(sel or ["dinner"])
    parts.append(f'.st-key-mealrow button {{ --check: url("{data_uri("check")}"); }}')
    for meal_sel in [m for m in sel if m in ("breakfast", "lunch", "dinner")]:
        parts.append(
            f'.st-key-meal_{meal_sel} button, .st-key-meal_{meal_sel} button:hover {{ background: var(--accent) !important; '
            f'border-color: var(--accent) !important; color: var(--on) !important; font-weight: 800; '
            f'box-shadow: 0 4px 12px var(--shadow) !important; }}\n'
            f'.st-key-meal_{meal_sel} button::before {{ display: block; }}'
        )

    # --- 홈 캐러셀 점: 선택된 점은 길쭉한 포인트 색 ---
    di = s.get("dot_index", 0)
    parts.append(f'.st-key-dot_{di} button::before {{ background: var(--accent); width: 22px; border-radius: 6px; }}')

    # --- 테마 화면: 색 동그라미, 지금 고른 화면 모드·테마 색에 체크 표시 ---
    parts.append(f'[class*="st-key-tmode_"] button, [class*="st-key-tcolor_"] button {{ --check: url("{data_uri("check")}"); }}')
    for tid, t in THEMES.items():
        parts.append(f'.st-key-tcolor_{tid} button {{ --dot: {t["dot"]}; }}')
    parts.append(f'.st-key-tmode_{mode} button::after, .st-key-tcolor_{theme_id} button::after {{ opacity: 1; }}\n'
                 f'.st-key-tmode_{mode} button, .st-key-tcolor_{theme_id} button {{ font-weight: 700 !important; }}')

    # --- 달력 칸: 아침 = 하늘 점, 점심 = 노랑 점, 저녁 = 보라 점 (있는 끼니만 가운데 정렬) ---
    meal_color = {"breakfast": "var(--sky)", "lunch": "var(--yellow)", "dinner": "var(--purple)"}
    for key, info in s.get("cal", {}).items():
        sel = f".st-key-calgrid .st-key-cal_{key} button"
        colors = [c for m, c in meal_color.items() if info.get(m)]
        if colors:
            shadows = ", ".join(f"{9 * i}px 0 0 {c}" for i, c in enumerate(colors) if i)
            parts.append(f"{sel}::after {{ background: {colors[0]}; left: calc(50% - {4.5 * (len(colors) - 1)}px);"
                         + (f" box-shadow: {shadows};" if shadows else "") + " }")
        if info["today"]:
            parts.append(f"{sel} {{ box-shadow: inset 0 0 0 2px var(--accent); }}")
            # 홈에서는 오늘을 손으로 그린 동그라미로 (글자색을 따라가요)
            parts.append(f".st-key-homecal {sel} {{ box-shadow: none; font-weight: 900; }}\n"
                         f'.st-key-homecal {sel}::before {{ content: ""; position: absolute; inset: 2px 0 auto; margin: 0 auto; width: 44px; height: 40px; '
                         f'background-color: var(--text); -webkit-mask: url("{HAND_CIRCLE}") center / contain no-repeat; '
                         f'mask: url("{HAND_CIRCLE}") center / contain no-repeat; pointer-events: none; }}')
        if info["sel"]:
            parts.append(f"{sel} {{ background: var(--soft) !important; box-shadow: none; }}")

    # --- 좋아요 하트: 켜진 하트는 안쪽을 채움 (사진 위 하트는 흰색 그대로 채움) ---
    filled = data_uri("heart", fill=True)
    for h in sorted(s.get("liked_hashes", [])):
        parts.append(
            f'.st-key-like_{h} button, .st-key-likep_{h} button {{ --icon: url("{filled}"); }}\n'
            f".st-key-like_{h} button::before {{ background-color: var(--like); }}\n"
            f".st-key-likep_{h} button::before {{ background-color: var(--like); filter: drop-shadow(0 1px 3px rgba(0,0,0,.35)); }}"
        )
    if s.get("pop_hash"):
        h = s["pop_hash"]
        parts.append(
            f".st-key-like_{h} button::before, .st-key-likep_{h} button::before {{ animation: mm-pop .45s cubic-bezier(.2, .9, .3, 1.4); }}\n"
            f'.st-key-like_{h} button::after, .st-key-likep_{h} button::after {{ content: ""; position: absolute; inset: 0; margin: auto; width: 28px; height: 28px; '
            f"border-radius: 50%; border: 2px solid var(--like); pointer-events: none; animation: mm-burst .5s ease-out forwards; }}"
        )

    if s.get("splash"):
        parts.append(SPLASH_CSS)
    if mode == "dark":
        parts.append(DARK_CSS)
    elif mode == "system":
        parts.append("@media (prefers-color-scheme: dark) {\n" + _vars(palette(True)) + "\n" + DARK_CSS + "\n}")
    parts.append(SLIDE_TABS_CSS)        # 마지막에 넣어서 테마별 '박스 탭' 규칙보다 이기게
    return "\n".join(parts)
