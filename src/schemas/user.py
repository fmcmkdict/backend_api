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

from pydantic import AliasPath, BaseModel, ConfigDict, EmailStr, Field, PositiveInt, field_validator

from src.schemas.location import LocalGovtRead, StateRead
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


class UserCreate(BaseModel):
    """Staff record an admin submits to onboard one user.

    No password is accepted. An email address receives an activation link;
    a record without one is issued a temporary password in the response.
    The IPPIS number becomes the username.
    """

    sur_name: str = Field(min_length=2, max_length=100)
    first_name: str = Field(min_length=2, max_length=100)
    email: EmailStr | None = None
    # Doubles as the username, so it must fit the username column.
    ippis_number: str = Field(min_length=3, max_length=50)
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
    state_of_origin_id: PositiveInt | None = None
    local_govt_id: PositiveInt | None = None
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

    @field_validator("ippis_number", mode="before")
    @classmethod
    def strip_ippis_number(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip()
        return value


class UserUpdate(BaseModel):
    """Profile fields an admin may edit. Only the fields sent are changed.

    null clears an optional field. Email, username, password, status and roles
    are not profile fields; unknown keys are rejected rather than ignored.
    """

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    sur_name: str | None = Field(default=None, min_length=2, max_length=100)
    first_name: str | None = Field(default=None, min_length=2, max_length=100)
    other_name: str | None = Field(default=None, min_length=1, max_length=100)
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
    department_id: PositiveInt | None = None
    unit_id: PositiveInt | None = None
    state_of_origin_id: PositiveInt | None = None
    local_govt_id: PositiveInt | None = None
    pfa: str | None = Field(default=None, min_length=1, max_length=150)
    pfa_pin: str | None = Field(default=None, min_length=1, max_length=50)

    @field_validator("sur_name", "first_name")
    @classmethod
    def required_names_cannot_be_cleared(cls, value: str | None) -> str:
        if value is None:
            raise ValueError("This field cannot be null.")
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
    state_of_origin: StateRead | None = None
    local_govt: LocalGovtRead | None = None
    roles: list[RoleRead] = []
    
    model_config = ConfigDict(from_attributes=True)


class UserPage(BaseModel):
    """One page of users. `total` counts every user matching the search."""

    total: int
    items: list[UserRead]


class UserProfileRead(UserRead):
    """A user with every editable profile field."""

    ippis_number: str | None = None
    sex: str | None = None
    file_number: str | None = None
    designation: str | None = None
    educational_qualification: str | None = None
    salary_structure: str | None = None
    date_of_birth: datetime | None = None
    date_of_first_appointment: datetime | None = None
    date_of_confirmation: datetime | None = None
    date_of_last_promotion: datetime | None = None
    department_id: int | None = None
    department_name: str | None = Field(default=None, validation_alias=AliasPath("department", "name"))
    unit_id: int | None = None
    unit_name: str | None = Field(default=None, validation_alias=AliasPath("unit", "name"))
    pfa: str | None = None
    pfa_pin: str | None = None


class UserMeRead(UserProfileRead):
    """The signed-in user's profile, access rights and available workspaces."""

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
