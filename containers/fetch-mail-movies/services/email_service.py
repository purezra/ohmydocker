"""
邮件发送服务 - 支持 Resend API 和 SMTP
"""
import asyncio
import base64
import logging
import smtplib
import httpx
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.mime.image import MIMEImage
from typing import List
from core.config import get_settings
from db.models.pushed_movie import PushedMovie
from utils.image_utils import download_and_process_cover, create_placeholder_image
from services.email_builder import EmailBuilder

logger = logging.getLogger(__name__)

MAX_CONCURRENT_COVERS = 5


class EmailService:
    """邮件发送服务（协调层）"""

    def __init__(self):
        self.settings = get_settings()

    def send_task_email(self, movies: List[PushedMovie], task_id: int) -> bool:
        """发送任务邮件，优先使用 Resend API"""
        if not movies:
            logger.info(f"任务 {task_id} 无影片，跳过发送")
            return False

        if self.settings.RESEND_API_KEY:
            return self._send_via_resend(movies, task_id)

        if self._check_smtp_config():
            return self._send_via_smtp(movies, task_id)

        logger.warning("邮件配置不完整，跳过发送")
        return False

    async def send_task_email_async(
        self, movies: List[PushedMovie], task_id: int
    ) -> bool:
        """异步发送（封面并发下载）"""
        if not movies:
            logger.info(f"任务 {task_id} 无影片，跳过发送")
            return False

        if self.settings.RESEND_API_KEY:
            return await self._send_via_resend_async(movies, task_id)

        if self._check_smtp_config():
            return self._send_via_smtp(movies, task_id)

        logger.warning("邮件配置不完整，跳过发送")
        return False

    def _send_via_resend(self, movies: List[PushedMovie], task_id: int) -> bool:
        """通过 Resend API 发送（封面串行下载）"""
        try:
            s = self.settings
            from_email = s.EMAIL_FROM or "onboarding@resend.dev"
            to_email = s.MAIL_TO

            if not to_email:
                logger.warning("MAIL_TO 未配置")
                return False

            movie_data, attachments = self._build_email_parts_sync(movies, task_id)
            html_content = EmailBuilder.build_html(movie_data, task_id)

            response = httpx.post(
                "https://api.resend.com/emails",
                headers={
                    "Authorization": f"Bearer {s.RESEND_API_KEY}",
                    "Content-Type": "application/json",
                },
                json={
                    "from": from_email,
                    "to": [to_email],
                    "subject": f"【JavGet】任务 #{task_id} 新增 {len(movies)} 部",
                    "html": html_content,
                    "attachments": attachments,
                },
                timeout=120,
            )

            if response.status_code == 200:
                logger.info(f"任务 {task_id} 邮件发送成功 (Resend)")
                return True
            else:
                logger.error(
                    f"Resend API 错误: {response.status_code} - {response.text}"
                )
                return False

        except Exception as e:
            logger.error(f"Resend 发送失败: {e}")
            return False

    async def _send_via_resend_async(
        self, movies: List[PushedMovie], task_id: int
    ) -> bool:
        """通过 Resend API 异步发送（封面并发下载）"""
        try:
            s = self.settings
            from_email = s.EMAIL_FROM or "onboarding@resend.dev"
            to_email = s.MAIL_TO

            if not to_email:
                logger.warning("MAIL_TO 未配置")
                return False

            movie_data, attachments = await self._build_email_parts_async(
                movies, task_id
            )
            html_content = EmailBuilder.build_html(movie_data, task_id)

            async with httpx.AsyncClient(timeout=httpx.Timeout(120.0)) as client:
                response = await client.post(
                    "https://api.resend.com/emails",
                    headers={
                        "Authorization": f"Bearer {s.RESEND_API_KEY}",
                        "Content-Type": "application/json",
                    },
                    json={
                        "from": from_email,
                        "to": [to_email],
                        "subject": f"【JavGet】任务 #{task_id} 新增 {len(movies)} 部",
                        "html": html_content,
                        "attachments": attachments,
                    },
                )

            if response.status_code == 200:
                logger.info(f"任务 {task_id} 邮件发送成功 (Resend)")
                return True
            else:
                logger.error(
                    f"Resend API 错误: {response.status_code} - {response.text}"
                )
                return False

        except Exception as e:
            logger.error(f"Resend 发送失败: {e}")
            return False

    def _check_smtp_config(self) -> bool:
        """检查 SMTP 配置是否完整"""
        s = self.settings
        return all(
            [s.SMTP_HOST, s.SMTP_PORT, s.SMTP_USER, s.SMTP_PASS, s.SMTP_FROM, s.MAIL_TO]
        )

    def _send_via_smtp(self, movies: List[PushedMovie], task_id: int) -> bool:
        """通过 SMTP 发送"""
        try:
            msg = self._build_smtp_email(movies, task_id)
            self._send_smtp(msg)
            logger.info(f"任务 {task_id} 邮件发送成功 (SMTP)")
            return True
        except Exception as e:
            logger.error(f"SMTP 发送失败: {e}")
            return False

    def _build_email_parts_sync(
        self, movies: List[PushedMovie], task_id: int
    ) -> tuple[list[dict], list[dict]]:
        """构建邮件数据（封面串行下载）"""
        movie_data = []
        attachments = []

        for i, movie in enumerate(movies):
            cid = f"cover_{task_id}_{i}"
            cover_bytes = download_and_process_cover(movie.cover_url)
            if not cover_bytes:
                cover_bytes = create_placeholder_image()

            movie_data.append(EmailBuilder.movie_to_data(movie, cid))
            attachments.append(
                {
                    "filename": f"{cid}.jpg",
                    "content": base64.b64encode(cover_bytes).decode("utf-8"),
                    "content_id": cid,
                }
            )

        return movie_data, attachments

    async def _build_email_parts_async(
        self, movies: List[PushedMovie], task_id: int
    ) -> tuple[list[dict], list[dict]]:
        """构建邮件数据（封面并发下载）"""
        semaphore = asyncio.Semaphore(MAX_CONCURRENT_COVERS)

        async def download_one(
            i: int, movie: PushedMovie
        ) -> tuple[int, bytes, dict]:
            async with semaphore:
                cid = f"cover_{task_id}_{i}"
                cover_bytes = await asyncio.to_thread(
                    download_and_process_cover, movie.cover_url
                )
                if not cover_bytes:
                    cover_bytes = await asyncio.to_thread(create_placeholder_image)
                return i, cover_bytes, EmailBuilder.movie_to_data(movie, cid)

        results = await asyncio.gather(
            *[download_one(i, m) for i, m in enumerate(movies)],
            return_exceptions=True,
        )

        movie_data = []
        attachments = []

        for result in results:
            if isinstance(result, Exception):
                logger.warning(f"封面下载异常: {result}")
                continue
            i, cover_bytes, md = result
            cid = f"cover_{task_id}_{i}"
            movie_data.append(md)
            attachments.append(
                {
                    "filename": f"{cid}.jpg",
                    "content": base64.b64encode(cover_bytes).decode("utf-8"),
                    "content_id": cid,
                }
            )

        return movie_data, attachments

    def _build_smtp_email(
        self, movies: List[PushedMovie], task_id: int
    ) -> MIMEMultipart:
        """构建 SMTP MIME 邮件"""
        msg = MIMEMultipart("related")
        msg["Subject"] = f"【JavGet】任务 #{task_id} 新增 {len(movies)} 部"
        msg["From"] = self.settings.SMTP_FROM
        msg["To"] = self.settings.MAIL_TO

        movie_data = []
        images = []

        for i, movie in enumerate(movies):
            cid = f"cover_{task_id}_{i}"
            cover_bytes = download_and_process_cover(movie.cover_url)
            if not cover_bytes:
                cover_bytes = create_placeholder_image()

            movie_data.append(EmailBuilder.movie_to_data(movie, cid))
            images.append((cid, cover_bytes))

        html_content = EmailBuilder.build_html(movie_data, task_id)
        html_part = MIMEText(html_content, "html", "utf-8")
        msg.attach(html_part)

        for cid, img_bytes in images:
            img = MIMEImage(img_bytes, _subtype="jpeg")
            img.add_header("Content-ID", f"<{cid}>")
            img.add_header("Content-Disposition", "inline", filename=f"{cid}.jpg")
            msg.attach(img)

        return msg

    def _send_smtp(self, msg: MIMEMultipart) -> None:
        """通过 SMTP 发送"""
        s = self.settings

        if s.SMTP_USE_SSL:
            with smtplib.SMTP_SSL(s.SMTP_HOST, s.SMTP_PORT) as server:
                server.login(s.SMTP_USER, s.SMTP_PASS)
                server.send_message(msg)
        else:
            with smtplib.SMTP(s.SMTP_HOST, s.SMTP_PORT) as server:
                if s.SMTP_STARTTLS:
                    server.starttls()
                server.login(s.SMTP_USER, s.SMTP_PASS)
                server.send_message(msg)
