from integrations.whatsapp.v2.contracts import (
    ChannelConfig,
    WhatsAppRecipient,
    MessageOption,
    SendResult,
)

from integrations.whatsapp.v2.provider_factory import (
    WhatsAppProviderFactory
)

from integrations.whatsapp.v2.exceptions import (
    InvalidMessageError
)


class WhatsAppGateway:

    def __init__(
        self,
        provider_factory: WhatsAppProviderFactory
    ):

        self.provider_factory = (
            provider_factory
        )

    async def send_text(
        self,
        *,
        channel: ChannelConfig,
        recipient: WhatsAppRecipient,
        text: str
    ) -> SendResult:

        provider = self.provider_factory.create(
            channel
        )

        return await provider.send_text(
            recipient,
            text
        )

    async def send_menu(
        self,
        *,
        channel: ChannelConfig,
        recipient: WhatsAppRecipient,
        text: str,
        options: list[MessageOption],
        force_text: bool = False
    ) -> SendResult:

        if not 1 <= len(options) <= 10:

            raise InvalidMessageError(
                "Menu must contain 1 to 10 options"
            )

        if len({option.id for option in options}) != len(options):

            raise InvalidMessageError(
                "Duplicate menu option IDs"
            )

        provider = self.provider_factory.create(
            channel
        )

        if force_text:

            lines = [text, ""]

            for index, option in enumerate(
                options,
                start=1
            ):

                line = f"{index}. {option.title}"

                if option.description:
                    line += f" - {option.description}"

                lines.append(line)

            lines.extend([
                "",
                "Upišite broj željene opcije."
            ])

            return await provider.send_text(
                recipient,
                "\n".join(lines)
            )

        if (
            len(options) <= 3
            and all(
                len(option.title) <= 20
                and not option.description
                for option in options
            )
        ):

            return await provider.send_buttons(
                recipient,
                text,
                options
            )

        return await provider.send_list(
            recipient,
            text,
            options
        )