from uuid import UUID
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from api.auth.router import NO_STORE, fail, require_origin
from api.auth.account_router import read_payload
from services.auth.cookie_policy import session_cookie
from services.auth.authorization_service import AuthenticationRequired, AccessDenied
from services.postgres.admin.employee_service import EmployeeConflict

async def invoke(method,request,*args):
    try:
        value=await run_in_threadpool(method,session_cookie(request.headers.getlist('cookie')),*args)
    except AuthenticationRequired:
        fail(401,'Authentication required')
    except AccessDenied:
        fail(403,'Access denied')
    except EmployeeConflict:
        fail(409,'Employee changed, linked or has confirmed appointments')
    except ValueError:
        fail(400,'Invalid employee data')
    return JSONResponse(value,headers=NO_STORE)


def create_employee_router(service, *, origins):
    router=APIRouter(prefix='/api/admin',tags=['admin employees'])
    @router.get('/employees')
    async def list_employees(request:Request,tenant_id:UUID,salon_id:UUID):
        return await invoke(service.list,request,tenant_id,salon_id)

    @router.post('/employees')
    async def create_employee(request:Request,tenant_id:UUID,salon_id:UUID):
        require_origin(request,origins)
        data=await read_payload(request,('name',),('phone_number','email'))
        return await invoke(service.create,request,tenant_id,salon_id,data['name'],data.get('phone_number'),data.get('email'))

    @router.post('/employees/{employee_id}/update')
    async def update_employee(request:Request,tenant_id:UUID,salon_id:UUID,employee_id:UUID):
        require_origin(request,origins)
        data=await read_payload(request,('name','active','version'),('phone_number',))
        return await invoke(service.update,request,tenant_id,salon_id,employee_id,data)

    @router.post('/employees/{employee_id}/archive')
    async def archive_employee(request:Request,tenant_id:UUID,salon_id:UUID,employee_id:UUID):
        require_origin(request,origins)
        data=await read_payload(request,('version',))
        return await invoke(service.archive,request,tenant_id,salon_id,employee_id,data['version'])

    return router
