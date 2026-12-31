"""Business logic for bulk user onboarding, spreadsheet ingestion, and error tracking."""

import csv
import io
import logging
import re
import secrets
import string
from datetime import datetime, timezone
from typing import Any
from python_calamine import load_workbook
from pydantic import ValidationError
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.security import hash_password
from src.core.storage import delete_cloudinary_asset, fetch_file_content, upload_raw_file
from src.models.dept import Department
from src.models.local_govt import LocalGovt
from src.models.onboarding import OnboardingBatch, OnboardingError
from src.models.role import Role
from src.models.state import State
from src.models.unit import Unit
from src.models.user import User
from src.repositories.onboarding import OnboardingRepository
from src.schemas.onboarding import BulkUserRow
from src.services.activation import enqueue_activation, prepare_activation

logger = logging.getLogger(__name__)

TEMPLATE_COLUMNS = [
    "sur_name",
    "first_name",
    "other_name",
    "email",
    "ippis_number",
    "sex",
    "file_number",
    "designation",
    "educational_qualification",
    "salary_structure",
    "department_name",
    "unit_name",
    "state_of_origin",
    "local_govt",
    "date_of_birth",
    "date_of_first_appointment",
    "date_of_confirmation",
    "date_of_last_promotion",
    "pfa",
    "pfa_pin",
]


def generate_temp_password(length: int = 12) -> str:
    """Generate a high-entropy random password for staff without email."""
    alphabet = string.ascii_letters + string.digits + "!@#$%&*"
    return "".join(secrets.choice(alphabet) for _ in range(length))


class OnboardingService:
    def __init__(self, repository: OnboardingRepository, db: AsyncSession) -> None:
        self.repository = repository
        self.db = db

    def generate_template_csv(self) -> bytes:
        """Generate a sample CSV template for bulk onboarding."""
        output = io.StringIO()
        writer = csv.DictWriter(output, fieldnames=TEMPLATE_COLUMNS)
        writer.writeheader()
        writer.writerow({
            "sur_name": "Doe",
            "first_name": "John",
            "other_name": "Francis",
            "email": "john.doe@example.gov.ng",
            "ippis_number": "IPPIS102938",
            "sex": "Male",
            "file_number": "FN/2026/001",
            "designation": "Administrative Officer II",
            "educational_qualification": "B.Sc Public Administration",
            "salary_structure": "CONPSS 08/02",
            "department_name": "Administration",
            "unit_name": "Human Resources",
            "state_of_origin": "Benue",
            "local_govt": "Makurdi",
            "date_of_birth": "1990-05-15",
            "date_of_first_appointment": "2020-01-10",
            "date_of_confirmation": "2022-01-10",
            "date_of_last_promotion": "2024-07-01",
            "pfa": "Stanbic IBTC Pension Managers",
            "pfa_pin": "PEN100928374",
        })
        writer.writerow({
            "sur_name": "Smith",
            "first_name": "Jane",
            "other_name": "",
            "email": "",  # Example of user without email
            "ippis_number": "IPPIS102939",
            "sex": "Female",
            "file_number": "FN/2026/002",
            "designation": "Accountant I",
            "educational_qualification": "B.Sc Accounting",
            "salary_structure": "CONPSS 09/01",
            "department_name": "Finance",
            "unit_name": "Accounts",
            "state_of_origin": "Nasarawa",
            "local_govt": "Obi",
            "date_of_birth": "1992-08-20",
            "date_of_first_appointment": "2021-03-01",
            "date_of_confirmation": "2023-03-01",
            "date_of_last_promotion": "2025-01-01",
            "pfa": "ARM Pension Managers",
            "pfa_pin": "PEN100928375",
        })
        return output.getvalue().encode("utf-8")

    def parse_file_records(self, file_content: bytes, filename: str) -> list[dict[str, Any]]:
        """Parse CSV or Excel file content into a list of normalized dictionaries."""
        lower_name = filename.lower()
        records: list[dict[str, Any]] = []

        if lower_name.endswith(".csv"):
            text_stream = io.StringIO(file_content.decode("utf-8-sig", errors="replace"))
            reader = csv.DictReader(text_stream)
            for row in reader:
                cleaned_row = {
                    k.strip().lower().replace(" ", "_"): (v.strip() if isinstance(v, str) and v.strip() != "" else None)
                    for k, v in row.items()
                    if k is not None
                }
                if any(cleaned_row.values()):
                    records.append(cleaned_row)
        else:
            # Excel formats (.xlsx, .xls) via python-calamine
            workbook = load_workbook(io.BytesIO(file_content))
            sheet = workbook.get_sheet_by_index(0)
            rows = sheet.to_python()
            if not rows or len(rows) < 2:
                return []

            headers = [
                str(h).strip().lower().replace(" ", "_") if h is not None else f"col_{i}"
                for i, h in enumerate(rows[0])
            ]
            for row in rows[1:]:
                cleaned_row = {}
                for h, val in zip(headers, row):
                    if val is None or str(val).strip() == "":
                        cleaned_row[h] = None
                    else:
                        # Excel numbers arrive as floats: 123456 must not become "123456.0".
                        if isinstance(val, float) and val.is_integer():
                            val = int(val)
                        cleaned_row[h] = str(val).strip()
                if any(cleaned_row.values()):
                    records.append(cleaned_row)

        # The IPPIS number is text. A file may still carry "123456.0" as typed or
        # exported text, so drop that decimal tail for CSV and Excel alike.
        for record in records:
            ippis = record.get("ippis_number")
            if ippis:
                record["ippis_number"] = re.sub(r"^(\d+)\.0+$", r"\1", ippis)

        return records

    async def _get_departments_and_units_cache(self) -> tuple[dict[str, int], dict[str, int]]:
        """Pre-fetch all departments and units into lookup dicts."""
        dept_result = await self.db.execute(select(Department.name, Department.id))
        dept_cache = {name.strip().lower(): dept_id for name, dept_id in dept_result.all()}

        unit_result = await self.db.execute(select(Unit.name, Unit.id))
        unit_cache = {name.strip().lower(): unit_id for name, unit_id in unit_result.all()}

        return dept_cache, unit_cache

    @staticmethod
    def _location_key(name: str) -> str:
        """Ignore case and extra spaces, as the location import does."""
        return " ".join(name.split()).casefold()

    async def _get_location_cache(
        self,
    ) -> tuple[dict[str, int], dict[tuple[int, str], int]]:
        """States by name, and local governments by (state_id, name)."""
        states = await self.db.execute(select(State.name, State.id))
        state_cache = {self._location_key(name): state_id for name, state_id in states.all()}

        local_govts = await self.db.execute(
            select(LocalGovt.state_id, LocalGovt.name, LocalGovt.id)
        )
        local_govt_cache = {
            (state_id, self._location_key(name)): local_govt_id
            for state_id, name, local_govt_id in local_govts.all()
        }
        return state_cache, local_govt_cache

    async def _get_default_role(self) -> Role | None:
        """Fetch the default 'staff' role."""
        result = await self.db.execute(select(Role).where(Role.name == "staff"))
        return result.scalar_one_or_none()

    async def process_batch(
        self,
        batch_id: int,
        file_url: str,
        created_by_id: int | None = None,
    ) -> None:
        """Process an onboarding batch asynchronously chunk by chunk."""
        batch = await self.repository.get_batch_by_id(batch_id)
        if not batch:
            logger.error(f"Batch {batch_id} not found.")
            return

        # Prefer the id passed with the task. Fall back to the uploader stored on the batch.
        creator_id = created_by_id if created_by_id is not None else batch.uploaded_by_id

        await self.repository.update_batch_status(batch_id, status="PROCESSING")

        try:
            file_content = await fetch_file_content(file_url)
            records = self.parse_file_records(file_content, batch.original_filename)
        except Exception as exc:
            logger.exception(f"Failed to fetch or parse file for batch {batch_id}: {exc}")
            await self.repository.update_batch_status(
                batch_id, status="FAILED", completed=True
            )
            return

        total_records = len(records)
        if total_records == 0:
            await self.repository.update_batch_status(
                batch_id, status="FAILED", total_records=0, completed=True
            )
            return

        await self.repository.update_batch_status(batch_id, status="PROCESSING", total_records=total_records)

        dept_cache, unit_cache = await self._get_departments_and_units_cache()
        state_cache, local_govt_cache = await self._get_location_cache()
        default_role = await self._get_default_role()

        success_count = 0
        failure_count = 0
        error_rows: list[dict[str, Any]] = []
        credentials_export_rows: list[dict[str, str]] = []
        db_errors: list[OnboardingError] = []

        seen_ippis: set[str] = set()
        seen_usernames: set[str] = set()
        seen_emails: set[str] = set()
        seen_file_numbers: set[str] = set()

        chunk_size = 200
        for i in range(0, total_records, chunk_size):
            chunk = records[i : i + chunk_size]
            chunk_valid_users: list[User] = []

            # 1. Gather identifiers to pre-check existing DB records in a single query
            chunk_ippis = [r.get("ippis_number") for r in chunk if r.get("ippis_number")]
            chunk_usernames = [ippis.lower() for ippis in chunk_ippis]
            chunk_emails = [r.get("email").lower() for r in chunk if r.get("email")]
            chunk_files = [r.get("file_number") for r in chunk if r.get("file_number")]

            existing_conditions = []
            if chunk_ippis:
                existing_conditions.append(User.ippis_number.in_(chunk_ippis))
            if chunk_usernames:
                existing_conditions.append(func.lower(User.username).in_(chunk_usernames))
            if chunk_emails:
                existing_conditions.append(User.email.in_(chunk_emails))
            if chunk_files:
                existing_conditions.append(User.file_number.in_(chunk_files))

            existing_ippis_set = set()
            existing_usernames_set = set()
            existing_emails_set = set()
            existing_files_set = set()

            if existing_conditions:
                stmt = select(User.ippis_number, User.username, User.email, User.file_number).where(
                    or_(*existing_conditions)
                )
                existing_res = await self.db.execute(stmt)
                for exp_row in existing_res.all():
                    if exp_row[0]:
                        existing_ippis_set.add(exp_row[0])
                    if exp_row[1]:
                        existing_usernames_set.add(exp_row[1].lower())
                    if exp_row[2]:
                        existing_emails_set.add(exp_row[2].lower())
                    if exp_row[3]:
                        existing_files_set.add(exp_row[3])

            # 2. Validate row by row
            for offset, row_data in enumerate(chunk):
                row_number = i + offset + 2  # 1-based + 1 for header
                identifier = row_data.get("ippis_number") or f"Row {row_number}"

                # Pydantic schema validation
                try:
                    validated = BulkUserRow.model_validate(row_data)
                except ValidationError as val_err:
                    first_err = val_err.errors()[0]
                    field = ".".join(map(str, first_err.get("loc", [])))
                    msg = first_err.get("msg", "Invalid value")
                    failure_count += 1
                    err = OnboardingError(
                        batch_id=batch_id,
                        row_number=row_number,
                        row_identifier=identifier,
                        field_name=field,
                        error_message=msg,
                    )
                    db_errors.append(err)
                    error_rows.append({
                        "row_number": row_number,
                        "identifier": identifier,
                        "field": field,
                        "error": msg,
                    })
                    continue

                # In-file duplicate checks
                if validated.ippis_number in seen_ippis:
                    failure_count += 1
                    msg = f"Duplicate IPPIS number '{validated.ippis_number}' within file."
                    db_errors.append(OnboardingError(batch_id=batch_id, row_number=row_number, row_identifier=identifier, field_name="ippis_number", error_message=msg))
                    error_rows.append({"row_number": row_number, "identifier": identifier, "field": "ippis_number", "error": msg})
                    continue

                # The IPPIS number is the username. Usernames stay unique ignoring case.
                username = validated.ippis_number
                if username.lower() in seen_usernames:
                    failure_count += 1
                    msg = f"Duplicate IPPIS number '{username}' within file."
                    db_errors.append(OnboardingError(batch_id=batch_id, row_number=row_number, row_identifier=identifier, field_name="ippis_number", error_message=msg))
                    error_rows.append({"row_number": row_number, "identifier": identifier, "field": "ippis_number", "error": msg})
                    continue

                if validated.email and validated.email.lower() in seen_emails:
                    failure_count += 1
                    msg = f"Duplicate email '{validated.email}' within file."
                    db_errors.append(OnboardingError(batch_id=batch_id, row_number=row_number, row_identifier=identifier, field_name="email", error_message=msg))
                    error_rows.append({"row_number": row_number, "identifier": identifier, "field": "email", "error": msg})
                    continue

                if validated.file_number and validated.file_number in seen_file_numbers:
                    failure_count += 1
                    msg = f"Duplicate file number '{validated.file_number}' within file."
                    db_errors.append(OnboardingError(batch_id=batch_id, row_number=row_number, row_identifier=identifier, field_name="file_number", error_message=msg))
                    error_rows.append({"row_number": row_number, "identifier": identifier, "field": "file_number", "error": msg})
                    continue

                # Database collision checks
                if validated.ippis_number in existing_ippis_set:
                    failure_count += 1
                    msg = f"IPPIS number '{validated.ippis_number}' already exists in database."
                    db_errors.append(OnboardingError(batch_id=batch_id, row_number=row_number, row_identifier=identifier, field_name="ippis_number", error_message=msg))
                    error_rows.append({"row_number": row_number, "identifier": identifier, "field": "ippis_number", "error": msg})
                    continue

                if username.lower() in existing_usernames_set:
                    failure_count += 1
                    msg = f"An account with username '{username}' (the IPPIS number) already exists."
                    db_errors.append(OnboardingError(batch_id=batch_id, row_number=row_number, row_identifier=identifier, field_name="ippis_number", error_message=msg))
                    error_rows.append({"row_number": row_number, "identifier": identifier, "field": "ippis_number", "error": msg})
                    continue

                if validated.email and validated.email.lower() in existing_emails_set:
                    failure_count += 1
                    msg = f"Email '{validated.email}' already exists in database."
                    db_errors.append(OnboardingError(batch_id=batch_id, row_number=row_number, row_identifier=identifier, field_name="email", error_message=msg))
                    error_rows.append({"row_number": row_number, "identifier": identifier, "field": "email", "error": msg})
                    continue

                if validated.file_number and validated.file_number in existing_files_set:
                    failure_count += 1
                    msg = f"File number '{validated.file_number}' already exists in database."
                    db_errors.append(OnboardingError(batch_id=batch_id, row_number=row_number, row_identifier=identifier, field_name="file_number", error_message=msg))
                    error_rows.append({"row_number": row_number, "identifier": identifier, "field": "file_number", "error": msg})
                    continue

                # Department & Unit foreign key lookups
                department_id = None
                if validated.department_name:
                    department_id = dept_cache.get(validated.department_name.strip().lower())
                    if not department_id:
                        failure_count += 1
                        msg = f"Department '{validated.department_name}' does not exist."
                        db_errors.append(OnboardingError(batch_id=batch_id, row_number=row_number, row_identifier=identifier, field_name="department_name", error_message=msg))
                        error_rows.append({"row_number": row_number, "identifier": identifier, "field": "department_name", "error": msg})
                        continue

                unit_id = None
                if validated.unit_name:
                    unit_id = unit_cache.get(validated.unit_name.strip().lower())
                    if not unit_id:
                        failure_count += 1
                        msg = f"Unit '{validated.unit_name}' does not exist."
                        db_errors.append(OnboardingError(batch_id=batch_id, row_number=row_number, row_identifier=identifier, field_name="unit_name", error_message=msg))
                        error_rows.append({"row_number": row_number, "identifier": identifier, "field": "unit_name", "error": msg})
                        continue

                # A local government name is only unique within its state.
                state_of_origin_id = None
                local_govt_id = None
                origin_error: tuple[str, str] | None = None
                if validated.state_of_origin:
                    state_of_origin_id = state_cache.get(self._location_key(validated.state_of_origin))
                    if not state_of_origin_id:
                        origin_error = ("state_of_origin", f"State '{validated.state_of_origin}' does not exist.")
                    elif validated.local_govt:
                        local_govt_id = local_govt_cache.get(
                            (state_of_origin_id, self._location_key(validated.local_govt))
                        )
                        if not local_govt_id:
                            origin_error = (
                                "local_govt",
                                f"Local government '{validated.local_govt}' is not in "
                                f"state '{validated.state_of_origin}'.",
                            )
                elif validated.local_govt:
                    origin_error = ("state_of_origin", "A local government requires a state of origin.")
                if origin_error:
                    field, msg = origin_error
                    failure_count += 1
                    db_errors.append(OnboardingError(batch_id=batch_id, row_number=row_number, row_identifier=identifier, field_name=field, error_message=msg))
                    error_rows.append({"row_number": row_number, "identifier": identifier, "field": field, "error": msg})
                    continue

                # Mark seen to prevent duplicate collisions later in the same file
                seen_ippis.add(validated.ippis_number)
                seen_usernames.add(username.lower())
                if validated.email:
                    seen_emails.add(validated.email.lower())
                if validated.file_number:
                    seen_file_numbers.add(validated.file_number)

                # Credentials assignment:
                # - If user has email: generate dummy password, issue activation token, send activation email
                # - If no email: generate secure temp password, must_change_password=True, export in credentials report
                full_name = f"{validated.first_name} {validated.sur_name}"
                if validated.email:
                    temp_pwd = secrets.token_urlsafe(16)
                    hashed_pwd = hash_password(temp_pwd)
                    must_change = False
                else:
                    temp_pwd = generate_temp_password(12)
                    hashed_pwd = hash_password(temp_pwd)
                    must_change = True
                    credentials_export_rows.append({
                        "ippis_number": validated.ippis_number,
                        "username": username,
                        "full_name": full_name,
                        "temporary_password": temp_pwd,
                    })

                user = User(
                    sur_name=validated.sur_name,
                    first_name=validated.first_name,
                    other_name=validated.other_name,
                    email=validated.email.lower() if validated.email else None,
                    username=username,
                    ippis_number=validated.ippis_number,
                    sex=validated.sex,
                    file_number=validated.file_number,
                    designation=validated.designation,
                    educational_qualification=validated.educational_qualification,
                    salary_structure=validated.salary_structure,
                    department_id=department_id,
                    unit_id=unit_id,
                    state_of_origin_id=state_of_origin_id,
                    local_govt_id=local_govt_id,
                    date_of_birth=validated.date_of_birth,
                    date_of_first_appointment=validated.date_of_first_appointment,
                    date_of_confirmation=validated.date_of_confirmation,
                    date_of_last_promotion=validated.date_of_last_promotion,
                    pfa=validated.pfa,
                    pfa_pin=validated.pfa_pin,
                    hashed_password=hashed_pwd,
                    is_active=True,
                    must_change_password=must_change,
                    created_by_id=creator_id,
                    onboarding_batch_id=batch_id,
                )
                if default_role:
                    user.roles.append(default_role)

                chunk_valid_users.append(user)

            # Insert chunk of valid users
            if chunk_valid_users:
                invitations = [prepare_activation(user) for user in chunk_valid_users]
                self.db.add_all(chunk_valid_users)
                await self.db.commit()
                success_count += len(chunk_valid_users)

                for invitation in invitations:
                    if invitation:
                        await enqueue_activation(invitation.id)

        # Save any row errors to the database
        if db_errors:
            await self.repository.add_errors(db_errors)

        # Upload error report CSV to Cloudinary if failures occurred
        error_report_url = None
        error_report_public_id = None
        if error_rows:
            err_buffer = io.StringIO()
            err_writer = csv.DictWriter(err_buffer, fieldnames=["row_number", "identifier", "field", "error"])
            err_writer.writeheader()
            err_writer.writerows(error_rows)
            try:
                err_upload = await upload_raw_file(
                    err_buffer.getvalue().encode("utf-8"),
                    filename=f"error_report_batch_{batch_id}.csv",
                    folder="alis/onboarding/errors",
                )
                error_report_public_id = err_upload.get("public_id")
                error_report_url = err_upload.get("secure_url")
            except Exception as err_exc:
                logger.error(f"Failed to upload error CSV for batch {batch_id}: {err_exc}")

        # Upload credentials CSV to Cloudinary if non-email users were created
        cred_report_url = None
        cred_report_public_id = None
        if credentials_export_rows:
            cred_buffer = io.StringIO()
            cred_writer = csv.DictWriter(cred_buffer, fieldnames=["ippis_number", "username", "full_name", "temporary_password"])
            cred_writer.writeheader()
            cred_writer.writerows(credentials_export_rows)
            try:
                cred_upload = await upload_raw_file(
                    cred_buffer.getvalue().encode("utf-8"),
                    filename=f"credentials_batch_{batch_id}.csv",
                    folder="alis/onboarding/credentials",
                )
                cred_report_public_id = cred_upload.get("public_id")
                cred_report_url = cred_upload.get("secure_url")
            except Exception as cred_exc:
                logger.error(f"Failed to upload credentials CSV for batch {batch_id}: {cred_exc}")

        # Determine final status
        if failure_count == 0 and success_count > 0:
            final_status = "COMPLETED"
        elif failure_count > 0 and success_count > 0:
            final_status = "COMPLETED_WITH_ERRORS"
        else:
            final_status = "FAILED"

        await self.repository.update_batch_status(
            batch_id=batch_id,
            status=final_status,
            success_count=success_count,
            failure_count=failure_count,
            error_report_public_id=error_report_public_id,
            error_report_url=error_report_url,
            credentials_report_public_id=cred_report_public_id,
            credentials_report_url=cred_report_url,
            completed=True,
        )
