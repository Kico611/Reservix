from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from models import Salon, Tenant


class SalonRepository:

    def __init__(self, session: Session):
        self.session = session

    def get_by_id(
        self,
        tenant_id: UUID,
        salon_id: UUID
    ) -> Salon | None:

        stmt = select(Salon).where(
            Salon.id == salon_id,
            Salon.tenant_id == tenant_id
        ).execution_options(populate_existing=True)

        return self.session.scalars(
            stmt
        ).one_or_none()

    def list_by_tenant(
        self,
        tenant_id: UUID,
        active_only: bool = True
    ) -> list[Salon]:

        stmt = select(Salon).where(
            Salon.tenant_id == tenant_id
        )

        if active_only:
            stmt = stmt.join(
                Tenant,
                Tenant.id == Salon.tenant_id
            ).where(
                Salon.is_active.is_(True),
                Tenant.status == "active"
            )

        stmt = stmt.order_by(
            Salon.name,
            Salon.id
        )

        return list(
            self.session.scalars(stmt).all()
        )

    def create(
        self,
        *,
        tenant_id: UUID,
        name: str,
        city: str,
        country: str,
        currency: str,
        timezone: str,
        address: str | None = None
    ) -> Salon:

        salon = Salon(
            tenant_id=tenant_id,
            name=name,
            address=address,
            city=city,
            country=country,
            currency=currency,
            timezone=timezone
        )

        self.session.add(salon)
        self.session.flush()

        return salon

    def set_active(
        self,
        tenant_id: UUID,
        salon_id: UUID,
        is_active: bool
    ) -> Salon | None:

        salon = self.get_by_id(
            tenant_id,
            salon_id
        )

        if salon is None:
            return None

        salon.is_active = is_active

        self.session.flush()

        return salon