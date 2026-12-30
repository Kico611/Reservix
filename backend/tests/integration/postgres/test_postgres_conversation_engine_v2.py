import os
import unittest
from decimal import Decimal
from uuid import uuid4
from datetime import (
    datetime,
    timedelta,
    timezone,
    time
)

from zoneinfo import ZoneInfo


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
            ScheduleRepository,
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

        self.schedule_repo = ScheduleRepository(
            self.session
        )

        self.now = datetime(
            2027, 1, 18, 8, 45,
            tzinfo=ZoneInfo("Europe/Sarajevo")
        )

        self.engine = ConversationEngine(
            self.session,
            clock=lambda: self.now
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

        self.schedule_repo.replace_working_hours(
            tenant_id=self.tenant_a.id,
            salon_id=self.salon_a.id,
            employee_id=self.employee.id,
            day_of_week=0,
            intervals=[
                (time(9), time(16))
            ]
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

        self.assertEqual(
            [option.title for option in response.options],
            ["✨ Rezerviraj termin", "📋 Moji termini",
             "❌ Otkaži termin", "🔁 Promijeni salon"]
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
            "🔁 Promijeni salon"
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

        self.assertEqual(
            [option.title for option in response.options],
            ["✨ Rezerviraj termin", "📋 Moji termini", "❌ Otkaži termin"]
        )

        self.assertIsNone(
            self.preference_repo.get_preferred_salon(
                **self.scope(self.dedicated)
            )
        )

    def test_pending_cancellation_intent(self):
        response = self.send("Želim otkazati termin")
        conversation = self.active_session()
        self.assertEqual(conversation.state, "select_salon")
        self.assertEqual(conversation.context["pending_intent"], "cancel")

        response = self.choose(response, "Barber Studio Marko")
        self.assertIn("nemate rezervacija", response.text)
        self.assertEqual(self.active_session().state, "main_menu")

        response = self.send("Moji termini")
        self.assertIn("nemate aktivnih rezervacija", response.text)
        self.assertEqual(self.active_session().state, "main_menu")


    def test_booking_flow_to_slot_overview(self):
        self.select_salon_a()
        response = self.send("Želim termin")
        self.assertEqual(self.active_session().state, "select_service")
        response = self.choose(response, "Šišanje")
        # Sole eligible employee is selected automatically.
        self.assertNotIn("Odabir djelatnika", response.text)
        conversation = self.active_session()
        self.assertEqual(conversation.state, "select_appointment")
        self.assertEqual(conversation.context["service_id"], str(self.service.id))
        self.assertEqual(conversation.context["employee_id"], str(self.employee.id))
        self.assertEqual(conversation.context["date_start"], "2027-01-18")
        self.assertEqual(response.options, ())
        self.assertIn("Ponedjeljak, 18. siječnja", response.text)
        self.assertIn("Ponedjeljak, 25. siječnja", response.text)
        self.assertIn("Jutro:", response.text)
        self.assertIn("Popodne:", response.text)
        self.assertTrue(conversation.context["slot_overview"]["choices"])
        self.assertNotIn("menu", conversation.context)

    def test_employee_choice_with_two_eligible_employees(self):
        second = self.employee_repo.create(tenant_id=self.tenant_a.id,
            salon_id=self.salon_a.id, name="Ivan")
        self.service_repo.assign_to_employee(tenant_id=self.tenant_a.id,
            salon_id=self.salon_a.id, employee_id=second.id, service_id=self.service.id)
        self.select_salon_a()
        response = self.choose(self.send("Želim termin"), "Šišanje")
        self.assertEqual(self.active_session().state, "select_employee")
        self.assertTrue({"Ivan", "Marko"}.issubset({o.title for o in response.options}))
        response = self.choose(response, "Marko")
        self.assertEqual(self.active_session().state, "select_appointment")
        self.send("Natrag")
        self.assertEqual(self.active_session().state, "select_employee")

    def test_only_eligible_employee_is_selected(self):
        second = self.employee_repo.create(tenant_id=self.tenant_a.id,
            salon_id=self.salon_a.id, name="Ivan")
        # Unassigned second employee does not create a redundant choice.
        self.select_salon_a()
        self.choose(self.send("Želim termin"), "Šišanje")
        self.assertEqual(self.active_session().context["employee_id"], str(self.employee.id))
        self.assertEqual(self.active_session().state, "select_appointment")
        self.service_repo.assign_to_employee(tenant_id=self.tenant_a.id,
            salon_id=self.salon_a.id, employee_id=second.id, service_id=self.service.id)
        second.is_active = False
        self.session.flush()
        self.send("Natrag")
        self.assertEqual(self.active_session().state, "select_service")
        self.start_booking()
        self.assertEqual(self.active_session().context["employee_id"], str(self.employee.id))

    def test_no_eligible_employee_does_not_offer_slots(self):
        self.employee.is_active = False
        self.session.flush()
        self.select_salon_a()

        response = self.send("Želim termin")

        self.assertEqual(
            self.active_session().state,
            "select_service"
        )

        self.assertNotIn(
            "Šišanje",
            [option.title for option in response.options]
        )

        self.assertNotIn(
            "employee_id",
            self.active_session().context
        )

        self.assertNotIn(
            "slot_overview",
            self.active_session().context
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

    def test_numeric_selection_and_specific_employee(self):
        self.select_salon_a()
        self.send("1")
        self.assertEqual(self.active_session().state, "select_service")
        response = self.send("1")
        self.assertEqual(self.active_session().state, "select_appointment")
        self.assertEqual(self.active_session().context["employee_id"], str(self.employee.id))
        self.assertEqual(response.options, ())
        self.send("1")
        self.assertEqual(self.active_session().state, "select_appointment")
        self.send("danas u 09:00")
        self.assertEqual(self.active_session().state, "enter_customer_name")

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

    def customer_scope(self):

        return {
            **self.scope(),
            "tenant_id": self.tenant_a.id,
            "salon_id": self.salon_a.id
        }


    def start_booking(self):

        response = self.send(
            "Želim termin"
        )

        if self.active_session().state == "select_salon":

            response = self.choose(
                response,
                "Barber Studio Marko"
            )

        response = self.choose(
            response,
            "Šišanje"
        )

        self.assertEqual(self.active_session().state, "select_appointment")
        self.assertEqual(self.active_session().context["employee_id"], str(self.employee.id))
        return response


    def visible_slots(self):
        from conversations.v2.slot_serializer import deserialize_slot
        choices = self.active_session().context["slot_overview"]["choices"]
        return {number: deserialize_slot(value) for number, value in choices.items()}

    def choose_today(self):
        return self.start_booking()

    def choose_slot(self, title):
        hour, employee = title.split(" – ", 1)
        slot = next(slot for slot in self.visible_slots().values()
                    if slot.local_start.date() == self.now.date()
                    and slot.local_start.strftime("%H:%M") == hour
                    and slot.employee_name == employee)
        return self.send(slot.local_start.strftime("%d.%m.%Y. %H:%M"))


    def prepare_confirmation(
        self,
        slot_title="09:00 – Marko",
        customer_name="Ivan Marić"
    ):

        response = self.choose_today()

        response = self.choose_slot(slot_title)

        if (
            self.active_session().state
            == "enter_customer_name"
        ):

            response = self.send(
                customer_name
            )

        return response


    def upcoming_appointments(self):

        return (
            self.engine.customer_service
            .get_upcoming_appointments(
                **self.customer_scope()
            )
        )

    def test_complete_booking_and_returning_customer(self):

        confirmation = self.prepare_confirmation()

        self.assertEqual(
            self.active_session().state,
            "confirm_booking"
        )

        self.assertIn(
            "Ivan Marić",
            confirmation.text
        )

        self.assertIn(
            "20,00 KM",
            confirmation.text
        )

        # Klijent jos nije spremljen.
        profile = (
            self.engine.customer_service.find_customer(
                **self.customer_scope()
            )
        )

        self.assertIsNone(profile)

        old_button = next(
            option.id
            for option in confirmation.options
            if option.title == "Potvrdi rezervaciju"
        )

        # Prva rezervacija.
        response = self.send(
            option_id=old_button
        )

        self.assertIn(
            "Vaša rezervacija je potvrđena",
            response.text
        )

        self.assertEqual(
            self.active_session().state,
            "main_menu"
        )

        appointments = self.upcoming_appointments()

        self.assertEqual(
            len(appointments),
            1
        )

        first_customer_id = appointments[0].customer_id

        self.assertEqual(
            appointments[0].price,
            Decimal("20.00")
        )

        # Ponovni klik starog gumba ne rezervira opet.
        self.send(
            option_id=old_button
        )

        self.assertEqual(
            len(self.upcoming_appointments()),
            1
        )

        # Druga rezervacija istog klijenta.
        response = self.choose_today()

        response = self.choose_slot("10:00 – Marko")

        # Preskocen je unos imena.
        self.assertEqual(
            self.active_session().state,
            "confirm_booking"
        )

        self.assertIn(
            "Ivan Marić",
            response.text
        )

        self.choose(
            response,
            "Potvrdi rezervaciju"
        )

        appointments = self.upcoming_appointments()

        self.assertEqual(
            len(appointments),
            2
        )

        self.assertTrue(
            all(
                appointment.customer_id
                == first_customer_id
                for appointment in appointments
            )
        )


    def test_text_confirmation_requires_active_offer(self):
        self.select_salon_a()
        self.send("Potvrdi")
        self.assertEqual(self.upcoming_appointments(), [])
        confirmation = self.prepare_confirmation()
        self.assertNotIn("confirmation_code", self.active_session().context)
        self.assertIn("*Potvrdi*", confirmation.text)
        for invalid in ("1", "POTVRDI ABC12345", "ne potvrdi"):
            with self.subTest(text=invalid):
                self.send(invalid)
                self.assertEqual(self.active_session().state, "confirm_booking")
                self.assertEqual(self.upcoming_appointments(), [])
        self.send("  PoTvRdI  ")
        self.assertEqual(len(self.upcoming_appointments()), 1)
        self.send("Potvrdi")
        self.assertEqual(len(self.upcoming_appointments()), 1)


    def test_old_confirmation_cannot_confirm_new_offer(self):

        first = self.prepare_confirmation()

        self.assertNotIn("confirmation_code", self.active_session().context)

        old_button = next(
            option.id
            for option in first.options
            if option.title == "Potvrdi rezervaciju"
        )

        response = self.send(
            "Natrag"
        )

        response = self.choose_slot("10:00 – Marko")

        second = self.send(
            "Ivan Marić"
        )

        self.assertEqual(
            self.active_session().state,
            "confirm_booking"
        )

        # Stari gumb pripada terminu u 09:00.
        self.send(
            option_id=old_button
        )

        self.assertEqual(
            self.upcoming_appointments(),
            []
        )

        # Obsolete code-based text is no longer a valid confirmation.
        self.send("POTVRDI ABC12345")

        self.assertEqual(
            self.upcoming_appointments(),
            []
        )

        # Aktualna potvrda rezervira 10:00.
        self.choose(
            second,
            "Potvrdi rezervaciju"
        )

        appointments = self.upcoming_appointments()

        self.assertEqual(
            len(appointments),
            1
        )

        local_start = appointments[0].starts_at.astimezone(
            ZoneInfo("Europe/Sarajevo")
        )

        self.assertEqual(
            local_start.hour,
            10
        )


    def test_unavailable_slot_does_not_create_customer(self):

        confirmation = self.prepare_confirmation()

        # Administrator blokira odabrani termin
        # prije korisnikove zavrsne potvrde.
        starts_at = self.now.replace(
            hour=9,
            minute=0
        )

        ends_at = starts_at + timedelta(
            minutes=30
        )

        self.schedule_repo.create_time_block(
            tenant_id=self.tenant_a.id,
            salon_id=self.salon_a.id,
            employee_id=self.employee.id,
            starts_at=starts_at,
            ends_at=ends_at,
            block_type="break",
            reason="Test break"
        )

        response = self.choose(
            confirmation,
            "Potvrdi rezervaciju"
        )

        self.assertIn(
            "se promijenila",
            response.text
        )

        self.assertEqual(
            self.active_session().state,
            "select_appointment"
        )

        self.assertFalse(any(slot.local_start.date() == self.now.date()
                             and slot.local_start.strftime("%H:%M") == "09:00"
                             for slot in self.visible_slots().values()))

        profile = (
            self.engine.customer_service.find_customer(
                **self.customer_scope()
            )
        )

        self.assertIsNone(profile)

        self.assertEqual(
            self.upcoming_appointments(),
            []
        )


    def test_price_change_requires_new_confirmation(self):

        confirmation = self.prepare_confirmation()

        # Simulacija promjene cijene u administraciji.
        self.service.price = Decimal("25.00")

        self.session.flush()

        response = self.choose(
            confirmation,
            "Potvrdi rezervaciju"
        )

        self.assertEqual(
            self.active_session().state,
            "select_appointment"
        )

        self.assertEqual(
            self.upcoming_appointments(),
            []
        )

        self.assertIsNone(
            self.engine.customer_service.find_customer(
                **self.customer_scope()
            )
        )

        response = self.choose_slot("09:00 – Marko")

        confirmation = self.send(
            "Ivan Marić"
        )

        self.assertIn(
            "25,00 KM",
            confirmation.text
        )

        self.choose(
            confirmation,
            "Potvrdi rezervaciju"
        )

        appointments = self.upcoming_appointments()

        self.assertEqual(
            len(appointments),
            1
        )

        self.assertEqual(
            appointments[0].price,
            Decimal("25.00")
        )


    def test_no_available_slots_and_back_navigation(self):
        self.schedule_repo.replace_working_hours(
            tenant_id=self.tenant_a.id, salon_id=self.salon_a.id,
            employee_id=self.employee.id, day_of_week=0, intervals=[])
        response = self.start_booking()
        self.assertIn("nema slobodnih termina", response.text)
        self.assertEqual(response.options, ())
        self.assertEqual(self.active_session().state, "select_appointment")
        self.assertEqual(self.visible_slots(), {})
        self.send("0")
        self.assertEqual(self.active_session().state, "select_service")


    def test_seven_day_overview_refresh_and_old_selections(self):
        for weekday in range(5):
            self.schedule_repo.replace_working_hours(
                tenant_id=self.tenant_a.id, salon_id=self.salon_a.id,
                employee_id=self.employee.id, day_of_week=weekday,
                intervals=[(time(9),time(10))])
        first = self.start_booking()
        choices = self.visible_slots()
        first_days = sorted({slot.local_start.date() for slot in choices.values()})
        self.assertEqual(len(first_days), 7)
        self.assertNotIn('Stranica', first.text)
        self.assertNotIn('dalje', first.text)
        self.assertIn('osvježi', first.text)
        self.assertEqual(first_days[0], self.now.date())
        self.schedule_repo.set_override(
            tenant_id=self.tenant_a.id, salon_id=self.salon_a.id,
            employee_id=self.employee.id, target_date=first_days[0], is_day_off=True)
        self.send('osvježi')
        refreshed = self.visible_slots()
        days = sorted({slot.local_start.date() for slot in refreshed.values()})
        self.assertEqual(len(days), 7)
        self.assertEqual(days[:6], first_days[1:])
        self.assertGreater(days[-1], first_days[-1])
        self.assertTrue(set(choices).isdisjoint(refreshed))
        self.send(min(choices, key=int))
        self.assertEqual(self.active_session().state, 'select_appointment')
        self.send(first_days[0].strftime('%d.%m.%Y.') + ' 09:00')
        self.assertEqual(self.active_session().state, 'select_appointment')
        self.assertEqual(set(self.visible_slots()), set(refreshed))

    def test_time_selection_requires_date_when_ambiguous(self):
        self.start_booking()
        response = self.send('09:00')
        self.assertIn('više termina', response.text)
        self.assertEqual(self.active_session().state, 'select_appointment')
        self.send('19.01.2027. 09:00')
        self.assertEqual(self.active_session().state, 'select_appointment')
        self.send('danas u 09:00')
        self.assertEqual(self.active_session().state, 'enter_customer_name')
        self.assertEqual(self.upcoming_appointments(), [])

    def test_colloquial_hour_and_date_clarification(self):
        from conversations.v2.slot_serializer import deserialize_slot

        self.start_booking()
        for text in ('ponedeljak u 9', 'ponedeljak 9'):
            with self.subTest(text=text):
                response = self.send(text)
                self.assertIn('više termina', response.text)
                self.assertIn('18.01.2027. 09:00', response.text)
                self.assertIn('25.01.2027. 09:00', response.text)
                self.assertEqual(self.active_session().state, 'select_appointment')
                self.assertEqual(self.upcoming_appointments(), [])
        response = self.send('19.01.')
        self.assertIn('nije među ponuđenim', response.text)
        self.assertEqual(self.active_session().state, 'select_appointment')
        self.send('25.01.')
        self.assertEqual(self.active_session().state, 'enter_customer_name')
        slot = deserialize_slot(self.active_session().context['slot'])
        self.assertEqual(slot.local_start.strftime('%d.%m. %H:%M'), '25.01. 09:00')
        confirmation = self.send('Ivan Marić')
        self.assertEqual(self.active_session().state, 'confirm_booking')
        self.assertIn('09:00', confirmation.text)
        self.assertEqual(self.upcoming_appointments(), [])

    def test_interactive_slot_clarification_and_stale_buttons(self):
        from conversations.v2.slot_serializer import deserialize_slot

        self.start_booking()
        first = self.send('ponedeljak u 9')
        self.assertIn('više termina', first.text)
        self.assertEqual(self.active_session().state, 'select_appointment')
        old = next(o.id for o in first.options if o.title == '18.01.2027. 09:00')
        self.send('1')
        self.assertEqual(self.active_session().state, 'select_appointment')
        second = self.send('ponedeljak u 9')
        self.send(option_id=old)
        self.assertEqual(self.active_session().state, 'select_appointment')
        self.assertEqual(self.upcoming_appointments(), [])
        self.choose(second, '25.01.2027. 09:00')
        self.assertEqual(self.active_session().state, 'enter_customer_name')
        slot = deserialize_slot(self.active_session().context['slot'])
        self.assertEqual(slot.local_start.strftime('%d.%m. %H:%M'), '25.01. 09:00')
        self.assertEqual(self.upcoming_appointments(), [])

    def test_filtered_slot_pagination_and_back(self):
        self.start_booking()
        first = self.send('ponedeljak popodne')
        self.assertIn('Stranica 1 od', first.text)
        self.assertLessEqual(len(first.options), 10)
        old = first.options[0].id
        second = self.choose(first, 'Sljedeća stranica')
        self.assertIn('Stranica 2 od', second.text)
        self.assertLessEqual(len(second.options), 10)
        self.send(option_id=old)
        self.assertEqual(self.active_session().state, 'select_appointment')
        response = self.choose(second, 'Natrag')
        self.assertEqual(response.options, ())
        self.assertEqual(self.active_session().state, 'select_appointment')
        self.send(option_id=second.options[0].id)
        self.assertEqual(self.active_session().state, 'select_appointment')
        self.assertEqual(self.upcoming_appointments(), [])
        self.send('Natrag')
        self.assertEqual(self.active_session().state, 'select_service')

    def test_change_time_from_booking_confirmation(self):
        from conversations.v2.slot_serializer import deserialize_slot

        self.schedule_repo.replace_working_hours(
            tenant_id=self.tenant_a.id, salon_id=self.salon_a.id,
            employee_id=self.employee.id, day_of_week=1,
            intervals=[(time(9), time(10))])
        first = self.prepare_confirmation()
        old_button = next(o.id for o in first.options if o.title == 'Potvrdi rezervaciju')
        response = self.send('drugi termin sutra')
        self.assertEqual(self.active_session().state, 'select_appointment')
        self.assertNotIn('slot', self.active_session().context)
        self.assertIn('više termina', response.text)
        self.send(option_id=old_button)
        self.assertEqual(self.upcoming_appointments(), [])
        second = self.choose(response, '19.01.2027. 09:30')
        self.assertEqual(self.active_session().state, 'confirm_booking')
        slot = deserialize_slot(self.active_session().context['slot'])
        self.assertEqual(slot.local_start.strftime('%d.%m. %H:%M'), '19.01. 09:30')
        self.assertIn('Ivan Marić', second.text)
        self.send(option_id=old_button)
        self.assertEqual(self.upcoming_appointments(), [])
        self.choose(second, 'Potvrdi rezervaciju')
        appointments = self.upcoming_appointments()
        self.assertEqual(len(appointments), 1)
        self.assertEqual(appointments[0].starts_at, slot.starts_at)

    def test_unavailable_new_time_invalidates_old_confirmation(self):
        first = self.prepare_confirmation()
        old_button = next(o.id for o in first.options if o.title == 'Potvrdi rezervaciju')
        response = self.send('sutra u 22:00')
        self.assertEqual(self.active_session().state, 'select_appointment')
        self.assertNotIn('slot', self.active_session().context)
        self.assertIn('Nema ponuđenih termina', response.text)
        self.send(option_id=old_button)
        self.send('Potvrdi')
        self.assertEqual(self.active_session().state, 'select_appointment')
        self.assertEqual(self.upcoming_appointments(), [])

    def test_colloquial_minutes_in_booking_flow(self):
        from conversations.v2.slot_serializer import deserialize_slot

        self.schedule_repo.replace_working_hours(
            tenant_id=self.tenant_a.id, salon_id=self.salon_a.id,
            employee_id=self.employee.id, day_of_week=0,
            intervals=[(time(9, 15), time(11, 15))])
        self.start_booking()
        response = self.send('ponedeljak 9 i 45')
        self.assertEqual(self.active_session().state, 'select_appointment')
        self.assertIn('više termina', response.text)
        self.choose(response, '25.01.2027. 09:45')
        self.assertEqual(self.active_session().state, 'enter_customer_name')
        slot = deserialize_slot(self.active_session().context['slot'])
        self.assertEqual(slot.local_start.strftime('%d.%m. %H:%M'), '25.01. 09:45')
        self.assertEqual(self.upcoming_appointments(), [])


    def test_colloquial_half_and_typo_interactive_selection(self):
        from conversations.v2.slot_serializer import deserialize_slot

        self.start_booking()
        response = self.send('ponedljak 9ipo')
        self.assertEqual(self.active_session().state, 'select_appointment')
        self.assertIn('više termina', response.text)
        old_button = next(o.id for o in response.options if o.title == '25.01.2027. 09:30')
        response = self.send('ponedjeljak pola 11')
        self.assertEqual(self.active_session().state, 'select_appointment')
        self.assertIn('više termina', response.text)
        self.send(option_id=old_button)
        self.assertEqual(self.active_session().state, 'select_appointment')
        self.assertEqual(self.upcoming_appointments(), [])
        self.choose(response, '25.01.2027. 10:30')
        self.assertEqual(self.active_session().state, 'enter_customer_name')
        slot = deserialize_slot(self.active_session().context['slot'])
        self.assertEqual(slot.local_start.strftime('%d.%m. %H:%M'), '25.01. 10:30')
        self.assertEqual(self.upcoming_appointments(), [])


    def create_appointments(self, count=1):
        slots = self.engine.availability_service.get_available_slots(
            tenant_id=self.tenant_a.id,
            salon_id=self.salon_a.id,
            employee_id=self.employee.id,
            service_id=self.service.id,
            start_date=self.now.date(),
            now=self.now
        )
        # Odabir termina u razmacima od 30 minuta bez preklapanja.
        slots = [slot for slot in slots if slot.local_start.minute in {0, 30}]
        self.assertGreaterEqual(len(slots), count)
        results = []
        for slot in slots[:count]:
            result = self.engine.customer_service.book_for_sender(
                **self.customer_scope(),
                expected_slot=slot,
                full_name="Ivan Marić"
            )
            results.append(result)
        return results


    def get_appointment_record(self, appointment_id):
        from repositories.postgres import AppointmentRepository

        repository = AppointmentRepository(self.session)
        return repository.get_by_id(
            self.tenant_a.id,
            self.salon_a.id,
            appointment_id
        )


    def test_view_appointments_and_pagination(self):
        self.create_appointments(count=6)
        main_menu = self.select_salon_a()
        response = self.choose(main_menu, "📋 Moji termini")

        self.assertEqual(self.active_session().state, "view_appointments")
        self.assertIn("📋 *Moji termini*", response.text)
        self.assertIn(f"📍 Salon: *{self.salon_a.name}*", response.text)
        self.assertIn("Stranica 1 od 2", response.text)
        for index in range(1, 6):
            self.assertIn(f"*Rezervacija #{index}*", response.text)
        self.assertNotIn("*Rezervacija #6*", response.text)
        self.assertIn("📅 Datum: Ponedjeljak, 18. siječnja", response.text)
        self.assertIn("🕒 Vrijeme: 09:00", response.text)
        self.assertIn("✂️ Usluga: Šišanje", response.text)
        self.assertIn("👤 Djelatnik: Marko", response.text)
        for hidden in ("Cijena:", "Trajanje:", "20,00 KM", "30 min"):
            self.assertNotIn(hidden, response.text)

        response = self.choose(response, "Sljedeća stranica")
        self.assertEqual(self.active_session().state, "view_appointments")
        self.assertIn("Stranica 2 od 2", response.text)
        self.assertIn("*Rezervacija #6*", response.text)
        self.assertIn("🕒 Vrijeme: 11:30", response.text)
        self.assertNotIn("*Rezervacija #5*", response.text)
        for hidden in ("Cijena:", "Trajanje:", "20,00 KM", "30 min"):
            self.assertNotIn(hidden, response.text)

        response = self.choose(response, "Prethodna stranica")
        self.assertIn("*Rezervacija #1*", response.text)
        self.assertNotIn("*Rezervacija #6*", response.text)
        self.choose(response, "Natrag")
        self.assertEqual(self.active_session().state, "main_menu")


    def test_direct_cancellation_of_single_appointment(self):
        appointment = self.create_appointments()[0]
        self.select_salon_a()
        response = self.send("Otkaži")

        # Jedan termin: preskačemo odabir rezervacije.
        self.assertEqual(self.active_session().state, "confirm_cancellation")
        self.assertEqual(
            self.active_session().context["appointment_id"],
            str(appointment.id)
        )
        self.assertEqual(self.get_appointment_record(appointment.id).status, "confirmed")
        self.assertNotIn("cancellation_code", self.active_session().context)
        self.assertIn("❌ *Otkazivanje termina*", response.text)
        self.assertIn(f"📍 Salon: *{self.salon_a.name}*", response.text)
        self.assertIn("*Potvrdi*", response.text)
        self.assertNotIn("Cijena:", response.text)
        self.assertNotIn("Trajanje:", response.text)

        old_button = next(
            option.id for option in response.options
            if option.title == "Potvrdi otkazivanje"
        )
        response = self.send(option_id=old_button)
        self.assertIn("uspješno otkazan", response.text)
        self.assertEqual(self.active_session().state, "main_menu")

        cancelled = self.get_appointment_record(appointment.id)
        self.assertEqual(cancelled.status, "cancelled")
        self.assertEqual(cancelled.cancelled_at, self.now)
        self.assertEqual(self.upcoming_appointments(), [])

        self.send(option_id=old_button)
        self.assertEqual(self.get_appointment_record(appointment.id).status, "cancelled")

        # Otkazani termin ponovno je dostupan.
        response = self.choose_today()
        self.assertTrue(any(slot.local_start.date() == self.now.date()
                            and slot.local_start.strftime("%H:%M") == "09:00"
                            for slot in self.visible_slots().values()))


    def test_cancel_selected_appointment(self):
        appointments = self.create_appointments(count=2)
        self.select_salon_a()
        response = self.send("Želim otkazati termin")
        self.assertEqual(self.active_session().state, "select_cancellation")

        response = self.choose(response, "18.01. – 09:30")
        self.assertEqual(self.active_session().state, "confirm_cancellation")
        self.assertEqual(
            self.active_session().context["appointment_id"],
            str(appointments[1].id)
        )
        self.choose(response, "Potvrdi otkazivanje")
        self.assertEqual(
            [appointment.id for appointment in self.upcoming_appointments()],
            [appointments[0].id]
        )
        self.assertEqual(self.get_appointment_record(appointments[1].id).status, "cancelled")


    def test_text_cancellation_requires_active_confirmation(self):
        appointment = self.create_appointments()[0]
        self.select_salon_a()

        # Potvrda iz glavnog izbornika ne otkazuje rezervaciju.
        self.send("Potvrdi")
        self.assertEqual(self.active_session().state, "main_menu")
        self.assertEqual(self.get_appointment_record(appointment.id).status, "confirmed")

        response = self.send("Otkaži")
        self.assertEqual(self.active_session().state, "confirm_cancellation")
        self.assertNotIn("cancellation_code", self.active_session().context)
        self.assertIn("*Potvrdi*", response.text)

        for text in ("1", "POTVRDI ABC12345", "POTVRDI OTKAZIVANJE ABC12345", "ne potvrdi"):
            with self.subTest(text=text):
                self.send(text)
                self.assertEqual(self.active_session().state, "confirm_cancellation")
                self.assertEqual(self.active_session().context["appointment_id"], str(appointment.id))
                self.assertEqual(self.get_appointment_record(appointment.id).status, "confirmed")
                self.assertEqual(len(self.upcoming_appointments()), 1)

        response = self.send("  PoTvRdI  ")
        self.assertIn("uspješno otkazan", response.text)
        self.assertEqual(self.active_session().state, "main_menu")
        self.assertEqual(self.upcoming_appointments(), [])
        cancelled = self.get_appointment_record(appointment.id)
        self.assertEqual(cancelled.status, "cancelled")
        self.assertEqual(cancelled.cancelled_at, self.now)

        # Ponovljena potvrda ne smije ponovno promijeniti rezervaciju.
        cancelled_at = cancelled.cancelled_at
        self.now += timedelta(minutes=1)
        self.send("Potvrdi")
        self.assertEqual(self.upcoming_appointments(), [])
        self.assertEqual(self.get_appointment_record(appointment.id).cancelled_at, cancelled_at)


    def test_stale_cancellation_confirmation(self):
        appointments = self.create_appointments(count=2)
        self.select_salon_a()
        response = self.send("Otkaži")
        first = self.choose(response, "18.01. – 09:00")
        old_button = next(
            option.id for option in first.options
            if option.title == "Potvrdi otkazivanje"
        )
        self.assertNotIn("cancellation_code", self.active_session().context)
        response = self.choose(first, "Natrag")
        second = self.choose(response, "18.01. – 09:30")
        self.assertEqual(self.active_session().context["appointment_id"], str(appointments[1].id))
        new_button = next(
            option.id for option in second.options
            if option.title == "Potvrdi otkazivanje"
        )
        self.assertNotEqual(old_button, new_button)

        for kwargs in ({"option_id": old_button}, {"text": "POTVRDI OTKAZIVANJE ABC12345"}):
            with self.subTest(**kwargs):
                self.send(**kwargs)
                self.assertEqual(self.active_session().state, "confirm_cancellation")
                self.assertEqual(self.active_session().context["appointment_id"], str(appointments[1].id))
                self.assertEqual(len(self.upcoming_appointments()), 2)
                for appointment in appointments:
                    self.assertEqual(self.get_appointment_record(appointment.id).status, "confirmed")

        self.send(option_id=new_button)
        self.assertEqual(self.active_session().state, "main_menu")
        self.assertEqual(
            [appointment.id for appointment in self.upcoming_appointments()],
            [appointments[0].id]
        )
        self.assertEqual(self.get_appointment_record(appointments[0].id).status, "confirmed")
        self.assertEqual(self.get_appointment_record(appointments[1].id).status, "cancelled")


    def test_cannot_cancel_another_customers_appointment(self):
        appointments = self.create_appointments()
        self.select_salon_a()
        response = self.send("Otkaži")
        owner_button = next(
            option.id for option in response.options
            if option.title == "Potvrdi otkazivanje"
        )
        original_sender = self.sender
        try:
            self.sender = "+38763987654"
            response = self.send("Otkaži")
            response = self.choose(response, "Barber Studio Marko")
            self.assertIn("nemate rezervacija", response.text)
            self.send(option_id=owner_button)
            self.send("Potvrdi")
            self.assertEqual(
                self.get_appointment_record(appointments[0].id).status,
                "confirmed"
            )
        finally:
            self.sender = original_sender
        self.assertEqual(len(self.upcoming_appointments()), 1)


    def test_started_appointment_cannot_be_cancelled(self):
        appointment = self.create_appointments()[0]
        self.select_salon_a()
        response = self.send("Otkaži")
        self.now = appointment.starts_at
        response = self.choose(response, "Potvrdi otkazivanje")
        self.assertIn("više nije moguće otkazati", response.text)
        stored = self.get_appointment_record(appointment.id)
        self.assertEqual(stored.status, "confirmed")
        self.assertIsNone(stored.cancelled_at)


    def test_cancellation_from_menu_and_abort(self):
        self.create_appointments()
        main_menu = self.select_salon_a()
        response = self.choose(main_menu, "📋 Moji termini")
        response = self.choose(response, "Otkaži termin")
        self.assertEqual(self.active_session().state, "confirm_cancellation")

        self.send("Odustani")
        self.assertEqual(self.active_session().state, "main_menu")
        self.send("Potvrdi")
        self.assertEqual(self.active_session().state, "main_menu")
        self.assertEqual(len(self.upcoming_appointments()), 1)

        response = self.send("Izbornik")
        response = self.choose(response, "❌ Otkaži termin")
        self.assertEqual(self.active_session().state, "confirm_cancellation")
        self.choose(response, "Potvrdi otkazivanje")
        self.assertEqual(self.upcoming_appointments(), [])


    def test_legacy_cancellation_code_requires_fresh_confirmation(self):
        appointment = self.create_appointments()[0]
        self.select_salon_a()
        first = self.send("Otkaži")
        old_button = next(option.id for option in first.options
                          if option.title == "Potvrdi otkazivanje")
        conversation = self.active_session()
        conversation.context = {**conversation.context, "cancellation_code": "ABC12345"}
        self.session.flush()

        refreshed = self.send("Potvrdi")
        self.assertEqual(self.active_session().state, "confirm_cancellation")
        self.assertNotIn("cancellation_code", self.active_session().context)
        self.assertEqual(self.active_session().context["appointment_id"], str(appointment.id))
        self.assertIn("*Potvrdi*", refreshed.text)
        self.assertEqual(self.get_appointment_record(appointment.id).status, "confirmed")
        self.assertNotIn(old_button, [option.id for option in refreshed.options])
        self.send(option_id=old_button)
        self.assertEqual(self.get_appointment_record(appointment.id).status, "confirmed")
        self.send("Potvrdi")
        self.assertEqual(self.get_appointment_record(appointment.id).status, "cancelled")
        self.assertEqual(self.upcoming_appointments(), [])


    def test_legacy_booking_code_requires_fresh_confirmation(self):
        first = self.prepare_confirmation()
        old_button = next(option.id for option in first.options
                          if option.title == "Potvrdi rezervaciju")
        conversation = self.active_session()
        conversation.context = {**conversation.context, "confirmation_code": "ABC12345"}
        self.session.flush()

        refreshed = self.send("Potvrdi")
        self.assertEqual(self.active_session().state, "confirm_booking")
        self.assertNotIn("confirmation_code", self.active_session().context)
        self.assertIn("*Potvrdi*", refreshed.text)
        self.assertEqual(self.upcoming_appointments(), [])
        self.assertNotIn(old_button, [option.id for option in refreshed.options])
        self.send(option_id=old_button)
        self.assertEqual(self.upcoming_appointments(), [])
        self.send("Potvrdi")
        self.assertEqual(len(self.upcoming_appointments()), 1)


if __name__ == "__main__":
    unittest.main()
