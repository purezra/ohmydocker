from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, insert
from db.models.pushed_movie import PushedMovie
from db.session import IS_POSTGRES
from typing import Optional
import logging

logger = logging.getLogger(__name__)


class PushedRepo:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_existing_codes(self, codes: list[str]) -> set[str]:
        """返回已存在于 pushed_movies 中的 code 集合"""
        if not codes:
            return set()
        stmt = select(PushedMovie.code).where(PushedMovie.code.in_(codes))
        result = await self.session.execute(stmt)
        return {row.code for row in result.fetchall()}

    async def insert_many_ignore_conflict(self, rows: list[dict]) -> list[str]:
        """
        批量插入，冲突时忽略（幂等）
        返回实际插入成功的 code 列表
        兼容 PostgreSQL 和 SQLite
        """
        if not rows:
            return []

        if IS_POSTGRES:
            # PostgreSQL 使用 ON CONFLICT DO NOTHING 语法
            try:
                from sqlalchemy.dialects.postgresql import insert as pg_insert
                stmt = pg_insert(PushedMovie).values(rows)
                stmt = stmt.on_conflict_do_nothing(index_elements=["code"])
                stmt = stmt.returning(PushedMovie.code)

                result = await self.session.execute(stmt)
                await self.session.commit()

                return [row.code for row in result.fetchall()]
            except Exception as e:
                logger.error(f"PostgreSQL 批量插入失败: {e}")
                await self.session.rollback()
                return []
        else:
            # SQLite 使用 INSERT OR IGNORE 语法（批量插入）
            codes_to_insert = [row["code"] for row in rows]

            # 先查询已存在的 code
            existing_codes = await self.get_existing_codes(codes_to_insert)

            # 只插入不存在的
            new_rows = [row for row in rows if row["code"] not in existing_codes]

            if new_rows:
                try:
                    # 批量插入新数据
                    stmt = insert(PushedMovie).values(new_rows)
                    stmt = stmt.prefix_with("OR IGNORE")
                    result = await self.session.execute(stmt)
                    await self.session.commit()

                    # 返回新插入的 code
                    return [row["code"] for row in new_rows]
                except Exception as e:
                    logger.error(f"SQLite 批量插入失败: {e}")
                    await self.session.rollback()
                    return []

            return []

    async def list_by_task_id(self, task_id: int) -> list[PushedMovie]:
        """按 task_id 查询影片列表"""
        stmt = (
            select(PushedMovie)
            .where(PushedMovie.task_id == task_id)
            .order_by(PushedMovie.id.asc())
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def count_by_task_id(self, task_id: int) -> int:
        """统计 task_id 下的影片数量"""
        stmt = (
            select(func.count())
            .select_from(PushedMovie)
            .where(PushedMovie.task_id == task_id)
        )
        result = await self.session.execute(stmt)
        return result.scalar() or 0

    async def get_actor_last_record(self, urlid: str) -> Optional[PushedMovie]:
        """
        获取某演员最近一次采集的记录（用于智能跳页）
        返回该演员最新采集的一条影片记录
        """
        stmt = (
            select(PushedMovie)
            .where(PushedMovie.urlid == urlid)
            .order_by(PushedMovie.id.desc())
            .limit(1)
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()
