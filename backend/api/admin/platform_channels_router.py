from uuid import UUID
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from api.auth.router import NO_STORE, fail, require_origin
from api.auth.account_router import read_payload, parse_id
from services.auth.cookie_policy import session_cookie
from services.auth.authorization_service import AuthenticationRequired, AccessDenied
from services.postgres.admin.platform_salons import LifecycleConflict, PlatformNotFound


def create_platform_channels_router(service, *, origins):
    router = APIRouter(prefix='/api/superadmin/channels', tags=['superadmin channels'])

    async def invoke(method, request, *args, status_code=200, **kwargs):
        try:
            result = await run_in_threadpool(method, session_cookie(request.headers.getlist('cookie')), *args, **kwargs)
        except AuthenticationRequired:
            fail(401, 'Authentication required')
        except AccessDenied:
            fail(403, 'Access denied')
        except PlatformNotFound:
            fail(404, 'Channel or salon not found')
        except LifecycleConflict as exc:
            fail(409, exc.code)
        except ValueError:
            fail(400, 'Invalid channel data')
        return JSONResponse(result, status_code=status_code, headers=NO_STORE)

    @router.get('')
    async def list_channels(request: Request):
        runtime = getattr(request.app.state, "dynamic_channel_runtime", None)
        if runtime is None:
            return await invoke(service.list_all, request)
        return await invoke(service.list_all, request, runtime=runtime.snapshot())

    @router.post('', status_code=201)
    async def create_draft(request: Request):
        require_origin(request, origins)
        body = await read_payload(request, ('name', 'phone_number', 'provider_channel_id', 'channel_type'))
        return await invoke(service.create_draft, request, status_code=201, **body)

    @router.post('/{channel_id}/check-configuration')
    async def check_configuration(channel_id: UUID, request: Request):
        require_origin(request, origins)
        await read_payload(request, ())
        return await invoke(service.check_configuration, request, channel_id)

    @router.post('/{channel_id}/status')
    async def set_status(channel_id: UUID, request: Request):
        require_origin(request, origins)
        body = await read_payload(request, ('status', 'version', 'webhook_confirmed'))
        runtime = getattr(request.app.state, 'dynamic_channel_runtime', None)
        task = getattr(request.app.state, 'worker_task', None)
        allowed = bool(runtime is not None and runtime.scan_ok and task is not None
                       and not task.done() and channel_id in runtime.ids)
        return await invoke(service.set_status, request, channel_id, runtime_allowed=allowed, **body)

    @router.post('/{channel_id}/edit-draft')
    async def edit_draft(channel_id: UUID, request: Request):
        require_origin(request, origins)
        body = await read_payload(request, ('version', 'name', 'phone_number', 'provider_channel_id', 'channel_type'))
        return await invoke(service.change_draft, request, channel_id, **body)

    @router.post('/{channel_id}/delete-draft')
    async def delete_draft(channel_id: UUID, request: Request):
        require_origin(request, origins)
        body = await read_payload(request, ('version',))
        runtime = getattr(request.app.state, 'dynamic_channel_runtime', None)
        # Avoid leaving a missing UUID in the live supervisor allowlist.
        # Service performs authorization even if the channel is allowlisted.
        if runtime is not None and channel_id in runtime.ids:
            return await invoke(service.change_draft, request, channel_id, delete=True, runtime_allowed=True, **body)
        return await invoke(service.change_draft, request, channel_id, delete=True, **body)

    @router.post('/{channel_id}/link')
    async def link(channel_id: UUID, request: Request):
        require_origin(request, origins)
        body = await read_payload(request, ('salon_id',))
        return await invoke(service.link, request, channel_id, parse_id(body['salon_id']))

    return router
