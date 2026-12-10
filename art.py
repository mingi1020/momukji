"""메뉴 썸네일 그림(접시) 만들기

사진 대신, 메뉴 이름으로 항상 같은 모양이 나오는 플랫한 접시 그림(SVG)을 만듭니다.
이모지를 쓰지 않고도 메뉴마다 다른 색·모양의 썸네일을 보여줄 수 있어요.
나중에 진짜 음식 사진을 쓰고 싶으면 plate_img() 만 바꾸면 됩니다.
"""

import base64
import hashlib
import math
from functools import lru_cache
from pathlib import Path

PALETTE = ["#4E8F5F", "#8DBF6A", "#F2C230", "#E8604C", "#F59E5B", "#B7D98A", "#E9B8A0", "#7FB7A4"]
BACKS = ["#E3F0E2", "#FFF3C4", "#FDE7D9", "#E7F1D3", "#E4EFEA", "#F6EDD2"]


def _bytes(name: str) -> bytes:
    return hashlib.md5(name.encode("utf-8")).digest()


def plate_svg(name: str, size: int = 96) -> str:
    b = _bytes(name)
    back = BACKS[b[0] % len(BACKS)]
    colors = [PALETTE[(b[1] + i * 3) % len(PALETTE)] for i in range(4)]
    # 서로 다른 색이 되도록 중복 제거
    seen, uniq = set(), []
    for c in colors + PALETTE:
        if c not in seen:
            seen.add(c)
            uniq.append(c)
    colors = uniq[:4]

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 100 100">',
        f'<circle cx="50" cy="50" r="50" fill="{back}"/>',
        '<circle cx="50" cy="50" r="41" fill="#FFFFFF"/>',
        '<circle cx="50" cy="50" r="33" fill="#FFF8EE"/>',
    ]
    # 접시 위 음식: 3~4조각 부채꼴
    n = 3 + (b[2] % 2)
    start = (b[3] % 90) * math.pi / 180
    r = 27
    for i in range(n):
        a1 = start + i * 2 * math.pi / n
        a2 = start + (i + 1) * 2 * math.pi / n - 0.06
        x1, y1 = 50 + r * math.cos(a1), 50 + r * math.sin(a1)
        x2, y2 = 50 + r * math.cos(a2), 50 + r * math.sin(a2)
        parts.append(
            f'<path d="M50 50 L{x1:.1f} {y1:.1f} A{r} {r} 0 0 1 {x2:.1f} {y2:.1f} Z" fill="{colors[i % len(colors)]}"/>'
        )
    # 가운데 동그라미 + 작은 점(고명)
    parts.append(f'<circle cx="50" cy="50" r="7" fill="#FFFFFF"/><circle cx="50" cy="50" r="3.5" fill="{colors[0]}"/>')
    for i in range(4):
        ang = (b[4 + i] / 255) * 2 * math.pi
        rad = 12 + (b[8 + i] % 14)
        parts.append(
            f'<circle cx="{50 + rad * math.cos(ang):.1f}" cy="{50 + rad * math.sin(ang):.1f}" r="2.2" '
            f'fill="{colors[(i + 1) % len(colors)]}" stroke="#FFFFFF" stroke-width="1"/>'
        )
    parts.append("</svg>")
    return "".join(parts)


def plate_img(name: str, size: int = 56, cls: str = "mm-thumb") -> str:
    """<img> 태그 문자열 (st.markdown 안에 바로 넣을 수 있음)"""
    svg = plate_svg(name, size=size)
    uri = "data:image/svg+xml;base64," + base64.b64encode(svg.encode("utf-8")).decode("ascii")
    return f'<img class="{cls}" src="{uri}" width="{size}" height="{size}" alt="">'


def photo_html(name: str, cls: str = "mm-photo") -> str:
    """사진 자리에 들어가는 둥근 사각형 그림. 접시가 가운데에서 살짝 잘려 '사진처럼' 보여요.
    크기는 CSS(.mm-photo)나 감싸는 상자가 정해요. 진짜 음식 사진을 쓰려면 <img> 한 줄만 바꾸면 됩니다."""
    b = _bytes(name)
    back = BACKS[b[0] % len(BACKS)]
    svg = plate_svg(name, size=200)
    uri = "data:image/svg+xml;base64," + base64.b64encode(svg.encode("utf-8")).decode("ascii")
    return f'<div class="{cls}" style="background:{back}"><img src="{uri}" alt=""></div>'


MASCOT_PATH = Path(__file__).resolve().parent / "assets" / "mascot.png"
MASCOT_SMALL_PATH = Path(__file__).resolve().parent / "assets" / "mascot_small.png"   # '안녕!' 글자 없는 작은 그림 (홈 로고 옆)


@lru_cache(maxsize=4)
def _png_uri(path: Path) -> str:
    """그림 파일을 한 번만 읽어 data URI 로 (화면마다 파일을 다시 읽지 않게)"""
    try:
        return "data:image/png;base64," + base64.b64encode(path.read_bytes()).decode("ascii")
    except OSError:
        return ""


def _mascot_uri() -> str:
    return _png_uri(MASCOT_PATH)


def mascot_small_img(size: int = 40, cls: str = "mm-logomascot") -> str:
    """홈 로고 옆 작은 캐릭터 (글자 없이 캐릭터만). size 는 높이(px)"""
    uri = _png_uri(MASCOT_SMALL_PATH)
    if not uri:
        return ""
    return f'<img class="{cls}" src="{uri}" alt="" height="{int(size)}" style="height:{int(size)}px;width:auto">'


def mascot_img(size: int = 120, cls: str = "mascot") -> str:
    """모먹지 캐릭터 (새싹 머리 + '안녕!' 인사). size 는 그림 너비(px). 그림 파일이 없으면 빈 칸"""
    uri = _mascot_uri()
    if not uri:
        return ""
    return f'<img class="{cls}" src="{uri}" alt="모먹지 캐릭터" width="{int(size)}" style="width:{int(size)}px;height:auto">'


# ---------------------------------------------------------------- 냉장고 큰 유형 그림 (캐릭터와 같은 화풍: 짙은 초록 두꺼운 선, 둥근 모양)
_INK = "#3B4D3D"
_G = 'stroke="%s" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round"' % _INK   # (fill 은 모양마다 따로)
GROUP_SVG = {
    "meat": (f'<path d="M12 32c0-11 10-18 22-18s19 7 19 17-8 19-21 19S12 43 12 32z" fill="#F2A39B" {_G}/>'
             f'<path d="M21 31c3-7 12-9 18-5" fill="none" stroke="#FFF6EE" stroke-width="3.2" stroke-linecap="round"/><circle cx="40" cy="33" r="5" fill="#FFF6EE" {_G}/>'),
    "sea": (f'<path d="M8 32c8-11 23-14 35-6l11-8v28l-11-8C31 46 16 43 8 32z" fill="#9CCAE8" {_G}/>'
            f'<circle cx="19" cy="30" r="2.4" fill="{_INK}"/><path d="M27 25c3 4 3 10 0 14" fill="none" {_G}/>'),
    "veg": (f'<path d="M20 24l25-3-19 33c-2 2-5 1-6-2z" fill="#F5A54A" {_G}/>'
            f'<path d="M45 21c3-6 9-8 12-7-1 5-5 9-12 7zM44 20c-1-7 1-12 5-14 2 5 0 10-5 14z" fill="#8DBF6A" {_G}/>'
            f'<path d="M27 33l6 2M24 41l5 2" fill="none" {_G}/>'),
    "egg": (f'<path d="M30 9c9 0 16 13 16 24s-7 19-16 19-16-8-16-19S21 9 30 9z" fill="#FFF3D3" {_G}/>'
            f'<rect x="38" y="36" width="18" height="16" rx="3" fill="#FFFDF6" {_G}/>'
            f'<path d="M24 22c1-3 3-5 5-6" fill="none" {_G}/>'),
    "grain": (f'<path d="M14 31c2-9 9-14 18-14s16 5 18 14" fill="#FFFDF5" {_G}/>'
              f'<path d="M9 31h46c0 12-10 20-23 20S9 43 9 31z" fill="#F0D19B" {_G}/>'
              f'<path d="M24 24h1M32 22h1M39 25h1" fill="none" {_G}/>'),
    "etc": (f'<rect x="17" y="16" width="30" height="36" rx="6" fill="#CFC6E8" {_G}/>'
            f'<path d="M17 27h30M17 41h30" fill="none" {_G}/><path d="M24 12h16" fill="none" {_G}/>'),
}
# 타일 배경색 (밝은/어두운 화면 모두 어울리게 반투명)
GROUP_TINT = {"meat": "rgba(242,163,155,.28)", "sea": "rgba(156,202,232,.30)", "veg": "rgba(141,191,106,.28)",
              "egg": "rgba(242,194,48,.22)", "grain": "rgba(240,209,155,.34)", "etc": "rgba(180,168,220,.28)"}


def group_svg(key: str, size: int = 48) -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="{size}" height="{size}" aria-hidden="true">'
            f'{GROUP_SVG.get(key, GROUP_SVG["etc"])}</svg>')


def group_uri(key: str) -> str:
    return "data:image/svg+xml;base64," + base64.b64encode(group_svg(key, 64).encode("utf-8")).decode("ascii")
