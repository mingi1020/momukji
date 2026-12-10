"""영수증·주문내역 글자로 냉장고 재료를 한꺼번에 넣기

[사진] read_photo(): 영수증 사진을 AI(Claude/GPT)가 읽어 품목·금액을 돌려줘요 (키가 없으면 글자 붙여 넣기를 써요).
[글자] 휴대폰 카메라의 '글자 인식(텍스트 복사)' 으로 영수증 사진의 글자를 복사하거나,
쇼핑몰 주문내역 화면의 글자를 복사해서 붙여 넣으면, 줄마다 앱이 아는 재료 이름을 찾아 수량을 읽어요.

    국내산 양파 1.5kg      3,980   -> 양파 7.5개 (1개 ≈ 200g 추정)
    부침두부 300g x 2      2,500   -> 두부 2모
    대파 1단               2,990   -> 대파 1단
    칫솔 4입               4,900   -> (재료가 아니라서 건너뜀)

재료 이름·양 읽는 규칙은 시세 갱신 스크립트(scripts/update_prices.py)의 상품 이름 규칙을 그대로 써요.
양을 못 읽으면 '포장 1개'로 넣고, 화면에서 고칠 수 있게 '추정' 표시를 해요.
"""

import base64
import datetime as dt
import importlib.util
import io
import re
from pathlib import Path

import menu_data
import repo
import svc_fridge as fridge
import units

ROOT = Path(__file__).resolve().parent
MAX_LINES = 200          # 한 번에 읽는 최대 줄 수 (너무 긴 글을 붙여 넣었을 때)

_rules = None


def _load_rules():
    """scripts/update_prices.py 의 재료별 검색 규칙(SEARCH)과 양 읽기 함수를 한 번만 불러와요."""
    global _rules
    if _rules is None:
        spec = importlib.util.spec_from_file_location("_mogmukji_update_prices", ROOT / "scripts" / "update_prices.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _rules = mod
    return _rules


def _aliases(name: str, spec: dict) -> list:
    """줄에서 찾을 낱말들: 재료 이름 + 검색 규칙의 must 낱말"""
    out = {name.split("(")[0].strip()}
    out.update(spec.get("must") or [])
    return [a for a in out if a]


def match_line(line: str):
    """한 줄 -> (재료 이름, 찾은 낱말) 또는 None. 여러 재료가 맞으면 가장 긴 낱말이 맞은 재료 (김치 > 김)"""
    U = _load_rules()
    best = None
    for name, spec in U.SEARCH.items():
        if name not in menu_data.INGREDIENTS:
            continue
        hits = [a for a in _aliases(name, spec) if a in line]
        if spec.get("must_re"):
            m = re.search(spec["must_re"], line)
            if m:
                hits.append(m.group(0).strip())
        if not hits or not U.relevant({"title": line}, {**spec, "must": hits, "must_re": None}):
            continue
        hit = max(hits, key=len)
        if best is None or len(hit) > len(best[1]):
            best = (name, hit)
    return best


def parse(text: str) -> list:
    """붙여 넣은 글자 -> [{line, name, qty, unit, category, guessed}]  (재료를 못 찾은 줄은 빼요)"""
    U = _load_rules()
    rows = []
    for raw in (text or "").splitlines()[:MAX_LINES]:
        line = U.clean_title(raw).strip()
        if len(line) < 2:
            continue
        found = match_line(line)
        if not found:
            continue
        name = found[0]
        unit, pack_qty, _price, cat = menu_data.INGREDIENTS[name]
        amount = U.amount_in_unit(line, unit, U.SEARCH.get(name, {}))
        guessed = not amount
        qty = units.q(amount if amount else pack_qty)
        rows.append({"line": line, "name": name, "qty": qty, "unit": unit, "category": cat, "guessed": guessed})
    return rows


def add_all(rows: list, bought_on=None, c=None) -> list:
    """parse() 결과(화면에서 고친 값)를 냉장고에 넣는다. 수량이 0 이하인 줄은 건너뛰어요. 반환: item_id 목록"""
    ids = []
    with fridge.use(c) as cc:     # 한 번에 저장 (중간에 실패하면 모두 취소)
        for r in rows:
            if not r.get("name") or units.q(r.get("qty") or 0) <= 0:
                continue
            exp = fridge.suggest_expiry(r["name"], r.get("category", ""), bought_on)
            ids.append(fridge.add(r["name"], r["qty"], r.get("unit"), None, bought_on, exp, "영수증으로 추가", c=cc))
    return ids


# ------------------------------------------------------------------ 영수증 사진 (AI 가 읽고, 앱이 재료 이름·수량을 다시 확인)
PHOTO_PROMPT = "receipt_system.md"
MAX_PHOTO_BYTES = 15 * 1024 * 1024       # 올릴 수 있는 사진 크기 (15MB)
MAX_SIDE = 1600                           # AI 에 보내기 전에 긴 변을 이 크기로 줄여요 (비용·속도)
NAME_MAX = 50                             # purchase.ing_name 길이

PHOTO_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["items", "date", "total", "store", "note"],
    "properties": {
        "items": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["text", "ingredient", "qty", "unit", "price"],
            "properties": {"text": {"type": "string"}, "ingredient": {"type": "string"},
                           "qty": {"type": ["number", "null"]}, "unit": {"type": "string"},
                           "price": {"type": ["integer", "null"]}}}},
        "date": {"type": "string"}, "total": {"type": ["integer", "null"]},
        "store": {"type": "string"}, "note": {"type": "string"}},
}


def prepare_photo(data: bytes) -> tuple:
    """사진 -> (base64 JPEG, 'image/jpeg'). 긴 변을 줄이고 다시 저장해서 위치(GPS) 같은 사진 정보(EXIF)를 지워요"""
    if not data:
        raise ValueError("사진이 비어 있어요. 다시 올려 주세요.")
    if len(data) > MAX_PHOTO_BYTES:
        raise ValueError("사진이 너무 커요 (15MB 까지). 더 작은 사진으로 올려 주세요.")
    try:
        from PIL import Image, ImageOps
        img = Image.open(io.BytesIO(data))
        img = ImageOps.exif_transpose(img)        # 휴대폰 사진의 회전 방향을 맞춰요
        img = img.convert("RGB")
    except Exception as e:                        # 그림 파일이 아니거나 깨진 파일
        raise ValueError("사진을 열 수 없어요. JPG·PNG 사진인지 확인해 주세요.") from e
    img.thumbnail((MAX_SIDE, MAX_SIDE))
    out = io.BytesIO()
    img.save(out, format="JPEG", quality=85)      # exif 를 넘기지 않으므로 사진 정보는 저장되지 않아요
    return base64.b64encode(out.getvalue()).decode("ascii"), "image/jpeg"


def _photo_row(item: dict) -> dict:
    """AI 가 읽은 한 줄 -> 화면 확인용 줄. 재료 이름은 가격표에 있는 이름만 믿고, 아니면 글자 규칙으로 다시 찾아요"""
    text = " ".join(str(item.get("text") or "").split())[:100]
    price = item.get("price")
    price = int(price) if isinstance(price, (int, float)) and price >= 0 else None
    name = (item.get("ingredient") or "").strip()
    if name not in menu_data.INGREDIENTS:
        found = match_line(_load_rules().clean_title(text)) if text else None
        name = found[0] if found else ""
    if not name:
        return {"line": text, "name": "", "qty": 0.0, "unit": "", "category": "", "guessed": False, "price": price}
    unit, pack_qty, _p, cat = menu_data.INGREDIENTS[name]
    qty = item.get("qty")
    guessed = False
    if not (isinstance(qty, (int, float)) and qty > 0 and (item.get("unit") or "") == unit):
        U = _load_rules()
        amount = U.amount_in_unit(text, unit, U.SEARCH.get(name, {})) if text else None
        guessed = not amount
        qty = amount if amount else pack_qty
    return {"line": text, "name": name, "qty": units.q(qty), "unit": unit, "category": cat, "guessed": guessed, "price": price}


def read_photo(data: bytes) -> dict:
    """영수증 사진 -> {rows:[{line, name, qty, unit, category, guessed, price}], date, total, store, note, usage}
    name 이 "" 인 줄은 식재료가 아닌 품목이에요 (가계부에만 적을 수 있어요). 저장은 하지 않아요."""
    import ai_client
    import ai_plan
    ok, why = ai_client.available()
    if not ok:
        raise ValueError(why + " 키가 없으면 아래 '영수증·주문내역 붙여 넣기'를 써 주세요.")
    b64, media = prepare_photo(data)
    try:
        system = ai_plan._read_prompt(PHOTO_PROMPT)
    except ai_plan.AIPlanError as e:
        raise ValueError(str(e)) from e
    messages = [{"role": "user", "content": [ai_client.image_part(b64, media),
                                             ai_client.text_part("이 영수증(또는 주문내역)에서 산 물건을 읽어 주세요.")]}]
    try:
        out, usage, _ = ai_client.call_json(system, messages, PHOTO_SCHEMA, max_tokens=4000)
    except ai_client.AIError as e:
        raise ValueError(str(e)) from e
    rows = [_photo_row(it) for it in (out.get("items") or [])[:MAX_LINES] if (it.get("text") or "").strip()]
    day = (out.get("date") or "").strip()
    try:
        day = dt.date.fromisoformat(day).isoformat()
    except ValueError:
        day = ""
    total = out.get("total") if isinstance(out.get("total"), int) and out.get("total") >= 0 else None
    return {"rows": rows, "date": day, "total": total, "store": (out.get("store") or "").strip()[:40],
            "note": (out.get("note") or "").strip()[:200], "usage": usage}


def save_photo(rows: list, bought_on=None, other_rows: list = (), c=None) -> dict:
    """확인한 영수증 줄 저장 (한 번에, 중간에 실패하면 모두 취소).
    rows: 식재료 줄 -> 냉장고에 넣고, 금액이 있으면 가계부(구매 기록)에도 적어요
    other_rows: 식재료가 아닌 줄 (사용자가 '가계부에도 적기'를 켰을 때만) -> 가계부에만
    반환 {fridge: 넣은 수, spent: 적은 금액 합계}"""
    day = (bought_on.isoformat() if hasattr(bought_on, "isoformat") else bought_on) or dt.date.today().isoformat()
    added, spent = 0, 0
    with fridge.use(c) as cc:
        for r in rows:
            if not r.get("name") or units.q(r.get("qty") or 0) <= 0:
                continue
            exp = fridge.suggest_expiry(r["name"], r.get("category", ""), day)
            item_id = fridge.add(r["name"], r["qty"], r.get("unit"), None, day, exp, "영수증 사진으로 추가", c=cc)
            added += 1
            if r.get("price"):
                repo.add_purchase(cc, r["name"], float(r["qty"]), r.get("unit") or "개", int(r["price"]), day,
                                  None, item_id, "영수증")
                spent += int(r["price"])
        for r in other_rows:
            if r.get("price"):
                name = (r.get("line") or "기타").strip()[:NAME_MAX] or "기타"
                repo.add_purchase(cc, name, 1.0, "개", int(r["price"]), day, None, None, "영수증")
                spent += int(r["price"])
    return {"fridge": added, "spent": spent}
