from datetime import date, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo
from secrets import token_hex
from conversations.v2.states import ConversationState

from conversations.v2.responses import (
    ConversationResponse,
)

from conversations.v2.menus import (
    MenuEntry,
)

from conversations.v2.intents import (
    normalize_text,
)

from conversations.v2.slot_serializer import (
    serialize_slot,
    deserialize_slot,
)

from services.postgres import (
    CustomerNameRequiredError,
    CustomerIdentityConflictError,
    SlotUnavailableError,
    BookingOfferChangedError,
    InvalidBookingError,
)


class BookingFlowMixin:

    BOOKING_HORIZON_DAYS = 14

    BOOKING_STATES = {
        ConversationState.SELECT_DATE,
        ConversationState.SELECT_APPOINTMENT,
        ConversationState.ENTER_CUSTOMER_NAME,
        ConversationState.CONFIRM_BOOKING
    }

    WEEKDAYS = (
        "Ponedjeljak",
        "Utorak",
        "Srijeda",
        "Četvrtak",
        "Petak",
        "Subota",
        "Nedjelja"
    )

    @staticmethod
    def _with_notice(
        response: ConversationResponse,
        notice: str
    ) -> ConversationResponse:

        return ConversationResponse(
            text=notice + "\n\n" + response.text,
            options=response.options
        )

    def _today(self, flow) -> date:

        return self.clock().astimezone(
            ZoneInfo(flow.salon.timezone)
        ).date()

    def _customer_scope(self, flow) -> dict:

        return {
            **flow.scope,
            "tenant_id": flow.salon.tenant_id,
            "salon_id": flow.salon.id
        }

    @staticmethod
    def _format_price(price, currency) -> str:

        if price is None:
            return "Nije definirana"

        amount = f"{price:.2f}".replace(".", ",")

        if currency == "BAM":
            currency = "KM"

        return f"{amount} {currency}"

    @staticmethod
    def _format_slot_time(slot) -> str:

        local_start = slot.local_start

        result = local_start.strftime("%H:%M")

        # Razlikujemo ponovljene lokalne sate
        # pri prelasku na zimsko racunanje vremena.
        other_fold = local_start.replace(
            fold=1 - local_start.fold
        )

        if (
            local_start.utcoffset()
            != other_fold.utcoffset()
        ):

            result += (
                f" UTC{local_start.strftime('%z')}"
            )

        return result

    def _start_date_selection(
        self,
        flow
    ) -> ConversationResponse:

        flow.context = {
            "service_id": flow.context["service_id"],
            "employee_id": flow.context["employee_id"],
            "date_start": self._today(flow).isoformat()
        }

        return self._show_dates(flow)

    def _show_dates(
        self,
        flow,
        page: int = 0
    ) -> ConversationResponse:

        today = self._today(flow)

        start_date = date.fromisoformat(
            flow.context.get(
                "date_start",
                today.isoformat()
            )
        )

        start_date = max(
            start_date,
            today
        )

        flow.context = {
            "service_id": flow.context["service_id"],
            "employee_id": flow.context["employee_id"],
            "date_start": start_date.isoformat()
        }

        entries = []

        for offset in range(
            self.BOOKING_HORIZON_DAYS
        ):

            target_date = (
                start_date + timedelta(days=offset)
            )

            date_text = target_date.strftime(
                "%d.%m."
            )

            if target_date == today:

                title = f"Danas, {date_text}"

            elif target_date == today + timedelta(days=1):

                title = f"Sutra, {date_text}"

            else:

                weekday = self.WEEKDAYS[
                    target_date.weekday()
                ]

                title = f"{weekday}, {date_text}"

            entries.append(
                MenuEntry(
                    action="select_date",
                    title=title,
                    value=target_date.isoformat()
                )
            )

        return self._render_page(
            flow,
            ConversationState.SELECT_DATE,
            "Odaberite željeni datum.",
            entries,
            page=page
        )

    def _show_slots(
        self,
        flow,
        page: int = 0
    ) -> ConversationResponse:

        selected_date = date.fromisoformat(
            flow.context["selected_date"]
        )

        today = self._today(flow)

        if not (
            today <= selected_date
            < today + timedelta(
                days=self.BOOKING_HORIZON_DAYS
            )
        ):

            return self._with_notice(
                self._show_dates(flow),
                "Odabrani datum više nije dostupan."
            )

        flow.context = {
            "service_id": flow.context["service_id"],
            "employee_id": flow.context["employee_id"],
            "date_start": flow.context["date_start"],
            "selected_date": selected_date.isoformat()
        }

        salon = flow.salon

        service_id = UUID(
            flow.context["service_id"]
        )
        
        service = self.service_repo.get_by_id(
            salon.tenant_id,
            salon.id,
            service_id
        )

        if service is None or not service.is_active:

            return self._with_notice(
                self._show_services(flow),
                "Odabrana usluga više nije dostupna."
            )

        employee_id = flow.context["employee_id"]

        if employee_id is not None:

            employee_id = UUID(employee_id)

        slots = self.availability_service.get_available_slots(
            tenant_id=salon.tenant_id,
            salon_id=salon.id,
            service_id=service_id,
            employee_id=employee_id,
            start_date=selected_date,
            now=self.clock()
        )

        entries = []

        for slot in slots:

            time_text = self._format_slot_time(
                slot
            )

            price_text = self._format_price(
                slot.price,
                slot.currency
            )

            entries.append(
                MenuEntry(
                    action="select_slot",
                    title=(
                        f"{time_text} – "
                        f"{slot.employee_name}"
                    ),
                    value=serialize_slot(slot),
                    description=(
                        f"{slot.duration_minutes} min"
                        f" | {price_text}"
                    )
                )
            )

        date_text = selected_date.strftime(
            "%d.%m.%Y."
        )

        if entries:

            text = (
                f"Slobodni termini za {date_text}"
                "\n\nOdaberite željeni termin."
            )

        else:

            text = (
                f"Za {date_text} nema slobodnih termina."
                "\n\nOdaberite drugi datum."
            )

        return self._render_page(
            flow,
            ConversationState.SELECT_APPOINTMENT,
            text,
            entries,
            page=page
        )

    def _ask_customer_name(
        self,
        flow
    ) -> ConversationResponse:

        flow.state = (
            ConversationState.ENTER_CUSTOMER_NAME
        )

        flow.context.pop("menu", None)
        flow.context.pop("customer_name", None)
        flow.context.pop("confirmation_code", None)

        self._save(flow)

        return ConversationResponse(
            text=(
                "Molimo unesite svoje ime i prezime."
                "\n\nZa povratak napišite Natrag."
            )
        )

    def _select_booking_slot(
        self,
        flow,
        value: str
    ) -> ConversationResponse:

        slot = deserialize_slot(value)

        if (
            slot.tenant_id != flow.salon.tenant_id
            or slot.salon_id != flow.salon.id
            or str(slot.service_id)
            != flow.context["service_id"]
        ):

            return self._show_services(flow)

        selected_employee = flow.context["employee_id"]

        if (
            selected_employee is not None
            and selected_employee
            != str(slot.employee_id)
        ):

            return self._show_employees(flow)

        # Ponuda je generirana na serveru i
        # spremljena u kontekstu razgovora.
        flow.context["slot"] = value

        profile = self.customer_service.find_customer(
            **self._customer_scope(flow)
        )

        if (
            profile is None
            or profile.requires_name
        ):

            return self._ask_customer_name(flow)

        return self._show_booking_confirmation(
            flow,
            profile.full_name
        )

    def _show_booking_confirmation(
        self,
        flow,
        customer_name: str
    ) -> ConversationResponse:

        slot = deserialize_slot(
            flow.context["slot"]
        )

        salon = flow.salon

        service = self.service_repo.get_by_id(
            salon.tenant_id,
            salon.id,
            slot.service_id
        )

        if service is None or not service.is_active:

            return self._with_notice(
                self._show_services(flow),
                "Odabrana usluga više nije dostupna."
            )

        # Jedinstven kod za tekstualnu potvrdu.
        # Stari kod ne moze potvrditi novu rezervaciju.
        confirmation_code = token_hex(4).upper()

        flow.context["customer_name"] = (
            customer_name
        )

        flow.context["confirmation_code"] = (
            confirmation_code
        )

        date_text = slot.local_start.strftime(
            "%d.%m.%Y."
        )

        time_text = self._format_slot_time(
            slot
        )

        price_text = self._format_price(
            slot.price,
            slot.currency
        )

        text = (
            "*Potvrdite svoju rezervaciju*\n\n"
            f"🏠 Salon: {salon.name}\n"
            f"✂️ Usluga: {service.name}\n"
            f"👤 Djelatnik: {slot.employee_name}\n"
            f"📅 Datum: {date_text}\n"
            f"🕒 Vrijeme: {time_text}\n"
            f"⏱️ Trajanje: {slot.duration_minutes} min\n"
            f"💰 Cijena: {price_text}\n"
            f"Klijent: {customer_name}\n\n"
            "Za potvrdu pritisnite gumb ili napišite:\n"
            f"POTVRDI {confirmation_code}"
        )

        entries = [
            MenuEntry(
                action="confirm_booking",
                title="Potvrdi rezervaciju"
            ),
            MenuEntry(
                action="back",
                title="Natrag"
            )
        ]

        return self._render_menu(
            flow,
            ConversationState.CONFIRM_BOOKING,
            text,
            entries
        )

    def _confirm_booking(
        self,
        flow
    ) -> ConversationResponse:

        slot = deserialize_slot(
            flow.context["slot"]
        )

        try:

            result = self.customer_service.book_for_sender(
                **self._customer_scope(flow),
                expected_slot=slot,
                full_name=flow.context.get(
                    "customer_name"
                )
            )

        except (
            SlotUnavailableError,
            BookingOfferChangedError
        ):

            return self._with_notice(
                self._show_slots(flow),
                "Odabrani termin ili cijena se promijenila. "
                "Molimo odaberite novu ponudu."
            )

        except CustomerNameRequiredError:

            return self._ask_customer_name(flow)

        except CustomerIdentityConflictError:

            return self._with_notice(
                self._show_main_menu(flow),
                "Nije moguće automatski povezati vaš profil. "
                "Molimo kontaktirajte salon."
            )

        except InvalidBookingError:

            return self._with_notice(
                self._show_services(flow),
                "Rezervaciju nije moguće potvrditi. "
                "Molimo pokušajte ponovno."
            )

        local_start = result.starts_at.astimezone(
            ZoneInfo(slot.timezone_name)
        )

        date_text = local_start.strftime(
            "%d.%m.%Y."
        )

        time_text = self._format_slot_time(
            slot
        )

        # Generiranjem novog izbornika uklanjamo
        # stari kod i identifikatore za potvrdu.
        return self._with_notice(
            self._show_main_menu(flow),
            (
                "✅ *Vaša rezervacija je potvrđena!*\n\n"
                f"Salon: {flow.salon.name}\n"
                f"Djelatnik: {slot.employee_name}\n"
                f"Datum: {date_text}\n"
                f"Vrijeme: {time_text}\n\n"
                "Hvala vam na povjerenju."
            )
        )

    def _handle_booking_selection(
        self,
        flow,
        selected: dict
    ) -> ConversationResponse | None:

        action = selected["action"]
        value = selected["value"]

        if (
            flow.state == ConversationState.SELECT_DATE
            and action == "select_date"
        ):

            flow.context["selected_date"] = value

            return self._show_slots(flow)

        if (
            flow.state
            == ConversationState.SELECT_APPOINTMENT
            and action == "select_slot"
        ):

            return self._select_booking_slot(
                flow,
                value
            )

        if (
            flow.state
            == ConversationState.CONFIRM_BOOKING
            and action == "confirm_booking"
        ):

            return self._confirm_booking(flow)

        return None

    def _handle_booking_text(
        self,
        flow,
        message
    ) -> ConversationResponse | None:

        if (
            message.is_interactive_reply
            or flow.state not in self.BOOKING_STATES
        ):

            return None

        text = (message.text or "").strip()

        normalized = normalize_text(text)

        if normalized == "natrag":

            return self._go_back(flow)

        if normalized == "odustani":

            return self._show_main_menu(flow)

        if (
            flow.state
            == ConversationState.ENTER_CUSTOMER_NAME
        ):

            name = " ".join(text.split())

            if (
                not name
                or len(name) > 150
                or not name.isprintable()
                or not any(
                    character.isalpha()
                    for character in name
                )
                or any(
                    character.isdigit()
                    for character in name
                )
            ):

                return self._with_notice(
                    self._ask_customer_name(flow),
                    "Molimo unesite ispravno ime i prezime."
                )

            return self._show_booking_confirmation(
                flow,
                name
            )

        if (
            flow.state
            == ConversationState.CONFIRM_BOOKING
        ):

            code = flow.context.get(
                "confirmation_code"
            )

            if (
                code is not None
                and text.upper().split()
                == ["POTVRDI", code]
            ):

                return self._confirm_booking(flow)

            # Broj 1 ili genericka rijec "potvrdi"
            # nisu dovoljni za zavrsnu potvrdu.
            return self._repeat_current(flow)

        return None