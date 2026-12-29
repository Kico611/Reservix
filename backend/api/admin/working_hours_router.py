from datetime import date
from uuid import UUID
from fastapi import APIRouter,Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from api.auth.router import NO_STORE,fail,require_origin
from core.webhook_security import strict_json_loads
from services.auth.cookie_policy import session_cookie
from services.auth.authorization_service import AuthenticationRequired,AccessDenied
from services.postgres.admin.working_hours_admin import ScheduleConflict


async def invoke(method,request,*args):
    try:
        result=await run_in_threadpool(method,session_cookie(request.headers.getlist('cookie')),*args)
    except AuthenticationRequired:
        fail(401,'Authentication required')
    except AccessDenied:
        fail(403,'Access denied')
    except ScheduleConflict as exc:
        return JSONResponse({'detail':str(exc),'conflicts':exc.conflicts},status_code=409,headers=NO_STORE)
    except ValueError:
        fail(400,'Invalid schedule')
    return JSONResponse(result,headers=NO_STORE)


def create_working_hours_router(service,*,origins):
    router=APIRouter(prefix='/api/admin',tags=['admin working hours'])
    @router.get('/working-hours')
    async def overview(request:Request,tenant_id:UUID,salon_id:UUID,employee_id:UUID|None=None,day:date|None=None):
        return await invoke(service.overview,request,tenant_id,salon_id,employee_id,day)

    async def payload(request):
        require_origin(request,origins)
        if request.headers.get('content-type','').split(';',1)[0].strip().lower()!='application/json':
            fail(415,'JSON required')
        body=bytearray()
        async for chunk in request.stream():
            if len(body)+len(chunk)>16384:
                fail(413,'Request too large')
            body.extend(chunk)
        try:
            data=strict_json_loads(body)
        except (ValueError,UnicodeError,RecursionError):
            fail(400,'Invalid request')
        return data

    @router.post('/working-hours/publication')
    async def publication(request:Request,tenant_id:UUID,salon_id:UUID):
        return await invoke(service.publication,request,tenant_id,salon_id,await payload(request))

    @router.post('/working-hours/{employee_id}')
    async def save(request:Request,tenant_id:UUID,salon_id:UUID,employee_id:UUID):
        return await invoke(service.save,request,tenant_id,salon_id,employee_id,await payload(request))
    return router
