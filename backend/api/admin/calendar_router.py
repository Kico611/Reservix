from datetime import date
from uuid import UUID
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from api.auth.router import NO_STORE, fail, require_origin
from api.auth.account_router import read_payload, parse_id
from services.auth.cookie_policy import session_cookie
from services.auth.authorization_service import AuthenticationRequired, AccessDenied
from services.postgres.booking.exceptions import BookingError, AppointmentNotFoundError, InvalidBookingError


async def invoke(method, request, *args):
    try:
        result = await run_in_threadpool(method, session_cookie(request.headers.getlist('cookie')), *args)
    except AuthenticationRequired:
        fail(401, 'Authentication required')
    except AccessDenied:
        fail(403, 'Access denied')
    except AppointmentNotFoundError:
        fail(404, 'Appointment not found')
    except (ValueError, InvalidBookingError):
        fail(400, 'Invalid calendar request')
    except BookingError:
        fail(409, 'Appointment or offer no longer available')
    return JSONResponse(result, headers=NO_STORE)


def create_calendar_router(service, *, origins):
    router = APIRouter(prefix='/api/admin', tags=['admin calendar'])

    @router.get('/calendar')
    async def calendar(request: Request, tenant_id: UUID, salon_id: UUID, employee_id: UUID | None = None,
                       day: date | None = None, view: str = 'week'):
        return await invoke(service.overview, request, tenant_id, salon_id, employee_id, day, view)

    @router.get('/calendar/catalog')
    async def catalog(request: Request, tenant_id: UUID, salon_id: UUID):
        return await invoke(service.catalog, request, tenant_id, salon_id)

    @router.get('/calendar/slots')
    async def slots(request: Request, tenant_id: UUID, salon_id: UUID, employee_id: UUID, service_id: UUID, day: date):
        return await invoke(service.slots, request, tenant_id, salon_id, employee_id, service_id, day)

    @router.post('/appointments')
    async def book(request: Request, tenant_id: UUID, salon_id: UUID):
        require_origin(request, origins)
        # Null price is represented by an empty string at the request boundary.
        data = await read_payload(request, ('employee_id', 'service_id', 'starts_at', 'ends_at', 'price', 'currency', 'customer_name'), ('phone_number', 'notes'))
        if data['price'] == '':
            data['price'] = None
        return await invoke(service.book, request, tenant_id, salon_id, parse_id(data['employee_id']), parse_id(data['service_id']), data)

    @router.post('/appointments/{appointment_id}/status')
    async def status(request: Request, tenant_id: UUID, salon_id: UUID, appointment_id: UUID):
        require_origin(request, origins)
        data = await read_payload(request, ('status',), ('version',))
        return await invoke(service.status, request, tenant_id, salon_id, appointment_id, data['status'], data.get('version'))

    @router.get('/appointments/{appointment_id}/slots')
    async def move_slots(request: Request, tenant_id: UUID, salon_id: UUID, appointment_id: UUID,
                         employee_id: UUID, service_id: UUID, day: date):
        return await invoke(service.move_slots, request, tenant_id, salon_id, appointment_id, employee_id, service_id, day)

    @router.post('/appointments/{appointment_id}/move')
    async def move(request: Request, tenant_id: UUID, salon_id: UUID, appointment_id: UUID):
        require_origin(request, origins)
        data = await read_payload(request, ('version', 'employee_id', 'service_id', 'starts_at', 'ends_at', 'price', 'currency'))
        return await invoke(service.move, request, tenant_id, salon_id, appointment_id,
                            parse_id(data['employee_id']), parse_id(data['service_id']), data)

    @router.post('/appointments/{appointment_id}/notes')
    async def notes(request: Request, tenant_id: UUID, salon_id: UUID, appointment_id: UUID):
        require_origin(request, origins)
        data = await read_payload(request, ('version', 'notes'))
        return await invoke(service.edit_notes, request, tenant_id, salon_id, appointment_id, data['version'], data['notes'])

    @router.post('/calendar/blocks')
    async def block(request: Request, tenant_id: UUID, salon_id: UUID):
        require_origin(request, origins)
        data = await read_payload(request, ('employee_id', 'start_date', 'start_time', 'end_date', 'end_time', 'block_type'), ('reason',))
        return await invoke(service.add_block, request, tenant_id, salon_id, parse_id(data['employee_id']), data)

    @router.post('/calendar/blocks/{block_id}/remove')
    async def remove_block(request: Request, tenant_id: UUID, salon_id: UUID, block_id: UUID):
        require_origin(request, origins)
        data = await read_payload(request, ('employee_id',))
        return await invoke(service.remove_block, request, tenant_id, salon_id, parse_id(data['employee_id']), block_id)

    return router
