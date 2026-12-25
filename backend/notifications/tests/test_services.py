from datetime import timedelta
from io import StringIO

from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from accounts.models import User, UserRole
from notifications.models import Notification, NotificationTemplate
from notifications.services import dispatch_due, schedule_reminder


class ReminderTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="r@test.com", password="StrongPass123!", full_name="R",
            role=UserRole.CLIENT, phone="+8801712345678")
        for channel in ("in_app", "sms", "push"):
            NotificationTemplate.objects.create(
                key="appointment_reminder", channel=channel,
                title_template="Appointment with {lawyer}", body_template="At {time}")

    def remind(self, hours):
        return schedule_reminder(
            user=self.user, key="appointment_reminder",
            event_at=timezone.now() + timedelta(hours=hours),
            context={"lawyer": "Adv. X", "time": "4 PM"})

    def test_one_queued_row_per_channel_24h_before(self):
        rows = self.remind(48)
        self.assertEqual(len(rows), 3)
        self.assertEqual({r.status for r in rows}, {"queued"})
        self.assertEqual(rows[0].title, "Appointment with Adv. X")
        self.assertEqual(dispatch_due(), (0, 0))  # not due yet

    def test_due_reminders_are_sent_once(self):
        self.remind(2)
        self.assertEqual(dispatch_due(), (2, 0))  # in-app is sent on creation
        self.assertEqual(dispatch_due(), (0, 0))

    def test_sms_without_phone_fails_others_still_send(self):
        self.user.phone = None
        self.user.save(update_fields=["phone"])
        self.remind(2)
        with self.assertLogs("notifications.services", "ERROR"):
            call_command("send_notifications", stdout=StringIO())
        self.assertEqual(Notification.objects.get(channel="sms").status, "failed")
        self.assertEqual(Notification.objects.filter(status="sent").count(), 2)

    def test_past_event_creates_nothing(self):
        self.assertEqual(self.remind(-1), [])
