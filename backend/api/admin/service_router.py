from uuid import UUID
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from api.auth.router import NO_STORE, fail, require_origin
from core.webhook_security import strict_json_loads
from services.auth.cookie_policy import session_cookie
from services.auth.authorization_service import AuthenticationRequired, AccessDenied
from services.postgres.admin.service_admin import ServiceConflict

async def invoke(method, request, *args):
    try:
        result=await run_in_threadpool(method, session_cookie(request.headers.getlist('cookie')), *args)
    except AuthenticationRequired:
        fail(401,'Authentication required')
    except AccessDenied:
        fail(403,'Access denied')
    except ServiceConflict:
        fail(409,'Service changed, assigned, has confirmed appointments or currency changed')
    except ValueError:
        fail(400,'Invalid service data')
    return JSONResponse(result,headers=NO_STORE)

async def payload(request):
    if request.headers.get('content-type','').split(';',1)[0].strip().lower()!='application/json':
        fail(415,'JSON required')
    body=bytearray()
    async for chunk in request.stream():
        if len(body)+len(chunk)>131072:
            fail(413,'Request too large')
        body.extend(chunk)
    try:
        return strict_json_loads(body)
    except (ValueError, UnicodeError, RecursionError):
        fail(400,'Invalid request')


def create_service_router(service, *, origins):
    router=APIRouter(prefix='/api/admin',tags=['admin services'])
    @router.get('/services')
    async def list_services(request:Request,tenant_id:UUID,salon_id:UUID):
        return await invoke(service.list,request,tenant_id,salon_id)
    @router.post('/services')
    async def create_service(request:Request,tenant_id:UUID,salon_id:UUID):
        require_origin(request,origins)
        data=await payload(request)
        if not isinstance(data,dict) or 'currency' not in data: fail(400,'Currency required')
        return await invoke(service.save,request,tenant_id,salon_id,None,data)
    @router.post('/services/{service_id}/update')
    async def update_service(request:Request,tenant_id:UUID,salon_id:UUID,service_id:UUID):
        require_origin(request,origins)
        data=await payload(request)
        if not isinstance(data,dict) or 'currency' not in data: fail(400,'Currency required')
        return await invoke(service.save,request,tenant_id,salon_id,service_id,data)
    @router.post('/services/{service_id}/archive')
    async def archive_service(request:Request,tenant_id:UUID,salon_id:UUID,service_id:UUID):
        require_origin(request,origins)
        return await invoke(service.archive,request,tenant_id,salon_id,service_id,await payload(request))
    return router
