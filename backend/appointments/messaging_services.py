"""
Client-lawyer messaging rules (SYS-85).

- One conversation per client-lawyer pair, created with case_id = NULL.
- It becomes available once any appointment between the two has been confirmed, and stays
  available afterwards (e.g. while a confirmed booking is being rescheduled), so nobody
  loses the message history.
- It is created the first time either person opens their conversation list. This also
  covers appointments that were confirmed before this feature existed, and both ways of
  confirming (lawyer accepts / client accepts a new slot) without hooking into either.
"""
from django.db.models import Exists, OuterRef, Q

from .models import Appointment, AppointmentStatus, AppointmentStatusHistory, Conversation

CONFIRMED_OR_LATER = (
    AppointmentStatus.CONFIRMED,
    AppointmentStatus.IN_PROGRESS,
    AppointmentStatus.COMPLETED,
    AppointmentStatus.DISPUTED,
    AppointmentStatus.PAYMENT_RELEASED,
    AppointmentStatus.REVIEWED,
    AppointmentStatus.CLOSED,
)


def _confirmed_appointments():
    """Appointments that are, or once were, confirmed (history comes from trg_appt_status_log)."""
    return Appointment.objects.filter(
        Q(status__in=CONFIRMED_OR_LATER)
        | Exists(
            AppointmentStatusHistory.objects.filter(
                appointment_id=OuterRef('pk'),
                to_status=AppointmentStatus.CONFIRMED,
            )
        )
    )


def conversations_for(user):
    """Conversations the user takes part in. Nobody else, admins included, gets a row."""
    return Conversation.objects.filter(
        Q(client_id=user.id) | Q(lawyer_id=user.id)
    ).filter(
        Exists(
            _confirmed_appointments().filter(
                client_id=OuterRef('client_id'),
                lawyer_id=OuterRef('lawyer_id'),
            )
        )
    )


def open_missing_conversations(user) -> None:
    """Create the conversation for each of the user's confirmed pairs that has none yet."""
    existing = set(
        Conversation.objects.filter(Q(client_id=user.id) | Q(lawyer_id=user.id))
        .values_list('client_id', 'lawyer_id')
    )
    missing = {}
    appointments = (
        _confirmed_appointments()
        .filter(Q(client_id=user.id) | Q(lawyer_id=user.id))
        .order_by('created_at')
        .values_list('client_id', 'lawyer_id', 'id')
    )
    for client_id, lawyer_id, appointment_id in appointments:
        if (client_id, lawyer_id) not in existing:
            missing.setdefault((client_id, lawyer_id), appointment_id)

    if missing:
        # Both people may open the page at the same moment: uq_conv_pair_case keeps one row.
        Conversation.objects.bulk_create(
            [
                Conversation(client_id=client_id, lawyer_id=lawyer_id, appointment_id=appointment_id)
                for (client_id, lawyer_id), appointment_id in missing.items()
            ],
            ignore_conflicts=True,
        )
