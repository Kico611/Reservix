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