from pydantic import BaseModel, Field
from datetime import datetime

from src.schemas.dept import DepartmentRead


class UnitBase(BaseModel):
    name: str = Field(..., max_length=100)
    description: str | None = Field(None, max_length=255)
   


class UnitCreate(UnitBase):
    department_id: int


class UnitUpdate(UnitBase):
    department_id: int | None = None


class UnitRead(UnitBase):
    id: int
    department_id: int | None
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True
        
class UnitReadWithDepartment(UnitRead):
    department: DepartmentRead | None
    class Config:
        from_attributes = True

  