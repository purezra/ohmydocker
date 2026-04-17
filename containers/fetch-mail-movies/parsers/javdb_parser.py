"""
JavDB HTML 解析器（纯函数，无网络依赖）
"""
import re
from typing import Optional
from bs4 import BeautifulSoup

# 视频质量分数
QUALITY_SCORES = {
    "4k": 100,
    "1080": 50,
    "720": 20,
}


def parse_actor_page(html: str, base_domain: str) -> list[dict]:
    """
    解析演员页面 HTML，提取有磁链的影片卡片

    Returns:
        list of card dicts: {code, title, release_date, detail_path, cover_url, has_magnet}
    """
    soup = BeautifulSoup(html, "lxml")
    cards = soup.select("a.box")
    movies = []

    for card in cards:
        try:
            movie = parse_card(card, base_domain)
            if movie and movie.get("has_magnet"):
                movies.append(movie)
        except Exception:
            continue

    return movies


def parse_card(card, base_domain: str) -> Optional[dict]:
    """解析单个影片卡片 <a.box> 元素"""
    # 番号
    code_el = card.select_one(".video-title strong")
    code = code_el.get_text(strip=True) if code_el else ""
    if not code:
        return None

    # 标题
    title = card.get("title", "")
    if not title:
        title_el = card.select_one(".video-title")
        if title_el:
            title = title_el.get_text(strip=True).replace(code, "").strip()

    # 日期
    date_el = card.select_one(".meta")
    release_date = None
    if date_el:
        date_text = date_el.get_text(strip=True)
        date_match = re.search(r"(\d{4}-\d{2}-\d{2})", date_text)
        if date_match:
            release_date = date_match.group(1)

    # 磁链标记
    has_magnet = False
    tags = card.select(".tag")
    for tag in tags:
        tag_text = tag.get_text(strip=True)
        if "磁" in tag_text or "含磁" in tag_text:
            has_magnet = True
            break

    if not has_magnet:
        card_text = card.get_text()
        if "含磁鏈" in card_text or "含磁链" in card_text:
            has_magnet = True

    # 封面
    cover_el = card.select_one("img")
    cover_url = None
    if cover_el:
        cover_url = cover_el.get("src") or cover_el.get("data-src")
        if cover_url and not cover_url.startswith("http"):
            cover_url = "https:" + cover_url

    # 详情链接
    detail_path = card.get("href", "")

    return {
        "code": code,
        "title": title,
        "release_date": release_date,
        "detail_path": detail_path,
        "cover_url": cover_url,
        "has_magnet": has_magnet,
    }


def parse_detail_page(html: str) -> Optional[str]:
    """
    从详情页 HTML 解析最佳磁链（优先高清、大文件）

    Returns:
        magnet URL string or None
    """
    soup = BeautifulSoup(html, "lxml")
    magnet_section = soup.select_one("#magnets-content")
    if not magnet_section:
        return None

    items = magnet_section.select(".item")
    best_magnet = None
    best_score = -1

    for item in items:
        link = item.select_one("a[href^='magnet:']")
        if not link:
            continue

        href = link.get("href", "")

        score = score_magnet(item.get_text())

        if score > best_score:
            best_score = score
            best_magnet = href

    if not best_magnet and items:
        first_link = items[0].select_one("a[href^='magnet:']")
        if first_link:
            best_magnet = first_link.get("href")

    return best_magnet


def score_magnet(item_text: str) -> int:
    """
    计算磁力链接质量分数

    4k=100, 1080=50, 720=20 + 文件大小加分
    """
    score = 0
    text_lower = item_text.lower()

    for quality, pts in QUALITY_SCORES.items():
        if quality in text_lower:
            score += pts
            break

    size_match = re.search(r"([\d.]+)\s*(gb|mb)", text_lower, re.IGNORECASE)
    if size_match:
        size_num = float(size_match.group(1))
        unit = size_match.group(2).lower()
        if unit == "gb":
            score += int(size_num * 10)
        else:
            score += int(size_num / 100)

    return score
