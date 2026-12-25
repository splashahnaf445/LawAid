"""
Tests for lawyer booking actions & client reschedule acceptance (SYS-29, SRS FR-13).

Runs against the real PostgreSQL schema (`trg_appt_slot_sync`, `trg_appt_status_log`,
and SYS-30 `state_machine.transition()`).
"""
from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from accounts.models import AccountStatus, ClientProfile, User, UserRole
from appointments.models import (
    Appointment,
    AppointmentStatus,
    AppointmentStatusHistory,
    AvailabilitySlot,
    ConsultationFormat,
)
from lawyers.models import LawyerProfile, VerificationStatus

PASSWORD = 'LawAid@123'


class LawyerBookingActionsTests(TestCase):
    def setUp(self):
        self.api = APIClient()
        self.now = timezone.now()

        self.client_user = User.objects.create_user(
            email='sys29.client@example.com',
            full_name='Ayesha Client',
            password=PASSWORD,
            role=UserRole.CLIENT,
            status=AccountStatus.ACTIVE,
        )
        self.client_profile = ClientProfile.objects.create(user=self.client_user)

        self.other_client_user = User.objects.create_user(
            email='sys29.client2@example.com',
            full_name='Other Client',
            password=PASSWORD,
            role=UserRole.CLIENT,
            status=AccountStatus.ACTIVE,
        )
        self.other_client_profile = ClientProfile.objects.create(user=self.other_client_user)

        self.lawyer_user_1 = User.objects.create_user(
            email='sys29.lawyer1@example.com',
            full_name='Adv. One',
            password=PASSWORD,
            role=UserRole.LAWYER,
            status=AccountStatus.ACTIVE,
        )
        self.lawyer_1 = LawyerProfile.objects.create(
            user=self.lawyer_user_1,
            bar_council_no='SYS29-101',
            consultation_fee=Decimal('2000.00'),
            formats='video,audio',
            verification_status=VerificationStatus.APPROVED,
            verified_at=self.now,
        )

        self.lawyer_user_2 = User.objects.create_user(
            email='sys29.lawyer2@example.com',
            full_name='Adv. Two',
            password=PASSWORD,
            role=UserRole.LAWYER,
            status=AccountStatus.ACTIVE,
        )
        self.lawyer_2 = LawyerProfile.objects.create(
            user=self.lawyer_user_2,
            bar_council_no='SYS29-102',
            consultation_fee=Decimal('1800.00'),
            formats='video,audio',
            verification_status=VerificationStatus.APPROVED,
            verified_at=self.now,
        )

        # Slots for lawyer 1
        self.slot_initial = AvailabilitySlot.objects.create(
            lawyer=self.lawyer_1,
            starts_at=self.now + timedelta(days=2),
            ends_at=self.now + timedelta(days=2, minutes=30),
            formats='video,audio',
            is_booked=False,
        )
        self.slot_proposed = AvailabilitySlot.objects.create(
            lawyer=self.lawyer_1,
            starts_at=self.now + timedelta(days=4),
            ends_at=self.now + timedelta(days=4, minutes=30),
            formats='video,audio',
            is_booked=False,
        )
        self.slot_taken = AvailabilitySlot.objects.create(
            lawyer=self.lawyer_1,
            starts_at=self.now + timedelta(days=5),
            ends_at=self.now + timedelta(days=5, minutes=30),
            formats='video,audio',
            is_booked=True,
        )
        # Slot for lawyer 2
        self.slot_other_lawyer = AvailabilitySlot.objects.create(
            lawyer=self.lawyer_2,
            starts_at=self.now + timedelta(days=6),
            ends_at=self.now + timedelta(days=6, minutes=30),
            formats='video,audio',
            is_booked=False,
        )

        self.free_appt = Appointment.objects.create(
            client=self.client_profile,
            lawyer=self.lawyer_1,
            slot=self.slot_initial,
            format=ConsultationFormat.VIDEO,
            status=AppointmentStatus.AWAITING_LAWYER,
            scheduled_start=self.slot_initial.starts_at,
            scheduled_end=self.slot_initial.ends_at,
            issue_summary='Contract advice',
            fee_amount=Decimal('0.00'),
        )
        self.slot_initial.refresh_from_db()

    def _make_paid_awaiting_appt(self, slot):
        return Appointment.objects.create(
            client=self.client_profile,
            lawyer=self.lawyer_1,
            slot=slot,
            format=ConsultationFormat.VIDEO,
            status=AppointmentStatus.AWAITING_LAWYER,
            scheduled_start=slot.starts_at,
            scheduled_end=slot.ends_at,
            issue_summary='Paid dispute advice',
            fee_amount=Decimal('2000.00'),
        )

    def test_accept_happy_path_and_accepting_twice_returns_409(self):
        self.api.force_authenticate(user=self.lawyer_user_1)
        url = reverse('appointment-accept', args=[self.free_appt.id])

        first = self.api.post(url)
        self.assertEqual(first.status_code, status.HTTP_200_OK, first.content)
        self.assertEqual(first.data['status'], AppointmentStatus.CONFIRMED)

        history = AppointmentStatusHistory.objects.filter(
            appointment_id=self.free_appt.id,
            from_status=AppointmentStatus.AWAITING_LAWYER,
            to_status=AppointmentStatus.CONFIRMED,
        ).first()
        self.assertIsNotNone(history)
        self.assertEqual(history.changed_by_id, self.lawyer_user_1.id)

        second = self.api.post(url)
        self.assertEqual(second.status_code, status.HTTP_409_CONFLICT, second.content)

    def test_decline_free_booking_frees_slot_and_logs_reason(self):
        self.api.force_authenticate(user=self.lawyer_user_1)
        url = reverse('appointment-decline', args=[self.free_appt.id])

        res = self.api.post(url, {'reason': 'Court hearing conflict at that hour.'}, format='json')
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        self.assertEqual(res.data['status'], AppointmentStatus.DECLINED)
        self.assertEqual(res.data['cancel_reason'], 'Court hearing conflict at that hour.')
        self.assertEqual(res.data['cancelled_by'], str(self.lawyer_user_1.id))

        self.slot_initial.refresh_from_db()
        self.assertFalse(self.slot_initial.is_booked)

    def test_decline_paid_booking_marks_refunded_and_frees_slot(self):
        extra_slot = AvailabilitySlot.objects.create(
            lawyer=self.lawyer_1,
            starts_at=self.now + timedelta(days=7),
            ends_at=self.now + timedelta(days=7, minutes=30),
            formats='video',
            is_booked=False,
        )
        paid_appt = self._make_paid_awaiting_appt(extra_slot)
        self.api.force_authenticate(user=self.lawyer_user_1)

        url = reverse('appointment-decline', args=[paid_appt.id])
        res = self.api.post(url, {'reason': 'Unavailable due to High Court bench.'}, format='json')
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        self.assertEqual(res.data['status'], AppointmentStatus.REFUNDED)

        extra_slot.refresh_from_db()
        self.assertFalse(extra_slot.is_booked)

        # Both declined and refunded transitions were logged.
        statuses = list(
            AppointmentStatusHistory.objects.filter(appointment_id=paid_appt.id)
            .order_by('id')
            .values_list('to_status', flat=True)
        )
        self.assertIn(AppointmentStatus.DECLINED, statuses)
        self.assertIn(AppointmentStatus.REFUNDED, statuses)

    def test_reschedule_happy_path_and_client_accept_swaps_slots(self):
        self.api.force_authenticate(user=self.lawyer_user_1)
        reschedule_url = reverse('appointment-reschedule', args=[self.free_appt.id])
        res = self.api.post(
            reschedule_url,
            {'proposed_slot_id': str(self.slot_proposed.id)},
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        self.assertEqual(res.data['status'], AppointmentStatus.RESCHEDULED)
        self.assertEqual(res.data['proposed_slot_id'], str(self.slot_proposed.id))

        # Client accepts proposed reschedule -> slots swap atomically.
        self.api.force_authenticate(user=self.client_user)
        accept_reschedule_url = reverse('appointment-reschedule-accept', args=[self.free_appt.id])
        swap_res = self.api.post(accept_reschedule_url)
        self.assertEqual(swap_res.status_code, status.HTTP_200_OK, swap_res.content)
        self.assertEqual(swap_res.data['status'], AppointmentStatus.CONFIRMED)
        self.assertEqual(swap_res.data['slot_id'], str(self.slot_proposed.id))
        self.assertIsNone(swap_res.data['proposed_slot_id'])

        self.slot_initial.refresh_from_db()
        self.slot_proposed.refresh_from_db()
        self.assertFalse(self.slot_initial.is_booked)
        self.assertTrue(self.slot_proposed.is_booked)

    def test_reschedule_to_taken_or_other_lawyers_slot_returns_400(self):
        self.api.force_authenticate(user=self.lawyer_user_1)
        url = reverse('appointment-reschedule', args=[self.free_appt.id])

        taken_res = self.api.post(url, {'proposed_slot_id': str(self.slot_taken.id)}, format='json')
        self.assertEqual(taken_res.status_code, status.HTTP_400_BAD_REQUEST, taken_res.content)

        other_res = self.api.post(url, {'proposed_slot_id': str(self.slot_other_lawyer.id)}, format='json')
        self.assertEqual(other_res.status_code, status.HTTP_400_BAD_REQUEST, other_res.content)

    def test_another_lawyer_gets_404_and_client_gets_403(self):
        accept_url = reverse('appointment-accept', args=[self.free_appt.id])
        decline_url = reverse('appointment-decline', args=[self.free_appt.id])
        reschedule_url = reverse('appointment-reschedule', args=[self.free_appt.id])
        lawyer_list_url = reverse('lawyer-my-appointments')

        # Another lawyer gets 404 on actions and does not see appointment in list.
        self.api.force_authenticate(user=self.lawyer_user_2)
        self.assertEqual(self.api.post(accept_url).status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(
            self.api.post(decline_url, {'reason': 'Not my booking.'}, format='json').status_code,
            status.HTTP_404_NOT_FOUND,
        )
        self.assertEqual(
            self.api.post(reschedule_url, {'proposed_slot_id': str(self.slot_other_lawyer.id)}, format='json').status_code,
            status.HTTP_404_NOT_FOUND,
        )
        other_list = self.api.get(lawyer_list_url)
        self.assertEqual(other_list.status_code, status.HTTP_200_OK)
        self.assertNotIn(str(self.free_appt.id), [i['id'] for i in other_list.data['results']])

        # Client gets 403 on lawyer endpoints.
        self.api.force_authenticate(user=self.client_user)
        self.assertEqual(self.api.get(lawyer_list_url).status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.api.post(accept_url).status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(
            self.api.post(decline_url, {'reason': 'Client cannot decline.'}, format='json').status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.api.post(reschedule_url, {'proposed_slot_id': str(self.slot_proposed.id)}, format='json').status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_lawyer_my_appointments_lists_incoming_requests_with_client_name(self):
        self.api.force_authenticate(user=self.lawyer_user_1)
        res = self.api.get(reverse('lawyer-my-appointments'))
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        self.assertEqual(res.data['count'], 1)
        item = res.data['results'][0]
        self.assertEqual(item['id'], str(self.free_appt.id))
        self.assertEqual(item['client_name'], 'Ayesha Client')
