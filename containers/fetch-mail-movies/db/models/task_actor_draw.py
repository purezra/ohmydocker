from datetime import date, datetime
from typing import Optional

from sqlalchemy import BigInteger, Date, TIMESTAMP, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from db.models.base import Base


class TaskActorDraw(Base):
    __tablename__ = "task_actor_draws"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    task_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    urlid: Mapped[str] = mapped_column(Text, nullable=False, index=True)
    actor: Mapped[str] = mapped_column(Text, nullable=False)
    pick_type: Mapped[str] = mapped_column(Text, nullable=False)
    pick_order: Mapped[int] = mapped_column(BigInteger, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="selected")
    movie_code: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    movie_release_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(), nullable=False
    )
