"""
Views for the cases app (SYS-91 foundation, SYS-34 lawyer CRUD).

Endpoints (routed under /api/v1/ in config/urls.py):
  GET   /api/v1/cases/                      - my cases (client, lawyer, or team member) with next_hearing_at
  POST  /api/v1/cases/                      - open a case (verified lawyer only, own client with appointment)
  GET   /api/v1/cases/<case_id>/            - case detail (404 for non-members)
  PATCH /api/v1/cases/<case_id>/            - edit title/category/court_id/narrative/urgency (case's lawyer only)
  GET   /api/v1/cases/<case_id>/hearings/   - hearings of that case (ordered by hearing_at)
  GET   /api/v1/cases/<case_id>/documents/  - document metadata of that case (no file_url / download)
  GET   /api/v1/cases/<case_id>/updates/    - timeline updates (clients see only client-visible ones)
  GET   /api/v1/lawyers/me/clients/         - distinct clients this lawyer has appointments with
"""
from django.db.models import Q
from django.shortcuts import get_object_or_404
from rest_framework import permissions, status
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import ClientProfile, UserRole
from appointments.models import Appointment
from .models import Case, CaseDocument, CaseHearing, CaseStatus, CaseUpdate
from .serializers import (
    CaseCreateSerializer,
    CaseDocumentSerializer,
    CaseHearingSerializer,
    CasePatchSerializer,
    CaseSerializer,
    CaseUpdateSerializer,
)
from .services import (
    cases_queryset_for_user,
    create_case_with_unique_no,
    require_lawyer_profile,
    user_can_see_internal_updates,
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


class CaseHearingListView(APIView):
    """GET /api/v1/cases/<uuid:case_id>/hearings/ - hearings ordered by hearing_at."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, case_id, *args, **kwargs):
        case = _get_scoped_case(request.user, case_id)
        hearings = CaseHearing.objects.filter(case_id=case.id).order_by('hearing_at')
        return Response(CaseHearingSerializer(hearings, many=True).data, status=status.HTTP_200_OK)


class CaseDocumentListView(APIView):
    """GET /api/v1/cases/<uuid:case_id>/documents/ - document metadata (no download/file_url)."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, case_id, *args, **kwargs):
        case = _get_scoped_case(request.user, case_id)
        docs = CaseDocument.objects.filter(case_id=case.id).order_by('-uploaded_at')
        return Response(CaseDocumentSerializer(docs, many=True).data, status=status.HTTP_200_OK)


class CaseUpdateListView(APIView):
    """
    GET /api/v1/cases/<uuid:case_id>/updates/ - timeline updates newest first.
    Clients only see entries with is_client_visible=True.
    """
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, case_id, *args, **kwargs):
        case = _get_scoped_case(request.user, case_id)
        updates = CaseUpdate.objects.filter(case_id=case.id)
        if not user_can_see_internal_updates(request.user, case):
            updates = updates.filter(is_client_visible=True)
        updates = updates.order_by('-created_at')
        return Response(CaseUpdateSerializer(updates, many=True).data, status=status.HTTP_200_OK)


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
