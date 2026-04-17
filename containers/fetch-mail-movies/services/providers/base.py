from abc import ABC, abstractmethod
from schemas.movie import MovieCandidate


class Provider(ABC):
    """Provider 抓取层基类"""
    
    @abstractmethod
    async def fetch_movies(
        self, actor: str, urlid: str, limit: int
    ) -> list[MovieCandidate]:
        """
        抓取指定演员的影片列表
        
        Args:
            actor: 演员名称
            urlid: 演员在资源站的 URL ID
            limit: 最多抓取多少条
            
        Returns:
            MovieCandidate 列表
        """
        pass
