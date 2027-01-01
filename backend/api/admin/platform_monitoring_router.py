from fastapi import APIRouter, Request, Query
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from api.auth.router import NO_STORE, fail
from services.auth.cookie_policy import session_cookie
from services.auth.authorization_service import AuthenticationRequired, AccessDenied


def create_platform_monitoring_router(service):
    router = APIRouter(prefix='/api/superadmin', tags=['superadmin monitoring'])

    async def invoke(request, method, **kwargs):
        state = request.app.state
        task = getattr(state, 'monitoring_task', None)
        running = bool(getattr(state, 'monitoring_enabled', False) and task is not None and not task.done())
        scope = tuple(str(cid) for cid in getattr(state, 'monitoring_channel_ids', ())) if running else ()
        try:
            result = await run_in_threadpool(method, session_cookie(request.headers.getlist('cookie')),
                monitor_running=running, scope=scope, **kwargs)
        except AuthenticationRequired:
            fail(401, 'Authentication required')
        except AccessDenied:
            fail(403, 'Access denied')
        except ValueError:
            fail(400, 'Invalid monitoring filter')
        return JSONResponse(result, headers=NO_STORE)

    @router.get('/monitoring')
    async def overview(request: Request):
        state = request.app.state
        supervisor = getattr(state, 'dynamic_channel_runtime', None)
        task = getattr(state, 'worker_task', None)
        runtime = supervisor.snapshot() if supervisor is not None and task is not None and not task.done() else None
        return await invoke(request, service.overview, runtime=runtime)

    @router.get('/incidents')
    async def incidents(request: Request, state: str='open', severity: str='all',
                        offset: int=Query(0, ge=0, le=100000), limit: int=Query(50, ge=1, le=100)):
        return await invoke(request, service.incidents, state=state, severity=severity, offset=offset, limit=limit)

    return router
