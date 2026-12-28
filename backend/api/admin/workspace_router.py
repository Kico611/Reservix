from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from api.auth.router import NO_STORE, fail
from services.auth.authorization_service import AuthenticationRequired, AccessDenied
from services.auth.cookie_policy import session_cookie


def create_workspace_router(service):
    router = APIRouter(prefix='/api/admin', tags=['admin workspace'])

    @router.get('/workspaces')
    async def workspaces(request: Request):
        try:
            result = await run_in_threadpool(service.list_workspaces,
                session_cookie(request.headers.getlist('cookie')))
        except AuthenticationRequired:
            fail(401, 'Authentication required')
        except AccessDenied:
            fail(403, 'Access denied')
        return JSONResponse(result, headers=NO_STORE)

    return router
