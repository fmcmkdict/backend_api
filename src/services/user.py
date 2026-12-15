"""
User service — business logic for reading/managing users.
"""
from fastapi import HTTPException, status

from src.models.user import User
from src.repositories.user import UserRepository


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

    async def list_users(self) -> list[User]:
        return await self.users.list_all()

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
