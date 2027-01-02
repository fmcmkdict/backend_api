"""Schemas for importing states and their local governments."""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints

LocationName = Annotated[str, StringConstraints(min_length=2, max_length=100)]


class LocationRow(BaseModel):
    """A local government and the state it belongs to."""

    state_name: LocationName
    lga_name: LocationName


class StateRead(BaseModel):
    id: int
    name: str

    model_config = ConfigDict(from_attributes=True)


class LocalGovtRead(BaseModel):
    id: int
    name: str
    state_id: int

    model_config = ConfigDict(from_attributes=True)


class LocationImportResult(BaseModel):
    states_created: int
    states_existing: int
    local_govts_created: int
    local_govts_existing: int
    duplicate_rows: int


class LocaleMappingQueued(BaseModel):
    task_id: str
    message: str
