"""Permission checks for payslip routes.

``payslip:manage`` is the administrator superset. Superusers already pass
inside ``has_permission``, and they are allowed here as well.
"""

from __future__ import annotations

from fastapi import HTTPException, status

from src.core.deps import CurrentUser
from src.models.user import User


def require_payslip(*permissions: str):
    """Allow the request when the user holds any listed permission or payslip:manage."""

    async def checker(current_user: CurrentUser) -> User:
        if current_user.is_superuser or current_user.has_permission("payslip:manage"):
            return current_user
        if any(current_user.has_permission(permission) for permission in permissions):
            return current_user
        required = ", ".join(permissions)
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Requires one of these permissions: {required}",
        )

    return checker
