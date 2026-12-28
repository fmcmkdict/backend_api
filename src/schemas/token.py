"""
Token schemas.

Schemas (Pydantic models) define the *shape of data crossing the API boundary*.
They are separate from the SQLAlchemy models (which define database tables).
Keeping them separate means your API contract and your database structure can
evolve independently, and you never accidentally leak a column like
`hashed_password` to a client.

Login, refresh, and logout do not put JWTs in the JSON body. Those tokens
are written as HttpOnly cookies. The models below are the bodies the client
still sends, plus the short status message those endpoints return.
"""
from pydantic import BaseModel, Field


class AuthStatus(BaseModel):
    """Status returned after login, refresh, logout, activation, or a password change.

    The access and refresh tokens are not included. They are Set-Cookie headers.
    """
    message: str


class LoginStatus(AuthStatus):
    must_change_password: bool


class ActivateAccountRequest(BaseModel):
    """Body the client sends to set a password from an onboarding activation link."""
    token: str
    password: str = Field(min_length=8, max_length=128)


class ChangePasswordRequest(BaseModel):
    """Body the logged-in user sends to replace their current password."""
    current_password: str = Field(min_length=8, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)
