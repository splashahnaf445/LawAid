"""Serializers for client-lawyer messaging (SYS-85, attachments SYS-32)."""
from django.conf import settings
from django.urls import reverse
from rest_framework import serializers

from . import attachment_storage
from .models import Conversation, Message
from .serializers import DhakaDateTimeField

MAX_MESSAGE_LENGTH = 4000


class MessageSerializer(serializers.ModelSerializer):
    """Read-only serializer matching OpenAPI schema Message."""
    conversation_id = serializers.UUIDField(read_only=True)
    sender_id = serializers.UUIDField(read_only=True)
    sent_at = DhakaDateTimeField(read_only=True)
    read_at = DhakaDateTimeField(read_only=True)
    attachment_url = serializers.SerializerMethodField()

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

    def get_attachment_url(self, obj):
        """The authenticated download endpoint, never the private storage reference."""
        if not obj.attachment_url:
            return None
        return reverse('message-attachment', args=[obj.conversation_id, obj.id])


class MessageCreateSerializer(serializers.Serializer):
    """Write allowlist: only `body`. Anything else in the request (e.g. sender_id) is ignored."""
    body = serializers.CharField(max_length=MAX_MESSAGE_LENGTH)


class AttachmentMessageCreateSerializer(serializers.Serializer):
    """A message with a file; the text is optional."""
    body = serializers.CharField(max_length=MAX_MESSAGE_LENGTH, required=False, allow_blank=True)
    file = serializers.FileField(max_length=255)

    def validate_file(self, upload):
        extension = attachment_storage.extension_of(upload.name)
        if extension not in attachment_storage.MIME_TYPES:
            raise serializers.ValidationError('Only PDF, JPG, PNG and DOCX files are allowed.')
        if upload.size > settings.CHAT_ATTACHMENT_MAX_MB * 1024 * 1024:
            raise serializers.ValidationError(
                f'The file is too large (maximum {settings.CHAT_ATTACHMENT_MAX_MB} MB).'
            )
        content = upload.read()
        upload.seek(0)
        if not attachment_storage.content_matches(extension, content):
            raise serializers.ValidationError('The content of the file does not match its type.')
        return upload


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
