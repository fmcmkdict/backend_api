"""Request and response schemas for roles and permissions."""

from pydantic import BaseModel, ConfigDict, Field, PositiveInt


class PermissionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    description: str | None = None


class PermissionCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100, pattern=r"^[a-z0-9_-]+:[a-z0-9_-]+$")
    description: str | None = Field(default=None, max_length=255)


class PermissionUpdate(BaseModel):
    description: str | None = Field(default=None, max_length=255)


class RoleRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    description: str | None = None
    permissions: list[PermissionRead] = []


class RoleCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=50, pattern=r"^[a-z][a-z0-9_-]*$")
    description: str | None = Field(default=None, max_length=255)


class RoleUpdate(BaseModel):
    description: str | None = Field(default=None, max_length=255)


class RolePermissionAssignment(BaseModel):
    role_id: PositiveInt
    permission_ids: list[PositiveInt] = Field(min_length=1)
