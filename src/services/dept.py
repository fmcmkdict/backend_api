"""Business logic for department management."""
from fastapi import HTTPException, status

from src.models.dept import Department
from src.repositories.dept import DepartmentRepository
from src.schemas.dept import DepartmentCreate, DepartmentUpdate


class DepartmentService:
    def __init__(self, departments: DepartmentRepository) -> None:
        self.departments = departments

    async def create(self, data: DepartmentCreate) -> Department:
        department = Department(
            name=data.name,
            description=data.description,
        )
        return await self.departments.create(department)

    async def list_all(self) -> list[Department]:
        return await self.departments.list_all()

    async def get(self, dept_id: int) -> Department:
        department = await self.departments.get_by_id(dept_id)
        if department is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Department not found.",
            )
        return department

    async def update(
        self, dept_id: int, data: DepartmentUpdate
    ) -> Department:
        department = await self.get(dept_id)
        department.name = data.name
        department.description = data.description
        return await self.departments.update(department)
