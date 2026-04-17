"""
JavDB Provider — HTTP 调度层（解析委托给 scraping/parsers）
"""
import asyncio
import logging
import subprocess
from typing import Optional
from bs4 import BeautifulSoup
from services.providers.base import Provider
from parsers.javdb_parser import parse_actor_page
from core.config import get_settings

logger = logging.getLogger(__name__)

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8",
    "Accept-Language": "ja,en-US;q=0.9,en;q=0.8,zh-CN;q=0.7,zh;q=0.6",
    "Accept-Encoding": "gzip, deflate",
    "Cache-Control": "max-age=0",
    "Connection": "keep-alive",
    "Referer": "https://javdb.com/",
    "Sec-Ch-Ua": '"Not_A Brand";v="8", "Chromium";v="120", "Google Chrome";v="120"',
    "Sec-Ch-Ua-Mobile": "?0",
    "Sec-Ch-Ua-Platform": '"Windows"',
    "Sec-Fetch-Dest": "document",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "same-origin",
    "Sec-Fetch-User": "?1",
    "Upgrade-Insecure-Requests": "1",
}


class JavDBProvider(Provider):
    """JavDB HTTP 调度层（使用 curl 绕过 Cloudflare）"""

    def __init__(self):
        self._settings = get_settings()
        self._last_request_time = 0.0

    async def close(self):
        pass

    async def _throttle(self):
        now = asyncio.get_event_loop().time()
        elapsed = now - self._last_request_time
        interval = self._settings.JAVDB_MIN_REQUEST_INTERVAL
        if elapsed < interval:
            await asyncio.sleep(interval - elapsed)
        self._last_request_time = asyncio.get_event_loop().time()

    def _get_headers(self) -> dict:
        headers = HEADERS.copy()
        if self._settings.JAVDB_COOKIE:
            headers["Cookie"] = self._settings.JAVDB_COOKIE
        return headers

    def _check_cf_challenge(self, html: str) -> bool:
        if "Just a moment" in html and "challenge-platform" in html:
            return True
        if "cf-browser-verification" in html:
            return True
        if "<title>Just a moment...</title>" in html:
            return True
        return False

    async def _fetch_page(
        self, url: str, headers: dict
    ) -> Optional[tuple[str, int]]:
        """使用 curl 请求单个 URL，返回 (html, status_code)"""
        cookie = self._settings.JAVDB_COOKIE or ""
        cmd = [
            "curl", "-s", "-L",
            "--max-time", "20",
            "-H", f"Cookie: {cookie}",
            "-H", "User-Agent: Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "-w", "\n%{http_code}",
            url,
        ]
        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, _ = await proc.communicate()
            output = stdout.decode("utf-8", errors="replace")
            # Last line is the HTTP status code
            parts = output.rsplit("\n", 1)
            if len(parts) == 2:
                html, code_str = parts
                try:
                    status_code = int(code_str.strip())
                except ValueError:
                    status_code = 0
            else:
                html = output
                status_code = 0
            return (html, status_code)
        except Exception:
            return None

    async def fetch_movies(
        self, actor: str, urlid: str, limit: int
    ):
        """Provider 接口 — 完整抓取（留空，Coordinator 不使用此方法）"""
        raise NotImplementedError("使用 ScraperCoordinator.fetch() 代替")

    async def fetch_first_movie_code(
        self, urlid: str
    ) -> tuple[Optional[str], str]:
        """
        获取演员第一页第一个有磁链影片的番号（用于智能跳页判断）
        """
        html, base_domain = await self._fetch_actor_page(urlid, page=1)
        if not html:
            return None, ""

        cards = parse_actor_page(html, base_domain)
        if cards:
            return cards[0]["code"], base_domain
        return None, base_domain

    async def fetch_actor_all_pages(
        self, urlid: str, max_pages: int = 3, start_page: int = 1
    ) -> tuple[list[dict], str]:
        """
        抓取演员多页影片列表

        Returns:
            (cards_with_page_num, base_domain)
            cards: [{code, title, release_date, detail_path, cover_url, has_magnet, page_num}, ...]
        """
        all_cards = []
        base_domain = ""

        for page in range(start_page, start_page + max_pages):
            html, domain = await self._fetch_actor_page(urlid, page)
            if not html:
                break

            if page == start_page:
                base_domain = domain

            cards = parse_actor_page(html, domain)
            if not cards:
                break

            for card in cards:
                card["page_num"] = page
            all_cards.extend(cards)
            logger.debug(
                f"[JavDB] 第 {page} 页找到 {len(cards)} 个有磁链影片，累计 {len(all_cards)}"
            )

            soup = BeautifulSoup(html, "lxml")
            next_page = soup.select_one("a.pagination-next")
            if not next_page or "disabled" in next_page.get("class", []):
                break

        return all_cards, base_domain

    async def _fetch_actor_page(
        self, urlid: str, page: int = 1
    ) -> tuple[Optional[str], str]:
        """抓取演员页面"""
        await self._throttle()
        headers = self._get_headers()

        for domain in self._settings.JAVDB_DOMAINS:
            url = f"{domain}/actors/{urlid}?page={page}&sort_type=date"
            result = await self._fetch_page(url, headers)
            if result is None:
                logger.warning(f"[JavDB] {domain} 请求失败")
                continue

            html, status_code = result

            if status_code == 200:
                if self._check_cf_challenge(html):
                    logger.warning(f"[JavDB] {domain} 被 CF 拦截")
                    continue
                return html, domain
            elif status_code == 404:
                logger.error(f"[JavDB] 演员 {urlid} 不存在")
                return None, ""

        logger.error(f"[JavDB] 所有域名请求失败: {urlid}")
        return None, ""
