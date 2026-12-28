"""
User service — business logic for reading/managing users.
"""
from fastapi import HTTPException, status

from src.models.user import User
from src.repositories.user import UserRepository
from src.schemas.user import UserPage, UserRead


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
