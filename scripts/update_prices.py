"""모먹지? 식재료 시세 갱신 스크립트 (앱과 따로, 가끔 한 번씩 실행해요)

    python scripts\\update_prices.py              모든 재료 시세를 모아 ingredient_prices.json 에 저장
    python scripts\\update_prices.py --dry-run    저장하지 않고 결과만 보기
    python scripts\\update_prices.py --only 양파,대파,계란   일부 재료만

[어디서 가져오나요?]
  네이버 '검색 API - 쇼핑' (공식 API, 무료, 하루 25,000번까지)
  https://developers.naver.com 에서 애플리케이션을 등록하면 Client ID / Client Secret 을 받아요.
  키는 아래 둘 중 한 곳에 넣어 주세요. (앱의 상품 비교 화면과 같은 키예요)
    1) .streamlit\\secrets.toml 의 NAVER_CLIENT_ID, NAVER_CLIENT_SECRET
    2) 환경변수 (CMD:  set NAVER_CLIENT_ID=...  /  set NAVER_CLIENT_SECRET=...)
  쇼핑 '웹페이지'를 몰래 긁어오는 방식(크롤링)은 약관 위반이고 자주 차단돼서 쓰지 않아요.

[어떻게 계산하나요?]
  1) 재료마다 검색어로 상품을 최대 40개 받아요. (식품 분류만, 즙·분말·양념 같은 엉뚱한 상품은 걸러요)
  2) 상품 이름에서 양을 읽어요. 예) "양파 3kg" -> 3000g, "계란 30구" -> 30개
     '개·단·모·마리' 단위 재료는 무게만 적힌 상품이면 '1개 평균 무게'로 바꿔요. (예: 양파 1개 = 약 200g, 추정치)
  3) 상품마다 '단위당 가격'(1g당, 1개당 ...)을 구하고, 가장 싼 쪽 25% 와 가장 비싼 쪽 25% 를 뺀 나머지의 평균을 써요.
     (한두 개 이상한 상품 때문에 값이 튀지 않게)

[실패하면?]  -> 그 재료는 '예전 가격을 그대로' 써요. 앱은 아무 문제 없이 동작해요.
  - 키가 없거나 틀림, 인터넷 끊김, 요청 제한(차단), 쓸 만한 상품이 3개 미만
  - 새 가격이 예전 가격의 1/3 보다 싸거나 3배보다 비쌈 (상품 이름을 잘못 읽었을 가능성이 커서 버려요. --force 로 무시 가능)
  저장할 때는 이전 파일을 ingredient_prices.json.bak 으로 남겨요.
"""

import argparse
import datetime as dt
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import menu_data  # noqa: E402
import prices  # noqa: E402

API_URL = "https://openapi.naver.com/v1/search/shop.json"
MIN_SAMPLES = 3          # 이보다 적으면 믿기 어려워서 예전 가격 유지
MAX_RATIO = 3.0          # 예전 가격 대비 3배 넘게 다르면 버림
TRIM = 0.25              # 위아래 25% 씩 빼고 평균
SLEEP = 0.15             # 요청 사이 쉬는 시간(초) - API 에 부담을 덜 주려고

# 어떤 재료든 이런 말이 들어간 상품은 식재료가 아닐 가능성이 커서 빼요 (재료별 allow 로 풀 수 있어요)
# ('환'은 '친환경'까지 걸러 버려서 넣지 않았어요)
GLOBAL_EXCLUDE = ["즙", "분말", "가루", "엑기스", "진액", "모종", "씨앗", "종자", "강아지", "고양이", "반려",
                  "사료", "간식", "캔들", "장난감", "밀키트", "양념", "소스", "즉석", "레토르트", "컵"]

# 단위별로 '몇 개'를 뜻하는 말 (긴 말을 먼저 써야 '개입' 이 '개' 로 잘리지 않아요)
COUNT_WORDS = {
    "개": ["개입", "개", "입", "구", "ea"],
    "마리": ["마리", "미"],
    "모": ["모", "개"],
    "단": ["단", "봉"],
    "봉": ["봉", "팩", "개입", "개", "입"],
    "캔": ["캔", "개입", "개"],
}

# 재료별 검색 방법
#   query     : 네이버 쇼핑 검색어
#   must      : 상품 이름에 이 중 하나는 꼭 들어가야 해요 (must_re 는 정규식)
#   exclude   : 이런 말이 있으면 빼요 / allow : GLOBAL_EXCLUDE 중 이 재료에서는 허용할 말
#   g_per_unit: 개·단·모·마리 단위 재료의 '1단위 평균 무게(g)' (추정치, 무게만 적힌 상품을 셀 때 써요)
#   count_words / per_unit : 단위를 세는 말을 바꾸거나, 센 수를 나눌 때 (김밥김: 10장 = 1봉)
SEARCH = {
    "돼지고기 앞다리살": {"query": "돼지고기 앞다리살 국내산", "must": ["앞다리"], "exclude": ["훈제", "돈까스", "수육용 완제품"]},
    "돼지고기 삼겹살": {"query": "삼겹살 국내산 냉장", "must": ["삼겹"], "exclude": ["훈제", "구이 완제품"]},
    "닭다리살": {"query": "닭다리살 정육 냉장", "must": ["다리살", "다리정육"], "exclude": ["훈제", "스테이크", "치킨"]},
    "닭가슴살": {"query": "생닭가슴살 냉장", "must": ["가슴살"], "exclude": ["훈제", "스테이크", "볼", "소시지", "큐브", "맛"]},
    "소고기 불고기용": {"query": "소고기 불고기용", "must": ["불고기"], "exclude": ["양념"]},
    "소고기 국거리": {"query": "소고기 국거리 양지", "must": ["국거리"]},
    "돼지고기 다짐육": {"query": "돼지고기 다짐육", "must": ["다짐", "민찌"], "exclude": ["만두"]},
    "고등어": {"query": "손질 고등어", "must": ["고등어"], "exclude": ["통조림", "캔", "조림"], "g_per_unit": 300},
    "오징어": {"query": "손질 오징어", "must": ["오징어"], "exclude": ["채", "진미", "젓", "볶음", "구이", "다리"],
              "g_per_unit": 300},
    "삼치": {"query": "손질 삼치", "must": ["삼치"], "exclude": ["캔"], "g_per_unit": 400},
    "냉동 새우살": {"query": "냉동 새우살 칵테일새우", "must": ["새우"], "exclude": ["튀김", "까스", "볶음밥", "만두", "깡", "젓"]},
    "바지락": {"query": "해감 바지락", "must": ["바지락"], "exclude": ["바지락살", "칼국수", "육수"]},
    "북어채": {"query": "황태채", "must": ["황태채", "북어채"]},
    "진미채": {"query": "진미채", "must": ["진미"]},
    "멸치(볶음용)": {"query": "볶음용 멸치", "must": ["멸치"], "exclude": ["육수", "다시"]},
    "건미역": {"query": "자른미역", "must": ["미역"], "exclude": ["줄기", "미역국"]},   # "국" 만 쓰면 '국내산' 까지 빠져요
    "계란": {"query": "계란 30구", "must": ["계란", "달걀", "특란", "대란"],
            "exclude": ["메추리", "구운", "훈제", "맥반석", "반숙", "장조림"]},
    "두부": {"query": "부침두부", "must": ["두부"], "exclude": ["순두부", "연두부", "유부", "튀김", "과자", "면"],
            "g_per_unit": 300},
    "순두부": {"query": "순두부", "must": ["순두부"], "exclude": ["찌개", "라면"], "g_per_unit": 350},
    "메추리알": {"query": "깐 메추리알", "must": ["메추리"], "exclude": ["장조림", "훈제", "구운"],
               "count_words": ["구", "알", "개"], "g_per_unit": 10},
    "양파": {"query": "양파 국내산", "must": ["양파"], "exclude": ["링", "장아찌", "절임", "볶음", "후레이크"],
            "g_per_unit": 200},
    "대파": {"query": "대파 국내산", "must": ["대파"], "exclude": ["냉동", "건조"], "g_per_unit": 800},
    "콩나물": {"query": "콩나물", "must": ["콩나물"], "exclude": ["무침", "콩나물국", "국밥", "재배기"]},
    "시금치": {"query": "시금치", "must": ["시금치"], "exclude": ["나물", "냉동"]},
    "애호박": {"query": "애호박", "must": ["애호박"], "exclude": ["말린", "건"], "g_per_unit": 300},
    "감자": {"query": "감자 국내산", "must": ["감자"], "exclude": ["칩", "전분", "고구마", "씨감자", "튀김", "과자", "샐러드"],
            "g_per_unit": 150},
    "당근": {"query": "당근 국내산", "must": ["당근"], "exclude": ["주스", "케이크"], "g_per_unit": 200},
    "오이": {"query": "백오이", "must": ["오이"], "exclude": ["피클", "소박이", "오이지"], "g_per_unit": 200},
    "양배추": {"query": "양배추", "must": ["양배추"], "exclude": ["샐러드"]},
    "상추": {"query": "상추", "must": ["상추"]},
    "샐러드채소": {"query": "샐러드 채소 믹스", "must": ["샐러드"], "exclude": ["드레싱", "닭", "도시락"]},
    "연근": {"query": "연근", "must": ["연근"], "exclude": ["조림", "차", "칩"]},
    "김치": {"query": "포기김치", "must": ["김치"], "exclude": ["볶음", "찌개", "만두", "라면", "전"]},
    "무": {"query": "세척 월동무", "must_re": r"(월동무|세척무|다발무|제주무|국내산\s*무|(^|\s)무\s*\d)",
          "exclude": ["말랭이", "단무지", "절임", "생채", "치킨무"], "g_per_unit": 1500},
    "알배추": {"query": "알배추", "must": ["알배추", "알배기"], "count_words": ["통", "포기", "개"], "g_per_unit": 1200},
    "느타리버섯": {"query": "느타리버섯", "must": ["느타리"]},
    "부추": {"query": "부추", "must": ["부추"], "exclude": ["김치", "전"]},
    "숙주": {"query": "숙주나물", "must": ["숙주"], "exclude": ["무침"]},
    "가지": {"query": "가지 국내산", "must": ["가지"], "exclude": ["말린", "건"], "g_per_unit": 150},
    "브로콜리": {"query": "브로콜리 국내산", "must": ["브로콜리"], "exclude": ["냉동", "새싹"],
              "count_words": ["송이", "개"], "g_per_unit": 300},
    "쌀": {"query": "백미 쌀 10kg", "must": ["쌀", "백미"],
          "exclude": ["현미", "찹쌀", "흑미", "잡곡", "쌀국수", "떡", "과자", "누룽지", "햇반", "즉석밥"]},
    "소면": {"query": "소면", "must": ["소면"], "exclude": ["비빔"]},
    "우동면": {"query": "우동면 사리", "must": ["우동"], "exclude": ["라면", "용기"]},
    "칼국수면": {"query": "칼국수 생면", "must": ["칼국수"], "exclude": ["라면", "용기"]},
    "당면": {"query": "당면", "must": ["당면"], "exclude": ["잡채밥"]},
    "떡볶이떡": {"query": "떡볶이떡 쌀떡", "must": ["떡볶이", "쌀떡", "밀떡"], "exclude": ["라볶이"]},
    "떡국떡": {"query": "떡국떡", "must": ["떡국"]},
    "라면사리": {"query": "라면사리", "must": ["사리"], "count_words": ["개입", "개", "봉", "입"]},
    "부침가루": {"query": "부침가루", "must": ["부침가루"], "allow": ["가루"]},
    "어묵": {"query": "사각어묵", "must": ["어묵"], "exclude": ["탕", "꼬치", "볶음"]},
    "소시지": {"query": "비엔나 소시지", "must": ["소시지", "소세지"], "exclude": ["핫도그"]},
    "참치캔": {"query": "참치캔 150g", "must": ["참치"], "exclude": ["회", "냉동", "마요", "비빔"]},
    "카레가루": {"query": "카레 분말 100g", "must": ["카레"], "allow": ["분말", "가루"]},
    "짜장가루": {"query": "짜장 분말", "must": ["짜장"], "allow": ["분말", "가루"], "exclude": ["라면"]},
    "햄(통조림)": {"query": "통조림 햄 200g", "must": ["햄"], "exclude": ["샌드", "버거", "소시지"]},
    "냉동 만두": {"query": "냉동 만두", "must": ["만두"], "exclude": ["만두피", "찐빵"]},
    "김밥김": {"query": "김밥김", "must": ["김밥"], "exclude": ["단무지", "햄", "세트", "재료"],
             "count_words": ["매", "장"], "per_unit": 10},
    "조미김": {"query": "도시락김", "must": ["김"], "exclude": ["자반", "김밥"]},
    "단무지": {"query": "김밥 단무지", "must": ["단무지"], "exclude": ["치킨무"]},
}

_WEIGHT = re.compile(r"(\d+(?:\.\d+)?)\s*(kg|g)(?![a-z])", re.IGNORECASE)
_MULT = re.compile(r"[xX×*]\s*(\d{1,3})(?!\d)(?!\s*(?:g|kg|ml|l)\b)", re.IGNORECASE)


# ------------------------------------------------------------------ 상품 이름 읽기
def clean_title(title: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", title or "")).strip()


def _grams(title: str):
    """상품 이름의 무게(g) x 묶음 수. 예) '양파 3kg' -> 3000, '두부 300g x 3' -> 900. 못 읽으면 None"""
    m = _WEIGHT.search(title)
    if not m:
        return None
    g = float(m.group(1)) * (1000 if m.group(2).lower() == "kg" else 1)
    mult = _MULT.search(title[m.end():])
    if mult:
        g *= max(1, min(50, int(mult.group(1))))
    return g if g > 0 else None


def _count(title: str, words: list):
    pattern = r"(\d+)\s*(?:" + "|".join(re.escape(w) for w in words) + r")"
    m = re.search(pattern, title, re.IGNORECASE)
    if not m:
        return None
    n = float(m.group(1))
    mult = _MULT.search(title[m.end():])
    if mult:
        n *= max(1, min(50, int(mult.group(1))))
    return n if n > 0 else None


def amount_in_unit(title: str, unit: str, spec: dict):
    """상품 하나에 '재료 단위(g, 개, 모 ...)'로 몇 만큼 들어 있는지. 못 읽으면 None"""
    if unit == "g":
        return _grams(title)
    n = _count(title, spec.get("count_words") or COUNT_WORDS.get(unit, [unit]))
    if n:
        return n / spec.get("per_unit", 1)
    if spec.get("g_per_unit"):
        g = _grams(title)
        if g:
            return g / spec["g_per_unit"]
    return None


def relevant(item: dict, spec: dict) -> bool:
    """식재료 검색 결과 중 '그 재료 자체'로 보이는 상품만 남긴다."""
    title = clean_title(item.get("title", ""))
    if item.get("category1") and item["category1"] != "식품":
        return False
    if spec.get("must_re"):
        if not re.search(spec["must_re"], title):
            return False
    elif spec.get("must") and not any(w in title for w in spec["must"]):
        return False
    allow = set(spec.get("allow", []))
    banned = [w for w in GLOBAL_EXCLUDE if w not in allow] + list(spec.get("exclude", []))
    return not any(w in title for w in banned)


def trimmed_mean(values: list) -> float:
    vals = sorted(values)
    k = int(len(vals) * TRIM)
    core = vals[k:len(vals) - k] if len(vals) - 2 * k >= 1 else vals
    return sum(core) / len(core)


def unit_prices(items: list, unit: str, spec: dict) -> list:
    """검색 결과 -> 쓸 만한 상품들의 단위당 가격 목록"""
    out = []
    for it in items:
        if not relevant(it, spec):
            continue
        try:
            price = int(it.get("lprice") or 0)
        except (TypeError, ValueError):
            continue
        amount = amount_in_unit(clean_title(it.get("title", "")), unit, spec)
        if price > 0 and amount:
            out.append(price / amount)
    return out


# ------------------------------------------------------------------ 네이버 API
class StopAll(Exception):
    """키가 틀렸거나 차단돼서 남은 재료도 더 물어보면 안 될 때"""


def read_keys() -> tuple:
    cid, secret = os.environ.get("NAVER_CLIENT_ID", ""), os.environ.get("NAVER_CLIENT_SECRET", "")
    if cid and secret:
        return cid, secret
    sec = ROOT / ".streamlit" / "secrets.toml"
    if sec.exists():
        try:
            import tomllib
            data = tomllib.loads(sec.read_text(encoding="utf-8"))
            return str(data.get("NAVER_CLIENT_ID", "")), str(data.get("NAVER_CLIENT_SECRET", ""))
        except Exception:
            pass
    return "", ""


def make_naver_fetch(client_id: str, client_secret: str):
    """검색어 -> 상품 목록(items) 을 돌려주는 함수를 만든다. 실패하면 예외."""
    def fetch(query: str) -> list:
        url = API_URL + "?" + urllib.parse.urlencode({"query": query, "display": 40, "sort": "sim"})
        req = urllib.request.Request(url, headers={"X-Naver-Client-Id": client_id,
                                                   "X-Naver-Client-Secret": client_secret})
        for attempt in range(2):
            try:
                with urllib.request.urlopen(req, timeout=8) as resp:
                    return json.loads(resp.read().decode("utf-8")).get("items", [])
            except urllib.error.HTTPError as e:
                if e.code in (401, 403):
                    raise StopAll("네이버 API 키가 틀렸거나 '쇼핑 검색' 사용 권한이 없어요 (HTTP %d)" % e.code) from e
                if e.code == 429 and attempt == 0:      # 너무 자주 물어봤어요 -> 잠깐 쉬고 한 번만 다시
                    time.sleep(2)
                    continue
                if e.code == 429:
                    raise StopAll("요청 제한에 걸렸어요(HTTP 429). 잠시 뒤 다시 실행해 주세요.") from e
                raise
            except (urllib.error.URLError, TimeoutError):
                if attempt == 0:
                    time.sleep(1)
                    continue
                raise
        return []
    return fetch


# ------------------------------------------------------------------ 갱신
def update(names: list, fetch, old: dict, now: str, force: bool = False, log=print) -> tuple:
    """재료마다 시세를 구해 새 가격 파일 내용을 만든다. 실패한 재료는 예전 값을 그대로 둔다.
    반환: (새 데이터, 바뀐 재료 수)"""
    items = dict((old or {}).get("items") or {})
    changed, stopped = 0, None
    for name in names:
        unit, pack_qty, base_price, _cat = menu_data.BASE_INGREDIENTS[name]
        prev = items.get(name)
        prev_up = float(prev["unit_price"]) if prev and prev.get("unit") == unit else base_price / pack_qty
        if stopped:
            log(f"  유지  {name}: {stopped}")
            continue
        spec = SEARCH.get(name, {"query": name, "must": [name]})
        try:
            ups = unit_prices(fetch(spec["query"]), unit, spec)
        except StopAll as e:
            stopped = str(e)
            log(f"  유지  {name}: {stopped}")
            continue
        except Exception as e:                       # 인터넷 끊김, 응답이 이상함 ...
            log(f"  유지  {name}: 가져오지 못했어요 ({type(e).__name__})")
            continue
        if len(ups) < MIN_SAMPLES:
            log(f"  유지  {name}: 쓸 만한 상품이 {len(ups)}개뿐이라 예전 가격을 써요")
            continue
        up = trimmed_mean(ups)
        ratio = up / prev_up if prev_up else 1.0
        if not force and not (1 / MAX_RATIO <= ratio <= MAX_RATIO):
            log(f"  유지  {name}: 새 값({up:,.2f}원/{unit})이 예전({prev_up:,.2f}원/{unit})과 너무 달라 버렸어요")
            continue
        items[name] = {"unit": unit, "unit_price": round(up, 4), "samples": len(ups),
                       "source": "naver", "updated_at": now}
        changed += 1
        pack = max(10, int(round(up * pack_qty / 10.0)) * 10)
        log(f"  갱신  {name}: {prev_up * pack_qty:,.0f}원 -> {pack:,}원 ({pack_qty:g}{unit} 기준, 상품 {len(ups)}개)")
        time.sleep(SLEEP)
    return {"updated_at": now if changed else (old or {}).get("updated_at"),
            "source_note": "네이버 쇼핑 검색 API 상품 가격(최저가)의 단위당 가격, 위아래 25% 를 뺀 평균",
            "items": items}, changed


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="식재료 시세를 모아 ingredient_prices.json 에 저장해요")
    ap.add_argument("--only", help="쉼표로 구분한 재료 이름만 (예: 양파,대파)")
    ap.add_argument("--dry-run", action="store_true", help="저장하지 않고 결과만 보여줘요")
    ap.add_argument("--force", action="store_true", help="예전 가격과 3배 넘게 달라도 저장해요")
    args = ap.parse_args(argv)

    names = list(menu_data.BASE_INGREDIENTS)
    if args.only:
        want = [n.strip() for n in args.only.split(",") if n.strip()]
        unknown = [n for n in want if n not in menu_data.BASE_INGREDIENTS]
        if unknown:
            print("모르는 재료 이름이에요:", ", ".join(unknown))
            return 2
        names = want

    cid, secret = read_keys()
    if not (cid and secret):
        print("네이버 API 키가 없어서 시세를 가져오지 않았어요. (가격 파일은 그대로예요)\n"
              "  1) https://developers.naver.com > Application > 애플리케이션 등록 > 사용 API: '검색'\n"
              "  2) 받은 Client ID / Secret 을 .streamlit\\secrets.toml 에 넣거나,\n"
              "     CMD 에서  set NAVER_CLIENT_ID=...  와  set NAVER_CLIENT_SECRET=...  을 실행한 뒤 다시 실행하세요.")
        return 2

    path = prices.price_path()
    old = prices.load(path)
    now = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"== 식재료 시세 갱신: {len(names)}개 재료 (네이버 쇼핑 검색 API) ==")
    data, changed = update(names, make_naver_fetch(cid, secret), old, now, force=args.force)
    print(f"\n갱신 {changed}개 / 유지 {len(names) - changed}개")
    if args.dry_run:
        print("--dry-run 이라 저장하지 않았어요.")
    elif changed:
        print(f"저장했어요: {prices.save(data, path)}  (이전 파일은 .bak)")
        print("앱을 다시 켜면(또는 새로고침) 새 가격으로 식단을 계산해요.")
    else:
        print("바뀐 가격이 없어서 파일을 그대로 두었어요.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
