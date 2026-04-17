from __future__ import annotations

from datetime import datetime
from typing import Any

import feedparser
import pytz
import requests
from bs4 import BeautifulSoup

from config_loader import get_enabled_weibo_accounts
from models import PostItem
from settings import RSSHUB_HOST
from utils import TZ, clean_html, extract_images, get_report_window, jitter_sleep


def _parse_entry_time(entry: Any) -> datetime | None:
    if getattr(entry, "published_parsed", None):
        dt = datetime.fromtimestamp(__import__("time").mktime(entry.published_parsed), tz=pytz.utc)
        return dt.astimezone(TZ)
    if getattr(entry, "updated_parsed", None):
        dt = datetime.fromtimestamp(__import__("time").mktime(entry.updated_parsed), tz=pytz.utc)
        return dt.astimezone(TZ)
    return None


def _fetch_rss_content(url: str, retries: int = 5, timeout: int = 25) -> tuple[str | None, str | None]:
    headers = {
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
        "Accept": "application/rss+xml, application/xml, text/xml;q=0.9, */*;q=0.8",
    }
    last_error = None
    for attempt in range(1, retries + 1):
        try:
            resp = requests.get(url, headers=headers, timeout=timeout)
            content_type = (resp.headers.get("content-type") or "").lower()
            if resp.status_code != 200:
                last_error = f"HTTP {resp.status_code}"
                jitter_sleep(max_seconds=min(4.0, 1.2 * attempt + 1.0), min_seconds=1.0)
                continue
            if "html" in content_type:
                soup = BeautifulSoup(resp.text[:1200], "html.parser")
                code = soup.find("code")
                last_error = f"RSSHub错误页: {code.get_text(' ', strip=True)}" if code else "RSSHub返回HTML错误页"
                jitter_sleep(max_seconds=min(4.0, 1.2 * attempt + 1.0), min_seconds=1.0)
                continue
            head = resp.text[:300]
            if not resp.text.strip().startswith("<?xml") and "<rss" not in head and "<feed" not in head:
                last_error = "返回内容不是有效XML/RSS"
                jitter_sleep(max_seconds=min(4.0, 1.2 * attempt + 1.0), min_seconds=1.0)
                continue
            return resp.text, None
        except Exception as e:
            last_error = str(e)
            jitter_sleep(max_seconds=min(4.0, 1.2 * attempt + 1.0), min_seconds=1.0)
    return None, last_error


def collect_weibo_posts_in_window(
    start_time: datetime,
    end_time: datetime,
    accounts: dict[str, str] | None = None,
) -> tuple[dict[str, str], list[PostItem], list[str]]:
    accounts = accounts or get_enabled_weibo_accounts()
    posts: list[PostItem] = []
    errors: list[str] = []

    for author, uid in accounts.items():
        rss_url = f"{RSSHUB_HOST}/weibo/user/{uid}?readable=1&addLinkForPics=1"
        rss_text, fetch_error = _fetch_rss_content(rss_url)
        if not rss_text:
            errors.append(f"{author}: {fetch_error}")
            jitter_sleep()
            continue

        feed = feedparser.parse(rss_text)
        if getattr(feed, "bozo", 0):
            bozo_exception = getattr(feed, "bozo_exception", None)
            if bozo_exception:
                errors.append(f"{author}: RSS解析异常 {bozo_exception}")
                jitter_sleep()
                continue

        for entry in feed.entries:
            published_time = _parse_entry_time(entry)
            if not published_time or not (start_time <= published_time <= end_time):
                continue

            summary_html = getattr(entry, "summary", "")
            content = clean_html(summary_html) or clean_html(getattr(entry, "title", ""))
            if not content:
                continue

            posts.append(
                PostItem(
                    platform="weibo",
                    author=author,
                    author_id=uid,
                    published_at=published_time.strftime("%Y-%m-%d %H:%M"),
                    published_time_short=published_time.strftime("%H:%M"),
                    content=content,
                    url=getattr(entry, "link", ""),
                    images=extract_images(summary_html),
                    raw={"title": getattr(entry, "title", ""), "summary_html": summary_html},
                )
            )
        jitter_sleep()

    posts.sort(key=lambda p: p.published_at, reverse=True)
    return accounts, posts, errors


def collect_weibo_posts() -> tuple[dict[str, str], list[PostItem], list[str], str]:
    target_date, start_time, end_time = get_report_window()
    accounts, posts, errors = collect_weibo_posts_in_window(start_time, end_time)
    return accounts, posts, errors, target_date.strftime("%Y-%m-%d")
