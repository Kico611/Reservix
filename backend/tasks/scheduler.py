import logging

from apscheduler.schedulers.background import BackgroundScheduler

logger = logging.getLogger(__name__)


def create_scheduler(maintenance_repository):

    scheduler = BackgroundScheduler()

    scheduler.add_job(
        maintenance_repository.cleanup_expired_data,
        trigger="cron",
        hour=3,
        minute=0,
        id="cleanup_expired_data",
        replace_existing=True,
        max_instances=1,
        coalesce=True
    )

    return scheduler