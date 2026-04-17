from datetime import date, datetime
from typing import Optional

from sqlalchemy import BigInteger, Date, TIMESTAMP, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from db.models.base import Base


class ActorFetchState(Base):
    __tablename__ = "actor_fetch_state"

    urlid: Mapped[str] = mapped_column(Text, primary_key=True)
    actor: Mapped[str] = mapped_column(Text, nullable=False)
    last_sent_code: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    last_sent_release_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    last_selected_task_id: Mapped[Optional[int]] = mapped_column(
        BigInteger, nullable=True, index=True
    )
    last_checked_at: Mapped[Optional[datetime]] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
