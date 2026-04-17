from pydantic_settings import BaseSettings
from functools import lru_cache


class Settings(BaseSettings):
    # 数据库配置
    # 默认使用 SQLite（无需配置即可在 Hugging Face Spaces 上运行）
    # 如需使用 Supabase PostgreSQL，请在环境变量中设置 DATABASE_URL
    DATABASE_URL: str = "sqlite+aiosqlite:///./app.db"
    DEBUG: bool = False
    AUTO_CREATE_TABLES: bool = True

    # 服务鉴权
    SERVICE_API_KEY: str = ""

    # SMTP 邮件配置
    SMTP_HOST: str = ""
    SMTP_PORT: int = 465
    SMTP_USER: str = ""
    SMTP_PASS: str = ""
    SMTP_FROM: str = ""
    MAIL_TO: str = ""
    SMTP_USE_SSL: bool = True
    SMTP_STARTTLS: bool = False

    # Resend API（推荐，绕过 SMTP 限制）
    RESEND_API_KEY: str = ""
    EMAIL_FROM: str = ""  # Resend 发件地址，如 onboarding@resend.dev

    # 发信模式切换：FASTAPI / N8N
    SEND_MODE: str = "FASTAPI"
    N8N_WEBHOOK_URL: str = ""  # n8n Webhook URL

    # 调度配置
    SCHEDULE_HOUR: int = 20  # 发送时间：小时 (JST)
    SCHEDULE_MINUTE: int = 30  # 发送时间：分钟
    SCHEDULE_INTERVAL_DAYS: int = 3  # 发送间隔（天）
    FETCH_LIMIT: int = 15  # 每次采集数量
    MAX_PAGES: int = 3  # 每个演员最多翻页数

    # 图片处理配置
    IMAGE_TARGET_WIDTH: int = 800  # 邮件封面图宽度
    IMAGE_TARGET_HEIGHT: int = 537  # 邮件封面图高度
    IMAGE_QUALITY: int = 85  # JPEG 质量 (1-100)

    # JavDB 配置
    JAVDB_DOMAINS: list[str] = [
        "https://javdb.com",
    ]
    JAVDB_MIN_REQUEST_INTERVAL: float = 3.0  # 请求节流间隔（秒）
    JAVDB_COOKIE: str = "over18=1"  # 成人确认 Cookie

    # PostgreSQL 连接池配置
    DB_POOL_RECYCLE_SECONDS: int = 300
    DB_POOL_TIMEOUT_SECONDS: int = 60
    DB_POOL_SIZE: int = 5
    DB_MAX_OVERFLOW: int = 10
    DB_COMMAND_TIMEOUT_SECONDS: int = 120

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"
        extra = "ignore"

    @property
    def async_database_url(self) -> str:
        """将数据库 URL 转换为异步驱动格式"""
        url = self.DATABASE_URL
        
        # SQLite 已经是异步格式，直接返回
        if url.startswith("sqlite+aiosqlite://"):
            return url
        
        # 如果是普通 sqlite://，转换为 sqlite+aiosqlite://
        if url.startswith("sqlite://"):
            url = url.replace("sqlite://", "sqlite+aiosqlite://", 1)
            return url
        
        # PostgreSQL 转换为 asyncpg 驱动格式
        if url.startswith("postgres://"):
            url = url.replace("postgres://", "postgresql+asyncpg://", 1)
        elif url.startswith("postgresql://") and "+asyncpg" not in url:
            url = url.replace("postgresql://", "postgresql+asyncpg://", 1)
        
        return url


@lru_cache
def get_settings() -> Settings:
    return Settings()
