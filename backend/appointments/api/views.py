"""
Thin DRF API views for Appointments & Availability.

All business logic (slot locking, double-booking guard, ownership checks,
cancel-before-start enforcement, SRS 7.7 state transitions) is delegated to
`appointments.services.booking_service` (SYS-28).
"""
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework import permissions, status
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import APIView

from appointments.services import (
    book_appointment,
    cancel_appointment,
    get_appointment_for_user,
    get_appointment_history,
    list_appointments_for_user,
    list_open_slots,
)
from appointments.services.exceptions import AppointmentServiceError
from .permissions import IsAppointmentViewer
from .serializers import (
    AppointmentCreateSerializer,
    AppointmentReasonSerializer,
    AppointmentSerializer,
    AppointmentStatusHistorySerializer,
    AvailabilitySlotSerializer,
)


def _error_response(exc: AppointmentServiceError) -> Response:
    return Response(
        {'detail': exc.detail, 'code': exc.code},
        status=exc.status_code,
    )


def _parse_iso_param(raw: str | None, param_name: str):
    if not raw:
        return None
    dt = parse_datetime(raw.strip())
    if dt is None:
        raise ValueError(f"Invalid ISO-8601 datetime for query parameter '{param_name}'.")
    if timezone.is_naive(dt):
        dt = timezone.make_aware(dt, timezone.get_current_timezone())
    return dt


class AppointmentPagination(PageNumberPagination):
    page_size = 10
    page_size_query_param = 'page_size'
    max_page_size = 50


class LawyerOpenSlotsView(APIView):
    """
    GET /api/v1/lawyers/{lawyer_id}/slots/  (also mounted at /api/lawyers/{lawyer_id}/slots/)
    Public endpoint returning unbooked future slots of an approved lawyer, earliest first.
    """
    permission_classes = [permissions.AllowAny]

    def get(self, request, lawyer_id, *args, **kwargs):
        try:
            from_dt = _parse_iso_param(request.query_params.get('from'), 'from')
            to_dt = _parse_iso_param(request.query_params.get('to'), 'to')
        except ValueError as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        try:
            slots = list_open_slots(lawyer_id, from_dt=from_dt, to_dt=to_dt)
        except AppointmentServiceError as exc:
            return _error_response(exc)

        serializer = AvailabilitySlotSerializer(slots, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)


class AppointmentListCreateView(APIView):
    """
    GET  /api/v1/appointments/  (client's own, lawyer's own, or all for admin)
         Supports ?status=<enum|ui_badge>, ?tab=upcoming|past, ?page=<n>
    POST /api/v1/appointments/  (client books a free slot)
    """
    permission_classes = [IsAppointmentViewer]

    def get(self, request, *args, **kwargs):
        status_filter = request.query_params.get('status')
        tab = request.query_params.get('tab') or request.query_params.get('when')

        try:
            queryset = list_appointments_for_user(
                request.user,
                status_filter=status_filter,
                tab=tab,
            )
        except AppointmentServiceError as exc:
            return _error_response(exc)

        paginator = AppointmentPagination()
        page = paginator.paginate_queryset(queryset, request, view=self)
        serializer = AppointmentSerializer(page, many=True)
        return paginator.get_paginated_response(serializer.data)

    def post(self, request, *args, **kwargs):
        serializer = AppointmentCreateSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        data = serializer.validated_data
        try:
            appointment = book_appointment(
                client_user=request.user,
                lawyer_id=data['lawyer_id'],
                slot_id=data['slot_id'],
                fmt=data['format'],
                issue_summary=data.get('issue_summary', ''),
                practice_area_id=data.get('practice_area_id'),
                case_id=data.get('case_id'),
            )
        except AppointmentServiceError as exc:
            return _error_response(exc)

        output = AppointmentSerializer(appointment)
        return Response(output.data, status=status.HTTP_201_CREATED)


class AppointmentDetailView(APIView):
    """
    GET /api/v1/appointments/{appointment_id}/
    Accessible only by the appointment's client, lawyer, or an admin.
    """
    permission_classes = [IsAppointmentViewer]

    def get(self, request, appointment_id, *args, **kwargs):
        try:
            appointment = get_appointment_for_user(request.user, appointment_id)
        except AppointmentServiceError as exc:
            return _error_response(exc)

        return Response(AppointmentSerializer(appointment).data, status=status.HTTP_200_OK)


class AppointmentCancelView(APIView):
    """
    POST /api/v1/appointments/{appointment_id}/cancel/
    Cancels an appointment strictly before scheduled_start.
    """
    permission_classes = [IsAppointmentViewer]

    def post(self, request, appointment_id, *args, **kwargs):
        serializer = AppointmentReasonSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        try:
            appointment = cancel_appointment(
                request.user,
                appointment_id,
                reason=serializer.validated_data['reason'],
            )
        except AppointmentServiceError as exc:
            return _error_response(exc)

        return Response(AppointmentSerializer(appointment).data, status=status.HTTP_200_OK)


class AppointmentHistoryView(APIView):
    """
    GET /api/v1/appointments/{appointment_id}/history/
    Returns immutable appointment status history oldest first.
    """
    permission_classes = [IsAppointmentViewer]

    def get(self, request, appointment_id, *args, **kwargs):
        try:
            history = get_appointment_history(request.user, appointment_id)
        except AppointmentServiceError as exc:
            return _error_response(exc)

        serializer = AppointmentStatusHistorySerializer(history, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)
