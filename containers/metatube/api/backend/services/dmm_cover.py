"""
DMM 封面获取模块
包含两种 DMM 封面源：
1. DMM 传统封面 (pics.dmm.co.jp/mono/movie/adult)
2. DMM AWS 数字封面 (awsimgsrc.dmm.co.jp/pics_dig/digital/video)

支持智能URL构造（五种前缀方式逐一尝试）+ 图片尺寸验证（>300x300）
"""
import re
import logging
from typing import Optional, Tuple, NamedTuple, List

import httpx
from PIL import Image
from io import BytesIO

logger = logging.getLogger(__name__)

# 图片最小尺寸要求
IMAGE_MIN_WIDTH = 300
IMAGE_MIN_HEIGHT = 300


class DMMCoverResult(NamedTuple):
    """DMM封面结果"""
    url: str
    width: int
    height: int
    source: str  # "dmm" 或 "dmm_aws"
    format_description: str  # 使用的URL格式描述
    validation_passed: bool  # 是否通过尺寸验证


# ============================================================
# 番号标准化函数
# ============================================================

def normalize_code_basic(code: str) -> str:
    """
    基础标准化：去掉所有非字母数字字符，转小写
    
    Examples:
        'SNOS-002' -> 'snos002'
        'START-475' -> 'start475'
    """
    if not code:
        return ""
    cleaned = re.sub(r'[^0-9a-zA-Z]', '', code)
    return cleaned.lower()


def normalize_code_for_aws(code: str) -> str:
    """
    AWS数字封面标准化：
    - 保留字母前缀
    - 提取数字部分
    - 将数字部分左补零至5位
    - 移除所有连字符
    
    Examples:
        'atya032' -> 'atya00032'
        'ssis-596' -> 'ssis00596'
        'DASS-512' -> 'dass00512'
    """
    if not code:
        return ""
    
    # 去掉所有非字母数字字符
    cleaned = re.sub(r'[^0-9a-zA-Z]', '', code)
    
    # 分离字母前缀和数字部分
    match = re.match(r'^([a-zA-Z]+)(\d+)$', cleaned)
    if not match:
        return cleaned.lower()
    
    prefix = match.group(1).lower()
    number = match.group(2)
    
    # 数字部分左补零至5位
    padded_number = number.zfill(5)
    
    return f"{prefix}{padded_number}"


# ============================================================
# URL 构建函数
# ============================================================

def build_dmm_cover_from_code(code: str) -> str:
    """
    把番号转换为 DMM 传统封面 URL
    
    公式：
    1. 去掉所有非字母数字字符
    2. 转小写
    3. 拼接 URL: https://pics.dmm.co.jp/mono/movie/adult/{code}/{code}pl.jpg
    
    Examples:
        >>> build_dmm_cover_from_code("SNOS-002")
        'https://pics.dmm.co.jp/mono/movie/adult/snos002/snos002pl.jpg'
    """
    if not code:
        return ""
    
    normalized = normalize_code_basic(code)
    dmm_url = f"https://pics.dmm.co.jp/mono/movie/adult/{normalized}/{normalized}pl.jpg"
    
    logger.debug(f"[DMM] Built traditional URL for {code} -> {dmm_url}")
    return dmm_url


def build_dmm_aws_cover_from_code(code: str) -> str:
    """
    把番号转换为 DMM AWS 数字封面 URL
    
    公式：
    1. 标准化番号（字母前缀 + 5位数字）
    2. 拼接 URL: https://awsimgsrc.dmm.co.jp/pics_dig/digital/video/{code}/{code}pl.jpg
    
    Examples:
        >>> build_dmm_aws_cover_from_code("ssis-596")
        'https://awsimgsrc.dmm.co.jp/pics_dig/digital/video/ssis00596/ssis00596pl.jpg'
    """
    if not code:
        return ""
    
    normalized = normalize_code_for_aws(code)
    aws_url = f"https://awsimgsrc.dmm.co.jp/pics_dig/digital/video/{normalized}/{normalized}pl.jpg"
    
    logger.debug(f"[DMM_AWS] Built AWS URL for {code} -> {aws_url}")
    return aws_url


def build_dmm_urls_for_code(code: str) -> List[Tuple[str, str]]:
    """
    为番号生成五种可能的 DMM 传统封面 URL 格式
    
    Returns:
        List[Tuple[url, description]]
    """
    if not code:
        return []
    
    normalized = normalize_code_basic(code)
    if not normalized:
        return []
    
    urls = []
    base = "https://pics.dmm.co.jp/mono/movie/adult"
    
    # 方式1: 直接使用番号
    urls.append((f"{base}/{normalized}/{normalized}pl.jpg", f"原始格式: {normalized}"))
    
    # 方式2: 添加1前缀
    urls.append((f"{base}/1{normalized}/1{normalized}pl.jpg", f"1前缀格式: 1{normalized}"))
    
    # 方式3: 添加118前缀
    urls.append((f"{base}/118{normalized}/118{normalized}pl.jpg", f"118前缀格式: 118{normalized}"))
    
    # 方式4: 添加h_086前缀
    urls.append((f"{base}/h_086{normalized}/h_086{normalized}pl.jpg", f"h_086前缀格式: h_086{normalized}"))
    
    # 方式5: 添加h_139前缀
    urls.append((f"{base}/h_139{normalized}/h_139{normalized}pl.jpg", f"h_139前缀格式: h_139{normalized}"))
    
    return urls


def build_dmm_aws_urls_for_code(code: str) -> List[Tuple[str, str]]:
    """
    为番号生成五种可能的 DMM AWS 数字封面 URL 格式
    
    Returns:
        List[Tuple[url, description]]
    """
    if not code:
        return []
    
    normalized = normalize_code_for_aws(code)
    if not normalized:
        return []
    
    urls = []
    base = "https://awsimgsrc.dmm.co.jp/pics_dig/digital/video"
    
    # 方式1: 直接使用标准化番号
    urls.append((f"{base}/{normalized}/{normalized}pl.jpg", f"AWS原始格式: {normalized}"))
    
    # 方式2: 添加1前缀
    urls.append((f"{base}/1{normalized}/1{normalized}pl.jpg", f"AWS 1前缀格式: 1{normalized}"))
    
    # 方式3: 添加118前缀
    urls.append((f"{base}/118{normalized}/118{normalized}pl.jpg", f"AWS 118前缀格式: 118{normalized}"))
    
    # 方式4: 添加h_086前缀
    urls.append((f"{base}/h_086{normalized}/h_086{normalized}pl.jpg", f"AWS h_086前缀格式: h_086{normalized}"))
    
    # 方式5: 添加h_139前缀
    urls.append((f"{base}/h_139{normalized}/h_139{normalized}pl.jpg", f"AWS h_139前缀格式: h_139{normalized}"))
    
    return urls


# ============================================================
# 图片验证函数
# ============================================================

async def validate_image_url(url: str, client: httpx.AsyncClient) -> Tuple[bool, str, Optional[Tuple[int, int]]]:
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
        response = await client.get(url, timeout=10.0)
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


# ============================================================
# 智能 URL 查找函数
# ============================================================

async def find_valid_dmm_url(code: str) -> Tuple[Optional[str], Optional[Tuple[int, int]], str]:
    """
    智能寻找有效的 DMM 传统封面 URL
    
    尝试五种URL格式，直到找到尺寸 > 300x300 的有效图片
    
    Returns:
        Tuple[Optional[str], Optional[Tuple[int, int]], str]:
        - 有效URL（如果没有找到则为None）
        - 图片尺寸（如果没有找到则为None）
        - 使用的URL格式描述
    """
    if not code:
        return None, None, "无效番号"
    
    urls = build_dmm_urls_for_code(code)
    if not urls:
        return None, None, "无法生成URL"
    
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            for url, desc in urls:
                logger.info(f"[DMM] 尝试 {desc}: {url}")
                
                is_valid, error_msg, size = await validate_image_url(url, client)
                
                if is_valid:
                    width, height = size
                    logger.info(f"[DMM] 找到有效图片: {url} ({width}x{height})")
                    return url, size, desc
                else:
                    logger.info(f"[DMM] {desc} 无效: {error_msg}")
            
            logger.warning(f"[DMM] 所有URL格式都无效 for {code}")
            return None, None, "所有格式都无效"
            
    except Exception as e:
        logger.error(f"[DMM] 验证URL时出错: {e}")
        return None, None, f"验证出错: {e}"


async def find_valid_dmm_aws_url(code: str) -> Tuple[Optional[str], Optional[Tuple[int, int]], str]:
    """
    智能寻找有效的 DMM AWS 数字封面 URL
    
    尝试五种URL格式，直到找到尺寸 > 300x300 的有效图片
    
    Returns:
        Tuple[Optional[str], Optional[Tuple[int, int]], str]:
        - 有效URL（如果没有找到则为None）
        - 图片尺寸（如果没有找到则为None）
        - 使用的URL格式描述
    """
    if not code:
        return None, None, "无效番号"
    
    urls = build_dmm_aws_urls_for_code(code)
    if not urls:
        return None, None, "无法生成URL"
    
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            for url, desc in urls:
                logger.info(f"[DMM_AWS] 尝试 {desc}: {url}")
                
                is_valid, error_msg, size = await validate_image_url(url, client)
                
                if is_valid:
                    width, height = size
                    logger.info(f"[DMM_AWS] 找到有效图片: {url} ({width}x{height})")
                    return url, size, desc
                else:
                    logger.info(f"[DMM_AWS] {desc} 无效: {error_msg}")
            
            logger.warning(f"[DMM_AWS] 所有URL格式都无效 for {code}")
            return None, None, "所有格式都无效"
            
    except Exception as e:
        logger.error(f"[DMM_AWS] 验证URL时出错: {e}")
        return None, None, f"验证出错: {e}"


# ============================================================
# 异步封面获取函数
# ============================================================

async def build_dmm_cover_from_code_async(code: str) -> DMMCoverResult:
    """
    异步获取 DMM 传统封面（包含完整智能验证流程）
    
    Returns:
        DMMCoverResult: 包含URL、尺寸、验证状态等信息
    """
    if not code:
        return DMMCoverResult(
            url="",
            width=0,
            height=0,
            source="dmm",
            format_description="无效番号",
            validation_passed=False
        )
    
    try:
        logger.info(f"[DMM] Attempting smart URL construction for {code}")
        result_url, size, format_desc = await find_valid_dmm_url(code)
        
        if result_url and size:
            width, height = size
            validation_passed = width >= IMAGE_MIN_WIDTH and height >= IMAGE_MIN_HEIGHT
            return DMMCoverResult(
                url=result_url,
                width=width,
                height=height,
                source="dmm",
                format_description=format_desc,
                validation_passed=validation_passed
            )
    except Exception as e:
        logger.warning(f"[DMM] Smart construction failed for {code}: {e}")
    
    # 回退到基础版本（不验证）
    try:
        sync_result = build_dmm_cover_from_code(code)
        if sync_result:
            return DMMCoverResult(
                url=sync_result,
                width=0,
                height=0,
                source="dmm",
                format_description="原始版本（未验证）",
                validation_passed=False
            )
    except Exception as e:
        logger.error(f"[DMM] All versions failed for {code}: {e}")
    
    return DMMCoverResult(
        url="",
        width=0,
        height=0,
        source="dmm",
        format_description="所有版本都失败",
        validation_passed=False
    )


async def build_dmm_aws_cover_from_code_async(code: str) -> DMMCoverResult:
    """
    异步获取 DMM AWS 数字封面（包含完整智能验证流程）
    
    Returns:
        DMMCoverResult: 包含URL、尺寸、验证状态等信息
    """
    if not code:
        return DMMCoverResult(
            url="",
            width=0,
            height=0,
            source="dmm_aws",
            format_description="无效番号",
            validation_passed=False
        )
    
    try:
        logger.info(f"[DMM_AWS] Attempting smart URL construction for {code}")
        result_url, size, format_desc = await find_valid_dmm_aws_url(code)
        
        if result_url and size:
            width, height = size
            validation_passed = width >= IMAGE_MIN_WIDTH and height >= IMAGE_MIN_HEIGHT
            return DMMCoverResult(
                url=result_url,
                width=width,
                height=height,
                source="dmm_aws",
                format_description=format_desc,
                validation_passed=validation_passed
            )
    except Exception as e:
        logger.warning(f"[DMM_AWS] Smart construction failed for {code}: {e}")
    
    # 回退到基础版本（不验证）
    try:
        sync_result = build_dmm_aws_cover_from_code(code)
        if sync_result:
            return DMMCoverResult(
                url=sync_result,
                width=0,
                height=0,
                source="dmm_aws",
                format_description="AWS原始版本（未验证）",
                validation_passed=False
            )
    except Exception as e:
        logger.error(f"[DMM_AWS] All versions failed for {code}: {e}")
    
    return DMMCoverResult(
        url="",
        width=0,
        height=0,
        source="dmm_aws",
        format_description="所有版本都失败",
        validation_passed=False
    )


# ============================================================
# 辅助函数
# ============================================================

def is_dmm_source(metadata: dict, code: str = None) -> bool:
    """
    检查数据源是否来自 DMM/JavLibrary
    """
    if not metadata:
        return False
    
    source_info = metadata.get('source') or {}
    provider = (
        source_info.get('provider') or 
        metadata.get('provider') or
        source_info.get('site') or
        metadata.get('site')
    )
    
    if provider:
        provider_lower = provider.lower()
        if 'javlibrary' in provider_lower or 'javlib' in provider_lower or 'dmm' in provider_lower:
            return True
    
    return False


# ============================================================
# 兼容性别名（保持向后兼容）
# ============================================================

# 保持旧的命名以兼容现有代码
JavLibraryResult = DMMCoverResult
is_javlibrary_source = is_dmm_source


__all__ = [
    # 新命名
    'build_dmm_cover_from_code',
    'build_dmm_cover_from_code_async',
    'build_dmm_aws_cover_from_code',
    'build_dmm_aws_cover_from_code_async',
    'normalize_code_for_aws',
    'is_dmm_source',
    'DMMCoverResult',
    # 兼容性别名
    'JavLibraryResult',
    'is_javlibrary_source',
]
