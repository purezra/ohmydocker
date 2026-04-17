"""
JavBus 元数据获取模块
从 JavBus 详情页解析完整的影片元数据
JavBus 擅长提供：准确的时长、详细的演员信息、完整的标签
"""
import re
import logging
from typing import Optional, NamedTuple, List
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup

from backend.config import JAVBUS_BASE_URL, JAVBUS_REQUEST_TIMEOUT

logger = logging.getLogger(__name__)


class MetadataResult(NamedTuple):
    """元数据结果"""
    code: str                          # 番号
    title: str                          # 标题
    cover_url: Optional[str]            # 封面 URL
    actors: List[str]                   # 演员列表
    tags: List[str]                     # 标签列表
    series: Optional[str]               # 系列
    director: Optional[str]             # 导演
    studio: Optional[str]               # 制作商
    label: Optional[str]                # 厂牌
    publisher: Optional[str]            # 发行商
    release_date: Optional[str]         # 发行日期
    runtime_minutes: Optional[int]      # 时长（分钟）
    homepage: str                       # 详情页 URL
    source: str = "javbus"              # 数据源标识


def normalize_code_for_javbus(code: str) -> str:
    """
    将任意形式的番号转为 JavBus 风格

    Examples:
        'start475' -> 'START-475'
        'Start-475' -> 'START-475'
    """
    if not code:
        return ""

    raw = code.strip()
    cleaned = re.sub(r'[^0-9a-zA-Z]', '', raw)
    m = re.match(r'([a-zA-Z]+)(\d+)', cleaned)
    if not m:
        return raw.upper()

    prefix, number = m.group(1).upper(), m.group(2)
    return f"{prefix}-{number}"


def build_javbus_detail_url(code: str) -> str:
    """构建 JavBus 详情页 URL"""
    normalized = normalize_code_for_javbus(code)
    return f"{JAVBUS_BASE_URL.rstrip('/')}/{normalized}"


def _parse_runtime(duration_str: str) -> Optional[int]:
    """
    解析时长字符串为分钟数

    支持格式：
    - "120分鐘" -> 120
    - "120" -> 120
    - "2024-01-08 / 120分钟" -> 120
    """
    if not duration_str:
        return None

    duration_str = duration_str.strip()

    # 匹配 "xxx分鐘" 或 "xxx分钟" 或 "xxx min"
    match = re.search(r'(\d+)\s*(?:分鐘|分钟|min)', duration_str, re.IGNORECASE)
    if match:
        try:
            return int(match.group(1))
        except ValueError:
            pass

    # 纯数字
    if duration_str.isdigit():
        return int(duration_str)

    return None


def _parse_release_date(date_str: str) -> Optional[str]:
    """
    解析发行日期

    支持格式：
    - "2024-01-08" -> "2024-01-08"
    - "2024-01-08 / 120分钟" -> "2024-01-08"
    """
    if not date_str:
        return None

    # 匹配 YYYY-MM-DD
    match = re.search(r'(\d{4}-\d{2}-\d{2})', date_str)
    if match:
        return match.group(1)

    return None


async def fetch_javbus_metadata(code: str) -> Optional[MetadataResult]:
    """
    从 JavBus 获取完整元数据

    Args:
        code: 番号，如 "SNOS-049"

    Returns:
        MetadataResult 或 None
    """
    if not code:
        return None

    try:
        detail_url = build_javbus_detail_url(code)
        logger.info(f"[JavBus] Fetching: {detail_url}")

        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8,ja;q=0.7",
            "Accept-Encoding": "gzip, deflate, br",
            "Referer": JAVBUS_BASE_URL,
        }

        async with httpx.AsyncClient(timeout=JAVBUS_REQUEST_TIMEOUT) as client:
            response = await client.get(detail_url, headers=headers)
            if response.status_code >= 400:
                logger.warning(f"[JavBus] HTTP {response.status_code} for {detail_url}")
                return None

            soup = BeautifulSoup(response.text, "lxml")

            # ========== 标题 ==========
            title = ""
            title_elem = soup.find("h3")
            if title_elem:
                title = title_elem.get_text(strip=True)

            # ========== 封面 ==========
            cover_url = None
            selectors = [
                "#bigcover img",
                "#video_jacket img",
                ".bigImage img",
            ]
            for selector in selectors:
                img_tag = soup.select_one(selector)
                if img_tag:
                    cover_url = img_tag.get("data-src") or img_tag.get("src")
                    if cover_url:
                        cover_url = urljoin(detail_url, cover_url)
                        break

            # ========== 信息提取 ==========
            actors = []
            tags = []
            series = None
            director = None
            studio = None
            label = None
            publisher = None
            release_date = None
            runtime_minutes = None

            # JavBus 使用 info 区域展示元数据
            # 查找所有包含信息的 p 标签或 div
            info_elements = soup.find_all("p", class_="info")
            if not info_elements:
                info_elements = soup.find_all("div", class_="info")

            for elem in info_elements:
                text = elem.get_text(strip=True)

                # 发行日期和时长通常在一起: "2024-01-08 / 120分鐘"
                if "/" in text and ("分鐘" in text or "分钟" in text):
                    release_date = _parse_release_date(text)
                    runtime_minutes = _parse_runtime(text)
                    continue

                # 单独的发行日期
                if re.match(r'\d{4}-\d{2}-\d{2}', text):
                    release_date = _parse_release_date(text)
                    continue

                # 单独的时长
                if "分鐘" in text or "分钟" in text or re.match(r'^\d+$', text):
                    runtime_minutes = _parse_runtime(text)
                    continue

            # ========== 演员信息 ==========
            # JavBus 的演员在 .star-box 或类似区域
            star_boxes = soup.find_all("div", class_="star-box")
            for box in star_boxes:
                # 查找演员名称链接
                star_links = box.find_all("a", class_="avatar-box")
                for link in star_links:
                    actor_name = link.get_text(strip=True)
                    if actor_name and actor_name not in actors:
                        actors.append(actor_name)

                # 备用：查找 span class="star-name"
                if not actors:
                    star_names = box.find_all("span", class_="star-name")
                    for span in star_names:
                        actor_name = span.get_text(strip=True)
                        if actor_name and actor_name not in actors:
                            actors.append(actor_name)

            # ========== 标签/分类 ==========
            # JavBus 的标签在 .genre 或 .sample-box 区域
            genre_links = soup.find_all("a", href=re.compile(r'/genre/'))
            for link in genre_links:
                tag = link.get_text(strip=True)
                if tag and tag not in tags:
                    tags.append(tag)

            # ========== 系列信息 ==========
            # 查找系列链接
            series_link = soup.find("a", href=re.compile(r'/series/'))
            if series_link:
                series = series_link.get_text(strip=True)

            # ========== 导演信息 ==========
            # 查找导演链接
            director_link = soup.find("a", href=re.compile(r'/director/'))
            if director_link:
                director = director_link.get_text(strip=True)

            # ========== 制作商/厂商信息 ==========
            # 查找制作商链接
            studio_link = soup.find("a", href=re.compile(r'/studio/'))
            if studio_link:
                studio = studio_link.get_text(strip=True)

            # 查找厂商链接
            label_link = soup.find("a", href=re.compile(r'/label/'))
            if label_link:
                label = label_link.get_text(strip=True)

            # 查找发行商链接
            publisher_link = soup.find("a", href=re.compile(r'/publisher/'))
            if publisher_link:
                publisher = publisher_link.get_text(strip=True)

            # ========== 构建结果 ==========
            result = MetadataResult(
                code=code,
                title=title,
                cover_url=cover_url,
                actors=actors,
                tags=tags,
                series=series,
                director=director,
                label=label,
                studio=studio,
                publisher=publisher,
                release_date=release_date,
                runtime_minutes=runtime_minutes,
                homepage=detail_url,
                source="javbus"
            )

            logger.info(f"[JavBus] Parsed metadata for {code}: {len(actors)} actors, {len(tags)} tags, runtime={runtime_minutes}")
            return result

    except httpx.TimeoutException:
        logger.warning(f"[JavBus] Timeout for {code}")
        return None
    except httpx.HTTPStatusError as e:
        logger.warning(f"[JavBus] HTTP error for {code}: {e.response.status_code}")
        return None
    except Exception as e:
        logger.error(f"[JavBus] Error for {code}: {type(e).__name__}: {e}")
        return None


def metadata_to_dict(result: MetadataResult) -> dict:
    """
    将 MetadataResult 转换为字典格式（便于聚合）

    Args:
        result: MetadataResult 实例

    Returns:
        字典格式的元数据
    """
    return {
        "code": result.code,
        "title": result.title,
        "cover_url": result.cover_url,
        "actors": result.actors,
        "tags": result.tags,
        "series": result.series,
        "director": result.director,
        "label": result.label,
        "studio": result.studio,
        "publisher": result.publisher,
        "release_date": result.release_date,
        "runtime_minutes": result.runtime_minutes,
        "homepage": result.homepage,
        "source": result.source,
    }


__all__ = [
    'fetch_javbus_metadata',
    'metadata_to_dict',
    'MetadataResult',
    'normalize_code_for_javbus',
    'build_javbus_detail_url',
]
