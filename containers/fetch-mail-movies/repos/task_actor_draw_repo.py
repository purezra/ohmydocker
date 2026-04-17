from datetime import date
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from db.models.task_actor_draw import TaskActorDraw


class TaskActorDrawRepo:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def insert_many(self, rows: list[dict]) -> None:
        if not rows:
            return
        self.session.add_all(TaskActorDraw(**row) for row in rows)
        await self.session.flush()

    async def get_last_primary_task_id(self) -> Optional[int]:
        stmt = select(func.max(TaskActorDraw.task_id)).where(
            TaskActorDraw.pick_type == "primary"
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_primary_urlids(self, task_id: int) -> list[str]:
        stmt = (
            select(TaskActorDraw.urlid)
            .where(TaskActorDraw.task_id == task_id)
            .where(TaskActorDraw.pick_type == "primary")
            .order_by(TaskActorDraw.pick_order.asc())
        )
        result = await self.session.execute(stmt)
        return [row.urlid for row in result.fetchall()]

    async def update_primary_result(
        self,
        task_id: int,
        urlid: str,
        status: str,
        movie_code: Optional[str] = None,
        movie_release_date: Optional[date] = None,
    ) -> None:
        stmt = (
            select(TaskActorDraw)
            .where(TaskActorDraw.task_id == task_id)
            .where(TaskActorDraw.urlid == urlid)
            .where(TaskActorDraw.pick_type == "primary")
            .order_by(TaskActorDraw.pick_order.asc())
            .limit(1)
        )
        result = await self.session.execute(stmt)
        row = result.scalar_one_or_none()
        if row is None:
            return

        row.status = status
        row.movie_code = movie_code
        row.movie_release_date = movie_release_date
        await self.session.flush()
