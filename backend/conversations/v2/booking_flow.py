from datetime import date
from messages.date_formatter import format_date
from conversations.v2.slot_overview_flow import (
    show_slot_overview, handle_slot_text, handle_booking_time_change,
)
from uuid import UUID
from zoneinfo import ZoneInfo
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

    BOOKING_HORIZON_DAYS = 30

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

        symbols = {
            "BAM": "KM",
            "EUR": "€",
            "RSD": "RSD"
        }

        return f"{amount} {symbols.get(currency, currency)}"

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

    def _start_date_selection(self, flow) -> ConversationResponse:
        return show_slot_overview(self, flow, page=0)

    def _show_dates(self, flow, page=0) -> ConversationResponse:
        # Compatibility for sessions saved before the overview update.
        return show_slot_overview(self, flow, page=page)

    def _show_slots(self, flow, page=None) -> ConversationResponse:
        return show_slot_overview(self, flow, page=page)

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
                "👋 Kako se zovete?\n\nMolimo unesite svoje ime i prezime."
                "\n\n↩️ Za povratak napišite Natrag."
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

            draft_name = flow.context.pop("draft_customer_name", None)
            if draft_name:
                return self._show_booking_confirmation(flow, draft_name)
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


        flow.context["customer_name"] = (
            customer_name
        )

        # Remove a legacy booking code, if present.
        flow.context.pop("confirmation_code", None)

        date_text = format_date(slot.local_start.date(), include_year=True)

        time_text = self._format_slot_time(
            slot
        )

        price_text = self._format_price(
            slot.price,
            slot.currency
        )

        text = (
            "📋 *Potvrdite svoju rezervaciju*\n\n"
            f"📍 Salon: {salon.name}\n"
            f"✂️ Usluga: {service.name}\n"
            f"👤 Djelatnik: {slot.employee_name}\n"
            f"📅 Datum: {date_text}\n"
            f"🕒 Vrijeme: {time_text}\n"
            f"⏱️ Trajanje: {slot.duration_minutes} min\n"
            f"💰 Cijena: {price_text}\n"
            f"🙋 Klijent: {customer_name}\n\n"
            "Za potvrdu pritisnite gumb ili napišite *Potvrdi*."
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

        date_text = format_date(local_start.date(), include_year=True)

        time_text = self._format_slot_time(
            slot
        )

        # Generiranjem novog izbornika uklanjamo
        # prethodnu ponudu i identifikatore za potvrdu.
        return self._with_notice(
            self._show_main_menu(flow),
            (
                "✅ *Vaša rezervacija je potvrđena!*\n\n"
                f"📍 Salon: {flow.salon.name}\n"
                f"👤 Djelatnik: {slot.employee_name}\n"
                f"📅 Datum: {date_text}\n"
                f"🕒 Vrijeme: {time_text}\n\n"
                "Hvala na povjerenju. Vidimo se! 😊"
            )
        )

    def _handle_booking_selection(self, flow, selected) -> ConversationResponse | None:
        if (flow.state == ConversationState.CONFIRM_BOOKING
                and selected["action"] == "confirm_booking"):
            return self._confirm_booking(flow)
        return None

    def _handle_booking_text(
        self,
        flow,
        message
    ) -> ConversationResponse | None:

        if flow.state in {ConversationState.SELECT_DATE, ConversationState.SELECT_APPOINTMENT}:
            return handle_slot_text(self, flow, message)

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

        if flow.state == ConversationState.CONFIRM_BOOKING:
            # Do not accept plain text against a legacy code-based prompt.
            if flow.context.get("confirmation_code") is not None:
                return self._show_booking_confirmation(flow, flow.context["customer_name"])
            if text.casefold() == "potvrdi":
                return self._confirm_booking(flow)
            changed = handle_booking_time_change(self, flow, message)
            if changed is not None:
                return changed
            return self._repeat_current(flow)

        return None