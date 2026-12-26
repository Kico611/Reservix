"""Delivery evidence, independent of internal outbox processing state."""
from enum import StrEnum


class DeliveryStatus(StrEnum):
    ACCEPTED = "accepted"
    SENT = "sent"
    DELIVERED = "delivered"
    READ = "read"
    FAILED = "failed"


def effective_delivery_status(statuses) -> DeliveryStatus | None:
    """Preserve positive delivery evidence, even after a delayed failure.

    A failure without confirmed delivery is shown as failed, even if sent
    was observed; all observations remain available for investigation.
    No timestamps are inferred for statuses that were not observed.
    """
    observed = {DeliveryStatus(status) for status in statuses}
    for status in (
        DeliveryStatus.READ, DeliveryStatus.DELIVERED, DeliveryStatus.FAILED,
        DeliveryStatus.SENT, DeliveryStatus.ACCEPTED,
    ):
        if status in observed:
            return status
    return None
