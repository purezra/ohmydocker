"""
JavLibrary 元数据获取模块
从 JavLibrary 网站解析完整的影片元数据
JavLibrary 擅长提供：最全的导演信息、详细的制作商/厂商信息、完整的标签分类
"""
import re
import logging
from typing import Optional, NamedTuple, List
from urllib.parse import urljoin, quote

import httpx
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

# JavLibrary 基础 URL
JAVLIBRARY_BASE = "https://www.javlibrary.com"
JAVLIBRARY_SEARCH = "https://www.javlibrary.com/cn/search.php"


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
    source: str = "javlibrary"          # 数据源标识


def _normalize_code_for_search(code: str) -> str:
    """
    标准化番号用于搜索

    Examples:
        'SNOS-049' -> 'snos049'
        'START-475' -> 'start475'
    """
    if not code:
        return ""

    return code.replace("-", "").replace("_", "").lower().strip()


def _parse_runtime(duration_str: str) -> Optional[int]:
    """
    解析时长字符串为分钟数

    支持格式：
    - "120分钟" -> 120
    - "120" -> 120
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


async def _fetch_video_page_url(client: httpx.AsyncClient, code: str) -> Optional[str]:
    """
    第一步：搜索获取视频详情页 URL

    Args:
        client: httpx 异步客户端
        code: 番号，如 "SNOS-049"

    Returns:
        详情页 URL 或 None
    """
    try:
        search_code = _normalize_code_for_search(code)
        search_url = f"{JAVLIBRARY_SEARCH}?q={quote(search_code)}"
        logger.debug(f"[JavLibrary] Searching: {search_url}")

        resp = await client.get(search_url)
        if resp.status_code != 200:
            logger.warning(f"[JavLibrary] Search returned {resp.status_code} for {code}")
            return None

        soup = BeautifulSoup(resp.text, "html.parser")

        # 查找第一个视频链接 (class="videothumblist" 内的 a 标签)
        video_thumb_list = soup.find("div", class_="videothumblist")
        if video_thumb_list:
            for a in video_thumb_list.find_all("a", href=True):
                href = a.get("href", "")
                if "/?v=" in href:
                    detail_url = urljoin(JAVLIBRARY_BASE, href)
                    logger.info(f"[JavLibrary] Found detail page for {code}: {detail_url}")
                    return detail_url

        # 备用：查找任意包含 ?v= 的链接
        for a in soup.find_all("a", href=True):
            href = a.get("href", "")
            if "/?v=" in href and "javlibrary" in href.lower():
                detail_url = urljoin(JAVLIBRARY_BASE, href)
                logger.info(f"[JavLibrary] Found detail page (fallback) for {code}: {detail_url}")
                return detail_url

        logger.warning(f"[JavLibrary] No detail page found for {code}")
        return None

    except Exception as e:
        logger.warning(f"[JavLibrary] Search error for {code}: {type(e).__name__}: {e}")
        return None


async def _parse_video_page(client: httpx.AsyncClient, detail_url: str, code: str) -> Optional[MetadataResult]:
    """
    第二步：解析视频详情页获取元数据

    Args:
        client: httpx 异步客户端
        detail_url: 详情页 URL
        code: 番号

    Returns:
        MetadataResult 或 None
    """
    try:
        resp = await client.get(detail_url)
        if resp.status_code != 200:
            logger.warning(f"[JavLibrary] Detail page returned {resp.status_code}: {detail_url}")
            return None

        soup = BeautifulSoup(resp.text, "html.parser")

        # ========== 标题 ==========
        title = ""
        title_elem = soup.find("h3", class_="post-title")
        if title_elem:
            # 标题格式通常是 "番号 标题"
            title_text = title_elem.get_text(strip=True)
            # 移除番号前缀
            parts = title_text.split(None, 1)
            if len(parts) > 1:
                title = parts[1]
            else:
                title = title_text

        # ========== 封面 ==========
        cover_url = None
        cover_elem = soup.find("img", id="video_jacket_img")
        if cover_elem:
            cover_url = cover_elem.get("src")

        # ========== 信息表格 ==========
        # JavLibrary 使用表格展示详细信息
        actors = []
        tags = []
        series = None
        director = None
        studio = None
        label = None
        publisher = None
        release_date = None
        runtime_minutes = None

        # 查找信息表格
        info_table = soup.find("table", class_="video_info")
        if info_table:
            rows = info_table.find_all("tr")

            for row in rows:
                # 获取标签和值
                cells = row.find_all(["td", "th"])
                if len(cells) >= 2:
                    label_elem = cells[0]
                    value_elem = cells[1]

                    label_text = label_elem.get_text(strip=True)

                    # ========== 根据标签识别字段 ==========
                    if "演員" in label_text or "出演者" in label_text:
                        # 演员通常是链接列表
                        actor_links = value_elem.find_all("a", class_="star")
                        actors = [a.get_text(strip=True) for a in actor_links if a.get_text(strip=True)]

                        # 备用：查找所有 span.star
                        if not actors:
                            star_spans = value_elem.find_all("span", class_="star")
                            actors = [s.get_text(strip=True) for s in star_spans if s.get_text(strip=True)]

                    elif "導演" in label_text or "导演" in label_text:
                        director_link = value_elem.find("a")
                        if director_link:
                            director = director_link.get_text(strip=True)

                    elif "製作商" in label_text or "制作商" in label_text:
                        studio_link = value_elem.find("a")
                        if studio_link:
                            studio = studio_link.get_text(strip=True)

                    elif "發行商" in label_text or "发行商" in label_text:
                        publisher_link = value_elem.find("a")
                        if publisher_link:
                            publisher = publisher_link.get_text(strip=True)

                    elif "廠牌" in label_text or "厂牌" in label_text or "レーベル" in label_text:
                        label_link = value_elem.find("a")
                        if label_link:
                            label = label_link.get_text(strip=True)

                    elif "系列" in label_text or "シリーズ" in label_text:
                        series_link = value_elem.find("a")
                        if series_link:
                            series = series_link.get_text(strip=True)

                    elif "發行日期" in label_text or "发行日" in label_text or "配信開始日" in label_text:
                        date_text = value_elem.get_text(strip=True)
                        # 格式: "2024-01-08"
                        match = re.search(r'(\d{4}-\d{2}-\d{2})', date_text)
                        if match:
                            release_date = match.group(1)

                    elif "收錄時間" in label_text or "收录时间" in label_text or "長さ" in label_text:
                        duration_text = value_elem.get_text(strip=True)
                        runtime_minutes = _parse_runtime(duration_text)

        # ========== 标签/分类 ==========
        # JavLibrary 的标签在 #genre 区域
        genre_section = soup.find("div", id="genre")
        if genre_section:
            genre_links = genre_section.find_all("a", class_="genre")
            tags = [a.get_text(strip=True) for a in genre_links if a.get_text(strip=True)]

        # 备用：查找所有 class="genre" 的链接
        if not tags:
            genre_links = soup.find_all("a", class_="genre")
            tags = list(set([a.get_text(strip=True) for a in genre_links if a.get_text(strip=True)]))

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
            source="javlibrary"
        )

        logger.info(f"[JavLibrary] Parsed metadata for {code}: {len(actors)} actors, {len(tags)} tags, director={director}, studio={studio}")
        return result

    except Exception as e:
        logger.error(f"[JavLibrary] Parse error for {code}: {type(e).__name__}: {e}")
        return None


async def fetch_javlibrary_metadata(code: str) -> Optional[MetadataResult]:
    """
    从 JavLibrary 获取完整元数据（两步流程：搜索 -> 解析详情页）

    JavLibrary 特点：
    - 导演信息最全
    - 制作商/厂商信息详细
    - 标签分类完善

    注意：JavLibrary 有反爬虫机制，可能需要：
    - 有效的 Cookie
    - 处理重定向
    - 处理 Cloudflare 验证

    Args:
        code: 番号，如 "SNOS-049"

    Returns:
        MetadataResult 或 None
    """
    if not code:
        return None

    code = code.strip().upper()

    try:
        timeout = httpx.Timeout(30.0, connect=15.0)
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8,ja;q=0.7",
            "Accept-Encoding": "gzip, deflate",
            "Connection": "keep-alive",
        }

        async with httpx.AsyncClient(
            timeout=timeout,
            headers=headers,
            follow_redirects=True,
            limits=httpx.Limits(max_keepalive_connections=5, max_connections=10)
        ) as client:
            # 第一步：搜索获取详情页 URL
            detail_url = await _fetch_video_page_url(client, code)
            if not detail_url:
                return None

            # 第二步：解析详情页
            result = await _parse_video_page(client, detail_url, code)
            return result

    except httpx.TimeoutException:
        logger.warning(f"[JavLibrary] Timeout for {code}")
        return None
    except httpx.HTTPStatusError as e:
        logger.warning(f"[JavLibrary] HTTP error for {code}: {e.response.status_code}")
        return None
    except Exception as e:
        logger.error(f"[JavLibrary] Unexpected error for {code}: {type(e).__name__}: {e}")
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
    'fetch_javlibrary_metadata',
    'metadata_to_dict',
    'MetadataResult',
]
