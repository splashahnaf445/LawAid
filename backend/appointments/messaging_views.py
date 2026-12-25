"""
Client-lawyer messaging views (SYS-85). The pages poll these endpoints; real-time
delivery is SYS-32.

  GET  /api/v1/conversations/                - my conversations, newest first
  GET  /api/v1/conversations/<pk>/messages/  - messages, oldest first; ?after= for new ones only
  POST /api/v1/conversations/<pk>/messages/  - send a text message
"""
import uuid

from django.db import connection, transaction
from django.db.models import Count, OuterRef, Q, Subquery
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework import permissions, status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from .messaging_serializers import (
    ConversationSerializer,
    MessageCreateSerializer,
    MessageSerializer,
)
from .messaging_services import conversations_for, open_missing_conversations
from .models import Message


def _filter_after(messages, conversation, after):
    """Keep only messages newer than `after`: a message id of this conversation, or a time."""
    try:
        message_id = uuid.UUID(after)
    except ValueError:
        message_id = None

    if message_id is not None:
        cursor = Message.objects.filter(id=message_id, conversation_id=conversation.id).first()
        if cursor is None:
            raise ValidationError({'after': ['No such message in this conversation.']})
        return messages.filter(
            Q(sent_at__gt=cursor.sent_at) | Q(sent_at=cursor.sent_at, id__gt=cursor.id)
        )

    try:
        moment = parse_datetime(after)
    except ValueError:
        moment = None
    if moment is None:
        raise ValidationError({'after': ['Enter a message id or a valid ISO-8601 date-time.']})
    if timezone.is_naive(moment):
        moment = timezone.make_aware(moment)
    return messages.filter(sent_at__gt=moment)


class ConversationListView(APIView):
    """GET /api/v1/conversations/"""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, *args, **kwargs):
        user = request.user
        open_missing_conversations(user)

        newest = Message.objects.filter(conversation_id=OuterRef('pk')).order_by('-sent_at', '-id')
        conversations = list(
            conversations_for(user)
            .select_related('client__user', 'lawyer__user')
            .annotate(
                last_message_id=Subquery(newest.values('id')[:1]),
                unread_count=Count(
                    'messages',
                    filter=Q(messages__read_at__isnull=True) & ~Q(messages__sender_id=user.id),
                ),
            )
            .order_by(Coalesce('last_message_at', 'created_at').desc(), '-id')
        )
        last_messages = Message.objects.in_bulk(
            [c.last_message_id for c in conversations if c.last_message_id]
        )
        serializer = ConversationSerializer(
            conversations,
            many=True,
            context={'user_id': user.id, 'last_messages': last_messages},
        )
        return Response(serializer.data, status=status.HTTP_200_OK)


class ConversationMessagesView(APIView):
    """GET, POST /api/v1/conversations/<pk>/messages/ (participants only; others get 404)"""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, pk, *args, **kwargs):
        conversation = get_object_or_404(conversations_for(request.user), pk=pk)

        queryset = Message.objects.filter(conversation_id=conversation.id).order_by('sent_at', 'id')
        after = request.query_params.get('after')
        if after:
            queryset = _filter_after(queryset, conversation, after)
        messages = list(queryset)

        # Mark as read exactly what is being returned, so a message that arrives
        # in between stays unread until it is really shown.
        unread = [m for m in messages if m.read_at is None and m.sender_id != request.user.id]
        if unread:
            now = timezone.now()
            Message.objects.filter(id__in=[m.id for m in unread], read_at__isnull=True).update(read_at=now)
            for message in unread:
                message.read_at = now

        return Response(MessageSerializer(messages, many=True).data, status=status.HTTP_200_OK)

    def post(self, request, pk, *args, **kwargs):
        with transaction.atomic():
            # Sends in one conversation are serialized, so sent_at order equals commit order
            # and a client polling with ?after= can never skip a message.
            conversation = get_object_or_404(
                conversations_for(request.user).select_for_update(), pk=pk
            )
            serializer = MessageCreateSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)

            message = Message.objects.create(
                conversation=conversation,
                sender=request.user,
                body=serializer.validated_data['body'],
            )
            if connection.vendor != 'postgresql':  # trg_message_touch does this on PostgreSQL
                conversation.last_message_at = message.sent_at
                conversation.save(update_fields=['last_message_at'])

        return Response(MessageSerializer(message).data, status=status.HTTP_201_CREATED)
