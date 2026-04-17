"""
JavDB 元数据获取模块
从 JavDB 网站解析完整的影片元数据
包括：tags、series、director、label、studio、actors、runtime 等字段
"""
import logging
from typing import Optional, NamedTuple, Dict, Any, List
from urllib.parse import quote, urljoin

import httpx
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

# JavDB 基础 URL
JAVDB_BASE = "https://javdb.com"
JAVDB_SEARCH = "https://javdb.com/search"


class MetadataResult(NamedTuple):
    """元数据结果"""
    code: str                          # 番号
    title: str                          # 标题
    cover_url: Optional[str]            # 封面 URL
    actors: List[str]                   # 演员列表
    tags: List[str]                     # 标签列表
    series: Optional[str]               # 系列
    director: Optional[str]             # 导演
    label: Optional[str]                # 厂牌
    studio: Optional[str]               # 制作商
    publisher: Optional[str]            # 发行商
    release_date: Optional[str]         # 发行日期
    runtime_minutes: Optional[int]      # 时长（分钟）
    score: Optional[float]              # 评分
    homepage: str                       # 详情页 URL
    source: str = "javdb"               # 数据源标识


def _parse_runtime(duration_str: str) -> Optional[int]:
    """
    解析时长字符串为分钟数

    支持格式：
    - "120分钟" -> 120
    - "120" -> 120
    - "02:00:00" -> 120
    """
    if not duration_str:
        return None

    duration_str = duration_str.strip()

    # 格式: "120分钟" 或 "120 min"
    if "分钟" in duration_str:
        try:
            return int(duration_str.replace("分钟", "").strip())
        except ValueError:
            pass
    if "min" in duration_str.lower():
        try:
            return int(duration_str.lower().replace("min", "").strip())
        except ValueError:
            pass

    # 格式: "120"
    if duration_str.isdigit():
        return int(duration_str)

    # 格式: "HH:MM:SS" 或 "MM:SS"
    if ":" in duration_str:
        parts = duration_str.split(":")
        try:
            if len(parts) == 3:  # HH:MM:SS
                hours, minutes, _ = parts
                return int(hours) * 60 + int(minutes)
            elif len(parts) == 2:  # MM:SS
                return int(parts[0])
        except ValueError:
            pass

    return None


def _parse_score(score_str: str) -> Optional[float]:
    """
    解析评分字符串为浮点数

    支持格式：
    - "4.5" -> 4.5
    - "4.5★" -> 4.5
    - "⭐ 4.5" -> 4.5
    """
    if not score_str:
        return None

    score_str = score_str.strip()
    score_str = score_str.replace("★", "").replace("⭐", "").strip()

    try:
        return float(score_str)
    except ValueError:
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
        search_url = f"{JAVDB_SEARCH}?q={quote(code)}&f=all"
        logger.debug(f"[JavDB] Searching: {search_url}")

        resp = await client.get(search_url)
        if resp.status_code != 200:
            logger.warning(f"[JavDB] Search returned {resp.status_code} for {code}")
            return None

        soup = BeautifulSoup(resp.text, "html.parser")

        # 查找第一个 /v/ 链接（视频详情页）
        for a in soup.find_all("a", href=True):
            href = a["href"]
            if "/v/" in href:
                # 提取 video_id
                video_id = href.split("/v/")[-1].split("?")[0].split("#")[0]
                if video_id and len(video_id) >= 2:
                    detail_url = urljoin(JAVDB_BASE, href)
                    logger.info(f"[JavDB] Found detail page for {code}: {detail_url}")
                    return detail_url

        logger.warning(f"[JavDB] No detail page found for {code}")
        return None

    except Exception as e:
        logger.warning(f"[JavDB] Search error for {code}: {type(e).__name__}: {e}")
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
            logger.warning(f"[JavDB] Detail page returned {resp.status_code}: {detail_url}")
            return None

        soup = BeautifulSoup(resp.text, "html.parser")

        # ========== 标题 ==========
        title = ""
        title_elem = soup.find("h2", class_="title")
        if title_elem:
            title = title_elem.get_text(strip=True)

        # ========== 封面 ==========
        cover_url = None
        cover_elem = soup.find("img", class_="video-cover")
        if cover_elem:
            cover_url = cover_elem.get("src") or cover_elem.get("data-src")

        # ========== 信息面板 ==========
        # JavDB 使用 info-panel 列展示各项信息
        actors = []
        tags = []
        series = None
        director = None
        label = None
        studio = None
        publisher = None
        release_date = None
        runtime_minutes = None
        score = None

        # 查找所有 info-item
        info_panel = soup.find("div", class_="info-panel")
        if info_panel:
            info_items = info_panel.find_all("div", class_="info-item")

            for item in info_items:
                label_text = item.get_text(strip=True)
                links = item.find_all("a")

                # 根据标识文本判断字段类型
                if "演員" in label_text or "出演" in label_text:
                    actors = [a.get_text(strip=True) for a in links if a.get_text(strip=True)]

                elif "標籤" in label_text or "标签" in label_text:
                    tags = [a.get_text(strip=True) for a in links if a.get_text(strip=True)]

                elif "系列" in label_text and links:
                    series = links[0].get_text(strip=True)

                elif "導演" in label_text or "导演" in label_text and links:
                    director = links[0].get_text(strip=True)

                elif "片商" in label_text and links:
                    studio = links[0].get_text(strip=True)

                elif "發行" in label_text or "发行" in label_text and links:
                    publisher = links[0].get_text(strip=True)

                elif "廠牌" in label_text or "厂牌" in label_text and links:
                    label = links[0].get_text(strip=True)

                elif "日期" in label_text:
                    # 日期通常是文本，不是链接
                    date_text = item.get_text(strip=True).replace("日期", "").replace("發行日", "").replace("发行日期", "").strip()
                    if date_text:
                        release_date = date_text

                elif "時長" in label_text or "时长" in label_text or "時間" in label_text:
                    duration_text = item.get_text(strip=True).replace("時長", "").replace("时长", "").replace("時間", "").replace("分钟", "").replace("min", "").strip()
                    runtime_minutes = _parse_runtime(duration_text)

        # ========== 评分 ==========
        # 评分通常在 score-panel 或类似位置
        score_elem = soup.find("span", class_="score")
        if score_elem:
            score = _parse_score(score_elem.get_text(strip=True))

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
            score=score,
            homepage=detail_url,
            source="javdb"
        )

        logger.info(f"[JavDB] Parsed metadata for {code}: {len(actors)} actors, {len(tags)} tags, series={series}")
        return result

    except Exception as e:
        logger.error(f"[JavDB] Parse error for {code}: {type(e).__name__}: {e}")
        return None


async def fetch_javdb_metadata(code: str) -> Optional[MetadataResult]:
    """
    从 JavDB 获取完整元数据（两步流程：搜索 -> 解析详情页）

    注意：JavDB 有 Cloudflare 保护，可能需要：
    - 有效的 User-Agent
    - 处理 403/429 错误
    - 必要时使用其他数据源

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
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8,ja;q=0.7",
            "Accept-Encoding": "gzip, deflate, br",
            "Cache-Control": "max-age=0",
            "Sec-Ch-Ua": '"Google Chrome";v="131", "Chromium";v="131", "Not_A Brand";v="24"',
            "Sec-Ch-Ua-Mobile": "?0",
            "Sec-Ch-Ua-Platform": '"Windows"',
            "Sec-Fetch-Dest": "document",
            "Sec-Fetch-Mode": "navigate",
            "Sec-Fetch-Site": "none",
            "Sec-Fetch-User": "?1",
            "Upgrade-Insecure-Requests": "1",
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
        logger.warning(f"[JavDB] Timeout for {code}")
        return None
    except httpx.HTTPStatusError as e:
        logger.warning(f"[JavDB] HTTP error for {code}: {e.response.status_code}")
        return None
    except Exception as e:
        logger.error(f"[JavDB] Unexpected error for {code}: {type(e).__name__}: {e}")
        return None


def metadata_to_dict(result: MetadataResult) -> Dict[str, Any]:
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
        "score": result.score,
        "homepage": result.homepage,
        "source": result.source,
    }


__all__ = [
    'fetch_javdb_metadata',
    'metadata_to_dict',
    'MetadataResult',
]
