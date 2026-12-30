from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from models import Employee, Salon, Tenant
from repositories.postgres.salon_repository import (
    SalonRepository
)


class EmployeeRepository:

    def __init__(self, session: Session):
        self.session = session

    def _scoped_query(
        self,
        tenant_id: UUID,
        salon_id: UUID
    ):
        return (
            select(Employee)
            .join(Salon, Salon.id == Employee.salon_id)
            .where(
                Employee.salon_id == salon_id,
                Salon.tenant_id == tenant_id
            )
        )

    def get_by_id(
        self,
        tenant_id: UUID,
        salon_id: UUID,
        employee_id: UUID
    ) -> Employee | None:

        stmt = self._scoped_query(
            tenant_id,
            salon_id
        ).where(
            Employee.id == employee_id
        )

        return self.session.scalars(
            stmt
        ).one_or_none()

    def list_by_salon(
        self,
        tenant_id: UUID,
        salon_id: UUID,
        active_only: bool = True
    ) -> list[Employee]:

        stmt = self._scoped_query(
            tenant_id,
            salon_id
        )

        stmt = stmt.where(Employee.archived_at.is_(None))

        if active_only:
            stmt = stmt.join(
                Tenant,
                Tenant.id == Salon.tenant_id
            ).where(
                Employee.is_active.is_(True),
                Salon.is_active.is_(True),
                Tenant.status == "active"
            )

        stmt = stmt.order_by(
            Employee.name,
            Employee.id
        )

        return list(
            self.session.scalars(stmt).all()
        )

    def create(
        self,
        *,
        tenant_id: UUID,
        salon_id: UUID,
        name: str,
        phone_number: str | None = None
    ) -> Employee:

        salon_repository = SalonRepository(
            self.session
        )

        salon = salon_repository.get_by_id(
            tenant_id,
            salon_id
        )

        if salon is None:
            raise ValueError("Salon not found")

        employee = Employee(
            salon_id=salon_id,
            name=name,
            phone_number=phone_number
        )

        self.session.add(employee)
        self.session.flush()

        return employee

    def set_active(
        self,
        tenant_id: UUID,
        salon_id: UUID,
        employee_id: UUID,
        is_active: bool
    ) -> Employee | None:

        employee = self.get_by_id(
            tenant_id,
            salon_id,
            employee_id
        )

        if employee is None:
            return None

        if employee.archived_at is not None:
            raise ValueError("Archived employee cannot be reactivated")

        employee.is_active = is_active

        self.session.flush()

        return employee