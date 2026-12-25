"""
Access-control and server-set-field helpers for the cases app (SYS-91).

Provides the shared scoping logic used by the read endpoints now and by
SYS-34..37 write endpoints later:
- cases_queryset_for_user(user)
- user_can_see_internal_updates(user, case)
- add_case_update(case, user, message, is_client_visible=True)
- verify_case_document(document, user, review_note=None)
"""
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied

from .models import (
    Case,
    CaseDocument,
    CaseUpdate,
    DocumentRequest,
    DocumentStatus,
)


def cases_queryset_for_user(user):
    """
    Scope cases strictly to rows where the caller is the case's client,
    lawyer, or a listed team member. Anyone else gets an empty queryset (404).
    """
    if not user or not user.is_authenticated:
        return Case.objects.none()
    return (
        Case.objects.select_related('client', 'lawyer', 'lawyer__user', 'court', 'practice_area')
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


def add_case_update(case: Case, user, *, message: str, is_client_visible: bool = True) -> CaseUpdate:
    """
    Create a CaseUpdate with author always set server-side to the logged-in user.
    (Foundation helper for SYS-37.)
    """
    return CaseUpdate.objects.create(
        case=case,
        author=user,
        message=message,
        is_client_visible=is_client_visible,
    )


def verify_case_document(document: CaseDocument, user, *, review_note: str | None = None) -> CaseDocument:
    """
    Mark a case document verified with verified_by and verified_at always set server-side.
    Only the case's lawyer may verify a document (raises PermissionDenied -> HTTP 403 otherwise).
    (Foundation helper for SYS-36.)
    """
    if document.case is None or document.case.lawyer_id != user.id:
        raise PermissionDenied("Only the case's lawyer can mark a document as verified.")
    document.status = DocumentStatus.VERIFIED
    document.verified_by = user
    document.verified_at = timezone.now()
    if review_note is not None:
        document.review_note = review_note
    document.save(update_fields=['status', 'verified_by', 'verified_at', 'review_note'])
    return document
