from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from db.models.favorite_actor import FavoriteActor


class FavoriteRepo:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def list_all(self) -> list[tuple[str, str]]:
        """返回所有收藏演员的 (actor, urlid) 列表"""
        stmt = select(FavoriteActor.actor, FavoriteActor.urlid)
        result = await self.session.execute(stmt)
        return [(row.actor, row.urlid) for row in result.fetchall()]
