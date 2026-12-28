from uuid import UUID
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from api.auth.router import NO_STORE, fail
from services.auth.authorization_service import AuthenticationRequired, AccessDenied
from services.auth.cookie_policy import session_cookie


def create_dashboard_router(service):
    router = APIRouter(prefix='/api/admin', tags=['admin dashboard'])

    @router.get('/dashboard')
    async def dashboard(request: Request, tenant_id: UUID, salon_id: UUID, employee_id: UUID | None = None):
        try:
            result = await run_in_threadpool(service.overview, session_cookie(request.headers.getlist('cookie')),
                                             tenant_id, salon_id, employee_id)
        except AuthenticationRequired:
            fail(401, 'Authentication required')
        except AccessDenied:
            fail(403, 'Access denied')
        return JSONResponse(result, headers=NO_STORE)

    return router
