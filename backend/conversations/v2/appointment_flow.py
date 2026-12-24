from secrets import token_hex
from messages.date_formatter import format_date
from uuid import UUID
from zoneinfo import ZoneInfo

from conversations.v2.states import ConversationState
from conversations.v2.intents import Intent, normalize_text
from conversations.v2.responses import ConversationResponse
from conversations.v2.menus import MenuEntry
from services.postgres import (
    AppointmentNotFoundError,
    CancellationNotAllowedError,
)


class AppointmentFlowMixin:
    VIEW_PAGE_SIZE = 5

    APPOINTMENT_STATES = {
        ConversationState.VIEW_APPOINTMENTS,
        ConversationState.SELECT_CANCELLATION,
        ConversationState.CONFIRM_CANCELLATION,
    }

    def _get_upcoming_appointments(self, flow):
        return self.customer_service.get_upcoming_appointments(
            **self._customer_scope(flow)
        )

    def _get_cancellable_appointments(self, flow):
        now = self.clock()
        return [
            appointment
            for appointment in self._get_upcoming_appointments(flow)
            if appointment.starts_at > now
        ]

    def _appointment_local_start(self, flow, appointment):
        return appointment.starts_at.astimezone(
            ZoneInfo(flow.salon.timezone)
        )

    def _appointment_time(self, flow, appointment) -> str:
        local_start = self._appointment_local_start(flow, appointment)
        result = local_start.strftime("%H:%M")
        other_fold = local_start.replace(fold=1 - local_start.fold)

        if local_start.utcoffset() != other_fold.utcoffset():
            result += f" UTC{local_start.strftime('%z')}"

        return result

    def _appointment_names(self, flow, appointment) -> tuple[str, str]:
        salon = flow.salon

        service = self.service_repo.get_by_id(
            salon.tenant_id, salon.id, appointment.service_id
        )
        employee = self.employee_repo.get_by_id(
            salon.tenant_id, salon.id, appointment.employee_id
        )

        service_name = service.name if service is not None else "Usluga"
        employee_name = employee.name if employee is not None else "Djelatnik"

        return service_name, employee_name

    def _appointment_details(self, flow, appointment) -> str:
        service_name, employee_name = self._appointment_names(flow, appointment)
        local_start = self._appointment_local_start(flow, appointment)
        date_text = format_date(local_start.date(), include_year=True)
        time_text = self._appointment_time(flow, appointment)
        duration = int(
            (appointment.ends_at - appointment.starts_at).total_seconds() / 60
        )
        price_text = self._format_price(appointment.price, appointment.currency)

        return (
            f"📅 Datum: {date_text}\n"
            f"🕒 Vrijeme: {time_text}\n"
            f"✂️ Usluga: {service_name}\n"
            f"👤 Djelatnik: {employee_name}\n"
            f"⏱️ Trajanje: {duration} min\n"
            f"💰 Cijena: {price_text}"
        )

    def _start_appointment_flow(self, flow, intent: Intent) -> ConversationResponse:
        flow.context = {}

        if intent == Intent.CANCEL:
            return self._show_cancellations(flow)

        return self._show_appointments(flow)

    def _show_appointments(self, flow, page: int = 0) -> ConversationResponse:
        appointments = self._get_upcoming_appointments(flow)

        if not appointments:
            return self._with_notice(
                self._show_main_menu(flow),
                "Trenutno nemate aktivnih rezervacija u ovom salonu.",
            )

        page_count = (len(appointments) + self.VIEW_PAGE_SIZE - 1) // self.VIEW_PAGE_SIZE
        page = max(0, min(page, page_count - 1))
        start = page * self.VIEW_PAGE_SIZE
        visible_appointments = appointments[start:start + self.VIEW_PAGE_SIZE]

        lines = ["📋 *Vaše aktivne rezervacije*", f"📍 Salon: {flow.salon.name}", ""]

        for index, appointment in enumerate(visible_appointments, start=start + 1):
            lines.append(f"*Termin {index}*")
            lines.append(self._appointment_details(flow, appointment))
            lines.append("")

        if page_count > 1:
            lines.append(f"Stranica {page + 1} od {page_count}")

        entries = []

        if page > 0:
            entries.append(MenuEntry(
                action="page", title="Prethodna stranica", value=str(page - 1)
            ))

        if page < page_count - 1:
            entries.append(MenuEntry(
                action="page", title="Sljedeća stranica", value=str(page + 1)
            ))

        entries.extend([
            MenuEntry(action="open_cancellations", title="Otkaži termin"),
            MenuEntry(action="back", title="Natrag"),
        ])
        flow.context = {}

        return self._render_menu(
            flow, ConversationState.VIEW_APPOINTMENTS,
            "\n".join(lines).strip(), entries,
        )

    def _show_cancellations(
        self, flow, page: int = 0, auto_select: bool = True
    ) -> ConversationResponse:
        appointments = self._get_cancellable_appointments(flow)
        flow.context = {}

        if not appointments:
            return self._with_notice(
                self._show_main_menu(flow),
                "Trenutno nemate rezervacija koje možete otkazati.",
            )

        if len(appointments) == 1 and auto_select:
            return self._show_cancellation_confirmation(flow, appointments[0])

        entries = []
        for appointment in appointments:
            local_start = self._appointment_local_start(flow, appointment)
            service_name, employee_name = self._appointment_names(flow, appointment)
            date_text = local_start.strftime("%d.%m.")
            time_text = self._appointment_time(flow, appointment)

            entries.append(MenuEntry(
                action="select_cancellation",
                title=f"{date_text} – {time_text}",
                value=str(appointment.id),
                description=f"{service_name} | {employee_name}",
            ))

        return self._render_page(
            flow, ConversationState.SELECT_CANCELLATION,
            "Odaberite termin koji želite otkazati.", entries, page=page,
        )

    def _select_cancellation(self, flow, appointment_id: UUID) -> ConversationResponse:
        appointment = next(
            (appointment for appointment in self._get_cancellable_appointments(flow)
             if appointment.id == appointment_id),
            None,
        )

        if appointment is None:
            return self._with_notice(
                self._show_cancellations(flow),
                "Odabrani termin više nije dostupan za otkazivanje.",
            )

        return self._show_cancellation_confirmation(flow, appointment)

    def _show_cancellation_confirmation(self, flow, appointment) -> ConversationResponse:
        confirmation_code = token_hex(4).upper()
        flow.context = {
            "appointment_id": str(appointment.id),
            "cancellation_code": confirmation_code,
        }

        text = (
            "📋 *Potvrdite otkazivanje termina*\n\n"
            f"🏠 Salon: {flow.salon.name}\n"
            + self._appointment_details(flow, appointment)
            + "\n\nŽelite li otkazati ovaj termin?"
            "\n\nZa potvrdu pritisnite gumb ili napišite:\n"
            f"POTVRDI OTKAZIVANJE {confirmation_code}"
        )
        entries = [
            MenuEntry(action="confirm_cancellation", title="Potvrdi otkazivanje"),
            MenuEntry(action="back", title="Natrag"),
        ]

        return self._render_menu(
            flow, ConversationState.CONFIRM_CANCELLATION, text, entries
        )

    def _confirm_cancellation(self, flow) -> ConversationResponse:
        appointment_id = UUID(flow.context["appointment_id"])

        try:
            result = self.customer_service.cancel_for_sender(
                **self._customer_scope(flow), appointment_id=appointment_id
            )
        except AppointmentNotFoundError:
            return self._with_notice(
                self._show_main_menu(flow),
                "Rezervacija više nije dostupna.",
            )
        except CancellationNotAllowedError:
            return self._with_notice(
                self._show_main_menu(flow),
                "Ovaj termin više nije moguće otkazati.",
            )

        local_start = self._appointment_local_start(flow, result)
        date_text = format_date(local_start.date(), include_year=True)
        time_text = self._appointment_time(flow, result)

        # Novi izbornik uklanja stari kod i identifikatore gumba.
        return self._with_notice(
            self._show_main_menu(flow),
            (
                "✅ *Vaš termin je uspješno otkazan!*\n\n"
                f"📅 Datum: {date_text}\n"
                f"🕒 Vrijeme: {time_text}\n\n"
                "Hvala vam. Veselimo se vašem sljedećem dolasku! 😊"
            ),
        )

    def _handle_appointment_selection(self, flow, selected: dict) -> ConversationResponse | None:
        action = selected["action"]
        value = selected["value"]

        if (flow.state == ConversationState.VIEW_APPOINTMENTS
                and action == "open_cancellations"):
            return self._show_cancellations(flow)

        if (flow.state == ConversationState.SELECT_CANCELLATION
                and action == "select_cancellation"):
            return self._select_cancellation(flow, UUID(value))

        if (flow.state == ConversationState.CONFIRM_CANCELLATION
                and action == "confirm_cancellation"):
            return self._confirm_cancellation(flow)

        return None

    def _handle_appointment_text(self, flow, message) -> ConversationResponse | None:
        if message.is_interactive_reply or flow.state not in self.APPOINTMENT_STATES:
            return None

        text = (message.text or "").strip()
        normalized = normalize_text(text)

        if normalized == "natrag":
            return self._go_back(flow)

        if normalized == "odustani":
            return self._show_main_menu(flow)

        if flow.state == ConversationState.CONFIRM_CANCELLATION:
            code = flow.context.get("cancellation_code")

            if code is not None and text.upper().split() == ["POTVRDI", "OTKAZIVANJE", code]:
                return self._confirm_cancellation(flow)

            # Broj 1 ili obicna rijec "potvrdi" ne mogu otkazati termin.
            return self._repeat_current(flow)

        return None
