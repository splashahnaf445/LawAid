"""
Read-focused views for the cases foundation (SYS-91).

Endpoints (routed under /api/v1/ in config/urls.py):
  GET /api/v1/cases/                      - my cases (client, lawyer, or team member) with next_hearing_at
  GET /api/v1/cases/<case_id>/            - case detail
  GET /api/v1/cases/<case_id>/hearings/   - hearings of that case (ordered by hearing_at)
  GET /api/v1/cases/<case_id>/documents/  - document metadata of that case (no file_url / download)
  GET /api/v1/cases/<case_id>/updates/    - timeline updates (clients see only client-visible ones)

Explicit APIViews are used so unimplemented write operations (SYS-34..37) return 405
and non-members always receive 404.
"""
from django.db.models import Q
from django.shortcuts import get_object_or_404
from rest_framework import permissions, status
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import CaseDocument, CaseHearing, CaseStatus, CaseUpdate
from .serializers import (
    CaseDocumentSerializer,
    CaseHearingSerializer,
    CaseSerializer,
    CaseUpdateSerializer,
)
from .services import cases_queryset_for_user, user_can_see_internal_updates


def _get_scoped_case(user, case_id):
    return get_object_or_404(cases_queryset_for_user(user), pk=case_id)


class CaseListView(APIView):
    """GET /api/v1/cases/ - paginated list of caller's cases."""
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


class CaseDetailView(APIView):
    """GET /api/v1/cases/<uuid:case_id>/ - detail for an accessible case."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, case_id, *args, **kwargs):
        case = _get_scoped_case(request.user, case_id)
        return Response(CaseSerializer(case).data, status=status.HTTP_200_OK)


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
