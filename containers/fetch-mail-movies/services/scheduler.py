"""
定时调度服务 - 基于锚点时间判断是否该发送邮件
"""
import logging
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from typing import Optional
import httpx
from core.config import get_settings
from db.session import async_session_factory
from repos.task_run_repo import TaskRunRepo
from repos.pushed_repo import PushedRepo
from services.email_service import EmailService

logger = logging.getLogger(__name__)

# 东京时区
JST = ZoneInfo("Asia/Tokyo")


class SchedulerService:
    """调度服务 - 判断是否该发送邮件"""
    
    def __init__(self):
        self.settings = get_settings()
        self.email_service = EmailService()
    
    async def should_send_now(self) -> tuple[bool, Optional[int], Optional[datetime]]:
        """
        判断当前是否应该发送邮件
        
        返回: (should_send, task_id, next_send_time)
        """
        now_jst = datetime.now(JST)
        
        # 获取上次发送时间
        async with async_session_factory() as session:
            repo = TaskRunRepo(session)
            last_emailed = await repo.get_last_emailed_at()
        
        # 计算下次应发送时间
        next_send_time = self._calculate_next_send_time(last_emailed, now_jst)
        
        logger.info(f"[调度] 当前时间(JST): {now_jst.strftime('%Y-%m-%d %H:%M:%S')}")
        logger.info(f"[调度] 上次发送: {last_emailed}")
        logger.info(f"[调度] 下次应发送: {next_send_time.strftime('%Y-%m-%d %H:%M:%S')}")
        
        if now_jst >= next_send_time:
            # 获取最新未发送的 task_id
            async with async_session_factory() as session:
                repo = TaskRunRepo(session)
                task_id = await repo.get_latest_unsent_task_id()
            
            if task_id:
                return True, task_id, next_send_time
            else:
                logger.info("[调度] 没有待发送的任务")
                return False, None, next_send_time
        
        return False, None, next_send_time
    
    def _calculate_next_send_time(self, last_emailed: Optional[datetime], now: datetime) -> datetime:
        """
        基于锚点计算下次发送时间
        
        规则：
        - 锚点 = 上次发送日期的 20:30 JST
        - 下次 = 锚点 + 3 天
        - 如果没有上次发送记录，返回今天的 20:30
        """
        hour = self.settings.SCHEDULE_HOUR
        minute = self.settings.SCHEDULE_MINUTE
        interval = self.settings.SCHEDULE_INTERVAL_DAYS
        
        if last_emailed is None:
            # 没有发送记录，返回今天的锚点时间
            today_anchor = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
            if now >= today_anchor:
                # 如果已过今天的锚点，返回今天的（允许立即发送）
                return today_anchor
            return today_anchor
        
        # 转换为 JST
        if last_emailed.tzinfo is None:
            last_emailed = last_emailed.replace(tzinfo=JST)
        else:
            last_emailed = last_emailed.astimezone(JST)
        
        # 锚点 = 上次发送日期的 20:30
        anchor = last_emailed.replace(hour=hour, minute=minute, second=0, microsecond=0)
        
        # 下次 = 锚点 + interval 天
        next_time = anchor + timedelta(days=interval)
        
        return next_time
    
    async def execute_send(self, task_id: int) -> bool:
        """
        执行发送（根据 SEND_MODE 选择方式）
        """
        mode = self.settings.SEND_MODE.upper()
        
        if mode == "N8N":
            return await self._send_via_n8n(task_id)
        else:
            return await self._send_via_fastapi(task_id)
    
    async def _send_via_fastapi(self, task_id: int) -> bool:
        """通过 FastAPI 内部 SMTP/Resend 发送"""
        logger.info(f"[调度] 使用 FASTAPI 模式发送 task_id={task_id}")
        
        async with async_session_factory() as session:
            pushed_repo = PushedRepo(session)
            task_run_repo = TaskRunRepo(session)
            
            movies = await pushed_repo.list_by_task_id(task_id)
            if not movies:
                logger.warning(f"[调度] task_id={task_id} 无影片")
                return False
            
            success = self.email_service.send_task_email(movies, task_id)
            
            if success:
                await task_run_repo.mark_emailed(task_id)
                logger.info(f"[调度] task_id={task_id} 发送成功")
            
            return success
    
    async def _send_via_n8n(self, task_id: int) -> bool:
        """通过 n8n Webhook 发送"""
        webhook_url = self.settings.N8N_WEBHOOK_URL
        
        if not webhook_url:
            logger.error("[调度] N8N_WEBHOOK_URL 未配置")
            return False
        
        logger.info(f"[调度] 使用 N8N 模式发送 task_id={task_id}")
        
        try:
            async with httpx.AsyncClient() as client:
                response = await client.post(
                    webhook_url,
                    json={"task_id": task_id, "action": "send_email"},
                    timeout=60,
                )
            
            if response.status_code == 200:
                # 标记已发送
                async with async_session_factory() as session:
                    repo = TaskRunRepo(session)
                    await repo.mark_emailed(task_id)
                logger.info(f"[调度] N8N Webhook 调用成功")
                return True
            else:
                logger.error(f"[调度] N8N Webhook 失败: {response.status_code}")
                return False
                
        except Exception as e:
            logger.error(f"[调度] N8N Webhook 异常: {e}")
            return False
