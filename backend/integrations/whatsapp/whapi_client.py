import logging
import json
import httpx

from core.config import (
    get_whapi_token,
    WHAPI_BASE_URL,
    WHAPI_TIMEOUT
)

logger = logging.getLogger(__name__)


async def posalji_tekst_poruku(broj, poruka):

    logger.debug("Pokrenuto slanje WhatsApp poruke.")

    try:
        whapi_token = get_whapi_token()

        broj_ispravan = "".join(
            c for c in broj if c.isdigit() or c == "-"
        )

        if not broj_ispravan:
            logger.warning("Neispravan broj primatelja.")
            return False

        broj_ispravan += "@s.whatsapp.net"

        payload_dict = {
            "to": broj_ispravan,
            "body": poruka
        }

        payload = json.dumps(
            payload_dict,
            ensure_ascii=False
        )

        headers = {
            "content-type": "application/json; charset=utf-8",
            "authorization": f"Bearer {whapi_token}"
        }

        async with httpx.AsyncClient(
            timeout=WHAPI_TIMEOUT
        ) as client:

            response = await client.post(
                f"{WHAPI_BASE_URL}/messages/text",
                content=payload.encode("utf-8"),
                headers=headers
            )

            if response.status_code < 300:

                logger.info(
                    "WhatsApp API prihvatio poruku. Status: %s",
                    response.status_code
                )

                return True

            logger.warning(
                "Slanje WhatsApp poruke neuspješno. Status: %s",
                response.status_code
            )

            return False

    except Exception as e:

        logger.error(
            "Pogreška pri slanju WhatsApp poruke: %s",
            type(e).__name__
        )

        return False