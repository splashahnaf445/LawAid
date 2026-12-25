"""
Appointment state machine (SYS-30, SRS 7.7).

Enforces the exact 15-value `lawaid.appointment_status` lifecycle from db/schema.sql:
  slot_reserved, payment_pending, awaiting_lawyer, rescheduled, confirmed,
  in_progress, completed, disputed, payment_released, reviewed, closed,
  cancelled, declined, expired, refunded.

All Python-side status changes go through `transition()`, which:
  1. Verifies the transition is legal in `TRANSITIONS`.
  2. Verifies the actor's role (and appointment ownership for client/lawyer).
  3. Sets transaction-local `lawaid.user_id` on PostgreSQL so the DB trigger
     `trg_appt_status_log` records `changed_by` in `appointment_status_history`.
  4. Saves the appointment (and records `note` on the latest history entry).
"""
from typing import Iterable, Optional

from django.db import connection, transaction
from rest_framework import status
from rest_framework.exceptions import APIException

from accounts.models import UserRole
from .models import Appointment, AppointmentStatus, AppointmentStatusHistory

SYSTEM_ACTOR = 'system'


class InvalidTransitionError(APIException):
    """Raised when a requested status transition is illegal (HTTP 409)."""
    status_code = status.HTTP_409_CONFLICT
    default_detail = 'This action is not allowed in the appointment\'s current status.'
    default_code = 'invalid_transition'


class TransitionPermissionError(APIException):
    """Raised when the actor's role or ownership forbids a transition (HTTP 403)."""
    status_code = status.HTTP_403_FORBIDDEN
    default_detail = 'You do not have permission to perform this status transition.'
    default_code = 'transition_forbidden'


# Allowed transition table: from_status -> {to_status: frozenset(allowed_roles)}.
# Roles: 'client', 'lawyer', 'admin', 'system'.
TRANSITIONS: dict[str, dict[str, frozenset[str]]] = {
    AppointmentStatus.SLOT_RESERVED: {
        AppointmentStatus.PAYMENT_PENDING: frozenset({'client', 'system'}),
        AppointmentStatus.EXPIRED: frozenset({'system'}),
        AppointmentStatus.CANCELLED: frozenset({'client', 'admin'}),
    },
    AppointmentStatus.PAYMENT_PENDING: {
        AppointmentStatus.AWAITING_LAWYER: frozenset({'system', 'admin'}),
        AppointmentStatus.EXPIRED: frozenset({'system'}),
        AppointmentStatus.CANCELLED: frozenset({'client', 'admin'}),
    },
    AppointmentStatus.AWAITING_LAWYER: {
        AppointmentStatus.CONFIRMED: frozenset({'lawyer'}),
        AppointmentStatus.DECLINED: frozenset({'lawyer'}),
        AppointmentStatus.RESCHEDULED: frozenset({'lawyer'}),
        AppointmentStatus.CANCELLED: frozenset({'client', 'lawyer', 'admin'}),
    },
    AppointmentStatus.RESCHEDULED: {
        AppointmentStatus.CONFIRMED: frozenset({'client'}),
        AppointmentStatus.CANCELLED: frozenset({'client', 'lawyer', 'admin'}),
    },
    AppointmentStatus.CONFIRMED: {
        AppointmentStatus.IN_PROGRESS: frozenset({'lawyer', 'system'}),
        AppointmentStatus.CANCELLED: frozenset({'client', 'lawyer', 'admin'}),
        AppointmentStatus.RESCHEDULED: frozenset({'lawyer'}),
    },
    AppointmentStatus.IN_PROGRESS: {
        AppointmentStatus.COMPLETED: frozenset({'lawyer', 'system'}),
    },
    AppointmentStatus.COMPLETED: {
        AppointmentStatus.PAYMENT_RELEASED: frozenset({'client', 'admin', 'system'}),
        AppointmentStatus.DISPUTED: frozenset({'client', 'admin'}),
    },
    AppointmentStatus.DISPUTED: {
        AppointmentStatus.PAYMENT_RELEASED: frozenset({'admin', 'system'}),
        AppointmentStatus.REFUNDED: frozenset({'admin', 'system'}),
    },
    AppointmentStatus.PAYMENT_RELEASED: {
        AppointmentStatus.REVIEWED: frozenset({'client', 'system'}),
        AppointmentStatus.CLOSED: frozenset({'admin', 'system'}),
    },
    AppointmentStatus.REVIEWED: {
        AppointmentStatus.CLOSED: frozenset({'admin', 'system'}),
    },
    AppointmentStatus.CANCELLED: {
        AppointmentStatus.REFUNDED: frozenset({'admin', 'system'}),
    },
    AppointmentStatus.DECLINED: {
        AppointmentStatus.REFUNDED: frozenset({'admin', 'system'}),
    },
    # Terminal states
    AppointmentStatus.EXPIRED: {},
    AppointmentStatus.REFUNDED: {},
    AppointmentStatus.CLOSED: {},
}


def initial_status_for_booking(*, is_free: bool) -> str:
    """Return the starting appointment status for a new booking request."""
    return AppointmentStatus.AWAITING_LAWYER if is_free else AppointmentStatus.SLOT_RESERVED


def set_pg_actor(user_id) -> None:
    """Set transaction-local `lawaid.user_id` so DB triggers record `changed_by`."""
    if connection.vendor == 'postgresql':
        value = '' if user_id is None else str(user_id)
        with connection.cursor() as cur:
            cur.execute("SELECT set_config('lawaid.user_id', %s, true)", [value])


def _resolve_actor(actor) -> tuple[str, Optional[object]]:
    """Return (role_name, actor_user_or_none)."""
    if actor == SYSTEM_ACTOR:
        return SYSTEM_ACTOR, None
    if actor is None or not getattr(actor, 'is_authenticated', False):
        raise TransitionPermissionError('Authentication is required to change appointment status.')
    if getattr(actor, 'role', None) == UserRole.ADMIN or getattr(actor, 'is_staff', False) or getattr(actor, 'is_superuser', False):
        return UserRole.ADMIN, actor
    role = getattr(actor, 'role', None)
    if role in (UserRole.CLIENT, UserRole.LAWYER):
        return role, actor
    raise TransitionPermissionError('Unknown actor role for appointment status transition.')


def _check_ownership(appointment: Appointment, role: str, actor_user) -> None:
    if role == UserRole.CLIENT and appointment.client_id != actor_user.id:
        raise TransitionPermissionError('Only the booking client may perform this transition.')
    if role == UserRole.LAWYER and appointment.lawyer_id != actor_user.id:
        raise TransitionPermissionError('Only the assigned lawyer may perform this transition.')


def transition(
    appointment: Appointment,
    to_status: str,
    actor,
    note: Optional[str] = None,
    *,
    extra_fields: Optional[dict] = None,
    update_fields: Optional[Iterable[str]] = None,
) -> Appointment:
    """
    Validate and apply a state transition to `appointment`.

    Raises:
        InvalidTransitionError (409): illegal `(from_status, to_status)` transition.
        TransitionPermissionError (403): actor role or ownership not allowed.
    """
    from_status = appointment.status
    allowed_map = TRANSITIONS.get(from_status, {})

    if to_status not in allowed_map:
        raise InvalidTransitionError(
            f"Cannot transition appointment from '{from_status}' to '{to_status}'."
        )

    role, actor_user = _resolve_actor(actor)
    allowed_roles = allowed_map[to_status]
    if role not in allowed_roles:
        raise TransitionPermissionError(
            f"Role '{role}' cannot transition appointment from '{from_status}' to '{to_status}'."
        )

    if actor_user is not None:
        _check_ownership(appointment, role, actor_user)

    fields_to_save = {'status'}
    if extra_fields:
        for key, value in extra_fields.items():
            setattr(appointment, key, value)
            fields_to_save.add(key)
    if update_fields:
        fields_to_save.update(update_fields)

    with transaction.atomic():
        set_pg_actor(actor_user.id if actor_user is not None else None)
        appointment.status = to_status
        appointment.save(update_fields=sorted(fields_to_save))

        if connection.vendor == 'postgresql':
            if note is not None:
                latest = (
                    AppointmentStatusHistory.objects.filter(
                        appointment_id=appointment.id,
                        from_status=from_status,
                        to_status=to_status,
                    )
                    .order_by('-id')
                    .first()
                )
                if latest is not None:
                    latest.note = note
                    latest.save(update_fields=['note'])
        else:
            AppointmentStatusHistory.objects.create(
                appointment=appointment,
                from_status=from_status,
                to_status=to_status,
                changed_by=actor_user,
                note=note,
            )

    return appointment
