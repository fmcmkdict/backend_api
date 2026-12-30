"""Import states and local governments from a spreadsheet."""

import csv
import io

from fastapi import HTTPException, status
from pydantic import ValidationError
from python_calamine import load_workbook
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.local_govt import LocalGovt
from src.models.state import State
from src.repositories.location import LocationRepository
from src.schemas.location import LocationImportResult, LocationRow

REQUIRED_COLUMNS = ("state_name", "lga_name")
MAX_REPORTED_ERRORS = 20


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
    def parse_file(content: bytes, filename: str) -> list[LocationRow]:
        """Read every data row. One bad row rejects the whole file."""
        try:
            if filename.lower().endswith(".csv"):
                table = list(csv.reader(io.StringIO(content.decode("utf-8-sig"))))
            else:
                workbook = load_workbook(io.BytesIO(content))
                table = workbook.get_sheet_by_index(0).to_python(skip_empty_area=False)
        except Exception as exc:  # calamine raises several unrelated types
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST, "The file could not be read."
            ) from exc

        headers = [_clean(h).lower().replace(" ", "_") for h in table[0]] if table else []
        missing = [column for column in REQUIRED_COLUMNS if column not in headers]
        if missing:
            raise _unprocessable(f"Missing column(s): {', '.join(missing)}.")
        positions = {column: headers.index(column) for column in REQUIRED_COLUMNS}

        rows: list[LocationRow] = []
        errors: list[dict[str, object]] = []
        for number, cells in enumerate(table[1:], start=2):
            values = {
                column: _clean(cells[index]) if index < len(cells) else ""
                for column, index in positions.items()
            }
            if not any(values.values()):
                continue
            try:
                rows.append(LocationRow(**values))
            except ValidationError as exc:
                error = exc.errors()[0]
                errors.append(
                    {"row": number, "field": error["loc"][0], "error": error["msg"]}
                )

        if errors:
            raise _unprocessable(errors[:MAX_REPORTED_ERRORS])
        if not rows:
            raise _unprocessable("The file has no data rows.")
        return rows

    async def import_locations(self, rows: list[LocationRow]) -> LocationImportResult:
        """Create the states and local governments that are not stored yet.

        Names are compared without regard to case, so re-uploading a file, or
        one that spells "Obi" as "OBI", adds nothing twice. All or nothing.
        """
        # casefolded names -> first spelling seen in the file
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
                "Locations changed during the import. Upload the file again.",
            ) from None

        return LocationImportResult(
            states_created=len(new_states),
            states_existing=len(states_in_file) - len(new_states),
            local_govts_created=len(new_local_govts),
            local_govts_existing=len(pairs) - len(new_local_govts),
            duplicate_rows=len(rows) - len(pairs),
        )
