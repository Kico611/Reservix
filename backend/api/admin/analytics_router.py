from datetime import date
from uuid import UUID
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from api.auth.router import NO_STORE, fail
from services.auth.cookie_policy import session_cookie
from services.auth.authorization_service import AuthenticationRequired, AccessDenied

def create_analytics_router(service):
    router=APIRouter(prefix='/api/admin',tags=['admin analytics'])
    @router.get('/analytics')
    async def overview(request:Request,tenant_id:UUID,salon_id:UUID,period:str='month',first:date|None=None,last:date|None=None):
        try:
            data=await run_in_threadpool(service.overview,session_cookie(request.headers.getlist('cookie')),tenant_id,salon_id,period,first,last)
        except AuthenticationRequired:fail(401,'Authentication required')
        except AccessDenied:fail(403,'Access denied')
        except ValueError:fail(400,'Invalid reporting period')
        return JSONResponse(data,headers=NO_STORE)
    return router
