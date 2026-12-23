import re

from uuid import UUID

from sqlalchemy import select, delete, func
from sqlalchemy.orm import Session
from sqlalchemy.dialects.postgresql import insert

from models import (
    CustomerSalonPreference,
    Salon,
    Tenant,
    SalonChannel,
    WhatsAppChannel,
)


class SalonPreferenceRepository:

    SENDER_TYPES = {
        "phone",
        "lid",
        "bsuid"
    }

    def __init__(self, session: Session):
        self.session = session

    @classmethod
    def _normalize_sender(
        cls,
        sender_type: str,
        sender: str
    ) -> tuple[str, str]:

        sender_type = sender_type.strip().lower()
        sender = sender.strip()

        if sender_type not in cls.SENDER_TYPES:

            raise ValueError(
                "Invalid sender type"
            )

        if not sender or len(sender) > 255:

            raise ValueError(
                "Invalid sender identifier"
            )

        if sender_type == "phone":

            if not re.fullmatch(
                r"\+[1-9][0-9]{1,14}",
                sender
            ):

                raise ValueError(
                    "Invalid phone number"
                )

        return sender_type, sender

    def _get_active_shared_salon(
        self,
        channel_id: UUID,
        salon_id: UUID
    ) -> Salon | None:

        stmt = (
            select(Salon)
            .join(
                Tenant,
                Tenant.id == Salon.tenant_id
            )
            .join(
                SalonChannel,
                SalonChannel.salon_id == Salon.id
            )
            .join(
                WhatsAppChannel,
                WhatsAppChannel.id
                == SalonChannel.channel_id
            )
            .where(
                Salon.id == salon_id,
                SalonChannel.channel_id == channel_id,
                SalonChannel.is_active.is_(True),
                Salon.is_active.is_(True),
                Tenant.status == "active",
                WhatsAppChannel.status == "active",
                WhatsAppChannel.channel_type == "shared"
            )
        )

        return self.session.scalars(
            stmt
        ).one_or_none()

    def get_preferred_salon(
        self,
        *,
        channel_id: UUID,
        sender_type: str,
        sender: str
    ) -> Salon | None:

        sender_type, sender = self._normalize_sender(
            sender_type,
            sender
        )

        stmt = select(
            CustomerSalonPreference.salon_id
        ).where(
            CustomerSalonPreference.channel_id
            == channel_id,
            CustomerSalonPreference.sender_type
            == sender_type,
            CustomerSalonPreference.sender
            == sender
        )

        salon_id = self.session.scalar(stmt)

        if salon_id is None:
            return None

        # Ne koristimo spremljeni salon ako vise
        # nije aktivan ili povezan s kanalom.
        return self._get_active_shared_salon(
            channel_id,
            salon_id
        )

    def set_preference(
        self,
        *,
        channel_id: UUID,
        sender_type: str,
        sender: str,
        salon_id: UUID
    ) -> CustomerSalonPreference:

        sender_type, sender = self._normalize_sender(
            sender_type,
            sender
        )

        salon = self._get_active_shared_salon(
            channel_id,
            salon_id
        )

        if salon is None:

            raise ValueError(
                "Salon is not available on this shared channel"
            )

        # Ako preferencija postoji, azuriramo salon.
        # Ako ne postoji, kreiramo novi zapis.
        stmt = (
            insert(CustomerSalonPreference)
            .values(
                channel_id=channel_id,
                sender_type=sender_type,
                sender=sender,
                salon_id=salon_id
            )
            .on_conflict_do_update(
                index_elements=[
                    "channel_id",
                    "sender_type",
                    "sender"
                ],
                set_={
                    "salon_id": salon_id,
                    "updated_at": func.clock_timestamp()
                }
            )
            .returning(CustomerSalonPreference)
        )

        return self.session.scalars(
            stmt,
            execution_options={
                "populate_existing": True
            }
        ).one()

    def clear_preference(
        self,
        *,
        channel_id: UUID,
        sender_type: str,
        sender: str
    ) -> bool:

        sender_type, sender = self._normalize_sender(
            sender_type,
            sender
        )

        stmt = (
            delete(CustomerSalonPreference)
            .where(
                CustomerSalonPreference.channel_id
                == channel_id,
                CustomerSalonPreference.sender_type
                == sender_type,
                CustomerSalonPreference.sender
                == sender
            )
            .returning(
                CustomerSalonPreference.channel_id
            )
        )

        result = self.session.execute(
            stmt
        ).scalar_one_or_none()

        return result is not None