from uuid import UUID
from fastapi import APIRouter, Request, Query
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from api.auth.router import NO_STORE, fail, require_origin
from api.auth.account_router import read_payload
from services.auth.cookie_policy import session_cookie
from services.auth.authorization_service import AuthenticationRequired, AccessDenied
from services.postgres.admin.customer_admin import CustomerNotFound, CustomerConflict


async def invoke(method, request, *args):
    try:
        value = await run_in_threadpool(method, session_cookie(request.headers.getlist('cookie')), *args)
    except AuthenticationRequired:
        fail(401, 'Authentication required')
    except AccessDenied:
        fail(403, 'Access denied')
    except CustomerNotFound:
        fail(404, 'Customer not found')
    except CustomerConflict:
        fail(409, 'Customer changed')
    except ValueError:
        fail(400, 'Invalid customer data')
    return JSONResponse(value, headers=NO_STORE)


def create_customer_router(service, *, origins):
    router = APIRouter(prefix='/api/admin', tags=['admin customers'])

    @router.get('/customers')
    async def list_customers(request: Request, tenant_id: UUID, salon_id: UUID,
            q: str = Query('', max_length=150), page: int = Query(1, ge=1, le=10000)):
        return await invoke(service.list, request, tenant_id, salon_id, q, page)

    @router.get('/customers/{customer_id}')
    async def customer_detail(request: Request, tenant_id: UUID, salon_id: UUID, customer_id: UUID,
            page: int = Query(1, ge=1, le=10000)):
        return await invoke(service.detail, request, tenant_id, salon_id, customer_id, page)

    @router.post('/customers/{customer_id}/rename')
    async def rename_customer(request: Request, tenant_id: UUID, salon_id: UUID, customer_id: UUID):
        require_origin(request, origins)
        data = await read_payload(request, ('name', 'version'))
        return await invoke(service.rename, request, tenant_id, salon_id, customer_id, data)

    return router
