"""
增强搜索路由 - 整合 MetaTube 和多个封面源 + BFF封面生成
合并了 enhanced_search.py 和 enhanced_search_v2.py 的功能
"""

import logging
from typing import Optional, Dict, List, Any
from datetime import datetime

from fastapi import APIRouter, Query, HTTPException

from backend.services.metatube_client import search_by_code
from backend.services.javbus_cover import fetch_javbus_cover
from backend.services.javdb_cover import fetch_javdb_cover_url
from backend.services.dmm_cover import (
    build_dmm_cover_from_code,
    build_dmm_cover_from_code_async,
    build_dmm_aws_cover_from_code_async,
)
from backend.services.search_aggregator import filter_and_aggregate
from backend.services.cover_storage import cover_storage
from backend.services.immediate_cover_downloader import immediate_downloader
from backend.services.metadata_enhancer import enhance_metatube_data
from backend.services.best_cover_selector import add_best_cover_to_metadata
from backend.services.actor_mapper import map_actors_in_metadata

router = APIRouter()
logger = logging.getLogger(__name__)


# ============================================================
# 公共工具函数
# ============================================================

def normalize_date(date_str: str) -> Optional[str]:
    """
    标准化日期格式为 YYYY-MM-DD
    
    Args:
        date_str: ISO 格式日期字符串，如 "2024-10-18T00:00:00Z"
    
    Returns:
        标准化的日期字符串，如 "2024-10-18"
    """
    if not date_str:
        return None
    
    try:
        dt = datetime.fromisoformat(date_str.replace('Z', '+00:00'))
        return dt.strftime('%Y-%m-%d')
    except Exception as e:
        logger.warning(f"Failed to parse date {date_str}: {e}")
        return None


def is_matching_code(item_number: str, target_code: str) -> bool:
    """
    检查番号是否匹配
    """
    if not item_number or not target_code:
        return False
    
    item_normalized = item_number.replace('-', '').replace('_', '').upper()
    target_normalized = target_code.replace('-', '').replace('_', '').upper()
    
    return item_normalized == target_normalized


def build_platform_urls(code: str, provider_data: Dict[str, Any]) -> Dict[str, str]:
    """
    从 provider_data 中提取平台 URL
    """
    urls = {}
    
    if "JavDB" in provider_data:
        urls["javdb_url"] = provider_data["JavDB"].get("homepage", f"https://javdb.com/search?q={code}")
    else:
        urls["javdb_url"] = f"https://javdb.com/search?q={code}"
    
    if "JavBus" in provider_data:
        urls["javbus_url"] = provider_data["JavBus"].get("homepage")
    
    if "DMM" in provider_data:
        urls["javlibrary_dmm_url"] = provider_data["DMM"].get("homepage")
    
    if not urls.get("javbus_url"):
        urls["javbus_url"] = f"https://www.javbus.com/ja/{code}"
    
    if not urls.get("javlibrary_dmm_url"):
        dmm_cid = code.replace('-', '').lower()
        urls["javlibrary_dmm_url"] = f"https://www.dmm.co.jp/digital/videoa/-/detail/=/cid={dmm_cid}/"
    
    return urls


async def enhance_with_cover_sources(code: str, base_data: Dict[str, Any]) -> tuple[Dict[str, Any], Dict[str, str]]:
    """
    使用额外的封面源增强数据，并收集平台 URL
    """
    enhanced = base_data.copy()
    platform_urls = {}
    
    # 尝试从 JavBus 获取封面
    try:
        logger.info(f"[Enhanced] Fetching JavBus cover for {code}")
        javbus_result = await fetch_javbus_cover(code)
        if javbus_result:
            platform_urls["javbus_url"] = javbus_result.url
            
            if "JavBus" in enhanced.get("provider_data", {}):
                if not enhanced["provider_data"]["JavBus"].get("cover_url"):
                    enhanced["provider_data"]["JavBus"]["cover_url"] = javbus_result.url
            logger.info(f"[Enhanced] JavBus cover found: {javbus_result.url}")
    except Exception as e:
        logger.warning(f"[Enhanced] JavBus cover fetch failed: {e}")
    
    # 尝试从 JavDB 获取封面
    try:
        logger.info(f"[Enhanced] Fetching JavDB cover for {code}")
        javdb_url = await fetch_javdb_cover_url(code)
        if javdb_url:
            platform_urls["javdb_url"] = javdb_url
            
            if "provider_data" not in enhanced:
                enhanced["provider_data"] = {}
            
            if "JavDB" not in enhanced["provider_data"]:
                enhanced["provider_data"]["JavDB"] = {
                    "homepage": f"https://javdb.com/search?q={code}",
                    "cover_url": javdb_url,
                }
            logger.info(f"[Enhanced] JavDB cover found: {javdb_url}")
    except Exception as e:
        logger.warning(f"[Enhanced] JavDB cover fetch failed: {e}")
    
    # 尝试从 DMM 传统封面获取
    try:
        logger.info(f"[Enhanced] Building DMM cover for {code}")
        dmm_result = await build_dmm_cover_from_code_async(code)
        if dmm_result.url:
            platform_urls["dmm_url"] = dmm_result.url
            
            if "provider_data" not in enhanced:
                enhanced["provider_data"] = {}
            
            if "DMM" not in enhanced["provider_data"]:
                dmm_cid = code.replace('-', '').lower()
                enhanced["provider_data"]["DMM"] = {
                    "homepage": f"https://www.dmm.co.jp/digital/videoa/-/detail/=/cid={dmm_cid}/",
                    "cover_url": dmm_result.url,
                }
            
            if dmm_result.validation_passed:
                logger.info(f"[Enhanced] DMM cover built and validated: {dmm_result.url} ({dmm_result.width}x{dmm_result.height})")
            else:
                logger.info(f"[Enhanced] DMM cover built (validation skipped): {dmm_result.url}")
        else:
            logger.warning(f"[Enhanced] DMM cover validation failed for {code}")
    except Exception as e:
        logger.warning(f"[Enhanced] DMM cover build failed: {e}")
    
    # 尝试从 DMM AWS 数字封面获取
    try:
        logger.info(f"[Enhanced] Building DMM AWS cover for {code}")
        dmm_aws_result = await build_dmm_aws_cover_from_code_async(code)
        if dmm_aws_result.url:
            platform_urls["dmm_aws_url"] = dmm_aws_result.url
            
            if "provider_data" not in enhanced:
                enhanced["provider_data"] = {}
            
            if "DMM_AWS" not in enhanced["provider_data"]:
                from backend.services.dmm_cover import normalize_code_for_aws
                aws_cid = normalize_code_for_aws(code)
                enhanced["provider_data"]["DMM_AWS"] = {
                    "homepage": f"https://www.dmm.co.jp/digital/videoa/-/detail/=/cid={aws_cid}/",
                    "cover_url": dmm_aws_result.url,
                }
            
            if dmm_aws_result.validation_passed:
                logger.info(f"[Enhanced] DMM AWS cover built and validated: {dmm_aws_result.url} ({dmm_aws_result.width}x{dmm_aws_result.height})")
            else:
                logger.info(f"[Enhanced] DMM AWS cover built (validation skipped): {dmm_aws_result.url}")
        else:
            logger.warning(f"[Enhanced] DMM AWS cover validation failed for {code}")
    except Exception as e:
        logger.warning(f"[Enhanced] DMM AWS cover build failed: {e}")
    
    return enhanced, platform_urls


async def select_best_cover(response: Dict[str, Any], platform_urls: Dict[str, str]) -> Dict[str, Any]:
    """
    从所有 cover_url 和 platform_urls 中选择尺寸最大且可访问的作为主封面
    """
    try:
        import httpx
        from PIL import Image
        from io import BytesIO
        
        cover_candidates = []
        seen_urls = set()
        
        # 1. 从 platform_urls 收集
        for key, url in platform_urls.items():
            if url and url not in seen_urls:
                cover_candidates.append((url, f"platform:{key}", 1))
                seen_urls.add(url)
                logger.info(f"[Cover Selection] Added candidate from platform_urls: {key} -> {url}")
        
        # 2. 从 provider_data 收集
        provider_data = response.get("provider_data", {})
        for provider, data in provider_data.items():
            cover_url = data.get("cover_url")
            if cover_url and cover_url not in seen_urls:
                cover_candidates.append((cover_url, f"provider:{provider}", 2))
                seen_urls.add(cover_url)
                logger.info(f"[Cover Selection] Added candidate from provider_data: {provider} -> {cover_url}")
        
        # 3. 当前的 cover_url
        if response.get("cover_url") and response["cover_url"] not in seen_urls:
            cover_candidates.append((response["cover_url"], "current", 3))
            seen_urls.add(response["cover_url"])
            logger.info(f"[Cover Selection] Added candidate from current: {response['cover_url']}")
        
        if not cover_candidates:
            logger.warning("[Cover Selection] No cover candidates found")
            return response
        
        logger.info(f"[Cover Selection] Total candidates: {len(cover_candidates)}")
        
        best_url = None
        best_size = 0
        best_source = None
        valid_covers = []
        
        async with httpx.AsyncClient(timeout=httpx.Timeout(15.0, connect=5.0)) as client:
            for idx, (url, source, priority) in enumerate(cover_candidates, 1):
                try:
                    logger.info(f"[Cover Selection] [{idx}/{len(cover_candidates)}] Testing {source}: {url}")
                    
                    headers = {
                        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
                    }
                    
                    if "javbus.com" in url:
                        headers["Referer"] = "https://www.javbus.com/"
                    
                    resp = await client.get(url, headers=headers, follow_redirects=True)
                    
                    if resp.status_code == 200:
                        content_type = resp.headers.get('content-type', '')
                        
                        if 'text/html' in content_type:
                            content_preview = resp.text[:200].lower()
                            if 'blocked' in content_preview or 'sorry' in content_preview or 'cloudflare' in content_preview:
                                logger.warning(f"[Cover Selection] [{idx}] Blocked by anti-scraping")
                                continue
                        
                        if not content_type.startswith('image/'):
                            logger.warning(f"[Cover Selection] [{idx}] Not an image (content-type: {content_type})")
                            continue
                        
                        try:
                            img = Image.open(BytesIO(resp.content))
                            width, height = img.size
                            size = width * height
                            
                            if width < 100 or height < 100:
                                logger.warning(f"[Cover Selection] [{idx}] Image too small: {width}x{height}")
                                continue
                            
                            logger.info(f"[Cover Selection] [{idx}] Valid image: {width}x{height} = {size:,} pixels")
                            
                            valid_covers.append({
                                'url': url,
                                'source': source,
                                'size': size,
                                'width': width,
                                'height': height,
                                'priority': priority
                            })
                            
                            if size > best_size:
                                best_size = size
                                best_url = url
                                best_source = source
                                logger.info(f"[Cover Selection] [{idx}] New best cover!")
                                
                        except Exception as e:
                            logger.warning(f"[Cover Selection] [{idx}] Failed to parse image: {e}")
                    else:
                        logger.warning(f"[Cover Selection] [{idx}] HTTP {resp.status_code}")
                        
                except httpx.TimeoutException:
                    logger.warning(f"[Cover Selection] [{idx}] Timeout")
                except Exception as e:
                    logger.warning(f"[Cover Selection] [{idx}] Error: {e}")
        
        if best_url and best_size > 0:
            logger.info(f"[Cover Selection] Best cover selected: {best_url}")
            logger.info(f"[Cover Selection] Source: {best_source}, Size: {best_size:,} pixels")
            response["cover_url"] = best_url
        else:
            logger.error("[Cover Selection] No valid cover found!")
        
        return response
        
    except Exception as e:
        logger.error(f"[Cover Selection] Fatal error: {e}")
        return response


# ============================================================
# 核心数据获取函数
# ============================================================

async def fetch_metatube_data(code: str) -> tuple[List[Dict[str, Any]], Optional[str]]:
    """
    从 MetaTube 获取原始数据
    
    Returns:
        tuple[data_list, error_message]
    """
    try:
        import httpx
        from backend.config import METATUBE_BASE, CONNECT_TIMEOUT, READ_TIMEOUT
        
        timeout = httpx.Timeout(READ_TIMEOUT, connect=CONNECT_TIMEOUT)
        base = METATUBE_BASE.rstrip("/")
        search_url = f"{base}/v1/movies/search"
        
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.get(
                search_url,
                params={
                    "q": code,
                    "provider": "",
                    "fallback": "true",
                },
            )
            
            if resp.status_code != 200:
                return [], f"MetaTube returned status {resp.status_code}"
            
            metatube_response = resp.json()
        
        metatube_data = metatube_response.get("data", [])
        if not metatube_data:
            return [], f"No data found for code: {code}"
        
        logger.info(f"[Enhanced Search] Found {len(metatube_data)} providers from MetaTube")
        return metatube_data, None
        
    except Exception as e:
        logger.error(f"[Enhanced Search] MetaTube fetch failed: {e}")
        return [], f"Failed to fetch data from MetaTube: {str(e)}"


# ============================================================
# API 端点
# ============================================================

@router.get("/enhanced_search")
async def enhanced_search(code: Optional[str] = Query(None, min_length=1)):
    """
    增强搜索接口 - 整合 MetaTube 和多个封面源

    Args:
        code: 番号，如 "DASS-512"

    Returns:
        整合后的 JSON 数据

    Example:
        GET /v1/enhanced_search?code=DASS-512
    """
    if not code:
        raise HTTPException(status_code=400, detail="code parameter is required")

    logger.info(f"[Enhanced Search] Starting search for {code}")

    # 1. 从 MetaTube 获取原始数据
    metatube_data, error = await fetch_metatube_data(code)
    if error:
        if "No data found" in error:
            raise HTTPException(status_code=404, detail=error)
        raise HTTPException(status_code=500, detail=error)

    # 2. 使用聚合服务：过滤 + 聚合
    response = filter_and_aggregate(metatube_data, code)

    if not response.get("found"):
        raise HTTPException(status_code=404, detail=response.get("message", "No matching results found"))

    # 3. 使用元数据增强器整合多源数据（JavDB/JavBus/JavLibrary）
    try:
        logger.info(f"[Enhanced Search] Enhancing metadata with multiple sources for {code}")
        enhanced_metadata = await enhance_metatube_data(code, response)

        # 合并增强后的数据
        response["tags"] = enhanced_metadata.get("tags", [])
        response["series"] = enhanced_metadata.get("series")
        response["director"] = enhanced_metadata.get("director")
        response["studio"] = enhanced_metadata.get("studio")
        response["publisher"] = enhanced_metadata.get("publisher")
        response["label"] = enhanced_metadata.get("label")
        response["title_cn"] = enhanced_metadata.get("title_cn")  # 添加中文标题

        # 如果原数据没有 runtime，使用增强后的
        if not response.get("runtime_minutes") and enhanced_metadata.get("runtime_minutes"):
            response["runtime_minutes"] = enhanced_metadata["runtime_minutes"]

        # 添加数据源信息
        response["enhancement_sources"] = enhanced_metadata.get("sources_fetched", [])
        response["source_counts"] = enhanced_metadata.get("source_counts", {})

        logger.info(f"[Enhanced Search] Metadata enhanced: {len(response.get('tags', []))} tags, series={response.get('series')}, director={response.get('director')}")
    except Exception as e:
        logger.warning(f"[Enhanced Search] Metadata enhancement failed for {code}: {e}")
        # 继续处理，不影响其他功能

    response.setdefault("title_cn", None)

    # 4. 使用额外的封面源增强数据
    response, platform_urls = await enhance_with_cover_sources(code, response)

    # 5. 添加平台 URL
    response["platform_urls"] = platform_urls

    # 6. 选择最佳封面（使用新的最优封面选择器）
    try:
        logger.info(f"[Enhanced Search] Selecting best cover for {code}")
        response = await add_best_cover_to_metadata(response)
        logger.info(f"[Enhanced Search] Best cover selected: {response.get('bestcover')}")
    except Exception as e:
        logger.error(f"[Enhanced Search] Best cover selection failed for {code}: {e}")
    
    # 7. 映射演员名称为常用名
    try:
        logger.info(f"[Enhanced Search] Mapping actor names for {code}")
        response = map_actors_in_metadata(response)
        logger.info(f"[Enhanced Search] Actors mapped: {response.get('actors')}")
    except Exception as e:
        logger.error(f"[Enhanced Search] Actor mapping failed for {code}: {e}")

    logger.info(f"[Enhanced Search] Successfully processed {code}")
    return response


@router.get("/movies/{code}")
async def get_movie_with_cover(code: str, force_refresh: bool = False):
    """
    获取电影信息并生成封面（带缓存和并发去重）
    
    Args:
        code: 番号，如 "DASS-512"
        force_refresh: 是否强制刷新（绕过缓存），默认 false
    
    Returns:
        电影信息 + 封面ID和URLs
        
    Example:
        GET /v1/movies/DASS-512
        GET /v1/movies/DASS-512?force_refresh=true
    """
    if not code:
        raise HTTPException(status_code=400, detail="code parameter is required")
    
    from backend.services.cache_service import cache_service
    
    async def fetch_movie_data():
        logger.debug(f"[Movie API] Fetching data for {code}")

        # 1. 从 MetaTube 获取原始数据
        metatube_data, error = await fetch_metatube_data(code)
        if error:
            return {
                "found": False,
                "status_code": 404 if "No data found" in error else 500,
                "message": error
            }

        # 2. 使用聚合服务：过滤 + 聚合
        response = filter_and_aggregate(metatube_data, code)

        if not response.get("found"):
            return response

        # 3. 使用元数据增强器整合多源数据（JavDB/JavBus/JavLibrary）
        try:
            logger.debug(f"[Movie API] Enhancing metadata with multiple sources for {code}")
            enhanced_metadata = await enhance_metatube_data(code, response)

            # 合并增强后的数据
            response["tags"] = enhanced_metadata.get("tags", [])
            response["series"] = enhanced_metadata.get("series")
            response["director"] = enhanced_metadata.get("director")
            response["studio"] = enhanced_metadata.get("studio")
            response["publisher"] = enhanced_metadata.get("publisher")
            response["label"] = enhanced_metadata.get("label")
            response["title_cn"] = enhanced_metadata.get("title_cn")  # 添加中文标题

            # 如果原数据没有 runtime，使用增强后的
            if not response.get("runtime_minutes") and enhanced_metadata.get("runtime_minutes"):
                response["runtime_minutes"] = enhanced_metadata["runtime_minutes"]

            # 添加数据源信息
            response["enhancement_sources"] = enhanced_metadata.get("sources_fetched", [])
            response["source_counts"] = enhanced_metadata.get("source_counts", {})

            logger.debug(f"[Movie API] Metadata enhanced: {len(response.get('tags', []))} tags, series={response.get('series')}")
        except Exception as e:
            logger.warning(f"[Movie API] Metadata enhancement failed for {code}: {e}")
            # 继续处理，不影响其他功能

        response.setdefault("title_cn", None)

        # 4. 使用额外的封面源增强数据
        response, platform_urls = await enhance_with_cover_sources(code, response)

        # 5. 添加平台 URL
        response["platform_urls"] = platform_urls
        
        # 6. 选择最佳封面（使用新的最优封面选择器）
        try:
            logger.debug(f"[Movie API] Selecting best cover for {code}")
            response = await add_best_cover_to_metadata(response)
            logger.debug(f"[Movie API] Best cover selected: {response.get('bestcover')}")
        except Exception as e:
            logger.error(f"[Movie API] Best cover selection failed for {code}: {e}")
        
        # 7. 映射演员名称为常用名
        try:
            logger.debug(f"[Movie API] Mapping actor names for {code}")
            response = map_actors_in_metadata(response)
            logger.debug(f"[Movie API] Actors mapped: {response.get('actors')}")
        except Exception as e:
            logger.error(f"[Movie API] Actor mapping failed for {code}: {e}")
        
        # 8. 立即下载封面（使用优先级fallback机制）
        try:
            if platform_urls:
                logger.debug(f"[Movie API] Starting immediate cover download for {code}")
                
                cover_url, cover_id, download_info = await immediate_downloader.download_with_fallback(code, platform_urls)
                
                if cover_url and cover_id:
                    response["cover_url"] = cover_url
                    response["cover_id"] = cover_id
                    response["cover"] = {
                        "list_url": download_info['cover_urls']['list'],
                        "detail_url": download_info['cover_urls']['detail']
                    }
                    response["download_info"] = download_info
                    logger.debug(f"[Movie API] Immediate download successful: {cover_id}")
                else:
                    logger.debug(f"[Movie API] Immediate download failed, using fallback")
                    
                    response = await select_best_cover(response, platform_urls)
                    
                    if response.get("cover_url"):
                        storage_result = await cover_storage.generate_and_store_cover(code, response["cover_url"])
                        
                        if storage_result['success']:
                            response["cover_id"] = storage_result['cover_id']
                            response["cover"] = {
                                "list_url": storage_result['cover_urls']['list'],
                                "detail_url": storage_result['cover_urls']['detail']
                            }
                        else:
                            response["cover_id"] = None
                            response["cover"] = {
                                "list_url": None,
                                "detail_url": None,
                                "error": storage_result.get('error')
                            }
                    else:
                        response["cover_id"] = None
                        response["cover"] = {
                            "list_url": None,
                            "detail_url": None,
                            "error": "No cover URL available"
                        }
            else:
                logger.debug(f"[Movie API] No platform URLs available for {code}")
                response["cover_id"] = None
                response["cover"] = {
                    "list_url": None,
                    "detail_url": None,
                    "error": "No platform URLs available"
                }
        except Exception as e:
            logger.error(f"[Movie API] Cover download/generation error for {code}: {e}")
            response["cover_id"] = None
            response["cover"] = {
                "list_url": None,
                "detail_url": None,
                "error": str(e)
            }
        
        return response
    
    # 使用缓存服务（带并发去重）
    try:
        result = await cache_service.get_or_fetch(code, fetch_movie_data, force_refresh)
        
        if not result.get("found"):
            status_code = result.get("status_code", 404)
            message = result.get("message", "No matching results found")
            raise HTTPException(status_code=status_code, detail=message)
        
        return result
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[Movie API] Unexpected error for {code}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/immediate_download_status")
async def get_immediate_download_status():
    """获取立即下载器的失败缓存状态"""
    return immediate_downloader.get_failure_status()
