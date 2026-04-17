from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, update, desc
from sqlalchemy.sql import func
from datetime import datetime
from typing import Optional
from db.models.task_run import TaskRun


class TaskRunRepo:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def create_run(self) -> int:
        """创建新的任务运行记录，返回 task_id"""
        task_run = TaskRun()
        self.session.add(task_run)
        await self.session.flush()
        await self.session.commit()
        return task_run.id

    async def create_next_task(self) -> int:
        """
        创建下一个任务，任务号 = 上次成功发送的任务号 + 1
        如果没有成功发送过，从 1 开始
        """
        last_success_id = await self.get_last_success_task_id()
        next_id = (last_success_id or 0) + 1
        
        # 检查该 ID 是否已存在
        stmt = select(TaskRun).where(TaskRun.id == next_id)
        result = await self.session.execute(stmt)
        existing = result.first()
        
        if existing:
            # 已存在，直接返回
            return next_id
        
        # 不存在，创建新记录（需要手动设置 ID）
        from sqlalchemy import text
        await self.session.execute(
            text("INSERT INTO task_runs (id, created_at) VALUES (:id, NOW()) ON CONFLICT (id) DO NOTHING"),
            {"id": next_id}
        )
        await self.session.commit()
        return next_id

    async def get_last_success_task_id(self) -> Optional[int]:
        """获取最后一次成功发送邮件的任务 ID"""
        stmt = (
            select(TaskRun.id)
            .where(TaskRun.emailed_at.isnot(None))
            .order_by(desc(TaskRun.id))
            .limit(1)
        )
        result = await self.session.execute(stmt)
        row = result.first()
        return row.id if row else None

    async def get_emailed_at(self, task_id: int) -> Optional[datetime]:
        """获取任务的邮件发送时间"""
        stmt = select(TaskRun.emailed_at).where(TaskRun.id == task_id)
        result = await self.session.execute(stmt)
        row = result.first()
        return row.emailed_at if row else None

    async def mark_emailed(self, task_id: int) -> None:
        """标记任务已发送邮件"""
        stmt = (
            update(TaskRun)
            .where(TaskRun.id == task_id)
            .values(emailed_at=func.now())
        )
        await self.session.execute(stmt)
        await self.session.commit()

    async def get_last_emailed_at(self) -> Optional[datetime]:
        """获取最后一次发送邮件的时间"""
        stmt = (
            select(TaskRun.emailed_at)
            .where(TaskRun.emailed_at.isnot(None))
            .order_by(desc(TaskRun.emailed_at))
            .limit(1)
        )
        result = await self.session.execute(stmt)
        row = result.first()
        return row.emailed_at if row else None

    async def get_latest_unsent_task_id(self) -> Optional[int]:
        """获取最新的未发送邮件的任务 ID（有影片的）"""
        from db.models.pushed_movie import PushedMovie
        
        # 找到有影片但未发送邮件的最新任务
        stmt = (
            select(TaskRun.id)
            .where(TaskRun.emailed_at.is_(None))
            .where(
                TaskRun.id.in_(
                    select(PushedMovie.task_id).distinct()
                )
            )
            .order_by(desc(TaskRun.id))
            .limit(1)
        )
        result = await self.session.execute(stmt)
        row = result.first()
        return row.id if row else None
