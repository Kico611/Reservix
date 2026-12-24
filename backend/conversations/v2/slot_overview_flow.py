"""Store exactly the visible numbered offers for the next selection."""
from datetime import timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from conversations.v2.intents import normalize_text
from conversations.v2.responses import ConversationResponse
from conversations.v2.slot_serializer import serialize_slot
from conversations.v2.states import ConversationState
from conversations.v2.slot_overview import build_overview

OVERVIEW_VERSION = 2


def show_slot_overview(engine, flow, page=None):
    # page is retained temporarily for callers from the previous flow.
    first_number = flow.context.get('next_slot_number', 1)
    now = engine.clock()
    salon = flow.salon
    today = now.astimezone(ZoneInfo(salon.timezone)).date()
    service_id = UUID(flow.context['service_id'])
    employee_id = flow.context.get('employee_id')
    service = engine.service_repo.get_by_id(salon.tenant_id, salon.id, service_id)
    if service is None or not service.is_active:
        return engine._with_notice(engine._show_services(flow), 'Odabrana usluga više nije dostupna.')
    employee = next((item for item in engine._employee_options(flow)
                     if str(item.employee_id) == employee_id), None)
    if employee is None:
        return engine._with_notice(engine._show_employees(flow), 'Odaberite djelatnika.')
    slots = engine.availability_service.get_available_slots(
        tenant_id=salon.tenant_id, salon_id=salon.id, service_id=service_id,
        employee_id=UUID(employee_id), packed=True,
        start_date=today, end_date=today + timedelta(days=engine.BOOKING_HORIZON_DAYS - 1),
        now=now,
    )
    visible, text = build_overview(slots, salon_name=salon.name, service_name=service.name,
                                   employee_name=employee.employee_name, first_number=first_number,
                                   horizon_days=engine.BOOKING_HORIZON_DAYS)
    flow.state = ConversationState.SELECT_APPOINTMENT
    flow.context = {
        'service_id': str(service_id), 'employee_id': employee_id,
        'date_start': today.isoformat(), 'next_slot_number': first_number + len(visible),
        'slot_overview': {
            'version': OVERVIEW_VERSION, 'text': text,
            'choices': {str(number): serialize_slot(slot)
                        for number, slot in enumerate(visible, first_number)},
        },
    }
    engine._save(flow)
    return ConversationResponse(text=text)


def repeat_slot_overview(engine, flow, notice='Molimo odaberite broj iz aktualnog popisa.'):
    overview = flow.context.get('slot_overview', {})
    if overview.get('version') != OVERVIEW_VERSION:
        return engine._with_notice(show_slot_overview(engine, flow),
                                   'Prikaz termina je ažuriran. Odaberite novu ponudu.')
    engine._save(flow)
    return ConversationResponse(text=notice + '\n\n' + overview['text'])


def handle_slot_text(engine, flow, message):
    if message.is_interactive_reply:
        return repeat_slot_overview(engine, flow)
    text = (message.text or '').strip()
    normalized = normalize_text(text)
    if normalized in {'0', 'natrag'}:
        return engine._show_employees(flow)
    if normalized == 'odustani':
        return engine._show_main_menu(flow)
    overview = flow.context.get('slot_overview', {})
    if overview.get('version') != OVERVIEW_VERSION:
        return repeat_slot_overview(engine, flow)
    if normalized in {'osvjezi', 'osvezi', 'osvjezi termine', 'osvezi termine'}:
        return show_slot_overview(engine, flow)
    if normalized in {'dalje', 'sljedeca', 'sljedeca stranica', 'prethodna', 'prethodna stranica'}:
        return repeat_slot_overview(engine, flow, 'Prikaz uključuje prve dostupne dane. Za novu ponudu pošaljite osvježi.')
    if text.isascii() and text.isdecimal() and len(text) <= 12:
        value = overview['choices'].get(text)
        if value is not None:
            return engine._select_booking_slot(flow, value)
    return repeat_slot_overview(engine, flow)
