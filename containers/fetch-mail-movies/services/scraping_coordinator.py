"""
影片抓取协调器：演员循环 + 去重 + 分页 + 磁力并发获取
"""
import asyncio
import logging
from typing import Optional
from repos.pushed_repo import PushedRepo
from services.providers.base import Provider
from services.magnet_fetcher import MagnetFetcher
from schemas.movie import MovieCandidate
from utils.date_utils import parse_date

logger = logging.getLogger(__name__)

MAX_CONCURRENT_ACTORS = 3
MAX_CONCURRENT_MAGNETS = 3


class ActorState:
    """单个演员的抓取状态"""

    __slots__ = ("actor", "urlid", "cards", "base_domain", "index")

    def __init__(
        self, actor: str, urlid: str, cards: list[dict], base_domain: str
    ):
        self.actor = actor
        self.urlid = urlid
        self.cards = cards
        self.base_domain = base_domain
        self.index = 0


class ScraperCoordinator:
    """
    协调演员列表的抓取流程：
    - 并发加载多个演员的页面
    - 智能跳页（检查最新影片是否已存在）
    - 并发获取磁力链接
    - 去重缓存（避免重复查库）
    """

    def __init__(
        self,
        provider: Provider,
        pushed_repo: PushedRepo,
        magnet_fetcher: MagnetFetcher,
        max_concurrent_actors: int = MAX_CONCURRENT_ACTORS,
        max_concurrent_magnets: int = MAX_CONCURRENT_MAGNETS,
    ):
        self.provider = provider
        self.pushed_repo = pushed_repo
        self.magnet_fetcher = magnet_fetcher
        self.max_concurrent_actors = max_concurrent_actors
        self.max_concurrent_magnets = max_concurrent_magnets

    async def run(
        self,
        actors: list[tuple[str, str]],
        limit: int,
        task_id: int,
    ) -> list[tuple[MovieCandidate, str, str, int]]:
        """
        执行抓取协调流程

        Args:
            actors: [(actor_name, urlid), ...]
            limit: 最多采集影片数
            task_id: 当前任务ID（日志用）

        Returns:
            [(MovieCandidate, actor, urlid, page_num), ...]
        """
        all_candidates: list[tuple[MovieCandidate, str, str, int]] = []
        skipped_actors: set[str] = set()
        existing_codes_cache: set[str] = set()

        while len(all_candidates) < limit:
            # 找出本轮需要加载的演员
            actors_to_load = [
                (actor, urlid)
                for actor, urlid in actors
                if urlid not in skipped_actors
            ]

            if not actors_to_load:
                break

            # 并发加载多个演员的影片列表
            actor_semaphore = asyncio.Semaphore(self.max_concurrent_actors)

            async def load_one(
                actor: str, urlid: str
            ) -> Optional[tuple[str, str, ActorState]]:
                async with actor_semaphore:
                    try:
                        state = await self._smart_load_actor(
                            actor, urlid,
                        )
                        return (actor, urlid, state) if state else None
                    except Exception as e:
                        logger.warning(f"加载 {actor} 失败: {e}")
                        return None

            results = await asyncio.gather(
                *[load_one(a, u) for a, u in actors_to_load],
                return_exceptions=True,
            )

            # 聚合加载结果，批量查重
            actor_states: dict[str, tuple[str, ActorState]] = {}
            for result in results:
                if isinstance(result, Exception):
                    logger.warning(f"加载演员异常: {result}")
                elif result is not None:
                    actor_name, urlid, state = result
                    actor_states[urlid] = (actor_name, state)
                    # 批量预检查该演员所有影片番号（一次DB查询）
                    all_codes = [c["code"] for c in state.cards]
                    existing = await self.pushed_repo.get_existing_codes(all_codes)
                    existing_codes_cache.update(existing)

            if not actor_states:
                break

            # 从已加载演员中取新影片
            got_any = False
            for urlid, (actor, state) in actor_states.items():
                if len(all_candidates) >= limit:
                    break
                if state.index >= len(state.cards):
                    skipped_actors.add(urlid)
                    continue

                # 收集该演员所有待取磁链的卡片（未去过重缓存的）
                cards_to_fetch: list[tuple[int, dict]] = []
                while state.index < len(state.cards):
                    if len(all_candidates) >= limit:
                        break
                    card = state.cards[state.index]
                    state.index += 1

                    if card["code"] in existing_codes_cache:
                        logger.debug(f"[跳过] {actor} 影片 {card['code']} 已存在")
                        continue
                    cards_to_fetch.append((state.index - 1, card))

                if not cards_to_fetch:
                    skipped_actors.add(urlid)
                    continue

                # 并发获取磁链（结果与 cards_to_fetch 顺序一致）
                magnet_results = await self.magnet_fetcher.fetch_batch(
                    [c for _, c in cards_to_fetch],
                    state.base_domain,
                    concurrency=self.max_concurrent_magnets,
                )

                for (_, card), result in zip(cards_to_fetch, magnet_results):
                    if isinstance(result, Exception):
                        logger.warning(f"磁链获取异常: {result}")
                        continue
                    card, magnet = result
                    if magnet is None:
                        continue

                    movie = self._card_to_candidate(card, magnet, state.base_domain)
                    page_num = card.get("page_num", 1)
                    all_candidates.append((movie, actor, urlid, page_num))
                    got_any = True
                    title_short = (
                        card["title"][:30] + "..."
                        if len(card["title"]) > 30
                        else card["title"]
                    )
                    logger.info(
                        f"任务 {task_id} 采集 {len(all_candidates)}/{limit}："
                        f"{card['code']}，{actor}，{title_short}"
                    )

            if not got_any:
                break

        return all_candidates

    async def _smart_load_actor(
        self, actor: str, urlid: str,
    ) -> Optional[ActorState]:
        """
        智能加载演员影片列表

        逻辑：
        1. 获取第一页第一个影片番号
        2. 查库对比该演员上次采集时的最新番号
        3. 相同 → 无新片，从上次页码继续；不同 → 有新片，从第1页开始
        """
        from core.config import get_settings
        settings = get_settings()

        first_code, base_domain = await self.provider.fetch_first_movie_code(urlid)
        if not first_code:
            return None

        last_record = await self.pushed_repo.get_actor_last_record(urlid)

        start_page = 1
        if last_record:
            existing = await self.pushed_repo.get_existing_codes([first_code])
            if first_code in existing:
                start_page = last_record.page_num or 1
                logger.info(f"[智能跳页] {actor} 无新片，从第 {start_page} 页继续")
            else:
                logger.info(f"[智能跳页] {actor} 发现新片 {first_code}，从第 1 页开始")

        cards, base_domain = await self.provider.fetch_actor_all_pages(
            urlid, max_pages=settings.MAX_PAGES, start_page=start_page
        )

        if not cards:
            return None

        return ActorState(actor, urlid, cards, base_domain)

    def _card_to_candidate(
        self, card: dict, magnet: str, base_domain: str
    ) -> MovieCandidate:
        """将卡片 dict 转换为 MovieCandidate"""
        release_date = parse_date(card.get("release_date"))

        return MovieCandidate(
            code=card["code"],
            title=card["title"],
            magnet=magnet,
            cover_url=card.get("cover_url"),
            homepage=f"{base_domain}{card['detail_path']}",
            release_date=release_date,
            source="javdb",
        )
