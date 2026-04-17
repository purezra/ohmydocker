from datetime import date
from services.providers.base import Provider
from schemas.movie import MovieCandidate


class JavBusProvider(Provider):
    """JavBus 抓取 Provider（Stub 实现）"""
    
    async def fetch_movies(
        self, actor: str, urlid: str, limit: int
    ) -> list[MovieCandidate]:
        """
        Stub 实现：返回模拟数据
        实际生产环境需要实现真实的抓取逻辑
        """
        # Stub 数据用于测试
        stub_movies = [
            MovieCandidate(
                code=f"MIDE-{200 + i}",
                title=f"JavBus Movie {i} - {actor}",
                magnet=f"magnet:?xt=urn:btih:{'b' * 40}&dn=MIDE-{200 + i}",
                cover_url=f"https://example.com/cover/mide-{200 + i}.jpg",
                homepage=f"https://javbus.com/{urlid}-{i}",
                release_date=date(2024, 11, 1 + i),
                source="javbus",
            )
            for i in range(min(limit, 2))  # Stub 最多返回 2 条
        ]
        return stub_movies
