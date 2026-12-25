"""
Case models aligned directly with db/schema.sql (SYS-91).

SQL owns the DDL for all tables here, so every model sets managed = False.
Column names, table names, enums, and composite keys match PostgreSQL schema 'lawaid' verbatim.
"""
from django.db import models

from accounts.models import ClientProfile, User
from core.ids import uuid7
from lawyers.models import Court, LawyerProfile, PracticeArea
from notifications.models import NotificationChannel
from .fields import NotifChannelsField


class CaseStatus(models.TextChoices):
    """Matches PostgreSQL enum lawaid.case_status."""
    OPEN = 'open', 'Open'
    IN_PROGRESS = 'in_progress', 'In Progress'
    PENDING_REVIEW = 'pending_review', 'Pending Review'
    DISPOSED = 'disposed', 'Disposed'
    CLOSED = 'closed', 'Closed'


class CaseUrgency(models.TextChoices):
    """Matches PostgreSQL enum lawaid.case_urgency."""
    REGULAR = 'regular', 'Regular'
    URGENT = 'urgent', 'Urgent'
    VACATION_BENCH = 'vacation_bench', 'Vacation Bench'


class HearingStatus(models.TextChoices):
    """Matches PostgreSQL enum lawaid.hearing_status."""
    SCHEDULED = 'scheduled', 'Scheduled'
    HELD = 'held', 'Held'
    ADJOURNED = 'adjourned', 'Adjourned'
    CANCELLED = 'cancelled', 'Cancelled'


class DocumentStatus(models.TextChoices):
    """Matches PostgreSQL enum lawaid.document_status."""
    PENDING_REVIEW = 'pending_review', 'Pending Review'
    VERIFIED = 'verified', 'Verified'
    ACTION_REQUIRED = 'action_required', 'Action Required'
    REJECTED = 'rejected', 'Rejected'


class RecipientType(models.TextChoices):
    """Matches PostgreSQL enum lawaid.recipient_type."""
    CLIENT = 'client', 'Client'
    LAWYER = 'lawyer', 'Lawyer'
    COURT_REGISTRY = 'court_registry', 'Court Registry'


class RequestStatus(models.TextChoices):
    """Matches PostgreSQL enum lawaid.request_status."""
    SENT = 'sent', 'Sent'
    PARTIALLY_FULFILLED = 'partially_fulfilled', 'Partially Fulfilled'
    FULFILLED = 'fulfilled', 'Fulfilled'
    CANCELLED = 'cancelled', 'Cancelled'


class DocumentRequestItemPriority(models.TextChoices):
    """Matches CHECK constraint on document_request_items.priority."""
    URGENT = 'URGENT', 'Urgent'
    MANDATORY = 'MANDATORY', 'Mandatory'
    STANDARD = 'STANDARD', 'Standard'


class Case(models.Model):
    """Maps onto 'cases' in db/schema.sql (SYS-91, SYS-34, SYS-37, SYS-84)."""
    id = models.UUIDField(primary_key=True, default=uuid7, editable=False)
    case_no = models.TextField(unique=True)
    title = models.TextField()
    category = models.TextField()
    nature_tag = models.TextField(null=True, blank=True)
    practice_area = models.ForeignKey(
        PracticeArea,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        db_column='practice_area_id',
        related_name='cases',
    )
    court = models.ForeignKey(
        Court,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        db_column='court_id',
        related_name='cases',
    )
    bench = models.TextField(null=True, blank=True)
    jurisdiction = models.TextField(null=True, blank=True)
    lawyer = models.ForeignKey(
        LawyerProfile,
        on_delete=models.PROTECT,
        db_column='lawyer_id',
        related_name='cases',
    )
    client = models.ForeignKey(
        ClientProfile,
        on_delete=models.PROTECT,
        db_column='client_id',
        related_name='cases',
    )
    opposing_party = models.TextField(null=True, blank=True)
    narrative = models.TextField(null=True, blank=True)
    status = models.CharField(
        max_length=20,
        choices=CaseStatus.choices,
        default=CaseStatus.OPEN,
    )
    urgency = models.CharField(
        max_length=20,
        choices=CaseUrgency.choices,
        default=CaseUrgency.REGULAR,
    )
    filed_at = models.DateField(null=True, blank=True)
    # Maintained in PostgreSQL by trigger trg_hearing_next -> refresh_next_hearing().
    next_hearing_at = models.DateTimeField(null=True, blank=True)
    disposed_at = models.DateField(null=True, blank=True)
    final_judgment = models.TextField(null=True, blank=True)
    stamp_fee_bdt = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'cases'
        managed = False
        ordering = ['-updated_at', '-created_at']
        verbose_name = 'Case'
        verbose_name_plural = 'Cases'

    def __str__(self):
        return f"{self.case_no} - {self.title}"


class CaseHearing(models.Model):
    """Maps onto 'case_hearings' in db/schema.sql (SYS-91, SYS-35)."""
    id = models.UUIDField(primary_key=True, default=uuid7, editable=False)
    case = models.ForeignKey(
        Case,
        on_delete=models.CASCADE,
        db_column='case_id',
        related_name='hearings',
    )
    hearing_at = models.DateTimeField()
    bench = models.TextField(null=True, blank=True)
    courtroom = models.TextField(null=True, blank=True)
    cause_list_item = models.IntegerField(null=True, blank=True)
    purpose = models.TextField(null=True, blank=True)
    status = models.CharField(
        max_length=20,
        choices=HearingStatus.choices,
        default=HearingStatus.SCHEDULED,
    )
    outcome = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'case_hearings'
        managed = False
        ordering = ['hearing_at']
        verbose_name = 'Case Hearing'
        verbose_name_plural = 'Case Hearings'

    def __str__(self):
        return f"Hearing({self.case_id}, {self.hearing_at.isoformat()}, {self.status})"


class CaseTeamMember(models.Model):
    """
    Maps onto 'case_team_members' in db/schema.sql.

    Uses Django's CompositePrimaryKey to match PRIMARY KEY (case_id, user_id)
    with no synthetic id column.
    """
    pk = models.CompositePrimaryKey('case_id', 'user_id')
    case = models.ForeignKey(
        Case,
        on_delete=models.CASCADE,
        db_column='case_id',
        related_name='team_members',
    )
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        db_column='user_id',
        related_name='case_memberships',
    )
    team_role = models.TextField()

    class Meta:
        db_table = 'case_team_members'
        managed = False
        verbose_name = 'Case Team Member'
        verbose_name_plural = 'Case Team Members'

    def __str__(self):
        return f"CaseTeamMember({self.case_id}, {self.user_id}, {self.team_role})"


class CaseUpdate(models.Model):
    """Maps onto 'case_updates' in db/schema.sql (SYS-91, SYS-37)."""
    id = models.UUIDField(primary_key=True, default=uuid7, editable=False)
    case = models.ForeignKey(
        Case,
        on_delete=models.CASCADE,
        db_column='case_id',
        related_name='updates',
    )
    author = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        db_column='author_id',
        related_name='case_updates',
    )
    message = models.TextField()
    is_client_visible = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'case_updates'
        managed = False
        ordering = ['-created_at']
        verbose_name = 'Case Update'
        verbose_name_plural = 'Case Updates'

    def __str__(self):
        return f"CaseUpdate({self.case_id}, visible={self.is_client_visible})"


class CaseDocument(models.Model):
    """Maps onto 'case_documents' in db/schema.sql (SYS-91, SYS-36)."""
    id = models.UUIDField(primary_key=True, default=uuid7, editable=False)
    case = models.ForeignKey(
        Case,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        db_column='case_id',
        related_name='documents',
    )
    uploaded_by = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        db_column='uploaded_by',
        related_name='uploaded_case_documents',
    )
    title = models.TextField()
    category = models.TextField()
    filed_by_party = models.TextField(null=True, blank=True)
    file_url = models.TextField()
    mime_type = models.TextField(null=True, blank=True)
    size_bytes = models.BigIntegerField(null=True, blank=True)
    page_count = models.IntegerField(null=True, blank=True)
    status = models.CharField(
        max_length=20,
        choices=DocumentStatus.choices,
        default=DocumentStatus.PENDING_REVIEW,
    )
    verified_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        db_column='verified_by',
        related_name='verified_case_documents',
    )
    verified_at = models.DateTimeField(null=True, blank=True)
    review_note = models.TextField(null=True, blank=True)
    is_encrypted = models.BooleanField(default=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'case_documents'
        managed = False
        ordering = ['-uploaded_at']
        verbose_name = 'Case Document'
        verbose_name_plural = 'Case Documents'

    def __str__(self):
        return f"CaseDocument({self.title}, {self.status})"


class DocumentRequest(models.Model):
    """Maps onto 'document_requests' in db/schema.sql."""
    id = models.UUIDField(primary_key=True, default=uuid7, editable=False)
    requested_by = models.ForeignKey(
        LawyerProfile,
        on_delete=models.CASCADE,
        db_column='requested_by',
        related_name='document_requests',
    )
    recipient_type = models.CharField(
        max_length=20,
        choices=RecipientType.choices,
    )
    recipient_user = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        db_column='recipient_user_id',
        related_name='received_document_requests',
    )
    recipient_name = models.TextField()
    case = models.ForeignKey(
        Case,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        db_column='case_id',
        related_name='document_requests',
    )
    status = models.CharField(
        max_length=25,
        choices=RequestStatus.choices,
        default=RequestStatus.SENT,
    )
    due_at = models.DateTimeField(null=True, blank=True)
    channels = NotifChannelsField(
        max_length=100,
        default=f'{NotificationChannel.SMS},{NotificationChannel.WHATSAPP}',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'document_requests'
        managed = False
        ordering = ['-created_at']
        verbose_name = 'Document Request'
        verbose_name_plural = 'Document Requests'

    def get_channels_list(self) -> list[str]:
        raw = self.channels
        if isinstance(raw, (list, tuple)):
            return [str(v).strip() for v in raw if str(v).strip()]
        if isinstance(raw, str):
            return [v.strip() for v in raw.strip('{}').split(',') if v.strip()]
        return []

    def __str__(self):
        return f"DocumentRequest({self.recipient_name}, {self.status})"


class DocumentRequestItem(models.Model):
    """Maps onto 'document_request_items' in db/schema.sql."""
    id = models.UUIDField(primary_key=True, default=uuid7, editable=False)
    request = models.ForeignKey(
        DocumentRequest,
        on_delete=models.CASCADE,
        db_column='request_id',
        related_name='items',
    )
    label = models.TextField()
    priority = models.CharField(
        max_length=12,
        choices=DocumentRequestItemPriority.choices,
        default=DocumentRequestItemPriority.STANDARD,
    )
    fulfilled_document = models.ForeignKey(
        CaseDocument,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        db_column='fulfilled_document_id',
        related_name='fulfilled_request_items',
    )

    class Meta:
        db_table = 'document_request_items'
        managed = False
        verbose_name = 'Document Request Item'
        verbose_name_plural = 'Document Request Items'

    def __str__(self):
        return f"DocumentRequestItem({self.label}, {self.priority})"
