#!/usr/bin/env python3
"""
Telegram 影片采集 Bot
用法: /fetch [数量]  (默认15条)
触发后调用 javdb-updater API，返回带封面的影片卡片到 Telegram
"""
import asyncio
import logging
import os

import httpx
from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
)

# ============ 配置 ============
BOT_TOKEN = ""  # 从环境变量或直接填写
API_BASE = os.environ.get("API_BASE", "http://api:7862")  # javdb-updater API 地址
SERVICE_API_KEY = os.environ.get("SERVICE_API_KEY", "")
MAX_MOVIES = 20  # 单次最大采集数

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)


async def fetch_movies(limit: int = 15) -> dict:
    """调用 API 采集影片"""
    headers = {}
    if SERVICE_API_KEY:
        headers["X-API-Key"] = SERVICE_API_KEY

    async with httpx.AsyncClient(timeout=120) as client:
        resp = await client.post(
            f"{API_BASE}/api/fetch/telegram",
            params={"limit": limit},
            headers=headers,
        )
        resp.raise_for_status()
        return resp.json()


async def fetch_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/fetch 命令处理"""
    # 解析数量参数
    limit = 15
    if context.args:
        try:
            limit = min(int(context.args[0]), MAX_MOVIES)
        except ValueError:
            await update.message.reply_text("用法: /fetch [数量]，例如 /fetch 10")
            return

    status_msg = await update.message.reply_text(f"🔍 正在采集最多 {limit} 部影片，请稍候...")

    try:
        data = await fetch_movies(limit)
    except Exception as e:
        await status_msg.edit_text(f"❌ 采集失败: {e}")
        return

    movies = data.get("movies", [])
    count = data.get("count", 0)
    task_id = data.get("task_id")

    if not movies:
        await status_msg.edit_text(f"📭 没有新影片 (task_id={task_id})")
        return

    await status_msg.edit_text(f"✅ 采集完成！共 {count} 部新影片，正在发送...")

    # 逐条发送影片卡片
    for i, m in enumerate(movies):
        caption = format_caption(m)
        cover_url = m.get("cover_url")

        try:
            if cover_url:
                await context.bot.send_photo(
                    chat_id=update.effective_chat.id,
                    photo=cover_url,
                    caption=caption,
                    parse_mode="HTML",
                )
            else:
                await update.message.reply_text(caption, parse_mode="HTML")
        except Exception as e:
            # 封面下载失败时降级为纯文本
            logger.warning(f"发送封面失败 {m.get('code')}: {e}")
            await update.message.reply_text(caption, parse_mode="HTML")

        # 避免 Telegram 限流
        if i < len(movies) - 1:
            await asyncio.sleep(0.5)

    await context.bot.send_message(
        chat_id=update.effective_chat.id,
        text=f"📊 本次采集完成: {count} 部新影片 (task_id={task_id})",
    )


def format_caption(m: dict) -> str:
    """格式化影片信息为 HTML"""
    code = m.get("code", "?")
    title = m.get("title", "")
    actor = m.get("actor", "")
    release = m.get("release_date", "")
    homepage = m.get("homepage", "")
    magnet = m.get("magnet", "")

    lines = [f"<b>{code}</b>"]
    if title:
        lines.append(f"📌 {title}")
    if actor:
        lines.append(f"👤 {actor}")
    if release:
        lines.append(f"📅 {release}")

    # 链接
    links = []
    if homepage:
        links.append(f'<a href="{homepage}">JavDB</a>')
    if magnet:
        # 磁链太长，只显示提示
        links.append(f"🧲 磁链可用")

    if links:
        lines.append(" | ".join(links))

    return "\n".join(lines)


async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/start 命令"""
    await update.message.reply_text(
        "🎬 <b>影片采集 Bot</b>\n\n"
        "命令:\n"
        "/fetch - 采集 15 部新影片\n"
        "/fetch 10 - 采集 10 部\n"
        "/start - 帮助信息",
        parse_mode="HTML",
    )


def main():
    global BOT_TOKEN
    BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", BOT_TOKEN)
    if not BOT_TOKEN:
        print("❌ 请设置环境变量 TELEGRAM_BOT_TOKEN")
        return

    app = Application.builder().token(BOT_TOKEN).build()

    app.add_handler(CommandHandler("start", start_command))
    app.add_handler(CommandHandler("fetch", fetch_command))

    logger.info("🎬 影片采集 Bot 启动中...")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
