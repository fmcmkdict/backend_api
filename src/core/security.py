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
import uuid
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
def _create_token(subject: str, token_type: str, expires_delta: timedelta) -> str:
    """Internal helper that builds and signs a JWT."""
    now = datetime.now(timezone.utc)
    payload: dict[str, Any] = {
        "sub": subject,          # who the token belongs to (we use the user id)
        "type": token_type,      # "access" or "refresh"
        "iat": now,              # issued-at
        "exp": now + expires_delta,  # expiry — PyJWT rejects the token after this
    }
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


# create access token
def create_access_token(user_id: str | int) -> str:
    """Short-lived token sent on every request to access protected endpoints."""
    return _create_token(
        str(user_id), 
        "access", 
        timedelta(minutes=settings.access_token_expire_minutes)
        )
    

def create_refresh_token(user_id: str | int) -> str:
    """Long-lived token sent only to the refresh endpoint to get a new access token."""
    return _create_token(
        str(user_id), 
        "refresh", 
        timedelta(days=settings.refresh_token_expire_days)
        )   
    
def create_activation_token(user_id: str | int) -> str:
    """7-day activation token sent for new user onboarding and password setup."""
    return _create_token(
        str(user_id),
        "activation",
        timedelta(days=7),
    )

def decode_token(token: str) -> dict:
    """Raises jwt.ExpiredSignatureError or jwt.InvalidTokenError on bad tokens."""
    try:
        return jwt.decode(token, settings.jwt_secret_key, algorithms=[settings.jwt_algorithm])
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail='Token has expired')
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail='Invalid token')    

