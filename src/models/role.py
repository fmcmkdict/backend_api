from src.core.database import Base
from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
    false,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from datetime import datetime, timezone
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from src.models.permission import Permission
    from src.models.user import User


def utc_now():
    return datetime.now(timezone.utc)


class Role(Base):
    __tablename__ = "roles"

    id: Mapped[int] = mapped_column(primary_key=True, index=True,)
    name: Mapped[str] = mapped_column(String(100), nullable=False, unique=True,)
    description: Mapped[str | None] = mapped_column(String(255), nullable=True,)
    # Users that have this role. selectin eager-loading, so that after we fetch a role we can read role.users
    # without triggering a lazy load in async code.
    users: Mapped[list["User"]] = relationship(
        "User",
        secondary="user_roles",
        back_populates="roles",
        lazy="selectin",
        )
    
    
    # Many-to-many to Permission, through the role_permissions join table.
    # lazy="selectin" tells SQLAlchemy to load the related permissions with a
    # second SELECT ... IN (...) query. This matters a lot with async: you
    # cannot do lazy "load on attribute access" in async code, so we eager-load
    # relationships we know we'll need.
    permissions: Mapped[list["Permission"]] = relationship(
        "Permission",
        secondary="role_permissions",
        back_populates="roles",
        lazy="selectin",
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        onupdate=utc_now,
        nullable=False,
    )
    
    
    def __repr__(self) -> str:
        return f"<Role {self.name}>"

  