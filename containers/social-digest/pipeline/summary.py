from __future__ import annotations

from collections import defaultdict

import requests

from models import PostItem
from settings import LLM_API_KEY, LLM_BASE_URL, LLM_MODEL
from utils import jitter_sleep


def group_posts_by_author(posts: list[PostItem]) -> dict[str, list[PostItem]]:
    grouped: dict[str, list[PostItem]] = defaultdict(list)
    for post in posts:
        grouped[post.author].append(post)
    for author in grouped:
        grouped[author].sort(key=lambda p: p.published_at, reverse=True)
    return dict(grouped)


def limit_posts_for_prompt(posts: list[PostItem], max_posts: int = 80, max_chars: int = 18000) -> list[PostItem]:
    selected: list[PostItem] = []
    total_chars = 0
    for post in posts:
        content = post.content[:500]
        item_text = f"[{post.author}] ({post.published_time_short}) {content}\n"
        if len(selected) >= max_posts:
            break
        if total_chars + len(item_text) > max_chars:
            break
        selected.append(post)
        total_chars += len(item_text)
    return selected


def generate_summary_prompt(posts: list[PostItem], report_date: str) -> str:
    if not posts:
        return f"{report_date} 没有新的动态。"

    limited_posts = limit_posts_for_prompt(posts)
    grouped = group_posts_by_author(limited_posts)

    prompt = f"你是一个专业的信息分析助手。以下是我关注的科技数码博主在 {report_date} 这一天发布的微博内容汇总。\n\n"
    prompt += "原始微博列表（已按时间从晚到早排序）：\n"
    for idx, post in enumerate(limited_posts, 1):
        prompt += f"{idx}. [{post.author}] ({post.published_time_short}) {post.content}\n"
        if post.url:
            prompt += f"   原文链接：{post.url}\n"

    prompt += "\n博主微博数量统计：\n"
    for author, author_posts in grouped.items():
        prompt += f"- {author}：{len(author_posts)}条微博\n"

    prompt += f"""

请输出一份结构化中文 Markdown 日报，并严格按照以下结构输出：

# {report_date} 科技微博日报

## 一、博主动态概览
先按“博主”分组总结，每个博主一个小节，并按当天微博发布时间从晚到早概括。

格式要求：
### 博主名（X条有效微博）
- 每条要点尽量在末尾附上对应微博时间，格式如：（12:12）
- 用 1~4 条要点总结该博主当天发布内容
- 如果同一博主多条微博围绕同一主题，合并总结，但可在一句里带多个时间
- 不要逐条复述微博原文，要提炼重点

## 二、分类总结
再按内容主题做跨博主分类归纳，分类包括但不限于：
- 数码新品与爆料
- 行业动态与高管发声
- 生活与杂谈
- 品牌活动

要求：
- 同一话题跨博主合并总结
- 每条结论后标注来源博主
- 如果某一类没有有效内容，可以省略

## 三、简短结尾
最后补一行：
已处理 N 条有效微博，涉及 M 位博主。
"""
    return prompt.strip()


def call_llm(prompt: str) -> str:
    if not LLM_BASE_URL or not LLM_API_KEY or not LLM_MODEL:
        return "LLM 未配置，暂时无法生成聚类总结。"

    payload = {
        "model": LLM_MODEL,
        "messages": [
            {"role": "system", "content": "你是一个专业中文科技资讯编辑。"},
            {"role": "user", "content": prompt},
        ],
        "temperature": 0.4,
    }
    headers = {
        "Authorization": f"Bearer {LLM_API_KEY}",
        "Content-Type": "application/json",
    }

    last_error = None
    for _ in range(3):
        try:
            resp = requests.post(LLM_BASE_URL, headers=headers, json=payload, timeout=120)
            resp.raise_for_status()
            data = resp.json()
            return data["choices"][0]["message"]["content"].strip()
        except Exception as e:
            last_error = e
            jitter_sleep()
    return f"LLM 调用失败：{last_error}"


def build_fallback_report(posts: list[PostItem], report_date: str, llm_error: str | None = None) -> str:
    lines = [f"{report_date} 科技微博日报", "", "模型总结失败，以下为原始微博摘录：", ""]
    grouped = group_posts_by_author(posts)
    for author, author_posts in grouped.items():
        lines.append(f"## {author}（{len(author_posts)}条有效微博）")
        for post in author_posts[:5]:
            lines.append(f"- {post.published_time_short} {post.content[:120]}")
        lines.append("")
    if llm_error:
        lines.append(f"模型错误：{llm_error}")
    return "\n".join(lines)
