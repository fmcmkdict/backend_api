"""Taskiq tasks for asynchronous bulk user onboarding."""

import json
import logging
from src.core.database import asyncSessionLocal
from src.core.storage import fetch_file_content
from src.core.taskiq import broker
from src.repositories.location import LocationRepository
from src.repositories.onboarding import OnboardingRepository
from src.services.location import LocationService
from src.services.onboarding import OnboardingService

logger = logging.getLogger(__name__)

# {"state name": ["local government name", ...]}
LOCALE_MAPPINGS_URL = "https://temikeezy.github.io/nigeria-geojson-data/data/lgas.json"


@broker.task(
    task_name="process_bulk_onboarding",
    queue_name="onboarding",
    retry_on_error=True,
    retry_count=3,
)
async def process_bulk_onboarding(
    batch_id: int,
    file_url: str,
    created_by_id: int | None = None,
) -> None:
    """Background task that downloads the uploaded file and creates its users.

    created_by_id is the admin who uploaded the batch. Older queued tasks omit
    it; process_batch then uses the batch's uploaded_by_id.
    """
    logger.info(f"Starting bulk onboarding task for batch_id={batch_id}")
    async with asyncSessionLocal() as session:
        repository = OnboardingRepository(session)
        service = OnboardingService(repository, session)
        await service.process_batch(
            batch_id=batch_id,
            file_url=file_url,
            created_by_id=created_by_id,
        )
    logger.info(f"Finished bulk onboarding task for batch_id={batch_id}")


@broker.task(
    task_name="sync_locale_mappings",
    queue_name="onboarding",
    retry_on_error=True,
    retry_count=3,
)
async def sync_locale_mappings() -> None:
    """Create every state, then its local governments, from the public dataset."""
    content = await fetch_file_content(LOCALE_MAPPINGS_URL)
    rows = LocationService.parse_mapping(json.loads(content))
    async with asyncSessionLocal() as session:
        service = LocationService(LocationRepository(session))
        result = await service.import_locations(rows)
    logger.info("Location import finished: %s", result.model_dump())
