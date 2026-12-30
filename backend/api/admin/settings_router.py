from uuid import UUID
from fastapi import APIRouter,Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from api.auth.router import NO_STORE,fail,require_origin
from api.auth.account_router import read_payload
from services.auth.cookie_policy import session_cookie
from services.auth.authorization_service import AuthenticationRequired,AccessDenied
from services.postgres.admin.settings_service import SettingsConflict, CurrencyConflict

async def invoke(method,request,*args):
    try:result=await run_in_threadpool(method,session_cookie(request.headers.getlist('cookie')),*args)
    except AuthenticationRequired:fail(401,'Authentication required')
    except AccessDenied:fail(403,'Access denied')
    except CurrencyConflict:fail(409,'Currency change blocked by saved prices or appointments')
    except SettingsConflict:fail(409,'Settings changed; reload')
    except ValueError:fail(400,'Invalid settings')
    return JSONResponse(result,headers=NO_STORE)

def create_settings_router(service,*,origins):
    router=APIRouter(prefix='/api/admin',tags=['admin settings'])
    @router.get('/settings')
    async def get(request:Request,tenant_id:UUID,salon_id:UUID):
        return await invoke(service.get,request,tenant_id,salon_id)
    @router.post('/settings')
    async def update(request:Request,tenant_id:UUID,salon_id:UUID):
        require_origin(request,origins)
        data=await read_payload(request,('name','city','reminder_enabled','lead_minutes','version'),('address','currency'))
        return await invoke(service.update,request,tenant_id,salon_id,data)
    return router
