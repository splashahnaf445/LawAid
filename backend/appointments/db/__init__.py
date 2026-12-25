"""
Database layer for the Appointments & Availability module.

Folder purpose (per repo organization):
- models.py             : Django ORM models mapping 1:1 to db/schema.sql
- appointments_schema.sql: Reference DDL (constraints, indexes, triggers)
- seed_slots.py         : Idempotent dev/demo slot & appointment seeder
"""
from .models import (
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
