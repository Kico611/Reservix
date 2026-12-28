"""Account provisioning endpoints. Strict JSON, Origin fence and no secret caching."""
from uuid import UUID
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool
from core.webhook_security import strict_json_loads
from services.auth.cookie_policy import session_cookie
from services.auth.session_policy import COOKIE_NAME
from services.auth.session_service import LoginBusy, LoginLimited
from services.auth.authorization_service import AuthenticationRequired, AccessDenied
from services.auth.account_service import AccountConflict, InvalidSetup, WrongPassword
from api.auth.router import NO_STORE, MAX_LOGIN_BODY, fail, require_origin


async def read_payload(request, required, optional=()):
    if request.headers.get('content-type', '').split(';', 1)[0].strip().lower() != 'application/json':
        fail(415, 'JSON required')
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > MAX_LOGIN_BODY:
            fail(413, 'Request too large')
        body.extend(chunk)
    try:
        data = strict_json_loads(body)
    except (ValueError, UnicodeError, RecursionError):
        fail(400, 'Invalid request')
    if (not isinstance(data, dict) or not set(required) <= set(data)
            or set(data) - set(required) - set(optional)
            or any(value is not None and (not isinstance(value, str) or len(value) > 1024)
                   for value in data.values())
            or any(data[key] is None for key in required)):
        fail(400, 'Invalid request')
    return data


def parse_id(value):
    if value is None:
        return None
    try:
        if not isinstance(value, str) or len(value) != 36:
            raise ValueError()
        return UUID(value)
    except (ValueError, AttributeError):
        fail(400, 'Invalid identifier')


async def call(method, *args, **kwargs):
    try:
        return await run_in_threadpool(method, *args, **kwargs)
    except AuthenticationRequired:
        fail(401, 'Authentication required')
    except AccessDenied:
        fail(403, 'Access denied')
    except AccountConflict:
        fail(409, 'Account cannot be created')
    except InvalidSetup:
        fail(400, 'Invalid or expired setup code')
    except WrongPassword:
        fail(400, 'Incorrect current password')
    except LoginLimited as exc:
        fail(429, 'Too many attempts', **{'Retry-After': str(exc.retry_after)})
    except LoginBusy:
        fail(503, 'Authentication temporarily busy', **{'Retry-After': '1'})
    except ValueError:
        fail(400, 'Invalid account data or password policy')


def create_account_router(service, *, secure, origins):
    router = APIRouter(prefix='/api/auth', tags=['auth accounts'])

    def clear_session():
        response = Response(status_code=204, headers=NO_STORE)
        response.delete_cookie(COOKIE_NAME, path='/', secure=secure, httponly=True, samesite='strict')
        return response

    @router.post('/accounts', status_code=201)
    async def create(request: Request):
        require_origin(request, origins)
        data = await read_payload(request, ('email', 'role', 'tenant_id'), ('full_name', 'salon_id', 'employee_id'))
        for key in ('tenant_id', 'salon_id', 'employee_id'):
            data[key] = parse_id(data.get(key))
        data.setdefault('full_name', None)
        result = await call(service.create_account, session_cookie(request.headers.getlist("cookie")), **data)
        return JSONResponse(result, status_code=201, headers=NO_STORE)

    @router.post('/accounts/{user_id}/reset-password')
    async def reset(user_id: str, request: Request):
        require_origin(request, origins)
        data = await read_payload(request, (), ('tenant_id',))
        result = await call(service.reset_password, session_cookie(request.headers.getlist("cookie")),
                            user_id=parse_id(user_id), tenant_id=parse_id(data.get('tenant_id')))
        return JSONResponse(result, headers=NO_STORE)

    @router.post('/complete-setup', status_code=204)
    async def complete(request: Request):
        require_origin(request, origins)
        data = await read_payload(request, ('setup_token', 'new_password'))
        await call(service.complete_setup, data['setup_token'], data['new_password'])
        return Response(status_code=204, headers=NO_STORE)

    @router.post('/change-password', status_code=204)
    async def change(request: Request):
        require_origin(request, origins)
        data = await read_payload(request, ('current_password', 'new_password'))
        await call(service.change_password, session_cookie(request.headers.getlist("cookie")), **data)
        return clear_session()

    @router.post('/logout-all', status_code=204)
    async def logout_all(request: Request):
        require_origin(request, origins)
        await call(service.revoke_all, session_cookie(request.headers.getlist("cookie")))
        return clear_session()

    return router
