import pytest
from fastapi import HTTPException

from src.models.role import Role
from src.schemas.rbac import RoleUpdate
from src.services.rbac import RbacService


class RbacRepositoryStub:
    def __init__(self, role: Role | None) -> None:
        self.role = role
        self.updated_role_id: int | None = None

    async def update_role_by_id(
        self,
        role_id: int,
        description: str | None,
    ) -> Role | None:
        self.updated_role_id = role_id
        if self.role is not None:
            self.role.description = description
        return self.role


@pytest.mark.asyncio
async def test_update_role_by_id_updates_the_role() -> None:
    role = Role(id=12, name="hr_officer")
    repository = RbacRepositoryStub(role)
    service = RbacService(repository)

    updated = await service.update_role_by_id(
        12,
        RoleUpdate(description="HR team"),
    )

    assert repository.updated_role_id == 12
    assert updated is role
    assert updated.description == "HR team"


@pytest.mark.asyncio
async def test_update_role_by_id_returns_not_found_for_unknown_id() -> None:
    service = RbacService(RbacRepositoryStub(None))

    with pytest.raises(HTTPException) as error:
        await service.update_role_by_id(999, RoleUpdate(description="Unknown"))

    assert error.value.status_code == 404
    assert error.value.detail == "Role with ID 999 not found"
