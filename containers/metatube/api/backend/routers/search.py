import os
import json
import logging
from datetime import datetime, timezone
from typing import Optional, Dict, List, Any
from urllib.parse import urlparse

from fastapi import APIRouter, Query

from backend.services.metatube_client import search_by_code
from backend.services.magnet_parser import extract_code_from_magnet
from backend.services.metadata_normalizer import normalize_metadata
from backend.services.javdb_cover import fetch_javdb_cover_url
from backend.services.javbus_cover import fetch_javbus_cover, CoverResult
from backend.services.dmm_cover import build_dmm_cover_from_code, is_dmm_source

router = APIRouter()
logger = logging.getLogger(__name__)

DEBUG_METADATA = os.getenv("DEBUG_METADATA") == "1"


def is_javdb_cdn(url: str) -> bool:
    """检查 URL 是否已经是 JavDB CDN 封面"""
    if not url:
        return False
    try:
        parsed = urlparse(url)
        return parsed.netloc.endswith("jdbstatic.com") and "/covers/" in parsed.path
    except Exception:
        return False


async def _get_all_cover_options(code: str, metadata: dict) -> Dict[str, Any]:
    """
    获取所有3个数据源的封面选项
    
    Args:
        code: 番号
        metadata: 规范化后的元数据
    
    Returns:
        包含所有封面选项的字典
    """
    cover_options = {
        "javdb": None,
        "javbus": None, 
        "dmm_from_javlibrary": None,
        "metatube": metadata.get("cover_url")  # 兜底选项
    }
    
    # 1. 尝试 JavDB
    try:
        logger.info(f"[COVER] Trying JavDB for {code}...")
        javdb_url = await fetch_javdb_cover_url(code)
        if javdb_url:
            cover_options["javdb"] = {
                "url": javdb_url,
                "source": "javdb",
                "available": True
            }
            logger.info(f"[COVER] JavDB success: {javdb_url}")
        else:
            cover_options["javdb"] = {
                "url": None,
                "source": "javdb", 
                "available": False,
                "error": "not_found"
            }
    except Exception as e:
        logger.warning(f"[COVER] JavDB failed for {code}: {e}")
        cover_options["javdb"] = {
            "url": None,
            "source": "javdb",
            "available": False, 
            "error": str(e)
        }
    
    # 2. 尝试 JavBus
    try:
        logger.info(f"[COVER] Trying JavBus for {code}...")
        javbus_result = await fetch_javbus_cover(code)
        if javbus_result and isinstance(javbus_result, CoverResult):
            cover_options["javbus"] = {
                "url": javbus_result.url,
                "source": "javbus",
                "available": True,
                "width": javbus_result.width,
                "height": javbus_result.height
            }
            logger.info(f"[COVER] JavBus success: {javbus_result.url}")
        else:
            cover_options["javbus"] = {
                "url": None,
                "source": "javbus",
                "available": False,
                "error": "not_found"
            }
    except Exception as e:
        logger.warning(f"[COVER] JavBus failed for {code}: {e}")
        cover_options["javbus"] = {
            "url": None,
            "source": "javbus",
            "available": False,
            "error": str(e)
        }
    
    # 3. 尝试 JavLibrary → DMM 公式
    try:
        logger.info(f"[COVER] Trying DMM formula for {code}...")
        dmm_url = build_dmm_cover_from_code(code)
        if dmm_url:
            cover_options["dmm_from_javlibrary"] = {
                "url": dmm_url,
                "source": "dmm_from_javlibrary",
                "available": True
            }
            logger.info(f"[COVER] DMM formula success: {dmm_url}")
        else:
            cover_options["dmm_from_javlibrary"] = {
                "url": None,
                "source": "dmm_from_javlibrary",
                "available": False,
                "error": "not_applicable"
            }
    except Exception as e:
        logger.warning(f"[COVER] DMM formula failed for {code}: {e}")
        cover_options["dmm_from_javlibrary"] = {
            "url": None,
            "source": "dmm_from_javlibrary", 
            "available": False,
            "error": str(e)
        }
    
    return cover_options


def _select_best_cover(cover_options: Dict[str, Any]) -> tuple[Optional[str], str]:
    """
    从所有封面选项中选择最优的
    
    Args:
        cover_options: 所有封面选项
    
    Returns:
        tuple[cover_url, cover_source]: 最佳封面URL和来源
    """
    # 优先级：JavDB -> JavBus -> DMM -> MetaTube
    priority = ["javdb", "javbus", "dmm_from_javlibrary", "metatube"]
    
    for source in priority:
        option = cover_options.get(source)
        if option and option.get("available") and option.get("url"):
            return option["url"], option["source"]
    
    # 如果都没有可用的，返回MetaTube的原始封面
    metatube_option = cover_options.get("metatube")
    if metatube_option:
        return metatube_option, "metatube"
    
    return None, "metatube"


async def _resolve_cover(code: str, metadata: dict) -> tuple[Optional[str], str, Dict[str, Any]]:
    """
    统一的封面决策流程（增强版 - 返回所有选项）
    
    Args:
        code: 番号
        metadata: 规范化后的元数据
    
    Returns:
        tuple[cover_url, cover_source, all_options]: 最佳封面URL、来源和所有选项
    """
    if not metadata.get("found"):
        return None, "metatube", {}
    
    # 获取所有封面选项
    all_options = await _get_all_cover_options(code, metadata)
    
    # 选择最优封面
    best_cover_url, best_cover_source = _select_best_cover(all_options)
    
    logger.info(f"[COVER] Selected best cover for {code}: {best_cover_source}")
    return best_cover_url, best_cover_source, all_options


def _process_result(code: str, result: Optional[dict]) -> dict:
    """处理搜索结果：规范化或返回错误"""
    if DEBUG_METADATA:
        logger.info("[META_RAW] code=%s payload=%s", code, json.dumps(result, ensure_ascii=False, default=str))

    # 无结果
    if not result:
        return {"code": code, "found": False, "message": "invalid_metatube_response"}

    # 错误响应
    if "error" in result:
        error_code = result.get("error")
        # 特殊处理 404
        if error_code == "code_not_found" or result.get("status") == 404:
            return {"code": code, "found": False, "message": "NOT_FOUND"}
        return {"code": code, "found": False, "message": error_code}

    # 规范化
    normalized = normalize_metadata(result)
    normalized["found"] = True
    normalized["last_updated"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    if DEBUG_METADATA:
        logger.info("[META_NORMALIZED] code=%s payload=%s", code, json.dumps(normalized, ensure_ascii=False, default=str))

    return normalized


@router.get("/search")
async def search(code: Optional[str] = Query(None, min_length=1)):
    if not code:
        return {"error": "code_required"}

    result = await search_by_code(code)
    data = _process_result(code, result)
    
    # 使用增强的统一封面决策流程
    if data.get("found"):
        cover_url, cover_source, all_options = await _resolve_cover(code, data)
        if cover_url:
            data["cover_url"] = cover_url
            data["cover_source"] = cover_source
        
        # 添加所有封面选项
        data["available_covers"] = all_options
    
    # 添加版本标记确认代码已更新
    data["api_version"] = "1.2.0-all-covers"
    
    return data


@router.get("/search_magnet")
async def search_magnet(magnet: Optional[str] = Query(None, min_length=1)):
    if not magnet:
        return {"error": "magnet_required"}

    code = extract_code_from_magnet(magnet)
    if not code:
        return {"error": "code_not_found"}

    result = await search_by_code(code)
    data = _process_result(code, result)
    
    # 使用增强的统一封面决策流程
    if data.get("found"):
        cover_url, cover_source, all_options = await _resolve_cover(code, data)
        if cover_url:
            data["cover_url"] = cover_url
            data["cover_source"] = cover_source
        
        # 添加所有封面选项
        data["available_covers"] = all_options
    
    return data
