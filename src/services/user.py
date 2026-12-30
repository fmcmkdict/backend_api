"""
User service — business logic for reading/managing users.
"""
from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError

from src.models.dept import Department
from src.models.unit import Unit
from src.models.user import User
from src.repositories.user import UserRepository
from src.schemas.user import UserPage, UserRead, UserUpdate
from src.services.location import require_valid_origin


class UserService:
    def __init__(self, users: UserRepository) -> None:
        self.users = users

    async def get(self, user_id: int) -> User:
        user = await self.users.get_by_id(user_id)
        if user is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="User not found."
            )
        return user

    async def get_by_ippis(self, ippis_number: str) -> User:
        cleaned = ippis_number.strip()
        if not cleaned:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="IPPIS number must not be empty.",
            )
        user = await self.users.get_by_ippis_with_roles(cleaned)
        if user is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="User not found."
            )
        return user

    async def list_users(
        self,
        *,
        search: str | None = None,
        skip: int = 0,
        limit: int = 5,
    ) -> UserPage:
        """Return one page of users, optionally narrowed by a search term."""
        term = search.strip() if search else ""
        total, users = await self.users.list_page(
            search=term or None, skip=skip, limit=limit
        )
        return UserPage(
            total=total, items=[UserRead.model_validate(user) for user in users]
        )

    async def update_profile(self, user_id: int, data: UserUpdate, admin: User) -> User:
        """Apply the profile fields that were sent, after checking them all."""
        user = await self.get(user_id)
        if user.is_superuser and not admin.is_superuser:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only a superuser can edit a superuser account.",
            )
        changes = data.model_dump(exclude_unset=True)
        if not changes:
            return user

        await self._reject_taken_values(user.id, changes)
        for field, model, label in (
            ("department_id", Department, "Department"),
            ("unit_id", Unit, "Unit"),
        ):
            if changes.get(field) is not None and await self.users.db.get(model, changes[field]) is None:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"{label} does not exist.",
                )
        if {"state_of_origin_id", "local_govt_id"} & changes.keys():
            # Check the pair as it will be stored, not only what was sent.
            await require_valid_origin(
                self.users.db,
                changes.get("state_of_origin_id", user.state_of_origin_id),
                changes.get("local_govt_id", user.local_govt_id),
            )

        for field, value in changes.items():
            setattr(user, field, value)
        try:
            return await self.users.save(user)
        except IntegrityError:
            await self.users.db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A user with one of these unique values already exists.",
            ) from None

    async def _reject_taken_values(self, user_id: int, changes: dict) -> None:
        for field, lookup, label in (
            ("ippis_number", self.users.get_by_ippi_number, "IPPIS number"),
            ("file_number", self.users.get_by_file_number, "file number"),
            ("pfa_pin", self.users.get_by_pfa_pin, "PFA PIN"),
        ):
            if changes.get(field) is None:
                continue
            owner = await lookup(changes[field])
            if owner is not None and owner.id != user_id:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"A user with this {label} already exists.",
                )

    async def toggle_superuser(self, user_id: int) -> User:
        user = await self.users.get_by_id(user_id)
        if user is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="User not found."
            )

        user.is_superuser = not user.is_superuser
        return await self.users.save(user)

    async def assign_role(self, user_id: int, role_ids: list[int]) -> User:
        if not role_ids:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="At least one role must be provided.",
            )

        user = await self.get(user_id)
        unique_ids = list(dict.fromkeys(role_ids))
        roles = await self.users.get_roles_by_ids(unique_ids)

        missing_ids = set(unique_ids) - {role.id for role in roles}
        if missing_ids:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Role id(s) not found: {', '.join(map(str, sorted(missing_ids)))}.",
            )

        assigned_ids = {role.id for role in user.roles}
        roles_to_add = [role for role in roles if role.id not in assigned_ids]
        if not roles_to_add:
            return user
        return await self.users.add_roles(user, roles_to_add)

    async def revoke_role(self, user_id: int, role_id: int) -> User:
        user = await self.get(user_id)
        roles = await self.users.get_roles_by_ids([role_id])
        if not roles:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Role with ID {role_id} not found.",
            )

        role = roles[0]
        if role not in user.roles:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"User does not have role with ID {role_id}.",
            )
        return await self.users.remove_role(user, role)
