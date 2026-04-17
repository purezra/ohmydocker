from __future__ import annotations

from models import PostItem


def extract_sections_from_markdown(markdown_text: str) -> list[dict]:
    sections = []
    current = None
    for line in markdown_text.splitlines():
        text = line.strip()
        if not text:
            continue
        if text.startswith("## "):
            if current:
                sections.append(current)
            current = {"title": text[3:].strip(), "lines": []}
        elif current:
            current["lines"].append(text)
    if current:
        sections.append(current)
    return sections


def build_feishu_card(report_date_str: str, report_markdown: str, posts_by_author: dict[str, list[PostItem]]) -> dict:
    elements = []

    for author, author_posts in posts_by_author.items():
        elements.append({"tag": "markdown", "content": f"**{author}（{len(author_posts)}条）**"})
        for post in author_posts[:5]:
            line = f"- {post.published_time_short} {post.content[:120]}"
            if post.url:
                line += f" [查看原文]({post.url})"
            elements.append(
                {
                    "tag": "div",
                    "text": {
                        "tag": "lark_md",
                        "content": line,
                    },
                }
            )
        elements.append({"tag": "hr"})

    sections = extract_sections_from_markdown(report_markdown)
    for section in sections:
        if section["title"] == "一、博主动态概览":
            continue
        elements.append({"tag": "markdown", "content": f"**{section['title']}**"})
        body = "\n".join(section["lines"])
        if body:
            elements.append(
                {
                    "tag": "div",
                    "text": {
                        "tag": "lark_md",
                        "content": body,
                    },
                }
            )

    return {
        "msg_type": "interactive",
        "card": {
            "config": {"wide_screen_mode": True},
            "header": {
                "title": {
                    "tag": "plain_text",
                    "content": f"{report_date_str} 科技微博日报",
                }
            },
            "elements": elements[:30],
        },
    }
