import logging
from contextlib import asynccontextmanager
from html import escape

from fastapi import Depends, FastAPI, Form, Request
from fastapi.responses import HTMLResponse

from api.updates import router as updates_router
from core.security import require_service_api_key, validate_service_api_key
from db.models import Base
from db.session import engine

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用生命周期管理"""
    logger.info("Starting up FastAPI application...")

    # 显示数据库连接信息（隐藏密码）
    from core.config import get_settings

    settings = get_settings()
    db_url = settings.async_database_url
    safe_url = db_url.split("@")[-1] if "@" in db_url else db_url
    logger.info("Connecting to database: ...@%s", safe_url)
    logger.info(
        "Service API key protection is %s",
        "enabled" if settings.SERVICE_API_KEY else "disabled",
    )

    max_retries = 3
    retry_delay = 2

    for attempt in range(max_retries):
        try:
            if settings.AUTO_CREATE_TABLES:
                async with engine.begin() as conn:
                    await conn.run_sync(Base.metadata.create_all)
                logger.info("Database tables created/verified successfully")
            else:
                logger.info(
                    "AUTO_CREATE_TABLES is disabled; skipping Base.metadata.create_all"
                )
            break
        except Exception as e:
            if attempt < max_retries - 1:
                logger.warning(
                    "Database connection attempt %s/%s failed: %s: %s. Retrying in %s seconds...",
                    attempt + 1,
                    max_retries,
                    type(e).__name__,
                    str(e),
                    retry_delay,
                )
                import asyncio

                await asyncio.sleep(retry_delay)
            else:
                logger.error(
                    "Database connection failed after %s attempts: %s: %s",
                    max_retries,
                    type(e).__name__,
                    str(e),
                )
                logger.error("Please check your DATABASE_URL environment variable")
                logger.error("Make sure the connection string format is correct")
                raise

    yield
    logger.info("Shutting down FastAPI application...")
    await engine.dispose()


app = FastAPI(
    title="JavDB Update Checker API",
    description="被 n8n、Telegram Bot 或定时器调用的业务执行引擎",
    version="1.1.0",
    lifespan=lifespan,
)

# 注册路由
app.include_router(updates_router, prefix="/api", tags=["updates"])


def render_force_page(api_key_prefill: str, fetch_limit: int, auth_enabled: bool) -> HTMLResponse:
    api_key_section = ""
    if auth_enabled:
        api_key_section = f"""
        <label for="api_key">API Key</label>
        <input
          id="api_key"
          name="api_key"
          type="password"
          value="{escape(api_key_prefill, quote=True)}"
          placeholder="填写 SERVICE_API_KEY"
        />
        <p class="hint">已启用接口鉴权。也可以直接使用 <code>X-API-Key</code> 请求头调用 POST /run/force/execute。</p>
        """

    html = f"""
    <!doctype html>
    <html lang="zh-CN">
      <head>
        <meta charset="utf-8" />
        <title>Force Run</title>
        <style>
          body {{ font-family: Arial, sans-serif; background: #f5f7fb; color: #1f2937; padding: 40px 20px; }}
          .card {{ max-width: 560px; margin: 0 auto; background: #fff; border-radius: 16px; padding: 24px; box-shadow: 0 14px 40px rgba(15, 23, 42, 0.12); }}
          h1 {{ margin-top: 0; }}
          p {{ line-height: 1.6; }}
          label {{ display: block; margin-top: 16px; margin-bottom: 8px; font-weight: 600; }}
          input {{ width: 100%; padding: 12px; border: 1px solid #d1d5db; border-radius: 10px; box-sizing: border-box; }}
          button {{ margin-top: 20px; width: 100%; border: 0; border-radius: 10px; padding: 12px 16px; background: #111827; color: #fff; font-size: 16px; cursor: pointer; }}
          code {{ background: #eef2ff; padding: 2px 6px; border-radius: 6px; }}
          .hint {{ color: #4b5563; font-size: 14px; }}
        </style>
      </head>
      <body>
        <div class="card">
          <h1>立即执行采集</h1>
          <p>这个操作会按当前配置抓取最新影片，并根据结果决定是否发送邮件。</p>
          <p>默认抓取上限：<code>{fetch_limit}</code></p>
          <form method="post" action="/run/force/execute">
            {api_key_section}
            <button type="submit">开始执行</button>
          </form>
        </div>
      </body>
    </html>
    """
    return HTMLResponse(content=html)


def render_force_result(task_id: int, count: int, email_sent: bool) -> HTMLResponse:
    status_text = "邮件已发送" if email_sent else "未发送邮件（无新数据）"
    status_color = "#166534" if email_sent else "#92400e"
    html = f"""
    <!doctype html>
    <html lang="zh-CN">
      <head>
        <meta charset="utf-8" />
        <title>Force Run Result</title>
        <style>
          body {{ font-family: Arial, sans-serif; background: #f5f7fb; color: #1f2937; padding: 40px 20px; }}
          .card {{ max-width: 560px; margin: 0 auto; background: #fff; border-radius: 16px; padding: 24px; box-shadow: 0 14px 40px rgba(15, 23, 42, 0.12); }}
          h1 {{ margin-top: 0; color: {status_color}; }}
          p {{ line-height: 1.6; }}
          code {{ background: #eef2ff; padding: 2px 6px; border-radius: 6px; }}
          a {{ color: #1d4ed8; }}
        </style>
      </head>
      <body>
        <div class="card">
          <h1>{escape(status_text)}</h1>
          <p>task_id: <code>{task_id}</code></p>
          <p>本次新增影片数: <code>{count}</code></p>
          <p><a href="/run/force">返回强制执行页面</a></p>
        </div>
      </body>
    </html>
    """
    return HTMLResponse(content=html)


@app.get("/")
async def root():
    """根路径状态页"""
    from core.config import get_settings

    settings = get_settings()
    return {
        "service": "javdb-update-checker",
        "status": "ok",
        "auth_enabled": bool(settings.SERVICE_API_KEY),
        "manual_force_path": "/run/force",
        "api_endpoints": {
            "check_updates": "POST /api/check-updates",
            "fetch_telegram": "POST /api/fetch/telegram",
            "run_scheduler": "GET|POST /run",
            "run_force_execute": "POST /run/force/execute",
        },
    }


@app.get("/health")
async def health_check():
    """健康检查接口"""
    return {"status": "ok"}


@app.get("/ping")
async def ping():
    """保活接口 - UptimeRobot 定时访问"""
    return {"status": "ok"}


@app.get("/run")
@app.post("/run")
async def run_scheduler(_: None = Depends(require_service_api_key)):
    """
    核心执行接口 - 判断是否该发送邮件并执行

    支持 GET 和 POST，适合被定时器或工作流直接调用。
    """
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from services.scheduler import SchedulerService

    scheduler = SchedulerService()

    should_send, task_id, next_send_time = await scheduler.should_send_now()
    now_jst = datetime.now(ZoneInfo("Asia/Tokyo"))

    if should_send and task_id:
        success = await scheduler.execute_send(task_id)
        return {
            "action": "sent",
            "task_id": task_id,
            "success": success,
            "now_jst": now_jst.isoformat(),
            "next_send_time": next_send_time.isoformat(),
        }

    return {
        "action": "skipped",
        "reason": "not_due" if not should_send else "no_pending_task",
        "now_jst": now_jst.isoformat(),
        "next_send_time": next_send_time.isoformat() if next_send_time else None,
    }


@app.get("/run/force")
async def run_force_page(request: Request):
    """
    强制执行页面 - 显示确认界面
    """
    from core.config import get_settings

    settings = get_settings()
    return render_force_page(
        api_key_prefill=request.query_params.get("api_key", ""),
        fetch_limit=settings.FETCH_LIMIT,
        auth_enabled=bool(settings.SERVICE_API_KEY),
    )


@app.post("/run/force/execute")
async def run_force_execute(
    request: Request,
    api_key: str | None = Form(default=None),
):
    """
    实际执行采集并发送
    """
    from core.config import get_settings
    from db.session import async_session_factory
    from services.update_service import UpdateService

    settings = get_settings()
    validate_service_api_key(request.headers.get("X-API-Key") or api_key)

    async with async_session_factory() as session:
        service = UpdateService(session)
        result = await service.run(
            limit=settings.FETCH_LIMIT,
            dry_run=False,
            send_email=True,
        )

    return render_force_result(
        task_id=result["task_id"],
        count=result["new_movies_count"],
        email_sent=result["email_sent"],
    )
