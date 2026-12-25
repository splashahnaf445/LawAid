"""
Appointment & availability ORM models mapped 1:1 to db/schema.sql.

All tables are owned by db/schema.sql, so managed = False matches accounts.models.
During unit tests, config.test_runner.LawAidTestRunner sets managed = True so SQLite
creates all tables cleanly including the partial unique constraint uq_appt_active_slot.
"""
from decimal import Decimal
from django.db import models
from django.db.models import Q

from accounts.models import ClientProfile, User
from core.ids import uuid7
from lawyers.fields import ConsultationFormatsField
from lawyers.models import LawyerProfile, PracticeArea


class ConsultationFormat(models.TextChoices):
    """Matches PostgreSQL enum `consultation_format` and OpenAPI ConsultationFormat."""
    VIDEO = 'video', 'Video Call'
    AUDIO = 'audio', 'Audio Call'
    CHAT = 'chat', 'Live Chat'
    IN_PERSON = 'in_person', 'In-Person (Chamber)'


class AppointmentStatus(models.TextChoices):
    """Matches PostgreSQL enum `appointment_status` and SRS 7.7 state diagram."""
    SLOT_RESERVED = 'slot_reserved', 'Slot Reserved'
    PAYMENT_PENDING = 'payment_pending', 'Payment Pending'
    AWAITING_LAWYER = 'awaiting_lawyer', 'Awaiting Lawyer'
    RESCHEDULED = 'rescheduled', 'Rescheduled'
    CONFIRMED = 'confirmed', 'Confirmed'
    IN_PROGRESS = 'in_progress', 'In Progress'
    COMPLETED = 'completed', 'Completed'
    DISPUTED = 'disputed', 'Disputed'
    PAYMENT_RELEASED = 'payment_released', 'Payment Released'
    REVIEWED = 'reviewed', 'Reviewed'
    CLOSED = 'closed', 'Closed'
    CANCELLED = 'cancelled', 'Cancelled'
    DECLINED = 'declined', 'Declined'
    EXPIRED = 'expired', 'Expired'
    REFUNDED = 'refunded', 'Refunded'


# Statuses that release a slot so it may be booked again (matches uq_appt_active_slot).
RELEASED_SLOT_STATUSES = (
    AppointmentStatus.CANCELLED,
    AppointmentStatus.DECLINED,
    AppointmentStatus.EXPIRED,
    AppointmentStatus.REFUNDED,
)

# Statuses that actively occupy a slot.
ACTIVE_SLOT_STATUSES = tuple(
    s.value for s in AppointmentStatus if s not in RELEASED_SLOT_STATUSES
)

# Terminal states (cannot be cancelled or transitioned further via standard cancel).
FINAL_STATUSES = (
    AppointmentStatus.COMPLETED,
    AppointmentStatus.PAYMENT_RELEASED,
    AppointmentStatus.REVIEWED,
    AppointmentStatus.CLOSED,
    AppointmentStatus.CANCELLED,
    AppointmentStatus.DECLINED,
    AppointmentStatus.EXPIRED,
    AppointmentStatus.REFUNDED,
)

NON_FINAL_STATUSES = (
    AppointmentStatus.SLOT_RESERVED,
    AppointmentStatus.PAYMENT_PENDING,
    AppointmentStatus.AWAITING_LAWYER,
    AppointmentStatus.RESCHEDULED,
    AppointmentStatus.CONFIRMED,
    AppointmentStatus.IN_PROGRESS,
)

# States displayed under the simplified "pending" badge on the client appointments page.
PENDING_DISPLAY_STATUSES = (
    AppointmentStatus.SLOT_RESERVED,
    AppointmentStatus.PAYMENT_PENDING,
    AppointmentStatus.AWAITING_LAWYER,
    AppointmentStatus.RESCHEDULED,
)

UPCOMING_STATUSES = (
    AppointmentStatus.SLOT_RESERVED,
    AppointmentStatus.PAYMENT_PENDING,
    AppointmentStatus.AWAITING_LAWYER,
    AppointmentStatus.RESCHEDULED,
    AppointmentStatus.CONFIRMED,
    AppointmentStatus.IN_PROGRESS,
)

PAST_STATUSES = (
    AppointmentStatus.COMPLETED,
    AppointmentStatus.DISPUTED,
    AppointmentStatus.PAYMENT_RELEASED,
    AppointmentStatus.REVIEWED,
    AppointmentStatus.CLOSED,
    AppointmentStatus.CANCELLED,
    AppointmentStatus.DECLINED,
    AppointmentStatus.EXPIRED,
    AppointmentStatus.REFUNDED,
)


class LawyerAvailabilitySlot(models.Model):
    """Maps onto `lawyer_availability_slots` in db/schema.sql."""
    id = models.UUIDField(primary_key=True, default=uuid7, editable=False)
    lawyer = models.ForeignKey(
        LawyerProfile,
        on_delete=models.CASCADE,
        db_column='lawyer_id',
        related_name='availability_slots',
    )
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    formats = ConsultationFormatsField(max_length=100, default='video,audio,chat')
    is_booked = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'lawyer_availability_slots'
        managed = False
        ordering = ['starts_at']
        verbose_name = 'Lawyer Availability Slot'
        verbose_name_plural = 'Lawyer Availability Slots'
        constraints = [
            models.CheckConstraint(
                check=Q(ends_at__gt=models.F('starts_at')),
                name='chk_slot_end_after_start',
            ),
        ]

    def __str__(self):
        return f"Slot {self.starts_at.isoformat()} ({self.lawyer_id}) booked={self.is_booked}"

    @property
    def format_list(self) -> list[str]:
        raw = self.formats
        if isinstance(raw, (list, tuple)):
            return [str(v).strip() for v in raw if str(v).strip()]
        if not raw:
            return []
        return [item.strip() for item in str(raw).strip('{}').split(',') if item.strip()]


class Appointment(models.Model):
    """
    Maps onto `appointments` in db/schema.sql (SRS FR-10..FR-14, Section 7.7).

    Note: `is_free` is a PostgreSQL GENERATED ALWAYS column (`fee_amount = 0`).
    It is exposed as a read-only Python @property so ORM INSERT/UPDATE never
    attempts to write to the generated column.
    """
    id = models.UUIDField(primary_key=True, default=uuid7, editable=False)
    client = models.ForeignKey(
        ClientProfile,
        on_delete=models.RESTRICT,
        db_column='client_id',
        related_name='appointments',
    )
    lawyer = models.ForeignKey(
        LawyerProfile,
        on_delete=models.RESTRICT,
        db_column='lawyer_id',
        related_name='appointments',
    )
    slot = models.ForeignKey(
        LawyerAvailabilitySlot,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        db_column='slot_id',
        related_name='appointments',
    )
    proposed_slot = models.ForeignKey(
        LawyerAvailabilitySlot,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        db_column='proposed_slot_id',
        related_name='proposed_appointments',
    )
    # `cases` app models are not implemented yet; keep as raw UUID matching db/schema.sql.
    case_id = models.UUIDField(null=True, blank=True, db_column='case_id')
    practice_area = models.ForeignKey(
        PracticeArea,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        db_column='practice_area_id',
        related_name='appointments',
    )
    format = models.CharField(
        max_length=20,
        choices=ConsultationFormat.choices,
    )
    status = models.CharField(
        max_length=30,
        choices=AppointmentStatus.choices,
        default=AppointmentStatus.SLOT_RESERVED,
        db_index=True,
    )
    scheduled_start = models.DateTimeField()
    scheduled_end = models.DateTimeField()
    issue_summary = models.TextField(null=True, blank=True)
    fee_amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal('0.00'),
    )
    is_sos = models.BooleanField(default=False)
    ai_recommended = models.BooleanField(default=False)
    hold_expires_at = models.DateTimeField(null=True, blank=True)
    cancelled_by = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        db_column='cancelled_by',
        related_name='cancelled_appointments',
    )
    cancel_reason = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'appointments'
        managed = False
        ordering = ['-scheduled_start']
        verbose_name = 'Appointment'
        verbose_name_plural = 'Appointments'
        constraints = [
            models.CheckConstraint(
                check=Q(scheduled_end__gt=models.F('scheduled_start')),
                name='chk_appt_end_after_start',
            ),
            models.UniqueConstraint(
                fields=['slot'],
                condition=Q(slot__isnull=False) & ~Q(
                    status__in=['cancelled', 'declined', 'expired', 'refunded']
                ),
                name='uq_appt_active_slot',
            ),
        ]

    def __str__(self):
        return f"Appointment {self.id} [{self.status}] {self.scheduled_start.isoformat()}"

    @property
    def is_free(self) -> bool:
        """Matches PostgreSQL generated column `is_free = (fee_amount = 0)`."""
        return (self.fee_amount or Decimal('0.00')) == Decimal('0.00')


class AppointmentStatusHistory(models.Model):
    """Maps onto immutable `appointment_status_history` table in db/schema.sql (FR-37)."""
    id = models.BigAutoField(primary_key=True)
    appointment = models.ForeignKey(
        Appointment,
        on_delete=models.CASCADE,
        db_column='appointment_id',
        related_name='status_history',
    )
    from_status = models.CharField(
        max_length=30,
        choices=AppointmentStatus.choices,
        null=True,
        blank=True,
    )
    to_status = models.CharField(
        max_length=30,
        choices=AppointmentStatus.choices,
    )
    changed_by = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        db_column='changed_by',
        related_name='appointment_status_changes',
    )
    note = models.TextField(null=True, blank=True)
    changed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'appointment_status_history'
        managed = False
        ordering = ['changed_at', 'id']
        verbose_name = 'Appointment Status History'
        verbose_name_plural = 'Appointment Status History'

    def __str__(self):
        return f"{self.appointment_id}: {self.from_status} -> {self.to_status}"
