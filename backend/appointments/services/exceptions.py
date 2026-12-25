"""Typed domain exceptions raised by the SYS-28 appointment service layer."""


class AppointmentServiceError(Exception):
    """Base error with an HTTP status code hint for the API layer."""
    status_code = 400
    code = 'appointment_error'

    def __init__(self, detail: str, status_code: int | None = None, code: str | None = None):
        super().__init__(detail)
        self.detail = detail
        if status_code is not None:
            self.status_code = status_code
        if code is not None:
            self.code = code


class ResourceNotFoundError(AppointmentServiceError):
    status_code = 404
    code = 'not_found'


class AppointmentOwnershipError(AppointmentServiceError):
    status_code = 403
    code = 'forbidden'


class InvalidBookingInputError(AppointmentServiceError):
    status_code = 400
    code = 'validation_error'


class SlotUnavailableError(AppointmentServiceError):
    status_code = 409
    code = 'slot_unavailable'


class LawyerNotVerifiedError(AppointmentServiceError):
    status_code = 409
    code = 'lawyer_not_verified'


class AppointmentStateError(AppointmentServiceError):
    status_code = 409
    code = 'invalid_state'


class CancelAfterStartError(AppointmentServiceError):
    status_code = 409
    code = 'cancel_after_start'
