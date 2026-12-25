"""Serializers for client-lawyer messaging (SYS-85)."""
from rest_framework import serializers

from .models import Conversation, Message
from .serializers import DhakaDateTimeField

MAX_MESSAGE_LENGTH = 4000


class MessageSerializer(serializers.ModelSerializer):
    """Read-only serializer matching OpenAPI schema Message."""
    conversation_id = serializers.UUIDField(read_only=True)
    sender_id = serializers.UUIDField(read_only=True)
    sent_at = DhakaDateTimeField(read_only=True)
    read_at = DhakaDateTimeField(read_only=True)

    class Meta:
        model = Message
        fields = [
            'id',
            'conversation_id',
            'sender_id',
            'msg_type',
            'body',
            'attachment_url',
            'attachment_name',
            'sent_at',
            'read_at',
        ]
        read_only_fields = fields


class MessageCreateSerializer(serializers.Serializer):
    """Write allowlist: only `body`. Anything else in the request (e.g. sender_id) is ignored."""
    body = serializers.CharField(max_length=MAX_MESSAGE_LENGTH)


class ConversationSerializer(serializers.ModelSerializer):
    """
    Read-only serializer matching OpenAPI schema Conversation.

    Needs `unread_count` annotated on the row, and `user_id` and `last_messages`
    ({message_id: Message}) in the context.
    """
    client_id = serializers.UUIDField(read_only=True)
    lawyer_id = serializers.UUIDField(read_only=True)
    appointment_id = serializers.UUIDField(read_only=True, allow_null=True)
    created_at = DhakaDateTimeField(read_only=True)
    last_message_at = DhakaDateTimeField(read_only=True)
    other_person = serializers.SerializerMethodField()
    last_message = serializers.SerializerMethodField()
    unread_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = Conversation
        fields = [
            'id',
            'client_id',
            'lawyer_id',
            'case_id',
            'appointment_id',
            'created_at',
            'last_message_at',
            'other_person',
            'last_message',
            'unread_count',
        ]
        read_only_fields = fields

    def get_other_person(self, obj):
        is_client = obj.client_id == self.context['user_id']
        person = obj.lawyer.user if is_client else obj.client.user
        return {'id': str(person.id), 'full_name': person.full_name, 'avatar_url': person.avatar_url}

    def get_last_message(self, obj):
        message = self.context['last_messages'].get(obj.last_message_id)
        return MessageSerializer(message).data if message else None
