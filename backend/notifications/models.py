"""Notification models mapped to the LawAid PostgreSQL schema."""
import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone


class NotificationChannel(models.TextChoices):
    IN_APP = "in_app", "In app"
    PUSH = "push", "Push"
    SMS = "sms", "SMS"
    WHATSAPP = "whatsapp", "WhatsApp"
    EMAIL = "email", "Email"


class NotificationStatus(models.TextChoices):
    QUEUED = "queued", "Queued"
    SENT = "sent", "Sent"
    FAILED = "failed", "Failed"
    READ = "read", "Read"


class Notification(models.Model):
    """One recipient-owned notification; the source schema owns table creation."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        db_column="user_id",
        related_name="notifications",
    )
    channel = models.CharField(max_length=20, choices=NotificationChannel.choices,
                               default=NotificationChannel.IN_APP)
    kind = models.CharField(max_length=100)
    title = models.CharField(max_length=255)
    body = models.TextField(null=True, blank=True)
    entity_type = models.CharField(max_length=100, null=True, blank=True)
    entity_id = models.UUIDField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=NotificationStatus.choices,
                              default=NotificationStatus.QUEUED)
    scheduled_for = models.DateTimeField(default=timezone.now)
    sent_at = models.DateTimeField(null=True, blank=True)
    read_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "notifications"
        managed = False
        ordering = ("-created_at",)
        indexes = [
            models.Index(fields=("user", "-created_at"), name="idx_notif_user"),
            models.Index(fields=("scheduled_for",), name="idx_notif_queue"),
            models.Index(fields=("user", "read_at"), name="idx_notif_unread"),
        ]

    def __str__(self):
        return f"{self.kind}: {self.title} ({self.user_id})"


class NotificationTemplate(models.Model):
    """Reusable content templates for in-app, push and SMS channels."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    key = models.CharField(max_length=100)
    channel = models.CharField(max_length=20, choices=NotificationChannel.choices)
    title_template = models.CharField(max_length=255)
    body_template = models.TextField()
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "notification_templates"
        managed = False
        constraints = [models.UniqueConstraint(fields=("key", "channel"), name="uq_notification_template_key_channel")]
        ordering = ("key", "channel")

    def __str__(self):
        return f"{self.key} [{self.channel}]"
