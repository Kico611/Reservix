from fastapi import APIRouter, Request, Response


def normalize_number(broj):
    return "".join(c for c in broj if c.isdigit())


def create_webhook_router(
    conversation_engine,
    my_whatsapp_number
):
    router = APIRouter(tags=["WhatsApp"])

    @router.post("/webhook/")
    async def webhook(request: Request):

        data = await request.json()
        messages = data.get("messages", [])

        if messages:

            prva_poruka = messages[0]

            sender = prva_poruka.get("from", "").strip()

            incoming_msg = prva_poruka.get(
                "text", {}
            ).get("body", "")

        else:

            sender = (
                data.get("From") or data.get("from") or ""
            ).strip()

            incoming_msg = (
                data.get("Body") or data.get("body") or ""
            )

        if not sender:
            return Response(
                content="",
                media_type="application/xml"
            )

        if normalize_number(sender) == normalize_number(
            my_whatsapp_number
        ):
            return Response(
                content="",
                media_type="application/xml"
            )

        await conversation_engine.process_message(
            sender, incoming_msg
        )

        return Response(
            content="",
            media_type="application/xml"
        )

    return router