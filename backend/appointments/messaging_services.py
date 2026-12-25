"""
Client-lawyer messaging rules (SYS-85, real-time and attachments SYS-32).

- One conversation per client-lawyer pair, created with case_id = NULL.
- It becomes available once any appointment between the two has been confirmed, and stays
  available afterwards (e.g. while a confirmed booking is being rescheduled), so nobody
  loses the message history.
- It is created the first time either person opens their conversation list. This also
  covers appointments that were confirmed before this feature existed, and both ways of
  confirming (lawyer accepts / client accepts a new slot) without hooking into either.
"""
from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.db import connection, transaction
from django.db.models import Exists, OuterRef, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.renderers import JSONRenderer

from . import attachment_storage
from .models import (
    Appointment,
    AppointmentStatus,
    AppointmentStatusHistory,
    Conversation,
    Message,
    MessageType,
)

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


def group_name(conversation_id) -> str:
    """Channel layer group of the sockets that have this conversation open."""
    return f'conversation.{conversation_id}'


def _broadcast(message) -> None:
    from .messaging_serializers import MessageSerializer

    text = JSONRenderer().render({'type': 'message', 'message': MessageSerializer(message).data})
    async_to_sync(get_channel_layer().group_send)(
        group_name(message.conversation_id),
        {'type': 'chat.message', 'text': text.decode()},
    )


def create_message(sender, conversation_id, body=None, upload=None) -> Message:
    """
    Save a message, then push it to the open sockets of the conversation.

    Used by the REST endpoint and by the socket. Raises Http404 for non-participants. The
    push happens only after the commit, and if it fails (e.g. Redis is down) the message
    stays saved: clients still get it with ?after=.
    """
    conversations = conversations_for(sender)
    message = Message(conversation_id=conversation_id, sender=sender, body=body or None)
    if upload is not None:
        get_object_or_404(conversations, pk=conversation_id)
        message.msg_type = MessageType.FILE
        message.attachment_name = upload.name
        message.attachment_url = attachment_storage.reference_for(conversation_id, message.id)
        attachment_storage.save(conversation_id, message.id, upload.read())

    try:
        with transaction.atomic():
            # Sends in one conversation are serialized, so sent_at order equals commit order
            # and a client asking for ?after= can never skip a message.
            conversation = get_object_or_404(conversations.select_for_update(), pk=conversation_id)
            message.sent_at = timezone.now()
            message.save(force_insert=True)
            if connection.vendor != 'postgresql':  # trg_message_touch does this on PostgreSQL
                conversation.last_message_at = message.sent_at
                conversation.save(update_fields=['last_message_at'])
            transaction.on_commit(lambda: _broadcast(message), robust=True)
    except BaseException:
        if upload is not None:
            attachment_storage.delete(conversation_id, message.id)
        raise
    return message
