import hmac
import os
import re

from typing import Mapping
from uuid import UUID


class WebhookAuthenticator:

    def __init__(
        self,
        environ: Mapping[str, str] | None = None
    ):

        self.environ = (
            os.environ
            if environ is None
            else environ
        )

    @staticmethod
    def variable_name(channel_id: UUID) -> str:

        return (
            "RESERVIX_WEBHOOK_SECRET_"
            + channel_id.hex.upper()
        )

    def authenticate(
        self,
        channel_id: UUID,
        supplied_secret: str | None
    ) -> bool:

        expected_secret = self.environ.get(
            self.variable_name(channel_id)
        )

        if not expected_secret or not supplied_secret:
            return False

        if not re.fullmatch(
            r"[A-Za-z0-9_-]{32,256}",
            expected_secret
        ):
            return False

        if not re.fullmatch(
            r"[A-Za-z0-9_-]{32,256}",
            supplied_secret
        ):
            return False

        return hmac.compare_digest(
            expected_secret,
            supplied_secret
        )