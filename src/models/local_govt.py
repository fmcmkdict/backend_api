"""Local government reference data. Each one belongs to a state."""

from datetime import datetime, timezone
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.core.database import Base

if TYPE_CHECKING:
    from src.models.state import State


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class LocalGovt(Base):
    __tablename__ = "local_govts"
    # Names repeat across states (Obi is in both Benue and Nasarawa), so a name
    # is only unique within its state. The constraint also indexes state_id.
    __table_args__ = (
        UniqueConstraint("state_id", "name", name="uq_local_govts_state_id_name"),
        # Target of the users (state_of_origin_id, local_govt_id) foreign key.
        UniqueConstraint("state_id", "id", name="uq_local_govts_state_id_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    state_id: Mapped[int] = mapped_column(
        ForeignKey("states.id", ondelete="RESTRICT"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    state: Mapped["State"] = relationship(back_populates="local_govts", lazy="selectin")

    def __repr__(self) -> str:
        return f"<LocalGovt {self.name}>"
