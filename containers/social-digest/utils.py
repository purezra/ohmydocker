from __future__ import annotations

import random
import time
from datetime import datetime, timedelta
from urllib.parse import urlparse

import pytz
from bs4 import BeautifulSoup


TZ = pytz.timezone("Asia/Shanghai")


def jitter_sleep(max_seconds: float = 4.0, min_seconds: float = 0.8) -> None:
    time.sleep(random.uniform(min_seconds, max_seconds))


def get_report_window() -> tuple[datetime.date, datetime, datetime]:
    now = datetime.now(TZ)
    target_date = (now - timedelta(days=1)).date()
    start = TZ.localize(datetime.combine(target_date, datetime.min.time()))
    end = TZ.localize(datetime.combine(target_date, datetime.max.time()))
    return target_date, start, end


def clean_html(html: str) -> str:
    if not html:
        return ""
    soup = BeautifulSoup(html, "html.parser")
    return soup.get_text("\n", strip=True).strip()


def extract_images(html: str) -> list[str]:
    if not html:
        return []
    soup = BeautifulSoup(html, "html.parser")
    images: list[str] = []
    for img in soup.find_all("img"):
        src = normalize_media_url((img.get("src") or "").strip())
        if src and src not in images:
            images.append(src)
    return images


def normalize_media_url(url: str) -> str:
    if not url:
        return ""
    if url.startswith("//"):
        return f"https:{url}"
    parsed = urlparse(url)
    if not parsed.scheme and parsed.netloc:
        return f"https://{parsed.netloc}{parsed.path}"
    if parsed.scheme == "http":
        return url.replace("http://", "https://", 1)
    return url
