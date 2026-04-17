"""
核心业务逻辑服务 — 精简为纯编排层
"""
import asyncio
import logging
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession
from repos.favorite_repo import FavoriteRepo
from repos.pushed_repo import PushedRepo
from repos.task_run_repo import TaskRunRepo
from repos.temp_pad_repo import TempPadRepo
from services.providers.base import Provider
from services.providers.javdb import JavDBProvider
from services.scraping_coordinator import ScraperCoordinator
from services.magnet_fetcher import MagnetFetcher
from services.email_service import EmailService
from schemas.movie import MovieResponse
from db.session import async_session_factory

logger = logging.getLogger(__name__)

_running_tasks: set[int] = set()
_task_lock = asyncio.Lock()


class UpdateService:
    """
    业务编排层 — 只负责任务编排，不包含爬取/解析/邮件发送逻辑
    """

    def __init__(self, session: AsyncSession):
        self.session = session
        self.favorite_repo = FavoriteRepo(session)
        self.pushed_repo = PushedRepo(session)
        self.temp_pad_repo = TempPadRepo(session)
        self.email_service = EmailService()

    async def run(
        self,
        limit: int = 50,
        dry_run: bool = False,
        send_email: bool = False,
        task_id: Optional[int] = None,
        force_email: bool = False,
    ) -> dict:
        """入口：创建任务 → 执行 → 发邮件 → 返回结果"""
        if task_id is None:
            async with async_session_factory() as session:
                task_id = await TaskRunRepo(session).create_next_task()

        async with _task_lock:
            if task_id in _running_tasks:
                logger.warning(f"任务 {task_id} 正在执行中，跳过重复触发")
                return {
                    "task_id": task_id,
                    "new_movies_count": 0,
                    "movies": [],
                    "email_sent": False,
                    "skipped": True,
                }
            _running_tasks.add(task_id)

        try:
            return await self._run_internal(
                task_id, limit, dry_run, send_email, force_email
            )
        finally:
            async with _task_lock:
                _running_tasks.discard(task_id)

    async def _run_internal(
        self,
        task_id: int,
        limit: int,
        dry_run: bool,
        send_email: bool,
        force_email: bool,
    ) -> dict:
        """实际执行流程"""
        logger.info(
            f"任务 {task_id} 开始，limit={limit}, dry_run={dry_run}, send_email={send_email}"
        )

        # ── 暂存区优先发送 ──────────────────────────────────
        email_sent = await self._handle_temp_pad(task_id, send_email)
        if email_sent:
            return {
                "task_id": task_id,
                "new_movies_count": 0,
                "movies": [],
                "email_sent": True,
                "from_temp_pad": True,
            }

        # ── 只发邮件不采集 ───────────────────────────────────
        if limit == 0:
            email_sent = False
            if send_email:
                email_sent = await self._send_email(task_id, force_email)
            return {
                "task_id": task_id,
                "new_movies_count": 0,
                "movies": [],
                "email_sent": email_sent,
            }

        # ── 采集影片 ────────────────────────────────────────
        actors = await self.favorite_repo.list_all()
        unique_actors = self._dedupe_actors(actors)
        logger.info(f"演员数: {len(actors)}，去重后: {len(unique_actors)}")

        if not unique_actors:
            return {
                "task_id": task_id,
                "new_movies_count": 0,
                "movies": [],
                "email_sent": False,
            }

        candidates = await self._fetch_movies(unique_actors, limit, task_id)

        if not candidates:
            logger.info(f"任务 {task_id} 无新数据，跳过发送")
            return {
                "task_id": task_id,
                "new_movies_count": 0,
                "movies": [],
                "email_sent": False,
            }

        codes = [m.code for m, _, _, _ in candidates]
        logger.info(f"任务 {task_id} 采集 {len(codes)} 部成功：{', '.join(codes)}")

        # ── 写库 ───────────────────────────────────────────
        if dry_run:
            logger.info(f"dry_run 模式，跳过写库和发邮件")
            return {
                "task_id": task_id,
                "new_movies_count": len(codes),
                "movies": [self._to_response(m, a, u) for m, a, u, _ in candidates],
                "email_sent": False,
            }

        inserted_codes = await self._insert_movies(candidates, task_id)
        logger.info(f"任务 {task_id} 写入 {len(inserted_codes)} 条")

        # ── 发邮件 ──────────────────────────────────────────
        email_sent = False
        if send_email and inserted_codes:
            email_sent = await self._send_email(task_id, force_email)
            if not email_sent:
                logger.warning(
                    f"任务 {task_id} 邮件发送失败，将 {len(inserted_codes)} 条保存到暂存区"
                )
                await self._save_to_temp_pad(candidates, inserted_codes)

        return {
            "task_id": task_id,
            "new_movies_count": len(inserted_codes),
            "movies": [
                self._to_response(m, a, u)
                for m, a, u, _ in candidates
                if m.code in inserted_codes
            ],
            "email_sent": email_sent,
        }

    # ── 子流程 ──────────────────────────────────────────────

    async def _handle_temp_pad(self, task_id: int, send_email: bool) -> bool:
        """检查并发送暂存区数据，返回是否成功发送"""
        count = await self.temp_pad_repo.count()
        if count == 0:
            return False

        logger.info(f"发现暂存区有 {count} 条待发送数据，优先发送暂存区")
        movies = await self.temp_pad_repo.get_all()

        if not send_email:
            return False

        success = self.email_service.send_task_email(movies, task_id)
        if success:
            await self.temp_pad_repo.clear_all()
            logger.info(f"暂存区数据发送成功，已清空")
        else:
            logger.warning(f"暂存区数据发送失败，保留数据")

        return success

    async def _fetch_movies(
        self,
        actors: list[tuple[str, str]],
        limit: int,
        task_id: int,
    ):
        """委托给 ScraperCoordinator 执行抓取"""
        provider: JavDBProvider = JavDBProvider()  # type: ignore
        magnet_fetcher = MagnetFetcher()
        coordinator = ScraperCoordinator(
            provider=provider,
            pushed_repo=self.pushed_repo,
            magnet_fetcher=magnet_fetcher,
        )

        try:
            return await coordinator.run(actors, limit, task_id)
        finally:
            await provider.close()
            await magnet_fetcher.close()

    async def _insert_movies(
        self, candidates: list, task_id: int
    ) -> set[str]:
        """批量写入数据库"""
        rows = [
            {
                "code": m.code,
                "actor": a,
                "urlid": u,
                "title": m.title,
                "homepage": m.homepage,
                "magnet": m.magnet,
                "cover_url": m.cover_url,
                "release_date": m.release_date,
                "source": m.source,
                "task_id": task_id,
                "page_num": pn,
            }
            for m, a, u, pn in candidates
        ]
        return set(await self.pushed_repo.insert_many_ignore_conflict(rows))

    async def _send_email(self, task_id: int, force: bool) -> bool:
        """发送邮件"""
        task_run_repo = TaskRunRepo(self.session)

        if not force:
            emailed_at = await task_run_repo.get_emailed_at(task_id)
            if emailed_at:
                logger.info(f"任务 {task_id} 已于 {emailed_at} 发送过邮件，跳过")
                return False

        movies = await self.pushed_repo.list_by_task_id(task_id)
        if not movies:
            logger.info(f"任务 {task_id} 无影片，跳过发送")
            return False

        success = self.email_service.send_task_email(movies, task_id)

        if success:
            await task_run_repo.mark_emailed(task_id)
            logger.info(f"任务 {task_id} 发送邮件成功")
        else:
            logger.error(f"任务 {task_id} 发送邮件失败")

        return success

    async def _save_to_temp_pad(self, candidates: list, inserted_codes: set[str]):
        """采集成功但邮件失败时存入暂存区"""
        rows = [
            {
                "code": m.code,
                "actor": a,
                "urlid": u,
                "title": m.title,
                "homepage": m.homepage,
                "magnet": m.magnet,
                "cover_url": m.cover_url,
                "release_date": m.release_date,
                "source": m.source,
                "page_num": pn,
            }
            for m, a, u, pn in candidates
            if m.code in inserted_codes
        ]
        if rows:
            await self.temp_pad_repo.insert_many(rows)
            logger.info(f"已将 {len(rows)} 条数据保存到暂存区")

    # ── 工具 ────────────────────────────────────────────────

    @staticmethod
    def _dedupe_actors(
        actors: list[tuple[str, str]]
    ) -> list[tuple[str, str]]:
        """按 urlid 去重"""
        seen = set()
        unique = []
        for actor, urlid in actors:
            if urlid not in seen:
                unique.append((actor, urlid))
                seen.add(urlid)
        return unique

    @staticmethod
    def _to_response(movie, actor: str, urlid: str) -> MovieResponse:
        """转换为 API 响应对象"""
        return MovieResponse(
            code=movie.code,
            title=movie.title,
            actor=actor,
            urlid=urlid,
            magnet=movie.magnet,
            cover_url=movie.cover_url,
            homepage=movie.homepage,
            release_date=movie.release_date,
            source=movie.source,
        )
