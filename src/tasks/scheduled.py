"""Periodic scheduled jobs for ALIS background maintenance."""

from datetime import datetime, timedelta, timezone
import logging
from src.core.database import asyncSessionLocal
from src.core.storage import delete_cloudinary_asset
from src.core.taskiq import broker
from src.repositories.onboarding import OnboardingRepository

logger = logging.getLogger(__name__)


@broker.task(
    task_name="purge_stale_onboarding_files",
    queue_name="scheduled",
    schedule=[{"cron": "0 2 * * *"}],  # Daily at 2:00 AM UTC
)
async def purge_stale_onboarding_files() -> None:
    """Purge onboarding batch raw files and error reports older than 30 days from Cloudinary."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=30)
    logger.info(f"Running scheduled Cloudinary purge for batches older than {cutoff}")

    async with asyncSessionLocal() as session:
        repository = OnboardingRepository(session)
        batches = await repository.get_stale_batches_to_purge(cutoff)
        for batch in batches:
            logger.info(f"Purging Cloudinary assets for batch_id={batch.id}")
            if batch.cloudinary_public_id:
                try:
                    await delete_cloudinary_asset(batch.cloudinary_public_id, resource_type="raw")
                except Exception as exc:
                    logger.warning(f"Error purging raw file {batch.cloudinary_public_id}: {exc}")

            if batch.error_report_public_id:
                try:
                    await delete_cloudinary_asset(batch.error_report_public_id, resource_type="raw")
                except Exception as exc:
                    logger.warning(f"Error purging error report {batch.error_report_public_id}: {exc}")

            if batch.credentials_report_public_id:
                try:
                    await delete_cloudinary_asset(batch.credentials_report_public_id, resource_type="raw")
                except Exception as exc:
                    logger.warning(f"Error purging credentials report {batch.credentials_report_public_id}: {exc}")

            await repository.mark_batch_purged(batch.id)

    logger.info("Completed scheduled Cloudinary purge.")
