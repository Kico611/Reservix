from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select, func
from sqlalchemy.orm import Session

from models import (
    Service,
    Employee,
    EmployeeService,
    Salon,
    Tenant,
)

from repositories.postgres.salon_repository import (
    SalonRepository
)

from repositories.postgres.employee_repository import (
    EmployeeRepository
)


@dataclass(frozen=True)
class EmployeeServiceOption:
    employee_id: UUID
    employee_name: str
    duration_minutes: int
    price: Decimal | None


class ServiceRepository:

    def __init__(self, session: Session):
        self.session = session

    def _scoped_query(
        self,
        tenant_id: UUID,
        salon_id: UUID
    ):
        return (
            select(Service)
            .join(Salon, Salon.id == Service.salon_id)
            .where(
                Service.salon_id == salon_id,
                Salon.tenant_id == tenant_id
            )
        )

    def get_by_id(
        self,
        tenant_id: UUID,
        salon_id: UUID,
        service_id: UUID
    ) -> Service | None:

        stmt = self._scoped_query(
            tenant_id,
            salon_id
        ).where(
            Service.id == service_id
        )

        return self.session.scalars(
            stmt
        ).one_or_none()

    def list_by_salon(
        self,
        tenant_id: UUID,
        salon_id: UUID,
        active_only: bool = True,
        *, bookable_only: bool = False
    ) -> list[Service]:

        stmt = self._scoped_query(
            tenant_id,
            salon_id
        )

        stmt = stmt.where(Service.archived_at.is_(None))

        if active_only or bookable_only:
            stmt = stmt.join(
                Tenant,
                Tenant.id == Salon.tenant_id
            ).where(
                Service.is_active.is_(True),
                Salon.is_active.is_(True),
                Tenant.status == "active"
            )

        if bookable_only:
            eligible = select(EmployeeService.employee_id).join(
                Employee, (Employee.id == EmployeeService.employee_id) &
                (Employee.salon_id == EmployeeService.salon_id)
            ).where(
                EmployeeService.service_id == Service.id,
                EmployeeService.salon_id == Service.salon_id,
                EmployeeService.is_active.is_(True),
                Employee.is_active.is_(True),
                Employee.archived_at.is_(None)
            ).correlate(Service).exists()
            stmt = stmt.where(eligible)

        stmt = stmt.order_by(
            Service.name,
            Service.id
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
        duration_minutes: int,
        price: Decimal | None = None,
        description: str | None = None
    ) -> Service:

        salon_repository = SalonRepository(
            self.session
        )

        salon = salon_repository.get_by_id(
            tenant_id,
            salon_id
        )

        if salon is None:
            raise ValueError("Salon not found")

        service = Service(
            salon_id=salon_id,
            name=name,
            duration_minutes=duration_minutes,
            price=price,
            description=description
        )

        self.session.add(service)
        self.session.flush()

        return service

    def set_active(
        self,
        tenant_id: UUID,
        salon_id: UUID,
        service_id: UUID,
        is_active: bool
    ) -> Service | None:

        service = self.get_by_id(
            tenant_id,
            salon_id,
            service_id
        )

        if service is None:
            return None

        if service.archived_at is not None:
            raise ValueError("Archived service cannot be reactivated")

        service.is_active = is_active

        self.session.flush()

        return service

    def assign_to_employee(
        self,
        *,
        tenant_id: UUID,
        salon_id: UUID,
        employee_id: UUID,
        service_id: UUID,
        custom_duration_minutes: int | None = None,
        custom_price: Decimal | None = None
    ) -> EmployeeService:

        employee_repository = EmployeeRepository(
            self.session
        )

        employee = employee_repository.get_by_id(
            tenant_id,
            salon_id,
            employee_id
        )

        service = self.get_by_id(
            tenant_id,
            salon_id,
            service_id
        )

        if employee is None:
            raise ValueError("Employee not found")

        if service is None or service.archived_at is not None:
            raise ValueError("Service not found")

        assignment = self.session.get(
            EmployeeService,
            (employee_id, service_id)
        )

        if assignment is None:
            assignment = EmployeeService(
                salon_id=salon_id,
                employee_id=employee_id,
                service_id=service_id
            )

            self.session.add(assignment)

        assignment.custom_duration_minutes = (
            custom_duration_minutes
        )

        assignment.custom_price = custom_price
        assignment.is_active = True

        self.session.flush()

        return assignment

    def set_assignment_active(
        self,
        *,
        tenant_id: UUID,
        salon_id: UUID,
        employee_id: UUID,
        service_id: UUID,
        is_active: bool
    ) -> EmployeeService | None:

        stmt = (
            select(EmployeeService)
            .join(
                Salon,
                Salon.id == EmployeeService.salon_id
            )
            .where(
                Salon.tenant_id == tenant_id,
                EmployeeService.salon_id == salon_id,
                EmployeeService.employee_id == employee_id,
                EmployeeService.service_id == service_id
            )
        )

        assignment = self.session.scalars(
            stmt
        ).one_or_none()

        if assignment is None:
            return None

        assignment.is_active = is_active

        self.session.flush()

        return assignment

    def list_employees_for_service(
        self,
        tenant_id: UUID,
        salon_id: UUID,
        service_id: UUID
    ) -> list[EmployeeServiceOption]:

        stmt = (
            select(
                Employee.id,
                Employee.name,
                func.coalesce(
                    EmployeeService.custom_duration_minutes,
                    Service.duration_minutes
                ),
                func.coalesce(
                    EmployeeService.custom_price,
                    Service.price
                )
            )
            .select_from(EmployeeService)
            .join(
                Employee,
                Employee.id == EmployeeService.employee_id
            )
            .join(
                Service,
                Service.id == EmployeeService.service_id
            )
            .join(
                Salon,
                Salon.id == EmployeeService.salon_id
            )
            .join(
                Tenant,
                Tenant.id == Salon.tenant_id
            )
            .where(
                Salon.tenant_id == tenant_id,
                EmployeeService.salon_id == salon_id,
                EmployeeService.service_id == service_id,
                EmployeeService.is_active.is_(True),
                Employee.is_active.is_(True),
                Service.is_active.is_(True),
                Salon.is_active.is_(True),
                Tenant.status == "active"
            )
            .order_by(
                Employee.name,
                Employee.id
            )
        )

        rows = self.session.execute(stmt).all()

        return [
            EmployeeServiceOption(
                employee_id=row[0],
                employee_name=row[1],
                duration_minutes=row[2],
                price=row[3]
            )
            for row in rows
        ]