"""
MetaTube 客户端 - 两步调用实现

1. 搜索接口获取 provider + id
2. 详情接口获取完整影片信息
"""

from typing import Any, Dict, Optional
import time
import logging

import httpx

from backend import config

logger = logging.getLogger(__name__)

# 轻量缓存：code -> {"data": dict, "ts": float}
_CACHE: Dict[str, Dict[str, Any]] = {}
_CACHE_TTL_SECONDS = 24 * 60 * 60  # 24h


def _get_cache(code: str) -> Optional[Dict[str, Any]]:
    key = code.upper()
    entry = _CACHE.get(key)
    if not entry:
        return None

    ts = entry.get("ts")
    if ts is None or time.time() - ts > _CACHE_TTL_SECONDS:
        _CACHE.pop(key, None)
        return None

    return entry.get("data")


def _set_cache(code: str, data: Dict[str, Any]) -> None:
    key = code.upper()
    _CACHE[key] = {"data": data, "ts": time.time()}


async def _fetch_search(client: httpx.AsyncClient, base: str, code: str) -> Dict[str, Any]:
    """
    第一步：调用搜索接口
    GET {METATUBE_BASE}/v1/movies/search?q=CODE&fallback=true
    
    返回搜索结果第一条（包含 provider 和 id）
    """
    url = f"{base}/v1/movies/search"
    
    try:
        resp = await client.get(
            url,
            params={
                "q": code,
                "provider": "",
                "fallback": "true",
            },
        )
    except httpx.TimeoutException:
        return {"error": "timeout"}
    except httpx.HTTPError as e:
        logger.warning(f"Search HTTP error: {e}")
        return {"error": "metatube_error"}

    if resp.status_code != 200:
        return {"error": "metatube_error", "status": resp.status_code}

    try:
        payload = resp.json()
    except Exception:
        return {"error": "invalid_metatube_response"}

    # MetaTube 格式：{"data": [ {...}, ... ]}
    mt_item: Optional[Dict[str, Any]] = None

    if isinstance(payload, dict) and "data" in payload:
        items = payload.get("data") or []
        if not items:
            return {"error": "code_not_found"}
        mt_item = items[0]
    elif isinstance(payload, list):
        if not payload:
            return {"error": "code_not_found"}
        mt_item = payload[0]
    else:
        return {"error": "invalid_metatube_response"}

    if not isinstance(mt_item, dict):
        return {"error": "invalid_metatube_response"}

    return {"success": True, "data": mt_item}


async def _fetch_detail(client: httpx.AsyncClient, base: str, provider: str, movie_id: str) -> Dict[str, Any]:
    """
    第二步：调用详情接口
    GET {METATUBE_BASE}/v1/movies/{provider}/{id}
    
    返回完整影片信息
    """
    # URL encode provider and id
    url = f"{base}/v1/movies/{provider}/{movie_id}"
    
    try:
        resp = await client.get(url)
    except httpx.TimeoutException:
        return {"error": "detail_timeout"}
    except httpx.HTTPError as e:
        logger.warning(f"Detail HTTP error: {e}")
        return {"error": "detail_error"}

    if resp.status_code != 200:
        logger.warning(f"Detail returned status {resp.status_code}")
        return {"error": "detail_error", "status": resp.status_code}

    try:
        payload = resp.json()
    except Exception:
        return {"error": "invalid_detail_response"}

    # 详情接口直接返回对象，或 {"data": {...}}
    if isinstance(payload, dict):
        if "data" in payload:
            return {"success": True, "data": payload["data"]}
        elif "error" not in payload:
            return {"success": True, "data": payload}
    
    return {"error": "invalid_detail_response"}


async def _fetch_from_metatube(code: str) -> Dict[str, Any]:
    """
    两步调用 MetaTube：
    1. 搜索获取 provider + id
    2. 详情获取完整信息
    
    返回格式：
    {
        "search": {...},   # 搜索结果原始数据
        "detail": {...}    # 详情结果完整数据
    }
    """
    timeout = httpx.Timeout(
        max(config.READ_TIMEOUT, config.CONNECT_TIMEOUT) + 5  # 两次请求，稍微增加超时
    )
    base = config.METATUBE_BASE.rstrip("/")

    async with httpx.AsyncClient(timeout=timeout) as client:
        # 第一步：搜索
        search_result = await _fetch_search(client, base, code)
        
        if "error" in search_result:
            return search_result
        
        search_data = search_result.get("data", {})
        
        # 提取 provider 和 id
        provider = search_data.get("provider", "")
        movie_id = search_data.get("id") or search_data.get("number", "")
        
        if not provider or not movie_id:
            logger.warning(f"Search result missing provider/id: {search_data}")
            # 如果没有 provider/id，直接返回搜索结果
            return {
                "search": search_data,
                "detail": None,
            }
        
        # 第二步：获取详情
        detail_result = await _fetch_detail(client, base, provider, movie_id)
        
        if "error" in detail_result:
            logger.warning(f"Detail fetch failed: {detail_result}, using search data only")
            # 详情获取失败，仍然返回搜索结果
            return {
                "search": search_data,
                "detail": None,
            }
        
        detail_data = detail_result.get("data", {})
        
        return {
            "search": search_data,
            "detail": detail_data,
        }


async def search_by_code(code: str) -> Dict[str, Any]:
    """
    对外暴露的统一搜索接口（给路由用）：

    1. 先查 24h 内缓存
    2. 缓存未命中则请求 MetaTube（两步：search + detail）
    3. 如无 error，则写入缓存
    4. 返回 {"search": ..., "detail": ...} 或错误对象
    """
    code = (code or "").strip()
    if not code:
        return {"error": "code_required"}

    cached = _get_cache(code)
    if cached:
        return cached

    result = await _fetch_from_metatube(code)

    # 有 error 时直接透传
    if isinstance(result, dict) and "error" in result:
        return result

    # 正常结果写入缓存
    _set_cache(code, result)
    return result
