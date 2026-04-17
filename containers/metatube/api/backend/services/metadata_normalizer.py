"""
元数据规范化模块

将 search + detail 原始数据合并为统一的、对 Flutter 友好的扁平化结构。
"""

import os
import logging
from datetime import datetime
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

DEBUG_METADATA = os.getenv("DEBUG_METADATA") == "1"


def _parse_date(date_str: Optional[str]) -> Optional[str]:
    """
    将日期字符串解析为 YYYY-MM-DD 格式。
    支持 ISO 格式如 "2025-12-01T00:00:00Z"
    """
    if not date_str:
        return None
    
    try:
        if "T" in date_str:
            dt = datetime.fromisoformat(date_str.replace("Z", "+00:00"))
            return dt.strftime("%Y-%m-%d")
        if len(date_str) == 10 and date_str.count("-") == 2:
            return date_str
        for fmt in ["%Y-%m-%d", "%Y/%m/%d", "%d/%m/%Y"]:
            try:
                dt = datetime.strptime(date_str[:10], fmt)
                return dt.strftime("%Y-%m-%d")
            except ValueError:
                continue
    except Exception as e:
        if DEBUG_METADATA:
            logger.warning(f"[META] Failed to parse date '{date_str}': {e}")
    
    return date_str[:10] if date_str and len(date_str) >= 10 else date_str


def _normalize_code(code: Optional[str]) -> Optional[str]:
    """标准化番号格式：大写，确保有横杠"""
    if not code:
        return None
    
    code = code.strip().upper()
    
    if "-" not in code:
        import re
        match = re.match(r"^([A-Z]+)(\d+)$", code)
        if match:
            return f"{match.group(1)}-{match.group(2)}"
    
    return code


def _extract_string(value: Any) -> Optional[str]:
    """从值中提取字符串（处理可能是对象的情况）"""
    if value is None:
        return None
    if isinstance(value, str):
        return value.strip() if value.strip() else None
    if isinstance(value, dict):
        return value.get("name") or value.get("title")
    return str(value) if value else None


def _extract_list(value: Any) -> List[str]:
    """提取字符串列表（处理对象数组）"""
    if value is None:
        return []
    if not isinstance(value, list):
        if isinstance(value, str) and value.strip():
            return [value.strip()]
        return []
    
    result = []
    for item in value:
        if isinstance(item, str):
            if item.strip():
                result.append(item.strip())
        elif isinstance(item, dict):
            name = item.get("name") or item.get("title") or ""
            if name.strip():
                result.append(name.strip())
    return result


def _extract_images(value: Any) -> List[str]:
    """提取图片 URL 列表"""
    if value is None:
        return []
    if not isinstance(value, list):
        return []
    
    result = []
    for item in value:
        if isinstance(item, str) and item.strip():
            result.append(item.strip())
        elif isinstance(item, dict):
            url = item.get("url") or item.get("src") or item.get("image") or ""
            if url.strip():
                result.append(url.strip())
    return result


def normalize_metadata(payload: Dict[str, Any], include_raw: bool = False) -> Dict[str, Any]:
    """
    将 search + detail 数据合并为统一的输出格式。
    
    输入格式（来自 metatube_client）：
    {
        "search": {...},   # 搜索结果
        "detail": {...}    # 详情结果（完整信息）
    }
    
    输出格式：扁平化的 Flutter 友好结构
    """
    if not payload:
        return {"found": False, "message": "empty_payload"}
    
    # 提取 search 和 detail 数据
    search = payload.get("search") or {}
    detail = payload.get("detail") or {}
    
    # 如果是旧格式（没有 search/detail），兼容处理
    if not search and not detail:
        search = payload
        detail = payload.get("source_detail", {}).get("metatube", {})
    
    # ========== 提取番号 ==========
    code = (
        _normalize_code(detail.get("number")) or
        _normalize_code(detail.get("id")) or
        _normalize_code(search.get("number")) or
        _normalize_code(search.get("id")) or
        ""
    )
    number = code
    
    # ========== 提取标题 ==========
    title_ja = (
        _extract_string(detail.get("title")) or
        _extract_string(search.get("title"))
    )
    title_zh = None  # MetaTube 一般没有中文标题
    title_en = None
    title = title_ja
    
    # ========== 提取封面 ==========
    cover_url = (
        _extract_string(detail.get("cover")) or
        _extract_string(detail.get("cover_url")) or
        _extract_string(search.get("cover_url")) or
        _extract_string(search.get("cover"))
    )
    thumb_url = (
        _extract_string(detail.get("thumb_url")) or
        _extract_string(search.get("thumb_url")) or
        _extract_string(detail.get("poster")) or
        _extract_string(search.get("poster"))
    )
    
    # ========== 提取日期 ==========
    release_date_raw = (
        detail.get("release_date") or
        detail.get("date") or
        search.get("release_date") or
        search.get("date")
    )
    release_date = _parse_date(release_date_raw)
    
    # ========== 提取时长 ==========
    duration_raw = (
        detail.get("runtime") or
        detail.get("duration") or
        search.get("runtime") or
        search.get("duration")
    )
    duration_minutes = None
    if duration_raw is not None:
        if isinstance(duration_raw, (int, float)):
            duration_minutes = int(duration_raw)
        elif isinstance(duration_raw, str):
            try:
                duration_minutes = int(duration_raw)
            except ValueError:
                pass
    
    # ========== 提取演员（优先 detail）==========
    actors = (
        _extract_list(detail.get("actors")) or
        _extract_list(detail.get("actresses")) or
        _extract_list(search.get("actors"))
    )
    actors = actors if actors else None  # 空列表返回 None

    # ========== 提取分类（优先 detail.genres）==========
    categories = (
        _extract_list(detail.get("genres")) or
        _extract_list(detail.get("tags")) or
        _extract_list(detail.get("categories")) or
        _extract_list(search.get("genres")) or
        _extract_list(search.get("tags"))
    )
    categories = categories if categories else None  # 空列表返回 None
    
    # ========== 提取导演 ==========
    director = (
        _extract_string(detail.get("director")) or
        _extract_string(search.get("director"))
    )
    
    # ========== 提取片商（maker/studio）==========
    studio = (
        _extract_string(detail.get("maker")) or
        _extract_string(detail.get("studio")) or
        _extract_string(search.get("maker")) or
        _extract_string(search.get("studio"))
    )
    
    # ========== 提取标签 ==========
    label = (
        _extract_string(detail.get("label")) or
        _extract_string(search.get("label"))
    )
    
    # ========== 提取系列 ==========
    series = (
        _extract_string(detail.get("series")) or
        _extract_string(search.get("series"))
    )
    
    # ========== 提取预览图 ==========
    preview_images = (
        _extract_images(detail.get("preview_images")) or
        _extract_images(detail.get("images")) or
        _extract_images(detail.get("samples")) or
        _extract_images(search.get("preview_images"))
    )
    preview_images = preview_images if preview_images else None  # 空列表返回 None
    
    # ========== 构建 source 信息 ==========
    provider = search.get("provider") or detail.get("provider")
    homepage = search.get("homepage") or detail.get("homepage")
    score = detail.get("score") or detail.get("rating") or search.get("score")
    
    source = {}
    if provider:
        source["provider"] = provider
    if homepage:
        source["homepage"] = homepage
    if score is not None:
        source["score"] = score
    
    # ========== 构建结果 ==========
    result = {
        "code": code,
        "number": number,
        "title": title,
        "title_multi": {
            "ja": title_ja,
            "zh": title_zh,
            "en": title_en,
        },
        "cover_url": cover_url,
        "thumb_url": thumb_url,
        "release_date": release_date,
        "duration_minutes": duration_minutes,
        "actors": actors,
        "categories": categories,
        "director": director,
        "studio": studio,
        "label": label,
        "series": series,
        "preview_images": preview_images,
        "source": source if source else None,
    }
    
    # 包含原始数据（用于调试）
    if include_raw or DEBUG_METADATA:
        result["raw"] = {
            "search": search,
            "detail": detail,
        }
    
    return result
