"""
JavBus 封面获取模块
从 JavBus 详情页抓取高质量封面图片
增强的图片助手兜底功能和修复的面积排序bug
"""
import re
import logging
from typing import Optional, NamedTuple, Tuple
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup
from PIL import Image
from io import BytesIO

from backend.config import JAVBUS_BASE_URL, JAVBUS_REQUEST_TIMEOUT, JAVBUS_MIN_WIDTH, JAVBUS_MIN_HEIGHT

logger = logging.getLogger(__name__)

# 图片最小尺寸要求
IMAGE_MIN_WIDTH = 300
IMAGE_MIN_HEIGHT = 300


class CoverResult(NamedTuple):
    """封面结果"""
    url: str
    width: int
    height: int
    source: str  # "javbus"


def normalize_code_for_javbus(code: str) -> str:
    """
    将任意形式的番号转为 JavBus 风格
    
    Examples:
        'start475' -> 'START-475'
        'Start-475' -> 'START-475'
        'STAR T-475' -> 'START-475'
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


async def validate_image_url(url: str, client: httpx.AsyncClient, referer: str = None) -> Tuple[bool, str, Optional[Tuple[int, int]]]:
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
        headers = {}
        if referer:
            headers["Referer"] = referer
        
        response = await client.get(url, timeout=10.0, headers=headers)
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


async def _get_image_size(url: str, client: httpx.AsyncClient, referer: str = None) -> Optional[Tuple[int, int]]:
    """获取图片尺寸"""
    try:
        headers = {}
        if referer:
            headers["Referer"] = referer
        
        response = await client.get(url, timeout=JAVBUS_REQUEST_TIMEOUT, headers=headers)
        if response.status_code >= 400:
            return None
        
        image = Image.open(BytesIO(response.content))
        return image.size
    except Exception as e:
        logger.debug(f"Failed to get image size for {url}: {e}")
        return None


async def _enhanced_image_assistant_mode(soup: BeautifulSoup, detail_url: str, client: httpx.AsyncClient) -> Optional[CoverResult]:
    """
    增强的图片助手模式 - 更强的兜底能力
    注意：由于 JavBus 的反爬虫机制，这个模式可能无法正常工作
    """
    logger.info("[JavBus] Enhanced image assistant mode activated (may not work due to anti-scraping)")
    
    img_tags = soup.find_all("img")
    
    # 优先查找封面相关的图片（不验证尺寸）
    for img_tag in img_tags:
        src = img_tag.get("data-src") or img_tag.get("src")
        if not src:
            continue
        
        abs_url = urljoin(detail_url, src)
        
        # 过滤明显不需要的图片
        if any(keyword in abs_url.lower() for keyword in ['gif', 'icon', 'sprite', 'logo', 'avatar', 'user', 'ads', 'forum']):
            continue
        
        # 查找包含 "cover" 或 "sample" 的图片
        if 'cover' in abs_url.lower() or 'sample' in abs_url.lower():
            logger.info(f"[JavBus] Found potential cover in assistant mode: {abs_url}")
            return CoverResult(
                url=abs_url,
                width=0,
                height=0,
                source="javbus"
            )
    
    return None


async def fetch_javbus_cover(code: str) -> Optional[CoverResult]:
    """
    从 JavBus 获取封面
    
    流程:
    1. 标准化番号
    2. 构造详情页URL
    3. 请求HTML
    4. 优先用特定selector查找 + 图片尺寸验证
    5. 如果没找到，使用增强的图片助手模式
    """
    if not code:
        return None
    
    try:
        detail_url = build_javbus_detail_url(code)
        logger.info(f"[JavBus] Fetching: {detail_url}")
        
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        }
        
        async with httpx.AsyncClient(timeout=JAVBUS_REQUEST_TIMEOUT) as client:
            response = await client.get(detail_url, headers=headers)
            if response.status_code >= 400:
                logger.warning(f"[JavBus] HTTP {response.status_code} for {detail_url}")
                return None
            
            soup = BeautifulSoup(response.text, "lxml")
            
            # 优先用特定selector查找封面
            selectors = [
                "#bigcover img",
                "#video_jacket img",
                ".bigImage img",
                ".movie-thumb img",
                ".item-thumb img",
            ]
            
            for selector in selectors:
                img_tag = soup.select_one(selector)
                if img_tag:
                    src = img_tag.get("data-src") or img_tag.get("src")
                    if src:
                        abs_url = urljoin(detail_url, src)
                        logger.info(f"[JavBus] Found with selector {selector}: {abs_url}")
                        
                        # 直接返回URL，不验证尺寸（避免触发反爬虫）
                        # JavBus 的封面图片需要 Referer 才能访问，验证会导致 403
                        logger.info(f"[JavBus] Returning cover URL: {abs_url}")
                        return CoverResult(
                            url=abs_url,
                            width=0,  # 不验证尺寸
                            height=0,
                            source="javbus"
                        )
            
            # 使用增强的图片助手模式
            enhanced_result = await _enhanced_image_assistant_mode(soup, detail_url, client)
            if enhanced_result:
                return enhanced_result
            
            logger.warning(f"[JavBus] No suitable images found for {code}")
            return None
            
    except Exception as e:
        logger.error(f"[JavBus] Error for {code}: {e}")
        return None


__all__ = [
    'fetch_javbus_cover',
    'normalize_code_for_javbus', 
    'build_javbus_detail_url',
    'CoverResult'
]
