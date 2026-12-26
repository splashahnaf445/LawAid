"""
Access-control and server-set-field helpers for the cases app (SYS-91).

Provides the shared scoping logic used by the read endpoints now and by
SYS-34..37 write endpoints:
- cases_queryset_for_user(user)
- user_can_see_internal_updates(user, case)
- create_hearing(case, data) / update_hearing(hearing, data) / emit_hearing_event(...)
- change_case_status(case, user, ...) / post_case_update(case, user, ...)
- add_case_update(case, user, message, is_client_visible=True)
- create_case_document(case, user, file, ...)
- verify_case_document(document, user, status=VERIFIED, review_note=None)
"""
from datetime import datetime
import re
import secrets

from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied

from accounts.models import UserRole
from appointments.models import Appointment
from lawyers.models import LawyerProfile, VerificationStatus
from notifications.services import create_notification
from core.ids import uuid7
from . import document_storage
from .models import (
    Case,
    CaseDocument,
    CaseHearing,
    CaseStatus,
    CaseUpdate,
    DocumentRequest,
    DocumentStatus,
)

CATEGORY_CODE_MAP = (
    ('writ', 'CP'),
    ('constitutional', 'CP'),
    ('civil', 'CV'),
    ('criminal', 'CR'),
    ('family', 'FM'),
    ('succession', 'FM'),
    ('arbitration', 'AR'),
    ('labor', 'LB'),
    ('labour', 'LB'),
    ('banking', 'BK'),
    ('corporate', 'BK'),
)


def require_lawyer_profile(user, *, require_verified: bool = False):
    """
    Validate that the authenticated user is a lawyer with a LawyerProfile.
    Returns (lawyer_profile, error_message_or_none).
    """
    if not user or not user.is_authenticated or getattr(user, 'role', None) != UserRole.LAWYER:
        return None, 'Only lawyers can perform this action.'
    lawyer = LawyerProfile.objects.filter(user_id=user.id).first()
    if lawyer is None:
        return None, 'Lawyer profile not found.'
    if require_verified and lawyer.verification_status != VerificationStatus.APPROVED:
        return None, 'Only verified lawyers can open cases.'
    return lawyer, None


def lawyer_has_appointment_with_client(lawyer_id, client_id) -> bool:
    """Return True if the client has at least one appointment with this lawyer."""
    return Appointment.objects.filter(lawyer_id=lawyer_id, client_id=client_id).exists()


def category_code_for(category: str) -> str:
    """Map a case category to a short uppercase code matching db/seed.sql style."""
    lower = (category or '').strip().lower()
    for needle, code in CATEGORY_CODE_MAP:
        if needle in lower:
            return code
    letters = re.sub(r'[^A-Za-z]', '', category or '').upper()
    return (letters[:2] or 'CS').ljust(2, 'X')


def generate_case_no(category: str, *, year: int | None = None) -> str:
    """Generate a case number in <CODE>-<YEAR>-<4 digits> format (e.g. CP-2026-0491)."""
    code = category_code_for(category)
    yr = year or timezone.localdate().year
    digits = secrets.randbelow(10000)
    return f"{code}-{yr}-{digits:04d}"


def create_case_with_unique_no(*, lawyer: LawyerProfile, validated_data: dict) -> Case:
    """
    Create a Case with server-assigned lawyer, initial status ('open'),
    and a unique generated case_no (retrying on collision).
    """
    year = datetime.now(timezone.get_current_timezone()).year
    last_err = None
    for _ in range(15):
        case_no = generate_case_no(validated_data['category'], year=year)
        try:
            with transaction.atomic():
                return Case.objects.create(
                    case_no=case_no,
                    lawyer=lawyer,
                    status=CaseStatus.OPEN,
                    **validated_data,
                )
        except IntegrityError as exc:
            msg = str(exc).lower()
            if 'case_no' in msg or 'unique' in msg:
                last_err = exc
                continue
            raise
    raise last_err or IntegrityError('Could not generate a unique case_no.')


def cases_queryset_for_user(user):
    """
    Scope cases strictly to rows where the caller is the case's client,
    lawyer, or a listed team member. Anyone else gets an empty queryset (404).
    """
    if not user or not user.is_authenticated:
        return Case.objects.none()
    return (
        Case.objects.select_related('client', 'client__user', 'lawyer', 'lawyer__user', 'court', 'practice_area')
        .filter(
            Q(client_id=user.id)
            | Q(lawyer_id=user.id)
            | Q(team_members__user_id=user.id)
        )
        .distinct()
    )


def document_requests_queryset_for_user(user):
    """
    Scope document requests to those belonging to cases the caller can access.
    Requests without a case are never leaked via this helper.
    """
    accessible_case_ids = cases_queryset_for_user(user).values_list('id', flat=True)
    return DocumentRequest.objects.filter(case_id__in=accessible_case_ids).prefetch_related('items')


def user_can_see_internal_updates(user, case: Case) -> bool:
    """
    Clients must only see timeline updates where is_client_visible=True.
    The case's lawyer and non-client team members can see all updates.
    """
    if not user or not user.is_authenticated:
        return False
    if case.lawyer_id == user.id:
        return True
    if case.client_id == user.id:
        return False
    return case.team_members.filter(user_id=user.id).exists()


HEARING_EVENT_TITLES = {
    'hearing_added': 'New hearing added',
    'hearing_date_changed': 'Hearing date changed',
}


def emit_hearing_event(event: str, hearing: CaseHearing):
    """Notify the case's client (in-app) that a hearing was added or its date changed (SYS-35)."""
    case = hearing.case
    when = timezone.localtime(hearing.hearing_at)
    parts = [
        f"{case.case_no}: {hearing.purpose or 'Court hearing'}",
        f"{when:%d %b %Y, %I:%M %p} (BST)",
        hearing.courtroom,
        f"Status: {hearing.get_status_display()}",
    ]
    return create_notification(
        user=case.client.user,
        kind=event,
        title=f'{HEARING_EVENT_TITLES[event]} - {case.case_no}',
        body='. '.join(part for part in parts if part),
        entity_type='hearing',
        entity_id=hearing.id,
    )


def create_hearing(case: Case, data: dict) -> CaseHearing:
    """
    Add a hearing. cases.next_hearing_at is maintained by trg_hearing_next, never here.

    Call inside a transaction that holds the case row lock (see views._lock_case_for_lawyer_write).
    """
    hearing = CaseHearing.objects.create(case=case, **data)
    emit_hearing_event('hearing_added', hearing)
    return hearing


def update_hearing(hearing: CaseHearing, data: dict) -> CaseHearing:
    """Apply validated changes to a hearing and notify the client if its date moved."""
    date_changed = 'hearing_at' in data and data['hearing_at'] != hearing.hearing_at
    if data:
        for field, value in data.items():
            setattr(hearing, field, value)
        hearing.save(update_fields=list(data))
    if date_changed:
        emit_hearing_event('hearing_date_changed', hearing)
    return hearing


def add_case_update(case: Case, user, *, message: str, is_client_visible: bool = True) -> CaseUpdate:
    """
    Create a CaseUpdate with author always set server-side to the logged-in user.
    Never touches the case itself: status only changes in change_case_status().
    """
    return CaseUpdate.objects.create(
        case=case,
        author=user,
        message=message,
        is_client_visible=is_client_visible,
    )


def _notify_client_of_update(update: CaseUpdate, *, kind: str, title: str):
    """Notify the case's client (in-app), but only about entries they are allowed to see."""
    if not update.is_client_visible:
        return None
    case = update.case
    return create_notification(
        user=case.client.user,
        kind=kind,
        title=f'{title} - {case.case_no}',
        body=update.message,
        entity_type='case',
        entity_id=case.id,
    )


def post_case_update(case: Case, user, *, message: str, is_client_visible: bool = True) -> CaseUpdate:
    """Add a timeline entry and notify the client if it is visible to them (SYS-37)."""
    update = add_case_update(case, user, message=message, is_client_visible=is_client_visible)
    _notify_client_of_update(update, kind='case_update', title='New case update')
    return update


def change_case_status(case: Case, user, *, status: str, note: str | None = None,
                       is_client_visible: bool = True) -> CaseUpdate:
    """
    Set a new case status and record it on the timeline (SYS-37).

    This is the only place that changes the status of an existing case. Call inside
    a transaction that holds the case row lock (see views._lock_case_for_lawyer_write).
    """
    old_label = case.get_status_display()
    case.status = status
    case.save(update_fields=['status', 'updated_at'])

    message = f'Status changed from {old_label} to {case.get_status_display()}.'
    if note:
        message = f'{message}\n{note}'
    update = add_case_update(case, user, message=message, is_client_visible=is_client_visible)
    _notify_client_of_update(update, kind='case_status_changed', title='Case status changed')
    return update


def create_case_document(case: Case, user, *, file, category: str, title: str = '',
                         filed_by_party: str = '') -> CaseDocument:
    """
    Encrypt and store an uploaded file, save its metadata and notify the other party (SYS-36).

    `file` must already be validated by CaseDocumentUploadSerializer.
    """
    document_id = uuid7()
    file_url = document_storage.save(case.id, document_id, file)
    try:
        with transaction.atomic():
            document = CaseDocument.objects.create(
                id=document_id,
                case=case,
                uploaded_by=user,
                title=title or file.name,
                category=category,
                filed_by_party=filed_by_party or None,
                file_url=file_url,
                mime_type=file.detected_mime_type,
                size_bytes=file.size,
                status=DocumentStatus.PENDING_REVIEW,
                is_encrypted=True,
            )
            create_notification(
                user=case.client.user if user.id == case.lawyer_id else case.lawyer.user,
                kind='case_document_uploaded',
                title=f'New document - {case.case_no}',
                body=f'{user.full_name} uploaded "{document.title}" ({category}).',
                entity_type='document',
                entity_id=document.id,
            )
    except Exception:
        # The row was rolled back, so do not keep a file nobody can reach.
        document_storage.delete(case.id, document_id)
        raise
    return document


def verify_case_document(document: CaseDocument, user, *, status: str = DocumentStatus.VERIFIED,
                         review_note: str | None = None) -> CaseDocument:
    """
    Record the lawyer's review of a document: verified (default) or rejected.

    verified_by and verified_at are always set server-side and mean "reviewed by / at".
    The note belongs to this review, so it replaces the note of an earlier one.
    Only the case's lawyer may review (raises PermissionDenied -> HTTP 403 otherwise).
    """
    if document.case is None or document.case.lawyer_id != user.id:
        raise PermissionDenied("Only the case's lawyer can verify or reject a document.")
    document.status = status
    document.verified_by = user
    document.verified_at = timezone.now()
    document.review_note = review_note or None
    document.save(update_fields=['status', 'verified_by', 'verified_at', 'review_note'])
    return document
