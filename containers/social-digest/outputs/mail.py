from __future__ import annotations

import os
import re
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

import requests

from models import PostItem
from utils import normalize_media_url


def _env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


def _is_resend_configured() -> bool:
    return bool(_env("RESEND_API_KEY") and _env("MAIL_TO"))


def _is_smtp_configured() -> bool:
    return all(
        [
            _env("SMTP_HOST"),
            _env("SMTP_PORT"),
            _env("SMTP_USER"),
            _env("SMTP_PASS"),
            _env("SMTP_FROM"),
            _env("MAIL_TO"),
        ]
    )


def escape_html(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def render_inline_markdown(text: str) -> str:
    html = escape_html(text)
    html = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", html)
    html = re.sub(
        r"\[([^\]]+)\]\((https?://[^)]+)\)",
        r'<a href="\2" style="color:#2563eb; text-decoration:none;">\1</a>',
        html,
    )
    html = re.sub(
        r"(?<![\"'=])(https?://[^\s<]+)",
        r'<a href="\1" style="color:#2563eb; text-decoration:none;">\1</a>',
        html,
    )
    return html


def markdown_to_basic_html(markdown_text: str) -> str:
    lines = markdown_text.splitlines()
    html_parts = []
    in_list = False
    for raw in lines:
        line = raw.strip()
        if not line:
            if in_list:
                html_parts.append("</ul>")
                in_list = False
            continue
        if line.startswith("# "):
            if in_list:
                html_parts.append("</ul>")
                in_list = False
            html_parts.append(f"<h1 style='font-size:28px; margin:0 0 14px;'>{render_inline_markdown(line[2:])}</h1>")
        elif line.startswith("## "):
            if in_list:
                html_parts.append("</ul>")
                in_list = False
            html_parts.append(f"<h2 style='font-size:20px; margin:22px 0 10px;'>{render_inline_markdown(line[3:])}</h2>")
        elif line.startswith("### "):
            if in_list:
                html_parts.append("</ul>")
                in_list = False
            html_parts.append(f"<h3 style='font-size:17px; margin:18px 0 8px;'>{render_inline_markdown(line[4:])}</h3>")
        elif line.startswith("- "):
            if not in_list:
                html_parts.append("<ul style='margin:8px 0 14px 20px; padding:0;'>")
                in_list = True
            html_parts.append(f"<li style='margin:8px 0; line-height:1.8;'>{render_inline_markdown(line[2:])}</li>")
        else:
            if in_list:
                html_parts.append("</ul>")
                in_list = False
            html_parts.append(f"<p style='margin:10px 0; line-height:1.85;'>{render_inline_markdown(line)}</p>")
    if in_list:
        html_parts.append("</ul>")
    return "".join(html_parts)


def build_email_html(report_date_str: str, posts_by_author: dict[str, list[PostItem]], report_markdown: str) -> str:
    summary_html = markdown_to_basic_html(report_markdown)
    author_blocks = []
    for author, posts in posts_by_author.items():
        post_items = []
        for post in posts:
            image_html = ""
            if post.images:
                image_url = normalize_media_url(post.images[0])
                image_html = f"""
                <div style="margin:12px 0 0 0;">
                  <img src="{image_url}" alt="{escape_html(author)}" style="width:100%; max-width:520px; height:auto; border-radius:12px; display:block; border:1px solid #e5e7eb;" />
                  <div style="margin-top:8px; font-size:12px;">
                    <a href="{image_url}" style="color:#2563eb; text-decoration:none;">查看图片</a>
                  </div>
                </div>
                """
            source_html = ""
            if post.url:
                source_html = f"""
                <div style="margin-top:10px;">
                  <a href="{post.url}" style="display:inline-block; padding:8px 14px; border-radius:999px; background:#111827; color:#ffffff; text-decoration:none; font-size:13px;">查看原文</a>
                </div>
                """
            post_items.append(
                f"""
                <div style="padding:16px 0; border-bottom:1px solid #e5e7eb;">
                  <div style="font-size:12px; color:#6b7280; margin-bottom:8px;">{post.published_time_short}</div>
                  <div style="font-size:15px; line-height:1.75; color:#111827;">{render_inline_markdown(post.content)}</div>
                  {image_html}
                  {source_html}
                </div>
                """
            )
        author_blocks.append(
            f"""
            <section style="margin: 28px 0; background:#ffffff; border:1px solid #e5e7eb; border-radius:18px; padding:24px;">
              <div style="font-size:22px; font-weight:700; color:#111827; margin-bottom:6px;">{escape_html(author)}</div>
              <div style="font-size:13px; color:#6b7280; margin-bottom:8px;">共 {len(posts)} 条，按时间从晚到早排列</div>
              {''.join(post_items)}
            </section>
            """
        )

    return f"""
    <!DOCTYPE html>
    <html lang="zh-CN">
    <head>
      <meta charset="UTF-8" />
      <meta name="viewport" content="width=device-width, initial-scale=1.0" />
      <title>{report_date_str} 科技微博日报</title>
    </head>
    <body style="margin:0; padding:0; background:#f3f4f6; color:#111827; font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,'PingFang SC','Microsoft YaHei',sans-serif;">
      <div style="max-width:920px; margin:0 auto; padding:32px 20px 64px;">
        <div style="background:linear-gradient(135deg, #111827 0%, #1f2937 100%); color:#ffffff; border-radius:24px; padding:32px 28px; margin-bottom:28px;">
          <div style="font-size:13px; letter-spacing:0.08em; opacity:0.75; text-transform:uppercase;">Daily Digest</div>
          <h1 style="margin:12px 0 8px; font-size:34px; line-height:1.2;">{report_date_str} 科技微博日报</h1>
          <div style="font-size:15px; opacity:0.85;">按博主聚合 + 分类总结</div>
        </div>
        <section style="background:#ffffff; border:1px solid #e5e7eb; border-radius:18px; padding:24px; margin-bottom:28px;">
          <div style="font-size:24px; font-weight:700; margin-bottom:18px;">分类总结</div>
          <div style="font-size:15px; line-height:1.8; color:#111827;">{summary_html}</div>
        </section>
        <section>
          <div style="font-size:24px; font-weight:700; color:#111827; margin: 0 0 16px 4px;">博主动态概览</div>
          {''.join(author_blocks)}
        </section>
        <div style="margin-top:36px; text-align:center; font-size:12px; color:#9ca3af;">本邮件由 social-digest 自动生成</div>
      </div>
    </body>
    </html>
    """


def send_report_email(report_date_str: str, posts_by_author: dict[str, list[PostItem]], report_markdown: str) -> bool:
    if not posts_by_author:
        return False
    if _is_resend_configured():
        return _send_via_resend(report_date_str, posts_by_author, report_markdown)
    if _is_smtp_configured():
        return _send_via_smtp(report_date_str, posts_by_author, report_markdown)
    return False


def _send_via_resend(report_date_str: str, posts_by_author: dict[str, list[PostItem]], report_markdown: str) -> bool:
    html_content = build_email_html(report_date_str, posts_by_author, report_markdown)
    response = requests.post(
        "https://api.resend.com/emails",
        headers={
            "Authorization": f"Bearer {_env('RESEND_API_KEY')}",
            "Content-Type": "application/json",
        },
        json={
            "from": _env("EMAIL_FROM") or "onboarding@resend.dev",
            "to": [_env("MAIL_TO")],
            "subject": f"【微博日报】{report_date_str} 科技微博日报",
            "html": html_content,
        },
        timeout=120,
    )
    return response.status_code == 200


def _send_via_smtp(report_date_str: str, posts_by_author: dict[str, list[PostItem]], report_markdown: str) -> bool:
    msg = MIMEMultipart("alternative")
    msg["Subject"] = f"【微博日报】{report_date_str} 科技微博日报"
    msg["From"] = _env("SMTP_FROM")
    msg["To"] = _env("MAIL_TO")
    msg.attach(MIMEText(build_email_html(report_date_str, posts_by_author, report_markdown), "html", "utf-8"))

    smtp_host = _env("SMTP_HOST")
    smtp_port = int(_env("SMTP_PORT", "465"))
    smtp_user = _env("SMTP_USER")
    smtp_pass = _env("SMTP_PASS")
    smtp_use_ssl = _env("SMTP_USE_SSL", "true").lower() == "true"
    smtp_starttls = _env("SMTP_STARTTLS", "false").lower() == "true"

    if smtp_use_ssl:
        with smtplib.SMTP_SSL(smtp_host, smtp_port) as server:
            server.login(smtp_user, smtp_pass)
            server.send_message(msg)
    else:
        with smtplib.SMTP(smtp_host, smtp_port) as server:
            if smtp_starttls:
                server.starttls()
            server.login(smtp_user, smtp_pass)
            server.send_message(msg)
    return True
