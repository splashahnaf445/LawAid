"""
Pages backend / domain service layer for Appointments (SYS-28 shared logic).

All booking, slot availability, cancellation, ownership, and SRS 7.7 state-machine
rules live in this folder so API views stay thin and SYS-28 logic is never duplicated.
"""
from .booking_service import (
    book_appointment,
    cancel_appointment,
    get_appointment_for_user,
    get_appointment_history,
    list_appointments_for_user,
    list_open_slots,
)
from .state_machine import (
    ALLOWED_TRANSITIONS,
    UI_STATUS_GROUPS,
    can_cancel_appointment,
    can_transition,
    get_format_label,
    get_format_mode,
    get_ui_status_badge,
    is_final_status,
)

__all__ = [
    'list_open_slots',
    'book_appointment',
    'list_appointments_for_user',
    'get_appointment_for_user',
    'cancel_appointment',
    'get_appointment_history',
    'ALLOWED_TRANSITIONS',
    'UI_STATUS_GROUPS',
    'can_transition',
    'can_cancel_appointment',
    'is_final_status',
    'get_ui_status_badge',
    'get_format_mode',
    'get_format_label',
]
