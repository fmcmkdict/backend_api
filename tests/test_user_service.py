from datetime import datetime, timezone

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from src.models.role import Role
from src.models.user import User
from src.schemas.user import UserUpdate
from src.services.user import UserService


class UserRepositoryStub:
    def __init__(self, user: User | None, roles: list[Role]) -> None:
        self.user = user
        self.roles = roles
        self.removed_role: Role | None = None
        self.page_call: dict[str, object] | None = None

    async def list_page(
        self, *, search: str | None = None, skip: int = 0, limit: int = 5
    ) -> tuple[int, list[User]]:
        self.page_call = {"search": search, "skip": skip, "limit": limit}
        return (41, [self.user] if self.user is not None else [])

    async def get_by_ippi_number(self, ippis_number: str) -> User | None:
        return None

    async def get_by_file_number(self, file_number: str) -> User | None:
        return None

    async def get_by_pfa_pin(self, pfa_pin: str) -> User | None:
        return None

    async def get_by_id(self, user_id: int) -> User | None:
        return self.user if self.user is not None and self.user.id == user_id else None

    async def get_roles_by_ids(self, role_ids: list[int]) -> list[Role]:
        return [role for role in self.roles if role.id in role_ids]

    async def remove_role(self, user: User, role: Role) -> User:
        self.removed_role = role
        user.roles.remove(role)
        return user


def create_user(*roles: Role) -> User:
    return User(
        id=1,
        sur_name="Example",
        first_name="User",
        username="example",
        hashed_password="hashed",
        roles=list(roles),
    )


def create_stored_user(*roles: Role) -> User:
    """A user as the database returns it, with the server-side defaults filled in."""
    user = create_user(*roles)
    user.is_active = True
    user.is_superuser = False
    user.must_change_password = False
    user.created_at = datetime(2026, 1, 1, tzinfo=timezone.utc)
    return user


@pytest.mark.asyncio
async def test_revoke_role_removes_role_from_user() -> None:
    role = Role(id=5, name="hr_officer")
    user = create_user(role)
    repository = UserRepositoryStub(user, [role])
    service = UserService(repository)

    updated = await service.revoke_role(1, 5)

    assert updated is user
    assert updated.roles == []
    assert repository.removed_role is role


@pytest.mark.asyncio
async def test_revoke_role_returns_not_found_for_missing_user() -> None:
    service = UserService(UserRepositoryStub(None, []))

    with pytest.raises(HTTPException) as error:
        await service.revoke_role(1, 5)

    assert error.value.status_code == 404
    assert error.value.detail == "User not found."


@pytest.mark.asyncio
async def test_revoke_role_returns_not_found_for_missing_role() -> None:
    role = Role(id=5, name="hr_officer")
    service = UserService(UserRepositoryStub(create_user(role), []))

    with pytest.raises(HTTPException) as error:
        await service.revoke_role(1, 7)

    assert error.value.status_code == 404
    assert error.value.detail == "Role with ID 7 not found."


@pytest.mark.asyncio
async def test_revoke_role_returns_not_found_when_user_does_not_have_role() -> None:
    role = Role(id=5, name="hr_officer")
    user = create_user()
    service = UserService(UserRepositoryStub(user, [role]))

    with pytest.raises(HTTPException) as error:
        await service.revoke_role(1, 5)

    assert error.value.status_code == 404
    assert error.value.detail == "User does not have role with ID 5."


@pytest.mark.asyncio
async def test_list_users_defaults_to_five_unfiltered() -> None:
    repository = UserRepositoryStub(create_stored_user(), [])
    service = UserService(repository)

    page = await service.list_users()

    assert repository.page_call == {"search": None, "skip": 0, "limit": 5}
    assert page.total == 41
    assert [item.id for item in page.items] == [1]


@pytest.mark.asyncio
async def test_list_users_trims_search_and_passes_pagination() -> None:
    repository = UserRepositoryStub(create_stored_user(), [])
    service = UserService(repository)

    await service.list_users(search="  Doe  ", skip=10, limit=25)

    assert repository.page_call == {"search": "Doe", "skip": 10, "limit": 25}


@pytest.mark.asyncio
async def test_list_users_treats_blank_search_as_unfiltered() -> None:
    repository = UserRepositoryStub(create_stored_user(), [])
    service = UserService(repository)

    await service.list_users(search="   ")

    assert repository.page_call is not None
    assert repository.page_call["search"] is None


@pytest.mark.asyncio
async def test_update_profile_changes_only_the_fields_sent() -> None:
    user = create_stored_user()
    repository = UserRepositoryStub(user, [])

    async def save(saved: User) -> User:
        return saved

    repository.save = save

    updated = await UserService(repository).update_profile(
        1, UserUpdate(designation="  Accountant I  "), create_stored_user()
    )

    assert updated.designation == "Accountant I"
    assert updated.sur_name == "Example"


@pytest.mark.asyncio
async def test_update_profile_protects_superusers_from_other_admins() -> None:
    target = create_stored_user()
    target.is_superuser = True
    service = UserService(UserRepositoryStub(target, []))

    with pytest.raises(HTTPException) as error:
        await service.update_profile(1, UserUpdate(sex="Male"), create_stored_user())

    assert error.value.status_code == 403


@pytest.mark.parametrize(
    "payload", [{"sur_name": None}, {"email": "a@example.com"}, {"is_superuser": True}]
)
def test_user_update_rejects_protected_or_cleared_fields(payload: dict) -> None:
    with pytest.raises(ValidationError):
        UserUpdate(**payload)
