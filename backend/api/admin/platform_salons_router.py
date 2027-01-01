from uuid import UUID
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from api.auth.router import NO_STORE, fail, require_origin
from api.auth.account_router import read_payload, parse_id
from services.auth.cookie_policy import session_cookie
from services.auth.authorization_service import AuthenticationRequired, AccessDenied
from services.postgres.admin.platform_salons import PlatformConflict, PlatformNotFound, LifecycleConflict


async def invoke(method, request, *args, status=200):
    try:
        result = await run_in_threadpool(method, session_cookie(request.headers.getlist('cookie')), *args)
    except AuthenticationRequired:
        fail(401, 'Authentication required')
    except AccessDenied:
        fail(403, 'Access denied')
    except PlatformNotFound:
        fail(404, 'Not found')
    except LifecycleConflict as exc:
        fail(409, exc.code)
    except PlatformConflict:
        fail(409, 'Conflict; reload data')
    except ValueError:
        fail(400, 'Invalid salon data')
    return JSONResponse(result, status_code=status, headers=NO_STORE)


def create_platform_salons_router(service, *, origins):
    router = APIRouter(prefix='/api/superadmin', tags=['superadmin salons'])

    @router.get('/salons')
    async def list_salons(request: Request):
        return await invoke(service.list_all, request)

    @router.post('/salons', status_code=201)
    async def create_salon(request: Request):
        require_origin(request, origins)
        data = await read_payload(request, ('name', 'city', 'country'), ('address', 'tenant_name', 'tenant_id'))
        return await invoke(service.create, request, data, parse_id(data.get('tenant_id')), status=201)

    @router.post('/salons/{salon_id}')
    async def edit_salon(salon_id: UUID, request: Request):
        require_origin(request, origins)
        data = await read_payload(request, ('name', 'city', 'version'), ('address',))
        return await invoke(service.update, request, salon_id, data)

    @router.post('/salons/{salon_id}/status')
    async def set_salon_status(salon_id: UUID, request: Request):
        require_origin(request, origins)
        data = await read_payload(request, ('status', 'version'))
        return await invoke(service.set_salon_status, request, salon_id, data)

    @router.post('/tenants/{tenant_id}/status')
    async def set_tenant_status(tenant_id: UUID, request: Request):
        require_origin(request, origins)
        data = await read_payload(request, ('status', 'version'))
        return await invoke(service.set_tenant_status, request, tenant_id, data)

    return router
