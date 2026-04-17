# Oh My Docker

个人服务器 Docker 服务集合，基于根目录 `docker compose` 统一管理多个自托管服务。

---

## 目录

- [架构概览](#架构概览)
- [服务列表](#服务列表)
  - [Metatube 元数据服务](#1-metatube-元数据服务)
  - [Metatube API 搜索接口](#2-metatube-api-搜索接口)
  - [JavDB 更新采集器](#3-javdb-更新采集器)
  - [Social Digest 社交媒体日报](#4-social-digest-社交媒体日报)
  - [RSSHub RSS 聚合](#5-rsshub-rss-聚合)
  - [Feishu Token 飞书 Token 缓存](#6-feishu-token-飞书-token-缓存)
  - [n8n 工作流自动化](#7-n8n-工作流自动化)
- [快速开始](#快速开始)
- [统一管理命令](#统一管理命令)

---

## 架构概览

```
┌─────────────────────────────────────────────────────────┐
│                    docker-compose.yml                    │
│              (include 统一编排所有服务)                    │
└─────────────────────────────────────────────────────────┘
                              │
        ┌─────────┬───────────┼───────────┬─────────┐
        ▼         ▼           ▼           ▼         ▼
   ┌─────────┐ ┌─────────┐ ┌─────────┐ ┌─────────┐ ┌─────────┐
   │metatube │ │metatube │ │  fetch  │ │ social  │ │ rsshub  │
   │  + api  │ │   -     │ │ -mail   │ │ -digest │ │         │
   │         │ │javdb    │ │ -movies │ │         │ │         │
   │         │ │updater  │ │         │ │         │ │         │
   └─────────┘ │ + tg-bot│ └─────────┘ └─────────┘ └─────────┘
              └─────────┘
                    │
              ┌─────────────┐
              │ feishu-token│  ← 飞书 API Token 缓存服务（供多个服务调用）
              │    n8n      │  ← 工作流自动化（调度 + 串联各服务）
              └─────────────┘
```

---

## 服务列表

---

### 1. Metatube 元数据服务

**目录**: `containers/metatube/metatube/`

**作用**: 元数据聚合引擎，通过 JavDB、JavBus、DMM、JavLibrary 等多个来源获取影片信息（标题、演员、封面、发行日期等）。

**技术栈**: Python + MetaTube

**端口**: `8080`（仅本地访问）

**关键文件**:
- `Dockerfile` — 镜像构建
- `docker-compose.yml` — 服务编排

**运行方式**:
通过根目录统一编排启动，`metatube-api` 会在 `metatube` 健康后自动启动。

---

### 2. Metatube API 搜索接口

**目录**: `containers/metatube/api/`

**作用**: 基于 FastAPI 的 BFF（Backend For Frontend）层，为 JavGet Flutter 应用提供：
- 番号搜索（整合多数据源）
- 封面获取与自动裁剪（JavDB / JavBus / DMM 多源优选）
- 演员名称映射（日文 → 中文）

**技术栈**: FastAPI + httpx + Pillow + BeautifulSoup4

**端口**: `7860`（仅本地访问）

**主要接口**:
| 接口 | 说明 |
|------|------|
| `GET /v1/search?code={code}` | 基础搜索 |
| `GET /v1/movies/{code}` | 获取影片信息 + 生成封面 |
| `GET /v1/covers/{cover_id}?type=list\|detail` | 获取封面图片 |
| `GET /health` | 健康检查 |

**运行方式**:
通过根目录统一编排启动，无需单独进入子目录。

**环境变量**:
| 变量 | 默认值 | 说明 |
|------|--------|------|
| `METATUBE_BASE` | — | MetaTube 服务地址 |
| `CONNECT_TIMEOUT` | `30` | 连接超时（秒） |
| `READ_TIMEOUT` | `60` | 读取超时（秒） |
| `TENCENT_TRANSLATE_SECRET_ID` | — | 腾讯翻译 SecretId（需环境变量注入） |
| `TENCENT_TRANSLATE_SECRET_KEY` | — | 腾讯翻译 SecretKey（需环境变量注入） |

---

### 3. JavDB 更新采集器

**目录**: `containers/fetch-mail-movies/`

**作用**: 追踪 JavDB 上收藏演员的新片发布，自动采集磁力链接，发送邮件通知。支持 n8n 工作流集成。

**技术栈**: Python 3.11 + FastAPI + PostgreSQL + SQLAlchemy 2.0 (async)

**端口**: `7862`（`javdb-updater` 容器）

**主要接口**:
| 接口 | 说明 |
|------|------|
| `POST /api/check-updates` | n8n 集成主入口，触发采集 + 邮件 |
| `GET /run` | 定时调度入口（由 n8n/cron 定时调用） |
| `POST /run/force/execute` | 手动立即执行（忽略调度时间） |
| `POST /api/fetch/telegram` | Telegram Bot 拉取最新影片 |
| `GET /health` | 健康检查 |

**核心流程**:
1. 读取 `favorite_actors` 表中的演员列表
2. 爬取 JavDB 各演员页面，采集新影片
3. 并发获取磁力链接
4. 去重写入 `pushed_movies` 表
5. 发送邮件通知（或触发 n8n webhook）

**智能分页**: 系统记录每个演员上次爬取到的页码，下次运行时快速判断是否有新片，避免重复请求。

**运行方式**:
通过根目录统一编排启动。服务会自动挂载 `volumes/fetch-mail-movies/data` 作为本地持久化目录，并暴露 `127.0.0.1:7862`。

**鉴权提示**:
如果在 `containers/fetch-mail-movies/.env` 中配置了 `SERVICE_API_KEY`，则 n8n、cron 和其他调用方都需要通过 `X-API-Key` 请求头访问执行类接口。

**Telegram Bot** (`javdb-tg-bot`):
- 独立容器，基于 `Dockerfile.bot` 构建
- 通过 Telegram Bot 推送通知
- 最小环境变量位于 `containers/fetch-mail-movies/.env.bot`
- 如果改用 n8n 的 `Telegram Trigger` 工作流接同一个 bot token，请停掉 `tg-bot`，避免两个消费者同时抢 Telegram 更新

---

### 4. Social Digest 社交媒体日报

**目录**: `containers/social-digest/`

**作用**: 多平台内容采集服务，当前支持微博，输出格式：
- Markdown 日报
- 飞书卡片（Feishu Card）
- HTML 邮件

**技术栈**: Python + FastAPI

**端口**: `8010`（仅本地访问）

**配置**: `volumes/social-digest/config/sources.yaml`

```yaml
sources:
  weibo:
    enabled: true
    accounts:
      数码闲聊站: "6048569942"
      # 钟文泽: "1906286443"
```

启用/停用博主只需编辑 YAML，无需重建镜像。

**主要接口**:
| 接口 | 说明 |
|------|------|
| `GET /health` | 健康检查 |
| `POST /run` | 触发日报生成与发送 |

**运行方式**:
通过根目录统一编排启动；`RSSHUB_HOST` 默认走内部服务名 `http://rsshub:1200`，不再依赖外部 IP。

---

### 5. RSSHub RSS 聚合

**目录**: `containers/rsshub/`

**作用**: 开源 RSS 聚合服务，将任意没有 RSS 的网站转换为 RSS 订阅源。

**技术栈**: Node.js（[diygod/rsshub](https://github.com/DIYgod/RSSHub) 镜像）

**端口**: `1200`（仅本地访问）

**环境文件**: `containers/rsshub/.env`

**运行方式**:
通过根目录统一编排启动。`containers/rsshub/.env` 中的环境变量会自动注入容器。

---

### 6. Feishu Token 飞书 Token 缓存

**目录**: `containers/feishu-token/`

**作用**: 飞书开放平台 Tenant Access Token 缓存服务。其他服务调用飞书 API 时，无需各自管理 Token 过期刷新逻辑，统一从该服务获取。

**技术栈**: Python + FastAPI + httpx

**端口**: `8000`（仅本地访问）

**主要接口**:
| 接口 | 说明 |
|------|------|
| `GET /token` | 获取当前缓存的飞书 Token（自动续期） |
| `GET /health` | 健康检查 |

**特性**:
- 缓存 + 自动刷新（剩余 < 30 分钟时自动刷新）
- 并发安全（asyncio.Lock 防击穿）
- 失败兜底（网络波动时返回旧 Token）
- 可选 API Key 鉴权

**运行方式**:
通过根目录统一编排启动，`containers/feishu-token/.env` 负责注入飞书凭据和服务鉴权参数。

---

### 7. n8n 工作流自动化

**目录**: `containers/n8n/`

**作用**: 无代码/低代码工作流自动化平台。可视化编排各服务之间的调度和串联，例如定时触发 JavDB 采集、发送飞书通知等。

**技术栈**: Node.js（[n8nio/n8n](https://github.com/n8n-io/n8n) 官方镜像）

**端口**: `5678`（Web UI，仅本地访问）

**访问**: http://localhost:5678

**认证配置**: 位于 `containers/n8n/.env`（**生产环境务必修改默认账号和加密密钥**）

> 可与 JavDB 更新采集器联动：n8n 定时触发 `POST /api/check-updates`，实现全自动化采集-通知流程。

---

## 快速开始

### 1. 克隆后进入项目目录

```bash
cd /home/ubuntu/docker
```

### 2. 初始化根目录环境变量

根目录 `.env` 目前用于提供统一的宿主机路径变量：

```bash
cp .env.example .env
# 默认保持 DOCKER_HOME=/home/ubuntu/docker 即可
```

### 3. 配置各服务的环境变量

按需复制并填写各服务的模板文件：

```bash
cp containers/n8n/.env.example containers/n8n/.env
cp containers/social-digest/.env.example containers/social-digest/.env
cp containers/feishu-token/.env.example containers/feishu-token/.env
cp containers/rsshub/.env.example containers/rsshub/.env
cp containers/fetch-mail-movies/.env.example containers/fetch-mail-movies/.env
cp containers/fetch-mail-movies/.env.bot.example containers/fetch-mail-movies/.env.bot
```

`fetch-mail-movies` 建议同时准备两份环境文件：`containers/fetch-mail-movies/.env` 负责数据库、邮件和服务鉴权，`containers/fetch-mail-movies/.env.bot` 只给 Telegram Bot 注入最小配置（可从对应的 `.example` 模板复制）。

### 4. 启动全部服务

```bash
docker compose up -d
```

### 4.1 服务器一键迁移并启动

如果服务器上还在使用旧版 n8n 数据目录（例如 `/home/ubuntu/n8n_data`），可以直接运行：

```bash
cd /home/ubuntu/docker
bash scripts/bootstrap_server.sh
```

这个脚本会自动完成以下动作：
- 停掉当前运行中的 `n8n` 容器
- 备份旧的 n8n 数据目录
- 把数据迁移到当前规范的 `volumes/n8n`
- 从旧 `config` 中同步 `N8N_ENCRYPTION_KEY`
- 自动停用 n8n 数据库里仍处于激活状态的 Telegram Trigger 工作流，避免和 `tg-bot` 抢同一个 bot token
- 用根目录 Compose 一次性拉起全部服务

备份默认会放到 `volumes/backups/n8n/<timestamp>/`。

### 5. 查看服务状态

```bash
docker compose ps
```

### 6. 查看统一服务清单

```bash
docker compose config --services
```

---

## 统一管理命令

```bash
# 启动全部服务
docker compose up -d

# 停止全部服务
docker compose down

# 查看状态
docker compose ps

# 查看某个服务日志
docker compose logs -f <service_name>

# 重启某个服务
docker compose restart <service_name>

# 进入某个服务容器
docker exec -it <container_name> /bin/bash

# 单独重建某个服务
docker compose up -d --build <service_name>
```

> 子目录里的 `docker-compose.yml` 现在主要作为根编排的被包含文件维护；日常启动、停止、日志查看，优先都从根目录执行。

---

## 环境文件约定

| 文件 | 作用 |
|------|------|
| `.env` | 根目录变量，当前主要是 `DOCKER_HOME` |
| `containers/n8n/.env` | n8n 登录、加密、Webhook，以及 `FETCH_MOVIES_*` 这类工作流级变量 |
| `containers/social-digest/.env` | LLM、飞书、邮件配置 |
| `containers/feishu-token/.env` | 飞书 app 凭据和服务 API key |
| `containers/fetch-mail-movies/.env` | 数据库、邮件、调度和 `SERVICE_API_KEY` |
| `containers/fetch-mail-movies/.env.bot` | Telegram Bot Token、内部 `API_BASE` 和 `SERVICE_API_KEY` |
| `containers/rsshub/.env` | RSSHub 路由相关环境变量（如微博 cookies） |

## 持久化目录

| 路径 | 用途 |
|------|------|
| `volumes/metatube/metatube_data` | MetaTube 主数据 |
| `volumes/metatube/covers` | MetaTube API 封面缓存 |
| `volumes/fetch-mail-movies/data` | JavDB 采集器本地数据目录 |
| `volumes/social-digest/config` | Social Digest 数据源配置 |
| `volumes/n8n` | n8n 工作流和数据库 |

`volumes/` 现在就是统一的运行数据根目录。像 RSSHub 这种当前无本地持久化数据的服务，只保留 `containers/rsshub/.env` 配置文件，不单独创建数据子目录。

---

## 服务端口汇总

| 服务 | 端口 | 访问地址 |
|------|------|----------|
| Metatube | `8080` | 仅本地 |
| Metatube API | `7860` | 仅本地 |
| JavDB Updater | `7862` | 仅本地 |
| Social Digest | `8010` | 仅本地 |
| RSSHub | `1200` | 仅本地 |
| Feishu Token | `8000` | 仅本地 |
| n8n | `5678` | 仅本地 |

所有服务均仅绑定 `127.0.0.1`，不暴露到公网，需通过 Nginx/Caddy 等反向代理对外提供服务。
