"""
Tests for lawyer availability & slot management endpoints (SYS-27 / SRS FR-12).

Runs against the real PostgreSQL schema (including GiST overlap exclusion
constraint, consultation_format[] enum array, and Asia/Dhaka timezone handling).
"""
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from accounts.models import AccountStatus, ClientProfile, User, UserRole
from appointments.models import (
    Appointment,
    AppointmentStatus,
    AvailabilitySlot,
    ConsultationFormat,
)
from lawyers.models import LawyerProfile, VerificationStatus

DHAKA_TZ = ZoneInfo('Asia/Dhaka')
PASSWORD = 'LawAid@123'


class LawyerSlotsAPITests(TestCase):
    def setUp(self):
        self.api = APIClient()
        self.now = timezone.now()
        self.now_dhaka = timezone.localtime(self.now, DHAKA_TZ)

        # Verified lawyer 1
        self.lawyer_user_1 = User.objects.create_user(
            email='sys27.lawyer1@example.com',
            full_name='Adv. Verified One',
            password=PASSWORD,
            role=UserRole.LAWYER,
            status=AccountStatus.ACTIVE,
        )
        self.lawyer_1 = LawyerProfile.objects.create(
            user=self.lawyer_user_1,
            bar_council_no='SYS27-1001',
            consultation_fee=Decimal('2000.00'),
            formats='video,audio,chat,in_person',
            verification_status=VerificationStatus.APPROVED,
            verified_at=self.now,
        )

        # Verified lawyer 2
        self.lawyer_user_2 = User.objects.create_user(
            email='sys27.lawyer2@example.com',
            full_name='Adv. Verified Two',
            password=PASSWORD,
            role=UserRole.LAWYER,
            status=AccountStatus.ACTIVE,
        )
        self.lawyer_2 = LawyerProfile.objects.create(
            user=self.lawyer_user_2,
            bar_council_no='SYS27-1002',
            consultation_fee=Decimal('1500.00'),
            formats='video,audio',
            verification_status=VerificationStatus.APPROVED,
            verified_at=self.now,
        )

        # Unverified (pending) lawyer
        self.pending_user = User.objects.create_user(
            email='sys27.pending@example.com',
            full_name='Adv. Pending',
            password=PASSWORD,
            role=UserRole.LAWYER,
            status=AccountStatus.PENDING_VERIFICATION,
        )
        self.pending_lawyer = LawyerProfile.objects.create(
            user=self.pending_user,
            bar_council_no='SYS27-9999',
            consultation_fee=Decimal('1000.00'),
            formats='video',
            verification_status=VerificationStatus.PENDING,
        )

        # Client & Admin
        self.client_user = User.objects.create_user(
            email='sys27.client@example.com',
            full_name='Client User',
            password=PASSWORD,
            role=UserRole.CLIENT,
            status=AccountStatus.ACTIVE,
        )
        self.client_profile = ClientProfile.objects.create(user=self.client_user)

        self.admin_user = User.objects.create_user(
            email='sys27.admin@example.com',
            full_name='Admin User',
            password=PASSWORD,
            role=UserRole.ADMIN,
            status=AccountStatus.ACTIVE,
        )

        self.my_slots_url = reverse('lawyer-my-slots')
        self.weekly_url = reverse('lawyer-my-slots-weekly')
        self.public_slots_url = reverse('lawyer-open-slots', args=[self.lawyer_1.user_id])

    def _future_dhaka_dt(self, days_ahead: int, hour: int, minute: int = 0) -> datetime:
        d = self.now_dhaka.date() + timedelta(days=days_ahead)
        return datetime.combine(d, time(hour, minute), tzinfo=DHAKA_TZ)

    def test_unauthenticated_gets_401(self):
        slot = AvailabilitySlot.objects.create(
            lawyer=self.lawyer_1,
            starts_at=self._future_dhaka_dt(2, 16, 0),
            ends_at=self._future_dhaka_dt(2, 16, 30),
            formats='video,audio',
        )
        delete_url = reverse('lawyer-my-slot-detail', args=[slot.id])
        self.assertEqual(self.api.get(self.my_slots_url).status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(self.api.post(self.my_slots_url, {}).status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(self.api.post(self.weekly_url, {}).status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(self.api.delete(delete_url).status_code, status.HTTP_401_UNAUTHORIZED)

    def test_client_and_admin_get_403(self):
        slot = AvailabilitySlot.objects.create(
            lawyer=self.lawyer_1,
            starts_at=self._future_dhaka_dt(2, 16, 0),
            ends_at=self._future_dhaka_dt(2, 16, 30),
            formats='video',
        )
        delete_url = reverse('lawyer-my-slot-detail', args=[slot.id])

        for user in (self.client_user, self.admin_user):
            self.api.force_authenticate(user=user)
            self.assertEqual(self.api.get(self.my_slots_url).status_code, status.HTTP_403_FORBIDDEN)
            self.assertEqual(self.api.post(self.my_slots_url, {}, format='json').status_code, status.HTTP_403_FORBIDDEN)
            self.assertEqual(self.api.post(self.weekly_url, {}, format='json').status_code, status.HTTP_403_FORBIDDEN)
            self.assertEqual(self.api.delete(delete_url).status_code, status.HTTP_403_FORBIDDEN)

    def test_unverified_lawyer_cannot_create_slots(self):
        self.api.force_authenticate(user=self.pending_user)
        start = self._future_dhaka_dt(2, 16, 0)
        end = start + timedelta(minutes=30)

        res = self.api.post(
            self.my_slots_url,
            {'starts_at': start.isoformat(), 'ends_at': end.isoformat(), 'formats': ['video']},
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

        res_weekly = self.api.post(
            self.weekly_url,
            {
                'weekdays': [0],
                'start_time': '16:00',
                'end_time': '17:00',
                'slot_minutes': 30,
                'from_date': (self.now_dhaka.date() + timedelta(days=2)).isoformat(),
                'to_date': (self.now_dhaka.date() + timedelta(days=9)).isoformat(),
                'formats': ['video'],
            },
            format='json',
        )
        self.assertEqual(res_weekly.status_code, status.HTTP_403_FORBIDDEN)

    def test_lawyer_creates_slot_returns_201_with_dhaka_time(self):
        self.api.force_authenticate(user=self.lawyer_user_1)
        start = self._future_dhaka_dt(2, 16, 0)
        end = self._future_dhaka_dt(2, 16, 30)

        res = self.api.post(
            self.my_slots_url,
            {
                # Naive datetime should be interpreted in Asia/Dhaka (+06:00)
                'starts_at': start.replace(tzinfo=None).isoformat(),
                'ends_at': end.replace(tzinfo=None).isoformat(),
                'formats': ['video', 'in_person'],
            },
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.content)
        self.assertEqual(res.data['lawyer_id'], str(self.lawyer_1.user_id))
        self.assertEqual(res.data['formats'], ['video', 'in_person'])
        self.assertFalse(res.data['is_booked'])
        self.assertTrue(res.data['starts_at'].endswith('+06:00'))
        self.assertEqual(res.data['starts_at'], start.isoformat())
        self.assertEqual(res.data['ends_at'], end.isoformat())

    def test_overlapping_slot_returns_400(self):
        self.api.force_authenticate(user=self.lawyer_user_1)
        start = self._future_dhaka_dt(2, 16, 0)
        end = self._future_dhaka_dt(2, 17, 0)

        first = self.api.post(
            self.my_slots_url,
            {'starts_at': start.isoformat(), 'ends_at': end.isoformat(), 'formats': ['video']},
            format='json',
        )
        self.assertEqual(first.status_code, status.HTTP_201_CREATED, first.content)

        # Overlaps 16:30–17:30 with 16:00–17:00
        overlap = self.api.post(
            self.my_slots_url,
            {
                'starts_at': self._future_dhaka_dt(2, 16, 30).isoformat(),
                'ends_at': self._future_dhaka_dt(2, 17, 30).isoformat(),
                'formats': ['video'],
            },
            format='json',
        )
        self.assertEqual(overlap.status_code, status.HTTP_400_BAD_REQUEST, overlap.content)
        self.assertIn('detail', overlap.data)
        self.assertIn('overlap', overlap.data['detail'].lower())

    def test_past_slot_returns_400(self):
        self.api.force_authenticate(user=self.lawyer_user_1)
        start = self.now - timedelta(hours=2)
        end = self.now - timedelta(hours=1)
        res = self.api.post(
            self.my_slots_url,
            {'starts_at': start.isoformat(), 'ends_at': end.isoformat(), 'formats': ['video']},
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, res.content)
        self.assertIn('starts_at', res.data)

    def test_end_before_or_equal_start_returns_400(self):
        self.api.force_authenticate(user=self.lawyer_user_1)
        start = self._future_dhaka_dt(2, 16, 0)

        equal_res = self.api.post(
            self.my_slots_url,
            {'starts_at': start.isoformat(), 'ends_at': start.isoformat(), 'formats': ['video']},
            format='json',
        )
        self.assertEqual(equal_res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('ends_at', equal_res.data)

        before_res = self.api.post(
            self.my_slots_url,
            {
                'starts_at': start.isoformat(),
                'ends_at': (start - timedelta(minutes=30)).isoformat(),
                'formats': ['video'],
            },
            format='json',
        )
        self.assertEqual(before_res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('ends_at', before_res.data)

    def test_invalid_format_returns_400(self):
        self.api.force_authenticate(user=self.lawyer_user_1)
        start = self._future_dhaka_dt(2, 16, 0)
        end = start + timedelta(minutes=30)
        res = self.api.post(
            self.my_slots_url,
            {'starts_at': start.isoformat(), 'ends_at': end.isoformat(), 'formats': ['carrier_pigeon']},
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('formats', res.data)

    def test_weekly_pattern_creates_expected_slots_with_dhaka_times(self):
        self.api.force_authenticate(user=self.lawyer_user_1)
        # Find next Monday strictly after today in Asia/Dhaka.
        today = self.now_dhaka.date()
        days_until_monday = (7 - today.weekday()) % 7 or 7
        next_monday = today + timedelta(days=days_until_monday)
        end_date = next_monday + timedelta(days=13)  # 2 full weeks -> 2 Mon + 2 Wed = 4 days

        res = self.api.post(
            self.weekly_url,
            {
                'weekdays': [0, 2],  # Mon, Wed
                'start_time': '16:00',
                'end_time': '18:00',
                'slot_minutes': 30,
                'from_date': next_monday.isoformat(),
                'to_date': end_date.isoformat(),
                'formats': ['video', 'audio'],
            },
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.content)
        # 4 matching days * 4 slots/day (16:00-16:30, 16:30-17:00, 17:00-17:30, 17:30-18:00) = 16 slots
        self.assertEqual(res.data['count'], 16)
        self.assertEqual(len(res.data['results']), 16)

        first = res.data['results'][0]
        self.assertEqual(first['starts_at'], f'{next_monday.isoformat()}T16:00:00+06:00')
        self.assertEqual(first['ends_at'], f'{next_monday.isoformat()}T16:30:00+06:00')
        self.assertEqual(first['formats'], ['video', 'audio'])

        # Overlapping weekly request rolls back all-or-nothing -> 400 and count remains 16
        overlap_res = self.api.post(
            self.weekly_url,
            {
                'weekdays': [0, 1],
                'start_time': '16:00',
                'end_time': '17:00',
                'slot_minutes': 30,
                'from_date': next_monday.isoformat(),
                'to_date': (next_monday + timedelta(days=1)).isoformat(),
                'formats': ['video'],
            },
            format='json',
        )
        self.assertEqual(overlap_res.status_code, status.HTTP_400_BAD_REQUEST, overlap_res.content)
        self.assertEqual(AvailabilitySlot.objects.filter(lawyer=self.lawyer_1).count(), 16)

    def test_lawyer_cannot_see_or_delete_another_lawyers_slots(self):
        other_slot = AvailabilitySlot.objects.create(
            lawyer=self.lawyer_2,
            starts_at=self._future_dhaka_dt(2, 10, 0),
            ends_at=self._future_dhaka_dt(2, 10, 30),
            formats='video',
        )
        self.api.force_authenticate(user=self.lawyer_user_1)

        list_res = self.api.get(self.my_slots_url)
        self.assertEqual(list_res.status_code, status.HTTP_200_OK)
        self.assertNotIn(str(other_slot.id), [s['id'] for s in list_res.data])

        delete_url = reverse('lawyer-my-slot-detail', args=[other_slot.id])
        self.assertEqual(self.api.delete(delete_url).status_code, status.HTTP_404_NOT_FOUND)
        self.assertTrue(AvailabilitySlot.objects.filter(id=other_slot.id).exists())

    def test_booked_slot_cannot_be_deleted_free_slot_returns_204(self):
        free_slot = AvailabilitySlot.objects.create(
            lawyer=self.lawyer_1,
            starts_at=self._future_dhaka_dt(2, 11, 0),
            ends_at=self._future_dhaka_dt(2, 11, 30),
            formats='video',
            is_booked=False,
        )
        booked_slot = AvailabilitySlot.objects.create(
            lawyer=self.lawyer_1,
            starts_at=self._future_dhaka_dt(2, 12, 0),
            ends_at=self._future_dhaka_dt(2, 12, 30),
            formats='video',
            is_booked=True,
        )
        Appointment.objects.create(
            client=self.client_profile,
            lawyer=self.lawyer_1,
            slot=booked_slot,
            format=ConsultationFormat.VIDEO,
            status=AppointmentStatus.CONFIRMED,
            scheduled_start=booked_slot.starts_at,
            scheduled_end=booked_slot.ends_at,
            fee_amount=Decimal('2000.00'),
        )

        self.api.force_authenticate(user=self.lawyer_user_1)

        booked_url = reverse('lawyer-my-slot-detail', args=[booked_slot.id])
        booked_res = self.api.delete(booked_url)
        self.assertEqual(booked_res.status_code, status.HTTP_400_BAD_REQUEST, booked_res.content)
        self.assertTrue(AvailabilitySlot.objects.filter(id=booked_slot.id).exists())

        free_url = reverse('lawyer-my-slot-detail', args=[free_slot.id])
        free_res = self.api.delete(free_url)
        self.assertEqual(free_res.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(AvailabilitySlot.objects.filter(id=free_slot.id).exists())

    def test_my_slots_future_first_and_public_list_only_free_future(self):
        past_slot = AvailabilitySlot.objects.create(
            lawyer=self.lawyer_1,
            starts_at=self._future_dhaka_dt(-2, 10, 0),
            ends_at=self._future_dhaka_dt(-2, 10, 30),
            formats='video',
            is_booked=False,
        )
        booked_future = AvailabilitySlot.objects.create(
            lawyer=self.lawyer_1,
            starts_at=self._future_dhaka_dt(3, 10, 0),
            ends_at=self._future_dhaka_dt(3, 10, 30),
            formats='video',
            is_booked=True,
        )
        free_future = AvailabilitySlot.objects.create(
            lawyer=self.lawyer_1,
            starts_at=self._future_dhaka_dt(2, 10, 0),
            ends_at=self._future_dhaka_dt(2, 10, 30),
            formats='video,chat',
            is_booked=False,
        )

        # Lawyer sees all 3, future first, showing booked/free.
        self.api.force_authenticate(user=self.lawyer_user_1)
        my_res = self.api.get(self.my_slots_url)
        self.assertEqual(my_res.status_code, status.HTTP_200_OK)
        self.assertEqual(
            [s['id'] for s in my_res.data],
            [str(free_future.id), str(booked_future.id), str(past_slot.id)],
        )
        self.assertEqual(
            [s['is_booked'] for s in my_res.data],
            [False, True, False],
        )

        # Directory/public list (SYS-90) shows ONLY free future slots.
        self.api.force_authenticate(user=self.client_user)
        pub_res = self.api.get(self.public_slots_url)
        self.assertEqual(pub_res.status_code, status.HTTP_200_OK)
        self.assertEqual([s['id'] for s in pub_res.data], [str(free_future.id)])
