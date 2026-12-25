"""
Django model discovery shim.

All database models, enums, schema DDL, and seed helpers live inside
`appointments/db/` to keep DB concerns isolated in one dedicated folder.
"""
from .db.models import (
    ACTIVE_SLOT_STATUSES,
    FINAL_STATUSES,
    NON_FINAL_STATUSES,
    PAST_STATUSES,
    PENDING_DISPLAY_STATUSES,
    RELEASED_SLOT_STATUSES,
    UPCOMING_STATUSES,
    Appointment,
    AppointmentStatus,
    AppointmentStatusHistory,
    ConsultationFormat,
    LawyerAvailabilitySlot,
)

__all__ = [
    'ConsultationFormat',
    'AppointmentStatus',
    'RELEASED_SLOT_STATUSES',
    'ACTIVE_SLOT_STATUSES',
    'FINAL_STATUSES',
    'NON_FINAL_STATUSES',
    'PENDING_DISPLAY_STATUSES',
    'UPCOMING_STATUSES',
    'PAST_STATUSES',
    'LawyerAvailabilitySlot',
    'Appointment',
    'AppointmentStatusHistory',
]
