class WhatsAppError(Exception):
    """Base WhatsApp integration exception."""


class ChannelUnavailableError(WhatsAppError):
    """Channel is not available."""


class UnsupportedProviderError(WhatsAppError):
    """WhatsApp provider is not supported."""


class CredentialError(WhatsAppError):
    """Channel credentials are missing or invalid."""


class InvalidRecipientError(WhatsAppError):
    """Recipient identifier is invalid."""


class InvalidMessageError(WhatsAppError):
    """Message payload is invalid."""


class MessageRejectedError(WhatsAppError):
    """Provider rejected the message."""

    def __init__(self, status_code: int):

        self.status_code = status_code

        super().__init__(
            f"Provider rejected message: HTTP {status_code}"
        )


class MessageDeliveryUnknownError(WhatsAppError):
    """Provider acceptance or delivery could not be determined."""
    
class WebhookParseError(WhatsAppError):
    """Webhook payload is invalid."""

class WebhookChannelMismatchError(WebhookParseError):
    """Webhook belongs to a different channel."""