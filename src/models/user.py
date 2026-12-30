from src.core.database import Base
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    String,
    UniqueConstraint,
    false,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from datetime import datetime, timezone
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from src.models.dept import Department
    from src.models.local_govt import LocalGovt
    from src.models.onboarding import AccountActivationToken
    from src.models.role import Role
    from src.models.state import State
    from src.models.unit import Unit
    from src.payslips.models import Payslip

def utc_now():
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"
    # The local government must belong to the state of origin. The database
    # skips a composite key with a null in it, hence the check as well.
    __table_args__ = (
        ForeignKeyConstraint(
            ["state_of_origin_id", "local_govt_id"],
            ["local_govts.state_id", "local_govts.id"],
            name="fk_users_state_of_origin_local_govt",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "local_govt_id IS NULL OR state_of_origin_id IS NOT NULL",
            name="local_govt_needs_state",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    sur_name: Mapped[str] = mapped_column(String(100),nullable=False,)
    first_name: Mapped[str] = mapped_column(String(100),nullable=False,)
    other_name: Mapped[str | None ] = mapped_column(String(100),nullable=True,)
    ippis_number: Mapped[str | None] = mapped_column(String(100), nullable=True, unique=True)
    sex: Mapped[str | None] = mapped_column(String(10), nullable=True)
    file_number: Mapped[str | None] = mapped_column(String(100), nullable=True, unique=True)
    designation: Mapped[str | None] = mapped_column(String(100), nullable=True)
    educational_qualification: Mapped[str | None] = mapped_column(String(100), nullable=True)
    salary_structure: Mapped[str | None] = mapped_column(String(100), nullable=True)
    username: Mapped[str] = mapped_column(String(50), nullable=False, unique=True, index=True)
    email: Mapped[str | None] = mapped_column(String(255), unique=True, index=True, nullable=True)
    date_of_birth: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    date_of_first_appointment: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    date_of_confirmation: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    date_of_last_promotion: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    hashed_password: Mapped[str] = mapped_column(String(255))
    activation_method: Mapped[str] = mapped_column(String(24), server_default="UNKNOWN")
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    session_version: Mapped[int] = mapped_column(Integer, server_default="0")
    temporary_password_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    temporary_password_claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    activation_tokens: Mapped[list["AccountActivationToken"]] = relationship(
        lazy="raise", passive_deletes=True
    )
    onboarding_batch_id: Mapped[int | None] = mapped_column(
        ForeignKey("onboarding_batches.id", ondelete="SET NULL"), index=True
    )

    department_id: Mapped[int | None] = mapped_column(
        ForeignKey("departments.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    unit_id: Mapped[int | None] = mapped_column(
        ForeignKey("units.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    # Employment status (for example "active", "suspended", "retired").
    status: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        default="active",
        server_default=text("'active'"),
    )
    # Pension Fund Administrator and the member's PFA PIN.
    pfa: Mapped[str | None] = mapped_column(String(150), nullable=True)
    pfa_pin: Mapped[str | None] = mapped_column(String(50), nullable=True, unique=True)
    # False because registration sets a password the user chose. Set True when
    # an admin issues a temporary password that must be replaced at next login.
    must_change_password: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=false(),
    )

    # Inactive users exist but cannot log in — safer than deleting accounts.
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    # A "superuser" bypasses permission checks entirely. Use sparingly.
    is_superuser: Mapped[bool] = mapped_column(Boolean, default=False)
    # Staff must opt in to receive payslip emails; this does not affect access.
    payslip_email_opt_in: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=false(),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    # Admin who created this account. Null for accounts that predate the column.
    # noload: this points at User, so eager loading would walk the creator chain.
    created_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    state_of_origin_id: Mapped[int | None] = mapped_column(
        ForeignKey("states.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    local_govt_id: Mapped[int | None] = mapped_column(nullable=True, index=True)

    # Roles this user holds. selectin eager-loading again, so that after we
    # fetch a user we can read user.roles (and each role's permissions)
    # without triggering a lazy load in async code.
    roles: Mapped[list["Role"]] = relationship(
        secondary="user_roles",
        back_populates="users",
        lazy="selectin",
    )

    created_by: Mapped["User | None"] = relationship(
        "User",
        remote_side="User.id",
        foreign_keys=[created_by_id],
        lazy="noload",
    )
    department: Mapped["Department | None"] = relationship(
        back_populates="users",
        lazy="selectin",
    )
    unit: Mapped["Unit | None"] = relationship(
        back_populates="users",
        lazy="selectin",
    )
    state_of_origin: Mapped["State | None"] = relationship(lazy="selectin")
    # Joined on the id alone, so only state_of_origin writes the state column.
    local_govt: Mapped["LocalGovt | None"] = relationship(
        primaryjoin="User.local_govt_id == LocalGovt.id",
        foreign_keys=[local_govt_id],
        lazy="selectin",
    )
    # noload: a user lookup must not pull every payslip (and async code cannot
    # lazy-load). Payslip queries go through the payslip repository.
    payslips: Mapped[list["Payslip"]] = relationship(
        back_populates="staff",
        foreign_keys="Payslip.user_id",
        lazy="noload",
    )

    # Leave Applications owned by this user. cascade deletes a user's applications with the user.
    # applications: Mapped[list["Application"]] = relationship(
    #     back_populates="owner",
    #     cascade="all, delete-orphan",
    # )

    # ----- convenience helpers (plain Python, not stored in the DB) -----
    @property
    def role_names(self) -> list[str]:
        """Return the names of every role assigned to the user."""
        return [role.name for role in self.roles]

    @property
    def permission_names(self) -> set[str]:
        """Flatten every permission from every role into one set of strings."""
        names: set[str] = set()
        for role in self.roles:
            for perm in role.permissions:
                names.add(perm.name)
        return names

    def has_permission(self, permission: str) -> bool:
        """Superusers can do anything; everyone else needs the permission."""
        if self.is_superuser:
            return True
        return permission in self.permission_names

    def has_role(self, role_name: str) -> bool:
        return any(role.name == role_name for role in self.roles)
    
    def full_name(self) -> str:
        """Return the user's full name."""
        names = [self.sur_name, self.first_name]
        if self.other_name:
            names.append(self.other_name)
        return " ".join(names)

    def __repr__(self) -> str:
        return f"<User {self.email}>"
