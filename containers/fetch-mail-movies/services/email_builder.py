"""
邮件内容构建器
"""
from typing import Any
from db.models.pushed_movie import PushedMovie
from utils.html_templates import build_email_html


class EmailBuilder:
    """将 PushedMovie 转换为邮件数据并生成 HTML"""

    @staticmethod
    def movie_to_data(movie: PushedMovie, cid: str) -> dict[str, Any]:
        """PushedMovie → 邮件模板 dict"""
        return {
            "code": movie.code,
            "actor": movie.actor,
            "title": movie.title,
            "release_date": str(movie.release_date) if movie.release_date else None,
            "homepage": movie.homepage,
            "magnet": movie.magnet,
            "cid": cid,
        }

    @staticmethod
    def build_html(movie_data: list[dict[str, Any]], task_id: int) -> str:
        """电影数据列表 + task_id → HTML 邮件正文"""
        return build_email_html(movie_data, task_id)
