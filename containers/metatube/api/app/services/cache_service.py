"""
缓存服务 - 支持内存缓存和可选的 Redis 缓存
实现 TTL 缓存和并发去重（singleflight）
"""

import os
import json
import time
import asyncio
import logging
from typing import Optional, Dict, Any, Callable
from datetime import datetime, timedelta

logger = logging.getLogger(__name__)

# 配置项
CACHE_TTL_SECONDS = int(os.getenv("CACHE_TTL_SECONDS", "86400"))  # 24小时
NEGATIVE_CACHE_TTL_SECONDS = int(os.getenv("NEGATIVE_CACHE_TTL_SECONDS", "300"))  # 5分钟
REDIS_URL = os.getenv("REDIS_URL", "")  # 例如: redis://localhost:6379/0
SINGLEFLIGHT_LOCK_TTL = 30  # 并发锁超时时间（秒）


class MemoryCache:
    """内存缓存实现（带 TTL）"""
    
    def __init__(self):
        self._cache: Dict[str, tuple[Any, float]] = {}  # key -> (value, expire_at)
        self._lock = asyncio.Lock()
    
    async def get(self, key: str) -> Optional[Any]:
        """获取缓存"""
        async with self._lock:
            if key in self._cache:
                value, expire_at = self._cache[key]
                if time.time() < expire_at:
                    return value
                else:
                    # 过期，删除
                    del self._cache[key]
        return None
    
    async def set(self, key: str, value: Any, ttl: int):
        """设置缓存"""
        expire_at = time.time() + ttl
        async with self._lock:
            self._cache[key] = (value, expire_at)
    
    async def delete(self, key: str):
        """删除缓存"""
        async with self._lock:
            self._cache.pop(key, None)
    
    async def clear_expired(self):
        """清理过期缓存"""
        now = time.time()
        async with self._lock:
            expired_keys = [k for k, (_, exp) in self._cache.items() if exp <= now]
            for k in expired_keys:
                del self._cache[k]
            if expired_keys:
                logger.debug(f"Cleared {len(expired_keys)} expired cache entries")


class RedisCache:
    """Redis 缓存实现（可选）"""
    
    def __init__(self, redis_url: str):
        self.redis_url = redis_url
        self._client = None
        self._available = False
        self._init_lock = asyncio.Lock()
    
    async def _ensure_client(self):
        """延迟初始化 Redis 客户端"""
        if self._client is not None:
            return
        
        async with self._init_lock:
            if self._client is not None:
                return
            
            try:
                import redis.asyncio as aioredis
                self._client = await aioredis.from_url(
                    self.redis_url,
                    encoding="utf-8",
                    decode_responses=True,
                    socket_connect_timeout=2,
                    socket_timeout=2,
                )
                # 测试连接
                await self._client.ping()
                self._available = True
                logger.info(f"✅ Redis connected: {self.redis_url}")
            except Exception as e:
                logger.warning(f"❌ Redis connection failed: {e}, falling back to memory cache")
                self._available = False
                self._client = None
    
    async def get(self, key: str) -> Optional[Any]:
        """获取缓存"""
        if not self._available:
            return None
        
        try:
            await self._ensure_client()
            if self._client:
                value = await self._client.get(key)
                if value:
                    return json.loads(value)
        except Exception as e:
            logger.warning(f"Redis get error: {e}")
        return None
    
    async def set(self, key: str, value: Any, ttl: int):
        """设置缓存"""
        if not self._available:
            return
        
        try:
            await self._ensure_client()
            if self._client:
                await self._client.setex(key, ttl, json.dumps(value, ensure_ascii=False))
        except Exception as e:
            logger.warning(f"Redis set error: {e}")
    
    async def delete(self, key: str):
        """删除缓存"""
        if not self._available:
            return
        
        try:
            await self._ensure_client()
            if self._client:
                await self._client.delete(key)
        except Exception as e:
            logger.warning(f"Redis delete error: {e}")
    
    async def acquire_lock(self, key: str, ttl: int = SINGLEFLIGHT_LOCK_TTL) -> bool:
        """获取分布式锁（SET NX EX）"""
        if not self._available:
            return False
        
        try:
            await self._ensure_client()
            if self._client:
                result = await self._client.set(key, "1", nx=True, ex=ttl)
                return result is True
        except Exception as e:
            logger.warning(f"Redis lock error: {e}")
        return False
    
    async def release_lock(self, key: str):
        """释放分布式锁"""
        await self.delete(key)


class SingleflightManager:
    """并发去重管理器（Singleflight）"""
    
    def __init__(self):
        self._inflight: Dict[str, asyncio.Future] = {}
        self._lock = asyncio.Lock()
    
    async def do(self, key: str, fn: Callable) -> Any:
        """
        执行函数，如果同一个 key 正在执行，则等待结果
        
        Args:
            key: 唯一标识
            fn: 异步函数
        
        Returns:
            函数执行结果
        """
        # 检查是否已有正在执行的请求
        async with self._lock:
            if key in self._inflight:
                future = self._inflight[key]
                logger.info(f"[Singleflight] Waiting for inflight request: {key}")
                # 释放锁，等待结果
        
        # 如果有正在执行的请求，等待它完成
        if key in self._inflight:
            try:
                result = await self._inflight[key]
                logger.info(f"[Singleflight] Reused result for: {key}")
                return result
            except Exception as e:
                logger.error(f"[Singleflight] Inflight request failed: {key}, error: {e}")
                raise
        
        # 创建新的 Future
        async with self._lock:
            # 双重检查
            if key in self._inflight:
                future = self._inflight[key]
            else:
                future = asyncio.Future()
                self._inflight[key] = future
                logger.info(f"[Singleflight] Leader request: {key}")
        
        # 如果是 leader，执行函数
        if not future.done():
            try:
                result = await fn()
                future.set_result(result)
                return result
            except Exception as e:
                future.set_exception(e)
                raise
            finally:
                # 清理 inflight
                async with self._lock:
                    self._inflight.pop(key, None)
        else:
            # 等待 leader 完成
            return await future


class CacheService:
    """统一缓存服务"""
    
    def __init__(self):
        self.memory_cache = MemoryCache()
        self.redis_cache = RedisCache(REDIS_URL) if REDIS_URL else None
        self.singleflight = SingleflightManager()
        
        logger.info(f"Cache service initialized:")
        logger.info(f"  - TTL: {CACHE_TTL_SECONDS}s ({CACHE_TTL_SECONDS/3600:.1f}h)")
        logger.info(f"  - Negative TTL: {NEGATIVE_CACHE_TTL_SECONDS}s")
        logger.info(f"  - Redis: {'enabled' if self.redis_cache else 'disabled'}")
    
    async def get_movie(self, code: str) -> Optional[Dict[str, Any]]:
        """获取电影缓存"""
        cache_key = f"movie:{code}"
        
        # 优先从 Redis 获取
        if self.redis_cache:
            result = await self.redis_cache.get(cache_key)
            if result:
                logger.info(f"[Cache] HIT (Redis): {code}")
                return result
        
        # 从内存获取
        result = await self.memory_cache.get(cache_key)
        if result:
            logger.info(f"[Cache] HIT (Memory): {code}")
            return result
        
        logger.info(f"[Cache] MISS: {code}")
        return None
    
    async def set_movie(self, code: str, data: Dict[str, Any], is_negative: bool = False):
        """设置电影缓存"""
        cache_key = f"movie:{code}"
        ttl = NEGATIVE_CACHE_TTL_SECONDS if is_negative else CACHE_TTL_SECONDS
        
        # 同时写入 Redis 和内存
        if self.redis_cache:
            await self.redis_cache.set(cache_key, data, ttl)
        
        await self.memory_cache.set(cache_key, data, ttl)
        
        cache_type = "negative" if is_negative else "positive"
        logger.info(f"[Cache] SET ({cache_type}, TTL={ttl}s): {code}")
    
    async def delete_movie(self, code: str):
        """删除电影缓存"""
        cache_key = f"movie:{code}"
        
        if self.redis_cache:
            await self.redis_cache.delete(cache_key)
        
        await self.memory_cache.delete(cache_key)
        logger.info(f"[Cache] DELETE: {code}")
    
    async def get_or_fetch(
        self,
        code: str,
        fetch_fn: Callable,
        force_refresh: bool = False
    ) -> Dict[str, Any]:
        """
        获取或抓取电影数据（带缓存和并发去重）
        
        Args:
            code: 番号
            fetch_fn: 抓取函数（异步）
            force_refresh: 是否强制刷新
        
        Returns:
            电影数据
        """
        # 如果强制刷新，跳过缓存读取
        if not force_refresh:
            cached = await self.get_movie(code)
            if cached:
                return cached
        
        # 使用 singleflight 避免并发重复抓取
        async def fetch_and_cache():
            logger.info(f"[Fetch] START: {code} (force_refresh={force_refresh})")
            
            try:
                result = await fetch_fn()
                
                # 判断是否为负缓存（404/未找到）
                is_negative = not result.get("found", True) or result.get("status_code") == 404
                
                # 缓存结果
                await self.set_movie(code, result, is_negative=is_negative)
                
                logger.info(f"[Fetch] SUCCESS: {code} (negative={is_negative})")
                return result
                
            except Exception as e:
                logger.error(f"[Fetch] FAILED: {code}, error: {e}")
                raise
        
        # 通过 singleflight 执行
        singleflight_key = f"fetch:{code}"
        return await self.singleflight.do(singleflight_key, fetch_and_cache)


# 全局单例
cache_service = CacheService()
