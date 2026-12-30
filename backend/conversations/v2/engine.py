from dataclasses import dataclass
from messages.service_style import service_description
from uuid import UUID
from datetime import datetime
from typing import Callable

from conversations.v2.booking_flow import (
    BookingFlowMixin,
)
from conversations.v2.appointment_flow import (
    AppointmentFlowMixin,
)

from services.postgres import (
    CustomerService,
)

from services.postgres.booking.booking_service import (
    utc_now,
)

from sqlalchemy.orm import Session

from models import Salon

from repositories.postgres import EmployeeRepository
from repositories.postgres import (
    ChannelRepository,
    SessionRepository,
    SalonPreferenceRepository,
    ServiceRepository,
)

from integrations.whatsapp.v2.contracts import (
    ChannelConfig,
    IncomingMessage,
)

from integrations.whatsapp.v2.exceptions import (
    ChannelUnavailableError,
)

from conversations.v2.states import (
    ConversationState,
)

from conversations.v2.intents import (
    Intent,
    detect_intent,
)

from conversations.v2.responses import (
    ConversationResponse,
)

from conversations.v2.menus import (
    MenuEntry,
    create_menu,
    menu_response,
    resolve_selection,
    paginate,
)


@dataclass
class ConversationFlow:

    scope: dict
    channel_type: str
    salons: list[Salon]

    state: ConversationState
    context: dict

    salon_id: UUID | None = None

    @property
    def salon(self) -> Salon | None:

        return next(
            (
                salon
                for salon in self.salons
                if salon.id == self.salon_id
            ),
            None
        )


class ConversationEngine(BookingFlowMixin,AppointmentFlowMixin):

    SESSION_TIMEOUT = 600

    def __init__(
            self,
            session: Session,
            clock: Callable[[], datetime] = utc_now
            ):

            self.clock = clock

            self.channel_repo = ChannelRepository(
                session
            )

            self.session_repo = SessionRepository(
                session
            )

            self.preference_repo = SalonPreferenceRepository(
                session
            )

            self.service_repo = ServiceRepository(
                session
            )

            self.employee_repo = EmployeeRepository(session)

            self.customer_service = CustomerService(
                session,
                clock=clock
            )

            self.availability_service = (
                self.customer_service
                .booking_service
                .availability_service
            )

    def _save(
        self,
        flow: ConversationFlow
    ):

        self.session_repo.save(
            **flow.scope,
            state=flow.state.value,
            context=flow.context,
            salon_id=flow.salon_id,
            timeout_seconds=self.SESSION_TIMEOUT
        )

    def _render_menu(
        self,
        flow: ConversationFlow,
        state: ConversationState,
        text: str,
        entries: list[MenuEntry]
    ) -> ConversationResponse:

        menu = create_menu(text, entries)

        flow.state = state
        flow.context["menu"] = menu

        self._save(flow)

        return menu_response(menu)

    def _render_page(
        self,
        flow: ConversationFlow,
        state: ConversationState,
        text: str,
        entries: list[MenuEntry],
        page: int = 0,
        include_back: bool = True
    ) -> ConversationResponse:

        options, page, page_count = paginate(
            entries,
            page=page,
            include_back=include_back
        )

        if page_count > 1:

            text += (
                f"\n\nStranica {page + 1}"
                f" od {page_count}"
            )

        return self._render_menu(
            flow,
            state,
            text,
            options
        )

    def _preferred_salon(
        self,
        flow: ConversationFlow
    ) -> Salon | None:

        if flow.channel_type != "shared":
            return None

        return self.preference_repo.get_preferred_salon(
            **flow.scope
        )

    def _show_salons(
        self,
        flow: ConversationFlow,
        intent: Intent = Intent.MAIN_MENU,
        page: int = 0
    ) -> ConversationResponse:

        flow.salon_id = None

        flow.context = {
            "pending_intent": intent.value
        }

        entries = [
            MenuEntry(
                action="select_salon",
                title=salon.name,
                value=str(salon.id),
                description=f"📍 {salon.city}"
            )
            for salon in flow.salons
        ]

        return self._render_page(
            flow,
            ConversationState.SELECT_SALON,
            "Dobro došli u Reservix! 👋\n\n"
            "Odaberite željeni salon. ✨\n"
            "Rezervirajte termin u svega nekoliko koraka.",
            entries,
            page=page,
            include_back=(
                self._preferred_salon(flow)
                is not None
            )
        )

    def _show_main_menu(
        self,
        flow: ConversationFlow,
        welcome: bool = False
    ) -> ConversationResponse:

        if flow.salon is None:

            return self._show_salons(flow)

        flow.context = {}

        entries = [
            MenuEntry(
                action="intent",
                value=Intent.BOOK.value,
                title="✨ Rezerviraj termin"
            ),
            MenuEntry(
                action="intent",
                value=Intent.VIEW.value,
                title="📋 Moji termini"
            ),
            MenuEntry(
                action="intent",
                value=Intent.CANCEL.value,
                title="❌ Otkaži termin"
            )
        ]

        if flow.channel_type == "shared":

            entries.append(
                MenuEntry(
                    action="intent",
                    value=Intent.CHANGE_SALON.value,
                    title="🔁 Promijeni salon"
                )
            )

        if welcome:
            text = (
                f"Dobro došli u *{flow.salon.name}*! 👋"
                "\n\nKako vam možemo pomoći? 😊"
            )
        else:
            text = "Možemo li vam još kako pomoći?"

        return self._render_menu(
            flow,
            ConversationState.MAIN_MENU,
            text,
            entries
        )

    def _show_services(
        self,
        flow: ConversationFlow,
        page: int = 0
    ) -> ConversationResponse:

        salon = flow.salon

        flow.context = {}

        services = self.service_repo.list_by_salon(
            salon.tenant_id,
            salon.id,
            bookable_only=True
        )

        entries = [
            MenuEntry(
                action="select_service",
                title=service.name,
                value=str(service.id),
                description=service_description(service.name, service.description)
            )
            for service in services
        ]

        text = (
            "✨ *Odabir usluge*\n\nOdaberite željenu uslugu."
            if entries
            else "Trenutno nema dostupnih usluga."
        )

        return self._render_page(
            flow,
            ConversationState.SELECT_SERVICE,
            text,
            entries,
            page=page
        )

    def _employee_options(
        self,
        flow: ConversationFlow
    ):

        salon = flow.salon

        service_id = UUID(
            flow.context["service_id"]
        )

        return self.service_repo.list_employees_for_service(
            salon.tenant_id,
            salon.id,
            service_id
        )

    def _show_employees(
        self,
        flow: ConversationFlow,
        page: int = 0,
        *,
        returning_from_slots: bool = False
    ) -> ConversationResponse:

        service_id = flow.context["service_id"]

        flow.context = {
            "service_id": service_id
        }

        employees = self._employee_options(
            flow
        )

        # A single eligible employee is an automatic choice, not a menu.
        # On Back, skip the omitted step instead of reopening the slots.
        if returning_from_slots and len(employees) <= 1:
            return self._show_services(flow)
        if len(employees) == 1:
            flow.context["employee_id"] = str(employees[0].employee_id)
            return self._start_date_selection(flow)

        entries = []


        for employee in employees:

            description = (
                f"⏱️ {employee.duration_minutes} min"
            )

            if employee.price is not None:

                description += (
                    f" | 💰 {self._format_price(employee.price, flow.salon.currency)}"
                )
            entries.append(
                MenuEntry(
                    action="select_employee",
                    title=employee.employee_name,
                    value=str(employee.employee_id),
                    description=description
                )
            )

        text = (
            "👤 *Odabir djelatnika*\n\nOdaberite željenog djelatnika."
            if entries
            else (
                "Trenutno nema dostupnih djelatnika "
                "za odabranu uslugu."
            )
        )

        return self._render_page(
            flow,
            ConversationState.SELECT_EMPLOYEE,
            text,
            entries,
            page=page
        )

    def _dispatch_intent(
        self,
        flow: ConversationFlow,
        intent: Intent
    ) -> ConversationResponse:

        if intent == Intent.CHANGE_SALON:

            if flow.channel_type == "shared":

                return self._show_salons(
                    flow,
                    Intent.MAIN_MENU
                )

            return self._show_main_menu(flow)

        if flow.salon is None:

            return self._show_salons(
                flow,
                intent
            )

        if intent == Intent.BOOK:

            return self._show_services(flow)

        if intent in {
            Intent.VIEW,
            Intent.CANCEL
        }:

            return self._start_appointment_flow(
                flow,
                intent
            )

        return self._show_main_menu(
            flow,
            welcome=flow.state in {
                ConversationState.IDLE,
                ConversationState.SELECT_SALON
            }
        )

    def _change_page(
        self,
        flow: ConversationFlow,
        page: int
    ) -> ConversationResponse:

        if flow.state == ConversationState.SELECT_SALON:

            return self._show_salons(
                flow,
                Intent(
                    flow.context.get(
                        "pending_intent",
                        Intent.MAIN_MENU.value
                    )
                ),
                page=page
            )

        if flow.state == ConversationState.SELECT_SERVICE:

            return self._show_services(
                flow,
                page=page
            )

        if flow.state == ConversationState.SELECT_EMPLOYEE:

            return self._show_employees(
                flow,
                page=page
            )
        if flow.state == ConversationState.SELECT_DATE:
            return self._show_dates(
            flow,
            page=page
        )

        if flow.state == ConversationState.SELECT_APPOINTMENT:
            return self._show_slots(
                flow,
                page=page
            )
            
        if flow.state == ConversationState.SELECT_CANCELLATION:
            return self._show_cancellations(flow, page=page, auto_select=False)

        if flow.state == ConversationState.VIEW_APPOINTMENTS:
            return self._show_appointments(flow, page=page)

        return self._show_main_menu(flow)

    def _go_back(
        self,
        flow: ConversationFlow
    ) -> ConversationResponse:

        if flow.state == ConversationState.SELECT_SALON:

            preferred = self._preferred_salon(
                flow
            )

            if preferred is not None:

                flow.salon_id = preferred.id

            return self._show_main_menu(flow)

        if flow.state == ConversationState.SELECT_EMPLOYEE:

            return self._show_services(flow)
        
        if flow.state in {ConversationState.SELECT_DATE, ConversationState.SELECT_APPOINTMENT}:
            return self._show_employees(flow, returning_from_slots=True)

        if flow.state in {
            ConversationState.ENTER_CUSTOMER_NAME,
            ConversationState.CONFIRM_BOOKING
        }:

            return self._show_slots(flow)

        if flow.state == ConversationState.CONFIRM_CANCELLATION:
            return self._show_cancellations(flow, auto_select=False)

        return self._show_main_menu(flow)

    def _handle_selection(
        self,
        flow: ConversationFlow,
        selected: dict
    ) -> ConversationResponse:

        action = selected["action"]
        value = selected["value"]

        if action == "page":

            return self._change_page(
                flow,
                int(value)
            )

        if action == "back":

            return self._go_back(flow)
        
        booking_response = self._handle_booking_selection(
                flow,
                selected
            )
        
        if booking_response is not None:
          return booking_response

        appointment_response = self._handle_appointment_selection(flow, selected)
        if appointment_response is not None:
            return appointment_response

        if (
            action == "intent"
            and flow.state
            == ConversationState.MAIN_MENU
        ):

            return self._dispatch_intent(
                flow,
                Intent(value)
            )

        if (
            action == "select_salon"
            and flow.state
            == ConversationState.SELECT_SALON
        ):

            salon_id = UUID(value)

            if not any(
                salon.id == salon_id
                for salon in flow.salons
            ):

                return self._show_salons(
                    flow,
                    Intent(
                        flow.context.get(
                            "pending_intent",
                            Intent.MAIN_MENU.value
                        )
                    )
                )

            pending_intent = Intent(
                flow.context.get(
                    "pending_intent",
                    Intent.MAIN_MENU.value
                )
            )

            self.preference_repo.set_preference(
                **flow.scope,
                salon_id=salon_id
            )

            flow.salon_id = salon_id
            flow.context = {}

            return self._dispatch_intent(
                flow,
                pending_intent
            )

        if (
            action == "select_service"
            and flow.state
            == ConversationState.SELECT_SERVICE
        ):

            salon = flow.salon

            service = self.service_repo.get_by_id(
                salon.tenant_id,
                salon.id,
                UUID(value)
            )

            if service is None or not service.is_active:

                return self._show_services(
                    flow
                )

            flow.context = {
                "service_id": str(service.id)
            }

            return self._show_employees(flow)

        if (
            action == "select_employee"
            and flow.state
            == ConversationState.SELECT_EMPLOYEE
        ):

            available = self._employee_options(
                flow
            )

            if not available:

                return self._show_employees(
                    flow
                )

            if value is not None:

                if not any(
                    str(employee.employee_id) == value
                    for employee in available
                ):

                    return self._show_employees(
                        flow
                    )

            flow.context["employee_id"] = value

            return self._start_date_selection(
                flow
            )

        return self._show_main_menu(flow)

    def _repeat_current(
        self,
        flow: ConversationFlow
    ) -> ConversationResponse:

        menu = flow.context.get("menu")

        if menu:

            response = menu_response(menu)

            return ConversationResponse(
                text=(
                    "Molimo odaberite važeću opciju."
                    "\n\n"
                    + response.text
                ),
                options=response.options
            )
        if flow.state == ConversationState.ENTER_CUSTOMER_NAME:

          return self._ask_customer_name(flow)

        if flow.state == ConversationState.SELECT_DATE:

            return self._start_date_selection(
                flow
            )

        if flow.state == ConversationState.SELECT_CANCELLATION:

            return self._start_appointment_flow(
                flow,
                Intent.CANCEL
            )

        if flow.state == ConversationState.VIEW_APPOINTMENTS:

            return self._start_appointment_flow(
                flow,
                Intent.VIEW
            )

        return self._show_main_menu(
            flow,
            welcome=flow.state == ConversationState.IDLE
        )

    def process(
        self,
        *,
        channel: ChannelConfig,
        message: IncomingMessage
    ) -> ConversationResponse:

        if message.channel_id != channel.id:

            raise ValueError(
                "Message belongs to another channel"
            )

        channel_record = self.channel_repo.get_by_id(
            channel.id
        )

        if (
            channel_record is None
            or channel_record.status != "active"
        ):

            raise ChannelUnavailableError(
                "WhatsApp channel is unavailable"
            )

        scope = {
            "channel_id": channel.id,
            "sender_type": (
                message.sender.identifier_type
            ),
            "sender": (
                message.sender.identifier_value
            )
        }

        # Repository zakljucava sesiju korisnika
        # tijekom obrade poruke.
        conversation = self.session_repo.get_or_create(
            **scope,
            timeout_seconds=self.SESSION_TIMEOUT
        )

        salons = self.channel_repo.get_active_salons(
            channel.id
        )

        try:

            state = ConversationState(
                conversation.state
            )

        except ValueError:

            state = ConversationState.IDLE

        flow = ConversationFlow(
            scope=scope,
            channel_type=channel_record.channel_type,
            salons=list(salons),
            state=state,
            context=dict(
                conversation.context or {}
            ),
            salon_id=conversation.salon_id
        )

        if not flow.salons:

            flow.state = ConversationState.IDLE
            flow.salon_id = None
            flow.context = {}

            self._save(flow)

            return ConversationResponse(
                text=(
                    "Trenutno nema dostupnih salona. "
                    "Molimo pokušajte kasnije."
                )
            )

        if flow.channel_type == "dedicated":

            if len(flow.salons) != 1:

                raise ChannelUnavailableError(
                    "Invalid dedicated channel configuration"
                )

            flow.salon_id = flow.salons[0].id

        elif flow.channel_type == "shared":

            if flow.state == ConversationState.SELECT_SALON:

                flow.salon_id = None

            elif flow.salon is None:

                preferred = self._preferred_salon(
                    flow
                )

                flow.salon_id = (
                    preferred.id
                    if preferred is not None
                    else None
                )

        else:

            raise ChannelUnavailableError(
                "Invalid channel type"
            )

        # Ako se salon promijenio, prethodni odabiri
        # usluge i djelatnika vise nisu valjani.
        if (
            flow.salon_id != conversation.salon_id
            or (
                flow.salon_id is None
                and flow.state
                != ConversationState.SELECT_SALON
            )
            or (
                flow.channel_type == "dedicated"
                and flow.state
                == ConversationState.SELECT_SALON
            )
        ):

            flow.state = ConversationState.IDLE
            flow.context = {}

        if flow.state == ConversationState.IDLE:

            flow.context = {}

        # Globalne tekstualne naredbe.
        # Klikovi na gumbe ne tumace se kao naredbe.
        if not message.is_interactive_reply:

            intent = detect_intent(
                message.text
            )

            if intent != Intent.UNKNOWN:

                return self._dispatch_intent(
                    flow,
                    intent
                )
        booking_response = self._handle_booking_text(
                flow,
                message
            )

        if booking_response is not None:

            return booking_response

        appointment_response = self._handle_appointment_text(flow, message)
        if appointment_response is not None:
            return appointment_response

        menu = flow.context.get("menu")

        if menu:

            selected = resolve_selection(
                menu,
                message
            )

            if selected is not None:

                return self._handle_selection(
                    flow,
                    selected
                )

        return self._repeat_current(flow)