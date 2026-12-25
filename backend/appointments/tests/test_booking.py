"""
Tests for booking request, slot reservation, concurrency & hold expiry (SYS-28).

Runs against the real PostgreSQL schema (select_for_update, uq_appt_active_slot,
chk_lawyer_approved trigger, trg_appt_slot_sync trigger, expire_unpaid_holds()).
"""
from datetime import timedelta
from decimal import Decimal
from io import StringIO
import threading
from unittest.mock import patch

from django.core.management import call_command
from django.db import IntegrityError, connection, connections
from django.test import TestCase, TransactionTestCase, override_settings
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

PASSWORD = 'LawAid@123'


def _create_booking_fixtures(prefix='sys28'):
    now = timezone.now()
    client_1 = User.objects.create_user(
        email=f'{prefix}.client1@example.com',
        full_name='Client One',
        password=PASSWORD,
        role=UserRole.CLIENT,
        status=AccountStatus.ACTIVE,
    )
    cp_1 = ClientProfile.objects.create(user=client_1)

    client_2 = User.objects.create_user(
        email=f'{prefix}.client2@example.com',
        full_name='Client Two',
        password=PASSWORD,
        role=UserRole.CLIENT,
        status=AccountStatus.ACTIVE,
    )
    cp_2 = ClientProfile.objects.create(user=client_2)

    paid_lawyer_user = User.objects.create_user(
        email=f'{prefix}.paid@example.com',
        full_name='Adv. Paid',
        password=PASSWORD,
        role=UserRole.LAWYER,
        status=AccountStatus.ACTIVE,
    )
    paid_lawyer = LawyerProfile.objects.create(
        user=paid_lawyer_user,
        bar_council_no=f'{prefix.upper()}-101',
        consultation_fee=Decimal('2500.00'),
        offers_free_session=False,
        formats='video,audio',
        verification_status=VerificationStatus.APPROVED,
        verified_at=now,
    )

    free_lawyer_user = User.objects.create_user(
        email=f'{prefix}.free@example.com',
        full_name='Adv. Free',
        password=PASSWORD,
        role=UserRole.LAWYER,
        status=AccountStatus.ACTIVE,
    )
    free_lawyer = LawyerProfile.objects.create(
        user=free_lawyer_user,
        bar_council_no=f'{prefix.upper()}-102',
        consultation_fee=Decimal('0.00'),
        offers_free_session=False,
        formats='video,chat',
        verification_status=VerificationStatus.APPROVED,
        verified_at=now,
    )

    pending_lawyer_user = User.objects.create_user(
        email=f'{prefix}.pending@example.com',
        full_name='Adv. Pending',
        password=PASSWORD,
        role=UserRole.LAWYER,
        status=AccountStatus.PENDING_VERIFICATION,
    )
    pending_lawyer = LawyerProfile.objects.create(
        user=pending_lawyer_user,
        bar_council_no=f'{prefix.upper()}-999',
        consultation_fee=Decimal('1200.00'),
        formats='video',
        verification_status=VerificationStatus.PENDING,
    )

    paid_slot = AvailabilitySlot.objects.create(
        lawyer=paid_lawyer,
        starts_at=now + timedelta(days=2),
        ends_at=now + timedelta(days=2, minutes=30),
        formats='video,audio',
        is_booked=False,
    )
    free_slot = AvailabilitySlot.objects.create(
        lawyer=free_lawyer,
        starts_at=now + timedelta(days=2),
        ends_at=now + timedelta(days=2, minutes=30),
        formats='video,chat',
        is_booked=False,
    )
    past_slot = AvailabilitySlot.objects.create(
        lawyer=paid_lawyer,
        starts_at=now - timedelta(hours=3),
        ends_at=now - timedelta(hours=2, minutes=30),
        formats='video',
        is_booked=False,
    )
    pending_slot = AvailabilitySlot.objects.create(
        lawyer=pending_lawyer,
        starts_at=now + timedelta(days=3),
        ends_at=now + timedelta(days=3, minutes=30),
        formats='video',
        is_booked=False,
    )

    return {
        'now': now,
        'client_1': client_1,
        'client_2': client_2,
        'cp_1': cp_1,
        'cp_2': cp_2,
        'paid_lawyer': paid_lawyer,
        'free_lawyer': free_lawyer,
        'pending_lawyer': pending_lawyer,
        'paid_slot': paid_slot,
        'free_slot': free_slot,
        'past_slot': past_slot,
        'pending_slot': pending_slot,
    }


class BookingServiceTests(TestCase):
    def setUp(self):
        self.api = APIClient()
        self.fx = _create_booking_fixtures('sys28')
        self.url = reverse('appointment-list-create')

    def test_unapproved_lawyer_returns_400(self):
        self.api.force_authenticate(user=self.fx['client_1'])
        res = self.api.post(
            self.url,
            {
                'lawyer_id': str(self.fx['pending_lawyer'].user_id),
                'slot_id': str(self.fx['pending_slot'].id),
                'format': 'video',
            },
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, res.content)
        self.assertIn('detail', res.data)

    def test_unapproved_lawyer_db_trigger_returns_400(self):
        # Even if trigger fires at INSERT time, map check_violation -> 400.
        self.api.force_authenticate(user=self.fx['client_1'])
        with patch(
            'appointments.views.Appointment.objects.create',
            side_effect=IntegrityError('Lawyer is not verified and cannot be booked'),
        ):
            res = self.api.post(
                self.url,
                {
                    'lawyer_id': str(self.fx['paid_lawyer'].user_id),
                    'slot_id': str(self.fx['paid_slot'].id),
                    'format': 'video',
                },
                format='json',
            )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, res.content)
        self.assertIn('detail', res.data)

    @override_settings(APPOINTMENT_HOLD_MINUTES=20)
    def test_paid_booking_computes_fee_ignores_tampered_fields_and_sets_hold(self):
        self.api.force_authenticate(user=self.fx['client_1'])
        before = timezone.now()
        res = self.api.post(
            self.url,
            {
                'lawyer_id': str(self.fx['paid_lawyer'].user_id),
                'slot_id': str(self.fx['paid_slot'].id),
                'format': 'video',
                'issue_summary': 'Land dispute inquiry',
                # Must be ignored:
                'fee_amount': '0.00',
                'fee': '1.00',
                'status': 'confirmed',
            },
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.content)
        self.assertEqual(res.data['fee_amount'], '2500.00')
        self.assertFalse(res.data['is_free'])
        self.assertEqual(res.data['status'], AppointmentStatus.SLOT_RESERVED)
        self.assertIsNotNone(res.data['hold_expires_at'])

        # Check hold window reflects APPOINTMENT_HOLD_MINUTES setting (~20 min).
        appt = Appointment.objects.get(id=res.data['id'])
        delta_seconds = (appt.hold_expires_at - before).total_seconds()
        self.assertGreaterEqual(delta_seconds, 19 * 60)
        self.assertLessEqual(delta_seconds, 21 * 60)

        # Slot must now be marked booked.
        self.fx['paid_slot'].refresh_from_db()
        self.assertTrue(self.fx['paid_slot'].is_booked)

    def test_free_booking_goes_to_awaiting_lawyer_without_hold(self):
        self.api.force_authenticate(user=self.fx['client_1'])
        res = self.api.post(
            self.url,
            {
                'lawyer_id': str(self.fx['free_lawyer'].user_id),
                'slot_id': str(self.fx['free_slot'].id),
                'format': 'chat',
                'issue_summary': 'Initial free consultation',
                # Must be ignored:
                'fee_amount': '9999.00',
                'status': 'confirmed',
            },
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.content)
        self.assertEqual(res.data['fee_amount'], '0.00')
        self.assertTrue(res.data['is_free'])
        self.assertEqual(res.data['status'], AppointmentStatus.AWAITING_LAWYER)
        self.assertIsNone(res.data['hold_expires_at'])

    def test_wrong_format_past_slot_and_other_lawyers_slot_return_400(self):
        self.api.force_authenticate(user=self.fx['client_1'])

        # Format not offered by paid_slot (video, audio only)
        bad_fmt = self.api.post(
            self.url,
            {
                'lawyer_id': str(self.fx['paid_lawyer'].user_id),
                'slot_id': str(self.fx['paid_slot'].id),
                'format': 'in_person',
            },
            format='json',
        )
        self.assertEqual(bad_fmt.status_code, status.HTTP_400_BAD_REQUEST, bad_fmt.content)
        self.assertIn('format', bad_fmt.data)

        # Past slot
        past_res = self.api.post(
            self.url,
            {
                'lawyer_id': str(self.fx['paid_lawyer'].user_id),
                'slot_id': str(self.fx['past_slot'].id),
                'format': 'video',
            },
            format='json',
        )
        self.assertEqual(past_res.status_code, status.HTTP_400_BAD_REQUEST, past_res.content)
        self.assertIn('slot_id', past_res.data)

        # Slot belonging to free_lawyer submitted with paid_lawyer
        mismatch = self.api.post(
            self.url,
            {
                'lawyer_id': str(self.fx['paid_lawyer'].user_id),
                'slot_id': str(self.fx['free_slot'].id),
                'format': 'video',
            },
            format='json',
        )
        self.assertEqual(mismatch.status_code, status.HTTP_400_BAD_REQUEST, mismatch.content)
        self.assertIn('slot_id', mismatch.data)

    def test_expire_holds_command_frees_slot_for_rebooking(self):
        self.api.force_authenticate(user=self.fx['client_1'])
        first = self.api.post(
            self.url,
            {
                'lawyer_id': str(self.fx['paid_lawyer'].user_id),
                'slot_id': str(self.fx['paid_slot'].id),
                'format': 'video',
            },
            format='json',
        )
        self.assertEqual(first.status_code, status.HTTP_201_CREATED)

        # Force hold expiration in the DB.
        Appointment.objects.filter(id=first.data['id']).update(
            hold_expires_at=timezone.now() - timedelta(minutes=1)
        )

        # Management command calls expire_unpaid_holds() and frees the slot.
        out = StringIO()
        call_command('expire_holds', stdout=out)
        self.assertIn('Expired 1', out.getvalue())

        appt = Appointment.objects.get(id=first.data['id'])
        self.assertEqual(appt.status, AppointmentStatus.EXPIRED)
        self.fx['paid_slot'].refresh_from_db()
        self.assertFalse(self.fx['paid_slot'].is_booked)

        # Another client can now book the freed slot.
        self.api.force_authenticate(user=self.fx['client_2'])
        rebook = self.api.post(
            self.url,
            {
                'lawyer_id': str(self.fx['paid_lawyer'].user_id),
                'slot_id': str(self.fx['paid_slot'].id),
                'format': 'audio',
            },
            format='json',
        )
        self.assertEqual(rebook.status_code, status.HTTP_201_CREATED, rebook.content)

    def test_stale_hold_auto_expired_on_new_booking_request(self):
        self.api.force_authenticate(user=self.fx['client_1'])
        first = self.api.post(
            self.url,
            {
                'lawyer_id': str(self.fx['paid_lawyer'].user_id),
                'slot_id': str(self.fx['paid_slot'].id),
                'format': 'video',
            },
            format='json',
        )
        self.assertEqual(first.status_code, status.HTTP_201_CREATED)
        Appointment.objects.filter(id=first.data['id']).update(
            hold_expires_at=timezone.now() - timedelta(seconds=30)
        )

        # Without manually running expire_holds, the next booking request expires it first.
        self.api.force_authenticate(user=self.fx['client_2'])
        second = self.api.post(
            self.url,
            {
                'lawyer_id': str(self.fx['paid_lawyer'].user_id),
                'slot_id': str(self.fx['paid_slot'].id),
                'format': 'video',
            },
            format='json',
        )
        self.assertEqual(second.status_code, status.HTTP_201_CREATED, second.content)
        self.assertEqual(Appointment.objects.get(id=first.data['id']).status, AppointmentStatus.EXPIRED)


class BookingConcurrencyTests(TransactionTestCase):
    """True multi-threaded concurrency test against PostgreSQL select_for_update + unique index."""

    def setUp(self):
        self.fx = _create_booking_fixtures('sys28c')
        self.url = reverse('appointment-list-create')

    def _fixture_teardown(self):
        # db/schema.sql owns DDL and includes unmanaged tables (e.g. cases -> courts)
        # and no django_admin_log table, so tearDown() removes our test rows explicitly.
        pass

    def tearDown(self):
        # Clean up only rows created by this test so seeded schema tables stay intact.
        user_ids = [
            str(self.fx['client_1'].id),
            str(self.fx['client_2'].id),
            str(self.fx['paid_lawyer'].user_id),
            str(self.fx['free_lawyer'].user_id),
            str(self.fx['pending_lawyer'].user_id),
        ]
        with connection.cursor() as cur:
            cur.execute('DELETE FROM appointments WHERE lawyer_id = ANY(%s::uuid[])', [user_ids])
            cur.execute('DELETE FROM lawyer_availability_slots WHERE lawyer_id = ANY(%s::uuid[])', [user_ids])
            cur.execute('DELETE FROM lawyer_profiles WHERE user_id = ANY(%s::uuid[])', [user_ids])
            cur.execute('DELETE FROM client_profiles WHERE user_id = ANY(%s::uuid[])', [user_ids])
            cur.execute('DELETE FROM users WHERE id = ANY(%s::uuid[])', [user_ids])
        connections.close_all()

    def test_concurrent_bookings_same_slot_one_201_one_409(self):
        if connection.vendor != 'postgresql':
            self.skipTest('Concurrency test requires PostgreSQL row-level locking.')

        barrier = threading.Barrier(2)
        results = []
        errors = []
        lock = threading.Lock()

        payload = {
            'lawyer_id': str(self.fx['paid_lawyer'].user_id),
            'slot_id': str(self.fx['paid_slot'].id),
            'format': 'video',
            'issue_summary': 'Concurrent booking race test',
        }

        def book(user):
            try:
                client = APIClient()
                client.force_authenticate(user=user)
                barrier.wait(timeout=10)
                res = client.post(self.url, payload, format='json')
                with lock:
                    results.append(res.status_code)
            except Exception as exc:
                with lock:
                    errors.append(exc)
            finally:
                connections.close_all()

        t1 = threading.Thread(target=book, args=(self.fx['client_1'],))
        t2 = threading.Thread(target=book, args=(self.fx['client_2'],))
        t1.start()
        t2.start()
        t1.join(timeout=20)
        t2.join(timeout=20)

        self.assertEqual(errors, [], f'Unexpected thread errors: {errors}')
        self.assertEqual(sorted(results), [status.HTTP_201_CREATED, status.HTTP_409_CONFLICT])
        self.assertEqual(
            Appointment.objects.filter(slot_id=self.fx['paid_slot'].id).count(),
            1,
        )
