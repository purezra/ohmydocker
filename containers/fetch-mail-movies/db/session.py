from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from core.config import get_settings
import logging

settings = get_settings()
logger = logging.getLogger(__name__)

# 根据数据库类型设置不同的连接参数
is_sqlite = settings.async_database_url.startswith("sqlite+aiosqlite://")

# Postgres/Supabase uses ON CONFLICT DO NOTHING, SQLite uses OR IGNORE
IS_POSTGRES = not is_sqlite

# SQLite 和 PostgreSQL 需要不同的连接参数
if is_sqlite:
    # SQLite 配置
    engine = create_async_engine(
        settings.async_database_url,
        echo=settings.DEBUG,
        connect_args={
            "check_same_thread": False,  # 允许多线程访问
        },
    )
    logger.info("Using SQLite database")
else:
    # PostgreSQL 配置（Supabase 使用 PgBouncer，需要禁用 prepared statements）
    # 增加连接池配置以应对长时间抓取
    engine = create_async_engine(
        settings.async_database_url,
        echo=settings.DEBUG,
        pool_pre_ping=True,
        pool_recycle=settings.DB_POOL_RECYCLE_SECONDS,
        pool_timeout=settings.DB_POOL_TIMEOUT_SECONDS,
        pool_size=settings.DB_POOL_SIZE,
        max_overflow=settings.DB_MAX_OVERFLOW,
        connect_args={
            "statement_cache_size": 0,
            "prepared_statement_cache_size": 0,
            "command_timeout": settings.DB_COMMAND_TIMEOUT_SECONDS,
            "server_settings": {
                "jit": "off",  # 禁用 JIT 以提高简单查询性能
            },
        },
    )
    logger.info("Using PostgreSQL database (Supabase compatible)")

async_session_factory = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


async def get_db() -> AsyncSession:
    async with async_session_factory() as session:
        yield session
