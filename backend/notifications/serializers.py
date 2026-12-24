from rest_framework import serializers

from .models import Notification


class NotificationSerializer(serializers.ModelSerializer):
    is_read = serializers.SerializerMethodField()

    class Meta:
        model = Notification
        fields = (
            "id", "channel", "kind", "title", "body", "entity_type", "entity_id",
            "status", "scheduled_for", "sent_at", "read_at", "created_at", "is_read",
        )
        read_only_fields = fields

    def get_is_read(self, obj):
        return obj.read_at is not None or obj.status == "read"
