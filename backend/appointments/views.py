"""
Appointment and availability slot views (SYS-90).

Endpoints (routed under /api/v1/ in config/urls.py):
  GET  /api/v1/lawyers/<lawyer_id>/slots/  - free future slots for an approved lawyer
  GET  /api/v1/appointments/               - list caller's own appointments (paginated)
  POST /api/v1/appointments/               - book an open slot (client only; 409 if taken)
  GET  /api/v1/appointments/<pk>/          - detail for own appointment (404 for others)

Explicit, limited APIViews are used instead of a generic ModelViewSet so clients
cannot perform arbitrary updates or overwrite server-controlled fields (status, fee).
"""
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.db import IntegrityError, connection, transaction
from django.db.models import Case, IntegerField, Q, Value, When
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework import permissions, status
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import ClientProfile, UserRole
from lawyers.models import LawyerProfile, VerificationStatus
from .models import (
    Appointment,
    AppointmentStatus,
    AvailabilitySlot,
    INACTIVE_SLOT_STATUSES,
)
from .serializers import (
    AppointmentCreateSerializer,
    AppointmentDeclineSerializer,
    AppointmentRescheduleSerializer,
    AppointmentSerializer,
    AvailabilitySlotCreateSerializer,
    AvailabilitySlotSerializer,
    LawyerAppointmentSerializer,
    WeeklySlotPatternSerializer,
)

from .services import release_expired_holds
from .state_machine import (
    InvalidTransitionError,
    SYSTEM_ACTOR,
    TRANSITIONS,
    initial_status_for_booking,
    set_pg_actor,
    transition,
)

DEFAULT_HOLD_MINUTES = 15


def _is_admin(user) -> bool:
    return bool(
        user
        and user.is_authenticated
        and (getattr(user, 'role', None) == UserRole.ADMIN or user.is_staff or user.is_superuser)
    )


def _appointments_queryset_for_user(user):
    """
    Scope appointments strictly to rows the caller owns:
    - client: rows where client_id == user.id
    - lawyer: rows where lawyer_id == user.id
    - admin:  all rows
    - anyone else: empty queryset (yields 404 on detail)
    """
    base = Appointment.objects.select_related('client', 'lawyer', 'slot', 'practice_area')
    if _is_admin(user):
        return base
    role = getattr(user, 'role', None)
    if role == UserRole.CLIENT:
        return base.filter(client_id=user.id)
    if role == UserRole.LAWYER:
        return base.filter(lawyer_id=user.id)
    return base.filter(Q(client_id=user.id) | Q(lawyer_id=user.id))


def _set_pg_actor(user_id):
    """Set transaction-local lawaid.user_id so DB triggers record changed_by."""
    set_pg_actor(user_id)


def _require_lawyer_profile(user, *, require_verified: bool = False):
    """
    Validate that the authenticated user is a lawyer with a LawyerProfile.
    Returns (lawyer_profile, error_response).
    """
    if getattr(user, 'role', None) != UserRole.LAWYER:
        return None, Response(
            {'detail': 'Only lawyers can manage availability slots.'},
            status=status.HTTP_403_FORBIDDEN,
        )
    lawyer = LawyerProfile.objects.filter(user_id=user.id).first()
    if lawyer is None:
        return None, Response(
            {'detail': 'Lawyer profile not found.'},
            status=status.HTTP_403_FORBIDDEN,
        )
    if require_verified and lawyer.verification_status != VerificationStatus.APPROVED:
        return None, Response(
            {'detail': 'Only verified lawyers can create availability slots.'},
            status=status.HTTP_403_FORBIDDEN,
        )
    return lawyer, None


def _is_overlap_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    return (
        'exclusion' in msg
        or 'conflict' in msg
        or 'overlap' in msg
        or 'tstzrange' in msg
        or 'lawyer_availability_slots_lawyer_id_tstzrange_excl' in msg
        or getattr(getattr(exc, '__cause__', None), 'pgcode', None) == '23P01'
    )


class LawyerMySlotsView(APIView):
    """
    GET  /api/v1/lawyers/me/slots/ - list logged-in lawyer's slots (future first)
    POST /api/v1/lawyers/me/slots/ - create one slot (verified lawyers only)
    """
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, *args, **kwargs):
        lawyer, err = _require_lawyer_profile(request.user, require_verified=False)
        if err is not None:
            return err

        now = timezone.now()
        qs = (
            AvailabilitySlot.objects.filter(lawyer_id=lawyer.user_id)
            .annotate(
                _is_past=Case(
                    When(starts_at__gte=now, then=Value(0)),
                    default=Value(1),
                    output_field=IntegerField(),
                )
            )
            .order_by('_is_past', 'starts_at')
        )
        return Response(AvailabilitySlotSerializer(qs, many=True).data, status=status.HTTP_200_OK)

    def post(self, request, *args, **kwargs):
        lawyer, err = _require_lawyer_profile(request.user, require_verified=True)
        if err is not None:
            return err

        serializer = AvailabilitySlotCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        starts_at = data['starts_at']
        ends_at = data['ends_at']
        formats_csv = ','.join(data['formats'])

        try:
            with transaction.atomic():
                # Defensive overlap check for non-PostgreSQL backends; PG enforces via GiST exclusion constraint.
                if connection.vendor != 'postgresql' and AvailabilitySlot.objects.filter(
                    lawyer_id=lawyer.user_id,
                    starts_at__lt=ends_at,
                    ends_at__gt=starts_at,
                ).exists():
                    return Response(
                        {'detail': 'This slot overlaps with an existing availability slot.'},
                        status=status.HTTP_400_BAD_REQUEST,
                    )

                slot = AvailabilitySlot.objects.create(
                    lawyer=lawyer,
                    starts_at=starts_at,
                    ends_at=ends_at,
                    formats=formats_csv,
                    is_booked=False,
                )
        except IntegrityError as exc:
            if _is_overlap_error(exc):
                return Response(
                    {'detail': 'This slot overlaps with an existing availability slot.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            return Response(
                {'detail': 'Slot could not be created due to a constraint violation.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response(AvailabilitySlotSerializer(slot).data, status=status.HTTP_201_CREATED)


class LawyerMyWeeklySlotsView(APIView):
    """
    POST /api/v1/lawyers/me/slots/weekly/

    Expand a weekly pattern (weekdays, start_time, end_time, slot_minutes,
    from_date, to_date, formats) into dated slots in Asia/Dhaka.
    Verified lawyers only; rolls back all-or-nothing on overlap (400).
    """
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, *args, **kwargs):
        lawyer, err = _require_lawyer_profile(request.user, require_verified=True)
        if err is not None:
            return err

        serializer = WeeklySlotPatternSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        windows = data['_slot_windows']
        formats_csv = ','.join(data['formats'])

        created = []
        try:
            with transaction.atomic():
                for starts_at, ends_at in windows:
                    if connection.vendor != 'postgresql' and AvailabilitySlot.objects.filter(
                        lawyer_id=lawyer.user_id,
                        starts_at__lt=ends_at,
                        ends_at__gt=starts_at,
                    ).exists():
                        return Response(
                            {'detail': 'One or more generated slots overlap with an existing availability slot.'},
                            status=status.HTTP_400_BAD_REQUEST,
                        )
                    slot = AvailabilitySlot.objects.create(
                        lawyer=lawyer,
                        starts_at=starts_at,
                        ends_at=ends_at,
                        formats=formats_csv,
                        is_booked=False,
                    )
                    created.append(slot)
        except IntegrityError as exc:
            if _is_overlap_error(exc):
                return Response(
                    {'detail': 'One or more generated slots overlap with an existing availability slot.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            return Response(
                {'detail': 'Slots could not be created due to a constraint violation.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response(
            {
                'count': len(created),
                'results': AvailabilitySlotSerializer(created, many=True).data,
            },
            status=status.HTTP_201_CREATED,
        )


class LawyerMySlotDetailView(APIView):
    """
    DELETE /api/v1/lawyers/me/slots/<slot_id>/

    Delete one of the logged-in lawyer's unbooked slots (204).
    Booked slots return 400; another lawyer's slot returns 404.
    """
    permission_classes = [permissions.IsAuthenticated]

    def delete(self, request, slot_id, *args, **kwargs):
        lawyer, err = _require_lawyer_profile(request.user, require_verified=False)
        if err is not None:
            return err

        with transaction.atomic():
            slot = (
                AvailabilitySlot.objects.select_for_update()
                .filter(id=slot_id, lawyer_id=lawyer.user_id)
                .first()
            )
            if slot is None:
                return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)

            has_active_booking = (
                Appointment.objects.filter(slot_id=slot.id)
                .exclude(status__in=INACTIVE_SLOT_STATUSES)
                .exists()
            )
            if slot.is_booked or has_active_booking:
                return Response(
                    {'detail': 'Booked slots cannot be deleted.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            slot.delete()

        return Response(status=status.HTTP_204_NO_CONTENT)


class LawyerOpenSlotsView(APIView):
    """
    GET /api/v1/lawyers/<lawyer_id>/slots/

    Returns unbooked future availability slots for an approved lawyer,
    earliest first. Supports optional ?from= and ?to= ISO-8601 datetime filters.
    """
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, lawyer_id, *args, **kwargs):
        lawyer = get_object_or_404(LawyerProfile, user_id=lawyer_id)

        user = request.user
        is_owner = user.id == lawyer.user_id
        if lawyer.verification_status != VerificationStatus.APPROVED and not (_is_admin(user) or is_owner):
            return Response(
                {'detail': 'Not found.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        now = timezone.now()
        window_start = now
        window_end = None

        from_param = request.query_params.get('from')
        if from_param:
            parsed = parse_datetime(from_param)
            if parsed is None:
                return Response(
                    {'from': ['Enter a valid ISO-8601 date-time.']},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if timezone.is_naive(parsed):
                parsed = timezone.make_aware(parsed)
            # Never expose slots already in the past.
            window_start = max(parsed, now)

        to_param = request.query_params.get('to')
        if to_param:
            parsed = parse_datetime(to_param)
            if parsed is None:
                return Response(
                    {'to': ['Enter a valid ISO-8601 date-time.']},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if timezone.is_naive(parsed):
                parsed = timezone.make_aware(parsed)
            if parsed < window_start:
                return Response(
                    {'to': ['End of window must not be earlier than start.']},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            window_end = parsed

        qs = AvailabilitySlot.objects.filter(
            lawyer_id=lawyer.user_id,
            is_booked=False,
            starts_at__gt=window_start,
        )
        if window_end is not None:
            qs = qs.filter(starts_at__lte=window_end)

        # Also exclude any slot with an active appointment row (defensive against stale flags).
        qs = qs.exclude(
            Q(appointments__isnull=False)
            & ~Q(appointments__status__in=INACTIVE_SLOT_STATUSES)
        ).distinct().order_by('starts_at')

        serializer = AvailabilitySlotSerializer(qs, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)


class AppointmentListCreateView(APIView):
    """
    GET  /api/v1/appointments/ - paginated list of caller's own appointments
    POST /api/v1/appointments/ - reserve an open slot (client only; 409 if taken)
    """
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, *args, **kwargs):
        queryset = _appointments_queryset_for_user(request.user)

        status_param = request.query_params.get('status')
        if status_param:
            if status_param not in AppointmentStatus.values:
                return Response(
                    {'status': [f"Invalid status. Must be one of: {', '.join(AppointmentStatus.values)}."]},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            queryset = queryset.filter(status=status_param)

        queryset = queryset.order_by('-scheduled_start')

        paginator = PageNumberPagination()
        page = paginator.paginate_queryset(queryset, request, view=self)
        serializer = AppointmentSerializer(page, many=True)
        return paginator.get_paginated_response(serializer.data)

    def post(self, request, *args, **kwargs):
        user = request.user
        if getattr(user, 'role', None) != UserRole.CLIENT:
            return Response(
                {'detail': 'Only clients can book appointments.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        client_profile = ClientProfile.objects.filter(user_id=user.id).first()
        if client_profile is None:
            return Response(
                {'detail': 'Client profile not found.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        serializer = AppointmentCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        lawyer_id = data['lawyer_id']
        slot_id = data['slot_id']
        chosen_format = data['format']

        # Free any overdue unpaid holds first (outside the slot lock to avoid cross-table deadlocks).
        release_expired_holds()

        try:
            with transaction.atomic():
                lawyer = LawyerProfile.objects.filter(user_id=lawyer_id).first()
                if lawyer is None:
                    return Response(
                        {'detail': 'Lawyer not found.'},
                        status=status.HTTP_404_NOT_FOUND,
                    )
                if lawyer.verification_status != VerificationStatus.APPROVED:
                    return Response(
                        {'detail': 'This lawyer is not verified and cannot be booked.'},
                        status=status.HTTP_400_BAD_REQUEST,
                    )

                slot = (
                    AvailabilitySlot.objects.select_for_update()
                    .filter(id=slot_id)
                    .first()
                )
                if slot is None:
                    return Response(
                        {'detail': 'Availability slot not found.'},
                        status=status.HTTP_404_NOT_FOUND,
                    )
                if slot.lawyer_id != lawyer.user_id:
                    return Response(
                        {'slot_id': ['This slot does not belong to the selected lawyer.']},
                        status=status.HTTP_400_BAD_REQUEST,
                    )

                if slot.starts_at <= timezone.now():
                    return Response(
                        {'slot_id': ['This slot is in the past and cannot be booked.']},
                        status=status.HTTP_400_BAD_REQUEST,
                    )

                active_booking_exists = (
                    Appointment.objects.filter(slot_id=slot.id)
                    .exclude(status__in=INACTIVE_SLOT_STATUSES)
                    .exists()
                )
                if slot.is_booked or active_booking_exists:
                    return Response(
                        {'detail': 'This slot is no longer available.'},
                        status=status.HTTP_409_CONFLICT,
                    )

                allowed_formats = slot.get_formats_list()
                if allowed_formats and chosen_format not in allowed_formats:
                    return Response(
                        {'format': ['Selected format is not available for this slot.']},
                        status=status.HTTP_400_BAD_REQUEST,
                    )

                # Server-controlled fee and initial status (never taken from request body).
                is_free = bool(lawyer.offers_free_session or lawyer.consultation_fee == 0)
                initial_status = initial_status_for_booking(is_free=is_free)
                if is_free:
                    fee_amount = Decimal('0.00')
                    hold_expires_at = None
                else:
                    hold_minutes = int(getattr(settings, 'APPOINTMENT_HOLD_MINUTES', DEFAULT_HOLD_MINUTES))
                    fee_amount = lawyer.consultation_fee
                    hold_expires_at = timezone.now() + timedelta(minutes=hold_minutes)

                _set_pg_actor(user.id)

                appointment = Appointment.objects.create(
                    client=client_profile,
                    lawyer=lawyer,
                    slot=slot,
                    case_id=data.get('case_id'),
                    practice_area_id=data.get('practice_area_id'),
                    format=chosen_format,
                    status=initial_status,
                    scheduled_start=slot.starts_at,
                    scheduled_end=slot.ends_at,
                    issue_summary=data.get('issue_summary') or None,
                    fee_amount=fee_amount,
                    is_sos=False,
                    ai_recommended=False,
                    hold_expires_at=hold_expires_at,
                )

                # Keep slot flag in sync even on backends without DB triggers (PostgreSQL trigger also does this).
                if not slot.is_booked:
                    slot.is_booked = True
                    slot.save(update_fields=['is_booked'])

                # Re-fetch so PostgreSQL-generated column (is_free) and triggers are populated.
                appointment.refresh_from_db()
        except IntegrityError as exc:
            err_text = str(exc).lower()
            if 'uq_appt_active_slot' in err_text or 'slot' in err_text:
                return Response(
                    {'detail': 'This slot is no longer available.'},
                    status=status.HTTP_409_CONFLICT,
                )
            if 'not verified' in err_text or 'chk_lawyer_approved' in err_text:
                return Response(
                    {'detail': 'This lawyer is not verified and cannot be booked.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if 'case_id' in err_text:
                return Response(
                    {'case_id': ['Referenced case does not exist.']},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            return Response(
                {'detail': 'Appointment could not be created due to a data conflict.'},
                status=status.HTTP_409_CONFLICT,
            )

        return Response(
            AppointmentSerializer(appointment).data,
            status=status.HTTP_201_CREATED,
        )


class AppointmentDetailView(APIView):
    """
    GET /api/v1/appointments/<pk>/

    Returns the appointment if the caller is its client, its lawyer, or an admin.
    Anyone else receives 404 Not Found.
    """
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, pk, *args, **kwargs):
        queryset = _appointments_queryset_for_user(request.user)
        appointment = get_object_or_404(queryset, pk=pk)
        return Response(AppointmentSerializer(appointment).data, status=status.HTTP_200_OK)


# ---------------------------------------------------------------------------
# Lawyer Booking Actions (SYS-29, SRS FR-13)
# ---------------------------------------------------------------------------

def _has_succeeded_payment(appointment: Appointment) -> bool:
    """Return True if the appointment has a succeeded payment row in PostgreSQL."""
    if connection.vendor == 'postgresql':
        with connection.cursor() as cur:
            cur.execute(
                "SELECT 1 FROM payments WHERE appointment_id = %s AND status = 'succeeded' LIMIT 1",
                [str(appointment.id)],
            )
            return cur.fetchone() is not None
    return False


class LawyerMyAppointmentsView(APIView):
    """
    GET /api/v1/lawyers/me/appointments/

    Returns the logged-in lawyer's incoming booking requests and upcoming/past
    appointments, prioritizing actionable requests (`awaiting_lawyer`, `rescheduled`).
    """
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, *args, **kwargs):
        lawyer, err = _require_lawyer_profile(request.user, require_verified=False)
        if err is not None:
            return err

        qs = Appointment.objects.select_related(
            'client__user', 'lawyer', 'slot', 'proposed_slot', 'practice_area'
        ).filter(lawyer_id=lawyer.user_id)

        status_param = request.query_params.get('status')
        if status_param:
            if status_param not in AppointmentStatus.values:
                return Response(
                    {'status': [f"Invalid status. Must be one of: {', '.join(AppointmentStatus.values)}."]},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            qs = qs.filter(status=status_param)

        qs = qs.annotate(
            _priority=Case(
                When(status=AppointmentStatus.AWAITING_LAWYER, then=Value(0)),
                When(status=AppointmentStatus.RESCHEDULED, then=Value(1)),
                When(status=AppointmentStatus.CONFIRMED, then=Value(2)),
                default=Value(3),
                output_field=IntegerField(),
            )
        ).order_by('_priority', 'scheduled_start')

        paginator = PageNumberPagination()
        page = paginator.paginate_queryset(qs, request, view=self)
        return paginator.get_paginated_response(LawyerAppointmentSerializer(page, many=True).data)


class AcceptAppointmentView(APIView):
    """
    POST /api/v1/appointments/<pk>/accept/

    Lawyer accepts an `awaiting_lawyer` booking -> `confirmed`.
    """
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk, *args, **kwargs):
        lawyer, err = _require_lawyer_profile(request.user, require_verified=False)
        if err is not None:
            return err

        with transaction.atomic():
            appointment = (
                Appointment.objects.select_for_update()
                .filter(pk=pk, lawyer_id=lawyer.user_id)
                .first()
            )
            if appointment is None:
                return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)

            transition(
                appointment,
                AppointmentStatus.CONFIRMED,
                request.user,
                note='Lawyer accepted booking.',
            )
            appointment.refresh_from_db()

        return Response(AppointmentSerializer(appointment).data, status=status.HTTP_200_OK)


class DeclineAppointmentView(APIView):
    """
    POST /api/v1/appointments/<pk>/decline/

    Body: { "reason": "..." }
    Transitions `awaiting_lawyer` -> `declined` (freeing the slot via DB trigger).
    If the appointment was paid (succeeded payment or fee_amount > 0), also
    transitions `declined` -> `refunded` to mark it for refund handling by payments.
    """
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk, *args, **kwargs):
        lawyer, err = _require_lawyer_profile(request.user, require_verified=False)
        if err is not None:
            return err

        serializer = AppointmentDeclineSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        reason = serializer.validated_data['reason'].strip()

        with transaction.atomic():
            appointment = (
                Appointment.objects.select_for_update()
                .filter(pk=pk, lawyer_id=lawyer.user_id)
                .first()
            )
            if appointment is None:
                return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)

            was_paid = _has_succeeded_payment(appointment) or (
                appointment.fee_amount is not None and appointment.fee_amount > 0
            )
            old_slot_id = appointment.slot_id

            transition(
                appointment,
                AppointmentStatus.DECLINED,
                request.user,
                note=reason,
                extra_fields={
                    'cancel_reason': reason,
                    'cancelled_by': request.user,
                },
            )

            if was_paid:
                transition(
                    appointment,
                    AppointmentStatus.REFUNDED,
                    SYSTEM_ACTOR,
                    note='Marked for refund after lawyer decline (gateway refund handled by payments module).',
                )

            if connection.vendor != 'postgresql' and old_slot_id is not None:
                AvailabilitySlot.objects.filter(id=old_slot_id).update(is_booked=False)

            appointment.refresh_from_db()

        return Response(AppointmentSerializer(appointment).data, status=status.HTTP_200_OK)


class RescheduleAppointmentView(APIView):
    """
    POST /api/v1/appointments/<pk>/reschedule/

    Body: { "proposed_slot_id": "<uuid>" }
    Lawyer proposes one of their own free future slots -> `rescheduled`.
    """
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk, *args, **kwargs):
        lawyer, err = _require_lawyer_profile(request.user, require_verified=False)
        if err is not None:
            return err

        serializer = AppointmentRescheduleSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        proposed_slot_id = serializer.validated_data['proposed_slot_id']

        with transaction.atomic():
            appointment = (
                Appointment.objects.select_for_update()
                .filter(pk=pk, lawyer_id=lawyer.user_id)
                .first()
            )
            if appointment is None:
                return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)

            if AppointmentStatus.RESCHEDULED not in TRANSITIONS.get(appointment.status, {}):
                raise InvalidTransitionError(
                    f"Cannot transition appointment from '{appointment.status}' to 'rescheduled'."
                )

            proposed_slot = (
                AvailabilitySlot.objects.select_for_update()
                .filter(id=proposed_slot_id)
                .first()
            )
            if proposed_slot is None:
                return Response(
                    {'proposed_slot_id': ['Proposed availability slot not found.']},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if proposed_slot.lawyer_id != lawyer.user_id:
                return Response(
                    {'proposed_slot_id': ['Proposed slot must belong to you.']},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if proposed_slot.starts_at <= timezone.now():
                return Response(
                    {'proposed_slot_id': ['Proposed slot must be in the future.']},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if proposed_slot.id == appointment.slot_id:
                return Response(
                    {'proposed_slot_id': ['Proposed slot must be different from the current slot.']},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            active_on_proposed = (
                Appointment.objects.filter(slot_id=proposed_slot.id)
                .exclude(status__in=INACTIVE_SLOT_STATUSES)
                .exists()
            )
            if proposed_slot.is_booked or active_on_proposed:
                return Response(
                    {'proposed_slot_id': ['Proposed slot is already booked.']},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            transition(
                appointment,
                AppointmentStatus.RESCHEDULED,
                request.user,
                note=f'Proposed reschedule to slot {proposed_slot.id}.',
                extra_fields={'proposed_slot': proposed_slot},
            )
            appointment.refresh_from_db()

        return Response(AppointmentSerializer(appointment).data, status=status.HTTP_200_OK)


class AcceptRescheduleView(APIView):
    """
    POST /api/v1/appointments/<pk>/reschedule/accept/

    Client accepts the lawyer's proposed slot: moves `proposed_slot_id` to `slot_id`
    (old slot freed, new slot booked via `trg_appt_slot_sync`) and transitions
    `rescheduled` -> `confirmed`.
    """
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk, *args, **kwargs):
        user = request.user
        if getattr(user, 'role', None) != UserRole.CLIENT:
            return Response(
                {'detail': 'Only clients can accept a rescheduled slot.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        try:
            with transaction.atomic():
                appointment = (
                    Appointment.objects.select_for_update()
                    .filter(pk=pk, client_id=user.id)
                    .first()
                )
                if appointment is None:
                    return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)

                if AppointmentStatus.CONFIRMED not in TRANSITIONS.get(appointment.status, {}):
                    raise InvalidTransitionError(
                        f"Cannot transition appointment from '{appointment.status}' to 'confirmed'."
                    )
                if appointment.proposed_slot_id is None:
                    return Response(
                        {'detail': 'No proposed reschedule slot is set for this appointment.'},
                        status=status.HTTP_400_BAD_REQUEST,
                    )

                old_slot_id = appointment.slot_id
                new_slot = (
                    AvailabilitySlot.objects.select_for_update()
                    .filter(id=appointment.proposed_slot_id)
                    .first()
                )
                if new_slot is None:
                    return Response(
                        {'detail': 'Proposed slot no longer exists.'},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                if new_slot.starts_at <= timezone.now():
                    return Response(
                        {'detail': 'Proposed slot is in the past.'},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                taken = (
                    Appointment.objects.filter(slot_id=new_slot.id)
                    .exclude(id=appointment.id)
                    .exclude(status__in=INACTIVE_SLOT_STATUSES)
                    .exists()
                )
                if new_slot.is_booked or taken:
                    return Response(
                        {'detail': 'Proposed slot is no longer available.'},
                        status=status.HTTP_409_CONFLICT,
                    )

                transition(
                    appointment,
                    AppointmentStatus.CONFIRMED,
                    user,
                    note='Client accepted proposed reschedule slot.',
                    extra_fields={
                        'slot': new_slot,
                        'proposed_slot': None,
                        'scheduled_start': new_slot.starts_at,
                        'scheduled_end': new_slot.ends_at,
                    },
                )

                if connection.vendor != 'postgresql':
                    if old_slot_id is not None:
                        AvailabilitySlot.objects.filter(id=old_slot_id).update(is_booked=False)
                    AvailabilitySlot.objects.filter(id=new_slot.id).update(is_booked=True)

                appointment.refresh_from_db()
        except IntegrityError:
            return Response(
                {'detail': 'Proposed slot is no longer available.'},
                status=status.HTTP_409_CONFLICT,
            )

        return Response(AppointmentSerializer(appointment).data, status=status.HTTP_200_OK)
