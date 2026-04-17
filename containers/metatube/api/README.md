---
title: "JavGet API"
emoji: 🎬
colorFrom: gray
colorTo: indigo
sdk: docker
app_port: 7860
pinned: false
license: mit
---


# JavGet API 后端服务

基于 FastAPI 构建的 BFF（Backend For Frontend）服务，专为 JavGet Flutter 应用提供高效的元数据搜索和封面图片处理服务。

  测试fastapi返回json数据：`https://metahub1-fastapi.hf.space/v1/movies/DOKS-653` 格式

  测试Metatube返回原始json：`https://metahub1-metatube1.hf.space/v1/movies/search?q=DASS-512&fallback=true` 格式
## 🎯 核心功能

### 1. 元数据搜索
- **统一搜索接口**：整合 MetaTube 元数据服务，提供番号搜索功能
- **多源聚合**：自动聚合来自 JavDB、JavBus、DMM 等多个数据源的信息
- **智能匹配**：番号标准化处理，支持多种输入格式

### 2. 封面获取与处理
- **多源封面获取**：
  - JavDB：从 jdbstatic.com CDN 获取封面
  - JavBus：从详情页抓取高质量封面
  - DMM：支持传统封面和 AWS 数字封面两种格式
- **智能选择**：自动选择尺寸最大、质量最优的封面
- **ROI 裁剪**：自动裁剪封面右侧 53% 作为列表缩略图

### 3. 封面生成与存储
- **本地存储**：生成并存储 list（缩略图）和 detail（完整封面）两个版本
- **去重机制**：同一番号只下载一次，所有设备复用
- **智能压缩**：list 封面 JPEG q=75，detail 封面 JPEG q=85

### 4. 缓存系统
- **多层缓存**：内存缓存 + 可选 Redis 缓存
- **TTL 管理**：正常结果 24 小时，失败结果 5 分钟
- **并发去重**：Singleflight 机制防止重复请求

### 5. 最优封面选择 🆕
- **智能选择**：从所有数据源中提取 `cover_url`，自动选择分辨率最高的封面
- **可访问性检查**：过滤被拦截或无效的 URL
- **分辨率验证**：确保封面分辨率 ≥ 400x400
- **并发处理**：并行检查所有候选 URL，提高效率

### 6. 演员名称映射 🆕
- **自动映射**：将日文演员名映射为常用中文名
- **智能选择**：从多个数据源中选择最长的演员列表
- **CSV 字典**：使用 `data/actor_alias.csv` 维护映射关系
- **保留原名**：在 `actors_original` 字段中保留原始日文名

## 🏗️ 技术架构

### 目录结构
```
fastapi/
├── app/
│   ├── main.py              # FastAPI 应用入口
│   ├── config.py            # 配置管理
│   ├── routers/
│   │   ├── search.py        # 基础搜索路由
│   │   ├── enhanced_search.py  # 增强搜索路由 + BFF 封面生成
│   │   └── covers_router.py # 封面静态资源路由
│   └── services/
│       ├── metatube_client.py      # MetaTube API 客户端
│       ├── javdb_cover.py          # JavDB 封面获取
│       ├── javbus_cover.py         # JavBus 封面获取
│       ├── dmm_cover.py            # DMM 封面获取（传统 + AWS）
│       ├── cover_processor.py      # 封面图片处理（ROI/压缩）
│       ├── cover_storage.py        # 封面存储管理
│       ├── immediate_cover_downloader.py  # 立即下载器（带优先级）
│       ├── best_cover_selector.py  # 🆕 最优封面选择器
│       ├── actor_mapper.py         # 🆕 演员名称映射器
│       ├── cache_service.py        # 缓存服务
│       ├── search_aggregator.py    # 搜索结果聚合
│       ├── metadata_normalizer.py  # 元数据标准化
│       └── magnet_parser.py        # 磁力链接解析
├── data/
│   └── actor_alias.csv      # 🆕 演员名称映射字典
├── scripts/
│   └── verify_deployment.sh # 部署验证脚本
├── requirements.txt          # Python 依赖
└── Dockerfile               # Docker 构建文件
```

### 核心技术栈
| 技术 | 用途 |
|------|------|
| **FastAPI** | 高性能异步 Web 框架 |
| **httpx** | 异步 HTTP 客户端 |
| **Pillow** | 图片处理（ROI 裁剪、压缩） |
| **BeautifulSoup4** | HTML 解析（JavDB/JavBus 页面抓取） |
| **Redis**（可选） | 分布式缓存 |

## 📡 API 接口

### 搜索接口

#### `GET /v1/search?code={code}`
基础搜索接口，返回标准化元数据和所有可用封面选项。

**响应示例：**
```json
{
  "code": "DASS-512",
  "title": "...",
  "release_date": "2024-10-18",
  "cover_url": "https://...",
  "cover_source": "javdb",
  "available_covers": {
    "javdb": { "url": "...", "available": true },
    "javbus": { "url": "...", "available": true },
    "dmm_from_javlibrary": { "url": "...", "available": true }
  },
  "found": true,
  "api_version": "1.2.0-all-covers"
}
```

#### `GET /v1/enhanced_search?code={code}`
增强搜索接口，整合多源数据并自动选择最佳封面。

#### `GET /v1/movies/{code}`
带封面生成的电影信息接口（BFF 核心接口）。

**特性：**
- 自动生成并存储 list/detail 封面
- 使用缓存和并发去重
- 支持 `force_refresh=true` 强制刷新

**响应示例：**
```json
{
  "code": "DASS-512",
  "title": "...",
  "actors": ["田中柠檬", "枫花恋"],
  "actors_original": ["田中レモン", "楓カレン"],
  "bestcover": {
    "url": "https://www.javbus.com/pics/cover/bwz8_b.jpg",
    "width": 800,
    "height": 1200,
    "resolution": "800x1200"
  },
  "cover_id": "abc123def456gh78",
  "cover": {
    "list_url": "/v1/covers/abc123def456gh78?type=list",
    "detail_url": "/v1/covers/abc123def456gh78?type=detail"
  },
  "platform_urls": {
    "javdb_url": "https://...",
    "javbus_url": "https://...",
    "dmm_url": "https://..."
  }
}
```

### 封面接口

#### `GET /v1/covers/{cover_id}?type={list|detail}`
获取已生成的封面图片。

| 参数 | 说明 |
|------|------|
| `cover_id` | 封面唯一标识（16位 base32） |
| `type` | `list`（缩略图 300px）或 `detail`（完整封面） |

**响应：** JPEG 图片文件

#### `GET /v1/covers/{cover_id}/info`
获取封面元信息（文件大小、修改时间等）。

#### `GET /v1/covers/{cover_id}/exists`
检查封面是否存在。

### 测试接口 🆕

#### `GET /test_best_cover?code={code}`
测试最优封面选择功能。

**响应示例：**
```json
{
  "test_type": "best_cover_selection",
  "code": "CAWD-924",
  "extracted_urls": ["https://...", "https://..."],
  "url_count": 3,
  "best_cover": {
    "url": "https://...",
    "width": 800,
    "height": 1200,
    "pixels": 960000
  },
  "success": true
}
```

#### `GET /test_actor_mapping`
测试演员名称映射功能。

**响应示例：**
```json
{
  "test_type": "actor_mapping",
  "selected_actors": ["田中レモン", "楓カレン"],
  "mapped_actors": ["田中柠檬", "枫花恋"],
  "mapping_count": 2,
  "success": true
}
```

### 其他接口

#### `GET /health`
健康检查接口。

#### `GET /`
服务信息接口，返回版本和功能列表。

## 🔧 配置项

### 环境变量

| 变量名 | 默认值 | 说明 |
|--------|--------|------|
| `METATUBE_BASE` | `https://metahub1-metatube1.hf.space` | MetaTube 服务地址 |
| `CONNECT_TIMEOUT` | `30` | 连接超时（秒） |
| `READ_TIMEOUT` | `60` | 读取超时（秒） |
| `JAVBUS_BASE_URL` | `https://www.javbus.com/` | JavBus 基础 URL |
| `JAVBUS_MIN_WIDTH` | `400` | JavBus 封面最小宽度 |
| `JAVBUS_MIN_HEIGHT` | `400` | JavBus 封面最小高度 |
| `JAVBUS_REQUEST_TIMEOUT` | `8` | JavBus 请求超时（秒） |
| `COVER_STORAGE_DIR` | `../covers` | 封面存储目录 |
| `LIST_COVER_WIDTH` | `300` | 列表封面宽度 |
| `LIST_COVER_QUALITY` | `75` | 列表封面 JPEG 质量 |
| `DETAIL_COVER_QUALITY` | `85` | 详情封面 JPEG 质量 |
| `REDIS_URL` | `` | Redis 连接地址（可选） |
| `CACHE_TTL_SECONDS` | `86400` | 缓存 TTL（24小时） |
| `NEGATIVE_CACHE_TTL_SECONDS` | `300` | 失败缓存 TTL（5分钟） |

## 🚀 部署

### 本地开发

```bash
# 安装依赖
pip install -r requirements.txt

# 启动开发服务器
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

### Docker 部署

```bash
# 构建镜像
docker build -t javget-api .

# 运行容器
docker run -d \
  -p 8000:8000 \
  -v /data/covers:/data/covers \
  -e COVER_STORAGE_DIR=/data/covers \
  javget-api
```

## 📐 技术原理

### 封面处理流程

```
原始封面 URL
     ↓
多源并行获取 (JavDB, JavBus, DMM)
     ↓
图片尺寸验证 (> 300x300)
     ↓
选择最佳封面 (按像素面积排序)
     ↓
┌─────────────────────────────────────┐
│  生成 cover_id                       │
│  base32(sha1(code + url))[:16]      │
└─────────────────────────────────────┘
     ↓
┌────────────────┬────────────────────┐
│  list 封面     │  detail 封面        │
│  ROI 右侧 53%  │  完整封面            │
│  宽度 300px    │  原尺寸              │
│  JPEG q=75    │  JPEG q=85          │
└────────────────┴────────────────────┘
     ↓
存储到 COVER_STORAGE_DIR/{cover_id}/
```

### 缓存策略

```
请求 /v1/movies/{code}
     ↓
┌─────────────────────────────────────┐
│  1. 检查 Redis 缓存（如启用）         │
│  2. 检查内存缓存                      │
│  3. Singleflight 并发去重            │
└─────────────────────────────────────┘
     ↓ 缓存未命中
┌─────────────────────────────────────┐
│  实际请求 MetaTube + 封面源           │
│  结果写入双层缓存                     │
└─────────────────────────────────────┘
```

### DMM 封面 URL 构造

支持五种前缀格式，按顺序尝试：

1. 原始格式：`{code}`
2. 1前缀：`1{code}`
3. 118前缀：`118{code}`
4. h_086前缀：`h_086{code}`
5. h_139前缀：`h_139{code}`

**传统封面：**
```
https://pics.dmm.co.jp/mono/movie/adult/{code}/{code}pl.jpg
```

**AWS 数字封面：**
```
https://awsimgsrc.dmm.co.jp/pics_dig/digital/video/{code}/{code}pl.jpg
```

### 立即下载器优先级

封面下载按以下优先级尝试：

| 优先级 | 数据源 | 说明 |
|--------|--------|------|
| 1 | DMM | 包括传统封面和 AWS 数字封面 |
| 2 | JavBus | 需要 Referer 头 |
| 3 | 其他 | JavDB 等 |

- 失败源短期缓存 10 分钟，避免重复尝试
- 支持自动 fallback 到下一优先级

## 📝 开发说明

### 添加新的封面源

1. 在 `app/services/` 下创建新模块，如 `new_source_cover.py`
2. 实现 `fetch_xxx_cover(code: str)` 异步函数
3. 在 `enhanced_search.py` 的 `enhance_with_cover_sources()` 中添加调用
4. 在 `immediate_cover_downloader.py` 中配置优先级

### 调试模式

设置环境变量启用详细日志：

```bash
export DEBUG_METADATA=1
```

## 📄 许可证

MIT License
