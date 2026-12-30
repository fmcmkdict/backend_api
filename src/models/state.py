"""State reference data."""

from datetime import datetime, timezone
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.core.database import Base

if TYPE_CHECKING:
    from src.models.local_govt import LocalGovt


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class State(Base):
    __tablename__ = "states"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    # raise: load explicitly with selectinload(State.local_govts), so listing
    # states never pulls every local government by accident.
    # passive_deletes="all": the database refuses to delete a state in use.
    local_govts: Mapped[list["LocalGovt"]] = relationship(
        back_populates="state", lazy="raise", passive_deletes="all"
    )

    def __repr__(self) -> str:
        return f"<State {self.name}>"
