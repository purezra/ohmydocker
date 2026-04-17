from datetime import date
from sqlalchemy import BigInteger, Text, Date, TIMESTAMP, func, Integer
from sqlalchemy.orm import Mapped, mapped_column
from typing import Optional
from db.models.base import Base


class TempPad(Base):
    """暂存区表 - 用于存储采集成功但未发送邮件的影片"""
    __tablename__ = "temp_pad"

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
    page_num: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, default=1)
    created_at: Mapped[str] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now()
    )
