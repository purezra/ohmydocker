import asyncio
import logging
import random
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from repos.actor_fetch_state_repo import ActorFetchStateRepo
from repos.favorite_repo import FavoriteRepo
from repos.pushed_repo import PushedRepo
from repos.task_actor_draw_repo import TaskActorDrawRepo
from repos.task_run_repo import TaskRunRepo
from schemas.movie import MovieCandidate, MovieResponse
from services.magnet_fetcher import MagnetFetcher
from services.providers.javdb import JavDBProvider
from utils.date_utils import parse_date

logger = logging.getLogger(__name__)
SHANGHAI_TZ = ZoneInfo("Asia/Shanghai")

DEFAULT_TELEGRAM_LIMIT = 15
MAX_TELEGRAM_LIMIT = 20
MAX_CONCURRENT_ACTORS = 3


@dataclass
class ActorFetchContext:
    actor: str
    urlid: str
    cards: list[dict]
    base_domain: str
    last_sent_code: Optional[str] = None
    supplement_cursor: int = 1
    primary_movie: Optional[MovieCandidate] = None
    primary_release_date: Optional[object] = None


@dataclass
class PendingMovie:
    movie: MovieCandidate
    actor: str
    urlid: str
    page_num: int
    pick_type: str
    pick_order: int
    source_card: dict = field(repr=False)


class TelegramRotationService:
    def __init__(self, session: AsyncSession):
        self.session = session
        self.favorite_repo = FavoriteRepo(session)
        self.pushed_repo = PushedRepo(session)
        self.task_run_repo = TaskRunRepo(session)
        self.task_actor_draw_repo = TaskActorDrawRepo(session)
        self.actor_fetch_state_repo = ActorFetchStateRepo(session)
        self.provider = JavDBProvider()
        self.magnet_fetcher = MagnetFetcher()
        self.random = random.SystemRandom()

    async def run(self, limit: int = DEFAULT_TELEGRAM_LIMIT) -> dict:
        started_at = datetime.now(SHANGHAI_TZ)
        task_id = await self.task_run_repo.create_run()
        target_limit = max(1, min(limit or DEFAULT_TELEGRAM_LIMIT, MAX_TELEGRAM_LIMIT))

        try:
            actors = self._dedupe_actors(await self.favorite_repo.list_all())
            if not actors:
                await self.task_run_repo.mark_emailed(task_id)
                await self.session.commit()
                return self._empty_result(task_id, target_limit, started_at)

            selected_actors = await self._select_primary_actors(actors, target_limit)
            await self.task_actor_draw_repo.insert_many(
                [
                    {
                        "task_id": task_id,
                        "urlid": urlid,
                        "actor": actor,
                        "pick_type": "primary",
                        "pick_order": index,
                        "status": "selected",
                    }
                    for index, (actor, urlid) in enumerate(selected_actors, start=1)
                ]
            )

            contexts = await self._load_actor_contexts(selected_actors)
            primary_movies, summary = await self._collect_primary_movies(task_id, contexts)

            supplement_target = target_limit - len(primary_movies)
            supplement_movies = await self._collect_supplement_movies(
                contexts,
                primary_movies,
                supplement_target,
                len(selected_actors) + 1,
            )

            pending_movies = primary_movies + supplement_movies
            inserted_codes = await self._insert_movies(pending_movies, task_id)

            movies: list[MovieResponse] = []
            primary_inserted = 0
            supplement_inserted = 0

            for pending in pending_movies:
                if pending.movie.code not in inserted_codes:
                    continue

                if pending.pick_type == "primary":
                    primary_inserted += 1
                    await self.task_actor_draw_repo.update_primary_result(
                        task_id=task_id,
                        urlid=pending.urlid,
                        status="sent",
                        movie_code=pending.movie.code,
                        movie_release_date=pending.movie.release_date,
                    )
                    await self.actor_fetch_state_repo.mark_sent(
                        urlid=pending.urlid,
                        actor=pending.actor,
                        task_id=task_id,
                        code=pending.movie.code,
                        release_date=pending.movie.release_date,
                    )
                else:
                    supplement_inserted += 1
                    await self.task_actor_draw_repo.insert_many(
                        [
                            {
                                "task_id": task_id,
                                "urlid": pending.urlid,
                                "actor": pending.actor,
                                "pick_type": "supplement",
                                "pick_order": pending.pick_order,
                                "status": "sent",
                                "movie_code": pending.movie.code,
                                "movie_release_date": pending.movie.release_date,
                            }
                        ]
                    )

                movies.append(self._to_response(pending.movie, pending.actor, pending.urlid))

            await self.task_run_repo.mark_emailed(task_id)
            await self.session.commit()

            selected_actor_names = [actor for actor, _ in selected_actors]
            missing_count = max(0, target_limit - len(movies))
            return {
                "task_id": task_id,
                "started_at": started_at.isoformat(),
                "count": len(movies),
                "selected_actors": selected_actor_names,
                "movies": [
                    {
                        "code": m.code,
                        "title": m.title,
                        "actor": m.actor,
                        "cover_url": m.cover_url,
                        "magnet": m.magnet,
                        "homepage": m.homepage,
                        "release_date": str(m.release_date) if m.release_date else None,
                    }
                    for m in movies
                ],
                "summary": {
                    "requested_count": target_limit,
                    "missing_count": missing_count,
                    "selected_actor_count": len(selected_actors),
                    "primary_hits": primary_inserted,
                    "supplement_hits": supplement_inserted,
                    "no_update_count": summary["no_update_count"],
                    "no_candidate_count": summary["no_candidate_count"],
                    "error_count": summary["error_count"],
                },
            }
        finally:
            await self.provider.close()
            await self.magnet_fetcher.close()

    async def _select_primary_actors(
        self,
        actors: list[tuple[str, str]],
        limit: int,
    ) -> list[tuple[str, str]]:
        previous_task_id = await self.task_actor_draw_repo.get_last_primary_task_id()
        previous_urlids = set()
        if previous_task_id is not None:
            previous_urlids = set(
                await self.task_actor_draw_repo.list_primary_urlids(previous_task_id)
            )

        available = [(actor, urlid) for actor, urlid in actors if urlid not in previous_urlids]
        fallback = [(actor, urlid) for actor, urlid in actors if urlid in previous_urlids]

        self.random.shuffle(available)
        self.random.shuffle(fallback)

        selected = available[:limit]
        if len(selected) < min(limit, len(actors)):
            selected.extend(fallback[: min(limit, len(actors)) - len(selected)])

        return selected

    async def _load_actor_contexts(
        self,
        actors: list[tuple[str, str]],
    ) -> list[ActorFetchContext]:
        semaphore = asyncio.Semaphore(MAX_CONCURRENT_ACTORS)

        async def load_one(actor: str, urlid: str) -> tuple[str, str, list[dict], str]:
            async with semaphore:
                cards, base_domain = await self.provider.fetch_actor_all_pages(
                    urlid=urlid,
                    max_pages=1,
                    start_page=1,
                )
                return actor, urlid, cards, base_domain

        loaded = await asyncio.gather(*(load_one(actor, urlid) for actor, urlid in actors))

        contexts: list[ActorFetchContext] = []
        for actor, urlid, cards, base_domain in loaded:
            last_sent_code = None
            state = await self.actor_fetch_state_repo.get(urlid)
            if state and state.last_sent_code:
                last_sent_code = state.last_sent_code
            else:
                last_record = await self.pushed_repo.get_actor_last_record(urlid)
                if last_record:
                    last_sent_code = last_record.code

            contexts.append(
                ActorFetchContext(
                    actor=actor,
                    urlid=urlid,
                    cards=cards,
                    base_domain=base_domain,
                    last_sent_code=last_sent_code,
                )
            )

        return contexts

    async def _collect_primary_movies(
        self,
        task_id: int,
        contexts: list[ActorFetchContext],
    ) -> tuple[list[PendingMovie], dict]:
        latest_codes = [ctx.cards[0]["code"] for ctx in contexts if ctx.cards]
        existing_latest_codes = await self.pushed_repo.get_existing_codes(latest_codes)

        pending_movies: list[PendingMovie] = []
        summary = {
            "no_update_count": 0,
            "no_candidate_count": 0,
            "error_count": 0,
        }

        for pick_order, ctx in enumerate(contexts, start=1):
            await self.actor_fetch_state_repo.touch_selection(
                urlid=ctx.urlid,
                actor=ctx.actor,
                task_id=task_id,
            )

            if not ctx.cards:
                summary["no_candidate_count"] += 1
                await self.task_actor_draw_repo.update_primary_result(
                    task_id=task_id,
                    urlid=ctx.urlid,
                    status="no_candidate",
                )
                continue

            latest_card = ctx.cards[0]
            latest_release_date = parse_date(latest_card.get("release_date"))

            if ctx.last_sent_code and latest_card["code"] == ctx.last_sent_code:
                summary["no_update_count"] += 1
                await self.task_actor_draw_repo.update_primary_result(
                    task_id=task_id,
                    urlid=ctx.urlid,
                    status="no_update",
                    movie_code=latest_card["code"],
                    movie_release_date=latest_release_date,
                )
                continue

            if latest_card["code"] in existing_latest_codes:
                summary["no_update_count"] += 1
                await self.task_actor_draw_repo.update_primary_result(
                    task_id=task_id,
                    urlid=ctx.urlid,
                    status="no_update",
                    movie_code=latest_card["code"],
                    movie_release_date=latest_release_date,
                )
                continue

            movie = await self._build_movie_candidate(latest_card, ctx.base_domain)
            if movie is None:
                summary["error_count"] += 1
                await self.task_actor_draw_repo.update_primary_result(
                    task_id=task_id,
                    urlid=ctx.urlid,
                    status="error",
                    movie_code=latest_card["code"],
                    movie_release_date=latest_release_date,
                )
                continue

            ctx.primary_movie = movie
            ctx.primary_release_date = movie.release_date
            pending_movies.append(
                PendingMovie(
                    movie=movie,
                    actor=ctx.actor,
                    urlid=ctx.urlid,
                    page_num=1,
                    pick_type="primary",
                    pick_order=pick_order,
                    source_card=latest_card,
                )
            )

        return pending_movies, summary

    async def _collect_supplement_movies(
        self,
        contexts: list[ActorFetchContext],
        primary_movies: list[PendingMovie],
        target: int,
        start_pick_order: int,
    ) -> list[PendingMovie]:
        if target <= 0:
            return []

        used_codes = {pending.movie.code for pending in primary_movies}
        existing_codes = await self.pushed_repo.get_existing_codes(
            [card["code"] for ctx in contexts for card in ctx.cards]
        )

        supplement_contexts = [ctx for ctx in contexts if ctx.primary_movie is not None]
        self.random.shuffle(supplement_contexts)

        supplements: list[PendingMovie] = []
        pick_order = start_pick_order

        while len(supplements) < target and supplement_contexts:
            progress = False
            for ctx in list(supplement_contexts):
                pending = await self._next_supplement_movie(
                    ctx,
                    used_codes=used_codes,
                    existing_codes=existing_codes,
                    pick_order=pick_order,
                )
                if pending is None:
                    supplement_contexts.remove(ctx)
                    continue

                supplements.append(pending)
                used_codes.add(pending.movie.code)
                pick_order += 1
                progress = True
                supplement_contexts.remove(ctx)

                if len(supplements) >= target:
                    break

            if not progress:
                break

            self.random.shuffle(supplement_contexts)

        return supplements

    async def _next_supplement_movie(
        self,
        ctx: ActorFetchContext,
        used_codes: set[str],
        existing_codes: set[str],
        pick_order: int,
    ) -> Optional[PendingMovie]:
        while ctx.supplement_cursor < len(ctx.cards):
            card = ctx.cards[ctx.supplement_cursor]
            ctx.supplement_cursor += 1

            code = card["code"]
            if code in used_codes or code in existing_codes:
                continue
            if ctx.last_sent_code and code == ctx.last_sent_code:
                continue

            movie = await self._build_movie_candidate(card, ctx.base_domain)
            if movie is None:
                continue

            return PendingMovie(
                movie=movie,
                actor=ctx.actor,
                urlid=ctx.urlid,
                page_num=card.get("page_num", 1),
                pick_type="supplement",
                pick_order=pick_order,
                source_card=card,
            )

        return None

    async def _build_movie_candidate(
        self,
        card: dict,
        base_domain: str,
    ) -> Optional[MovieCandidate]:
        magnet_results = await self.magnet_fetcher.fetch_batch(
            [card],
            base_domain,
            concurrency=1,
        )
        if not magnet_results:
            return None

        _, magnet = magnet_results[0]
        if not magnet:
            return None

        return MovieCandidate(
            code=card["code"],
            title=card.get("title"),
            magnet=magnet,
            cover_url=card.get("cover_url"),
            homepage=f"{base_domain}{card['detail_path']}",
            release_date=parse_date(card.get("release_date")),
            source="javdb",
        )

    async def _insert_movies(
        self,
        pending_movies: list[PendingMovie],
        task_id: int,
    ) -> set[str]:
        rows = [
            {
                "code": pending.movie.code,
                "actor": pending.actor,
                "urlid": pending.urlid,
                "title": pending.movie.title,
                "homepage": pending.movie.homepage,
                "magnet": pending.movie.magnet,
                "cover_url": pending.movie.cover_url,
                "release_date": pending.movie.release_date,
                "source": pending.movie.source,
                "task_id": task_id,
                "page_num": pending.page_num,
            }
            for pending in pending_movies
        ]

        return set(await self.pushed_repo.insert_many_ignore_conflict(rows))

    @staticmethod
    def _dedupe_actors(
        actors: list[tuple[str, str]],
    ) -> list[tuple[str, str]]:
        seen = set()
        unique = []
        for actor, urlid in actors:
            if urlid in seen:
                continue
            seen.add(urlid)
            unique.append((actor, urlid))
        return unique

    @staticmethod
    def _to_response(movie: MovieCandidate, actor: str, urlid: str) -> MovieResponse:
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

    @staticmethod
    def _empty_result(
        task_id: int,
        requested_count: int,
        started_at: datetime,
    ) -> dict:
        return {
            "task_id": task_id,
            "started_at": started_at.isoformat(),
            "count": 0,
            "selected_actors": [],
            "movies": [],
            "summary": {
                "requested_count": requested_count,
                "missing_count": requested_count,
                "selected_actor_count": 0,
                "primary_hits": 0,
                "supplement_hits": 0,
                "no_update_count": 0,
                "no_candidate_count": 0,
                "error_count": 0,
            },
        }
