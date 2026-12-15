"""Request and response schemas for workspaces."""
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, model_validator


WORKSPACE_SLUG_PATTERN = r"^[a-z][a-z0-9_-]*$"
PERMISSION_NAME_PATTERN = r"^[a-z0-9_-]+:[a-z0-9_-]+$"


class WorkspaceCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    slug: str = Field(min_length=1, max_length=50, pattern=WORKSPACE_SLUG_PATTERN)
    name: str = Field(min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=255)
    icon_key: str | None = Field(default=None, min_length=1, max_length=64)
    display_order: int = Field(default=0, ge=0)
    is_enabled: bool = True
    is_default: bool = False
    access_permission: str | None = Field(
        default=None,
        min_length=1,
        max_length=100,
        pattern=PERMISSION_NAME_PATTERN,
    )


class WorkspaceUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=255)
    icon_key: str | None = Field(default=None, min_length=1, max_length=64)
    display_order: int | None = Field(default=None, ge=0)
    is_enabled: bool | None = None
    is_default: bool | None = None
    access_permission: str | None = Field(
        default=None,
        min_length=1,
        max_length=100,
        pattern=PERMISSION_NAME_PATTERN,
    )

    @model_validator(mode="after")
    def reject_null_non_nullable_fields(self) -> "WorkspaceUpdate":
        for field in ("name", "display_order", "is_enabled", "is_default"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null.")
        return self


class WorkspaceRead(BaseModel):
    id: int
    slug: str
    name: str
    description: str | None
    icon_key: str | None
    display_order: int
    is_enabled: bool
    is_default: bool
    access_permission: str | None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class WorkspaceSummary(BaseModel):
    slug: str
    name: str
    description: str | None
    icon_key: str | None
    display_order: int

    model_config = ConfigDict(from_attributes=True)
