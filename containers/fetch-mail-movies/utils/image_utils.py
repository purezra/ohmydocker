"""
图片处理工具
"""
import io
import logging
import requests
from PIL import Image
from core.config import get_settings

logger = logging.getLogger(__name__)

# 请求头
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Referer": "https://javdb.com/",
}


def download_and_process_cover(cover_url: str) -> bytes | None:
    """
    下载封面图片，裁切为配置的尺寸（cover 模式），转为 JPEG
    返回 JPEG 字节数据，失败返回 None
    """
    if not cover_url:
        return None

    settings = get_settings()

    try:
        # 下载图片
        resp = requests.get(cover_url, headers=HEADERS, timeout=15)
        if resp.status_code != 200:
            logger.warning(f"下载封面失败: {cover_url}, status={resp.status_code}")
            return None

        # 打开图片
        img = Image.open(io.BytesIO(resp.content))

        # 转换为 RGB（处理 RGBA 或其他模式）
        if img.mode != "RGB":
            img = img.convert("RGB")

        # Cover 模式裁切：保持比例填充目标区域，裁掉多余部分
        img = cover_crop(
            img,
            settings.IMAGE_TARGET_WIDTH,
            settings.IMAGE_TARGET_HEIGHT
        )

        # 转为 JPEG 字节
        output = io.BytesIO()
        img.save(output, format="JPEG", quality=settings.IMAGE_QUALITY)
        return output.getvalue()

    except Exception as e:
        logger.warning(f"处理封面失败: {cover_url}, error={e}")
        return None


def cover_crop(img: Image.Image, target_w: int, target_h: int) -> Image.Image:
    """
    Cover 模式裁切：缩放图片使其完全覆盖目标区域，然后居中裁切
    """
    orig_w, orig_h = img.size
    target_ratio = target_w / target_h
    orig_ratio = orig_w / orig_h

    if orig_ratio > target_ratio:
        # 原图更宽，按高度缩放，裁切左右
        new_h = target_h
        new_w = int(orig_w * (target_h / orig_h))
    else:
        # 原图更高，按宽度缩放，裁切上下
        new_w = target_w
        new_h = int(orig_h * (target_w / orig_w))

    # 缩放
    img = img.resize((new_w, new_h), Image.Resampling.LANCZOS)

    # 居中裁切
    left = (new_w - target_w) // 2
    top = (new_h - target_h) // 2
    right = left + target_w
    bottom = top + target_h

    return img.crop((left, top, right, bottom))


def create_placeholder_image() -> bytes:
    """创建占位图片（灰色背景 + 文字）"""
    settings = get_settings()
    img = Image.new(
        "RGB",
        (settings.IMAGE_TARGET_WIDTH, settings.IMAGE_TARGET_HEIGHT),
        color=(128, 128, 128)
    )
    output = io.BytesIO()
    img.save(output, format="JPEG", quality=settings.IMAGE_QUALITY)
    return output.getvalue()
