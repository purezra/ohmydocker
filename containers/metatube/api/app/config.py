import os
import json

# 自动加载 .env 文件
try:
    from dotenv import load_dotenv
    # 尝试加载项目根目录的 .env 文件
    env_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env")
    load_dotenv(env_path)
except ImportError:
    pass  # python-dotenv 未安装，忽略

# MetaTube 服务地址（已部署的 HF Space）
METATUBE_BASE = os.getenv("METATUBE_BASE", "https://metahub1-metatube1.hf.space")

# 超时配置（秒）- HF 服务可能较慢，设置长一些
CONNECT_TIMEOUT = float(os.getenv("CONNECT_TIMEOUT", "30"))
READ_TIMEOUT = float(os.getenv("READ_TIMEOUT", "60"))

# JavBus 配置
JAVBUS_BASE_URL = os.getenv("JAVBUS_BASE_URL", "https://www.javbus.com/")
JAVBUS_MIN_WIDTH = int(os.getenv("JAVBUS_MIN_WIDTH", "400"))
JAVBUS_MIN_HEIGHT = int(os.getenv("JAVBUS_MIN_HEIGHT", "400"))
JAVBUS_REQUEST_TIMEOUT = float(os.getenv("JAVBUS_REQUEST_TIMEOUT", "8"))

# 数据源优先级配置（可通过环境变量覆盖）
# 格式: JSON 字符串，如 '{"tags": ["javdb", "javbus"], "director": ["javlibrary"]}'
_DEFAULT_FIELD_PRIORITY = {
    "tags": ["javdb", "javbus", "javlibrary", "metatube"],
    "series": ["javdb", "javlibrary", "javbus", "metatube"],
    "director": ["javlibrary", "javdb", "javbus", "metatube"],
    "label": ["javdb", "metatube", "javbus", "javlibrary"],
    "studio": ["javlibrary", "metatube", "javdb", "javbus"],
    "publisher": ["javlibrary", "javbus", "metatube", "javdb"],
    "actors": ["javbus", "javdb", "javlibrary", "metatube"],
    "runtime_minutes": ["javbus", "javdb", "javlibrary", "metatube"],
    "release_date": ["javbus", "javdb", "javlibrary", "metatube"],
    "title": ["metatube", "javdb", "javbus", "javlibrary"],
    "cover_url": ["javbus", "javdb", "metatube", "javlibrary"],
}

def _parse_field_priority() -> dict:
    """解析环境变量中的字段优先级配置"""
    config_str = os.getenv("FIELD_PRIORITY_CONFIG")
    if config_str:
        try:
            custom_config = json.loads(config_str)
            # 合并默认配置和自定义配置
            merged = _DEFAULT_FIELD_PRIORITY.copy()
            merged.update(custom_config)
            return merged
        except json.JSONDecodeError as e:
            print(f"[Config] Failed to parse FIELD_PRIORITY_CONFIG: {e}, using defaults")
    return _DEFAULT_FIELD_PRIORITY

FIELD_PRIORITY = _parse_field_priority()

# 数据源启用/禁用配置（逗号分隔列表，空表示全部启用）
# 例如: ENABLED_SOURCES=javdb,javbus 表示只启用这两个数据源
_ENABLED_SOURCES = os.getenv("ENABLED_SOURCES", "")
ENABLED_SOURCES = [s.strip().lower() for s in _ENABLED_SOURCES.split(",") if s.strip()] if _ENABLED_SOURCES else None

# 数据源禁用配置（逗号分隔列表）
# 例如: DISABLED_SOURCES=javlibrary 表示禁用 JavLibrary
_DISABLED_SOURCES = os.getenv("DISABLED_SOURCES", "")
DISABLED_SOURCES = [s.strip().lower() for s in _DISABLED_SOURCES.split(",") if s.strip()] if _DISABLED_SOURCES else []

def is_source_enabled(source: str) -> bool:
    """
    检查数据源是否启用

    Args:
        source: 数据源名称，如 "javdb"

    Returns:
        True 如果启用，False 如果禁用
    """
    source_lower = source.lower()

    # 如果在禁用列表中，直接返回 False
    if source_lower in DISABLED_SOURCES:
        return False

    # 如果启用了指定列表，检查是否在列表中
    if ENABLED_SOURCES is not None:
        return source_lower in ENABLED_SOURCES

    # 默认全部启用
    return True

def get_effective_priority(field: str) -> list:
    """
    获取指定字段的有效优先级列表（过滤掉禁用的数据源）

    Args:
        field: 字段名，如 "tags"

    Returns:
        优先级列表
    """
    priority = FIELD_PRIORITY.get(field, list(_DEFAULT_FIELD_PRIORITY.values())[0])
    return [s for s in priority if is_source_enabled(s)]

# 腾讯翻译 API 配置（默认凭据）
TENCENT_TRANSLATE_SECRET_ID = os.getenv("TENCENT_TRANSLATE_SECRET_ID", "")
TENCENT_TRANSLATE_SECRET_KEY = os.getenv("TENCENT_TRANSLATE_SECRET_KEY", "")
TENCENT_TRANSLATE_REGION = os.getenv("TENCENT_TRANSLATE_REGION", "ap-guangzhou")
TENCENT_TRANSLATE_ENDPOINT = os.getenv("TENCENT_TRANSLATE_ENDPOINT", "tmt.tencentcloudapi.com")
TENCENT_TRANSLATE_SOURCE = os.getenv("TENCENT_TRANSLATE_SOURCE", "zh")
TENCENT_TRANSLATE_TARGET = os.getenv("TENCENT_TRANSLATE_TARGET", "zh")
TENCENT_TRANSLATE_PROJECT_ID = int(os.getenv("TENCENT_TRANSLATE_PROJECT_ID", "0"))

# 翻译功能开关（默认开启）
ENABLE_TRANSLATION = os.getenv("ENABLE_TRANSLATION", "true").lower() != "false"