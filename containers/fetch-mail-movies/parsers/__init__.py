"""
JavDB HTML 解析器
"""
from parsers.javdb_parser import (
    parse_actor_page,
    parse_card,
    parse_detail_page,
    score_magnet,
)

__all__ = ["parse_actor_page", "parse_card", "parse_detail_page", "score_magnet"]
