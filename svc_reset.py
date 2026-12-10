"""모먹지? 기록 초기화 (마이페이지 > 데이터 백업·복원)

- 지우기 전에 항상 DB 파일 전체를 'before_reset' 이름으로 백업해요. 같은 화면의 '이 백업으로 되돌리기'로 되살릴 수 있어요.
- 고른 묶음만 지워요. 메뉴·재료·가격표·설정(테마, 제외 재료 등)·AI 가 만든 메뉴는 그대로 둬요.
    meals  : 식단 기록·달력·조리 기록·장보기 목록·구매 기록·AI 호출 기록
    fridge : 냉장고 재료·입출고 기록·남은 음식
    prefs  : 좋아요/싫어요 취향과 그 기록
"""

import db
import repo

GROUP_LABELS = {
    "meals": "식단 기록 (달력·조리 기록·장보기·구매 기록·AI 호출 기록)",
    "fridge": "냉장고 (재료·입출고 기록·남은 음식)",
    "prefs": "취향 (좋아요·싫어요)",
}


def counts() -> dict:
    """묶음마다 지금 몇 건이 있는지 {묶음: {표: 건수}}"""
    with db.session() as c:
        return {g: {t: repo.count_rows(c, t) for t in tables} for g, tables in repo.RESET_COUNT_TABLES.items()}


def reset(groups) -> dict:
    """고른 묶음을 지운다. 반환: {backup: 백업 파일 경로, groups: [지운 묶음]}"""
    groups = [g for g in groups if g in GROUP_LABELS]
    if not groups:
        raise ValueError("초기화할 항목을 하나 이상 골라 주세요.")
    path = db.get_db().backup("before_reset")         # 실패하면 여기서 멈춰서 아무것도 지우지 않아요
    with db.session() as c:
        repo.reset_records(c, groups)
    return {"backup": path, "groups": groups}
