"""
最优封面选择器
从多个数据源中选择分辨率最高且可访问的封面URL

功能：
1. 提取所有 cover_url 字段并去重
2. 检查URL可访问性（避免被拦截）
3. 检查图片分辨率是否 >= 400x400
4. 选择分辨率最高的URL作为 bestcover
"""
import asyncio
import logging
from typing import Dict, Any, Optional, List, Tuple
from io import BytesIO

import httpx
from PIL import Image

logger = logging.getLogger(__name__)


class BestCoverSelector:
    """最优封面选择器"""
    
    MIN_RESOLUTION = 400  # 最小分辨率要求
    TIMEOUT = 10.0  # 请求超时时间
    
    def __init__(self):
        self.headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
        }
    
    def extract_all_cover_urls(self, metadata: Dict[str, Any]) -> List[str]:
        """
        从元数据中提取所有 cover_url 字段并去重
        
        Args:
            metadata: 完整的元数据字典
            
        Returns:
            去重后的 cover_url 列表
        """
        cover_urls = set()
        
        def extract_recursive(obj, path=""):
            """递归提取所有 cover_url"""
            if isinstance(obj, dict):
                for key, value in obj.items():
                    if key == "cover_url" and isinstance(value, str) and value.strip():
                        cover_urls.add(value.strip())
                        logger.debug(f"[BestCover] Found cover_url at {path}.{key}: {value}")
                    else:
                        extract_recursive(value, f"{path}.{key}")
            elif isinstance(obj, list):
                for i, item in enumerate(obj):
                    extract_recursive(item, f"{path}[{i}]")
        
        extract_recursive(metadata)
        
        result = list(cover_urls)
        logger.info(f"[BestCover] Extracted {len(result)} unique cover URLs")
        return result
    
    async def check_url_accessibility(self, url: str) -> Tuple[bool, Optional[str]]:
        """
        检查URL可访问性，确保不会被拦截
        
        Args:
            url: 封面URL
            
        Returns:
            (是否可访问, 错误信息)
        """
        try:
            timeout = httpx.Timeout(self.TIMEOUT, connect=5.0)
            headers = self.headers.copy()
            
            # 针对不同网站添加特定headers
            if "javbus.com" in url:
                headers["Referer"] = "https://www.javbus.com/"
            elif "dmm.co.jp" in url or "dmm.com" in url:
                headers["Referer"] = "https://www.dmm.co.jp/"
            
            async with httpx.AsyncClient(timeout=timeout, headers=headers, follow_redirects=True) as client:
                resp = await client.head(url, timeout=timeout)
                
                # 检查状态码
                if resp.status_code != 200:
                    return False, f"HTTP {resp.status_code}"
                
                # 检查content-type
                content_type = resp.headers.get('content-type', '').lower()
                if not content_type.startswith('image/'):
                    return False, f"Invalid content-type: {content_type}"
                
                # 检查是否被拦截（通过响应头判断）
                if 'text/html' in content_type:
                    return False, "Blocked: HTML response instead of image"
                
                return True, None
                
        except httpx.TimeoutException:
            return False, "Timeout"
        except Exception as e:
            return False, f"{type(e).__name__}: {str(e)}"
    
    async def get_image_resolution(self, url: str) -> Optional[Tuple[int, int]]:
        """
        获取图片分辨率
        
        Args:
            url: 封面URL
            
        Returns:
            (width, height) 或 None
        """
        try:
            timeout = httpx.Timeout(self.TIMEOUT, connect=5.0)
            headers = self.headers.copy()
            
            # 针对不同网站添加特定headers
            if "javbus.com" in url:
                headers["Referer"] = "https://www.javbus.com/"
            elif "dmm.co.jp" in url or "dmm.com" in url:
                headers["Referer"] = "https://www.dmm.co.jp/"
            
            async with httpx.AsyncClient(timeout=timeout, headers=headers, follow_redirects=True) as client:
                resp = await client.get(url, timeout=timeout)
                
                if resp.status_code != 200:
                    return None
                
                # 检查是否被拦截
                content = resp.content
                if b"Sorry, you have been blocked" in content or b"Access Denied" in content:
                    logger.warning(f"[BestCover] URL blocked: {url}")
                    return None
                
                # 解析图片获取分辨率
                try:
                    image = Image.open(BytesIO(content))
                    width, height = image.size
                    logger.debug(f"[BestCover] Resolution for {url}: {width}x{height}")
                    return (width, height)
                except Exception as e:
                    logger.warning(f"[BestCover] Failed to parse image from {url}: {e}")
                    return None
                    
        except httpx.TimeoutException:
            logger.warning(f"[BestCover] Timeout getting resolution for {url}")
            return None
        except Exception as e:
            logger.warning(f"[BestCover] Error getting resolution for {url}: {e}")
            return None
    
    async def select_best_cover(self, cover_urls: List[str]) -> Optional[Dict[str, Any]]:
        """
        从多个URL中选择最优封面
        
        流程：
        1. 并发检查所有URL的可访问性
        2. 过滤出可访问的URL
        3. 并发获取所有可访问URL的分辨率
        4. 过滤出分辨率 >= 400x400 的URL
        5. 选择分辨率最高的URL
        
        Args:
            cover_urls: 封面URL列表
            
        Returns:
            包含最优封面信息的字典，或 None
        """
        if not cover_urls:
            logger.warning("[BestCover] No cover URLs to select from")
            return None
        
        logger.info(f"[BestCover] Starting selection from {len(cover_urls)} URLs")
        
        # 第一步：并发检查可访问性
        accessibility_tasks = [
            self.check_url_accessibility(url) for url in cover_urls
        ]
        accessibility_results = await asyncio.gather(*accessibility_tasks, return_exceptions=True)
        
        # 过滤可访问的URL
        accessible_urls = []
        for url, result in zip(cover_urls, accessibility_results):
            if isinstance(result, Exception):
                logger.warning(f"[BestCover] Exception checking {url}: {result}")
                continue
            
            is_accessible, error = result
            if is_accessible:
                accessible_urls.append(url)
                logger.debug(f"[BestCover] ✓ Accessible: {url}")
            else:
                logger.debug(f"[BestCover] ✗ Not accessible: {url} - {error}")
        
        if not accessible_urls:
            logger.warning("[BestCover] No accessible URLs found")
            return None
        
        logger.info(f"[BestCover] {len(accessible_urls)}/{len(cover_urls)} URLs are accessible")
        
        # 第二步：并发获取分辨率
        resolution_tasks = [
            self.get_image_resolution(url) for url in accessible_urls
        ]
        resolution_results = await asyncio.gather(*resolution_tasks, return_exceptions=True)
        
        # 过滤有效分辨率的URL
        valid_covers = []
        for url, result in zip(accessible_urls, resolution_results):
            if isinstance(result, Exception):
                logger.warning(f"[BestCover] Exception getting resolution for {url}: {result}")
                continue
            
            if result is None:
                continue
            
            width, height = result
            
            # 检查是否满足最小分辨率要求
            if width >= self.MIN_RESOLUTION and height >= self.MIN_RESOLUTION:
                valid_covers.append({
                    'url': url,
                    'width': width,
                    'height': height,
                    'pixels': width * height
                })
                logger.debug(f"[BestCover] ✓ Valid: {url} ({width}x{height})")
            else:
                logger.debug(f"[BestCover] ✗ Too small: {url} ({width}x{height})")
        
        if not valid_covers:
            logger.warning(f"[BestCover] No covers meet minimum resolution requirement ({self.MIN_RESOLUTION}x{self.MIN_RESOLUTION})")
            return None
        
        logger.info(f"[BestCover] {len(valid_covers)}/{len(accessible_urls)} covers meet resolution requirement")
        
        # 第三步：选择分辨率最高的
        best_cover = max(valid_covers, key=lambda x: x['pixels'])
        
        logger.info(f"[BestCover] ✓ Selected best cover: {best_cover['url']} ({best_cover['width']}x{best_cover['height']})")
        
        return best_cover
    
    async def process_metadata(self, metadata: Dict[str, Any]) -> Dict[str, Any]:
        """
        处理元数据，添加 bestcover 字段
        
        Args:
            metadata: 原始元数据
            
        Returns:
            添加了 bestcover 字段的元数据
        """
        # 提取所有 cover_url
        cover_urls = self.extract_all_cover_urls(metadata)
        
        if not cover_urls:
            logger.warning("[BestCover] No cover URLs found in metadata")
            metadata['bestcover'] = None
            return metadata
        
        # 选择最优封面
        best_cover = await self.select_best_cover(cover_urls)
        
        if best_cover:
            metadata['bestcover'] = {
                'url': best_cover['url'],
                'width': best_cover['width'],
                'height': best_cover['height'],
                'resolution': f"{best_cover['width']}x{best_cover['height']}"
            }
        else:
            metadata['bestcover'] = None
        
        return metadata


# 全局实例
best_cover_selector = BestCoverSelector()


async def add_best_cover_to_metadata(metadata: Dict[str, Any]) -> Dict[str, Any]:
    """
    便捷函数：为元数据添加最优封面
    
    Args:
        metadata: 原始元数据
        
    Returns:
        添加了 bestcover 字段的元数据
    """
    return await best_cover_selector.process_metadata(metadata)


__all__ = [
    'BestCoverSelector',
    'best_cover_selector',
    'add_best_cover_to_metadata',
]
