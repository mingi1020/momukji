"""모먹지? 레시피 읽기 (v1, AI 전용 식단)

레시피 화면이 메뉴 이름으로 조리법을 찾는 곳이에요. 레시피 파일(recipes.py, recipe_detail.py)은 보지 않아요.
찾는 순서
  1) AI 가 만든 메뉴: menu_data.AI_INFO (앱을 켤 때 ai_menu 표에서 다시 불러와요)
  2) 지난 식단의 기존 메뉴: Access 의 menu·menu_step 표 (읽기만 해요)
  3) 둘 다 없으면: 짧은 기본 안내 + 유튜브 검색 링크(화면에서 따로 보여 줘요)
"""

import db
import menu_data
import repo

DEFAULT_TIP = "처음 만들 때는 불을 약하게 시작하고, 간은 마지막에 맞추면 실패가 적어요."
DEFAULT_STEPS = ["재료를 손질해요.", "레시피 영상이나 검색 결과를 참고해 조리해요.", "간을 보고 마무리해요."]


def _ai(name: str):
    d = menu_data.AI_INFO.get(name)
    if not d:
        return None
    return {"minutes": int(d["minutes"]), "difficulty": int(d["difficulty"]), "summary": d["summary"],
            "steps": list(d["steps"]), "tip": d.get("tip") or DEFAULT_TIP, "source": "ai",
            "storage": d.get("storage", ""), "substitutes": list(d.get("substitutes") or [])}


def menu_info(name: str, ai: bool | None = None) -> dict:
    """{minutes, difficulty, summary, steps, tip, source, storage, substitutes}
    ai=False 이면(지난 식단의 기존 메뉴) DB 레시피를 먼저 봐요. AI 가 같은 이름으로 만든 레시피가 옛 기록을 덮지 않게요"""
    found = _ai(name) if ai is not False else None
    if found:
        return found
    try:
        with db.session() as c:
            r = repo.menu_recipe(c, name)
    except Exception:  # noqa: BLE001  DB 를 못 읽어도 화면은 그려요
        r = None
    if r and r["steps"]:
        return {**r, "tip": DEFAULT_TIP, "source": "db", "storage": "", "substitutes": []}
    found = _ai(name)
    if found:
        return found
    return {"minutes": (r or {}).get("minutes", 20), "difficulty": (r or {}).get("difficulty", 2),
            "summary": (r or {}).get("summary", ""), "steps": list(DEFAULT_STEPS), "tip": DEFAULT_TIP, "source": "none",
            "storage": "", "substitutes": []}


def cook_minutes(names: list, ai_names=None) -> int:
    """여러 메뉴를 함께 만들 때 대략 걸리는 시간(5분 단위 올림): 가장 오래 걸리는 메뉴 + 나머지의 절반"""
    times = sorted((menu_info(n, None if ai_names is None else n in ai_names)["minutes"] for n in names), reverse=True)
    if not times:
        return 0
    total = times[0] + sum(times[1:]) / 2
    return int(-(-total // 5) * 5)
