"""
立即下载封面服务
实现优先级排序、失败缓存和自动重试机制
"""

import os
import json
import time
import asyncio
from typing import List, Dict, Any, Optional, Tuple
from datetime import datetime, timedelta
from dataclasses import dataclass
from pathlib import Path

import httpx
from PIL import Image
from io import BytesIO

from .cover_processor import cover_processor
from .cover_storage import cover_storage

import logging
logger = logging.getLogger(__name__)


@dataclass
class CoverCandidate:
    """封面候选对象"""
    url: str
    source: str
    priority: int  # 越小优先级越高
    is_dmm: bool = False
    is_javbus: bool = False


@dataclass
class DownloadResult:
    """下载结果"""
    success: bool
    url: str
    source: str
    error: Optional[str] = None
    image_data: Optional[bytes] = None
    file_size: Optional[int] = None


class SourceFailureCache:
    """失败源短期缓存"""
    
    def __init__(self, cache_duration_minutes: int = 10):
        self.cache_duration = timedelta(minutes=cache_duration_minutes)
        self._failures: Dict[str, datetime] = {}
    
    def is_source_failed(self, source: str) -> bool:
        """检查源是否在失败缓存中"""
        if source not in self._failures:
            return False
        
        failure_time = self._failures[source]
        if datetime.now() - failure_time > self.cache_duration:
            # 缓存过期，移除记录
            del self._failures[source]
            return False
        
        return True
    
    def mark_source_failed(self, source: str):
        """标记源失败"""
        self._failures[source] = datetime.now()
        logger.info(f"[FailureCache] Marked source as failed: {source} for {self.cache_duration}")
    
    def get_failed_sources(self) -> List[str]:
        """获取所有失败的源"""
        current_time = datetime.now()
        expired_sources = []
        
        for source, failure_time in self._failures.items():
            if current_time - failure_time > self.cache_duration:
                expired_sources.append(source)
        
        # 移除过期记录
        for source in expired_sources:
            del self._failures[source]
        
        return list(self._failures.keys())


class ImmediateCoverDownloader:
    """立即下载封面器"""
    
    def __init__(self):
        self.failure_cache = SourceFailureCache()
        self.download_timeout = 10.0
        self.connect_timeout = 5.0
        
        # 优先级配置：DMM > JavBus > 其他
        self.priority_config = {
            'dmm': 1,
            'javbus': 2,
            'other': 3
        }
    
    def _sort_candidates_by_priority(self, platform_urls: Dict[str, str]) -> List[CoverCandidate]:
        """按优先级排序封面候选"""
        candidates = []
        
        # 解析platform_urls，按优先级添加候选
        for key, url in platform_urls.items():
            if not url:
                continue
            
            candidate = CoverCandidate(
                url=url,
                source=key,
                priority=self.priority_config.get('other', 3)
            )
            
            # 设置优先级和标记特殊源
            if 'dmm' in key.lower() or 'javlibrary' in key.lower():
                candidate.priority = self.priority_config['dmm']
                candidate.is_dmm = True
            elif 'javbus' in key.lower():
                candidate.priority = self.priority_config['javbus']
                candidate.is_javbus = True
            
            candidates.append(candidate)
        
        # 按优先级排序
        candidates.sort(key=lambda x: x.priority)
        
        logger.info(f"[ImmediateDownload] Sorted {len(candidates)} candidates by priority")
        for i, candidate in enumerate(candidates):
            logger.info(f"[ImmediateDownload] Priority {i+1}: {candidate.source} ({candidate.priority})")
        
        return candidates
    
    async def _validate_url(self, url: str, source: str) -> bool:
        """验证URL是否可访问（使用HEAD请求）"""
        try:
            # 检查源是否在失败缓存中
            if self.failure_cache.is_source_failed(source):
                logger.info(f"[ImmediateDownload] Skipping failed source: {source}")
                return False
            
            headers = {
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
            }
            
            # JavBus需要Referer
            if 'javbus.com' in url:
                headers['Referer'] = 'https://www.javbus.com/'
            
            timeout = httpx.Timeout(self.download_timeout, connect=self.connect_timeout)
            
            async with httpx.AsyncClient(timeout=timeout, headers=headers, follow_redirects=True) as client:
                # 首先尝试HEAD请求
                try:
                    response = await client.head(url)
                    if response.status_code == 200:
                        content_type = response.headers.get('content-type', '')
                        if content_type.startswith('image/'):
                            logger.info(f"[ImmediateDownload] HEAD validation successful: {source}")
                            return True
                        else:
                            logger.warning(f"[ImmediateDownload] HEAD returned non-image content-type: {content_type}")
                            return False
                except httpx.ConnectError:
                    logger.warning(f"[ImmediateDownload] HEAD connection failed: {source}")
                    return False
                except httpx.TimeoutException:
                    logger.warning(f"[ImmediateDownload] HEAD timeout: {source}")
                    return False
                
                # HEAD失败时尝试GET请求（快速检查）
                try:
                    response = await client.get(url, timeout=httpx.Timeout(5.0))
                    if response.status_code == 200:
                        content_type = response.headers.get('content-type', '')
                        if content_type.startswith('image/'):
                            logger.info(f"[ImmediateDownload] GET validation successful: {source}")
                            return True
                        else:
                            logger.warning(f"[ImmediateDownload] GET returned non-image content-type: {content_type}")
                            return False
                except Exception:
                    logger.warning(f"[ImmediateDownload] GET validation failed: {source}")
                    return False
            
        except Exception as e:
            logger.error(f"[ImmediateDownload] Validation error for {source}: {e}")
            return False
        
        return False
    
    async def _download_image(self, url: str, source: str) -> DownloadResult:
        """下载图片"""
        try:
            headers = {
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
            }
            
            # JavBus需要Referer
            if 'javbus.com' in url:
                headers['Referer'] = 'https://www.javbus.com/'
            
            timeout = httpx.Timeout(self.download_timeout, connect=self.connect_timeout)
            
            async with httpx.AsyncClient(timeout=timeout, headers=headers, follow_redirects=True) as client:
                response = await client.get(url)
                
                if response.status_code == 200:
                    content_type = response.headers.get('content-type', '')
                    if not content_type.startswith('image/'):
                        return DownloadResult(
                            success=False,
                            url=url,
                            source=source,
                            error=f'Non-image content-type: {content_type}'
                        )
                    
                    # 验证图片格式
                    try:
                        img = Image.open(BytesIO(response.content))
                        width, height = img.size
                        
                        # 验证图片尺寸合理
                        if width < 100 or height < 100:
                            return DownloadResult(
                                success=False,
                                url=url,
                                source=source,
                                error=f'Image too small: {width}x{height}'
                            )
                        
                        return DownloadResult(
                            success=True,
                            url=url,
                            source=source,
                            image_data=response.content,
                            file_size=len(response.content)
                        )
                        
                    except Exception as e:
                        return DownloadResult(
                            success=False,
                            url=url,
                            source=source,
                            error=f'Invalid image: {str(e)}'
                        )
                else:
                    return DownloadResult(
                        success=False,
                        url=url,
                        source=source,
                        error=f'HTTP {response.status_code}'
                    )
                    
        except httpx.TimeoutException:
            return DownloadResult(
                success=False,
                url=url,
                source=source,
                error='Timeout'
            )
        except Exception as e:
            return DownloadResult(
                success=False,
                url=url,
                source=source,
                error=str(e)
            )
    
    async def download_with_fallback(self, code: str, platform_urls: Dict[str, str]) -> Tuple[Optional[str], Optional[str], Dict[str, Any]]:
        """
        使用fallback机制下载封面
        
        Returns:
            Tuple[cover_url, cover_id, download_info]
        """
        download_info = {
            'attempts': 0,
            'successful_source': None,
            'failed_sources': [],
            'final_error': None
        }
        
        try:
            # 按优先级排序候选
            candidates = self._sort_candidates_by_priority(platform_urls)
            
            for candidate in candidates:
                download_info['attempts'] += 1
                source = candidate.source
                url = candidate.url
                
                logger.info(f"[ImmediateDownload] Attempt {download_info['attempts']}: trying {source}")
                
                # 验证URL可访问性
                if not await self._validate_url(url, source):
                    download_info['failed_sources'].append(source)
                    self.failure_cache.mark_source_failed(source)
                    continue
                
                # 下载图片
                result = await self._download_image(url, source)
                
                if result.success:
                    # 下载成功
                    logger.info(f"[ImmediateDownload] Download successful from {source}")
                    download_info['successful_source'] = source
                    
                    # 生成并存储封面
                    storage_result = await cover_storage.generate_and_store_cover(code, url)
                    
                    if storage_result['success']:
                        logger.info(f"[ImmediateDownload] Cover stored successfully: {storage_result['cover_id']}")
                        return (
                            url,
                            storage_result['cover_id'],
                            {
                                **download_info,
                                'cover_urls': storage_result['cover_urls'],
                                'file_size': result.file_size
                            }
                        )
                    else:
                        logger.error(f"[ImmediateDownload] Failed to store cover: {storage_result.get('error')}")
                        download_info['final_error'] = f"Storage failed: {storage_result.get('error')}"
                        continue
                else:
                    # 下载失败
                    download_info['failed_sources'].append(source)
                    download_info['final_error'] = result.error
                    self.failure_cache.mark_source_failed(source)
                    logger.warning(f"[ImmediateDownload] Download failed from {source}: {result.error}")
                    continue
            
            # 所有候选都失败
            logger.error(f"[ImmediateDownload] All sources failed for {code}")
            return None, None, download_info
            
        except Exception as e:
            logger.error(f"[ImmediateDownload] Unexpected error for {code}: {e}")
            download_info['final_error'] = str(e)
            return None, None, download_info
    
    def get_failure_status(self) -> Dict[str, Any]:
        """获取失败缓存状态"""
        failed_sources = self.failure_cache.get_failed_sources()
        return {
            'failed_sources': failed_sources,
            'failure_count': len(failed_sources),
            'cache_duration_minutes': int(self.failure_cache.cache_duration.total_seconds() / 60)
        }


# 全局实例
immediate_downloader = ImmediateCoverDownloader()