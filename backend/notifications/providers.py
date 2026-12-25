"""SMS / push senders. Console only: no gateway credentials yet, SMS/push are only logged.

To add a real gateway, write a function (notification) -> None that raises on failure
and point settings.NOTIFICATION_SENDERS[channel] at it.
"""
import logging

from django.conf import settings
from django.utils.module_loading import import_string

logger = logging.getLogger(__name__)


def console_sms(notification):
    if not notification.user.phone:
        raise ValueError("User has no phone number.")
    logger.info("SMS (console) for notification %s", notification.id)  # no phone/body in logs


def console_push(notification):
    logger.info("PUSH (console) for notification %s", notification.id)


DEFAULT_SENDERS = {
    "sms": "notifications.providers.console_sms",
    "push": "notifications.providers.console_push",
}


def send(notification):
    senders = getattr(settings, "NOTIFICATION_SENDERS", DEFAULT_SENDERS)
    import_string(senders[notification.channel])(notification)  # unknown channel -> KeyError
