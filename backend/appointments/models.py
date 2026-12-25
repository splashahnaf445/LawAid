"""
Appointment models aligned directly with db/schema.sql (SYS-90).

SQL owns the DDL for all tables here, so every model sets managed = False.
Column and table names match PostgreSQL schema 'lawaid' verbatim.
No invented columns (no platform_fee / lawyer_net split, no sos_urgent).
"""
from decimal import Decimal

from django.db import models
from django.db.models import ExpressionWrapper, Q
from django.utils import timezone

from accounts.models import ClientProfile, User
from core.ids import uuid7
from lawyers.fields import ConsultationFormatsField
from lawyers.models import LawyerProfile, PracticeArea


class ConsultationFormat(models.TextChoices):
    """Matches PostgreSQL enum lawaid.consultation_format."""
    VIDEO = 'video', 'Video'
    AUDIO = 'audio', 'Audio'
    CHAT = 'chat', 'Chat'
    IN_PERSON = 'in_person', 'In Person'


class AppointmentStatus(models.TextChoices):
    """Matches PostgreSQL enum lawaid.appointment_status (SRS 7.7)."""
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


# Mirrors partial unique index uq_appt_active_slot & sync_slot_booking() in db/schema.sql.
INACTIVE_SLOT_STATUSES = (
    AppointmentStatus.CANCELLED,
    AppointmentStatus.DECLINED,
    AppointmentStatus.EXPIRED,
    AppointmentStatus.REFUNDED,
)


class AvailabilitySlot(models.Model):
    """Maps onto 'lawyer_availability_slots' in db/schema.sql (SYS-27)."""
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
        verbose_name = 'Availability Slot'
        verbose_name_plural = 'Availability Slots'

    def __str__(self):
        return f"Slot({self.lawyer_id}, {self.starts_at.isoformat()} - {self.ends_at.isoformat()}, booked={self.is_booked})"

    def get_formats_list(self) -> list[str]:
        """Return formats as a clean list of strings regardless of DB backend."""
        raw = self.formats
        if isinstance(raw, (list, tuple)):
            return [str(v).strip() for v in raw if str(v).strip()]
        if isinstance(raw, str):
            return [v.strip() for v in raw.strip('{}').split(',') if v.strip()]
        return []


class Appointment(models.Model):
    """Maps onto 'appointments' in db/schema.sql (SYS-28, SYS-29, SYS-30, SYS-90)."""
    id = models.UUIDField(primary_key=True, default=uuid7, editable=False)
    client = models.ForeignKey(
        ClientProfile,
        on_delete=models.PROTECT,
        db_column='client_id',
        related_name='appointments',
    )
    lawyer = models.ForeignKey(
        LawyerProfile,
        on_delete=models.PROTECT,
        db_column='lawyer_id',
        related_name='appointments',
    )
    slot = models.ForeignKey(
        AvailabilitySlot,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        db_column='slot_id',
        related_name='appointments',
    )
    proposed_slot = models.ForeignKey(
        AvailabilitySlot,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        db_column='proposed_slot_id',
        related_name='proposed_appointments',
    )
    # cases.models is currently empty; keep exact schema UUID column without touching cases app.
    case_id = models.UUIDField(null=True, blank=True, db_column='case_id')
    practice_area = models.ForeignKey(
        PracticeArea,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        db_column='practice_area_id',
        related_name='appointments',
    )
    format = models.CharField(
        max_length=20,
        choices=ConsultationFormat.choices,
        db_column='format',
    )
    status = models.CharField(
        max_length=20,
        choices=AppointmentStatus.choices,
        default=AppointmentStatus.SLOT_RESERVED,
        db_column='status',
    )
    scheduled_start = models.DateTimeField()
    scheduled_end = models.DateTimeField()
    issue_summary = models.TextField(null=True, blank=True)
    fee_amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal('0.00'),
        db_column='fee_amount',
    )
    is_free = models.GeneratedField(
        expression=ExpressionWrapper(Q(fee_amount=Decimal('0.00')), output_field=models.BooleanField()),
        output_field=models.BooleanField(),
        db_persist=True,
    )
    is_sos = models.BooleanField(default=False, db_column='is_sos')
    ai_recommended = models.BooleanField(default=False, db_column='ai_recommended')
    hold_expires_at = models.DateTimeField(null=True, blank=True)
    cancelled_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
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

    def __str__(self):
        return f"Appointment({self.id}, {self.status}, {self.format})"


class AppointmentStatusHistory(models.Model):
    """Maps onto 'appointment_status_history' in db/schema.sql (audit trail)."""
    id = models.BigAutoField(primary_key=True)
    appointment = models.ForeignKey(
        Appointment,
        on_delete=models.CASCADE,
        db_column='appointment_id',
        related_name='status_history',
    )
    from_status = models.CharField(
        max_length=20,
        choices=AppointmentStatus.choices,
        null=True,
        blank=True,
    )
    to_status = models.CharField(
        max_length=20,
        choices=AppointmentStatus.choices,
    )
    changed_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        db_column='changed_by',
        related_name='appointment_status_changes',
    )
    note = models.TextField(null=True, blank=True)
    changed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'appointment_status_history'
        managed = False
        ordering = ['changed_at']
        verbose_name = 'Appointment Status History'
        verbose_name_plural = 'Appointment Status Histories'


class ConsultationSession(models.Model):
    """Maps onto 'consultation_sessions' in db/schema.sql (SYS-31)."""
    id = models.UUIDField(primary_key=True, default=uuid7, editable=False)
    appointment = models.OneToOneField(
        Appointment,
        on_delete=models.CASCADE,
        db_column='appointment_id',
        related_name='session',
    )
    room_id = models.TextField(unique=True)
    started_at = models.DateTimeField(null=True, blank=True)
    ended_at = models.DateTimeField(null=True, blank=True)
    lawyer_notes = models.TextField(null=True, blank=True)

    class Meta:
        db_table = 'consultation_sessions'
        managed = False
        verbose_name = 'Consultation Session'
        verbose_name_plural = 'Consultation Sessions'

    @property
    def duration_sec(self):
        if self.started_at and self.ended_at:
            return int((self.ended_at - self.started_at).total_seconds())
        return None


class MessageType(models.TextChoices):
    """Matches PostgreSQL enum lawaid.message_type."""
    TEXT = 'text', 'Text'
    FILE = 'file', 'File'
    SYSTEM = 'system', 'System'


class Conversation(models.Model):
    """
    Maps onto 'conversations' in db/schema.sql (SYS-85).

    `uq_conv_pair_case` allows one row per client + lawyer + case. LawAid opens one
    conversation per client-lawyer pair (case_id NULL); see messaging_services.py.
    """
    id = models.UUIDField(primary_key=True, default=uuid7, editable=False)
    client = models.ForeignKey(
        ClientProfile,
        on_delete=models.CASCADE,
        db_column='client_id',
        related_name='conversations',
    )
    lawyer = models.ForeignKey(
        LawyerProfile,
        on_delete=models.CASCADE,
        db_column='lawyer_id',
        related_name='conversations',
    )
    # cases.models is currently empty; same approach as Appointment.case_id.
    case_id = models.UUIDField(null=True, blank=True, db_column='case_id')
    appointment = models.ForeignKey(
        Appointment,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        db_column='appointment_id',
        related_name='conversations',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    # Maintained by trg_message_touch on PostgreSQL.
    last_message_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'conversations'
        managed = False
        verbose_name = 'Conversation'
        verbose_name_plural = 'Conversations'


class Message(models.Model):
    """Maps onto 'messages' in db/schema.sql (SYS-85)."""
    id = models.UUIDField(primary_key=True, default=uuid7, editable=False)
    conversation = models.ForeignKey(
        Conversation,
        on_delete=models.CASCADE,
        db_column='conversation_id',
        related_name='messages',
    )
    sender = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        db_column='sender_id',
        related_name='sent_messages',
    )
    msg_type = models.CharField(max_length=10, choices=MessageType.choices, default=MessageType.TEXT)
    body = models.TextField(null=True, blank=True)
    attachment_url = models.TextField(null=True, blank=True)
    attachment_name = models.TextField(null=True, blank=True)
    sent_at = models.DateTimeField(default=timezone.now)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'messages'
        managed = False
        ordering = ['sent_at', 'id']
        verbose_name = 'Message'
        verbose_name_plural = 'Messages'
