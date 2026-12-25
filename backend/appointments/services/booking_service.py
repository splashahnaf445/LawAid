"""
SYS-28 shared booking service logic.

This module is the single backend entry point for:
  - listing open future slots for an approved lawyer
  - booking an appointment (double-booking safe)
  - listing appointments scoped by user ownership (upcoming/past, status filter)
  - fetching an appointment with ownership enforcement
  - cancelling an appointment (strictly before scheduled_start)
  - reading immutable status history

NOTE: Future SYS-29 (accept/decline/reschedule) and SYS-30 (complete/history/transitions)
should extend this service layer instead of duplicating booking logic in views.
"""
from datetime import timedelta
from decimal import Decimal

from django.db import IntegrityError, connection, transaction
from django.db.models import Q
from django.utils import timezone

from accounts.models import AccountStatus, ClientProfile, UserRole
from lawyers.models import LawyerProfile, PracticeArea, VerificationStatus
from appointments.db.models import (
    ACTIVE_SLOT_STATUSES,
    FINAL_STATUSES,
    PAST_STATUSES,
    UPCOMING_STATUSES,
    Appointment,
    AppointmentStatus,
    AppointmentStatusHistory,
    ConsultationFormat,
    LawyerAvailabilitySlot,
)
from .exceptions import (
    AppointmentOwnershipError,
    AppointmentStateError,
    CancelAfterStartError,
    InvalidBookingInputError,
    LawyerNotVerifiedError,
    ResourceNotFoundError,
    SlotUnavailableError,
)
from .state_machine import UI_STATUS_GROUPS, can_transition

HOLD_DURATION = timedelta(minutes=15)
DEFAULT_SLOT_WINDOW = timedelta(days=14)


def _set_pg_actor(user_id) -> None:
    """Sets PostgreSQL session variable so db/schema.sql trigger records `changed_by`."""
    if connection.vendor == 'postgresql' and user_id:
        with connection.cursor() as cursor:
            cursor.execute("SELECT set_config('lawaid.user_id', %s, true)", [str(user_id)])


def _is_admin(user) -> bool:
    return bool(
        user
        and user.is_authenticated
        and (
            getattr(user, 'role', None) == UserRole.ADMIN
            or getattr(user, 'is_staff', False)
            or getattr(user, 'is_superuser', False)
        )
    )


def _get_approved_lawyer_or_raise(lawyer_id, for_booking: bool = False) -> LawyerProfile:
    try:
        lawyer = LawyerProfile.objects.select_related('user').get(user_id=lawyer_id)
    except LawyerProfile.DoesNotExist as exc:
        raise ResourceNotFoundError('Lawyer profile not found.') from exc

    is_active = (
        lawyer.user.status == AccountStatus.ACTIVE
        and lawyer.user.deleted_at is None
    )
    if lawyer.verification_status != VerificationStatus.APPROVED or not is_active:
        if for_booking:
            raise LawyerNotVerifiedError(
                'This lawyer is not verified and cannot be booked (SRS FR-3).'
            )
        raise ResourceNotFoundError('Lawyer profile not found.')

    return lawyer


def list_open_slots(lawyer_id, from_dt=None, to_dt=None):
    """
    Returns unbooked future slots for an approved lawyer, earliest first.
    Defaults to window [now, now + 14 days] per docs/api/openapi.yaml.
    """
    lawyer = _get_approved_lawyer_or_raise(lawyer_id, for_booking=False)
    now = timezone.now()

    start_window = from_dt if from_dt is not None else now
    # Never expose past slots as bookable even if caller passes an earlier `from`.
    if start_window < now:
        start_window = now

    end_window = to_dt if to_dt is not None else (now + DEFAULT_SLOT_WINDOW)
    if end_window < start_window:
        raise InvalidBookingInputError('`to` timestamp must be on or after `from`.')

    return (
        LawyerAvailabilitySlot.objects.filter(
            lawyer=lawyer,
            is_booked=False,
            starts_at__gte=start_window,
            starts_at__lte=end_window,
        )
        .exclude(
            appointments__status__in=ACTIVE_SLOT_STATUSES,
        )
        .distinct()
        .order_by('starts_at')
    )


def book_appointment(
    *,
    client_user,
    lawyer_id,
    slot_id,
    fmt: str,
    issue_summary: str = '',
    practice_area_id=None,
    case_id=None,
) -> Appointment:
    """
    Atomically reserves a slot and creates an appointment (SYS-28).

    State rule per docs/api/openapi.yaml:
      - Paid appointment (fee_amount > 0): `slot_reserved` with 15-minute `hold_expires_at`.
      - Free appointment (fee_amount == 0): `awaiting_lawyer` directly.

    Concurrency & double-booking guarantees:
      1. `select_for_update()` locks the target slot row inside `transaction.atomic()`.
      2. Explicit check of `slot.is_booked` and any active appointment referencing the slot.
      3. Partial unique constraint `uq_appt_active_slot` enforced by DB as final guard.
    """
    if getattr(client_user, 'role', None) != UserRole.CLIENT:
        raise AppointmentOwnershipError('Only client accounts can book appointments.')

    client_profile = ClientProfile.objects.filter(user=client_user).first()
    if client_profile is None:
        raise InvalidBookingInputError('Client profile is missing for this account.')

    lawyer = _get_approved_lawyer_or_raise(lawyer_id, for_booking=True)

    valid_formats = {choice for choice, _ in ConsultationFormat.choices}
    if fmt not in valid_formats:
        raise InvalidBookingInputError(
            f"Invalid format '{fmt}'. Allowed values: {', '.join(sorted(valid_formats))}."
        )

    practice_area = None
    if practice_area_id is not None:
        try:
            practice_area = PracticeArea.objects.get(pk=practice_area_id)
        except PracticeArea.DoesNotExist as exc:
            raise InvalidBookingInputError('Selected practice area does not exist.') from exc

    now = timezone.now()

    try:
        with transaction.atomic():
            _set_pg_actor(client_user.id)

            try:
                slot = LawyerAvailabilitySlot.objects.select_for_update().get(pk=slot_id)
            except LawyerAvailabilitySlot.DoesNotExist as exc:
                raise ResourceNotFoundError('Availability slot not found.') from exc

            if slot.lawyer_id != lawyer.user_id:
                raise InvalidBookingInputError('Selected slot does not belong to this lawyer.')

            if slot.starts_at <= now:
                raise SlotUnavailableError('Cannot book a slot that has already started.')

            allowed_slot_formats = slot.format_list
            if allowed_slot_formats and fmt not in allowed_slot_formats:
                raise InvalidBookingInputError(
                    f"Format '{fmt}' is not available for this slot. "
                    f"Available: {', '.join(allowed_slot_formats)}."
                )

            already_taken = slot.is_booked or Appointment.objects.filter(
                slot=slot,
                status__in=ACTIVE_SLOT_STATUSES,
            ).exists()
            if already_taken:
                raise SlotUnavailableError('This slot is no longer available.')

            fee_amount = (
                Decimal('0.00')
                if lawyer.offers_free_session and (lawyer.consultation_fee or Decimal('0.00')) == Decimal('0.00')
                else (lawyer.consultation_fee or Decimal('0.00'))
            )
            if fee_amount == Decimal('0.00'):
                initial_status = AppointmentStatus.AWAITING_LAWYER
                hold_expires_at = None
            else:
                initial_status = AppointmentStatus.SLOT_RESERVED
                hold_expires_at = now + HOLD_DURATION

            appointment = Appointment.objects.create(
                client=client_profile,
                lawyer=lawyer,
                slot=slot,
                practice_area=practice_area,
                case_id=case_id,
                format=fmt,
                status=initial_status,
                scheduled_start=slot.starts_at,
                scheduled_end=slot.ends_at,
                issue_summary=(issue_summary or '').strip() or None,
                fee_amount=fee_amount,
                hold_expires_at=hold_expires_at,
            )

            # PostgreSQL triggers handle slot sync & history logging automatically.
            # On SQLite (local/test fallback), mirror both invariants inside the same transaction.
            if connection.vendor != 'postgresql':
                slot.is_booked = True
                slot.save(update_fields=['is_booked'])
                AppointmentStatusHistory.objects.create(
                    appointment=appointment,
                    from_status=None,
                    to_status=initial_status,
                    changed_by=client_user,
                    note='Appointment created.',
                )
    except IntegrityError as exc:
        raise SlotUnavailableError('This slot is no longer available.') from exc

    return (
        Appointment.objects.select_related('client__user', 'lawyer__user', 'slot', 'practice_area')
        .get(pk=appointment.pk)
    )


def list_appointments_for_user(user, status_filter: str | None = None, tab: str | None = None):
    """
    Lists appointments visible to `user`:
      - client: own bookings only
      - lawyer: bookings with them only
      - admin : all bookings
    Supports `status_filter` (exact enum or UI badge group) and `tab` ('upcoming'|'past').
    Newest `scheduled_start` first per docs/api/openapi.yaml.
    """
    qs = Appointment.objects.select_related('client__user', 'lawyer__user', 'slot', 'practice_area')

    if _is_admin(user):
        pass
    elif getattr(user, 'role', None) == UserRole.CLIENT:
        qs = qs.filter(client__user_id=user.id)
    elif getattr(user, 'role', None) == UserRole.LAWYER:
        qs = qs.filter(lawyer__user_id=user.id)
    else:
        return qs.none()

    if status_filter:
        normalized = status_filter.strip().lower()
        valid_statuses = {choice for choice, _ in AppointmentStatus.choices}
        if normalized in valid_statuses:
            qs = qs.filter(status=normalized)
        elif normalized in UI_STATUS_GROUPS:
            qs = qs.filter(status__in=UI_STATUS_GROUPS[normalized])
        else:
            raise InvalidBookingInputError(f"Unknown status filter '{status_filter}'.")

    if tab:
        normalized_tab = tab.strip().lower()
        now = timezone.now()
        if normalized_tab == 'upcoming':
            qs = qs.filter(status__in=UPCOMING_STATUSES, scheduled_end__gte=now)
        elif normalized_tab == 'past':
            qs = qs.filter(Q(status__in=PAST_STATUSES) | Q(scheduled_end__lt=now))
        else:
            raise InvalidBookingInputError("`tab` must be either 'upcoming' or 'past'.")

    return qs.order_by('-scheduled_start', '-created_at')


def get_appointment_for_user(user, appointment_id) -> Appointment:
    """Fetches a single appointment if the user is its client, its lawyer, or an admin."""
    try:
        appointment = Appointment.objects.select_related(
            'client__user', 'lawyer__user', 'slot', 'practice_area', 'cancelled_by'
        ).get(pk=appointment_id)
    except Appointment.DoesNotExist as exc:
        raise ResourceNotFoundError('Appointment not found.') from exc

    is_participant = user.id in (appointment.client.user_id, appointment.lawyer.user_id)
    if not (is_participant or _is_admin(user)):
        raise AppointmentOwnershipError('You do not have permission to access this appointment.')

    return appointment


def cancel_appointment(user, appointment_id, reason: str) -> Appointment:
    """
    Cancels an appointment per docs/api/openapi.yaml (SYS-30) and ticket acceptance criteria:
      - Only the appointment's client or lawyer may cancel.
      - Must be in a non-final state allowing transition to `cancelled`.
      - Strictly BEFORE `scheduled_start`.
      - Releases the booked slot so another client may book it.
    """
    clean_reason = (reason or '').strip()
    if len(clean_reason) < 5:
        raise InvalidBookingInputError('Cancellation reason must be at least 5 characters.')

    now = timezone.now()

    with transaction.atomic():
        _set_pg_actor(user.id)

        try:
            appointment = (
                Appointment.objects.select_for_update(of=('self',))
                .select_related('client__user', 'lawyer__user')
                .get(pk=appointment_id)
            )
        except Appointment.DoesNotExist as exc:
            raise ResourceNotFoundError('Appointment not found.') from exc

        is_participant = user.id in (appointment.client.user_id, appointment.lawyer.user_id)
        if not is_participant:
            raise AppointmentOwnershipError('Only the appointment client or lawyer can cancel it.')

        if appointment.status in FINAL_STATUSES or not can_transition(
            appointment.status, AppointmentStatus.CANCELLED
        ):
            raise AppointmentStateError(
                f"Cannot cancel an appointment with status '{appointment.status}'."
            )

        if now >= appointment.scheduled_start:
            raise CancelAfterStartError(
                'Appointments can only be cancelled before their scheduled start time.'
            )

        previous_status = appointment.status
        appointment.status = AppointmentStatus.CANCELLED
        appointment.cancelled_by = user
        appointment.cancel_reason = clean_reason
        appointment.save(update_fields=['status', 'cancelled_by', 'cancel_reason', 'updated_at'])

        # Mirror PostgreSQL triggers on SQLite (local/test mode).
        if connection.vendor != 'postgresql':
            if appointment.slot_id:
                still_booked = Appointment.objects.filter(
                    slot_id=appointment.slot_id,
                    status__in=ACTIVE_SLOT_STATUSES,
                ).exists()
                LawyerAvailabilitySlot.objects.filter(pk=appointment.slot_id).update(
                    is_booked=still_booked
                )
            AppointmentStatusHistory.objects.create(
                appointment=appointment,
                from_status=previous_status,
                to_status=AppointmentStatus.CANCELLED,
                changed_by=user,
                note=clean_reason,
            )

    return (
        Appointment.objects.select_related('client__user', 'lawyer__user', 'slot', 'practice_area', 'cancelled_by')
        .get(pk=appointment.pk)
    )


def get_appointment_history(user, appointment_id):
    """Returns immutable status history oldest first (FR-37) after verifying ownership."""
    appointment = get_appointment_for_user(user, appointment_id)
    return AppointmentStatusHistory.objects.filter(appointment=appointment).select_related(
        'changed_by'
    ).order_by('changed_at', 'id')
