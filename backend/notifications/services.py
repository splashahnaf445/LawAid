"""Notification creation helpers used by domain events and reminder jobs."""
import logging
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from . import providers
from .models import Notification, NotificationChannel, NotificationStatus, NotificationTemplate

logger = logging.getLogger(__name__)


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


def notify(*, user, key, context, entity_type=None, entity_id=None, scheduled_for=None):
    """Create one notification per active template of `key` (one per channel)."""
    return [
        create_notification(
            user=user, kind=key, channel=t.channel,
            title=t.title_template.format_map(context),
            body=t.body_template.format_map(context),
            entity_type=entity_type, entity_id=entity_id, scheduled_for=scheduled_for,
        )
        for t in NotificationTemplate.objects.filter(key=key, is_active=True)
    ]


def schedule_reminder(*, user, key, event_at, context, lead=timedelta(hours=24), **kwargs):
    """Remind `lead` before an appointment / hearing / payment deadline.
    Past events are ignored; if the reminder time has already passed it is due now."""
    now = timezone.now()
    if event_at <= now:
        return []
    return notify(user=user, key=key, context=context,
                  scheduled_for=max(now, event_at - lead), **kwargs)


def dispatch_due(limit=100):
    """Send queued notifications that are due. Returns (sent, failed). Run from cron."""
    sent = failed = 0
    with transaction.atomic():
        due = (Notification.objects.select_for_update(skip_locked=True)  # no double sends
               .filter(status=NotificationStatus.QUEUED, scheduled_for__lte=timezone.now())
               .order_by("scheduled_for")[:limit])
        for n in due:
            try:
                if n.channel != NotificationChannel.IN_APP:
                    providers.send(n)
            except Exception:
                logger.exception("Delivery failed for notification %s", n.id)
                n.status = NotificationStatus.FAILED
                failed += 1
            else:
                n.status, n.sent_at = NotificationStatus.SENT, timezone.now()
                sent += 1
            n.save(update_fields=("status", "sent_at"))
    return sent, failed
