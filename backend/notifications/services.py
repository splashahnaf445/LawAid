"""Notification creation helpers used by domain events and reminder jobs."""
from django.db import transaction
from django.utils import timezone

from .models import Notification, NotificationChannel, NotificationStatus


@transaction.atomic
def create_notification(*, user, kind, title, body="", channel=NotificationChannel.IN_APP,
                        entity_type=None, entity_id=None, scheduled_for=None):
    """Create a recipient-scoped notification without exposing provider credentials.

    In-app messages are immediately available in the notification center. External
    channels remain queued for the provider worker introduced in the delivery phase.
    """
    now = timezone.now()
    due_at = scheduled_for or now
    immediate_in_app = channel == NotificationChannel.IN_APP and due_at <= now
    return Notification.objects.create(
        user=user,
        kind=kind,
        title=title,
        body=body,
        channel=channel,
        entity_type=entity_type,
        entity_id=entity_id,
        status=NotificationStatus.SENT if immediate_in_app else NotificationStatus.QUEUED,
        scheduled_for=due_at,
        sent_at=now if immediate_in_app else None,
    )
