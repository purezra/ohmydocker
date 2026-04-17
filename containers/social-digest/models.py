from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class PostItem:
    platform: str
    author: str
    author_id: str
    published_at: str
    published_time_short: str
    content: str
    url: str
    images: list[str] = field(default_factory=list)
    raw: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
