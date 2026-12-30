"""Store exactly the visible offers for the next selection."""
from datetime import timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from conversations.v2.intents import normalize_text
from conversations.v2.menus import MenuEntry, resolve_selection
from messages.date_formatter import format_date
from conversations.v2.responses import ConversationResponse
from conversations.v2.slot_serializer import serialize_slot, deserialize_slot
from conversations.v2.states import ConversationState
from conversations.v2.slot_overview import build_overview, slot_time
from conversations.v2.slot_text_selection import (
    search_slots, matching_date_slots, time_only, is_slot_request, is_change_only,
)

OVERVIEW_VERSION = 4
CLARIFICATION_PAGE_SIZE = 7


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
        # The selection became invalid; do not silently switch employees or recurse.
        return engine._with_notice(engine._show_services(flow), 'Odabrani djelatnik više nije dostupan za ovu uslugu. Molimo odaberite uslugu ponovno.')
    slots = engine.availability_service.get_available_slots(
        tenant_id=salon.tenant_id, salon_id=salon.id, service_id=service_id,
        employee_id=UUID(employee_id), packed=True,
        start_date=today, end_date=today + timedelta(days=engine.BOOKING_HORIZON_DAYS - 1),
        now=now,
    )
    visible, text = build_overview(slots, salon_name=salon.name, service_name=service.name,
                                   employee_name=employee.employee_name,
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


def repeat_slot_overview(engine, flow, notice='Molimo napišite dan i vrijeme iz aktualnog popisa, npr. ponedjeljak u 9 ili sutra u 15:30.'):
    overview = flow.context.get('slot_overview', {})
    if overview.get('version') != OVERVIEW_VERSION:
        return engine._with_notice(show_slot_overview(engine, flow),
                                   'Prikaz termina je ažuriran. Odaberite novu ponudu.')
    engine._save(flow)
    return ConversationResponse(text=notice + '\n\n' + overview['text'])


def _clear_clarification(flow):
    for key in ('slot_clarification', 'slot_clarification_page', 'menu'):
        flow.context.pop(key, None)


def _show_clarification(engine, flow, offers, page=0, notice=None):
    # Keep all matches in the session, but only the current page has active IDs.
    page_count = (len(offers) + CLARIFICATION_PAGE_SIZE - 1) // CLARIFICATION_PAGE_SIZE
    page = max(0, min(page, page_count - 1))
    flow.context['slot_clarification'] = [value for value, _ in offers]
    flow.context['slot_clarification_page'] = page
    start = page * CLARIFICATION_PAGE_SIZE
    visible = offers[start:start + CLARIFICATION_PAGE_SIZE]
    entries = []
    lines = []
    for value, slot in visible:
        full = f"{slot.local_start.strftime('%d.%m.%Y.')} {slot_time(slot)}"
        title = full if len(full) <= 24 else f"{slot.local_start.strftime('%d.%m.')} {slot_time(slot)}"
        entries.append(MenuEntry(action='choose_slot_offer', title=title, value=value,
                                 description=format_date(slot.local_start.date())))
        lines.append(f'• {full}')
    if page > 0:
        entries.append(MenuEntry(action='slot_offer_page', title='Prethodna stranica', value=str(page-1)))
    if page + 1 < page_count:
        entries.append(MenuEntry(action='slot_offer_page', title='Sljedeća stranica', value=str(page+1)))
    entries.append(MenuEntry(action='slot_offer_back', title='Natrag'))
    text = 'Ovo vrijeme odgovara više termina. Koji želite rezervirati?\n\n' + '\n'.join(lines)
    if page_count > 1:
        text += f'\n\nStranica {page+1} od {page_count}. Za više napišite Dalje, za prethodnu Prethodna.'
    text += '\n\nOdaberite termin iz izbornika ili napišite datum i vrijeme.'
    if notice:
        text = notice + '\n\n' + text
    return engine._render_menu(flow, ConversationState.SELECT_APPOINTMENT, text, entries)


def _select_offer(engine, flow, value):
    _clear_clarification(flow)
    return engine._select_booking_slot(flow, value)


def handle_slot_text(engine, flow, message):
    text = (message.text or '').strip()
    normalized = normalize_text(text)
    interactive = message.is_interactive_reply
    pending = flow.context.get('slot_clarification', [])
    if not interactive:
        if normalized in {'0', 'natrag'}:
            if pending:
                _clear_clarification(flow)
                return repeat_slot_overview(engine, flow, 'Odaberite drugi termin.')
            return engine._go_back(flow)
        if normalized == 'odustani':
            return engine._show_main_menu(flow)
    overview = flow.context.get('slot_overview', {})
    if overview.get('version') != OVERVIEW_VERSION:
        return repeat_slot_overview(engine, flow)
    if not interactive and normalized in {'osvjezi', 'osvezi', 'osvjezi termine', 'osvezi termine'}:
        return show_slot_overview(engine, flow)
    now = engine.clock()
    offers = [(value, deserialize_slot(value)) for value in overview['choices'].values()]
    offers = [(value, slot) for value, slot in offers if slot.starts_at > now]
    pending_offers = [(value, slot) for value, slot in offers if value in pending]
    page = flow.context.get('slot_clarification_page', 0)
    if interactive:
        menu = flow.context.get('menu')
        selected = resolve_selection(menu, message) if menu and pending else None
        if selected is not None:
            action, value = selected['action'], selected['value']
            if action == 'choose_slot_offer' and any(v == value for v, _ in pending_offers):
                return _select_offer(engine, flow, value)
            if action == 'slot_offer_back':
                _clear_clarification(flow)
                return repeat_slot_overview(engine, flow, 'Odaberite drugi termin.')
            if action == 'slot_offer_page' and pending_offers:
                return _show_clarification(engine, flow, pending_offers, int(value))
        if pending_offers and menu:
            # Repeat existing IDs: an old click must not silently select anything.
            return engine._repeat_current(flow)
        _clear_clarification(flow)
        return repeat_slot_overview(engine, flow)
    if normalized in {'dalje', 'sljedeca', 'sljedeca stranica', 'prethodna', 'prethodna stranica'}:
        if pending_offers:
            delta = -1 if normalized.startswith('prethodna') else 1
            return _show_clarification(engine, flow, pending_offers, page + delta)
        return repeat_slot_overview(engine, flow, 'Prikaz uključuje prve dostupne dane. Za novu ponudu pošaljite osvježi.')
    today = now.astimezone(ZoneInfo(flow.salon.timezone)).date()
    date_matches = matching_date_slots(text, [slot for _, slot in pending_offers], today) if pending else None
    if date_matches is not None:
        matches = date_matches
        if not matches:
            if pending_offers:
                return _show_clarification(engine, flow, pending_offers, page,
                                           'Taj datum nije među ponuđenim terminima.')
            _clear_clarification(flow)
            return repeat_slot_overview(engine, flow, 'Ponuđeni termini više nisu dostupni. Pošaljite osvježi.')
    else:
        scope = pending_offers if pending and time_only(text) else offers
        matches = search_slots(text, [slot for _, slot in scope], today)
        if matches == [] and scope is pending_offers and pending_offers:
            return _show_clarification(engine, flow, pending_offers, page,
                                       'To vrijeme nije među ponuđenim terminima.')
    if matches is None:
        # Invalid text (including bare numbers) must not resolve menu entries.
        notice = ('Napišite dan i vrijeme, npr. petak u 9, sutra popodne, '
                  '10ipo, pola 10, poslije 16 ili oko 15:30. Za nejasan sat navedite 24-satni format (04:00 ili 16:00).')
        if pending_offers:
            return _show_clarification(engine, flow, pending_offers, page, notice)
        _clear_clarification(flow)
        return repeat_slot_overview(engine, flow, notice)
    selected_offers = [(value, slot) for value, slot in offers
                       if any(slot is match for match in matches)]
    if len(selected_offers) == 1:
        return _select_offer(engine, flow, selected_offers[0][0])
    if selected_offers:
        return _show_clarification(engine, flow, selected_offers)
    _clear_clarification(flow)
    return repeat_slot_overview(engine, flow, 'Nema ponuđenih termina koji odgovaraju tom zahtjevu. Odaberite drugi termin ili pošaljite osvježi.')



def handle_booking_time_change(engine, flow, message):
    """A fresh time request invalidates the previous, unconfirmed offer."""
    if message.is_interactive_reply:
        return None
    today = engine.clock().astimezone(ZoneInfo(flow.salon.timezone)).date()
    text = (message.text or '').strip()
    if not is_slot_request(text, today):
        return None
    # Refresh using the current employee/service. This resets the old menu,
    # selected slot and confirmation state, even when nothing matches.
    draft_name = flow.context.get('customer_name')
    response = show_slot_overview(engine, flow)
    if flow.state != ConversationState.SELECT_APPOINTMENT:
        return response
    if draft_name:
        flow.context['draft_customer_name'] = draft_name
        engine._save(flow)
    if is_change_only(text) or normalize_text(text) in {
        'osvjezi', 'osvezi', 'osvjezi termine', 'osvezi termine'
    }:
        return response
    return handle_slot_text(engine, flow, message)
