"""
Views for the cases app (SYS-91 foundation, SYS-34 lawyer CRUD, SYS-35 hearings,
SYS-37 status changes and timeline updates, SYS-36 documents).

Endpoints (routed under /api/v1/ in config/urls.py):
  GET   /api/v1/cases/                      - my cases (client, lawyer, or team member) with next_hearing_at
  POST  /api/v1/cases/                      - open a case (verified lawyer only, own client with appointment)
  GET   /api/v1/cases/<case_id>/            - case detail (404 for non-members)
  PATCH /api/v1/cases/<case_id>/            - edit title/category/court_id/narrative/urgency (case's lawyer only)
  GET   /api/v1/cases/<case_id>/hearings/   - hearings of that case (ordered by hearing_at)
  POST  /api/v1/cases/<case_id>/hearings/   - add a hearing (case's lawyer only)
  PATCH /api/v1/cases/<case_id>/hearings/<hearing_id>/ - edit a hearing (case's lawyer only)
  GET   /api/v1/cases/<case_id>/documents/  - document metadata of that case (never file_url)
  POST  /api/v1/cases/<case_id>/documents/  - upload a document (case's client or lawyer, multipart)
  GET   /api/v1/cases/<case_id>/documents/<document_id>/download/ - decrypted file (case members)
  POST  /api/v1/cases/<case_id>/documents/<document_id>/verify/   - verify or reject (case's lawyer only)
  GET   /api/v1/cases/<case_id>/updates/    - timeline updates (clients see only client-visible ones)
  POST  /api/v1/cases/<case_id>/updates/    - add a timeline update (case's lawyer only)
  POST  /api/v1/cases/<case_id>/status/     - change the case status (case's lawyer only)
  GET   /api/v1/lawyers/me/clients/         - distinct clients this lawyer has appointments with
"""
from django.db import transaction
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils.http import content_disposition_header
from rest_framework import permissions, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.pagination import PageNumberPagination
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import ClientProfile, UserRole
from appointments.models import Appointment
from . import document_storage
from .models import Case, CaseDocument, CaseHearing, CaseStatus, CaseUpdate
from .serializers import (
    CaseCreateSerializer,
    CaseDocumentReviewSerializer,
    CaseDocumentSerializer,
    CaseDocumentUploadSerializer,
    CaseHearingSerializer,
    CaseHearingWriteSerializer,
    CasePatchSerializer,
    CaseSerializer,
    CaseStatusChangeSerializer,
    CaseUpdateCreateSerializer,
    CaseUpdateSerializer,
)
from .services import (
    cases_queryset_for_user,
    change_case_status,
    create_case_document,
    create_case_with_unique_no,
    create_hearing,
    post_case_update,
    require_lawyer_profile,
    update_hearing,
    user_can_see_internal_updates,
    verify_case_document,
)


def _get_scoped_case(user, case_id):
    return get_object_or_404(cases_queryset_for_user(user), pk=case_id)


def _reload_case(case_id):
    return Case.objects.select_related(
        'client', 'client__user', 'lawyer', 'lawyer__user', 'court', 'practice_area'
    ).get(pk=case_id)


class CaseListView(APIView):
    """
    GET  /api/v1/cases/ - paginated list of caller's cases
    POST /api/v1/cases/ - create a case (verified lawyer only)
    """
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, *args, **kwargs):
        queryset = cases_queryset_for_user(request.user)

        status_param = request.query_params.get('status')
        if status_param:
            if status_param not in CaseStatus.values:
                return Response(
                    {'status': [f"Invalid status. Must be one of: {', '.join(CaseStatus.values)}."]},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            queryset = queryset.filter(status=status_param)

        search_q = (request.query_params.get('q') or '').strip()
        if search_q:
            queryset = queryset.filter(Q(title__icontains=search_q) | Q(case_no__icontains=search_q))

        queryset = queryset.order_by('-updated_at', '-created_at')

        paginator = PageNumberPagination()
        page = paginator.paginate_queryset(queryset, request, view=self)
        serializer = CaseSerializer(page, many=True)
        return paginator.get_paginated_response(serializer.data)

    def post(self, request, *args, **kwargs):
        lawyer, err = require_lawyer_profile(request.user, require_verified=True)
        if err is not None:
            return Response({'detail': err}, status=status.HTTP_403_FORBIDDEN)

        serializer = CaseCreateSerializer(data=request.data, context={'lawyer': lawyer})
        serializer.is_valid(raise_exception=True)
        case = create_case_with_unique_no(lawyer=lawyer, validated_data=serializer.validated_data)
        return Response(CaseSerializer(_reload_case(case.id)).data, status=status.HTTP_201_CREATED)


class CaseDetailView(APIView):
    """
    GET   /api/v1/cases/<uuid:case_id>/ - detail for an accessible case
    PATCH /api/v1/cases/<uuid:case_id>/ - edit allowed fields (case's lawyer only)
    """
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, case_id, *args, **kwargs):
        case = _get_scoped_case(request.user, case_id)
        return Response(CaseSerializer(case).data, status=status.HTTP_200_OK)

    def patch(self, request, case_id, *args, **kwargs):
        if getattr(request.user, 'role', None) == UserRole.CLIENT:
            return Response(
                {'detail': 'Clients cannot edit cases.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        lawyer, err = require_lawyer_profile(request.user, require_verified=False)
        if err is not None:
            return Response({'detail': err}, status=status.HTTP_403_FORBIDDEN)

        case = get_object_or_404(
            Case.objects.select_related(
                'client', 'client__user', 'lawyer', 'lawyer__user', 'court', 'practice_area'
            ).filter(lawyer_id=lawyer.user_id),
            pk=case_id,
        )

        serializer = CasePatchSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        updates = serializer.validated_data
        if updates:
            for attr, val in updates.items():
                setattr(case, attr, val)
            case.save(update_fields=[*updates.keys(), 'updated_at'])

        return Response(CaseSerializer(_reload_case(case.id)).data, status=status.HTTP_200_OK)


def _lock_case_for_lawyer_write(user, case_id, action):
    """
    404 for anyone who cannot see the case, 403 for members other than its lawyer.

    Must run in a transaction. Locking the case row first makes writes on one
    case run one at a time, so trg_hearing_next always sees every hearing and a
    status change always starts from the current status.
    """
    case = _get_scoped_case(user, case_id)
    if case.lawyer_id != user.id:
        raise PermissionDenied(f"Only the case's lawyer can {action}.")
    # Re-read the status: it may have changed while waiting for the lock.
    case.status = Case.objects.select_for_update().values_list('status', flat=True).get(pk=case.pk)
    return case


class CaseHearingListView(APIView):
    """
    GET  /api/v1/cases/<uuid:case_id>/hearings/ - hearings ordered by hearing_at
    POST /api/v1/cases/<uuid:case_id>/hearings/ - add a hearing (case's lawyer only)
    """
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, case_id, *args, **kwargs):
        case = _get_scoped_case(request.user, case_id)
        hearings = CaseHearing.objects.filter(case_id=case.id).order_by('hearing_at')
        return Response(CaseHearingSerializer(hearings, many=True).data, status=status.HTTP_200_OK)

    @transaction.atomic
    def post(self, request, case_id, *args, **kwargs):
        case = _lock_case_for_lawyer_write(request.user, case_id, 'add or edit hearings')
        serializer = CaseHearingWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        hearing = create_hearing(case, serializer.validated_data)
        return Response(CaseHearingSerializer(hearing).data, status=status.HTTP_201_CREATED)


class CaseHearingDetailView(APIView):
    """PATCH /api/v1/cases/<uuid:case_id>/hearings/<uuid:hearing_id>/ - edit a hearing (case's lawyer only)."""
    permission_classes = [permissions.IsAuthenticated]

    @transaction.atomic
    def patch(self, request, case_id, hearing_id, *args, **kwargs):
        case = _lock_case_for_lawyer_write(request.user, case_id, 'add or edit hearings')
        hearing = get_object_or_404(CaseHearing, pk=hearing_id, case_id=case.id)
        hearing.case = case
        serializer = CaseHearingWriteSerializer(hearing, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        hearing = update_hearing(hearing, serializer.validated_data)
        return Response(CaseHearingSerializer(hearing).data, status=status.HTTP_200_OK)


class CaseDocumentListView(APIView):
    """
    GET  /api/v1/cases/<uuid:case_id>/documents/ - document metadata (never file_url)
    POST /api/v1/cases/<uuid:case_id>/documents/ - upload (case's client or lawyer only)
    """
    permission_classes = [permissions.IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    def get(self, request, case_id, *args, **kwargs):
        case = _get_scoped_case(request.user, case_id)
        docs = CaseDocument.objects.select_related('uploaded_by').filter(case_id=case.id).order_by('-uploaded_at')
        return Response(CaseDocumentSerializer(docs, many=True).data, status=status.HTTP_200_OK)

    def post(self, request, case_id, *args, **kwargs):
        case = _get_scoped_case(request.user, case_id)
        if request.user.id not in (case.client_id, case.lawyer_id):
            raise PermissionDenied("Only the case's client or lawyer can upload documents.")
        serializer = CaseDocumentUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        document = create_case_document(case, request.user, **serializer.validated_data)
        return Response(CaseDocumentSerializer(document).data, status=status.HTTP_201_CREATED)


class CaseDocumentDownloadView(APIView):
    """
    GET /api/v1/cases/<uuid:case_id>/documents/<uuid:document_id>/download/

    Decrypts in memory and returns the file to members of the case. There is no
    public URL, and the response must not be cached.
    """
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, case_id, document_id, *args, **kwargs):
        case = _get_scoped_case(request.user, case_id)
        document = get_object_or_404(CaseDocument, pk=document_id, case_id=case.id)
        try:
            content = document_storage.read(document)
        except FileNotFoundError:
            return Response(
                {'detail': 'The file for this document is not on the server.'},
                status=status.HTTP_404_NOT_FOUND,
            )
        except ValueError:
            return Response(
                {'detail': 'Could not decrypt: the file is damaged or the encryption key has changed.'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
        response = HttpResponse(content, content_type=document.mime_type or 'application/octet-stream')
        response['Content-Disposition'] = content_disposition_header(
            True, document_storage.original_filename(document)
        )
        response['Cache-Control'] = 'no-store'
        response['X-Content-Type-Options'] = 'nosniff'
        return response


class CaseDocumentVerifyView(APIView):
    """POST /api/v1/cases/<uuid:case_id>/documents/<uuid:document_id>/verify/ - case's lawyer only."""
    permission_classes = [permissions.IsAuthenticated]

    @transaction.atomic
    def post(self, request, case_id, document_id, *args, **kwargs):
        case = _lock_case_for_lawyer_write(request.user, case_id, 'verify or reject documents')
        document = get_object_or_404(
            CaseDocument.objects.select_related('uploaded_by'), pk=document_id, case_id=case.id
        )
        document.case = case
        serializer = CaseDocumentReviewSerializer(document, data=request.data)
        serializer.is_valid(raise_exception=True)
        verify_case_document(
            document,
            request.user,
            status=serializer.validated_data['status'],
            review_note=serializer.validated_data.get('note'),
        )
        return Response(CaseDocumentSerializer(document).data, status=status.HTTP_200_OK)


class CaseUpdateListView(APIView):
    """
    GET  /api/v1/cases/<uuid:case_id>/updates/ - timeline updates newest first.
    Clients only see entries with is_client_visible=True.
    POST /api/v1/cases/<uuid:case_id>/updates/ - add an update (case's lawyer only).
    """
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, case_id, *args, **kwargs):
        case = _get_scoped_case(request.user, case_id)
        updates = CaseUpdate.objects.filter(case_id=case.id)
        if not user_can_see_internal_updates(request.user, case):
            updates = updates.filter(is_client_visible=True)
        updates = updates.order_by('-created_at')
        return Response(CaseUpdateSerializer(updates, many=True).data, status=status.HTTP_200_OK)

    @transaction.atomic
    def post(self, request, case_id, *args, **kwargs):
        case = _lock_case_for_lawyer_write(request.user, case_id, 'post updates')
        serializer = CaseUpdateCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        update = post_case_update(case, request.user, **serializer.validated_data)
        return Response(CaseUpdateSerializer(update).data, status=status.HTTP_201_CREATED)


class CaseStatusView(APIView):
    """POST /api/v1/cases/<uuid:case_id>/status/ - change the status (case's lawyer only)."""
    permission_classes = [permissions.IsAuthenticated]

    @transaction.atomic
    def post(self, request, case_id, *args, **kwargs):
        case = _lock_case_for_lawyer_write(request.user, case_id, 'change the case status')
        serializer = CaseStatusChangeSerializer(case, data=request.data)
        serializer.is_valid(raise_exception=True)
        change_case_status(case, request.user, **serializer.validated_data)
        return Response(CaseSerializer(_reload_case(case.id)).data, status=status.HTTP_200_OK)


class LawyerMyClientsView(APIView):
    """GET /api/v1/lawyers/me/clients/ - clients this lawyer has appointments with."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, *args, **kwargs):
        lawyer, err = require_lawyer_profile(request.user, require_verified=False)
        if err is not None:
            return Response({'detail': err}, status=status.HTTP_403_FORBIDDEN)

        client_ids = (
            Appointment.objects.filter(lawyer_id=lawyer.user_id)
            .values_list('client_id', flat=True)
            .distinct()
        )
        clients = (
            ClientProfile.objects.select_related('user')
            .filter(user_id__in=client_ids)
            .order_by('user__full_name')
        )
        payload = [
            {'id': str(c.user_id), 'name': c.user.full_name}
            for c in clients
        ]
        return Response(payload, status=status.HTTP_200_OK)
