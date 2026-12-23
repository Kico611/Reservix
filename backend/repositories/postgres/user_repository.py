from uuid import UUID

from sqlalchemy import select, or_
from sqlalchemy.orm import Session

from models import (
    User,
    Membership,
    Tenant,
    Salon,
    Employee,
)

from repositories.postgres.salon_repository import (
    SalonRepository
)

from repositories.postgres.employee_repository import (
    EmployeeRepository
)


class UserRepository:

    ROLES = {
        "owner",
        "admin",
        "employee"
    }

    def __init__(self, session: Session):
        self.session = session

    @staticmethod
    def _validate_firebase_uid(firebase_uid: str):

        if not firebase_uid.strip():
            raise ValueError("Invalid Firebase UID")

        if len(firebase_uid) > 128:
            raise ValueError("Invalid Firebase UID")

    def get_by_id(
        self,
        user_id: UUID,
        lock: bool = False
    ) -> User | None:

        stmt = select(User).where(
            User.id == user_id
        )

        if lock:
            stmt = (
                stmt.with_for_update()
                .execution_options(
                    populate_existing=True
                )
            )

        return self.session.scalars(
            stmt
        ).one_or_none()

    def get_by_firebase_uid(
        self,
        firebase_uid: str
    ) -> User | None:

        self._validate_firebase_uid(firebase_uid)

        stmt = select(User).where(
            User.firebase_uid == firebase_uid
        )

        return self.session.scalars(
            stmt
        ).one_or_none()

    def create(
        self,
        *,
        firebase_uid: str,
        email: str | None = None,
        full_name: str | None = None
    ) -> User:

        self._validate_firebase_uid(firebase_uid)

        if email is not None:
            email = email.strip()

            if not email or len(email) > 255:
                raise ValueError("Invalid email")

        if full_name is not None:
            full_name = " ".join(full_name.split())

            if not full_name or len(full_name) > 150:
                raise ValueError("Invalid full name")

        user = User(
            firebase_uid=firebase_uid,
            email=email,
            full_name=full_name,
            is_super_admin=False,
            is_active=True
        )

        self.session.add(user)
        self.session.flush()

        return user

    def set_active(
        self,
        user_id: UUID,
        is_active: bool
    ) -> User | None:

        user = self.get_by_id(
            user_id,
            lock=True
        )

        if user is None:
            return None

        user.is_active = is_active

        self.session.flush()

        return user

    def get_membership(
        self,
        user_id: UUID,
        tenant_id: UUID,
        salon_id: UUID | None = None
    ) -> Membership | None:

        stmt = select(Membership).where(
            Membership.user_id == user_id,
            Membership.tenant_id == tenant_id
        )

        if salon_id is None:
            stmt = stmt.where(
                Membership.salon_id.is_(None)
            )

        else:
            stmt = stmt.where(
                Membership.salon_id == salon_id
            )

        stmt = stmt.execution_options(
            populate_existing=True
        )

        return self.session.scalars(
            stmt
        ).one_or_none()

    def assign_membership(
        self,
        *,
        user_id: UUID,
        tenant_id: UUID,
        role: str,
        salon_id: UUID | None = None,
        employee_id: UUID | None = None
    ) -> Membership:

        if role not in self.ROLES:
            raise ValueError("Invalid membership role")

        if role == "owner":

            if salon_id is not None or employee_id is not None:
                raise ValueError(
                    "Owner must have tenant-level scope"
                )

        elif role == "admin":

            if salon_id is None or employee_id is not None:
                raise ValueError(
                    "Admin must have salon-level scope"
                )

        elif role == "employee":

            if salon_id is None or employee_id is None:
                raise ValueError(
                    "Employee membership requires salon and employee"
                )

        # Zakljucavanje korisnika radi koordinacije
        # istovremenih izmjena clanstava
        user = self.get_by_id(
            user_id,
            lock=True
        )

        if user is None:
            raise ValueError("User not found")

        tenant = self.session.get(
            Tenant,
            tenant_id
        )

        if tenant is None:
            raise ValueError("Tenant not found")

        if salon_id is not None:

            salon_repo = SalonRepository(
                self.session
            )

            salon = salon_repo.get_by_id(
                tenant_id,
                salon_id
            )

            if salon is None:
                raise ValueError("Salon not found")

        if employee_id is not None:

            employee_repo = EmployeeRepository(
                self.session
            )

            employee = employee_repo.get_by_id(
                tenant_id,
                salon_id,
                employee_id
            )

            if employee is None:
                raise ValueError("Employee not found")

        membership = self.get_membership(
            user_id,
            tenant_id,
            salon_id
        )

        if membership is None:

            membership = Membership(
                user_id=user_id,
                tenant_id=tenant_id,
                salon_id=salon_id,
                employee_id=employee_id,
                role=role,
                is_active=True
            )

            self.session.add(membership)

        else:

            # Ne mijenjamo ulogu ili djelatnika
            # implicitno pri ponovnoj dodjeli.
            if (
                membership.role != role
                or membership.employee_id != employee_id
            ):
                raise ValueError(
                    "Membership already exists with different permissions"
                )

            membership.is_active = True

        self.session.flush()

        return membership

    def list_memberships(
        self,
        user_id: UUID,
        tenant_id: UUID | None = None,
        active_only: bool = True
    ) -> list[Membership]:

        stmt = select(Membership).where(
            Membership.user_id == user_id
        )

        if tenant_id is not None:
            stmt = stmt.where(
                Membership.tenant_id == tenant_id
            )

        if active_only:
            stmt = stmt.where(
                Membership.is_active.is_(True)
            )

        stmt = stmt.order_by(
            Membership.created_at,
            Membership.id
        )

        return list(
            self.session.scalars(stmt).all()
        )

    def list_effective_memberships(
        self,
        user_id: UUID
    ) -> list[Membership]:

        stmt = (
            select(Membership)
            .join(
                User,
                User.id == Membership.user_id
            )
            .join(
                Tenant,
                Tenant.id == Membership.tenant_id
            )
            .outerjoin(
                Salon,
                Salon.id == Membership.salon_id
            )
            .outerjoin(
                Employee,
                Employee.id == Membership.employee_id
            )
            .where(
                Membership.user_id == user_id,
                Membership.is_active.is_(True),
                User.is_active.is_(True),
                Tenant.status == "active",
                or_(
                    Membership.salon_id.is_(None),
                    Salon.is_active.is_(True)
                ),
                or_(
                    Membership.employee_id.is_(None),
                    Employee.is_active.is_(True)
                )
            )
            .order_by(
                Membership.created_at,
                Membership.id
            )
        )

        return list(
            self.session.scalars(stmt).all()
        )

    def set_membership_active(
        self,
        user_id: UUID,
        tenant_id: UUID,
        salon_id: UUID | None = None,
        *,
        is_active: bool
    ) -> Membership | None:

        user = self.get_by_id(
            user_id,
            lock=True
        )

        if user is None:
            return None

        membership = self.get_membership(
            user_id,
            tenant_id,
            salon_id
        )

        if membership is None:
            return None

        membership.is_active = is_active

        self.session.flush()

        return membership