import logging
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, Request
from fastapi.templating import Jinja2Templates
from fastapi.responses import HTMLResponse
from api.v1.endpoints.updates import router as updates_router
from db.session import engine
from db.models import Base

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)

# 模板配置
templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))


@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用生命周期管理"""
    logger.info("Starting up FastAPI application...")
    
    # 显示数据库连接信息（隐藏密码）
    from core.config import get_settings
    settings = get_settings()
    db_url = settings.async_database_url
    # 隐藏密码
    safe_url = db_url.split('@')[-1] if '@' in db_url else db_url
    logger.info(f"Connecting to database: ...@{safe_url}")
    
    # 数据库连接重试机制
    max_retries = 3
    retry_delay = 2  # 秒
    
    for attempt in range(max_retries):
        try:
            # 创建数据库表（生产环境建议使用 Alembic 迁移）
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            logger.info("Database tables created/verified successfully")
            break
        except Exception as e:
            if attempt < max_retries - 1:
                logger.warning(
                    f"Database connection attempt {attempt + 1}/{max_retries} failed: "
                    f"{type(e).__name__}: {str(e)}. Retrying in {retry_delay} seconds..."
                )
                import asyncio
                await asyncio.sleep(retry_delay)
            else:
                logger.error(f"Database connection failed after {max_retries} attempts: {type(e).__name__}: {str(e)}")
                logger.error("Please check your DATABASE_URL environment variable in Hugging Face Space Settings")
                logger.error("Make sure the connection string format is correct:")
                logger.error("  postgresql+asyncpg://postgres:[YOUR-PASSWORD]@[PROJECT-REF].supabase.co:5432/postgres")
                raise
    
    yield
    logger.info("Shutting down FastAPI application...")
    await engine.dispose()


app = FastAPI(
    title="n8n Update Checker API",
    description="被 n8n 定时调用的业务执行引擎",
    version="1.0.0",
    lifespan=lifespan,
)

# 注册路由
app.include_router(updates_router, prefix="/api", tags=["updates"])


@app.get("/")
async def root(request: Request):
    """根路径欢迎页"""
    return templates.TemplateResponse("index.html", {"request": request})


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
async def run_scheduler():
    """
    核心执行接口 - 判断是否该发送邮件并执行
    
    支持 GET 和 POST，浏览器直接访问即可触发
    """
    from services.scheduler import SchedulerService
    from datetime import datetime
    from zoneinfo import ZoneInfo
    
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
    else:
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
    return templates.TemplateResponse("force.html", {
        "request": request,
        "fetch_limit": settings.FETCH_LIMIT
    })


@app.get("/run/force/execute")
async def run_force_execute(request: Request):
    """
    实际执行采集并发送
    """
    from services.update_service import UpdateService
    from db.session import async_session_factory
    from core.config import get_settings

    settings = get_settings()

    async with async_session_factory() as session:
        service = UpdateService(session)
        result = await service.run(limit=settings.FETCH_LIMIT, dry_run=False, send_email=True)

    task_id = result["task_id"]
    count = result["new_movies_count"]
    email_sent = result["email_sent"]

    return templates.TemplateResponse("force_result.html", {
        "request": request,
        "task_id": task_id,
        "count": count,
        "icon": "✅" if email_sent else "📦",
        "status_class": "success" if email_sent else "warning",
        "status_text": "📧 邮件已发送" if email_sent else "⏸️ 未发送邮件（无新数据）"
    })
