from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from models import (
    WhatsAppChannel,
    SalonChannel,
    Salon,
    Tenant,
)

from repositories.postgres.salon_repository import (
    SalonRepository
)


class ChannelRepository:

    CHANNEL_TYPES = {
        "shared",
        "dedicated"
    }

    CHANNEL_STATUSES = {
        "active",
        "inactive",
        "suspended"
    }

    def __init__(self, session: Session):
        self.session = session

    def get_by_id(
        self,
        channel_id: UUID,
        lock: bool = False
    ) -> WhatsAppChannel | None:

        stmt = select(WhatsAppChannel).where(
            WhatsAppChannel.id == channel_id
        )

        if lock:
            stmt = stmt.with_for_update()
            stmt = stmt.execution_options(
                populate_existing=True
            )

        return self.session.scalars(
            stmt
        ).one_or_none()

    def get_by_provider_id(
        self,
        provider: str,
        provider_channel_id: str
    ) -> WhatsAppChannel | None:

        stmt = select(WhatsAppChannel).where(
            WhatsAppChannel.provider
            == provider.strip().lower(),

            WhatsAppChannel.provider_channel_id
            == provider_channel_id.strip()
        )

        return self.session.scalars(
            stmt
        ).one_or_none()

    def list_all(
        self,
        active_only: bool = True
    ) -> list[WhatsAppChannel]:

        stmt = select(WhatsAppChannel)

        if active_only:
            stmt = stmt.where(
                WhatsAppChannel.status == "active"
            )

        stmt = stmt.order_by(
            WhatsAppChannel.name,
            WhatsAppChannel.id
        )

        return list(
            self.session.scalars(stmt).all()
        )

    def create(
        self,
        *,
        name: str,
        provider: str,
        provider_channel_id: str,
        phone_number: str,
        credential_ref: str,
        channel_type: str,
        status: str = "inactive"
    ) -> WhatsAppChannel:

        if channel_type not in self.CHANNEL_TYPES:
            raise ValueError("Invalid channel type")

        if status not in self.CHANNEL_STATUSES:
            raise ValueError("Invalid channel status")

        provider = provider.strip().lower()
        provider_channel_id = provider_channel_id.strip()

        if not all([
            name.strip(),
            provider,
            provider_channel_id,
            phone_number.strip(),
            credential_ref.strip()
        ]):
            raise ValueError(
                "Channel configuration is incomplete"
            )

        channel = WhatsAppChannel(
            name=name.strip(),
            provider=provider,
            provider_channel_id=provider_channel_id,
            phone_number=phone_number.strip(),
            credential_ref=credential_ref.strip(),
            channel_type=channel_type,
            status=status
        )

        self.session.add(channel)
        self.session.flush()

        return channel

    def set_status(
        self,
        channel_id: UUID,
        status: str
    ) -> WhatsAppChannel | None:

        if status not in self.CHANNEL_STATUSES:
            raise ValueError("Invalid channel status")

        channel = self.get_by_id(
            channel_id,
            lock=True
        )

        if channel is None:
            return None

        channel.status = status

        self.session.flush()

        return channel

    def link_salon(
        self,
        *,
        tenant_id: UUID,
        salon_id: UUID,
        channel_id: UUID
    ) -> SalonChannel:

        channel = self.get_by_id(
            channel_id,
            lock=True
        )

        if channel is None:
            raise ValueError("Channel not found")

        salon_repository = SalonRepository(
            self.session
        )

        salon = salon_repository.get_by_id(
            tenant_id,
            salon_id
        )

        if salon is None:
            raise ValueError("Salon not found")

        # Dedicated kanal moze imati samo jedan
        # aktivno povezani salon
        if channel.channel_type == "dedicated":

            stmt = select(SalonChannel).where(
                SalonChannel.channel_id == channel_id,
                SalonChannel.is_active.is_(True),
                SalonChannel.salon_id != salon_id
            )

            existing = self.session.scalars(
                stmt
            ).first()

            if existing is not None:
                raise ValueError(
                    "Dedicated channel already has an active salon"
                )

        assignment = self.session.get(
            SalonChannel,
            (channel_id, salon_id)
        )

        if assignment is None:

            assignment = SalonChannel(
                channel_id=channel_id,
                salon_id=salon_id,
                channel_type=channel.channel_type,
                is_active=True
            )

            self.session.add(assignment)

        else:
            assignment.is_active = True

        self.session.flush()

        return assignment

    def unlink_salon(
        self,
        *,
        tenant_id: UUID,
        salon_id: UUID,
        channel_id: UUID
    ) -> bool:

        channel = self.get_by_id(
            channel_id,
            lock=True
        )

        if channel is None:
            return False

        salon_repository = SalonRepository(
            self.session
        )

        salon = salon_repository.get_by_id(
            tenant_id,
            salon_id
        )

        if salon is None:
            return False

        assignment = self.session.get(
            SalonChannel,
            (channel_id, salon_id)
        )

        if assignment is None:
            return False

        if not assignment.is_active:
            return False

        assignment.is_active = False

        self.session.flush()

        return True

    def list_by_salon(
        self,
        tenant_id: UUID,
        salon_id: UUID,
        active_only: bool = True
    ) -> list[WhatsAppChannel]:

        stmt = (
            select(WhatsAppChannel)
            .join(
                SalonChannel,
                SalonChannel.channel_id
                == WhatsAppChannel.id
            )
            .join(
                Salon,
                Salon.id == SalonChannel.salon_id
            )
            .join(
                Tenant,
                Tenant.id == Salon.tenant_id
            )
            .where(
                Salon.tenant_id == tenant_id,
                Salon.id == salon_id
            )
        )

        if active_only:
            stmt = stmt.where(
                SalonChannel.is_active.is_(True),
                WhatsAppChannel.status == "active",
                Salon.is_active.is_(True),
                Tenant.status == "active"
            )

        stmt = stmt.order_by(
            WhatsAppChannel.name,
            WhatsAppChannel.id
        )

        return list(
            self.session.scalars(stmt).all()
        )

    def get_active_salons(
        self,
        channel_id: UUID
    ) -> list[Salon]:

        stmt = (
            select(Salon)
            .join(
                SalonChannel,
                SalonChannel.salon_id == Salon.id
            )
            .join(
                WhatsAppChannel,
                WhatsAppChannel.id
                == SalonChannel.channel_id
            )
            .join(
                Tenant,
                Tenant.id == Salon.tenant_id
            )
            .where(
                SalonChannel.channel_id == channel_id,
                SalonChannel.is_active.is_(True),
                WhatsAppChannel.status == "active",
                Salon.is_active.is_(True),
                Tenant.status == "active"
            )
            .order_by(
                Salon.name,
                Salon.id
            )
        )

        return list(
            self.session.scalars(stmt).all()
        )