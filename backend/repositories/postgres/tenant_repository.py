from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from models import Tenant


class TenantRepository:

    def __init__(self, session: Session):
        self.session = session

    def get_by_id(
        self,
        tenant_id: UUID
    ) -> Tenant | None:

        return self.session.get(Tenant, tenant_id)

    def list_all(
        self,
        active_only: bool = True
    ) -> list[Tenant]:

        stmt = select(Tenant)

        if active_only:
            stmt = stmt.where(
                Tenant.status == "active"
            )

        stmt = stmt.order_by(
            Tenant.name,
            Tenant.id
        )

        return list(
            self.session.scalars(stmt).all()
        )

    def create(
        self,
        *,
        name: str
    ) -> Tenant:

        tenant = Tenant(name=name)

        self.session.add(tenant)
        self.session.flush()

        return tenant

    def update_status(
        self,
        tenant_id: UUID,
        status: str
    ) -> Tenant | None:

        if status not in {
            "active",
            "suspended",
            "inactive"
        }:
            raise ValueError("Invalid tenant status")

        tenant = self.get_by_id(tenant_id)

        if tenant is None:
            return None

        tenant.status = status

        self.session.flush()

        return tenant