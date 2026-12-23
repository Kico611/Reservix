import os
import re

from typing import Mapping

from integrations.whatsapp.v2.exceptions import (
    CredentialError
)


class EnvironmentCredentialResolver:

    def __init__(
        self,
        environ: Mapping[str, str] | None = None
    ):

        self.environ = (
            os.environ
            if environ is None
            else environ
        )

    def resolve(
        self,
        credential_ref: str
    ) -> str:

        if not re.fullmatch(
            r"env:RESERVIX_WHATSAPP_[A-Z0-9_]+",
            credential_ref
        ):

            raise CredentialError(
                "Invalid channel credential reference"
            )

        variable_name = credential_ref.removeprefix(
            "env:"
        )

        token = self.environ.get(variable_name)

        if not token or not token.strip():

            raise CredentialError(
                "Channel credentials are not configured"
            )

        token = token.strip()

        if any(character.isspace() for character in token):

            raise CredentialError(
                "Invalid channel credentials"
            )

        return token