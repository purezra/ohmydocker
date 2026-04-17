"""
腾讯翻译 API 服务
提供文本翻译功能，用于翻译标题和标签
"""
import base64  # 移到这里
import hashlib
import hmac
import json
import logging
import time
from datetime import datetime
from typing import Optional, List, Dict, Any

import httpx

from backend import config

logger = logging.getLogger(__name__)

# 常见繁体 -> 简体（仅做轻量级兜底，避免翻译服务不可用时 tags/title_cn 完全不处理）
# 说明：这里优先做“标签场景”常见字符/短语转换；不追求 OpenCC 全量覆盖。
_TAG_PHRASE_T2S_MAP = {
    "學校泳裝": "学校泳装",
    "女教師": "女教师",
    "單體作品": "单体作品",
    "DMM獨家": "DMM独家",
    "高畫質": "高画质",
    "已婚婦女": "已婚妇女",
    "花癡": "花痴",
    "出軌": "出轨",
}

# 常见繁体字（标签高频）-> 简体字
_TAG_CHAR_T2S_TABLE = str.maketrans({
    "學": "学",
    "裝": "装",
    "師": "师",
    "單": "单",
    "體": "体",
    "獨": "独",
    "畫": "画",
    "婦": "妇",
    "癡": "痴",
    "軌": "轨",
    "導": "导",
    "發": "发",
    "藝": "艺",
    "區": "区",
    "國": "国",
    "處": "处",
    "萬": "万",
    "與": "与",
    "樂": "乐",
    "戀": "恋",
    "變": "变",
    "轉": "转",
    "寫": "写",
    "氣": "气",
    "錄": "录",
    "實": "实",
    "產": "产",
    "畫": "画",
})


def _normalize_tag_zh_cn(tag: str) -> str:
    if not tag:
        return tag
    normalized = str(tag).strip()
    if not normalized:
        return ""
    normalized = _TAG_PHRASE_T2S_MAP.get(normalized, normalized)
    normalized = normalized.translate(_TAG_CHAR_T2S_TABLE)
    return normalized


def _dedupe_preserve_order(values: List[str]) -> List[str]:
    seen = set()
    out: List[str] = []
    for v in values:
        v = str(v).strip()
        if not v:
            continue
        key = v.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(v)
    return out


class TencentTranslator:
    """腾讯翻译 API 客户端"""

    def __init__(
        self,
        secret_id: str = None,
        secret_key: str = None,
        region: str = None,
        endpoint: str = None,
        project_id: int = None,
    ):
        """
        初始化腾讯翻译客户端

        Args:
            secret_id: 腾讯云 SecretId
            secret_key: 腾讯云 SecretKey
            region: 地域，默认 ap-guangzhou
            endpoint: 服务域名，默认 tmt.tencentcloudapi.com
            project_id: 项目 ID，默认 0
        """
        self.secret_id = secret_id or config.TENCENT_TRANSLATE_SECRET_ID
        self.secret_key = secret_key or config.TENCENT_TRANSLATE_SECRET_KEY
        self.region = region or config.TENCENT_TRANSLATE_REGION
        self.endpoint = endpoint or config.TENCENT_TRANSLATE_ENDPOINT
        self.project_id = project_id or config.TENCENT_TRANSLATE_PROJECT_ID
        self.enabled = config.ENABLE_TRANSLATION

        if not self.secret_id or not self.secret_key:
            logger.warning("[Translator] Missing credentials, translation disabled")
            self.enabled = False

    def _sign(self, secret_key: str, secret_str: str) -> str:
        """生成签名"""
        signature_str = hmac.new(
            secret_key.encode("utf-8"),
            secret_str.encode("utf-8"),
            hashlib.sha1,
        ).digest()
        return base64.b64encode(signature_str).decode()

    def _build_request_body(
        self,
        source_text: str,
        source: str = "auto",
        target: str = "zh",
        project_id: int = 0,
    ) -> Dict[str, Any]:
        """
        构建请求体

        Args:
            source_text: 待翻译文本
            source: 源语言，默认 auto 自动检测
            target: 目标语言，默认 zh 简体中文
            project_id: 项目 ID

        Returns:
            请求体字典
        """
        return {
            "SourceText": source_text,
            "Source": source,
            "Target": target,
            "ProjectId": project_id,
        }

    def _build_headers(
        self,
        request_body: str,
        action: str = "TextTranslate",
        now: Optional[datetime] = None,
    ) -> Dict[str, str]:
        """
        构建请求头

        Args:
            request_body: 请求体字符串
            action: 接口名称，默认 TextTranslate

        Returns:
            请求头字典
        """
        # 当前时间 UTC
        now = now or datetime.utcnow()
        timestamp = str(int(now.timestamp()))
        date = now.strftime("%Y-%m-%d")

        # 构建签名原文字符串
        # HTTPRequestMethod + "\n" + CanonicalURI + "\n" + CanonicalQueryString + "\n" + CanonicalHeaders + "\n" + SignedHeaders + "\n" + HashedRequestPayload
        http_request_method = "POST"
        canonical_uri = "/"
        canonical_querystring = ""
        canonical_headers = f"content-type:application/json\nhost:{self.endpoint}\n"
        signed_headers = "content-type;host"
        hashed_request_payload = hashlib.sha256(request_body.encode()).hexdigest()

        canonical_request = (
            http_request_method + "\n" +
            canonical_uri + "\n" +
            canonical_querystring + "\n" +
            canonical_headers + "\n" +
            signed_headers + "\n" +
            hashed_request_payload
        )

        # 构建签名字符串
        credential_scope = f"{date}/{self.service()}/tc3_request"
        hashed_canonical_request = hashlib.sha256(canonical_request.encode()).hexdigest()
        string_to_sign = (
            "TC3-HMAC-SHA256" + "\n" +
            timestamp + "\n" +
            credential_scope + "\n" +
            hashed_canonical_request
        )

        # 计算签名
        secret_date = self._hmac_sha256("TC3" + self.secret_key, date)
        secret_service = self._hmac_sha256(secret_date, self.service())
        secret_signing = self._hmac_sha256(secret_service, "tc3_request")
        signature = hmac.new(secret_signing, string_to_sign.encode("utf-8"), hashlib.sha256).digest()

        # 构建 Authorization
        authorization = (
            "TC3-HMAC-SHA256 " +
            f"Credential={self.secret_id}/{credential_scope}, " +
            f"SignedHeaders={signed_headers}, " +
            f"Signature={signature.hex()}"
        )

        return {
            "Authorization": authorization,
            "Content-Type": "application/json",
            "Host": self.endpoint,
            "X-TC-Action": action,
            "X-TC-Timestamp": timestamp,
            "X-TC-Version": "2018-03-21",
            "X-TC-Region": self.region,
        }

    def service(self) -> str:
        """获取服务名称"""
        # 从 endpoint 中提取服务名，如 tmt.tencentcloudapi.com -> tmt
        return self.endpoint.split(".")[0]

    def _hmac_sha256(self, key: str, msg: str) -> bytes:
        """HMAC-SHA256 加密"""
        # 处理 bytes 类型的 key（来自前一次 HMAC 输出的结果）
        if isinstance(key, bytes):
            key_bytes = key
        else:
            key_bytes = key.encode("utf-8")
        
        if isinstance(msg, bytes):
            msg_bytes = msg
        else:
            msg_bytes = msg.encode("utf-8")
        
        return hmac.new(key_bytes, msg_bytes, hashlib.sha256).digest()


async def translate_text(
    text: str,
    source: str = "auto",
    target: str = "zh",
    translator: TencentTranslator = None,
) -> Optional[str]:
    """
    翻译单条文本

    Args:
        text: 待翻译文本
        source: 源语言，默认 auto 自动检测
        target: 目标语言，默认 zh 简体中文
        translator: 翻译器实例，可选

    Returns:
        翻译后的文本，失败返回 None
    """
    if not text or not text.strip():
        return None

    if translator is None:
        translator = TencentTranslator()

    if not translator.enabled:
        logger.debug("[Translator] Translation disabled, returning original text")
        return None

    # 如果目标语言和源语言相同，直接返回
    if source == target or source == "zh":
        return None

    try:
        # 构建请求体
        request_body_dict = translator._build_request_body(text, source, target, translator.project_id)
        request_body = json.dumps(request_body_dict)

        # 构建请求头
        headers = translator._build_headers(request_body)

        # 发送请求
        url = f"https://{translator.endpoint}/"

        async with httpx.AsyncClient(timeout=10.0) as client:
            async def _send(headers_to_use: Dict[str, str]) -> httpx.Response:
                return await client.post(url, headers=headers_to_use, content=request_body)

            response = await _send(headers)

            if response.status_code != 200:
                logger.warning(f"[Translator] API returned {response.status_code}: {response.text}")
                return None

            result = response.json()

            # 检查响应
            if result.get("Response", {}).get("Error"):
                error = result["Response"]["Error"]
                message = error.get("Message") or ""
                logger.warning(f"[Translator] API error: {message}")

                # 处理时间漂移导致的 SignatureExpired：从错误信息中提取 server time 进行一次重试
                # 例如："... deviation between `Timestamp` and the server time 1768727310."
                error_code = error.get("Code") or ""
                if error_code.endswith("SignatureExpired") and message:
                    import re
                    m = re.search(r"server time\\s+(\\d+)", message)
                    if m:
                        try:
                            server_ts = int(m.group(1))
                            server_now = datetime.utcfromtimestamp(server_ts)
                            retry_headers = translator._build_headers(request_body, now=server_now)

                            retry_resp = await _send(retry_headers)
                            if retry_resp.status_code != 200:
                                logger.warning(f"[Translator] Retry returned {retry_resp.status_code}: {retry_resp.text}")
                                return None

                            retry_result = retry_resp.json()
                            if retry_result.get("Response", {}).get("Error"):
                                retry_error = retry_result["Response"]["Error"]
                                logger.warning(f"[Translator] Retry API error: {retry_error.get('Message')}")
                                return None

                            translated_retry = retry_result.get("Response", {}).get("TargetText")
                            if translated_retry:
                                logger.info(f"[Translator] Translated (retry): '{text[:30]}...' -> '{translated_retry[:30]}...'")
                                return translated_retry
                        except Exception as e:
                            logger.warning(f"[Translator] Retry failed: {type(e).__name__}: {e}")
                return None

            # 提取翻译结果
            translated_text = result.get("Response", {}).get("TargetText")
            if translated_text:
                logger.info(f"[Translator] Translated: '{text[:30]}...' -> '{translated_text[:30]}...'")
                return translated_text
            else:
                logger.warning("[Translator] No translation in response")
                return None

    except Exception as e:
        logger.error(f"[Translator] Translation failed: {type(e).__name__}: {e}")
        return None


async def translate_tags(tags: List[str], translator: TencentTranslator = None) -> List[str]:
    """
    翻译标签列表（将繁体/日文标签翻译为简体中文）

    Args:
        tags: 标签列表
        translator: 翻译器实例，可选

    Returns:
        翻译后的标签列表
    """
    if not tags:
        return []

    if translator is None:
        translator = TencentTranslator()

    if not translator.enabled:
        logger.debug("[Translator] Translation disabled, returning normalized original tags")
        normalized = [_normalize_tag_zh_cn(t) for t in tags]
        return _dedupe_preserve_order(normalized)

    translated_tags = []

    for tag in tags:
        # 尝试翻译标签
        translated = await translate_text(tag, source="auto", target="zh", translator=translator)

        if translated:
            translated_tags.append(_normalize_tag_zh_cn(translated))
        else:
            # 翻译失败，保留并规范化原标签（繁体->简体兜底）
            translated_tags.append(_normalize_tag_zh_cn(tag))

    return _dedupe_preserve_order(translated_tags)


async def translate_metadata(
    title: str,
    tags: List[str],
    translator: TencentTranslator = None,
) -> Dict[str, Any]:
    """
    翻译元数据（标题和标签）

    Args:
        title: 标题
        tags: 标签列表
        translator: 翻译器实例，可选

    Returns:
        翻译结果字典：{"title_cn": str, "tags": List[str]}
    """
    result = {
        "title_cn": None,
        "tags": tags,
    }

    if translator is None:
        translator = TencentTranslator()

    if not translator.enabled:
        logger.debug("[Translator] Translation disabled")
        return result

    # 翻译标题
    if title:
        result["title_cn"] = await translate_text(title, source="auto", target="zh", translator=translator)

    # 翻译标签
    if tags:
        result["tags"] = await translate_tags(tags, translator)

    return result


__all__ = [
    'TencentTranslator',
    'translate_text',
    'translate_tags',
    'translate_metadata',
]
