from __future__ import annotations

from datetime import datetime, timedelta

from fastapi import FastAPI, Header, HTTPException, Query
from pydantic import BaseModel, Field

from config_loader import get_enabled_weibo_accounts
from outputs.feishu import build_feishu_card
from outputs.mail import build_email_html
from pipeline.summary import build_fallback_report, call_llm, generate_summary_prompt, group_posts_by_author
from settings import RSSHUB_HOST, SERVICE_API_KEY
from sources.weibo import collect_weibo_posts, collect_weibo_posts_in_window
from utils import TZ, get_report_window

app = FastAPI(title="social-digest", version="0.1.0")


class SummarizeRequest(BaseModel):
    author: str | None = None
    date: str | None = None
    hours: int | None = Field(default=None, ge=1, le=168)
    limit: int = Field(default=20, ge=1, le=100)
    use_llm: bool = True


def check_api_key(x_api_key: str | None):
    if SERVICE_API_KEY and x_api_key != SERVICE_API_KEY:
        raise HTTPException(status_code=401, detail="Unauthorized")


def _serialize_posts_by_author(posts_by_author: dict) -> dict[str, list[dict]]:
    return {author: [post.to_dict() for post in posts] for author, posts in posts_by_author.items()}


def _parse_query_window(date: str | None = None, hours: int | None = None) -> tuple[datetime, datetime, str]:
    if date and hours:
        raise HTTPException(status_code=400, detail="date 和 hours 只能二选一")

    if date:
        try:
            target_date = datetime.strptime(date, "%Y-%m-%d").date()
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="date 必须是 YYYY-MM-DD") from exc

        start_time = TZ.localize(datetime.combine(target_date, datetime.min.time()))
        end_time = TZ.localize(datetime.combine(target_date, datetime.max.time()))
        return start_time, end_time, target_date.strftime("%Y-%m-%d")

    now = datetime.now(TZ)
    delta_hours = hours or 24
    start_time = now - timedelta(hours=delta_hours)
    return start_time, now, f"last_{delta_hours}_hours"


def _resolve_accounts(author: str | None) -> dict[str, str]:
    accounts = get_enabled_weibo_accounts()
    if not author:
        return accounts

    exact_match = {name: uid for name, uid in accounts.items() if name == author}
    if exact_match:
        return exact_match

    fuzzy_match = {name: uid for name, uid in accounts.items() if author in name}
    if fuzzy_match:
        return fuzzy_match

    raise HTTPException(status_code=404, detail=f"未找到作者: {author}")


def _collect_posts_for_query(author: str | None, date: str | None, hours: int | None):
    accounts = _resolve_accounts(author)
    start_time, end_time, window_label = _parse_query_window(date=date, hours=hours)
    bloggers, posts, errors = collect_weibo_posts_in_window(start_time, end_time, accounts=accounts)
    posts_by_author = group_posts_by_author(posts)
    return bloggers, posts, posts_by_author, errors, start_time, end_time, window_label


@app.get("/health")
def health():
    target_date, start_time, end_time = get_report_window()
    accounts = get_enabled_weibo_accounts()
    return {
        "ok": True,
        "service": "social-digest",
        "report_date": str(target_date),
        "window_start": start_time.isoformat(),
        "window_end": end_time.isoformat(),
        "rsshub_host": RSSHUB_HOST,
        "blogger_count": len(accounts),
        "enabled_bloggers": list(accounts.keys()),
    }


@app.get("/authors")
def authors(x_api_key: str | None = Header(default=None)):
    check_api_key(x_api_key)
    accounts = get_enabled_weibo_accounts()
    return {
        "ok": True,
        "count": len(accounts),
        "authors": [{"name": name, "author_id": uid, "platform": "weibo"} for name, uid in accounts.items()],
    }


@app.get("/posts")
def posts(
    x_api_key: str | None = Header(default=None),
    author: str | None = Query(default=None),
    date: str | None = Query(default=None),
    hours: int | None = Query(default=24, ge=1, le=168),
    limit: int = Query(default=20, ge=1, le=100),
):
    check_api_key(x_api_key)
    bloggers, matched_posts, posts_by_author, errors, start_time, end_time, window_label = _collect_posts_for_query(
        author=author,
        date=date,
        hours=hours,
    )

    limited_posts = matched_posts[:limit]
    limited_grouped = group_posts_by_author(limited_posts)

    return {
        "ok": True,
        "query": {
            "author": author,
            "date": date,
            "hours": None if date else hours,
            "limit": limit,
            "window": window_label,
            "window_start": start_time.isoformat(),
            "window_end": end_time.isoformat(),
        },
        "matched_authors": list(bloggers.keys()),
        "post_count": len(matched_posts),
        "error_count": len(errors),
        "errors": errors,
        "posts": [post.to_dict() for post in limited_posts],
        "posts_by_author": _serialize_posts_by_author(limited_grouped),
        "has_more": len(matched_posts) > len(limited_posts),
    }


@app.post("/summarize")
def summarize(request: SummarizeRequest, x_api_key: str | None = Header(default=None)):
    check_api_key(x_api_key)
    bloggers, matched_posts, posts_by_author, errors, start_time, end_time, window_label = _collect_posts_for_query(
        author=request.author,
        date=request.date,
        hours=request.hours,
    )

    selected_posts = matched_posts[: request.limit]
    selected_by_author = group_posts_by_author(selected_posts)

    if not selected_posts:
        summary = "没有匹配到有效微博。"
    elif request.use_llm:
        report_label = request.date or window_label
        prompt = generate_summary_prompt(selected_posts, report_label)
        summary = call_llm(prompt)
        title = f"{report_label} 科技微博日报"
        if summary.startswith("LLM 调用失败：") or summary.startswith("LLM 未配置"):
            summary = build_fallback_report(selected_posts, report_label, summary)
        elif title not in summary:
            summary = f"{title}\n\n{summary}"
    else:
        summary = build_fallback_report(selected_posts, request.date or window_label)

    if errors:
        summary += "\n\n---\n抓取异常账号：\n"
        for err in errors:
            summary += f"- {err}\n"

    return {
        "ok": True,
        "query": {
            "author": request.author,
            "date": request.date,
            "hours": None if request.date else request.hours,
            "limit": request.limit,
            "use_llm": request.use_llm,
            "window": window_label,
            "window_start": start_time.isoformat(),
            "window_end": end_time.isoformat(),
        },
        "matched_authors": list(bloggers.keys()),
        "post_count": len(selected_posts),
        "error_count": len(errors),
        "errors": errors,
        "posts": [post.to_dict() for post in selected_posts],
        "posts_by_author": _serialize_posts_by_author(selected_by_author),
        "summary": summary,
        "report_markdown": summary,
    }


@app.post("/run")
def run(x_api_key: str | None = Header(default=None)):
    check_api_key(x_api_key)

    bloggers, posts, errors, report_date_str = collect_weibo_posts()
    posts_by_author = group_posts_by_author(posts)

    if not posts:
        summary = f"{report_date_str} 科技微博日报\n\n{report_date_str} 全天没有抓取到有效微博更新。"
        if errors:
            summary += "\n\n---\n抓取异常账号：\n"
            for err in errors:
                summary += f"- {err}\n"
        email_html = build_email_html(report_date_str, posts_by_author, summary)
        return {
            "ok": True,
            "report_date": report_date_str,
            "blogger_count": len(bloggers),
            "enabled_bloggers": list(bloggers.keys()),
            "post_count": 0,
            "error_count": len(errors),
            "errors": errors,
            "posts_by_author": _serialize_posts_by_author(posts_by_author),
            "report_markdown": summary,
            "feishu_card": build_feishu_card(report_date_str, summary, posts_by_author),
            "email_html": email_html,
        }

    prompt = generate_summary_prompt(posts, report_date_str)
    summary = call_llm(prompt)

    title = f"{report_date_str} 科技微博日报"
    if summary.startswith("LLM 调用失败：") or summary.startswith("LLM 未配置"):
        summary = build_fallback_report(posts, report_date_str, summary)
    elif title not in summary:
        summary = f"{title}\n\n{summary}"

    if errors:
        summary += "\n\n---\n抓取异常账号：\n"
        for err in errors:
            summary += f"- {err}\n"
    email_html = build_email_html(report_date_str, posts_by_author, summary)

    return {
        "ok": True,
        "report_date": report_date_str,
        "blogger_count": len(bloggers),
        "enabled_bloggers": list(bloggers.keys()),
        "post_count": len(posts),
        "error_count": len(errors),
        "errors": errors,
        "posts_by_author": _serialize_posts_by_author(posts_by_author),
        "report_markdown": summary,
        "feishu_card": build_feishu_card(report_date_str, summary, posts_by_author),
        "email_html": email_html,
    }
