from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, insert
from db.models.temp_pad import TempPad
from db.session import IS_POSTGRES
from typing import Optional
import logging

logger = logging.getLogger(__name__)


class TempPadRepo:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_all(self) -> list[TempPad]:
        """获取暂存区所有影片"""
        stmt = select(TempPad).order_by(TempPad.id.asc())
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def count(self) -> int:
        """统计暂存区影片数量"""
        stmt = select(func.count()).select_from(TempPad)
        result = await self.session.execute(stmt)
        return result.scalar() or 0

    async def insert_many(self, rows: list[dict]) -> list[str]:
        """
        批量插入暂存区（不检查重复，直接插入）
        返回插入的 code 列表
        """
        if not rows:
            return []

        inserted_codes = []

        if IS_POSTGRES:
            # PostgreSQL 使用 ON CONFLICT DO NOTHING 语法
            try:
                from sqlalchemy.dialects.postgresql import insert as pg_insert
                stmt = pg_insert(TempPad).values(rows)
                stmt = stmt.on_conflict_do_nothing(index_elements=["code"])
                stmt = stmt.returning(TempPad.code)

                result = await self.session.execute(stmt)
                await self.session.commit()

                inserted_codes = [row.code for row in result.fetchall()]
            except Exception as e:
                logger.error(f"PostgreSQL 暂存区批量插入失败: {e}")
                await self.session.rollback()
                return []
        else:
            # SQLite 使用 INSERT OR IGNORE 语法
            codes_to_insert = [row["code"] for row in rows]

            # 先查询已存在的 code
            existing_codes = await self.get_existing_codes(codes_to_insert)

            # 只插入不存在的
            new_rows = [row for row in rows if row["code"] not in existing_codes]

            if new_rows:
                try:
                    stmt = insert(TempPad).values(new_rows)
                    stmt = stmt.prefix_with("OR IGNORE")
                    result = await self.session.execute(stmt)
                    await self.session.commit()

                    # 返回新插入的 code
                    inserted_codes = [row["code"] for row in new_rows]
                except Exception as e:
                    logger.error(f"SQLite 暂存区批量插入失败: {e}")
                    await self.session.rollback()
                    return []

        return inserted_codes

    async def get_existing_codes(self, codes: list[str]) -> set[str]:
        """返回已存在于暂存区中的 code 集合"""
        if not codes:
            return set()
        stmt = select(TempPad.code).where(TempPad.code.in_(codes))
        result = await self.session.execute(stmt)
        return {row.code for row in result.fetchall()}

    async def clear_all(self) -> int:
        """清空暂存区，返回删除的记录数"""
        stmt = select(func.count()).select_from(TempPad)
        result = await self.session.execute(stmt)
        count = result.scalar() or 0

        if count > 0:
            from sqlalchemy import delete
            stmt = delete(TempPad)
            await self.session.execute(stmt)
            await self.session.commit()
            logger.info(f"暂存区已清空，删除 {count} 条记录")

        return count

    async def delete_by_codes(self, codes: list[str]) -> int:
        """根据 code 列表删除暂存区记录，返回删除数量"""
        if not codes:
            return 0

        from sqlalchemy import delete
        stmt = delete(TempPad).where(TempPad.code.in_(codes))
        result = await self.session.execute(stmt)
        await self.session.commit()

        deleted_count = result.rowcount
        logger.info(f"从暂存区删除 {deleted_count} 条记录")
        return deleted_count
