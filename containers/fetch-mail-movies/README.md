# JavDB 影片更新自动采集与邮件通知系统

追踪 JavDB 收藏演员的新片发布，并发送邮件通知。支持 n8n 工作流集成。

---

## 文件结构

```
n8n_fetchlatest/
├── main.py                      FastAPI 应用入口，注册路由，启动服务
├── init_db.sql                  数据库建表 SQL（首次部署执行一次）
├── migrations/                  数据库增量迁移（已有表结构则跳过）
│   ├── add_page_num.sql         pushed_movies.page_num 字段
│   ├── add_actor_rotation_tables.sql Telegram 轮转采集相关新表
│   ├── add_temp_pad.sql         暂存区表（邮件发送失败恢复用）
│   └── add_urlid_index.sql      urlid 索引
├── requirements.txt             Python 依赖
├── Dockerfile                   镜像构建
│
├── api/
│   └── updates.py               POST /api/check-updates — n8n 集成入口
│
├── core/
│   └── config.py               pydantic Settings，所有环境变量在此定义
│
├── db/
│   ├── models/                  SQLAlchemy ORM 模型
│   │   ├── base.py             DeclarativeBase
│   │   ├── actor_fetch_state.py actor_fetch_state 表（演员最新推送状态）
│   │   ├── favorite_actor.py   favorite_actors 表（追踪的演员）
│   │   ├── pushed_movie.py     pushed_movies 表（已采集影片）
│   │   ├── task_actor_draw.py  task_actor_draws 表（任务抽样记录）
│   │   ├── task_run.py         task_runs 表（任务记录）
│   │   └── temp_pad.py         temp_pad 表（邮件失败暂存）
│   └── session.py              异步 SQLAlchemy engine + session factory
│
├── parsers/
│   └── javdb_parser.py         BeautifulSoup HTML 解析（纯函数，无网络依赖）
│
├── repos/                      数据访问层（Repository 模式）
│   ├── actor_fetch_state_repo.py  读写 actor_fetch_state 表
│   ├── favorite_repo.py         读写 favorite_actors 表
│   ├── pushed_repo.py           读写 pushed_movies 表，含去重逻辑
│   ├── task_actor_draw_repo.py  读写 task_actor_draws 表
│   ├── task_run_repo.py         读写 task_runs 表
│   └── temp_pad_repo.py         读写 temp_pad 暂存区
│
├── schemas/
│   ├── check_updates.py        POST /api/check-updates 的请求/响应模型
│   └── movie.py                 MovieCandidate（爬虫产出）+ MovieResponse（API 返回）
│
├── services/                    业务逻辑层
│   ├── providers/               数据源抽象
│   │   ├── base.py             Provider 抽象基类
│   │   └── javdb.py             JavDB HTTP 调度（委托 parser）
│   ├── scraping_coordinator.py  演员循环 + 去重缓存 + 智能分页 + magnet 并发获取
│   ├── magnet_fetcher.py        并发磁力获取（HTTP + CF检测）
│   ├── telegram_rotation_service.py Telegram /fetch 专用轮转采集
│   ├── update_service.py         编排层：任务创建 → 采集 → 写库 → 触发邮件
│   ├── email_builder.py          PushedMovie → 邮件数据 dict + HTML 生成
│   ├── email_service.py          SMTP / Resend API 发送
│   └── scheduler.py              锚点时间调度判断（决定是否该发邮件）
│
└── utils/
    ├── date_utils.py            统一日期解析（parse_date）
    ├── image_utils.py           封面下载 + cover 模式裁切为 JPEG
    └── html_templates.py        邮件 HTML 模板
```

---

## 架构分层

```
n8n / 定时器 / 手动访问
    │
    ▼
POST /api/check-updates          api/updates.py
    │
    ▼
UpdateService.run()              services/update_service.py   ← 编排层
    │
    ├── 创建 task_id（TaskRunRepo）
    ├── 检查暂存区（TempPadRepo）
    ├── 加载演员列表（FavoriteRepo）
    │
    ▼
ScraperCoordinator.run()         services/scraping_coordinator.py  ← 协调层
    │
    ├── JavDBProvider             services/providers/javdb.py     ← HTTP 调度
    │       │
    │       └── JavDBParser      parsers/javdb_parser.py           ← HTML 解析
    │
    ├── MagnetFetcher             services/magnet_fetcher.py        ← 并发磁力
    │       └── JavDBParser      parsers/javdb_parser.py
    │
    ├── PushedRepo               repos/pushed_repo.py              ← 去重写库
    │
    ▼
EmailService.send_task_email()  services/email_service.py
    │
    ├── EmailBuilder.build_html() utils/html_templates.py
    └── 封面并发下载（asyncio.to_thread）
```

---

## 快速启动

### 1. 配置环境变量

```bash
# 创建 API 服务配置
cat > .env << 'EOF'
# 数据库（Supabase PostgreSQL 或本地 Postgres）
DATABASE_URL=postgresql+asyncpg://postgres.xxxxx:password@aws-0-ap-northeast-1.pooler.supabase.com:6543/postgres

# 调试（生产环境设为 false）
DEBUG=false
AUTO_CREATE_TABLES=true
SERVICE_API_KEY=replace-with-a-random-secret

# 发送模式：FASTAPI=直接发邮件，N8N=调用 webhook
SEND_MODE=FASTAPI

# Resend 邮件（推荐，比 SMTP 稳定）
RESEND_API_KEY=re_xxxxxxxxxxxxx
EMAIL_FROM=onboarding@resend.dev
MAIL_TO=your@email.com

# SMTP 备用（二选一，Resend 优先）
SMTP_HOST=smtp.gmail.com
SMTP_PORT=465
SMTP_USER=your@email.com
SMTP_PASS=your-app-password
SMTP_FROM=your@email.com
SMTP_USE_SSL=true

# 调度（JST 时区）
SCHEDULE_HOUR=20
SCHEDULE_MINUTE=30
SCHEDULE_INTERVAL_DAYS=3

# 采集
FETCH_LIMIT=15
MAX_PAGES=3

# PostgreSQL 连接池
DB_POOL_RECYCLE_SECONDS=300
DB_POOL_TIMEOUT_SECONDS=60
DB_POOL_SIZE=5
DB_MAX_OVERFLOW=10
DB_COMMAND_TIMEOUT_SECONDS=120

# 反爬（选填，有 Cookie 可降低被拦概率）
JAVDB_COOKIE=over18=1
EOF

# 创建 Telegram Bot 最小配置
cat > .env.bot << 'EOF'
TELEGRAM_BOT_TOKEN=123456789:telegram-bot-token
API_BASE=http://api:7862
SERVICE_API_KEY=replace-with-the-same-random-secret
EOF
```

### 2. 初始化数据库

```sql
-- 用 Supabase Dashboard SQL Editor 或 psql 执行
-- 只执行一次，已有的表会跳过

CREATE TABLE IF NOT EXISTS favorite_actors (
    id BIGSERIAL PRIMARY KEY,
    actor TEXT UNIQUE NOT NULL,
    urlid TEXT UNIQUE NOT NULL,
    created_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE IF NOT EXISTS pushed_movies (
    id BIGSERIAL PRIMARY KEY,
    code TEXT UNIQUE NOT NULL,
    actor TEXT, urlid TEXT, title TEXT,
    homepage TEXT, magnet TEXT, cover_url TEXT,
    release_date DATE, source TEXT,
    task_id BIGINT NOT NULL,
    pushed_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE IF NOT EXISTS task_runs (
    id BIGSERIAL PRIMARY KEY,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    emailed_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS actor_fetch_state (
    urlid TEXT PRIMARY KEY,
    actor TEXT NOT NULL,
    last_sent_code TEXT,
    last_sent_release_date DATE,
    last_selected_task_id BIGINT,
    last_checked_at TIMESTAMPTZ,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS task_actor_draws (
    id BIGSERIAL PRIMARY KEY,
    task_id BIGINT NOT NULL,
    urlid TEXT NOT NULL,
    actor TEXT NOT NULL,
    pick_type TEXT NOT NULL,
    pick_order BIGINT NOT NULL,
    status TEXT NOT NULL DEFAULT 'selected',
    movie_code TEXT,
    movie_release_date DATE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- 索引
CREATE INDEX IF NOT EXISTS idx_pushed_movies_code ON pushed_movies(code);
CREATE INDEX IF NOT EXISTS idx_pushed_movies_task_id ON pushed_movies(task_id);
CREATE INDEX IF NOT EXISTS idx_pushed_movies_urlid ON pushed_movies(urlid);
CREATE INDEX IF NOT EXISTS idx_pushed_movies_pushed_at ON pushed_movies(pushed_at DESC);
CREATE INDEX IF NOT EXISTS idx_actor_fetch_state_last_selected_task_id ON actor_fetch_state(last_selected_task_id);
CREATE INDEX IF NOT EXISTS idx_task_actor_draws_task_id ON task_actor_draws(task_id);
CREATE INDEX IF NOT EXISTS idx_task_actor_draws_urlid ON task_actor_draws(urlid);
CREATE INDEX IF NOT EXISTS idx_task_actor_draws_task_pick_type ON task_actor_draws(task_id, pick_type);
```

### 3. 添加演员

```sql
-- 演员页URL中的 urlid，即 https://javdb.com/actors/abc123 → urlid = abc123
INSERT INTO favorite_actors (actor, urlid) VALUES
  ('希島あいり', 'wK0z'),
  ('三上悠亜', 'wK0y');
```

### 4. 启动 Docker

```bash
# 推荐：从项目根目录统一编排启动
cd /home/ubuntu/docker
docker compose up -d api tg-bot

# 查看日志
docker compose logs -f api

# 测试接口
curl http://localhost:7862/ping
```

---

## 接口说明

### POST /api/check-updates

n8n 或外部调用的主入口。

默认建议带上请求头：`X-API-Key: <SERVICE_API_KEY>`。未配置 `SERVICE_API_KEY` 时接口仍可访问，但生产环境不建议这样运行。

**参数：**
```json
{
  "limit": 15,          // 最多采集多少部（默认50，上限500）
  "dry_run": false,     // true=只采集不写库不发邮件（测试用）
  "send_email": true,   // 是否发送邮件
  "force_email": false  // true=忽略已发送标记强制重发
}
```

**响应：**
```json
{
  "task_id": 42,
  "new_movies_count": 3,
  "movies": [
    {
      "code": "SSIS-123",
      "title": "标题",
      "actor": "演员名",
      "urlid": "abc123",
      "magnet": "magnet:?xt=urn:...",
      "cover_url": "https://...",
      "homepage": "https://javdb.com/...",
      "release_date": "2025-01-15",
      "source": "javdb"
    }
  ],
  "email_sent": true
}
```

### GET /run

定时调度入口，由外部定时器（n8n、cron）访问，判断是否到发送时间。

支持 `POST /run`，并建议同样带上 `X-API-Key` 请求头。

### GET /run/force

手动确认页面。页面会渲染一个真正的 `POST` 表单，不再依赖缺失的模板文件。

### POST /run/force/execute

手动立即执行：采集最新影片 + 发送邮件，忽略调度时间。

如果启用了 `SERVICE_API_KEY`，可以通过表单输入，或在请求头中传 `X-API-Key`。

### POST /api/fetch/telegram

Telegram Bot 专用入口。默认按 15 条执行，逻辑如下：

- 每次任务先从 `favorite_actors` 中随机抽演员
- 排除上一任务抽中过的 primary 演员
- 每个演员只看第 1 页中“最新一部有磁链”的影片
- 如果该影片和该演员上次已推送影片相同，则判定该演员本期暂无更新
- 有缺额时，只从本次已经命中新片的演员里随机补采同页下一部

`GET /api/fetch/telegram` 仍保留为兼容模式，但建议尽快迁移到 `POST`。

### GET /health

健康检查。

---

## n8n 集成

在 n8n 中创建 HTTP Request 节点：

```
Method: POST
URL: http://api:7862/api/check-updates
Authentication: Header Auth
Header Name: X-API-Key
Header Value: {{ $env.SERVICE_API_KEY }}

Body (JSON):
{
  "limit": 15,
  "send_email": true,
  "dry_run": false
}
```

定时触发建议每 6-12 小时一次，系统内部会自动判断距离上次发送是否达到 `SCHEDULE_INTERVAL_DAYS`。

如果 Telegram 命令入口改由 n8n 工作流负责，则不要再同时启动 `tg-bot` 容器并复用同一个 bot token；否则 Telegram 更新会被两个消费者竞争。

---

## 关键设计

### 智能分页

每个演员在数据库中记录了 `page_num`（上次采集到第几页）。下次运行时：
- 抓取该演员第1页的第一个影片番号
- 如果该番号在数据库中已存在 → 无新片，从 `page_num` 继续
- 如果不存在 → 有新片，从第1页重新开始

### 去重机制

`pushed_movies.code` 是唯一键。写入时用 `INSERT ... ON CONFLICT DO NOTHING`，保证幂等。

### Telegram 轮转采集

Telegram `/fetch` 不再走旧的“智能翻页补历史片”逻辑，而是使用两张新表：

- `task_actor_draws`：记录每个 task 随机抽中的演员、抽样类型（primary / supplement）和最终结果
- `actor_fetch_state`：记录每个演员上次真正推送给 Telegram 的最新影片

这样可以保证：

- task2 不会抽到 task1 的 primary 演员
- task3 即便又抽到 task1 的演员，如果最新片还是旧的那部，也会判定为“暂无更新”
- 缺额补位只从本次已命中新片的演员里补，不会退化成翻旧页补老片

### 邮件失败恢复

邮件发送失败时，采集的数据会存入 `temp_pad` 表。下次触发时优先发送暂存区，发送成功后清空。

---

## 扩展新数据源

实现 `providers/base.py` 中的 `Provider` 接口即可：

```python
from services.providers.base import Provider

class MyProvider(Provider):
    async def fetch_movies(self, actor: str, urlid: str, limit: int):
        # 返回 list[MovieCandidate]
        ...
```

然后在 `update_service.py` 的 `self.providers` 列表中加入实例即可。

---

## 数据表说明

本服务运行期间**不读写本地文件**，纯内存 + PostgreSQL 数据库。

### 涉及的表

| 表 | 操作 | 用途 |
|---|------|------|
| `favorite_actors` | **读** | 获取追踪的演员列表 |
| `pushed_movies` | **读写** | 查询已有影片（去重）+ 新影片写入 |
| `actor_fetch_state` | **读写** | 记录每个演员上次推送给 Telegram 的最新影片 |
| `task_actor_draws` | **读写** | 记录每次任务抽中的演员、结果和补位情况 |
| `task_runs` | **写** | 创建 task_id，邮件发送后记录 emailed_at |
| `temp_pad` | **读写**（仅失败时） | 邮件发送失败时暂存数据，故障恢复用 |

### 执行路径

```
1. task_runs     写入   → 创建新 task_id
2. favorite_actors  读取  → 获取演员列表
3. pushed_movies  查询  → 检查影片是否已存在（去重）
4. pushed_movies  写入   → 新影片入库
5. task_runs     更新   → 邮件发送后标记 emailed_at
6. temp_pad      写入   → 仅邮件失败时执行
```

---

## 管理数据库（Supabase Dashboard）

`favorite_actors` 和 `pushed_movies` 是 PostgreSQL 表，不是文件，不能当 CSV 编辑。管理方式如下：

### 通过 Supabase Table Editor（推荐）

Supabase 后台 → **Table Editor** → 选择对应表 → 直接可视化增删改查，跟 Excel 一样操作。

### 通过 Supabase SQL Editor

登录 [Supabase](https://supabase.com) → 你的项目 → **SQL Editor**：

```sql
-- 添加演员
INSERT INTO favorite_actors (actor, urlid) VALUES
  ('希島あいり', 'wK0z'),
  ('三上悠亜', 'wK0y');

-- 删除演员
DELETE FROM favorite_actors WHERE actor = '希島あいり';

-- 查看全部演员
SELECT * FROM favorite_actors;

-- 让某部影片下次重新推送（删除推送记录）
DELETE FROM pushed_movies WHERE code = 'SSIS-123';

-- 清空所有推送历史（重新开始）
TRUNCATE pushed_movies;

-- 查看最近推送的影片
SELECT code, actor, title, pushed_at FROM pushed_movies ORDER BY pushed_at DESC LIMIT 20;
```

---

## 注意事项

1. 遵守目标站点服务条款，合理设置 `MAX_PAGES` 和请求间隔
2. `JAVDB_COOKIE=over18=1` 可减少部分地区的 CF 拦截
3. 调度判断基于 JST（Asia/Tokyo）时区
4. 生产环境务必设置 `DEBUG=false`
