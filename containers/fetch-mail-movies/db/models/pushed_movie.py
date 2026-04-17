from datetime import date
from sqlalchemy import BigInteger, Text, Date, TIMESTAMP, func, Integer
from sqlalchemy.orm import Mapped, mapped_column
from typing import Optional
from db.models.base import Base


class PushedMovie(Base):
    __tablename__ = "pushed_movies"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    actor: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    urlid: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    title: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    homepage: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    magnet: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    cover_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    release_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    source: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    task_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    # 智能跳页：记录采集时该影片在演员详情页的页码
    page_num: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, default=1)
    pushed_at: Mapped[str] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now()
    )
