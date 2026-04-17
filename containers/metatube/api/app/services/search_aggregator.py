"""
搜索结果聚合服务 - 过滤和聚合 MetaTube 搜索结果

功能：
1. 过滤掉番号不匹配的结果
2. 聚合来自不同 provider 的相同影片信息
"""
import logging
from typing import List, Dict, Any, Optional, Set
from datetime import datetime

logger = logging.getLogger(__name__)


def _extract_list(value: Any) -> List[str]:
    """提取字符串列表（处理对象数组、逗号分隔字符串等）"""
    if value is None:
        return []
    if isinstance(value, list):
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
    if isinstance(value, str):
        # 处理逗号分隔的字符串
        if "," in value:
            return [v.strip() for v in value.split(",") if v.strip()]
        if value.strip():
            return [value.strip()]
    return []


def _extract_string(value: Any) -> Optional[str]:
    """从值中提取字符串（处理可能是对象的情况）"""
    if value is None:
        return None
    if isinstance(value, str):
        return value.strip() if value.strip() else None
    if isinstance(value, dict):
        return value.get("name") or value.get("title")
    return str(value) if value else None


def normalize_code(code: str) -> str:
    """
    标准化番号：去掉连字符、下划线，转大写
    
    Args:
        code: 原始番号
    
    Returns:
        标准化后的番号
    """
    if not code:
        return ""
    return code.replace('-', '').replace('_', '').upper()


def is_matching_code(item_number: str, target_code: str) -> bool:
    """
    检查番号是否匹配
    
    Args:
        item_number: 提供商返回的番号
        target_code: 目标番号
    
    Returns:
        是否匹配
    """
    if not item_number or not target_code:
        return False
    
    return normalize_code(item_number) == normalize_code(target_code)


def filter_matching_results(results: List[Dict[str, Any]], target_code: str) -> List[Dict[str, Any]]:
    """
    过滤出番号匹配的结果
    
    Args:
        results: MetaTube 返回的搜索结果列表
        target_code: 目标番号
    
    Returns:
        过滤后的结果列表
    """
    if not results:
        return []
    
    filtered = []
    for item in results:
        item_number = item.get("number", "")
        if is_matching_code(item_number, target_code):
            filtered.append(item)
            logger.info(f"[Filter] ✅ Keeping {item.get('provider')} - number matches: {item_number}")
        else:
            logger.info(f"[Filter] ❌ Skipping {item.get('provider')} - number mismatch: {item_number} != {target_code}")
    
    return filtered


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
        # 解析 ISO 格式日期
        dt = datetime.fromisoformat(date_str.replace('Z', '+00:00'))
        return dt.strftime('%Y-%m-%d')
    except Exception as e:
        logger.warning(f"Failed to parse date {date_str}: {e}")
        return None


def aggregate_results(filtered_results: List[Dict[str, Any]], target_code: str) -> Dict[str, Any]:
    """
    聚合过滤后的结果，选择最优值

    规则：
    - actors: 取字段最长的
    - release_date: 取时间最早的
    - runtime_minutes: 取时间最长的（有效值）
    - score: 取最高的
    - cover_url: 优先级 JavBus > JAV321 > DUGA > 其他
    - tags: 合并去重，选择标签最多的
    - series: 选择非空的首个（JavDB 优先）
    - director: 选择非空的首个
    - label: 选择非空的首个
    - studio: 选择非空的首个

    Args:
        filtered_results: 过滤后的结果列表
        target_code: 目标番号

    Returns:
        聚合后的结果
    """
    if not filtered_results:
        return {
            "number": target_code,
            "found": False,
            "message": "no_matching_results"
        }

    # 基础字段：从第一个结果获取
    first_item = filtered_results[0]
    aggregated = {
        "id": first_item.get("id", ""),
        "number": first_item.get("number", target_code),
        "title": first_item.get("title", "") or first_item.get("title_ja", ""),
        "title_cn": None,
        "found": True,
    }

    # 1. actors: 取字段最长的，如果没有则返回 None
    max_actors = []
    for item in filtered_results:
        actors = _extract_list(item.get("actors"))
        if len(actors) > len(max_actors):
            max_actors = actors
    aggregated["actors"] = max_actors if max_actors else None

    # 2. release_date: 取时间最早的
    earliest_date = None
    earliest_date_str = None
    for item in filtered_results:
        date_str = item.get("release_date")
        if date_str:
            normalized = normalize_date(date_str)
            if normalized:
                try:
                    date_obj = datetime.strptime(normalized, '%Y-%m-%d')
                    if earliest_date is None or date_obj < earliest_date:
                        earliest_date = date_obj
                        earliest_date_str = normalized
                except Exception:
                    pass
    aggregated["release_date"] = earliest_date_str

    # 3. runtime_minutes: 取时间最长的有效值（>0）
    max_runtime = None
    for item in filtered_results:
        runtime = item.get("runtime_minutes")
        # 尝试从 duration 字段获取
        if runtime is None:
            duration = item.get("duration")
            if duration is not None:
                try:
                    runtime = int(duration)
                except (ValueError, TypeError):
                    pass
        # 只接受有效值（> 0）
        if runtime:
            try:
                runtime_int = int(runtime)
                if runtime_int > 0 and (max_runtime is None or runtime_int > max_runtime):
                    max_runtime = runtime_int
            except (ValueError, TypeError):
                pass
    aggregated["runtime_minutes"] = max_runtime

    # 4. score: 取最高的
    best_score = 0
    for item in filtered_results:
        score = item.get("score", 0)
        if score and score > best_score:
            best_score = score
    aggregated["score"] = best_score

    # 5. cover_url 和 thumb_url: 按优先级选择
    priority_providers = ["JavBus", "JAV321", "DUGA"]
    for provider in priority_providers:
        for item in filtered_results:
            if item.get("provider") == provider:
                if not aggregated.get("thumb_url"):
                    aggregated["thumb_url"] = item.get("thumb_url")
                if not aggregated.get("cover_url"):
                    aggregated["cover_url"] = item.get("cover_url")
                break
        if aggregated.get("thumb_url") and aggregated.get("cover_url"):
            break

    # 如果还没有，从第一个结果获取
    if not aggregated.get("thumb_url"):
        aggregated["thumb_url"] = first_item.get("thumb_url")
    if not aggregated.get("cover_url"):
        aggregated["cover_url"] = first_item.get("cover_url")

    # ========== 新增字段聚合 ==========

    # 6. tags: 合并去重，收集所有唯一标签
    all_tags: Set[str] = set()
    for item in filtered_results:
        tags = _extract_list(item.get("tags") or item.get("genres") or item.get("categories"))
        all_tags.update(tags)
    aggregated["tags"] = list(all_tags) if all_tags else []

    # 7. series: 选择非空的首个（JavDB 优先）
    series_priority_providers = ["JavDB", "JavBus", "JAV321", "FANZA", "DMM"]
    series = None
    for provider in series_priority_providers:
        for item in filtered_results:
            if item.get("provider") == provider:
                series_value = _extract_string(item.get("series"))
                if series_value:
                    series = series_value
                    break
        if series:
            break
    # 如果优先级 provider 没找到，从任意结果获取
    if not series:
        for item in filtered_results:
            series_value = _extract_string(item.get("series"))
            if series_value:
                series = series_value
                break
    aggregated["series"] = series

    # 8. director: 选择非空的首个（JavLibrary 最全，但没有 provider 字段时兜底）
    director_priority_providers = ["JavLibrary", "JavDB", "JavBus", "JAV321"]
    director = None
    for provider in director_priority_providers:
        for item in filtered_results:
            if item.get("provider") == provider:
                director_value = _extract_string(item.get("director"))
                if director_value:
                    director = director_value
                    break
        if director:
            break
    # 兜底：从任意结果获取
    if not director:
        for item in filtered_results:
            director_value = _extract_string(item.get("director"))
            if director_value:
                director = director_value
                break
    aggregated["director"] = director

    # 9. label: 选择非空的首个
    label_priority_providers = ["JavDB", "FANZA", "DMM", "JavBus"]
    label = None
    for provider in label_priority_providers:
        for item in filtered_results:
            if item.get("provider") == provider:
                label_value = _extract_string(item.get("label"))
                if label_value:
                    label = label_value
                    break
        if label:
            break
    if not label:
        for item in filtered_results:
            label_value = _extract_string(item.get("label"))
            if label_value:
                label = label_value
                break
    aggregated["label"] = label

    # 10. studio/maker: 选择非空的首个
    studio_priority_providers = ["JavLibrary", "FANZA", "DMM", "JavDB"]
    studio = None
    for provider in studio_priority_providers:
        for item in filtered_results:
            if item.get("provider") == provider:
                studio_value = _extract_string(item.get("studio") or item.get("maker"))
                if studio_value:
                    studio = studio_value
                    break
        if studio:
            break
    if not studio:
        for item in filtered_results:
            studio_value = _extract_string(item.get("studio") or item.get("maker"))
            if studio_value:
                studio = studio_value
                break
    aggregated["studio"] = studio

    # ========== 保存所有 provider 的数据供参考 ==========
    provider_data = {}
    for item in filtered_results:
        provider = item.get("provider")
        if provider:
            provider_data[provider] = {
                "homepage": item.get("homepage"),
                "thumb_url": item.get("thumb_url"),
                "cover_url": item.get("cover_url"),
                "release_date": normalize_date(item.get("release_date")),
                "score": item.get("score"),
                "actors": _extract_list(item.get("actors")),
                "tags": _extract_list(item.get("tags") or item.get("genres")),
                "series": _extract_string(item.get("series")),
                "director": _extract_string(item.get("director")),
                "label": _extract_string(item.get("label")),
                "studio": _extract_string(item.get("studio") or item.get("maker")),
                "runtime_minutes": item.get("runtime_minutes") or item.get("duration"),
            }
    aggregated["provider_data"] = provider_data

    logger.info(f"[Aggregate] Aggregated {len(filtered_results)} results for {target_code}")
    logger.info(f"[Aggregate] Providers: {list(provider_data.keys())}")
    logger.info(f"[Aggregate] Tags: {len(aggregated.get('tags', []))}, Series: {aggregated.get('series')}, Director: {aggregated.get('director')}, Runtime: {aggregated.get('runtime_minutes')}")

    return aggregated


def filter_and_aggregate(
    search_results: List[Dict[str, Any]], 
    target_code: str
) -> Dict[str, Any]:
    """
    完整的过滤和聚合流程
    
    Args:
        search_results: MetaTube 返回的原始搜索结果列表
        target_code: 目标番号
    
    Returns:
        聚合后的结果
    """
    logger.info(f"[FilterAggregate] Starting for {target_code}, total results: {len(search_results)}")
    
    # 步骤 1: 过滤番号不匹配的结果
    filtered = filter_matching_results(search_results, target_code)
    logger.info(f"[FilterAggregate] After filtering: {len(filtered)} results")
    
    # 步骤 2: 聚合过滤后的结果
    aggregated = aggregate_results(filtered, target_code)
    
    return aggregated
