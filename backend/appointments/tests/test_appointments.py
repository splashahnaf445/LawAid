"""
Tests for Client Appointments & Availability (`/api/v1/` and `/api/`).

Covers required acceptance criteria:
  1. Free slots listing (unbooked future slots of approved lawyers only)
  2. Double booking prevention (409 Conflict; slot freed after cancel)
  3. New booking shows as pending (`slot_reserved` / `awaiting_lawyer`, `ui_status='pending'`)
  4. Cancel only works before `scheduled_start` (cancel after start -> 409)
  5. Ownership enforcement (client sees/cancels only their own appointments)
  6. Upcoming / Past tab filtering & status filter
  7. Format validation (`video`/`audio`/`chat`/`in_person` accepted, `online` rejected)
  8. Both `/api/` and `/api/v1/` URL prefixes
"""
from datetime import timedelta
from decimal import Decimal

from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from accounts.models import AccountStatus, ClientProfile, User, UserRole
from appointments.db.models import (
    Appointment,
    AppointmentStatus,
    AppointmentStatusHistory,
    ConsultationFormat,
    LawyerAvailabilitySlot,
)
from lawyers.models import LawyerProfile, VerificationStatus

PASSWORD = 'LawAid@123'


class ClientAppointmentsAPITests(APITestCase):
    def setUp(self):
        # Clients
        self.client_a_user = User.objects.create_user(
            email='client.a@example.com',
            full_name='Client Alpha',
            password=PASSWORD,
            role=UserRole.CLIENT,
            status=AccountStatus.ACTIVE,
        )
        self.client_a = ClientProfile.objects.create(user=self.client_a_user)

        self.client_b_user = User.objects.create_user(
            email='client.b@example.com',
            full_name='Client Beta',
            password=PASSWORD,
            role=UserRole.CLIENT,
            status=AccountStatus.ACTIVE,
        )
        self.client_b = ClientProfile.objects.create(user=self.client_b_user)

        # Admin
        self.admin_user = User.objects.create_user(
            email='admin.appt@example.com',
            full_name='Admin User',
            password=PASSWORD,
            role=UserRole.ADMIN,
            status=AccountStatus.ACTIVE,
        )

        # Approved paid lawyer
        self.lawyer_user = User.objects.create_user(
            email='lawyer.paid@example.com',
            full_name='Rafiqul Islam',
            password=PASSWORD,
            role=UserRole.LAWYER,
            status=AccountStatus.ACTIVE,
        )
        self.lawyer = LawyerProfile.objects.create(
            user=self.lawyer_user,
            bar_council_no='SC-7841',
            verification_status=VerificationStatus.APPROVED,
            consultation_fee=Decimal('1500.00'),
            offers_free_session=False,
        )

        # Approved free-consultation lawyer
        self.free_lawyer_user = User.objects.create_user(
            email='lawyer.free@example.com',
            full_name='Tahmid Hasan',
            password=PASSWORD,
            role=UserRole.LAWYER,
            status=AccountStatus.ACTIVE,
        )
        self.free_lawyer = LawyerProfile.objects.create(
            user=self.free_lawyer_user,
            bar_council_no='SC-5120',
            verification_status=VerificationStatus.APPROVED,
            consultation_fee=Decimal('0.00'),
            offers_free_session=True,
        )

        # Pending (unverified) lawyer
        self.pending_lawyer_user = User.objects.create_user(
            email='lawyer.pending@example.com',
            full_name='Farhan Chowdhury',
            password=PASSWORD,
            role=UserRole.LAWYER,
            status=AccountStatus.ACTIVE,
        )
        self.pending_lawyer = LawyerProfile.objects.create(
            user=self.pending_lawyer_user,
            bar_council_no='DH-4412',
            verification_status=VerificationStatus.PENDING,
            consultation_fee=Decimal('1000.00'),
        )

        # Slots
        now = timezone.now()
        self.future_slot = LawyerAvailabilitySlot.objects.create(
            lawyer=self.lawyer,
            starts_at=now + timedelta(days=2),
            ends_at=now + timedelta(days=2, minutes=45),
            formats='video,audio,chat,in_person',
            is_booked=False,
        )
        self.future_slot_2 = LawyerAvailabilitySlot.objects.create(
            lawyer=self.lawyer,
            starts_at=now + timedelta(days=3),
            ends_at=now + timedelta(days=3, minutes=45),
            formats='video,audio',
            is_booked=False,
        )
        self.past_slot = LawyerAvailabilitySlot.objects.create(
            lawyer=self.lawyer,
            starts_at=now - timedelta(days=1),
            ends_at=now - timedelta(days=1) + timedelta(minutes=45),
            formats='video,audio,chat',
            is_booked=False,
        )
        self.free_slot = LawyerAvailabilitySlot.objects.create(
            lawyer=self.free_lawyer,
            starts_at=now + timedelta(days=2, hours=2),
            ends_at=now + timedelta(days=2, hours=2, minutes=30),
            formats='video,chat',
            is_booked=False,
        )

        self.list_create_v1 = reverse('appointments_v1:appointments-list-create')
        self.list_create_legacy = reverse('appointments:appointments-list-create')

    def _slots_url(self, lawyer_id, namespace='slots_v1'):
        return reverse(f'{namespace}:lawyer-open-slots', args=[lawyer_id])

    def _detail_url(self, appt_id, namespace='appointments_v1'):
        return reverse(f'{namespace}:appointments-detail', args=[appt_id])

    def _cancel_url(self, appt_id, namespace='appointments_v1'):
        return reverse(f'{namespace}:appointments-cancel', args=[appt_id])

    def _history_url(self, appt_id, namespace='appointments_v1'):
        return reverse(f'{namespace}:appointments-history', args=[appt_id])

    # ------------------------------------------------------------------
    # Slots tests
    # ------------------------------------------------------------------
    def test_open_slots_returns_only_future_unbooked_slots_for_approved_lawyer(self):
        # Also verify both /api/v1 and /api/ work.
        for ns in ('slots_v1', 'slots'):
            res = self.client.get(self._slots_url(self.lawyer.user_id, namespace=ns))
            self.assertEqual(res.status_code, 200, res.content)
            ids = {row['id'] for row in res.data}
            self.assertIn(str(self.future_slot.id), ids)
            self.assertIn(str(self.future_slot_2.id), ids)
            self.assertNotIn(str(self.past_slot.id), ids)

    def test_open_slots_hides_unverified_lawyer(self):
        res = self.client.get(self._slots_url(self.pending_lawyer.user_id))
        self.assertEqual(res.status_code, 404)

    # ------------------------------------------------------------------
    # Booking & Double-Booking tests
    # ------------------------------------------------------------------
    def test_booking_paid_and_free_slots_show_as_pending(self):
        self.client.force_authenticate(user=self.client_a_user)

        # Paid lawyer -> slot_reserved (ui_status='pending')
        res = self.client.post(
            self.list_create_v1,
            {
                'lawyer_id': str(self.lawyer.user_id),
                'slot_id': str(self.future_slot.id),
                'format': ConsultationFormat.VIDEO,
                'issue_summary': 'Property boundary notice advice needed.',
            },
            format='json',
        )
        self.assertEqual(res.status_code, 201, res.content)
        self.assertEqual(res.data['status'], AppointmentStatus.SLOT_RESERVED)
        self.assertEqual(res.data['ui_status'], 'pending')
        self.assertIsNotNone(res.data['hold_expires_at'])
        self.assertEqual(res.data['format_mode'], 'online')

        # Free lawyer -> awaiting_lawyer (ui_status='pending')
        res_free = self.client.post(
            self.list_create_legacy,
            {
                'lawyer_id': str(self.free_lawyer.user_id),
                'slot_id': str(self.free_slot.id),
                'format': ConsultationFormat.CHAT,
                'issue_summary': 'Quick labor law question.',
            },
            format='json',
        )
        self.assertEqual(res_free.status_code, 201, res_free.content)
        self.assertEqual(res_free.data['status'], AppointmentStatus.AWAITING_LAWYER)
        self.assertEqual(res_free.data['ui_status'], 'pending')
        self.assertTrue(res_free.data['is_free'])
        self.assertIsNone(res_free.data['hold_expires_at'])

    def test_double_booking_same_slot_is_rejected_with_409(self):
        self.client.force_authenticate(user=self.client_a_user)
        payload = {
            'lawyer_id': str(self.lawyer.user_id),
            'slot_id': str(self.future_slot.id),
            'format': ConsultationFormat.VIDEO,
            'issue_summary': 'First booking attempt.',
        }
        first = self.client.post(self.list_create_v1, payload, format='json')
        self.assertEqual(first.status_code, 201, first.content)

        # Same client tries again
        second = self.client.post(self.list_create_v1, payload, format='json')
        self.assertEqual(second.status_code, 409)

        # Different client tries to book the same slot
        self.client.force_authenticate(user=self.client_b_user)
        third = self.client.post(self.list_create_v1, payload, format='json')
        self.assertEqual(third.status_code, 409)

        # Only one active appointment exists for this slot
        self.assertEqual(Appointment.objects.filter(slot=self.future_slot).count(), 1)

        # Slot no longer appears in open slots
        slots_res = self.client.get(self._slots_url(self.lawyer.user_id))
        slot_ids = {s['id'] for s in slots_res.data}
        self.assertNotIn(str(self.future_slot.id), slot_ids)

    def test_invalid_format_online_is_rejected(self):
        self.client.force_authenticate(user=self.client_a_user)
        res = self.client.post(
            self.list_create_v1,
            {
                'lawyer_id': str(self.lawyer.user_id),
                'slot_id': str(self.future_slot.id),
                'format': 'online',  # Must use schema enum video/audio/chat/in_person
                'issue_summary': 'Wrong format name test.',
            },
            format='json',
        )
        self.assertEqual(res.status_code, 400)

    def test_unsupported_slot_format_is_rejected(self):
        self.client.force_authenticate(user=self.client_a_user)
        res = self.client.post(
            self.list_create_v1,
            {
                'lawyer_id': str(self.lawyer.user_id),
                'slot_id': str(self.future_slot_2.id),  # supports only video,audio
                'format': ConsultationFormat.IN_PERSON,
                'issue_summary': 'Unsupported format test.',
            },
            format='json',
        )
        self.assertEqual(res.status_code, 400)

    def test_booking_unverified_lawyer_is_rejected(self):
        pending_slot = LawyerAvailabilitySlot.objects.create(
            lawyer=self.pending_lawyer,
            starts_at=timezone.now() + timedelta(days=2),
            ends_at=timezone.now() + timedelta(days=2, minutes=30),
            formats='video',
        )
        self.client.force_authenticate(user=self.client_a_user)
        res = self.client.post(
            self.list_create_v1,
            {
                'lawyer_id': str(self.pending_lawyer.user_id),
                'slot_id': str(pending_slot.id),
                'format': ConsultationFormat.VIDEO,
            },
            format='json',
        )
        self.assertEqual(res.status_code, 409)

    def test_lawyer_role_cannot_book_appointment(self):
        self.client.force_authenticate(user=self.lawyer_user)
        res = self.client.post(
            self.list_create_v1,
            {
                'lawyer_id': str(self.lawyer.user_id),
                'slot_id': str(self.future_slot.id),
                'format': ConsultationFormat.VIDEO,
            },
            format='json',
        )
        self.assertEqual(res.status_code, 403)

    # ------------------------------------------------------------------
    # Cancellation tests
    # ------------------------------------------------------------------
    def test_cancel_before_start_succeeds_and_frees_slot(self):
        self.client.force_authenticate(user=self.client_a_user)
        booked = self.client.post(
            self.list_create_v1,
            {
                'lawyer_id': str(self.lawyer.user_id),
                'slot_id': str(self.future_slot.id),
                'format': ConsultationFormat.IN_PERSON,
                'issue_summary': 'Chamber visit request.',
            },
            format='json',
        )
        appt_id = booked.data['id']

        cancelled = self.client.post(
            self._cancel_url(appt_id),
            {'reason': 'Schedule conflict with another commitment.'},
            format='json',
        )
        self.assertEqual(cancelled.status_code, 200, cancelled.content)
        self.assertEqual(cancelled.data['status'], AppointmentStatus.CANCELLED)
        self.assertEqual(cancelled.data['ui_status'], 'cancelled')
        self.assertEqual(cancelled.data['cancelled_by'], str(self.client_a_user.id))

        # Slot is freed and can now be booked by client B
        self.client.force_authenticate(user=self.client_b_user)
        rebooked = self.client.post(
            self.list_create_v1,
            {
                'lawyer_id': str(self.lawyer.user_id),
                'slot_id': str(self.future_slot.id),
                'format': ConsultationFormat.VIDEO,
                'issue_summary': 'Rebooking freed slot.',
            },
            format='json',
        )
        self.assertEqual(rebooked.status_code, 201, rebooked.content)

    def test_cancel_after_start_time_is_rejected_with_409(self):
        now = timezone.now()
        started_appt = Appointment.objects.create(
            client=self.client_a,
            lawyer=self.lawyer,
            slot=None,
            format=ConsultationFormat.VIDEO,
            status=AppointmentStatus.CONFIRMED,
            scheduled_start=now - timedelta(minutes=10),
            scheduled_end=now + timedelta(minutes=20),
            issue_summary='Consultation already started.',
            fee_amount=Decimal('1500.00'),
        )
        self.client.force_authenticate(user=self.client_a_user)
        res = self.client.post(
            self._cancel_url(started_appt.id),
            {'reason': 'Attempting to cancel after start time.'},
            format='json',
        )
        self.assertEqual(res.status_code, 409)
        started_appt.refresh_from_db()
        self.assertEqual(started_appt.status, AppointmentStatus.CONFIRMED)

    def test_cancel_short_reason_returns_400(self):
        self.client.force_authenticate(user=self.client_a_user)
        booked = self.client.post(
            self.list_create_v1,
            {
                'lawyer_id': str(self.lawyer.user_id),
                'slot_id': str(self.future_slot.id),
                'format': ConsultationFormat.VIDEO,
            },
            format='json',
        )
        res = self.client.post(
            self._cancel_url(booked.data['id']),
            {'reason': 'no'},
            format='json',
        )
        self.assertEqual(res.status_code, 400)

    # ------------------------------------------------------------------
    # Ownership & Tabs tests
    # ------------------------------------------------------------------
    def test_ownership_client_sees_and_cancels_only_own_appointments(self):
        now = timezone.now()
        appt_a = Appointment.objects.create(
            client=self.client_a,
            lawyer=self.lawyer,
            slot=None,
            format=ConsultationFormat.VIDEO,
            status=AppointmentStatus.CONFIRMED,
            scheduled_start=now + timedelta(days=1),
            scheduled_end=now + timedelta(days=1, minutes=30),
            fee_amount=Decimal('1500.00'),
        )
        appt_b = Appointment.objects.create(
            client=self.client_b,
            lawyer=self.lawyer,
            slot=None,
            format=ConsultationFormat.AUDIO,
            status=AppointmentStatus.CONFIRMED,
            scheduled_start=now + timedelta(days=2),
            scheduled_end=now + timedelta(days=2, minutes=30),
            fee_amount=Decimal('1500.00'),
        )

        # Client A lists appointments -> only appt_a
        self.client.force_authenticate(user=self.client_a_user)
        list_res = self.client.get(self.list_create_v1)
        self.assertEqual(list_res.status_code, 200)
        listed_ids = {item['id'] for item in list_res.data['results']}
        self.assertEqual(listed_ids, {str(appt_a.id)})

        # Client A cannot view Client B's detail, history, or cancel it
        self.assertEqual(self.client.get(self._detail_url(appt_b.id)).status_code, 403)
        self.assertEqual(self.client.get(self._history_url(appt_b.id)).status_code, 403)
        self.assertEqual(
            self.client.post(
                self._cancel_url(appt_b.id),
                {'reason': 'Trying to cancel another client booking.'},
                format='json',
            ).status_code,
            403,
        )

        # Admin can list both
        self.client.force_authenticate(user=self.admin_user)
        admin_res = self.client.get(self.list_create_v1)
        self.assertEqual(admin_res.status_code, 200)
        admin_ids = {item['id'] for item in admin_res.data['results']}
        self.assertEqual(admin_ids, {str(appt_a.id), str(appt_b.id)})

    def test_upcoming_and_past_tabs(self):
        now = timezone.now()
        upcoming = Appointment.objects.create(
            client=self.client_a,
            lawyer=self.lawyer,
            slot=None,
            format=ConsultationFormat.VIDEO,
            status=AppointmentStatus.CONFIRMED,
            scheduled_start=now + timedelta(days=1),
            scheduled_end=now + timedelta(days=1, minutes=30),
            fee_amount=Decimal('1500.00'),
        )
        past = Appointment.objects.create(
            client=self.client_a,
            lawyer=self.lawyer,
            slot=None,
            format=ConsultationFormat.AUDIO,
            status=AppointmentStatus.COMPLETED,
            scheduled_start=now - timedelta(days=3),
            scheduled_end=now - timedelta(days=3) + timedelta(minutes=30),
            fee_amount=Decimal('1500.00'),
        )
        AppointmentStatusHistory.objects.create(
            appointment=upcoming,
            from_status=None,
            to_status=AppointmentStatus.CONFIRMED,
            changed_by=self.lawyer_user,
        )

        self.client.force_authenticate(user=self.client_a_user)
        up_res = self.client.get(f'{self.list_create_v1}?tab=upcoming')
        self.assertEqual([i['id'] for i in up_res.data['results']], [str(upcoming.id)])

        past_res = self.client.get(f'{self.list_create_v1}?tab=past')
        self.assertEqual([i['id'] for i in past_res.data['results']], [str(past.id)])

        hist_res = self.client.get(self._history_url(upcoming.id))
        self.assertEqual(hist_res.status_code, 200)
        self.assertEqual(len(hist_res.data), 1)
