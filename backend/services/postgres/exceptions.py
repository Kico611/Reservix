class BookingError(Exception):
    """Base exception for booking operations."""


class InvalidBookingError(BookingError):
    """Booking request contains invalid data."""


class SlotUnavailableError(BookingError):
    """Requested appointment is no longer available."""


class BookingOfferChangedError(BookingError):
    """Appointment price or duration has changed."""


class AppointmentNotFoundError(BookingError):
    """Appointment does not exist in the requested scope."""


class CancellationNotAllowedError(BookingError):
    """Appointment cannot be cancelled."""
    
class CustomerError(BookingError):
    """Base exception for customer operations."""


class CustomerNameRequiredError(CustomerError):
    """Customer must provide a name before booking."""


class InvalidCustomerIdentityError(CustomerError):
    """Customer identity contains invalid data."""


class CustomerIdentityConflictError(CustomerError):
    """Customer identity requires manual reconciliation."""


class CustomerChannelUnavailableError(CustomerError):
    """Channel is not available for the selected salon."""