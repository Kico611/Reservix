import json

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from services.postgres import AvailableSlot


def serialize_slot(slot: AvailableSlot) -> str:

    return json.dumps(
        {
            "tenant_id": str(slot.tenant_id),
            "salon_id": str(slot.salon_id),
            "employee_id": str(slot.employee_id),
            "employee_name": slot.employee_name,
            "service_id": str(slot.service_id),
            "starts_at": slot.starts_at.isoformat(),
            "ends_at": slot.ends_at.isoformat(),
            "duration_minutes": slot.duration_minutes,
            "price": (
                str(slot.price)
                if slot.price is not None
                else None
            ),
            "currency": slot.currency,
            "timezone_name": slot.timezone_name
        },
        ensure_ascii=False,
        separators=(",", ":")
    )


def deserialize_slot(value: str) -> AvailableSlot:

    data = json.loads(value)

    return AvailableSlot(
        tenant_id=UUID(data["tenant_id"]),
        salon_id=UUID(data["salon_id"]),
        employee_id=UUID(data["employee_id"]),
        employee_name=data["employee_name"],
        service_id=UUID(data["service_id"]),
        starts_at=datetime.fromisoformat(
            data["starts_at"]
        ),
        ends_at=datetime.fromisoformat(
            data["ends_at"]
        ),
        duration_minutes=data["duration_minutes"],
        price=(
            Decimal(data["price"])
            if data["price"] is not None
            else None
        ),
        currency=data["currency"],
        timezone_name=data["timezone_name"]
    )