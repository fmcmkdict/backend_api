"""Database access for states and local governments."""

from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.local_govt import LocalGovt
from src.models.state import State


class LocationRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def list_states(self) -> list[State]:
        result = await self.db.scalars(select(State).order_by(State.name))
        return list(result.all())

    async def get_state(self, state_id: int) -> State | None:
        return await self.db.get(State, state_id)

    async def list_local_govts(self, state_id: int) -> list[LocalGovt]:
        result = await self.db.scalars(
            select(LocalGovt)
            .where(LocalGovt.state_id == state_id)
            .order_by(LocalGovt.name)
        )
        return list(result.all())

    async def list_local_govt_keys(self) -> list[tuple[int, str]]:
        """(state_id, name) of every stored local government."""
        result = await self.db.execute(select(LocalGovt.state_id, LocalGovt.name))
        return [(state_id, name) for state_id, name in result.all()]

    async def add_states(self, states: Sequence[State]) -> None:
        """Insert without committing; the flush assigns each state its id."""
        self.db.add_all(states)
        await self.db.flush()

    def add_local_govts(self, local_govts: Sequence[LocalGovt]) -> None:
        self.db.add_all(local_govts)

    async def commit(self) -> None:
        await self.db.commit()

    async def rollback(self) -> None:
        await self.db.rollback()
