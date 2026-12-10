"""상품 비교 (쿠팡 / 마켓컬리 / 네이버쇼핑)

[중요] 상품 정보를 어디서 가져오나요?
- 쿠팡 : 공식 '쿠팡 파트너스 Open API' (키 필요, 아래 CoupangProvider)
- 네이버쇼핑 : 공식 '네이버 검색 API(쇼핑)' (키 필요, 아래 NaverProvider)
- 마켓컬리 : 공개 공식 API를 찾지 못했어요. 웹페이지를 몰래 긁어오는 방식(크롤링)은 약관 문제와
             화면이 바뀌면 깨지는 문제가 있어서 넣지 않았고, '검색 결과 바로가기 링크'만 제공합니다.
- 키가 없으면 SampleProvider 의 '예시 데이터'로 화면과 비교 계산이 어떻게 동작하는지 보여줍니다.
  예시 가격은 실제 가격이 아니에요. (화면에도 '예시'라고 표시돼요)

키 설정 방법은 README.md 를 보세요.
"""

import hashlib
import hmac
import html
import json
import math
import re
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional

MALL_COUPANG = "쿠팡"
MALL_KURLY = "마켓컬리"
MALL_NAVER = "네이버쇼핑"

COUNT_UNITS = {"개", "마리", "모", "단", "봉", "캔"}


@dataclass
class Product:
    name: str
    mall: str
    price: int
    pack_qty: Optional[float]   # 한 팩에 들어있는 양 (모르면 None)
    unit: str                   # g, 개, 마리 ... (모르면 "")
    url: str
    image: str = ""
    is_sample: bool = False
    note: str = ""              # 예: 로켓배송


@dataclass
class Offer:
    product: Product
    packs: int                  # 필요한 양을 채우려면 몇 팩?
    total: int                  # 팩 수 x 가격
    unit_price: Optional[float]
    unit_label: str
    qty_known: bool
    best: bool = False


# ------------------------------------------------------------------ 바로가기 링크
def search_links(query: str) -> list:
    q = urllib.parse.quote(query)
    return [
        (MALL_COUPANG, f"https://www.coupang.com/np/search?q={q}"),
        (MALL_KURLY, f"https://www.kurly.com/search?sword={q}"),
        (MALL_NAVER, f"https://search.shopping.naver.com/search/all?query={q}"),
    ]


def buy_query(name: str) -> str:
    """재료 이름 -> 쇼핑몰 검색어. 괄호 설명은 빼요 (예: '밥(쌀으로 계산)' -> '쌀')"""
    if "쌀으로" in name:
        return "쌀"
    return re.sub(r"\(.*?\)", "", name).strip() or name


def buy_links(name: str) -> list:
    """장보기 목록의 재료별 구매 링크 [(몰 이름, 주소)]. 지금은 각 몰의 검색 결과로 열려요.
    (쿠팡 파트너스 링크를 붙일 때는 이 함수 한 곳만 바꾸면 장보기 화면 전체에 적용돼요)"""
    return search_links(buy_query(name))


def _link_for(mall: str, query: str) -> str:
    for m, url in search_links(query):
        if m == mall:
            return url
    return ""


# ------------------------------------------------------------------ 예시 데이터
def _mult(seed: str, lo: float, hi: float) -> float:
    v = int(hashlib.md5(seed.encode("utf-8")).hexdigest()[:6], 16) / 0xFFFFFF
    return lo + (hi - lo) * v


def _round10(x: float) -> int:
    return int(round(x / 10.0) * 10)


def _pack_text(qty: float, unit: str) -> str:
    if unit == "g" and qty >= 1000:
        return f"{qty / 1000:g}kg"
    return f"{qty:g}{unit}"


class SampleProvider:
    """실제 가격이 아닌 '예시' 상품. 기본 포장 가격에서 몰마다 조금씩 다르게 만들어요."""

    label = "예시 데이터"

    def search(self, ingredient: str, unit: str, base_qty: float, base_price: int) -> list:
        out = []
        for mall, lo, hi in ((MALL_COUPANG, 0.92, 1.06), (MALL_KURLY, 1.00, 1.18)):
            m = _mult(f"{ingredient}|{mall}", lo, hi)
            url = _link_for(mall, ingredient)
            out.append(Product(f"{ingredient} {_pack_text(base_qty, unit)}", mall,
                               _round10(base_price * m), base_qty, unit, url, is_sample=True))
            big = base_qty * 2
            out.append(Product(f"{ingredient} 대용량 {_pack_text(big, unit)}", mall,
                               _round10(base_price * 2 * 0.9 * m), big, unit, url, is_sample=True))
            if mall == MALL_KURLY:
                out.append(Product(f"친환경 {ingredient} {_pack_text(base_qty, unit)}", mall,
                                   _round10(base_price * m * 1.3), base_qty, unit, url, is_sample=True))
        return out


# ------------------------------------------------------------------ 제목에서 포장 수량 읽기
_RE_WEIGHT = re.compile(r"(\d+(?:\.\d+)?)\s*(kg|g|KG|Kg)\b")
_RE_COUNT = re.compile(r"(\d+)\s*(개입|입|개|ea|EA|봉|팩|마리|모|단|캔)")


def parse_pack(title: str, unit: str):
    """상품명에서 (포장 수량, 단위)를 읽는다. 못 읽으면 (None, '')"""
    if unit == "g":
        m = _RE_WEIGHT.search(title)
        if m:
            qty = float(m.group(1))
            return (qty * 1000 if m.group(2).lower() == "kg" else qty), "g"
    elif unit in COUNT_UNITS:
        m = _RE_COUNT.search(title)
        if m:
            return float(m.group(1)), unit
    return None, ""


# ------------------------------------------------------------------ 네이버 쇼핑 (공식 검색 API)
class NaverProvider:
    label = "네이버 쇼핑 API"
    URL = "https://openapi.naver.com/v1/search/shop.json"

    def __init__(self, client_id: str, client_secret: str):
        self.client_id, self.client_secret = client_id, client_secret

    def search(self, ingredient: str, unit: str, limit: int = 6) -> list:
        q = urllib.parse.urlencode({"query": ingredient, "display": limit, "sort": "sim"})
        req = urllib.request.Request(
            f"{self.URL}?{q}",
            headers={"X-Naver-Client-Id": self.client_id, "X-Naver-Client-Secret": self.client_secret},
        )
        with urllib.request.urlopen(req, timeout=6) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return self.parse(data, unit)

    @staticmethod
    def parse(data: dict, unit: str) -> list:
        out = []
        for it in data.get("items", []):
            title = html.unescape(re.sub(r"<[^>]+>", "", it.get("title", "")))
            try:
                price = int(it.get("lprice", 0))
            except ValueError:
                continue
            if price <= 0:
                continue
            qty, u = parse_pack(title, unit)
            out.append(Product(title, it.get("mallName") or MALL_NAVER, price, qty, u,
                               it.get("link", ""), it.get("image", "")))
        return out


# ------------------------------------------------------------------ 쿠팡 파트너스 (공식 Open API)
def coupang_authorization(method: str, path_with_query: str, access_key: str, secret_key: str, now=None) -> str:
    """쿠팡 파트너스 API 서명 헤더. (서명 시각 + 메서드 + 경로 + 쿼리)를 HMAC-SHA256으로 서명"""
    path, _, query = path_with_query.partition("?")
    signed = (now or datetime.now(timezone.utc)).strftime("%y%m%dT%H%M%SZ")
    message = signed + method + path + query
    signature = hmac.new(secret_key.encode("utf-8"), message.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"CEA algorithm=HmacSHA256, access-key={access_key}, signed-date={signed}, signature={signature}"


class CoupangProvider:
    label = "쿠팡 파트너스 API"
    HOST = "https://api-gateway.coupang.com"
    BASE = "/v2/providers/affiliate_open_api/apis/openapi/v1"

    def __init__(self, access_key: str, secret_key: str):
        self.access_key, self.secret_key = access_key, secret_key

    def search(self, ingredient: str, unit: str, limit: int = 6) -> list:
        path = f"{self.BASE}/products/search?" + urllib.parse.urlencode({"keyword": ingredient, "limit": limit})
        req = urllib.request.Request(
            self.HOST + path,
            headers={"Authorization": coupang_authorization("GET", path, self.access_key, self.secret_key),
                     "Content-Type": "application/json;charset=UTF-8"},
        )
        with urllib.request.urlopen(req, timeout=6) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return self.parse(data, unit)

    @staticmethod
    def parse(data: dict, unit: str) -> list:
        out = []
        items = (data.get("data") or {}).get("productData") or []
        for it in items:
            title = it.get("productName", "")
            price = int(it.get("productPrice") or 0)
            if not title or price <= 0:
                continue
            qty, u = parse_pack(title, unit)
            out.append(Product(title, MALL_COUPANG, price, qty, u, it.get("productUrl", ""),
                               it.get("productImage", ""), note="로켓배송" if it.get("isRocket") else ""))
        return out


# ------------------------------------------------------------------ 제공자 선택 / 검색
def build_providers(config: dict) -> list:
    """config 에 키가 있으면 실제 API 제공자를, 하나도 없으면 [] 를 돌려준다."""
    providers = []
    if config.get("COUPANG_ACCESS_KEY") and config.get("COUPANG_SECRET_KEY"):
        providers.append(CoupangProvider(config["COUPANG_ACCESS_KEY"], config["COUPANG_SECRET_KEY"]))
    if config.get("NAVER_CLIENT_ID") and config.get("NAVER_CLIENT_SECRET"):
        providers.append(NaverProvider(config["NAVER_CLIENT_ID"], config["NAVER_CLIENT_SECRET"]))
    return providers


def find_products(ingredient: str, unit: str, base_qty: float, base_price: int, providers: list):
    """(상품 목록, 오류 메시지 목록). 실제 API가 없거나 전부 실패하면 예시 데이터를 쓴다."""
    products, errors = [], []
    for p in providers:
        try:
            products.extend(p.search(ingredient, unit))
        except Exception as e:  # 네트워크/키 오류는 화면에 안내만 하고 계속 진행
            errors.append(f"{p.label}: {type(e).__name__}")
    if not products:
        products = SampleProvider().search(ingredient, unit, base_qty, base_price)
    return products, errors


# ------------------------------------------------------------------ 비교 계산
def make_offers(products: list, need: float, unit: str) -> list:
    """필요한 양(need, unit)을 채우는 데 몇 팩이 필요하고 총 얼마인지 계산해서 싼 순서로 정렬."""
    offers = []
    for p in products:
        if p.pack_qty and p.unit == unit and need > 0:
            packs = max(1, math.ceil(round(need / p.pack_qty, 6)))
            if unit == "g":
                up, label = p.price / p.pack_qty * 100, "100g당"
            else:
                up, label = p.price / p.pack_qty, f"1{unit}당"
            offers.append(Offer(p, packs, packs * p.price, up, label, True))
        else:
            offers.append(Offer(p, 1, p.price, None, "", False))
    offers.sort(key=lambda o: (not o.qty_known, o.total))
    known = [o for o in offers if o.qty_known]
    if known:
        cheapest = min(o.total for o in known)
        for o in known:
            o.best = o.total == cheapest
    return offers


def basket_summary(offers_by_ingredient: dict) -> dict:
    """몰별로 '재료마다 가장 싼 상품'을 담았을 때의 합계. {몰: {total, covered, missing}}"""
    malls = {}
    for offers in offers_by_ingredient.values():
        for o in offers:
            malls.setdefault(o.product.mall, None)
    summary = {m: {"total": 0, "covered": 0, "missing": []} for m in malls}
    for ing, offers in offers_by_ingredient.items():
        for mall in summary:
            costs = [o.total for o in offers if o.product.mall == mall and o.qty_known]
            if costs:
                summary[mall]["total"] += min(costs)
                summary[mall]["covered"] += 1
            else:
                summary[mall]["missing"].append(ing)
    return summary
