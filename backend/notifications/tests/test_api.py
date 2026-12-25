from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.models import AccountStatus, User, UserRole
from notifications.models import Notification, NotificationStatus


class ClientNotificationAPITests(APITestCase):
    def setUp(self):
        self.client_user = User.objects.create_user(
            email="client-notifications@test.com", password="StrongPass123!",
            full_name="Notification Client", role=UserRole.CLIENT, status=AccountStatus.ACTIVE,
        )
        self.other_user = User.objects.create_user(
            email="other-notifications@test.com", password="StrongPass123!",
            full_name="Other Client", role=UserRole.CLIENT, status=AccountStatus.ACTIVE,
        )
        self.own_notification = Notification.objects.create(
            user=self.client_user, channel="in_app", kind="appointment_reminder",
            title="Upcoming appointment", body="Your consultation is tomorrow.",
            status=NotificationStatus.SENT, sent_at=timezone.now(),
        )
        self.other_notification = Notification.objects.create(
            user=self.other_user, channel="in_app", kind="payment_due",
            title="Private payment reminder", status=NotificationStatus.SENT,
            sent_at=timezone.now(),
        )

    def test_inbox_only_returns_current_users_notifications(self):
        self.client.force_authenticate(user=self.client_user)
        response = self.client.get(reverse("notification-list"))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        returned_ids = [item["id"] for item in response.data["results"]]
        self.assertIn(str(self.own_notification.id), returned_ids)
        self.assertNotIn(str(self.other_notification.id), returned_ids)

    def test_unread_count_is_scoped_to_current_user(self):
        self.client.force_authenticate(user=self.client_user)
        response = self.client.get(reverse("notification-unread-count"))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["unread_count"], 1)

    def test_user_can_mark_own_notification_as_read(self):
        self.client.force_authenticate(user=self.client_user)
        response = self.client.post(reverse("notification-mark-read", args=[self.own_notification.id]))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.own_notification.refresh_from_db()
        self.assertIsNotNone(self.own_notification.read_at)
        self.assertEqual(self.own_notification.status, NotificationStatus.READ)

    def test_user_cannot_mark_another_users_notification_as_read(self):
        self.client.force_authenticate(user=self.client_user)
        response = self.client.post(reverse("notification-mark-read", args=[self.other_notification.id]))
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_read_all_only_updates_current_users_notifications(self):
        self.client.force_authenticate(user=self.client_user)
        response = self.client.post(reverse("notification-mark-all-read"))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.own_notification.refresh_from_db()
        self.other_notification.refresh_from_db()
        self.assertIsNotNone(self.own_notification.read_at)
        self.assertIsNone(self.other_notification.read_at)

    def test_inbox_hides_external_channels_and_future_reminders(self):
        Notification.objects.create(user=self.client_user, channel="sms", kind="x", title="sms copy")
        Notification.objects.create(user=self.client_user, kind="x", title="later",
                                    scheduled_for=timezone.now() + timezone.timedelta(days=1))
        self.client.force_authenticate(user=self.client_user)
        items = self.client.get(reverse("notification-list")).data["results"]
        self.assertEqual([i["id"] for i in items], [str(self.own_notification.id)])
        self.assertEqual(self.client.get(reverse("notification-unread-count")).data["unread_count"], 1)

    def test_anonymous_is_rejected(self):
        response = self.client.get(reverse("notification-list"))
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
