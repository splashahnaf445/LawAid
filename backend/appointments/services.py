"""Shared appointment domain helpers (SYS-28)."""
from django.db import connection, transaction
from django.utils import timezone

from .models import Appointment, AppointmentStatus, AvailabilitySlot, INACTIVE_SLOT_STATUSES


def release_expired_holds() -> int:
    """
    Expire overdue unpaid appointment holds and free their slots.

    On PostgreSQL, delegates directly to the schema function
    `lawaid.expire_unpaid_holds()` (whose UPDATE triggers `trg_appt_slot_sync`
    to flip `lawyer_availability_slots.is_booked` back to false).
    Returns the number of expired appointments.
    """
    with transaction.atomic():
        if connection.vendor == 'postgresql':
            with connection.cursor() as cur:
                cur.execute('SELECT expire_unpaid_holds()')
                row = cur.fetchone()
                return int(row[0] or 0) if row else 0

        now = timezone.now()
        overdue_qs = Appointment.objects.filter(
            status__in=(AppointmentStatus.SLOT_RESERVED, AppointmentStatus.PAYMENT_PENDING),
            hold_expires_at__lt=now,
        )
        slot_ids = list(overdue_qs.exclude(slot_id__isnull=True).values_list('slot_id', flat=True))
        expired_count = overdue_qs.update(status=AppointmentStatus.EXPIRED, updated_at=now)

        for sid in set(slot_ids):
            has_active = (
                Appointment.objects.filter(slot_id=sid)
                .exclude(status__in=INACTIVE_SLOT_STATUSES)
                .exists()
            )
            if not has_active:
                AvailabilitySlot.objects.filter(id=sid).update(is_booked=False)

        return expired_count
