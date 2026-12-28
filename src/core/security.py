"""
Security primitives: password hashing and JWT creation/decoding.

This module knows *nothing* about users, HTTP or the database. It only deals
in strings: hash a password, verify a password, encode a token, decode a
token. Keeping it this focused makes it easy to test and reuse.

Two separate concerns live here, do not confuse them:
  - PASSWORD HASHING (bcrypt): turns a password into a one-way hash so we never
    store the real password. Verifying checks a plain password against a hash.
  - JWT (JSON Web Token): a signed string that proves who the caller is. The
    auth router stores it in an HttpOnly cookie; this module only encodes and
    decodes the string. We sign it with SECRET_KEY; anyone can read a JWT's
    contents, but nobody can forge one without the secret.
"""
from fastapi import HTTPException, status
from pwdlib import PasswordHash
import jwt
from src.core.config import settings
from datetime import datetime, timedelta, timezone
import hmac
from uuid import UUID
from typing import Any


# "sub" (subject) is the standard JWT claim for "who this token is about".
# We also add a custom "type" claim so we can tell access and refresh tokens
# apart and refuse to use one where the other is expected.

password_hash = PasswordHash.recommended()

def utc_now():
    return datetime.now(timezone.utc)


def hash_password(password: str) -> str:
    """Hash a plain-text password for storage. Never store the plain password."""
    return password_hash.hash(password)

def verify_password(plain_password: str, hashed_password: str) -> bool:
    return password_hash.verify(plain_password, hashed_password)



# ---------------------------------------------------------------------------
# JWT tokens
# ---------------------------------------------------------------------------
# helper for creating access and refresh tokens. We use this internally 
# so we don't repeat the same
def _create_token(subject: str, token_type: str, expires_delta: timedelta, session_version: int) -> str:
    """Internal helper that builds and signs a JWT."""
    now = datetime.now(timezone.utc)
    payload: dict[str, Any] = {
        "sv": session_version,
        "sub": subject,          # who the token belongs to (we use the user id)
        "type": token_type,      # "access" or "refresh"
        "iat": now,              # issued-at
        "exp": now + expires_delta,  # expiry — PyJWT rejects the token after this
    }
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


# create access token
def create_access_token(user_id: str | int, session_version: int = 0) -> str:
    """Short-lived token sent on every request to access protected endpoints."""
    return _create_token(
        str(user_id), 
        "access", 
        timedelta(minutes=settings.access_token_expire_minutes),
        session_version,
        )
    

def create_refresh_token(user_id: str | int, session_version: int = 0) -> str:
    """Long-lived token sent only to the refresh endpoint to get a new access token."""
    return _create_token(
        str(user_id), 
        "refresh", 
        timedelta(days=settings.refresh_token_expire_days),
        session_version,
        )   
    
def create_activation_token(invitation_id: UUID) -> str:
    """Only the worker and API need the signing key. The queue carries the ID."""
    signature = hmac.digest(
        settings.jwt_secret_key.encode(), b"onboarding:v1:" + invitation_id.bytes, "sha256"
    )
    return f"{invitation_id.hex}.{signature.hex()}"


def verify_activation_token(token: str) -> UUID:
    if len(token) == 97 and token.isascii():
        try:
            invitation_id = UUID(hex=token[:32])
        except ValueError:
            pass
        else:
            if hmac.compare_digest(token, create_activation_token(invitation_id)):
                return invitation_id
    raise HTTPException(status_code=401, detail="Invalid or expired activation token.")


def decode_token(token: str) -> dict:
    """Raises jwt.ExpiredSignatureError or jwt.InvalidTokenError on bad tokens."""
    try:
        return jwt.decode(token, settings.jwt_secret_key, algorithms=[settings.jwt_algorithm])
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail='Token has expired')
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail='Invalid token')    

