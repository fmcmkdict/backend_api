"""Import states and local governments."""

from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.local_govt import LocalGovt
from src.models.state import State
from src.repositories.location import LocationRepository
from src.schemas.location import LocationImportResult, LocationRow

# Misspellings in the source data, corrected so that names typed correctly in
# bulk onboarding files still match.
STATE_SPELLINGS = {"Nassarawa": "Nasarawa"}


def _clean(value: object) -> str:
    """Trim and collapse repeated spaces."""
    return " ".join(str(value if value is not None else "").split())


def _unprocessable(detail: object) -> HTTPException:
    return HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail)


async def require_valid_origin(
    db: AsyncSession, state_id: int | None, local_govt_id: int | None
) -> None:
    """A local government is optional but must be in the state of origin."""
    detail = None
    if state_id is None:
        if local_govt_id is not None:
            detail = "A local government requires a state of origin."
    elif await db.get(State, state_id) is None:
        detail = "State of origin does not exist."
    elif local_govt_id is not None:
        local_govt = await db.get(LocalGovt, local_govt_id)
        if local_govt is None or local_govt.state_id != state_id:
            detail = "Local government does not belong to the state of origin."
    if detail:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail)


class LocationService:
    def __init__(self, locations: LocationRepository) -> None:
        self.locations = locations

    async def list_states(self) -> list[State]:
        return await self.locations.list_states()

    async def list_local_govts(self, state_id: int) -> list[LocalGovt]:
        if await self.locations.get_state(state_id) is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "State not found.")
        return await self.locations.list_local_govts(state_id)

    @staticmethod
    def parse_mapping(mapping: dict[str, list[str]]) -> list[LocationRow]:
        """Flatten {state: [local governments]} into rows. One bad name rejects all."""
        rows: list[LocationRow] = []
        for state_name, lga_names in mapping.items():
            state = _clean(state_name)
            state = STATE_SPELLINGS.get(state, state)
            rows.extend(
                LocationRow(state_name=state, lga_name=_clean(name)) for name in lga_names
            )
        if not rows:
            raise ValueError("The location data is empty.")
        return rows

    async def import_locations(self, rows: list[LocationRow]) -> LocationImportResult:
        """Create the states and local governments that are not stored yet.

        Names are compared without regard to case, so running the import again, or
        a source that spells "Obi" as "OBI", adds nothing twice. All or nothing.
        """
        # casefolded names -> first spelling seen in the data
        states_in_file: dict[str, str] = {}
        pairs: dict[tuple[str, str], str] = {}
        for row in rows:
            state_key = row.state_name.casefold()
            states_in_file.setdefault(state_key, row.state_name)
            pairs.setdefault((state_key, row.lga_name.casefold()), row.lga_name)

        try:
            states = {s.name.casefold(): s for s in await self.locations.list_states()}
            new_states = [
                State(name=name)
                for key, name in states_in_file.items()
                if key not in states
            ]
            await self.locations.add_states(new_states)
            states.update({s.name.casefold(): s for s in new_states})

            stored = {
                (state_id, name.casefold())
                for state_id, name in await self.locations.list_local_govt_keys()
            }
            new_local_govts = [
                LocalGovt(name=name, state_id=states[state_key].id)
                for (state_key, lga_key), name in pairs.items()
                if (states[state_key].id, lga_key) not in stored
            ]
            self.locations.add_local_govts(new_local_govts)
            await self.locations.commit()
        except IntegrityError:
            await self.locations.rollback()
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "Locations changed during the import. Run it again.",
            ) from None

        return LocationImportResult(
            states_created=len(new_states),
            states_existing=len(states_in_file) - len(new_states),
            local_govts_created=len(new_local_govts),
            local_govts_existing=len(pairs) - len(new_local_govts),
            duplicate_rows=len(rows) - len(pairs),
        )
