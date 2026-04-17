"""
日期解析工具
"""
from datetime import date, datetime
from typing import Optional
import logging

logger = logging.getLogger(__name__)


def parse_date(date_str: Optional[str]) -> Optional[date]:
    """
    解析 YYYY-MM-DD 格式日期字符串，失败返回 None 并记录日志
    """
    if not date_str:
        return None
    try:
        return datetime.strptime(date_str, "%Y-%m-%d").date()
    except ValueError:
        logger.debug(f"日期解析失败: {date_str}")
        return None
