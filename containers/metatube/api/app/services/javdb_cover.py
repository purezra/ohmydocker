"""
JavDB 封面获取模块
从 JavDB 网站解析高质量封面 URL
包含图片尺寸验证（>300x300）和统一返回格式
"""
import logging
from typing import Optional, NamedTuple, Tuple
from urllib.parse import quote

import httpx
from bs4 import BeautifulSoup
from PIL import Image
from io import BytesIO

logger = logging.getLogger(__name__)

# 图片最小尺寸要求
IMAGE_MIN_WIDTH = 300
IMAGE_MIN_HEIGHT = 300


class CoverResult(NamedTuple):
    """封面结果"""
    url: str
    width: int
    height: int
    source: str  # "javdb"


def build_cover_url_from_id(video_id: str) -> str:
    """
    根据 JavDB 视频 ID 构造封面 URL
    
    例如: WwynAe -> https://c0.jdbstatic.com/covers/ww/WwynAe.jpg
    """
    prefix = video_id[:2].lower()
    return f"https://c0.jdbstatic.com/covers/{prefix}/{video_id}.jpg"


async def validate_image_url(url: str, client: httpx.AsyncClient) -> Tuple[bool, str, Optional[Tuple[int, int]]]:
    """
    验证图片URL是否有效（尺寸 > 300x300）
    
    Returns:
        Tuple[bool, str, Optional[Tuple[int, int]]]:
        - 是否有效
        - 错误信息（如果无效）
        - 图片尺寸（如果有效）
    """
    if not url:
        return False, "URL为空", None
    
    try:
        response = await client.get(url, timeout=10.0)
        if response.status_code >= 400:
            return False, f"HTTP {response.status_code}", None
        
        image = Image.open(BytesIO(response.content))
        width, height = image.size
        
        if width >= IMAGE_MIN_WIDTH and height >= IMAGE_MIN_HEIGHT:
            return True, "", (width, height)
        else:
            return False, f"图片尺寸不足 ({width}x{height})", None
            
    except Exception as e:
        return False, f"图片解析失败: {e}", None


async def fetch_javdb_cover_url(code: str) -> Optional[str]:
    """
    从 JavDB 获取封面 URL
    
    注意：JavDB 有严格的反爬虫机制（Cloudflare），可能需要：
    - 浏览器环境
    - 有效的 Cookie
    - 通过 Cloudflare 验证
    
    如果遇到 403 错误，建议使用其他数据源（JavBus 或 JavLibrary）
    
    Args:
        code: 番号，如 "AVSW-068"
    
    Returns:
        封面 URL (jdbstatic.com CDN) 或 None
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
            search_url = f"https://javdb.com/search?q={quote(code)}&f=all"
            
            resp = await client.get(search_url)
            if resp.status_code != 200:
                logger.warning(f"[JavDB] Search returned {resp.status_code} for {code}")
                return None
            
            soup = BeautifulSoup(resp.text, "html.parser")
            
            # 查找 /v/ 链接
            for a in soup.find_all("a", href=True):
                href = a["href"]
                if "/v/" in href:
                    video_id = href.split("/v/")[-1].split("?")[0].split("#")[0]
                    if video_id and len(video_id) >= 2:
                        cover_url = build_cover_url_from_id(video_id)
                        logger.info(f"[JavDB] Found cover for {code}: {cover_url}")
                        return cover_url
            
            logger.warning(f"[JavDB] No /v/ link found for {code}")
            return None
            
    except Exception as e:
        logger.warning(f"[JavDB] Error for {code}: {type(e).__name__}: {e}")
        return None


async def fetch_javdb_cover(code: str) -> Optional[CoverResult]:
    """
    从 JavDB 获取封面（包含图片验证）
    
    Args:
        code: 番号，如 "AVSW-068"
    
    Returns:
        CoverResult 或 None
    """
    if not code:
        return None
    
    try:
        cover_url = await fetch_javdb_cover_url(code)
        if not cover_url:
            return None
        
        # 验证图片尺寸
        async with httpx.AsyncClient() as client:
            is_valid, error_msg, size = await validate_image_url(cover_url, client)
            
            if is_valid and size:
                width, height = size
                logger.info(f"[JavDB] Valid cover found for {code}: {cover_url} ({width}x{height})")
                return CoverResult(
                    url=cover_url,
                    width=width,
                    height=height,
                    source="javdb"
                )
            else:
                logger.info(f"[JavDB] Cover found but invalid for {code}: {cover_url} - {error_msg}")
                # 即使验证失败，也返回基本结果
                return CoverResult(
                    url=cover_url,
                    width=size[0] if size else 0,
                    height=size[1] if size else 0,
                    source="javdb"
                )
                
    except Exception as e:
        logger.error(f"[JavDB] Fetch failed for {code}: {e}")
        return None


__all__ = [
    'fetch_javdb_cover',
    'fetch_javdb_cover_url',
    'build_cover_url_from_id',
    'CoverResult'
]
