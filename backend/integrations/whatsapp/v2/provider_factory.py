import httpx

from integrations.whatsapp.v2.contracts import (
    ChannelConfig,
    WhatsAppProvider,
)

from integrations.whatsapp.v2.credentials import (
    EnvironmentCredentialResolver
)

from integrations.whatsapp.v2.whapi_provider import (
    WhapiProvider
)

from integrations.whatsapp.v2.exceptions import (
    ChannelUnavailableError,
    UnsupportedProviderError,
)


class WhatsAppProviderFactory:

    def __init__(
        self,
        *,
        client: httpx.AsyncClient,
        credential_resolver: EnvironmentCredentialResolver
    ):

        self.client = client

        self.credential_resolver = (
            credential_resolver
        )

    def create(
        self,
        channel: ChannelConfig
    ) -> WhatsAppProvider:

        if channel.status != "active":

            raise ChannelUnavailableError(
                "WhatsApp channel is not active"
            )

        provider = channel.provider.strip().lower()

        if provider != "whapi":

            raise UnsupportedProviderError(
                "WhatsApp provider is not implemented"
            )

        token = self.credential_resolver.resolve(
            channel.credential_ref
        )

        return WhapiProvider(
            channel=channel,
            token=token,
            client=self.client
        )