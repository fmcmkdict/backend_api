"""
User and auth-related schemas.

Notice the pattern of several small schemas per resource:
  - *Create  : fields the client must send to create the object
  - *Read/Out : fields we send back (never includes the password hash)
  - *Base     : shared fields, to avoid repeating yourself

`from_attributes=True` lets Pydantic build a schema straight from a SQLAlchemy
model instance (it reads the ORM object's attributes). This is how a database
User becomes a JSON-safe UserRead.
"""
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, PositiveInt, field_validator

from src.schemas.workspace import WorkspaceSummary


# ----- Permissions / Roles (read-only views) -----
class PermissionRead(BaseModel):
    id: int
    name: str
    description: str | None = None
    
    model_config = ConfigDict(from_attributes=True)


class RoleRead(BaseModel):
    id: int
    name: str
    description: str | None = None
    permissions: list[PermissionRead] = []
    
    model_config = ConfigDict(from_attributes=True)


# ----- User -----
class UserBase(BaseModel):
    sur_name: str = Field(min_length=2, max_length=100)
    first_name: str = Field(min_length=2, max_length=100)
    username: str = Field(min_length=2, max_length=50)
    # email: EmailStr
    # full_name: str | None = None


class UserCreate(UserBase):
    """Staff record an admin submits to onboard one user.

    No password is accepted. An email address receives an activation link;
    a record without one is issued a temporary password in the response.
    """

    email: EmailStr | None = None
    ippis_number: str | None = Field(default=None, min_length=1, max_length=100)
    sex: str | None = Field(default=None, min_length=1, max_length=10)
    file_number: str | None = Field(default=None, min_length=1, max_length=100)
    designation: str | None = Field(default=None, min_length=1, max_length=100)
    educational_qualification: str | None = Field(default=None, min_length=1, max_length=100)
    salary_structure: str | None = Field(default=None, min_length=1, max_length=100)
    date_of_birth: datetime | None = None
    date_of_first_appointment: datetime | None = None
    date_of_confirmation: datetime | None = None
    date_of_last_promotion: datetime | None = None
    department_id: int | None = Field(default=None)
    unit_id: int | None = Field(default=None)
    pfa: str | None = Field(default=None, min_length=1, max_length=150)
    pfa_pin: str | None = Field(default=None, min_length=1, max_length=50)

    @field_validator("email", mode="before")
    @classmethod
    def blank_email_is_absent(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: EmailStr | None) -> str | None:
        if value is None:
            return None
        return str(value).lower()

    @field_validator("username", mode="before")
    @classmethod
    def strip_username(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip()
        return value


class UserLogin(BaseModel):
    username: str = Field(min_length=2, max_length=50)
    password: str = Field(min_length=8, max_length=128)


class UserRoleAssignment(BaseModel):
    role_ids: list[PositiveInt] = Field(min_length=1)


class UserRead(UserBase):
   
    id: int
    sur_name: str
    first_name:str
    other_name: str | None = None
    email: EmailStr | None = None
    is_active: bool
    is_superuser: bool
    must_change_password: bool = False
    created_at: datetime
    created_by_id: int | None = None
    roles: list[RoleRead] = []
    
    model_config = ConfigDict(from_attributes=True)


class UserPage(BaseModel):
    """One page of users. `total` counts every user matching the search."""

    total: int
    items: list[UserRead]


class UserMeRead(UserRead):
    role_names: list[str]
    permission_names: list[str]
    workspaces: list[WorkspaceSummary] = Field(default_factory=list)


class UserAccessRead(UserRead):
    """User lookup response including IPPIS number, roles, and flattened permissions."""

    ippis_number: str | None = None
    role_names: list[str] = Field(default_factory=list)
    permission_names: list[str] = Field(default_factory=list)


class UserOnboardRead(UserRead):
    """Register response. temporary_password is present only when the user has no email."""

    temporary_password: str | None = None
    activation_email_sent: bool = False


class UserReadDetail(UserBase):
    """A detail  view of the user with all the information except the password."""
    model_config = ConfigDict(from_attributes=True)
    id: int
    is_active: bool
