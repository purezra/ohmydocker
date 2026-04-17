from pydantic import BaseModel
from typing import Optional
from datetime import date


class MovieCandidate(BaseModel):
    """Provider 抓取层返回的影片候选结构"""
    code: str
    title: Optional[str] = None
    magnet: Optional[str] = None
    cover_url: Optional[str] = None
    homepage: Optional[str] = None
    release_date: Optional[date] = None
    source: Optional[str] = None


class MovieResponse(BaseModel):
    """API 返回的影片结构"""
    code: str
    title: Optional[str] = None
    actor: Optional[str] = None
    urlid: Optional[str] = None
    magnet: Optional[str] = None
    cover_url: Optional[str] = None
    homepage: Optional[str] = None
    release_date: Optional[date] = None
    source: Optional[str] = None
