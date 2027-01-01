from uuid import UUID
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from api.auth.router import NO_STORE, fail, require_origin
from api.auth.account_router import read_payload
from services.auth.cookie_policy import session_cookie
from services.auth.authorization_service import AuthenticationRequired, AccessDenied
from services.postgres.admin.platform_salons import PlatformConflict, PlatformNotFound


def create_platform_accounts_router(service, *, origins):
    router = APIRouter(prefix='/api/superadmin/accounts', tags=['superadmin accounts'])

    async def invoke(method, request, *args):
        try:
            result = await run_in_threadpool(method, session_cookie(request.headers.getlist('cookie')), *args)
        except AuthenticationRequired:
            fail(401, 'Authentication required')
        except AccessDenied:
            fail(403, 'Access denied')
        except PlatformNotFound:
            fail(404, 'Account not found')
        except PlatformConflict:
            fail(409, 'Account changed; reload')
        except ValueError:
            fail(400, 'Invalid account data')
        return JSONResponse(result, headers=NO_STORE)

    @router.get('')
    async def list_accounts(request: Request):
        return await invoke(service.list_all, request)

    @router.post('/{user_id}/status')
    async def status(user_id: UUID, request: Request):
        require_origin(request, origins)
        data = await read_payload(request, ('status', 'version'))
        return await invoke(service.set_status, request, user_id, data)

    return router
