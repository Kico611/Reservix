from core.webhook_security import strict_json_loads
from core.webhook_runtime_policy import webhook_runtime_allows
from core.runtime_environment import is_production
from core.runtime_reliability import webhook_worker_ready

from uuid import UUID

from fastapi import (
    APIRouter,
    HTTPException,
    Request,
)

from starlette.concurrency import run_in_threadpool

from integrations.whatsapp.v2 import (
    WhapiWebhookParser,
)

from integrations.whatsapp.v2.webhook_auth import (
    WebhookAuthenticator,
)

from integrations.whatsapp.v2.exceptions import (
    ChannelUnavailableError,
    WebhookParseError,
    WebhookChannelMismatchError,
)

from services.postgres.messaging.webhook_processor import (
    WebhookProcessor,
)


from integrations.whatsapp.v2.whapi_status_parser import parse_status_receipts
from core.rate_limit_policy import InboundRateLimited


MAX_BODY_BYTES = 1024 * 1024
MAX_BATCH_MESSAGES = 100

WEBHOOK_SECRET_HEADER = (
    "X-Reservix-Webhook-Secret"
)


async def read_payload(request: Request) -> dict:

    content_type = (
        request.headers
        .get("content-type", "")
        .split(";")[0]
        .strip()
        .lower()
    )

    if content_type != "application/json":

        raise HTTPException(
            status_code=415,
            detail="JSON payload required"
        )

    body = bytearray()

    # Ogranicavamo stvarnu velicinu zahtjeva,
    # ne samo deklarirani Content-Length.
    async for chunk in request.stream():

        if len(body) + len(chunk) > MAX_BODY_BYTES:

            raise HTTPException(
                status_code=413,
                detail="Webhook payload too large"
            )

        body.extend(chunk)

    try:

        payload = strict_json_loads(body)

    except (
        ValueError,
        UnicodeError,
        RecursionError
    ):

        raise HTTPException(
            status_code=400,
            detail="Invalid JSON payload"
        ) from None

    if not isinstance(payload, dict):

        raise HTTPException(
            status_code=400,
            detail="Invalid webhook payload"
        )

    messages = payload.get("messages")

    if (
        isinstance(messages, list)
        and len(messages) > MAX_BATCH_MESSAGES
    ):

        raise HTTPException(
            status_code=413,
            detail="Too many webhook messages"
        )

    statuses = payload.get("statuses")
    if isinstance(statuses, list) and len(statuses) > MAX_BATCH_MESSAGES:
        raise HTTPException(status_code=413, detail="Too many webhook statuses")

    return payload


def create_webhook_v2_router(
    *,
    processor: WebhookProcessor,
    authenticator: WebhookAuthenticator
) -> APIRouter:

    router = APIRouter()

    parser = WhapiWebhookParser()

    @router.post(
        "/webhook/v2/{channel_id}",
        include_in_schema=False
    )
    async def receive_webhook(
        channel_id: UUID,
        request: Request
    ):

        supplied_secrets = request.headers.getlist(WEBHOOK_SECRET_HEADER)
        # Do not let proxies and the application choose different credentials.
        supplied_secret = supplied_secrets[0] if len(supplied_secrets) == 1 else None

        # Provjera autentifikacije prije
        # pristupa bazi i obrade JSON-a.
        if not authenticator.authenticate(
            channel_id,
            supplied_secret
        ):

            raise HTTPException(
                status_code=401,
                detail="Unauthorized webhook"
            )

        # Keep production ingress fenced even if the proxy is misconfigured.
        if not webhook_runtime_allows(channel_id):
            raise HTTPException(status_code=503, detail="Webhook runtime unavailable")

        channel = await run_in_threadpool(
            processor.get_channel,
            channel_id
        )

        if channel is None:

            raise HTTPException(
                status_code=404,
                detail="Channel not found"
            )

        if channel.status != "active":

            raise HTTPException(
                status_code=503,
                detail="Channel unavailable"
            )

        if channel.provider.strip().lower() != "whapi":

            raise HTTPException(
                status_code=400,
                detail="Unsupported webhook provider"
            )

        payload = await read_payload(request)

        try:

            parsed = parser.parse(
                payload,
                channel=channel
            )

        except WebhookChannelMismatchError:

            raise HTTPException(
                status_code=403,
                detail="Webhook channel mismatch"
            ) from None

        except WebhookParseError:

            raise HTTPException(
                status_code=400,
                detail="Invalid webhook payload"
            ) from None

        # The existing parser already authenticated the provider channel and
        # validated the event envelope. Body-mode status callbacks use POST.
        event = payload["event"]
        if event["type"] == "statuses" and event["event"] in {"post", "put"}:
            raw_statuses = payload.get("statuses")
            if not isinstance(raw_statuses, list):
                raise HTTPException(status_code=400, detail="Statuses must be an array")
            receipts, ignored = parse_status_receipts(raw_statuses)
            try:
                result = await run_in_threadpool(
                    processor.process_status_batch, channel=channel, receipts=receipts,
                )
            except ChannelUnavailableError:
                raise HTTPException(status_code=503, detail="Channel unavailable") from None
            return {"status": "ok", "processed": result.processed,
                    "duplicates": result.duplicates, "ignored": ignored}

        # Status callbacks above can reconcile earlier sends independently.
        # Do not accept new production conversations without a live worker.
        if is_production() and not webhook_worker_ready(request.app.state, channel_id):
            raise HTTPException(status_code=503, detail="Webhook worker unavailable",
                                headers={"Retry-After": "3"})

        try:
            result = await run_in_threadpool(
                processor.process_batch,
                channel=channel,
                messages=parsed.messages
            )

        except InboundRateLimited as exc:
            raise HTTPException(status_code=429, detail="Channel rate limited",
                                headers={"Retry-After": str(exc.retry_after)}) from None

        except ChannelUnavailableError:

            raise HTTPException(
                status_code=503,
                detail="Channel unavailable"
            ) from None

        return {
            "status": "ok",
            "processed": result.processed,
            "duplicates": result.duplicates,
            "ignored": parsed.ignored_count + result.ignored
        }

    return router