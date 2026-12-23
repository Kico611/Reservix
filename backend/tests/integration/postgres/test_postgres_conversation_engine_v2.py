import os
import unittest

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4


@unittest.skipUnless(
    os.getenv("RUN_POSTGRES_TESTS") == "1",
    "PostgreSQL integration tests are disabled"
)
class TestConversationEngineV2(unittest.TestCase):

    def setUp(self):

        from sqlalchemy import text

        from core.database import SessionLocal

        from repositories.postgres import (
            TenantRepository,
            SalonRepository,
            ChannelRepository,
            EmployeeRepository,
            ServiceRepository,
            SessionRepository,
            SalonPreferenceRepository,
        )

        from conversations.v2 import (
            ConversationEngine,
        )

        self.session = SessionLocal()

        self.addCleanup(self.session.close)
        self.addCleanup(self.session.rollback)

        self.assertEqual(
            self.session.execute(
                text("SELECT current_database()")
            ).scalar_one(),
            "reservix_dev"
        )

        self.tenant_repo = TenantRepository(
            self.session
        )

        self.salon_repo = SalonRepository(
            self.session
        )

        self.channel_repo = ChannelRepository(
            self.session
        )

        self.employee_repo = EmployeeRepository(
            self.session
        )

        self.service_repo = ServiceRepository(
            self.session
        )

        self.session_repo = SessionRepository(
            self.session
        )

        self.preference_repo = SalonPreferenceRepository(
            self.session
        )

        self.engine = ConversationEngine(
            self.session
        )

        self.tenant_a = self.tenant_repo.create(
            name="Conversation Business A"
        )

        self.tenant_b = self.tenant_repo.create(
            name="Conversation Business B"
        )

        self.salon_a = self.create_salon(
            self.tenant_a.id,
            "Barber Studio Marko"
        )

        self.salon_b = self.create_salon(
            self.tenant_b.id,
            "Beauty Studio Ana"
        )

        self.employee = self.employee_repo.create(
            tenant_id=self.tenant_a.id,
            salon_id=self.salon_a.id,
            name="Marko"
        )

        self.service = self.service_repo.create(
            tenant_id=self.tenant_a.id,
            salon_id=self.salon_a.id,
            name="Šišanje",
            duration_minutes=30,
            price=Decimal("20.00")
        )

        self.service_repo.assign_to_employee(
            tenant_id=self.tenant_a.id,
            salon_id=self.salon_a.id,
            employee_id=self.employee.id,
            service_id=self.service.id
        )

        self.shared = self.create_channel(
            "shared",
            "+38763000001"
        )

        self.dedicated = self.create_channel(
            "dedicated",
            "+38763000002"
        )

        self.link(
            self.shared,
            self.salon_a
        )

        self.link(
            self.shared,
            self.salon_b
        )

        self.link(
            self.dedicated,
            self.salon_a
        )

        self.sender = "+38763123456"

    def create_salon(
        self,
        tenant_id,
        name
    ):

        return self.salon_repo.create(
            tenant_id=tenant_id,
            name=name,
            city="Mostar",
            country="BA",
            currency="BAM",
            timezone="Europe/Sarajevo"
        )

    def create_channel(
        self,
        channel_type,
        phone_number
    ):

        from integrations.whatsapp.v2 import (
            ChannelConfig,
        )

        channel = self.channel_repo.create(
            name=f"Test {channel_type}",
            provider="whapi",
            provider_channel_id=(
                f"conversation-test-{uuid4()}"
            ),
            phone_number=phone_number,
            credential_ref="test-secret",
            channel_type=channel_type,
            status="active"
        )

        return ChannelConfig(
            id=channel.id,
            provider=channel.provider,
            provider_channel_id=(
                channel.provider_channel_id
            ),
            credential_ref=channel.credential_ref,
            status=channel.status
        )

    def link(self, channel, salon):

        self.channel_repo.link_salon(
            tenant_id=salon.tenant_id,
            salon_id=salon.id,
            channel_id=channel.id
        )

    def scope(self, channel=None):

        channel = channel or self.shared

        return {
            "channel_id": channel.id,
            "sender_type": "phone",
            "sender": self.sender
        }

    def send(
        self,
        text=None,
        option_id=None,
        channel=None
    ):

        from integrations.whatsapp.v2 import (
            IncomingMessage,
            WhatsAppRecipient,
        )

        channel = channel or self.shared

        message = IncomingMessage(
            channel_id=channel.id,
            provider_message_id=str(uuid4()),
            sender=WhatsAppRecipient(
                "phone",
                self.sender
            ),
            timestamp=datetime.now(timezone.utc),
            message_type=(
                "button_reply"
                if option_id is not None
                else "text"
            ),
            text=text,
            selected_option_id=option_id
        )

        return self.engine.process(
            channel=channel,
            message=message
        )

    def choose(
        self,
        response,
        title,
        channel=None
    ):

        option = next(
            option
            for option in response.options
            if option.title == title
        )

        return self.send(
            option_id=option.id,
            channel=channel
        )

    def active_session(self, channel=None):

        return self.session_repo.get_active(
            **self.scope(channel)
        )

    def select_salon_a(self):

        response = self.send("Pozdrav")

        return self.choose(
            response,
            "Barber Studio Marko"
        )

    def test_first_shared_conversation(self):

        response = self.send("Pozdrav")

        self.assertEqual(
            self.active_session().state,
            "select_salon"
        )

        self.assertEqual(
            len(response.options),
            2
        )

        response = self.choose(
            response,
            "Barber Studio Marko"
        )

        self.assertEqual(
            self.active_session().state,
            "main_menu"
        )

        self.assertEqual(
            len(response.options),
            4
        )

        self.assertIn(
            "Promijeni salon",
            [
                option.title
                for option in response.options
            ]
        )

        preferred = self.preference_repo.get_preferred_salon(
            **self.scope()
        )

        self.assertEqual(
            preferred.id,
            self.salon_a.id
        )

    def test_remembered_salon_after_expiration(self):

        self.select_salon_a()

        conversation = self.active_session()

        conversation.expires_at = (
            datetime.now(timezone.utc)
            - timedelta(minutes=1)
        )

        self.session.flush()

        self.assertIsNone(
            self.active_session()
        )

        response = self.send("Pozdrav")

        self.assertEqual(
            self.active_session().state,
            "main_menu"
        )

        self.assertIn(
            self.salon_a.name,
            response.text
        )

        self.assertEqual(
            self.active_session().salon_id,
            self.salon_a.id
        )

    def test_change_salon(self):

        main_menu = self.select_salon_a()

        response = self.choose(
            main_menu,
            "Promijeni salon"
        )

        self.assertEqual(
            self.active_session().state,
            "select_salon"
        )

        # Novi odabir jos nije napravljen.
        preferred = self.preference_repo.get_preferred_salon(
            **self.scope()
        )

        self.assertEqual(
            preferred.id,
            self.salon_a.id
        )

        response = self.choose(
            response,
            "Beauty Studio Ana"
        )

        self.assertEqual(
            self.active_session().salon_id,
            self.salon_b.id
        )

        preferred = self.preference_repo.get_preferred_salon(
            **self.scope()
        )

        self.assertEqual(
            preferred.id,
            self.salon_b.id
        )

        self.assertIn(
            self.salon_b.name,
            response.text
        )

    def test_dedicated_channel(self):

        response = self.send(
            "Pozdrav",
            channel=self.dedicated
        )

        self.assertEqual(
            self.active_session(
                self.dedicated
            ).state,
            "main_menu"
        )

        self.assertEqual(
            len(response.options),
            3
        )

        self.assertNotIn(
            "Promijeni salon",
            [
                option.title
                for option in response.options
            ]
        )

        self.assertIsNone(
            self.preference_repo.get_preferred_salon(
                **self.scope(self.dedicated)
            )
        )

    def test_pending_cancellation_intent(self):

        response = self.send(
            "Želim otkazati termin"
        )

        conversation = self.active_session()

        self.assertEqual(
            conversation.state,
            "select_salon"
        )

        self.assertEqual(
            conversation.context["pending_intent"],
            "cancel"
        )

        self.choose(
            response,
            "Barber Studio Marko"
        )

        self.assertEqual(
            self.active_session().state,
            "select_cancellation"
        )

        # Izravna naredba za pregled termina.
        self.send("Moji termini")

        self.assertEqual(
            self.active_session().state,
            "view_appointments"
        )

    def test_booking_flow_to_date_selection(self):

        self.select_salon_a()

        response = self.send(
            "Želim termin"
        )

        self.assertEqual(
            self.active_session().state,
            "select_service"
        )

        response = self.choose(
            response,
            "Šišanje"
        )

        self.assertEqual(
            self.active_session().state,
            "select_employee"
        )

        self.assertIn(
            "Bilo koji djelatnik",
            [
                option.title
                for option in response.options
            ]
        )

        self.choose(
            response,
            "Marko"
        )

        conversation = self.active_session()

        self.assertEqual(
            conversation.state,
            "select_date"
        )

        self.assertEqual(
            conversation.context["service_id"],
            str(self.service.id)
        )

        self.assertEqual(
            conversation.context["employee_id"],
            str(self.employee.id)
        )

        self.assertNotIn(
            "menu",
            conversation.context
        )

    def test_stale_menu_is_rejected(self):

        salon_menu = self.send(
            "Pozdrav"
        )

        old_option_id = next(
            option.id
            for option in salon_menu.options
            if option.title
            == "Barber Studio Marko"
        )

        main_menu = self.choose(
            salon_menu,
            "Barber Studio Marko"
        )

        response = self.send(
            option_id=old_option_id
        )

        self.assertEqual(
            self.active_session().state,
            "main_menu"
        )

        self.assertEqual(
            response.options,
            main_menu.options
        )

        self.assertEqual(
            self.active_session().salon_id,
            self.salon_a.id
        )

    def test_numeric_selection_and_any_employee(self):

        self.select_salon_a()

        # Prva opcija pocetnog izbornika:
        # Rezerviraj termin.
        response = self.send("1")

        self.assertEqual(
            self.active_session().state,
            "select_service"
        )

        # Prva i jedina dostupna usluga.
        response = self.send("1")

        self.assertEqual(
            self.active_session().state,
            "select_employee"
        )

        # Prva opcija: Bilo koji djelatnik.
        self.send("1")

        self.assertEqual(
            self.active_session().state,
            "select_date"
        )

        self.assertIsNone(
            self.active_session()
            .context["employee_id"]
        )

    def test_unavailable_remembered_salon(self):

        self.select_salon_a()

        self.salon_repo.set_active(
            self.tenant_a.id,
            self.salon_a.id,
            False
        )

        response = self.send(
            "Pozdrav"
        )

        self.assertEqual(
            self.active_session().state,
            "select_salon"
        )

        self.assertEqual(
            [
                option.title
                for option in response.options
            ],
            ["Beauty Studio Ana"]
        )


if __name__ == "__main__":
    unittest.main()