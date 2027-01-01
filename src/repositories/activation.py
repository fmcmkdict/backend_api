"""One report row per account, using only the latest unrevoked invitation."""
from fastapi import HTTPException
from sqlalchemy import and_, case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.security import utc_now
from src.models.onboarding import AccountActivationToken, OnboardingBatch
from src.models.user import User
from src.repositories.user import UserRepository
from src.schemas.onboarding import ActivationPage, ActivationRead, ActivationStatus, ActivationSummary


class ActivationRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def _accounts(self, batch_id: int | None, search: str | None = None):
        if batch_id is not None and not await self.db.scalar(
            select(OnboardingBatch.id).where(OnboardingBatch.id == batch_id)
        ):
            raise HTTPException(404, "Onboarding batch not found.")

        token = AccountActivationToken
        now = utc_now()
        state = case(
            (and_(User.activation_method == "ADMIN_ASSISTED", User.activated_at.is_not(None)),
             "SETUP_COMPLETE"),
            (and_(User.activation_method == "ADMIN_ASSISTED", User.temporary_password_expires_at <= now),
             "PASSWORD_EXPIRED"),
            (User.activation_method == "ADMIN_ASSISTED", "PASSWORD_CHANGE_REQUIRED"),
            (User.activation_method == "TEMPORARY_PASSWORD", "NOT_REQUIRED"),
            (User.activation_method != "EMAIL_TOKEN", "UNKNOWN"),
            (User.activated_at.is_not(None), "ACTIVATED"),
            (token.expires_at <= now, "EXPIRED"),
            else_="PENDING",
        )
        valid = and_(
            User.is_active.is_(True), User.activation_method == "EMAIL_TOKEN",
            User.activated_at.is_(None), token.used_at.is_(None),
            token.expires_at > now, token.issued_to == User.email,
        )
        query = select(
            User.id.label("user_id"), User.username, User.email, User.is_active,
            User.onboarding_batch_id.label("batch_id"), User.activation_method,
            User.must_change_password, User.temporary_password_expires_at,
            User.temporary_password_claimed_at,
            User.activated_at, state.label("activation_status"),
            token.issued_at.label("activation_issued_at"),
            token.sent_at.label("activation_sent_at"),
            token.expires_at.label("activation_expires_at"),
            func.coalesce(valid, False).label("has_valid_token"),
        ).outerjoin(token, and_(token.user_id == User.id, token.revoked_at.is_(None)))
        if batch_id is not None:
            query = query.where(User.onboarding_batch_id == batch_id)
        if search:
            query = query.where(UserRepository.search_condition(search))
        return query.subquery()

    async def summary(self, batch_id: int | None) -> ActivationSummary:
        accounts = await self._accounts(batch_id)
        counts = (await self.db.execute(select(
            func.count().label("total_accounts"),
            func.count().filter(accounts.c.has_valid_token).label("valid_outstanding_tokens"),
            *(func.count().filter(accounts.c.activation_status == state.value).label(state.value.lower())
              for state in ActivationStatus),
        ).select_from(accounts))).mappings().one()
        required = counts.activated + counts.pending + counts.expired
        return ActivationSummary(
            **counts,
            email_activation_required=required,
            activation_rate=round(100 * counts.activated / required, 2) if required else None,
        )

    async def list_accounts(
        self,
        batch_id: int | None,
        status: ActivationStatus | None,
        skip: int,
        limit: int,
        has_valid_token: bool | None = None,
        search: str | None = None,
    ) -> ActivationPage:
        accounts = await self._accounts(batch_id, search.strip() if search else None)
        query = select(accounts)
        if status:
            query = query.where(accounts.c.activation_status == status.value)
        if has_valid_token is not None:
            query = query.where(accounts.c.has_valid_token.is_(has_valid_token))
        total = await self.db.scalar(select(func.count()).select_from(query.subquery()))
        rows = await self.db.execute(query.order_by(accounts.c.user_id).offset(skip).limit(limit))
        return ActivationPage(total=total, items=[ActivationRead(**row) for row in rows.mappings()])

    async def get_account(self, user_id: int) -> ActivationRead:
        accounts = await self._accounts(None)
        row = (await self.db.execute(
            select(accounts).where(accounts.c.user_id == user_id)
        )).mappings().one_or_none()
        if not row:
            raise HTTPException(404, "User not found.")
        return ActivationRead(**row)
