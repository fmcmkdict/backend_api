from fastapi import APIRouter
from src.routers.auth import router as auth_router
from src.routers.dept_router import router as department_router
from src.routers.locations import router as locations_router
from src.routers.onboarding import router as onboarding_router
from src.routers.rbac import router as rbac_router
from src.routers.unit_router import router as unit_router
from src.routers.users import router as users_router
from src.routers.workspaces import router as workspaces_router
from src.payslips.router import router as payslip_router

from src.core.config import settings

api_router = APIRouter()

api_router.include_router(auth_router, prefix=settings.api_prefix)
api_router.include_router(department_router, prefix=settings.api_prefix)
api_router.include_router(locations_router, prefix=settings.api_prefix)
api_router.include_router(onboarding_router, prefix=settings.api_prefix)
api_router.include_router(rbac_router, prefix=settings.api_prefix)
api_router.include_router(unit_router, prefix=settings.api_prefix)
api_router.include_router(users_router, prefix=settings.api_prefix)
api_router.include_router(workspaces_router, prefix=settings.api_prefix)
api_router.include_router(payslip_router, prefix=settings.api_prefix)
