"""Business logic for unit management."""
from fastapi import HTTPException, status

from src.models.unit import Unit
from src.repositories.dept import DepartmentRepository
from src.repositories.unit import UnitRepository
from src.schemas.unit import UnitCreate, UnitUpdate


class UnitService:
    def __init__(
        self, units: UnitRepository, departments: DepartmentRepository
    ) -> None:
        self.units = units
        self.departments = departments

    async def create(self, data: UnitCreate) -> Unit:
        await self._ensure_department_exists(data.department_id)
        await self._ensure_name_available(data.name)
        unit = Unit(
            name=data.name.strip(),
            description=data.description,
            department_id=data.department_id,
        )
        return await self.units.create(unit)

    async def list_all(
        self,
        department_id: int | None = None,
        with_department: bool = False,
    ) -> list[Unit]:
        return await self.units.list_all(
            department_id=department_id,
            with_department=with_department,
        )

    async def list_by_department(self, department_id: int) -> list[Unit]:
        await self._ensure_department_exists(department_id)
        return await self.units.list_by_department(department_id)

    async def get(self, unit_id: int) -> Unit:
        unit = await self.units.get_by_id(unit_id)
        if unit is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Unit not found.",
            )
        return unit

    async def get_with_department(self, unit_id: int) -> Unit:
        unit = await self.units.get_by_id_with_department(unit_id)
        if unit is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Unit not found.",
            )
        return unit

    async def update(self, unit_id: int, data: UnitUpdate) -> Unit:
        unit = await self.get(unit_id)
        await self._ensure_name_available(data.name, exclude_id=unit_id)

        unit.name = data.name.strip()
        unit.description = data.description
        if "department_id" in data.model_fields_set:
            if data.department_id is not None:
                await self._ensure_department_exists(data.department_id)
            unit.department_id = data.department_id
        return await self.units.update(unit)

    async def delete(self, unit_id: int) -> None:
        unit = await self.get(unit_id)
        await self.units.delete(unit)

    async def _ensure_department_exists(self, department_id: int) -> None:
        if await self.departments.get_by_id(department_id) is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Department not found.",
            )

    async def _ensure_name_available(
        self, name: str, exclude_id: int | None = None
    ) -> None:
        if await self.units.name_exists(name, exclude_id=exclude_id):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"A unit named '{name.strip()}' already exists.",
            )
