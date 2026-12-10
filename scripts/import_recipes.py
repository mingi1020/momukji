"""모먹지? 공공 레시피 가져오기 스크립트 (앱과 따로, 가끔 한 번씩 실행해요)

    python scripts\\import_recipes.py              식품안전나라에서 받아서 imported_menus.json 에 저장
    python scripts\\import_recipes.py --dry-run    저장하지 않고 몇 개가 들어올지만 보기
    python scripts\\import_recipes.py --raw foodsafety_recipes_raw.json   인터넷 없이, 예전에 받아 둔 파일로 다시 만들기

[어디서 가져오나요?]
  식품의약품안전처 식품안전나라 '조리식품의 레시피 DB' (공식 Open API, 서비스 이름 COOKRCP01, 무료)
  https://www.foodsafetykorea.go.kr/api/ 에서 회원가입 -> 인증키 신청을 하면 키를 받아요.
  키는 아래 둘 중 한 곳에 넣어 주세요. (키는 화면·파일에 찍지 않아요)
    1) 환경변수 (CMD:  set FOODSAFETY_API_KEY=발급받은키)
    2) .streamlit\\secrets.toml 에  FOODSAFETY_API_KEY = "발급받은키"
  이용 조건(출처 표시)은 식품안전나라 안내를 따라 주세요. 앱은 레시피 소개 글에 '식품안전나라 공공 레시피'라고 적어요.

[무엇을 저장하나요?]
  - foodsafety_recipes_raw.json : 받은 원본 그대로 (다음에 --raw 로 인터넷 없이 다시 만들 수 있게)
  - imported_menus.json         : 모먹지? 메뉴로 바꾼 결과. 앱은 켤 때 이 파일을 읽어 기존 메뉴 뒤에 덧붙여요.
  기존 메뉴(menu_data.py 의 MENUS)는 바꾸지 않아요. 이름이 같은 메뉴는 가져오지 않아요.
  두 파일이 이미 있으면 저장 전에 '이름.날짜시간.bak' 으로 복사해 둬요. 가져온 메뉴를 빼고 싶으면 imported_menus.json 만 지우면 돼요.

[어떤 메뉴가 빠지나요?]  (자세한 규칙은 recipe_import.py 맨 위 설명)
  후식·기타 종류, 가격표에 없는 재료가 들어간 메뉴(식비를 계산할 수 없어서), 조리 순서가 없는 메뉴.
  끝에 '가격표에 없어서 많이 빠진 재료' 순위를 보여줘요. menu_data.py 가격표에 그 재료를 더하고
  scripts\\update_prices.py 로 시세를 받은 뒤 다시 실행하면 더 많은 메뉴가 들어와요.
"""

import argparse
import datetime as dt
import json
import os
import shutil
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import menu_data  # noqa: E402
import recipe_import  # noqa: E402

SERVICE = "COOKRCP01"
PAGE = 1000                     # API 가 한 번에 주는 최대 개수
RAW_PATH = ROOT / "foodsafety_recipes_raw.json"
URL = "http://openapi.foodsafetykorea.go.kr/api/{key}/" + SERVICE + "/json/{start}/{end}"


class ApiError(Exception):
    pass


def read_key() -> str:
    key = os.environ.get("FOODSAFETY_API_KEY", "").strip()
    if key:
        return key
    sec = ROOT / ".streamlit" / "secrets.toml"
    if sec.exists():
        try:
            import tomllib
            return str(tomllib.loads(sec.read_text(encoding="utf-8")).get("FOODSAFETY_API_KEY", "")).strip()
        except Exception:
            pass
    return ""


def fetch_page(key: str, start: int, end: int) -> dict:
    """한 쪽(start~end)을 받아요. 실패하면 2번 더 해 보고, 그래도 안 되면 ApiError (키는 메시지에 넣지 않아요)"""
    url = URL.format(key=key, start=start, end=end)
    last = ""
    for attempt in range(3):
        try:
            with urllib.request.urlopen(url, timeout=30) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            body = data.get(SERVICE)
            if not body:   # 키가 틀리면 최상위에 RESULT 만 와요
                res = data.get("RESULT", {})
                raise ApiError(f"{res.get('CODE', '?')} {res.get('MSG', '응답 형식이 달라요')}")
            code = body.get("RESULT", {}).get("CODE", "")
            if code not in ("INFO-000", "INFO-200"):
                raise ApiError(f"{code} {body.get('RESULT', {}).get('MSG', '')}")
            return body
        except ApiError:
            raise
        except (urllib.error.URLError, TimeoutError, ValueError) as e:
            last = type(e).__name__ + (f" {getattr(e, 'reason', '')}" if getattr(e, "reason", "") else "")
            time.sleep(1 + attempt)
    raise ApiError(f"인터넷 연결 또는 서버 문제로 받지 못했어요 ({last})")


def fetch_all(key: str) -> list:
    rows, start, total = [], 1, None
    while total is None or start <= total:
        body = fetch_page(key, start, start + PAGE - 1)
        total = int(body.get("total_count") or 0)
        got = body.get("row") or []
        rows.extend(got)
        print(f"  받는 중: {len(rows)} / {total}")
        if not got:
            break
        start += PAGE
    return rows


def backup_then_write(path: Path, data: dict) -> None:
    """이미 있으면 '이름.날짜시간.bak' 으로 복사해 두고, 임시 파일에 쓴 뒤 바꿔치기 (중간에 꺼져도 깨지지 않게)"""
    if path.exists():
        stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        shutil.copy2(path, path.with_name(f"{path.name}.{stamp}.bak"))
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="식품안전나라 공공 레시피를 모먹지? 메뉴로 가져와요")
    ap.add_argument("--raw", help="인터넷 대신 예전에 받아 둔 원본 파일(foodsafety_recipes_raw.json)을 써요")
    ap.add_argument("--dry-run", action="store_true", help="저장하지 않고 결과만 보여줘요")
    ap.add_argument("--out", help="결과 파일 경로 (기본: imported_menus.json)")
    ap.add_argument("--show", type=int, default=10, help="예시로 보여줄 메뉴 수")
    args = ap.parse_args(argv)

    if args.raw:
        try:
            raw = json.loads(Path(args.raw).read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            print(f"원본 파일을 읽지 못했어요: {e}")
            return 1
        rows = raw.get("rows", []) if isinstance(raw, dict) else raw
        fetched_at = raw.get("fetched_at", "") if isinstance(raw, dict) else ""
        print(f"원본 파일에서 {len(rows)}개를 읽었어요.")
    else:
        key = read_key()
        if not key:
            print("식품안전나라 인증키가 없어요. 이 파일 맨 위 설명대로 FOODSAFETY_API_KEY 를 넣어 주세요.")
            return 1
        print("식품안전나라에서 레시피를 받는 중이에요...")
        try:
            rows = fetch_all(key)
        except ApiError as e:
            print(f"받지 못했어요: {e}")
            print("  - INFO-100: 인증키가 틀렸어요 / INFO-300: 하루 사용량을 넘었어요 / 그 밖: 잠시 뒤 다시 해 보세요")
            return 1
        fetched_at = dt.datetime.now().isoformat(timespec="seconds")
        if not args.dry_run:
            backup_then_write(RAW_PATH, {"service": SERVICE, "fetched_at": fetched_at, "rows": rows})
            print(f"원본을 {RAW_PATH.name} 에 저장했어요.")

    base_names = [m.name for m in menu_data.MENUS if m.name not in menu_data.IMPORTED_NAMES]
    result = recipe_import.convert_all(rows, base_names)
    menus = result["menus"]

    names = {"one": "일품", "main": "주메뉴", "soup": "국·찌개", "side": "반찬"}
    print(f"\n메뉴로 바꾼 것: {len(menus)}개 / 받은 것 {len(rows)}개")
    by_role = {}
    for m in menus:
        by_role[m["role"]] = by_role.get(m["role"], 0) + 1
    print("  " + (", ".join(f"{names[r]} {n}개" for r, n in by_role.items()) or "(없음)"))
    if result["skipped"]:
        print("빠진 이유:")
        for why, n in sorted(result["skipped"].items(), key=lambda kv: -kv[1]):
            print(f"  {why}: {n}개")
    if result["missing"]:
        top = list(result["missing"].items())[:15]
        print("가격표에 없어서 많이 빠진 재료 (menu_data.py 에 더하면 메뉴가 늘어요):")
        print("  " + ", ".join(f"{k}({v})" for k, v in top))
    for m in menus[:args.show]:
        rec = ", ".join(f"{k} {v:g}" for k, v in m["recipe"].items())
        print(f"  - {m['name']} [{names[m['role']]}{', 매움' if m['spicy'] else ''}] {rec}")

    if args.dry_run:
        print("\n--dry-run 이라서 저장하지 않았어요.")
        return 0
    out = Path(args.out) if args.out else menu_data.imported_path()
    backup_then_write(out, {"source": recipe_import.SOURCE_LABEL, "service": SERVICE, "fetched_at": fetched_at,
                            "made_at": dt.datetime.now().isoformat(timespec="seconds"), "menus": menus})
    print(f"\n{out.name} 에 {len(menus)}개를 저장했어요. 앱을 다시 켜면 식단 추천에 들어가요.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
