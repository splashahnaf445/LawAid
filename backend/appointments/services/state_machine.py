"""
Appointment state machine (SRS Section 7.7 & docs/api/openapi.yaml)
and agreed UI mapping helpers.

Format mapping (schema -> UI):
  - 'video'     -> online  ("Video Call")
  - 'audio'     -> online  ("Audio Call")
  - 'chat'      -> online  ("Live Chat")
  - 'in_person' -> in_person ("In-Person Chamber")
"""
from django.utils import timezone

from appointments.db.models import (
    FINAL_STATUSES,
    NON_FINAL_STATUSES,
    AppointmentStatus,
    ConsultationFormat,
)

# Exact transitions described in docs/api/openapi.yaml (SYS-30, SRS 7.7).
ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    AppointmentStatus.SLOT_RESERVED: {
        AppointmentStatus.PAYMENT_PENDING,
        AppointmentStatus.AWAITING_LAWYER,
        AppointmentStatus.EXPIRED,
        AppointmentStatus.CANCELLED,
    },
    AppointmentStatus.PAYMENT_PENDING: {
        AppointmentStatus.AWAITING_LAWYER,
        AppointmentStatus.EXPIRED,
        AppointmentStatus.CANCELLED,
    },
    AppointmentStatus.AWAITING_LAWYER: {
        AppointmentStatus.CONFIRMED,
        AppointmentStatus.DECLINED,
        AppointmentStatus.RESCHEDULED,
        AppointmentStatus.CANCELLED,
    },
    AppointmentStatus.RESCHEDULED: {
        AppointmentStatus.CONFIRMED,
        AppointmentStatus.CANCELLED,
    },
    AppointmentStatus.CONFIRMED: {
        AppointmentStatus.IN_PROGRESS,
        AppointmentStatus.CANCELLED,
    },
    AppointmentStatus.IN_PROGRESS: {
        AppointmentStatus.COMPLETED,
        AppointmentStatus.CANCELLED,
    },
    AppointmentStatus.COMPLETED: {
        AppointmentStatus.PAYMENT_RELEASED,
        AppointmentStatus.DISPUTED,
    },
    AppointmentStatus.DISPUTED: {
        AppointmentStatus.PAYMENT_RELEASED,
        AppointmentStatus.REFUNDED,
    },
    AppointmentStatus.PAYMENT_RELEASED: {
        AppointmentStatus.REVIEWED,
        AppointmentStatus.CLOSED,
    },
    AppointmentStatus.REVIEWED: {
        AppointmentStatus.CLOSED,
    },
    AppointmentStatus.CANCELLED: {
        AppointmentStatus.REFUNDED,
    },
    AppointmentStatus.DECLINED: {
        AppointmentStatus.REFUNDED,
    },
    AppointmentStatus.EXPIRED: set(),
    AppointmentStatus.REFUNDED: set(),
    AppointmentStatus.CLOSED: set(),
}

# Maps simplified UI badge names to exact schema enum values.
UI_STATUS_GROUPS: dict[str, tuple[str, ...]] = {
    'pending': (
        AppointmentStatus.SLOT_RESERVED,
        AppointmentStatus.PAYMENT_PENDING,
        AppointmentStatus.AWAITING_LAWYER,
        AppointmentStatus.RESCHEDULED,
    ),
    'confirmed': (
        AppointmentStatus.CONFIRMED,
        AppointmentStatus.IN_PROGRESS,
    ),
    'declined': (
        AppointmentStatus.DECLINED,
    ),
    'cancelled': (
        AppointmentStatus.CANCELLED,
        AppointmentStatus.EXPIRED,
        AppointmentStatus.REFUNDED,
    ),
    'completed': (
        AppointmentStatus.COMPLETED,
        AppointmentStatus.PAYMENT_RELEASED,
        AppointmentStatus.REVIEWED,
        AppointmentStatus.CLOSED,
    ),
    'disputed': (
        AppointmentStatus.DISPUTED,
    ),
}

FORMAT_MODE_MAP: dict[str, str] = {
    ConsultationFormat.VIDEO: 'online',
    ConsultationFormat.AUDIO: 'online',
    ConsultationFormat.CHAT: 'online',
    ConsultationFormat.IN_PERSON: 'in_person',
}

FORMAT_LABEL_MAP: dict[str, str] = {
    ConsultationFormat.VIDEO: 'Video Call',
    ConsultationFormat.AUDIO: 'Audio Call',
    ConsultationFormat.CHAT: 'Live Chat',
    ConsultationFormat.IN_PERSON: 'In-Person Chamber',
}


def can_transition(from_status: str, to_status: str) -> bool:
    return to_status in ALLOWED_TRANSITIONS.get(from_status, set())


def is_final_status(status: str) -> bool:
    return status in FINAL_STATUSES


def can_cancel_appointment(appointment, now=None) -> bool:
    """
    Cancellation is allowed ONLY for non-final statuses AND strictly before scheduled_start.
    """
    if now is None:
        now = timezone.now()
    return (
        appointment.status in NON_FINAL_STATUSES
        and appointment.scheduled_start is not None
        and now < appointment.scheduled_start
    )


def get_ui_status_badge(status: str) -> str:
    """Maps any of the 15 SRS 7.7 statuses to the client UI badge label."""
    if status in (
        AppointmentStatus.SLOT_RESERVED,
        AppointmentStatus.PAYMENT_PENDING,
        AppointmentStatus.AWAITING_LAWYER,
        AppointmentStatus.RESCHEDULED,
    ):
        return 'pending'
    if status in (AppointmentStatus.CONFIRMED, AppointmentStatus.IN_PROGRESS):
        return 'confirmed'
    if status == AppointmentStatus.DECLINED:
        return 'declined'
    if status in (
        AppointmentStatus.CANCELLED,
        AppointmentStatus.EXPIRED,
        AppointmentStatus.REFUNDED,
    ):
        return 'cancelled'
    if status in (
        AppointmentStatus.COMPLETED,
        AppointmentStatus.PAYMENT_RELEASED,
        AppointmentStatus.REVIEWED,
        AppointmentStatus.CLOSED,
    ):
        return 'completed'
    if status == AppointmentStatus.DISPUTED:
        return 'disputed'
    return 'pending'


def get_format_mode(fmt: str) -> str:
    """Maps schema format (`video`/`audio`/`chat`/`in_person`) to UI mode (`online`/`in_person`)."""
    return FORMAT_MODE_MAP.get(fmt, 'online')


def get_format_label(fmt: str) -> str:
    return FORMAT_LABEL_MAP.get(fmt, fmt)
