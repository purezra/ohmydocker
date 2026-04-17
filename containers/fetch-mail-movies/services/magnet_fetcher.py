"""
并发磁力链接获取器（使用 curl 绕过 Cloudflare）
"""
import asyncio
import logging
from typing import Optional
from core.config import get_settings
from parsers.javdb_parser import parse_detail_page

logger = logging.getLogger(__name__)


class MagnetFetcher:
    """并发磁力链接获取"""

    def __init__(self):
        self._settings = get_settings()
        self._last_request_time = 0.0

    async def close(self):
        pass

    def _check_cf_challenge(self, html: str) -> bool:
        if "Just a moment" in html and "challenge-platform" in html:
            return True
        if "cf-browser-verification" in html:
            return True
        if "<title>Just a moment...</title>" in html:
            return True
        return False

    async def _throttle(self):
        now = asyncio.get_event_loop().time()
        elapsed = now - self._last_request_time
        interval = self._settings.JAVDB_MIN_REQUEST_INTERVAL
        if elapsed < interval:
            await asyncio.sleep(interval - elapsed)
        self._last_request_time = asyncio.get_event_loop().time()

    async def _curl_fetch(self, url: str) -> Optional[tuple[str, int]]:
        """使用 curl 请求 URL，返回 (html, status_code)"""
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

    async def fetch_batch(
        self,
        cards: list[dict],
        base_domain: str,
        concurrency: int = 3,
    ) -> list[tuple[dict, Optional[str]]]:
        """
        并发获取一批卡片的磁力链接（保留原始顺序）

        Returns:
            [(card, magnet_or_none), ...] — 与输入 cards 顺序一致
        """
        if not cards:
            return []

        semaphore = asyncio.Semaphore(concurrency)

        async def fetch_one(card: dict) -> tuple[dict, Optional[str]]:
            async with semaphore:
                magnet = await self._fetch_one(card, base_domain)
                return (card, magnet)

        results = await asyncio.gather(
            *[fetch_one(card) for card in cards],
            return_exceptions=True,
        )

        output = []
        for result in results:
            if isinstance(result, Exception):
                logger.warning(f"磁链获取异常: {result}")
                output.append((cards[len(output)], None))
            else:
                output.append(result)

        return output

    async def _fetch_one(self, card: dict, base_domain: str) -> Optional[str]:
        """获取单个卡片的最佳磁链"""
        await self._throttle()

        domains_to_try = [base_domain] + [
            d for d in self._settings.JAVDB_DOMAINS if d != base_domain
        ]

        for domain in domains_to_try:
            url = f"{domain}{card['detail_path']}"
            result = await self._curl_fetch(url)
            if result is None:
                continue
            html, status_code = result
            if status_code == 200 and not self._check_cf_challenge(html):
                return parse_detail_page(html)

        return None
