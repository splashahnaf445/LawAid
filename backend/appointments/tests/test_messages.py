"""
Tests for client-lawyer messaging (SYS-85).

Runs against the real PostgreSQL schema (`uq_conv_pair_case`, `trg_message_touch`,
`trg_appt_status_log`).
"""
from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from accounts.models import AccountStatus, ClientProfile, User, UserRole
from appointments.messaging_serializers import MAX_MESSAGE_LENGTH
from appointments.models import (
    Appointment,
    AppointmentStatus,
    ConsultationFormat,
    Conversation,
    Message,
)
from appointments.state_machine import SYSTEM_ACTOR, transition
from lawyers.models import LawyerProfile, VerificationStatus


class MessagingTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.client_user = cls._user('client', 'Ayesha Client', UserRole.CLIENT)
        cls.other_client = cls._user('client2', 'Other Client', UserRole.CLIENT)
        cls.admin = cls._user('admin', 'Admin', UserRole.ADMIN)
        cls.lawyer_user = cls._user('lawyer', 'Adv. One', UserRole.LAWYER)
        cls.other_lawyer = cls._user('lawyer2', 'Adv. Two', UserRole.LAWYER)
        for user in (cls.client_user, cls.other_client):
            ClientProfile.objects.create(user=user)
        for number, user in enumerate((cls.lawyer_user, cls.other_lawyer)):
            LawyerProfile.objects.create(
                user=user,
                bar_council_no=f'SYS85-{number}',
                consultation_fee=Decimal('2000.00'),
                formats='video,audio',
                verification_status=VerificationStatus.APPROVED,
                verified_at=timezone.now(),
            )

    @staticmethod
    def _user(key, name, role):
        # No password: every test uses force_authenticate.
        return User.objects.create_user(
            email=f'sys85.{key}@example.com',
            full_name=name,
            password=None,
            role=role,
            status=AccountStatus.ACTIVE,
        )

    def _appointment(self, appointment_status, client=None, lawyer=None):
        start = timezone.now() + timedelta(days=2)
        return Appointment.objects.create(
            client_id=(client or self.client_user).id,
            lawyer_id=(lawyer or self.lawyer_user).id,
            format=ConsultationFormat.VIDEO,
            status=appointment_status,
            scheduled_start=start,
            scheduled_end=start + timedelta(minutes=30),
            fee_amount=Decimal('0.00'),
        )

    def _api(self, user):
        api = APIClient()
        api.force_authenticate(user=user)
        return api

    def _list(self, user):
        response = self._api(user).get(reverse('conversation-list'))
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.content)
        return response.json()

    def _open(self):
        """Confirmed appointment -> the conversation id and its messages URL."""
        self._appointment(AppointmentStatus.CONFIRMED)
        conversation_id = self._list(self.client_user)[0]['id']
        return conversation_id, reverse('conversation-messages', args=[conversation_id])

    def _send(self, user, url, body):
        response = self._api(user).post(url, {'body': body}, format='json')
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.content)
        return response.json()

    # -- when a conversation is available ------------------------------------

    def test_no_conversation_before_confirmation(self):
        for value in (
            AppointmentStatus.PAYMENT_PENDING,
            AppointmentStatus.AWAITING_LAWYER,
            AppointmentStatus.DECLINED,
            AppointmentStatus.CANCELLED,
        ):
            self._appointment(value)
        self.assertEqual(self._list(self.client_user), [])
        self.assertEqual(self._list(self.lawyer_user), [])
        self.assertFalse(Conversation.objects.filter(client_id=self.client_user.id).exists())

    def test_existing_row_without_confirmed_appointment_is_404(self):
        self._appointment(AppointmentStatus.AWAITING_LAWYER)
        row = Conversation.objects.create(
            client_id=self.client_user.id, lawyer_id=self.lawyer_user.id
        )
        url = reverse('conversation-messages', args=[row.id])
        for user in (self.client_user, self.lawyer_user):
            self.assertEqual(self._api(user).get(url).status_code, status.HTTP_404_NOT_FOUND)
            self.assertEqual(
                self._api(user).post(url, {'body': 'Hi'}, format='json').status_code,
                status.HTTP_404_NOT_FOUND,
            )

    def test_every_confirmed_or_later_status_opens_the_conversation(self):
        appointment = self._appointment(AppointmentStatus.AWAITING_LAWYER)
        for value in (
            AppointmentStatus.CONFIRMED,
            AppointmentStatus.IN_PROGRESS,
            AppointmentStatus.COMPLETED,
            AppointmentStatus.DISPUTED,
            AppointmentStatus.PAYMENT_RELEASED,
            AppointmentStatus.REVIEWED,
            AppointmentStatus.CLOSED,
        ):
            with self.subTest(status=value):
                Appointment.objects.filter(pk=appointment.pk).delete()
                appointment = self._appointment(value)
                self.assertEqual(len(self._list(self.client_user)), 1)

    def test_conversation_survives_reschedule_of_a_confirmed_appointment(self):
        appointment = self._appointment(AppointmentStatus.AWAITING_LAWYER)
        transition(appointment, AppointmentStatus.CONFIRMED, self.lawyer_user)
        transition(appointment, AppointmentStatus.RESCHEDULED, self.lawyer_user)
        self.assertEqual(len(self._list(self.client_user)), 1)

    def test_one_conversation_per_pair(self):
        self._appointment(AppointmentStatus.CONFIRMED)
        self._appointment(AppointmentStatus.COMPLETED)
        first = self._list(self.client_user)
        second = self._list(self.lawyer_user)
        self.assertEqual(len(first), 1)
        self.assertEqual([c['id'] for c in first], [c['id'] for c in second])
        self.assertEqual(first[0]['other_person']['full_name'], 'Adv. One')
        self.assertEqual(second[0]['other_person']['full_name'], 'Ayesha Client')

    # -- access ---------------------------------------------------------------

    def test_both_participants_can_read_and_send(self):
        _, url = self._open()
        self._send(self.client_user, url, 'Hello')
        self._send(self.lawyer_user, url, 'Good afternoon')
        for user in (self.client_user, self.lawyer_user):
            response = self._api(user).get(url)
            self.assertEqual(response.status_code, status.HTTP_200_OK)
            self.assertEqual([m['body'] for m in response.json()], ['Hello', 'Good afternoon'])

    def test_non_participants_get_404(self):
        _, url = self._open()
        # These two have their own confirmed appointments, just not with each other's pair.
        self._appointment(AppointmentStatus.CONFIRMED, client=self.other_client)
        self._appointment(AppointmentStatus.CONFIRMED, lawyer=self.other_lawyer)
        for user in (self.other_client, self.other_lawyer, self.admin):
            with self.subTest(user=user.email):
                api = self._api(user)
                self.assertEqual(api.get(url).status_code, status.HTTP_404_NOT_FOUND)
                self.assertEqual(
                    api.post(url, {'body': 'Hi'}, format='json').status_code,
                    status.HTTP_404_NOT_FOUND,
                )
        self.assertFalse(Message.objects.filter(conversation__client_id=self.client_user.id).exists())

    def test_login_required(self):
        _, url = self._open()
        api = APIClient()
        self.assertEqual(api.get(reverse('conversation-list')).status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(api.get(url).status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(
            api.post(url, {'body': 'Hi'}, format='json').status_code, status.HTTP_401_UNAUTHORIZED
        )

    # -- sending ---------------------------------------------------------------

    def test_sender_and_server_fields_cannot_be_faked(self):
        conversation_id, url = self._open()
        response = self._api(self.client_user).post(
            url,
            {
                'body': 'Hi',
                'sender_id': str(self.lawyer_user.id),
                'sender': str(self.lawyer_user.id),
                'msg_type': 'system',
                'sent_at': '2020-01-01T00:00:00Z',
                'read_at': '2020-01-01T00:00:00Z',
            },
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.content)
        message = Message.objects.get(conversation_id=conversation_id)
        self.assertEqual(message.sender_id, self.client_user.id)
        self.assertEqual(message.msg_type, 'text')
        self.assertGreater(message.sent_at, timezone.now() - timedelta(minutes=5))
        self.assertIsNone(message.read_at)

    def test_empty_or_too_long_body_is_400(self):
        conversation_id, url = self._open()
        api = self._api(self.client_user)
        for payload in ({}, {'body': ''}, {'body': '  \n '}, {'body': None},
                        {'body': 'x' * (MAX_MESSAGE_LENGTH + 1)}):
            response = api.post(url, payload, format='json')
            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
            self.assertIn('body', response.json())
        self.assertFalse(Message.objects.filter(conversation_id=conversation_id).exists())
        self._send(self.client_user, url, 'x' * MAX_MESSAGE_LENGTH)

    # -- polling, unread, ordering -----------------------------------------------

    def test_after_returns_only_new_messages(self):
        _, url = self._open()
        first = self._send(self.client_user, url, 'one')
        api = self._api(self.client_user)
        for cursor in (first['id'], first['sent_at']):
            self.assertEqual(api.get(url, {'after': cursor}).json(), [])
        self._send(self.lawyer_user, url, 'two')
        self._send(self.lawyer_user, url, 'three')
        for cursor in (first['id'], first['sent_at']):
            response = api.get(url, {'after': cursor})
            self.assertEqual([m['body'] for m in response.json()], ['two', 'three'])

    def test_after_with_equal_timestamps_uses_the_id(self):
        conversation_id, url = self._open()
        now = timezone.now()
        messages = sorted(
            (
                Message.objects.create(
                    conversation_id=conversation_id, sender=self.lawyer_user, body=body, sent_at=now
                )
                for body in ('a', 'b')
            ),
            key=lambda m: m.id,
        )
        response = self._api(self.client_user).get(url, {'after': str(messages[0].id)})
        self.assertEqual([m['id'] for m in response.json()], [str(messages[1].id)])

    def test_invalid_after_is_400(self):
        _, url = self._open()
        api = self._api(self.client_user)
        for cursor in ('nonsense', '2026-13-45T00:00:00Z', str(self.client_user.id)):
            response = api.get(url, {'after': cursor})
            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST, cursor)
            self.assertIn('after', response.json())

    def test_unread_count_goes_down_after_reading(self):
        _, url = self._open()
        first = self._send(self.lawyer_user, url, 'one')
        self._send(self.lawyer_user, url, 'two')
        self.assertEqual(self._list(self.client_user)[0]['unread_count'], 2)
        self.assertEqual(self._list(self.lawyer_user)[0]['unread_count'], 0)

        # The sender reading their own messages does not mark them as read.
        self._api(self.lawyer_user).get(url)
        self.assertEqual(self._list(self.client_user)[0]['unread_count'], 2)

        # Only messages actually returned are marked.
        self._api(self.client_user).get(url, {'after': first['id']})
        self.assertEqual(self._list(self.client_user)[0]['unread_count'], 1)

        response = self._api(self.client_user).get(url)
        self.assertTrue(all(m['read_at'] for m in response.json()))
        self.assertEqual(self._list(self.client_user)[0]['unread_count'], 0)

    def test_list_shows_last_message_and_newest_conversation_first(self):
        self._appointment(AppointmentStatus.CONFIRMED)
        self._appointment(AppointmentStatus.CONFIRMED, lawyer=self.other_lawyer)
        by_name = {c['other_person']['full_name']: c['id'] for c in self._list(self.client_user)}
        for name in ('Adv. One', 'Adv. Two', 'Adv. One'):
            url = reverse('conversation-messages', args=[by_name[name]])
            self._send(self.client_user, url, f'to {name}')
            top = self._list(self.client_user)[0]
            self.assertEqual(top['other_person']['full_name'], name)
            self.assertEqual(top['last_message']['body'], f'to {name}')
            self.assertEqual(top['last_message_at'], top['last_message']['sent_at'])
