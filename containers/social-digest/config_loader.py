from __future__ import annotations

from typing import Any

import yaml

from settings import CONFIG_PATH


def load_sources_config() -> dict[str, Any]:
    if not CONFIG_PATH.exists():
        return {"sources": {}}
    with CONFIG_PATH.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {"sources": {}}


def get_enabled_weibo_accounts() -> dict[str, str]:
    config = load_sources_config()
    weibo = config.get("sources", {}).get("weibo", {})
    if not weibo.get("enabled", False):
        return {}
    accounts = weibo.get("accounts", {})
    return accounts if isinstance(accounts, dict) else {}
