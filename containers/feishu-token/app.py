import os
import time
import asyncio
from typing import Optional, Dict, Any

import httpx
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel

FEISHU_TOKEN_URL = "https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal"

APP_ID = os.getenv("FEISHU_APP_ID", "").strip()
APP_SECRET = os.getenv("FEISHU_APP_SECRET", "").strip()

# 给 Dify/你自己调用的简单鉴权（强烈建议开启）
SERVICE_API_KEY = os.getenv("SERVICE_API_KEY", "").strip()  # 可为空=不校验

# 刷新阈值：剩余小于 30 分钟就刷新（飞书文档也是 30 分钟）
REFRESH_AHEAD_SECONDS = int(os.getenv("REFRESH_AHEAD_SECONDS", "1800"))

# 缓存
_cache_token: Optional[str] = None
_cache_expire_at: int = 0  # epoch seconds
_lock = asyncio.Lock()

app = FastAPI(title="Feishu Tenant Token Cache Service", version="1.0.0")


class TokenResp(BaseModel):
    tenant_access_token: str
    expire_at: int          # token 预计过期时间（epoch seconds）
    expires_in: int         # 剩余秒数


def _now() -> int:
    return int(time.time())


def _is_token_valid() -> bool:
    if not _cache_token:
        return False
    # 还剩多少秒
    remain = _cache_expire_at - _now()
    return remain > REFRESH_AHEAD_SECONDS


async def _fetch_new_token() -> Dict[str, Any]:
    if not APP_ID or not APP_SECRET:
        raise RuntimeError("Missing FEISHU_APP_ID or FEISHU_APP_SECRET")

    payload = {"app_id": APP_ID, "app_secret": APP_SECRET}
    headers = {"Content-Type": "application/json; charset=utf-8"}

    async with httpx.AsyncClient(timeout=15) as client:
        r = await client.post(FEISHU_TOKEN_URL, json=payload, headers=headers)
        r.raise_for_status()
        data = r.json()

    if data.get("code") != 0:
        # 把飞书返回的 msg/error 原样带出来，方便排错
        raise RuntimeError(f"Feishu token error: {data}")

    token = data.get("tenant_access_token", "")
    expire = int(data.get("expire", 0))  # seconds

    if not token or expire <= 0:
        raise RuntimeError(f"Invalid token response: {data}")

    expire_at = _now() + expire
    return {"token": token, "expire_at": expire_at, "expires_in": expire}


async def _get_token() -> TokenResp:
    global _cache_token, _cache_expire_at

    # 快路径：缓存仍然足够久
    if _is_token_valid():
        return TokenResp(
            tenant_access_token=_cache_token,
            expire_at=_cache_expire_at,
            expires_in=_cache_expire_at - _now(),
        )

    # 慢路径：加锁防并发刷新
    async with _lock:
        # 双重检查：可能别的协程刚刷新了
        if _is_token_valid():
            return TokenResp(
                tenant_access_token=_cache_token,
                expire_at=_cache_expire_at,
                expires_in=_cache_expire_at - _now(),
            )

        try:
            res = await _fetch_new_token()
        except Exception as e:
            # 如果刷新失败，但缓存还有一点点剩余（哪怕不足 30 分钟），可以选择兜底返回旧 token
            # 这里采取“只要没过期就兜底”，避免短暂网络波动导致全挂
            if _cache_token and (_cache_expire_at - _now()) > 0:
                return TokenResp(
                    tenant_access_token=_cache_token,
                    expire_at=_cache_expire_at,
                    expires_in=_cache_expire_at - _now(),
                )
            raise

        _cache_token = res["token"]
        _cache_expire_at = int(res["expire_at"])

        return TokenResp(
            tenant_access_token=_cache_token,
            expire_at=_cache_expire_at,
            expires_in=_cache_expire_at - _now(),
        )


def _check_api_key(x_api_key: Optional[str]):
    if SERVICE_API_KEY:
        if not x_api_key or x_api_key != SERVICE_API_KEY:
            raise HTTPException(status_code=401, detail="Unauthorized")


@app.get("/token", response_model=TokenResp)
async def token(x_api_key: Optional[str] = Header(default=None)):
    _check_api_key(x_api_key)
    try:
        return await _get_token()
    except RuntimeError as e:
        raise HTTPException(status_code=500, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Unexpected error: {e}")


@app.get("/health")
async def health():
    return {"ok": True, "has_token": bool(_cache_token), "expire_at": _cache_expire_at}
 