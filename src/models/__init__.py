"""
Import every model here so that:
  - `from app.models import User, Role, ...` works cleanly, and
  - Alembic sees all tables when it imports this package to autogenerate
    migrations. If a model isn't imported somewhere that Base can reach,
    Alembic won't know the table exists.
"""
from src.models.association import RolePermission, UserRole
from src.models.permission import Permission
from src.models.role import Role
# from src.models.todo import Todo
from src.models.user import User
from src.models.dept import Department
from src.models.onboarding import OnboardingBatch, OnboardingError
from src.models.unit import Unit
from src.models.state import State
from src.models.local_govt import LocalGovt
from src.models.workspace import Workspace
from src.payslips.models import (
    Payslip,
    PayslipApproval,
    PayslipAuditLog,
    PayslipBatch,
    PayslipDeliveryAttempt,
    PayslipNotification,
    PayslipPageGroup,
    PayslipProcessingError,
)

__all__ = [
    "User",
    "Role",
    "Permission",
    "UserRole",
    "RolePermission",
    "Department",
    "Unit",
    "State",
    "LocalGovt",
    "Workspace",
    "OnboardingBatch",
    "OnboardingError",
    "Payslip",
    "PayslipApproval",
    "PayslipAuditLog",
    "PayslipBatch",
    "PayslipDeliveryAttempt",
    "PayslipNotification",
    "PayslipPageGroup",
    "PayslipProcessingError",
]