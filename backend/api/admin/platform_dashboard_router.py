from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from api.auth.router import NO_STORE, fail
from services.auth.cookie_policy import session_cookie
from services.auth.authorization_service import AuthenticationRequired, AccessDenied


def create_platform_dashboard_router(service):
    router = APIRouter(prefix='/api/superadmin/dashboard', tags=['superadmin dashboard'])

    @router.get('')
    async def overview(request: Request):
        state = request.app.state
        supervisor = getattr(state, 'dynamic_channel_runtime', None)
        worker = getattr(state, 'worker_task', None)
        runtime = supervisor.snapshot() if supervisor is not None and worker is not None and not worker.done() else None
        monitor = getattr(state, 'monitoring_task', None)
        try:
            result = await run_in_threadpool(service.overview, session_cookie(request.headers.getlist('cookie')),
                runtime=runtime, monitor_running=bool(monitor is not None and not monitor.done() and getattr(state,'monitoring_enabled',False)))
        except AuthenticationRequired:
            fail(401, 'Authentication required')
        except AccessDenied:
            fail(403, 'Access denied')
        return JSONResponse(result, headers=NO_STORE)

    return router
