"""Cookie authentication: explicit Origin fence for all state-changing routes."""
import os
from urllib.parse import urlsplit
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool
from core.webhook_security import strict_json_loads
from services.auth.cookie_policy import session_cookie
from services.auth.session_policy import COOKIE_NAME, session_lifetime
from services.auth.session_service import LoginBusy, LoginLimited, LoginRejected

MAX_LOGIN_BODY = 8192
NO_STORE = {"Cache-Control": "no-store"}


def auth_settings():
    raw = os.getenv("RESERVIX_AUTH_COOKIE_SECURE", "1").strip().lower()
    if raw not in {"0", "1"}:
        raise ValueError("RESERVIX_AUTH_COOKIE_SECURE must be 0 or 1")
    secure = raw == "1"
    origins = tuple(x.strip() for x in os.getenv("RESERVIX_AUTH_ORIGINS",
        "http://localhost:3000,http://127.0.0.1:3000").split(",") if x.strip())
    if not origins:
        raise ValueError("Configure explicit auth origins")
    for origin in origins:
        parsed = urlsplit(origin)
        if (parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.path
                or parsed.query or parsed.fragment or parsed.username or parsed.password or "*" in origin):
            raise ValueError("Invalid auth origin")
        if (not secure or parsed.scheme == "http") and parsed.hostname not in {"localhost", "127.0.0.1", "::1"}:
            raise ValueError("Insecure authentication is restricted to loopback origins")
    return secure, origins


def fail(status, detail, **headers):
    raise HTTPException(status, detail, headers={**NO_STORE, **headers})


def require_origin(request, origins):
    values = request.headers.getlist("origin")
    if len(values) != 1 or values[0] not in origins:
        fail(403, "Origin not allowed")


async def credentials(request):
    if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/json":
        fail(415, "JSON required")
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > MAX_LOGIN_BODY:
            fail(413, "Request too large")
        body.extend(chunk)
    try:
        data = strict_json_loads(body)
    except (ValueError, UnicodeError, RecursionError):
        fail(400, "Invalid login request")
    if (not isinstance(data, dict) or not {"email", "password"} <= set(data)
            or set(data) - {"email", "password", "remember_me"}
            or type(data.get("remember_me", False)) is not bool
            or not isinstance(data["email"], str) or not isinstance(data["password"], str)
            or len(data["email"]) > 512 or len(data["password"]) > 1024):
        fail(400, "Invalid login request")
    return data


def create_auth_router(service, *, secure, origins):
    router = APIRouter(prefix="/api/auth", tags=["auth"])

    @router.post("/login")
    async def login(request: Request):
        require_origin(request, origins)
        data = await credentials(request)
        try:
            token, user = await run_in_threadpool(service.login, data["email"], data["password"],
                                                  remember_me=data.get("remember_me", False))
        except LoginRejected:
            fail(401, "Invalid email or password")
        except LoginLimited as exc:
            fail(429, "Too many login attempts", **{"Retry-After": str(exc.retry_after)})
        except LoginBusy:
            fail(503, "Login temporarily busy", **{"Retry-After": "1"})
        response = JSONResponse(user, headers=NO_STORE)
        response.set_cookie(COOKIE_NAME, token, max_age=int(session_lifetime(data.get("remember_me", False),
                                                         user["is_super_admin"]).total_seconds()),
                            httponly=True, secure=secure, samesite="strict", path="/")
        return response

    @router.get("/me")
    async def me(request: Request):
        user = await run_in_threadpool(service.current_user, session_cookie(request.headers.getlist("cookie")))
        if user is None:
            fail(401, "Authentication required")
        return JSONResponse(user, headers=NO_STORE)

    @router.post("/logout", status_code=204)
    async def logout(request: Request):
        require_origin(request, origins)
        await run_in_threadpool(service.logout, session_cookie(request.headers.getlist("cookie")))
        response = Response(status_code=204, headers=NO_STORE)
        response.delete_cookie(COOKIE_NAME, path="/", secure=secure, httponly=True, samesite="strict")
        return response

    return router
