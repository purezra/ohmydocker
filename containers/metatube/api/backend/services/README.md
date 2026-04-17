# FastAPI Backend Services

封面获取服务的统一API文档

## 服务概览

本目录包含三个主要的封面获取服务：

1. **JavBus** - 从 JavBus 网站抓取封面
2. **JavDB** - 从 JavDB 网站获取封面
3. **JavLibrary** - 使用 DMM 公式计算封面URL

## API 参考

### 1. JavBus 封面服务

```python
from backend.services.javbus_cover import fetch_javbus_cover, CoverResult

# 获取封面
result: Optional[CoverResult] = await fetch_javbus_cover("START-475")

if result:
    print(f"URL: {result.url}")
    print(f"尺寸: {result.width}x{result.height}")
    print(f"来源: {result.source}")  # "javbus"
```

**特性:**
- 智能selector查找（多个CSS选择器）
- 增强的图片助手模式（兜底机制）
- 图片尺寸验证（>300x300）
- 质量分数排序（面积 + 宽高比）

**辅助函数:**
```python
from backend.services.javbus_cover import normalize_code_for_javbus, build_javbus_detail_url

# 标准化番号
normalized = normalize_code_for_javbus("start475")  # "START-475"

# 构建详情页URL
url = build_javbus_detail_url("START-475")
```

---

### 2. JavDB 封面服务

```python
from backend.services.javdb_cover import fetch_javdb_cover, fetch_javdb_cover_url, CoverResult

# 方式1: 只获取URL（不验证）
url: Optional[str] = await fetch_javdb_cover_url("AVSW-068")

# 方式2: 获取完整结果（包含验证）
result: Optional[CoverResult] = await fetch_javdb_cover("AVSW-068")

if result:
    print(f"URL: {result.url}")
    print(f"尺寸: {result.width}x{result.height}")
    print(f"来源: {result.source}")  # "javdb"
```

**特性:**
- 从搜索页面提取video_id
- 使用 jdbstatic.com CDN
- 图片尺寸验证（>300x300）
- 即使验证失败也返回URL（用于调试）

**辅助函数:**
```python
from backend.services.javdb_cover import build_cover_url_from_id

# 根据video_id构造封面URL
url = build_cover_url_from_id("WwynAe")
# "https://c0.jdbstatic.com/covers/ww/WwynAe.jpg"
```

---

### 3. JavLibrary 封面服务

```python
from backend.services.javlibrary_cover import (
    build_dmm_cover_from_code,
    build_dmm_cover_from_code_async,
    is_javlibrary_source,
    JavLibraryResult
)

# 方式1: 同步版本（快速，不验证）
url: str = build_dmm_cover_from_code("SNOS-002")
# "https://pics.dmm.co.jp/mono/movie/adult/snos002/snos002pl.jpg"

# 方式2: 异步版本（智能，带验证）
result: JavLibraryResult = await build_dmm_cover_from_code_async("ABF-296")

if result.validation_passed:
    print(f"URL: {result.url}")
    print(f"尺寸: {result.width}x{result.height}")
    print(f"格式: {result.format_description}")
    print(f"来源: {result.source}")  # "javlibrary"

# 检查数据源
metadata = {"provider": "javlibrary"}
if is_javlibrary_source(metadata, "ABF-296"):
    print("数据来自 JavLibrary")
```

**特性:**
- 智能URL构造（三种DMM格式）
  - 原始格式: `{code}/{code}pl.jpg`
  - 118前缀: `118{code}/118{code}pl.jpg`
  - h_086前缀: `h_086{code}/h_086{code}pl.jpg`
- 图片尺寸验证（>300x300）
- 基于番号模式的数据源推断
- 详细的验证结果

---

## 统一的返回格式

所有服务都使用 `NamedTuple` 返回结果：

```python
class CoverResult(NamedTuple):
    url: str          # 封面URL
    width: int        # 图片宽度（0表示未验证）
    height: int       # 图片高度（0表示未验证）
    source: str       # 数据源: "javbus" | "javdb" | "javlibrary"
```

JavLibrary 的异步版本使用扩展格式：

```python
class JavLibraryResult(NamedTuple):
    url: str                    # 封面URL
    width: int                  # 图片宽度
    height: int                 # 图片高度
    source: str                 # "javlibrary"
    format_description: str     # 使用的URL格式描述
    validation_passed: bool     # 是否通过尺寸验证
```

---

## 图片验证

所有服务都包含图片尺寸验证功能：

```python
async def validate_image_url(url: str, client: httpx.AsyncClient) -> Tuple[bool, str, Optional[Tuple[int, int]]]:
    """
    验证图片URL是否有效（尺寸 > 300x300）
    
    Returns:
        Tuple[bool, str, Optional[Tuple[int, int]]]:
        - 是否有效
        - 错误信息（如果无效）
        - 图片尺寸（如果有效）
    """
```

**最小尺寸要求:**
- 宽度: 300px
- 高度: 300px

---

## 使用示例

### 在路由中使用

```python
from backend.services.javbus_cover import fetch_javbus_cover
from backend.services.javdb_cover import fetch_javdb_cover_url
from backend.services.javlibrary_cover import build_dmm_cover_from_code

@router.get("/cover")
async def get_cover(code: str, source: str = "javbus"):
    if source == "javbus":
        result = await fetch_javbus_cover(code)
        return {"url": result.url if result else None}
    
    elif source == "javdb":
        url = await fetch_javdb_cover_url(code)
        return {"url": url}
    
    elif source == "javlibrary":
        url = build_dmm_cover_from_code(code)
        return {"url": url}
    
    return {"error": "invalid_source"}
```

### 多源回退策略

```python
async def get_best_cover(code: str) -> Optional[str]:
    """尝试多个数据源，返回第一个成功的"""
    
    # 1. 尝试 JavDB
    try:
        url = await fetch_javdb_cover_url(code)
        if url:
            return url
    except Exception as e:
        logger.warning(f"JavDB failed: {e}")
    
    # 2. 尝试 JavBus
    try:
        result = await fetch_javbus_cover(code)
        if result:
            return result.url
    except Exception as e:
        logger.warning(f"JavBus failed: {e}")
    
    # 3. 回退到 DMM 公式
    try:
        url = build_dmm_cover_from_code(code)
        if url:
            return url
    except Exception as e:
        logger.warning(f"DMM failed: {e}")
    
    return None
```

---

## 配置

相关配置在 `backend/config.py` 中：

```python
# JavBus 配置
JAVBUS_BASE_URL = "https://www.javbus.com"
JAVBUS_REQUEST_TIMEOUT = 30.0
JAVBUS_MIN_WIDTH = 400
JAVBUS_MIN_HEIGHT = 400
```

---

## 错误处理

所有服务都遵循统一的错误处理模式：

1. **返回 None/空字符串** - 表示未找到或失败
2. **记录警告日志** - 用于调试和监控
3. **不抛出异常** - 避免中断调用方的流程

```python
try:
    result = await fetch_javbus_cover(code)
    if result:
        # 成功
        process_cover(result.url)
    else:
        # 未找到，使用默认封面
        use_default_cover()
except Exception as e:
    # 不应该到达这里，但以防万一
    logger.error(f"Unexpected error: {e}")
    use_default_cover()
```

---

## 性能建议

1. **并发请求** - 使用 `asyncio.gather()` 同时尝试多个源
2. **超时设置** - 所有HTTP请求都有超时限制
3. **缓存结果** - 考虑缓存成功的封面URL
4. **重试机制** - 对于临时失败，可以实现重试逻辑

```python
import asyncio

async def get_all_covers(code: str):
    """并发获取所有可能的封面"""
    results = await asyncio.gather(
        fetch_javdb_cover_url(code),
        fetch_javbus_cover(code),
        return_exceptions=True
    )
    
    # 过滤成功的结果
    valid_results = [r for r in results if r and not isinstance(r, Exception)]
    return valid_results
```

---

## 日志级别

- `INFO` - 正常操作（找到封面、尝试不同方法）
- `WARNING` - 可恢复的错误（某个源失败）
- `ERROR` - 严重错误（所有方法都失败）
- `DEBUG` - 详细信息（URL构建、图片尺寸等）

---

## 测试

运行测试以验证服务：

```bash
# 单元测试
python -m pytest tests/test_cover_services.py

# 集成测试
python test_integrated_services.py

# 性能测试
python test_cover_optimization.py
```

---

## 维护者

如有问题或建议，请查看 `REFACTORING_SUMMARY.md` 了解最近的更改。
