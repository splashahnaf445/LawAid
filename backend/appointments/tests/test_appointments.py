"""
Tests for the appointments foundation (SYS-90).

Covers:
- module imports and schema-aligned fields (no platform_fee / lawyer_net / sos_urgent)
- 401 without authentication on both /api/v1/appointments/ and /api/v1/lawyers/<id>/slots/
- 200 for owner (list & detail) and authenticated slots lookup
- strict row-level scoping: client/lawyer only see their own rows; others get 404
- server-controlled fields (status, fee_amount, fee, client_id, is_sos) sent in POST are ignored
- explicit write restrictions: PUT/PATCH/DELETE return 405
- booking a taken slot returns HTTP 409 with a clear error message
"""
from datetime import timedelta
from decimal import Decimal
import importlib

from django.db import IntegrityError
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

PASSWORD = 'LawAid@123'


class AppointmentsModuleAndSchemaTests(TestCase):
    """Ensure appointments modules import cleanly and match db/schema.sql."""

    def test_modules_import(self):
        for mod_name in (
            'appointments.models',
            'appointments.serializers',
            'appointments.views',
            'appointments.urls',
        ):
            mod = importlib.import_module(mod_name)
            self.assertIsNotNone(mod)

    def test_appointment_model_matches_schema_columns(self):
        field_names = {f.name for f in Appointment._meta.get_fields()}
        self.assertEqual(Appointment._meta.db_table, 'appointments')
        self.assertIn('format', field_names)
        self.assertIn('fee_amount', field_names)
        self.assertIn('is_free', field_names)
        self.assertIn('is_sos', field_names)
        # Disallowed invented columns from older draft.
        self.assertNotIn('platform_fee', field_names)
        self.assertNotIn('lawyer_net', field_names)
        self.assertNotIn('sos_urgent', field_names)

        # Ensure ConsultationFormat enum matches db/schema.sql verbatim.
        self.assertEqual(
            list(ConsultationFormat.values),
            ['video', 'audio', 'chat', 'in_person'],
        )
        self.assertEqual(AvailabilitySlot._meta.db_table, 'lawyer_availability_slots')


class AppointmentsAPITests(TestCase):
    """Endpoint, authorization, scoping, read-only field, and 409 conflict tests."""

    def setUp(self):
        self.api = APIClient()
        now = timezone.now()

        # Clients
        self.client_user_1 = User.objects.create_user(
            email='client1.sys90@example.com',
            full_name='Client One',
            password=PASSWORD,
            role=UserRole.CLIENT,
            status=AccountStatus.ACTIVE,
        )
        self.client_profile_1 = ClientProfile.objects.create(user=self.client_user_1)

        self.client_user_2 = User.objects.create_user(
            email='client2.sys90@example.com',
            full_name='Client Two',
            password=PASSWORD,
            role=UserRole.CLIENT,
            status=AccountStatus.ACTIVE,
        )
        self.client_profile_2 = ClientProfile.objects.create(user=self.client_user_2)

        # Approved lawyer
        self.lawyer_user_1 = User.objects.create_user(
            email='lawyer1.sys90@example.com',
            full_name='Adv. Verified One',
            password=PASSWORD,
            role=UserRole.LAWYER,
            status=AccountStatus.ACTIVE,
        )
        self.lawyer_profile_1 = LawyerProfile.objects.create(
            user=self.lawyer_user_1,
            bar_council_no='SYS90-1001',
            consultation_fee=Decimal('2500.00'),
            formats='video,audio,chat',
            verification_status=VerificationStatus.APPROVED,
            verified_at=now,
        )

        # Second approved lawyer (used to verify lawyer scoping)
        self.lawyer_user_2 = User.objects.create_user(
            email='lawyer2.sys90@example.com',
            full_name='Adv. Verified Two',
            password=PASSWORD,
            role=UserRole.LAWYER,
            status=AccountStatus.ACTIVE,
        )
        self.lawyer_profile_2 = LawyerProfile.objects.create(
            user=self.lawyer_user_2,
            bar_council_no='SYS90-1002',
            consultation_fee=Decimal('1500.00'),
            formats='video,audio',
            verification_status=VerificationStatus.APPROVED,
            verified_at=now,
        )

        # Pending (unverified) lawyer
        self.pending_lawyer_user = User.objects.create_user(
            email='pending.sys90@example.com',
            full_name='Adv. Pending',
            password=PASSWORD,
            role=UserRole.LAWYER,
            status=AccountStatus.PENDING_VERIFICATION,
        )
        self.pending_lawyer_profile = LawyerProfile.objects.create(
            user=self.pending_lawyer_user,
            bar_council_no='SYS90-9999',
            consultation_fee=Decimal('1000.00'),
            formats='video',
            verification_status=VerificationStatus.PENDING,
        )

        # Availability slots
        self.open_slot = AvailabilitySlot.objects.create(
            lawyer=self.lawyer_profile_1,
            starts_at=now + timedelta(days=2),
            ends_at=now + timedelta(days=2, minutes=30),
            formats='video,audio,chat',
            is_booked=False,
        )
        self.booked_slot = AvailabilitySlot.objects.create(
            lawyer=self.lawyer_profile_1,
            starts_at=now + timedelta(days=3),
            ends_at=now + timedelta(days=3, minutes=30),
            formats='video,audio',
            is_booked=True,
        )
        self.past_slot = AvailabilitySlot.objects.create(
            lawyer=self.lawyer_profile_1,
            starts_at=now - timedelta(days=1),
            ends_at=now - timedelta(days=1) + timedelta(minutes=30),
            formats='video',
            is_booked=False,
        )

        # Existing appointments
        self.appt_client_1 = Appointment.objects.create(
            client=self.client_profile_1,
            lawyer=self.lawyer_profile_1,
            slot=self.booked_slot,
            format=ConsultationFormat.VIDEO,
            status=AppointmentStatus.CONFIRMED,
            scheduled_start=self.booked_slot.starts_at,
            scheduled_end=self.booked_slot.ends_at,
            fee_amount=Decimal('2500.00'),
        )
        self.appt_client_2 = Appointment.objects.create(
            client=self.client_profile_2,
            lawyer=self.lawyer_profile_2,
            slot=None,
            format=ConsultationFormat.AUDIO,
            status=AppointmentStatus.CONFIRMED,
            scheduled_start=now + timedelta(days=4),
            scheduled_end=now + timedelta(days=4, minutes=30),
            fee_amount=Decimal('1500.00'),
        )

        self.list_url = reverse('appointment-list-create')
        self.slots_url = reverse('lawyer-open-slots', args=[self.lawyer_profile_1.user_id])

    def test_endpoints_require_authentication(self):
        detail_url = reverse('appointment-detail', args=[self.appt_client_1.id])
        self.assertEqual(self.api.get(self.list_url).status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(self.api.post(self.list_url, {}).status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(self.api.get(detail_url).status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(self.api.get(self.slots_url).status_code, status.HTTP_401_UNAUTHORIZED)

    def test_list_and_detail_return_200_for_owner(self):
        self.api.force_authenticate(user=self.client_user_1)

        list_res = self.api.get(self.list_url)
        self.assertEqual(list_res.status_code, status.HTTP_200_OK, list_res.content)
        ids = [item['id'] for item in list_res.data['results']]
        self.assertEqual(ids, [str(self.appt_client_1.id)])

        detail_url = reverse('appointment-detail', args=[self.appt_client_1.id])
        detail_res = self.api.get(detail_url)
        self.assertEqual(detail_res.status_code, status.HTTP_200_OK)
        self.assertEqual(detail_res.data['id'], str(self.appt_client_1.id))
        self.assertEqual(detail_res.data['format'], 'video')
        self.assertEqual(detail_res.data['fee_amount'], '2500.00')
        self.assertFalse(detail_res.data['is_free'])

    def test_lawyer_sees_only_own_appointments(self):
        self.api.force_authenticate(user=self.lawyer_user_1)

        list_res = self.api.get(self.list_url)
        self.assertEqual(list_res.status_code, status.HTTP_200_OK)
        ids = [item['id'] for item in list_res.data['results']]
        self.assertEqual(ids, [str(self.appt_client_1.id)])

        other_detail_url = reverse('appointment-detail', args=[self.appt_client_2.id])
        self.assertEqual(self.api.get(other_detail_url).status_code, status.HTTP_404_NOT_FOUND)

    def test_client_cannot_see_another_clients_appointment(self):
        self.api.force_authenticate(user=self.client_user_1)
        other_detail_url = reverse('appointment-detail', args=[self.appt_client_2.id])
        res = self.api.get(other_detail_url)
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)

        list_res = self.api.get(self.list_url)
        ids = [item['id'] for item in list_res.data['results']]
        self.assertNotIn(str(self.appt_client_2.id), ids)

    def test_slots_endpoint_returns_only_free_future_slots(self):
        self.api.force_authenticate(user=self.client_user_1)
        res = self.api.get(self.slots_url)
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        slot_ids = [s['id'] for s in res.data]
        self.assertEqual(slot_ids, [str(self.open_slot.id)])
        self.assertEqual(res.data[0]['formats'], ['video', 'audio', 'chat'])
        self.assertFalse(res.data[0]['is_booked'])

    def test_unverified_lawyers_slots_hidden_from_clients(self):
        self.api.force_authenticate(user=self.client_user_1)
        pending_url = reverse('lawyer-open-slots', args=[self.pending_lawyer_profile.user_id])
        self.assertEqual(self.api.get(pending_url).status_code, status.HTTP_404_NOT_FOUND)

    def test_status_and_fee_in_post_request_are_ignored(self):
        self.api.force_authenticate(user=self.client_user_1)
        payload = {
            'lawyer_id': str(self.lawyer_profile_1.user_id),
            'slot_id': str(self.open_slot.id),
            'format': 'video',
            'issue_summary': 'Property boundary consultation',
            # Tampered server-controlled fields — must be ignored!
            'status': 'confirmed',
            'fee_amount': '0.00',
            'fee': '1.00',
            'is_sos': True,
            'ai_recommended': True,
            'client_id': str(self.client_user_2.id),
        }
        res = self.api.post(self.list_url, payload, format='json')
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.content)
        self.assertEqual(res.data['status'], AppointmentStatus.SLOT_RESERVED)
        self.assertEqual(res.data['fee_amount'], '2500.00')
        self.assertFalse(res.data['is_free'])
        self.assertFalse(res.data['is_sos'])
        self.assertFalse(res.data['ai_recommended'])
        self.assertEqual(res.data['client_id'], str(self.client_user_1.id))
        self.assertIsNotNone(res.data['hold_expires_at'])

    def test_booking_taken_slot_returns_409(self):
        self.api.force_authenticate(user=self.client_user_2)
        payload = {
            'lawyer_id': str(self.lawyer_profile_1.user_id),
            'slot_id': str(self.booked_slot.id),
            'format': 'video',
        }
        res = self.api.post(self.list_url, payload, format='json')
        self.assertEqual(res.status_code, status.HTTP_409_CONFLICT, res.content)
        self.assertIn('detail', res.data)

    def test_double_booking_same_slot_returns_409(self):
        self.api.force_authenticate(user=self.client_user_1)
        payload = {
            'lawyer_id': str(self.lawyer_profile_1.user_id),
            'slot_id': str(self.open_slot.id),
            'format': 'video',
        }
        first = self.api.post(self.list_url, payload, format='json')
        self.assertEqual(first.status_code, status.HTTP_201_CREATED, first.content)

        self.api.force_authenticate(user=self.client_user_2)
        second = self.api.post(self.list_url, payload, format='json')
        self.assertEqual(second.status_code, status.HTTP_409_CONFLICT, second.content)
        self.assertIn('detail', second.data)

    def test_past_slot_returns_400(self):
        self.api.force_authenticate(user=self.client_user_1)
        payload = {
            'lawyer_id': str(self.lawyer_profile_1.user_id),
            'slot_id': str(self.past_slot.id),
            'format': 'video',
        }
        res = self.api.post(self.list_url, payload, format='json')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, res.content)

    def test_generic_update_and_delete_are_disabled(self):
        self.api.force_authenticate(user=self.client_user_1)
        detail_url = reverse('appointment-detail', args=[self.appt_client_1.id])
        self.assertEqual(
            self.api.patch(detail_url, {'status': 'completed'}, format='json').status_code,
            status.HTTP_405_METHOD_NOT_ALLOWED,
        )
        self.assertEqual(
            self.api.put(detail_url, {'status': 'completed'}, format='json').status_code,
            status.HTTP_405_METHOD_NOT_ALLOWED,
        )
        self.assertEqual(
            self.api.delete(detail_url).status_code,
            status.HTTP_405_METHOD_NOT_ALLOWED,
        )

    def test_non_client_cannot_create_appointment(self):
        self.api.force_authenticate(user=self.lawyer_user_1)
        payload = {
            'lawyer_id': str(self.lawyer_profile_1.user_id),
            'slot_id': str(self.open_slot.id),
            'format': 'video',
        }
        res = self.api.post(self.list_url, payload, format='json')
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_integrity_error_returns_409_instead_of_exception(self):
        from unittest.mock import patch

        self.api.force_authenticate(user=self.client_user_1)
        payload = {
            'lawyer_id': str(self.lawyer_profile_1.user_id),
            'slot_id': str(self.open_slot.id),
            'format': 'video',
        }
        with patch(
            'appointments.views.Appointment.objects.create',
            side_effect=IntegrityError('duplicate key value violates unique constraint "uq_appt_active_slot"'),
        ):
            res = self.api.post(self.list_url, payload, format='json')
        self.assertEqual(res.status_code, status.HTTP_409_CONFLICT)
        self.assertIn('detail', res.data)
