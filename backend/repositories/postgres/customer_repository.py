import re

from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.dialects.postgresql import insert

from models import (
    Customer,
    CustomerIdentity,
    WhatsAppChannel,
    SalonChannel,
    Salon,
    Tenant,
)


class CustomerRepository:

    IDENTIFIER_TYPES = {
        "phone",
        "lid",
        "bsuid"
    }

    def __init__(self, session: Session):
        self.session = session

    @staticmethod
    def _normalize_phone(phone_number: str) -> str:

        phone_number = phone_number.strip()

        if not re.fullmatch(
            r"\+[1-9][0-9]{1,14}",
            phone_number
        ):
            raise ValueError("Invalid phone number")

        return phone_number

    @staticmethod
    def _normalize_name(full_name: str) -> str:

        full_name = " ".join(full_name.split())

        if not full_name or len(full_name) > 150:
            raise ValueError("Invalid customer name")

        return full_name

    def _normalize_identity(
        self,
        identifier_type: str,
        identifier_value: str
    ) -> tuple[str, str]:

        identifier_type = identifier_type.strip().lower()
        identifier_value = identifier_value.strip()

        if identifier_type not in self.IDENTIFIER_TYPES:
            raise ValueError("Invalid identifier type")

        if not identifier_value or len(identifier_value) > 255:
            raise ValueError("Invalid identifier value")

        if identifier_type == "phone":
            identifier_value = self._normalize_phone(
                identifier_value
            )

        return identifier_type, identifier_value

    def _has_active_channel(
        self,
        tenant_id: UUID,
        channel_id: UUID
    ) -> bool:

        stmt = (
            select(SalonChannel.channel_id)
            .join(
                Salon,
                Salon.id == SalonChannel.salon_id
            )
            .join(
                Tenant,
                Tenant.id == Salon.tenant_id
            )
            .join(
                WhatsAppChannel,
                WhatsAppChannel.id == SalonChannel.channel_id
            )
            .where(
                Salon.tenant_id == tenant_id,
                SalonChannel.channel_id == channel_id,
                SalonChannel.is_active.is_(True),
                Salon.is_active.is_(True),
                Tenant.status == "active",
                WhatsAppChannel.status == "active"
            )
        )

        return bool(
            self.session.scalar(select(stmt.exists()))
        )

    def get_by_id(
        self,
        tenant_id: UUID,
        customer_id: UUID
    ) -> Customer | None:

        stmt = select(Customer).where(
            Customer.tenant_id == tenant_id,
            Customer.id == customer_id
        )

        return self.session.scalars(
            stmt
        ).one_or_none()

    def get_by_phone(
        self,
        tenant_id: UUID,
        phone_number: str
    ) -> Customer | None:

        phone_number = self._normalize_phone(
            phone_number
        )

        stmt = select(Customer).where(
            Customer.tenant_id == tenant_id,
            Customer.phone_number == phone_number
        )

        return self.session.scalars(
            stmt
        ).one_or_none()

    def get_by_identity(
        self,
        *,
        tenant_id: UUID,
        channel_id: UUID,
        identifier_type: str,
        identifier_value: str
    ) -> Customer | None:

        identifier_type, identifier_value = (
            self._normalize_identity(
                identifier_type,
                identifier_value
            )
        )

        if not self._has_active_channel(
            tenant_id,
            channel_id
        ):
            return None

        stmt = (
            select(Customer)
            .join(
                CustomerIdentity,
                (
                    CustomerIdentity.customer_id
                    == Customer.id
                ) & (
                    CustomerIdentity.tenant_id
                    == Customer.tenant_id
                )
            )
            .where(
                Customer.tenant_id == tenant_id,
                CustomerIdentity.channel_id == channel_id,
                CustomerIdentity.identifier_type
                == identifier_type,
                CustomerIdentity.identifier_value
                == identifier_value
            )
        )

        return self.session.scalars(
            stmt
        ).one_or_none()

    def create(
        self,
        *,
        tenant_id: UUID,
        full_name: str | None = None,
        phone_number: str | None = None
    ) -> Customer:

        if full_name is not None:
            full_name = self._normalize_name(
                full_name
            )

        if phone_number is not None:
            phone_number = self._normalize_phone(
                phone_number
            )

        customer = Customer(
            tenant_id=tenant_id,
            full_name=full_name,
            phone_number=phone_number
        )

        self.session.add(customer)
        self.session.flush()

        return customer

    def update_name(
        self,
        tenant_id: UUID,
        customer_id: UUID,
        full_name: str
    ) -> Customer | None:

        customer = self.get_by_id(
            tenant_id,
            customer_id
        )

        if customer is None:
            return None

        customer.full_name = self._normalize_name(
            full_name
        )

        self.session.flush()

        return customer

    def link_identity(
        self,
        *,
        tenant_id: UUID,
        customer_id: UUID,
        channel_id: UUID,
        identifier_type: str,
        identifier_value: str,
        username: str | None = None
    ) -> CustomerIdentity:

        identifier_type, identifier_value = (
            self._normalize_identity(
                identifier_type,
                identifier_value
            )
        )

        customer = self.get_by_id(
            tenant_id,
            customer_id
        )

        if customer is None:
            raise ValueError("Customer not found")

        if not self._has_active_channel(
            tenant_id,
            channel_id
        ):
            raise ValueError(
                "Channel is not active for this tenant"
            )

        if username is not None:
            username = username.strip()

            if not username or len(username) > 100:
                raise ValueError("Invalid username")

        # Atomsko kreiranje identiteta.
        # Ako identitet vec postoji, ne mijenjamo vlasnika.
        stmt = (
            insert(CustomerIdentity)
            .values(
                id=uuid4(),
                tenant_id=tenant_id,
                customer_id=customer_id,
                channel_id=channel_id,
                identifier_type=identifier_type,
                identifier_value=identifier_value,
                username=username
            )
            .on_conflict_do_nothing(
                constraint="uq_customer_identities_identifier"
            )
        )

        self.session.execute(stmt)

        # Dohvacanje i zakljucavanje identiteta
        stmt = (
            select(CustomerIdentity)
            .where(
                CustomerIdentity.tenant_id == tenant_id,
                CustomerIdentity.channel_id == channel_id,
                CustomerIdentity.identifier_type
                == identifier_type,
                CustomerIdentity.identifier_value
                == identifier_value
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        identity = self.session.scalars(
            stmt
        ).one()

        if identity.customer_id != customer_id:
            raise ValueError(
                "Identity already belongs to another customer"
            )

        # Username je promjenjiv podatak,
        # a ne primarni identifikator.
        if username is not None:
            identity.username = username

        self.session.flush()

        return identity

    def list_identities(
        self,
        tenant_id: UUID,
        customer_id: UUID
    ) -> list[CustomerIdentity]:

        stmt = (
            select(CustomerIdentity)
            .where(
                CustomerIdentity.tenant_id == tenant_id,
                CustomerIdentity.customer_id == customer_id
            )
            .order_by(
                CustomerIdentity.created_at,
                CustomerIdentity.id
            )
        )

        return list(
            self.session.scalars(stmt).all()
        )