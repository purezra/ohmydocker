"""
元数据增强器 - 整合多个数据源，按优先级选择最优字段

功能：
1. 并发获取多个数据源的元数据
2. 按字段优先级选择最优值
3. 合并标签列表（去重）
4. 返回最完整的元数据
"""
import asyncio
import logging
from typing import Dict, Any, Optional, List, Set

from backend.config import FIELD_PRIORITY, is_source_enabled, get_effective_priority, ENABLE_TRANSLATION

logger = logging.getLogger(__name__)


def _extract_list(value: Any) -> List[str]:
    """提取字符串列表"""
    if value is None:
        return []
    if isinstance(value, list):
        return [str(v).strip() for v in value if v]
    if isinstance(value, str) and value.strip():
        return [value.strip()]
    return []


def _extract_string(value: Any) -> Optional[str]:
    """提取字符串"""
    if value is None:
        return None
    if isinstance(value, str):
        return value.strip() if value.strip() else None
    return str(value) if value else None


def _extract_int(value: Any) -> Optional[int]:
    """提取整数"""
    if value is None:
        return None
    try:
        return int(value)
    except (ValueError, TypeError):
        return None


def _merge_tags_lists(*tag_lists: List[str]) -> List[str]:
    """
    合并多个标签列表（去重并保持顺序）

    Args:
        *tag_lists: 多个标签列表

    Returns:
        合并后的标签列表
    """
    seen: Set[str] = set()
    merged: List[str] = []

    for tags in tag_lists:
        for tag in tags:
            tag_lower = tag.lower()
            if tag_lower not in seen:
                seen.add(tag_lower)
                merged.append(tag)

    return merged


async def fetch_all_metadata(code: str, metatube_data: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    并发获取所有启用数据源的元数据

    Args:
        code: 番号
        metatube_data: 已获取的 MetaTube 数据（可选）

    Returns:
        包含所有数据源结果的字典
    """
    results = {
        "metatube": metatube_data,
        "javdb": None,
        "javbus": None,
        "javlibrary": None,
    }

    # 并发获取各数据源
    tasks = []

    # JavDB
    if is_source_enabled("javdb"):
        async def fetch_javdb():
            try:
                from backend.services.javdb_metadata import fetch_javdb_metadata, metadata_to_dict
                result = await fetch_javdb_metadata(code)
                return metadata_to_dict(result) if result else None
            except Exception as e:
                logger.warning(f"[Enhancer] JavDB fetch failed: {e}")
                return None

        tasks.append(asyncio.create_task(fetch_javdb(), name="javdb"))
    else:
        logger.info(f"[Enhancer] JavDB is disabled, skipping")

    # JavBus
    if is_source_enabled("javbus"):
        async def fetch_javbus():
            try:
                from backend.services.javbus_metadata import fetch_javbus_metadata, metadata_to_dict
                result = await fetch_javbus_metadata(code)
                return metadata_to_dict(result) if result else None
            except Exception as e:
                logger.warning(f"[Enhancer] JavBus fetch failed: {e}")
                return None

        tasks.append(asyncio.create_task(fetch_javbus(), name="javbus"))
    else:
        logger.info(f"[Enhancer] JavBus is disabled, skipping")

    # JavLibrary
    if is_source_enabled("javlibrary"):
        async def fetch_javlibrary():
            try:
                from backend.services.javlibrary_metadata import fetch_javlibrary_metadata, metadata_to_dict
                result = await fetch_javlibrary_metadata(code)
                return metadata_to_dict(result) if result else None
            except Exception as e:
                logger.warning(f"[Enhancer] JavLibrary fetch failed: {e}")
                return None

        tasks.append(asyncio.create_task(fetch_javlibrary(), name="javlibrary"))
    else:
        logger.info(f"[Enhancer] JavLibrary is disabled, skipping")

    # 等待所有任务完成
    if tasks:
        done, _ = await asyncio.wait(tasks, timeout=30)

        # 收集结果
        for task in done:
            source_name = task.get_name()
            result = task.result()
            if result:
                results[source_name] = result
                logger.info(f"[Enhancer] {source_name.title()} fetched: {len(result.get('tags', []))} tags, {len(result.get('actors', []))} actors")

    # 记录启用的数据源
    enabled_sources = [s for s in ["javdb", "javbus", "javlibrary"] if is_source_enabled(s)]
    logger.info(f"[Enhancer] Enabled sources: {enabled_sources}")

    return results


def enhance_metadata(all_results: Dict[str, Any], code: str) -> Dict[str, Any]:
    """
    根据优先级增强元数据，选择最优字段

    Args:
        all_results: 包含所有数据源结果的字典
        code: 番号

    Returns:
        增强后的元数据
    """
    enhanced = {
        "code": code,
        "sources_fetched": [],
        "source_counts": {},
    }

    # 统计各数据源是否成功
    for source, data in all_results.items():
        if data and isinstance(data, dict):
            enhanced["sources_fetched"].append(source)
            enhanced["source_counts"][source] = {
                "tags": len(data.get("tags", [])),
                "actors": len(data.get("actors", [])),
            }

    # ========== 按优先级选择各字段 ==========

    # 1. tags: 合并所有非空标签（去重）
    all_tags: List[str] = []
    for source in get_effective_priority("tags"):
        data = all_results.get(source)
        if data:
            tags = _extract_list(data.get("tags"))
            if tags:
                all_tags.extend(tags)
                logger.debug(f"[Enhancer] tags from {source}: {tags[:3]}...")
    enhanced["tags"] = _merge_tags_lists(all_tags) if all_tags else []

    # 2. series: 合并所有系列（去重），遍历所有数据源
    all_series: List[str] = []
    seen_series: Set[str] = set()
    series_priority = get_effective_priority("series")
    logger.debug(f"[Enhancer] Series priority sources: {series_priority}")
    for source in series_priority:
        data = all_results.get(source)
        if data:
            series_list = _extract_list(data.get("series"))
            if series_list:
                logger.debug(f"[Enhancer] Series from {source}: {len(series_list)} series - {series_list}")
                for s in series_list:
                    if s and s.lower() not in seen_series:
                        seen_series.add(s.lower())
                        all_series.append(s)
            else:
                logger.debug(f"[Enhancer] No series from {source}")
        else:
            logger.debug(f"[Enhancer] No data from {source} for series")

    # 如果所有数据源都没有系列，返回 None 而不是空列表
    if all_series:
        enhanced["series"] = all_series
        logger.info(f"[Enhancer] ✓ Collected {len(all_series)} series from enabled sources")
    else:
        enhanced["series"] = None
        logger.warning(f"[Enhancer] ✗ No series found in any source")

    # 3. director: 按优先级选择第一个非空值
    director = None
    for source in get_effective_priority("director"):
        data = all_results.get(source)
        if data:
            director = _extract_string(data.get("director"))
            if director:
                enhanced["director_source"] = source
                break
    enhanced["director"] = director

    # 4. label: 按优先级选择第一个非空值
    label = None
    for source in get_effective_priority("label"):
        data = all_results.get(source)
        if data:
            label = _extract_string(data.get("label"))
            if label:
                enhanced["label_source"] = source
                break
    enhanced["label"] = label

    # 5. studio: 按优先级选择第一个非空值
    studio = None
    for source in get_effective_priority("studio"):
        data = all_results.get(source)
        if data:
            studio = _extract_string(data.get("studio"))
            if studio:
                enhanced["studio_source"] = source
                break
    enhanced["studio"] = studio

    # 6. publisher: 按优先级选择第一个非空值
    publisher = None
    for source in get_effective_priority("publisher"):
        data = all_results.get(source)
        if data:
            publisher = _extract_string(data.get("publisher"))
            if publisher:
                enhanced["publisher_source"] = source
                break
    enhanced["publisher"] = publisher

    # 7. actors: 合并所有演员（去重），遍历所有数据源
    all_actors: List[str] = []
    seen_actors: Set[str] = set()
    actors_priority = get_effective_priority("actors")
    logger.debug(f"[Enhancer] Actors priority sources: {actors_priority}")
    for source in actors_priority:
        data = all_results.get(source)
        if data:
            actors = _extract_list(data.get("actors"))
            if actors:
                logger.debug(f"[Enhancer] Actors from {source}: {len(actors)} actors - {actors[:3]}...")
                for actor in actors:
                    if actor and actor.lower() not in seen_actors:
                        seen_actors.add(actor.lower())
                        all_actors.append(actor)
            else:
                logger.debug(f"[Enhancer] No actors from {source}")
        else:
            logger.debug(f"[Enhancer] No data from {source} for actors")
    
    # 如果所有数据源都没有演员，返回 None 而不是空列表
    if all_actors:
        enhanced["actors"] = all_actors
        logger.info(f"[Enhancer] ✓ Collected {len(all_actors)} actors from enabled sources")
    else:
        enhanced["actors"] = None
        logger.warning(f"[Enhancer] ✗ No actors found in any source")

    # 8. runtime_minutes: 按优先级选择第一个有效值
    runtime = None
    for source in get_effective_priority("runtime_minutes"):
        data = all_results.get(source)
        if data:
            runtime = _extract_int(data.get("runtime_minutes"))
            if runtime and runtime > 0:
                enhanced["runtime_source"] = source
                break
    enhanced["runtime_minutes"] = runtime

    # 9. release_date: 按优先级选择第一个非空值
    release_date = None
    for source in get_effective_priority("release_date"):
        data = all_results.get(source)
        if data:
            release_date = _extract_string(data.get("release_date"))
            if release_date:
                enhanced["release_date_source"] = source
                break
    enhanced["release_date"] = release_date

    # 10. title: 按优先级选择第一个非空值
    title = None
    for source in get_effective_priority("title"):
        data = all_results.get(source)
        if data:
            title = _extract_string(data.get("title"))
            if title:
                enhanced["title_source"] = source
                break
    enhanced["title"] = title or code

    # 11. cover_url: 按优先级选择第一个非空值
    cover_url = None
    for source in get_effective_priority("cover_url"):
        data = all_results.get(source)
        if data:
            cover_url = _extract_string(data.get("cover_url"))
            if cover_url:
                enhanced["cover_source"] = source
                break
    enhanced["cover_url"] = cover_url

    # ========== 收集所有源的数据供参考 ==========
    enhanced["source_data"] = {}
    for source, data in all_results.items():
        if data and isinstance(data, dict):
            enhanced["source_data"][source] = {
                "homepage": data.get("homepage"),
                "actors": data.get("actors", []),
                "tags": data.get("tags", []),
                "series": data.get("series"),
                "director": data.get("director"),
                "studio": data.get("studio"),
            }

    # 初始化翻译字段
    enhanced["title_cn"] = None

    logger.info(f"[Enhancer] Enhanced metadata for {code}: {len(enhanced['tags'])} tags, {len(enhanced.get('actors') or [])} actors, {len(enhanced.get('series') or [])} series, director={enhanced['director']}, runtime={enhanced['runtime_minutes']}")

    return enhanced


async def enhance_metatube_data(
    code: str,
    metatube_data: Optional[Dict[str, Any]] = None,
    enable_translation: bool = None,
) -> Dict[str, Any]:
    """
    增强 MetaTube 数据的对外接口

    完整流程：
    1. 并发获取所有数据源
    2. 按优先级选择最优字段
    3. 翻译标题和标签（可选）
    4. 返回增强后的元数据

    Args:
        code: 番号
        metatube_data: 已获取的 MetaTube 数据（可选）
        enable_translation: 是否启用翻译，None 则使用配置默认值

    Returns:
        增强后的元数据
    """
    logger.info(f"[Enhancer] Starting enhancement for {code}")

    # 第一步：并发获取所有数据源
    all_results = await fetch_all_metadata(code, metatube_data)

    # 第二步：按优先级增强
    enhanced = enhance_metadata(all_results, code)

    # 第三步：翻译功能（如果启用）
    should_translate = enable_translation if enable_translation is not None else ENABLE_TRANSLATION

    logger.info(f"[Enhancer] Translation enabled: {should_translate} (config: {ENABLE_TRANSLATION}, param: {enable_translation})")

    if should_translate:
        # 翻译标题
        if enhanced.get("title"):
            try:
                logger.info(f"[Enhancer] Attempting to translate title: {enhanced['title'][:50]}...")
                from backend.services.translator import translate_text
                title_cn = await translate_text(enhanced["title"], source="auto", target="zh")
                if title_cn:
                    enhanced["title_cn"] = title_cn
                    logger.info(f"[Enhancer] ✓ Translated title: {enhanced['title'][:30]}... -> {title_cn[:30]}...")
                else:
                    # 翻译失败时不设置 title_cn
                    enhanced["title_cn"] = None
                    logger.warning(f"[Enhancer] ✗ Title translation returned None, keeping original title")
            except Exception as e:
                logger.error(f"[Enhancer] ✗ Title translation error: {type(e).__name__}: {e}", exc_info=True)
                enhanced["title_cn"] = None
        else:
            logger.warning(f"[Enhancer] No title to translate")
            enhanced["title_cn"] = None

        # 翻译标签
        if enhanced.get("tags"):
            try:
                logger.info(f"[Enhancer] Attempting to translate {len(enhanced['tags'])} tags: {enhanced['tags'][:3]}...")
                from backend.services.translator import translate_tags
                translated_tags = await translate_tags(enhanced["tags"])
                if translated_tags and len(translated_tags) > 0:
                    enhanced["tags"] = translated_tags
                    logger.info(f"[Enhancer] ✓ Translated {len(enhanced['tags'])} tags")
                else:
                    # 翻译失败时保留原标签
                    logger.warning(f"[Enhancer] ✗ Tags translation returned empty, keeping original tags")
            except Exception as e:
                logger.error(f"[Enhancer] ✗ Tags translation error: {type(e).__name__}: {e}", exc_info=True)
                # 翻译失败时保留原标签（不做任何操作）
        else:
            logger.warning(f"[Enhancer] No tags to translate")

    logger.info(f"[Enhancer] Enhancement complete for {code}: sources={enhanced['sources_fetched']}")

    return enhanced


__all__ = [
    'enhance_metatube_data',
    'enhance_metadata',
    'fetch_all_metadata',
]
