from datetime import date, datetime, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from db.models.actor_fetch_state import ActorFetchState


class ActorFetchStateRepo:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def get(self, urlid: str) -> Optional[ActorFetchState]:
        stmt = select(ActorFetchState).where(ActorFetchState.urlid == urlid)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def touch_selection(self, urlid: str, actor: str, task_id: int) -> None:
        checked_at = datetime.now(timezone.utc)
        state = await self.get(urlid)
        if state is None:
            state = ActorFetchState(
                urlid=urlid,
                actor=actor,
                last_selected_task_id=task_id,
                last_checked_at=checked_at,
            )
            self.session.add(state)
        else:
            state.actor = actor
            state.last_selected_task_id = task_id
            state.last_checked_at = checked_at

        await self.session.flush()

    async def mark_sent(
        self,
        urlid: str,
        actor: str,
        task_id: int,
        code: str,
        release_date: Optional[date],
    ) -> None:
        checked_at = datetime.now(timezone.utc)
        state = await self.get(urlid)
        if state is None:
            state = ActorFetchState(
                urlid=urlid,
                actor=actor,
                last_selected_task_id=task_id,
                last_checked_at=checked_at,
            )
            self.session.add(state)

        state.actor = actor
        state.last_selected_task_id = task_id
        state.last_sent_code = code
        state.last_sent_release_date = release_date
        state.last_checked_at = checked_at

        await self.session.flush()
