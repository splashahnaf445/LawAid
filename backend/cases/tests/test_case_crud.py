"""
Tests for lawyer case CRUD and /api/v1/lawyers/me/clients/ (SYS-34).

Covers:
- Verified lawyer creates a case for own client -> 201, unique case_no generated, lawyer from token
- lawyer_id / status / case_no in POST body are ignored
- Client without an appointment with this lawyer -> 400
- Unknown client_id / court_id -> 400
- Unverified lawyer POST -> 403; client POST -> 403; admin POST -> 403; client PATCH -> 403
- Another lawyer GET or PATCH -> 404
- Owner lawyer PATCH allowed fields -> 200; status / case_no / lawyer_id / client_id ignored
- PATCH with a blank title / unknown court / bad urgency -> 400; court_id null clears the court
- Two cases never get the same case_no (including collision retry)
- GET /api/v1/lawyers/me/clients/ scoped to clients with appointments with caller
"""
from datetime import timedelta
from decimal import Decimal
import re
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from accounts.models import AccountStatus, ClientProfile, User, UserRole
from appointments.models import Appointment, AppointmentStatus, ConsultationFormat
from cases.models import Case, CaseStatus, CaseUrgency
from lawyers.models import Court, LawyerProfile, VerificationStatus

PASSWORD = 'LawAid@123'


class CaseCRUDTests(TestCase):
    def setUp(self):
        self.api = APIClient()
        now = timezone.now()

        self.court_1, _ = Court.objects.get_or_create(
            name='SYS-34 High Court Division',
            defaults={'court_type': 'High Court', 'district': 'Dhaka'},
        )
        self.court_2, _ = Court.objects.get_or_create(
            name='SYS-34 District Court',
            defaults={'court_type': 'District', 'district': 'Dhaka'},
        )

        # Lawyers: verified 1, verified 2, unverified 3
        self.lawyer_user_1 = User.objects.create_user(
            email='lawyer1.sys34@example.com',
            full_name='Adv. Rezwana Test',
            password=PASSWORD,
            role=UserRole.LAWYER,
            status=AccountStatus.ACTIVE,
        )
        self.lawyer_1 = LawyerProfile.objects.create(
            user=self.lawyer_user_1,
            honorific='Adv.',
            bar_council_no='SYS34-1001',
            consultation_fee=Decimal('2000.00'),
            verification_status=VerificationStatus.APPROVED,
            verified_at=now,
        )

        self.lawyer_user_2 = User.objects.create_user(
            email='lawyer2.sys34@example.com',
            full_name='Adv. Other Counsel',
            password=PASSWORD,
            role=UserRole.LAWYER,
            status=AccountStatus.ACTIVE,
        )
        self.lawyer_2 = LawyerProfile.objects.create(
            user=self.lawyer_user_2,
            bar_council_no='SYS34-1002',
            consultation_fee=Decimal('1500.00'),
            verification_status=VerificationStatus.APPROVED,
            verified_at=now,
        )

        self.unverified_user = User.objects.create_user(
            email='pending.sys34@example.com',
            full_name='Pending Lawyer',
            password=PASSWORD,
            role=UserRole.LAWYER,
            status=AccountStatus.PENDING_VERIFICATION,
        )
        self.unverified_lawyer = LawyerProfile.objects.create(
            user=self.unverified_user,
            bar_council_no='SYS34-1003',
            consultation_fee=Decimal('1000.00'),
            verification_status=VerificationStatus.PENDING,
        )

        self.admin_user = User.objects.create_user(
            email='admin.sys34@example.com',
            full_name='Admin SYS34',
            password=PASSWORD,
            role=UserRole.ADMIN,
            status=AccountStatus.ACTIVE,
        )

        # Clients: own_client (has appointment with lawyer_1), other_client (no appointment with lawyer_1)
        self.own_client_user = User.objects.create_user(
            email='ownclient.sys34@example.com',
            full_name='Anisul Test',
            password=PASSWORD,
            role=UserRole.CLIENT,
            status=AccountStatus.ACTIVE,
        )
        self.own_client = ClientProfile.objects.create(user=self.own_client_user)

        self.other_client_user = User.objects.create_user(
            email='otherclient.sys34@example.com',
            full_name='Stranger Client',
            password=PASSWORD,
            role=UserRole.CLIENT,
            status=AccountStatus.ACTIVE,
        )
        self.other_client = ClientProfile.objects.create(user=self.other_client_user)

        # Appointment linking own_client <-> lawyer_1
        Appointment.objects.create(
            client=self.own_client,
            lawyer=self.lawyer_1,
            format=ConsultationFormat.VIDEO,
            status=AppointmentStatus.CONFIRMED,
            scheduled_start=now + timedelta(days=2),
            scheduled_end=now + timedelta(days=2, hours=1),
            fee_amount=Decimal('2000.00'),
        )

        self.list_url = reverse('case-list')
        self.my_clients_url = reverse('lawyer-my-clients')

    def _detail_url(self, case_id):
        return reverse('case-detail', kwargs={'case_id': case_id})

    def test_verified_lawyer_creates_case_and_ignores_spoofed_fields(self):
        self.api.force_authenticate(user=self.lawyer_user_1)
        res = self.api.post(self.list_url, {
            'client_id': str(self.own_client.user_id),
            'title': 'Test Writ vs. Authority',
            'category': 'Writ Petition',
            'court_id': self.court_1.id,
            'urgency': CaseUrgency.URGENT,
            'narrative': 'Boundary claim.',
            # Spoofed server-controlled fields must be ignored:
            'lawyer_id': str(self.lawyer_2.user_id),
            'status': CaseStatus.CLOSED,
            'case_no': 'FAKE-0000-0000',
        }, format='json')

        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        self.assertEqual(res.data['lawyer_id'], str(self.lawyer_1.user_id))
        self.assertEqual(res.data['client_id'], str(self.own_client.user_id))
        self.assertEqual(res.data['status'], CaseStatus.OPEN)
        self.assertEqual(res.data['urgency'], CaseUrgency.URGENT)
        self.assertEqual(res.data['court_name'], 'SYS-34 High Court Division')
        self.assertEqual(res.data['lawyer_name'], 'Adv. Rezwana Test')
        self.assertEqual(res.data['client_name'], 'Anisul Test')
        self.assertNotEqual(res.data['case_no'], 'FAKE-0000-0000')
        self.assertRegex(res.data['case_no'], r'^CP-\d{4}-\d{4}$')

    def test_create_case_rejects_client_without_appointment_and_unknown_refs(self):
        self.api.force_authenticate(user=self.lawyer_user_1)

        # Client exists but has no appointment with lawyer_1
        res = self.api.post(self.list_url, {
            'client_id': str(self.other_client.user_id),
            'title': 'Unauthorized Client Case',
            'category': 'Civil Suit',
        }, format='json')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('own client', str(res.data).lower())

        # Unknown client UUID
        res_unknown_client = self.api.post(self.list_url, {
            'client_id': '00000000-0000-4000-8000-000000000999',
            'title': 'Bad Client',
            'category': 'Civil Suit',
        }, format='json')
        self.assertEqual(res_unknown_client.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('client_id', res_unknown_client.data)

        # Unknown court ID
        res_unknown_court = self.api.post(self.list_url, {
            'client_id': str(self.own_client.user_id),
            'title': 'Bad Court',
            'category': 'Civil Suit',
            'court_id': 999999,
        }, format='json')
        self.assertEqual(res_unknown_court.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('court_id', res_unknown_court.data)

    def test_create_permissions_unverified_lawyer_client_admin(self):
        payload = {
            'client_id': str(self.own_client.user_id),
            'title': 'Should Be Forbidden',
            'category': 'Civil Suit',
        }
        for label, user in (
            ('unverified_lawyer', self.unverified_user),
            ('client', self.own_client_user),
            ('admin', self.admin_user),
        ):
            self.api.force_authenticate(user=user)
            res = self.api.post(self.list_url, payload, format='json')
            self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN, msg=f"{label} should get 403")

    def test_patch_permissions_scoping_and_immutable_fields(self):
        case = Case.objects.create(
            case_no='CV-2026-8801',
            title='Original Title',
            category='Civil Suit',
            court=self.court_1,
            lawyer=self.lawyer_1,
            client=self.own_client,
            narrative='Original narrative.',
            status=CaseStatus.OPEN,
            urgency=CaseUrgency.REGULAR,
        )
        url = self._detail_url(case.id)

        # Client PATCH -> 403
        self.api.force_authenticate(user=self.own_client_user)
        self.assertEqual(
            self.api.patch(url, {'title': 'Client Hack'}, format='json').status_code,
            status.HTTP_403_FORBIDDEN,
        )

        # Another lawyer GET and PATCH -> 404
        self.api.force_authenticate(user=self.lawyer_user_2)
        self.assertEqual(self.api.get(url).status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(
            self.api.patch(url, {'title': 'Other Lawyer Hack'}, format='json').status_code,
            status.HTTP_404_NOT_FOUND,
        )

        # Owner lawyer PATCH allowed fields -> 200; immutable fields ignored
        self.api.force_authenticate(user=self.lawyer_user_1)
        res = self.api.patch(url, {
            'title': 'Updated Title',
            'category': 'Writ Petition',
            'court_id': self.court_2.id,
            'narrative': 'Updated narrative.',
            'urgency': CaseUrgency.URGENT,
            # Must NOT change:
            'status': CaseStatus.CLOSED,
            'case_no': 'HACK-2026-9999',
            'lawyer_id': str(self.lawyer_2.user_id),
            'client_id': str(self.other_client.user_id),
        }, format='json')
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.assertEqual(res.data['title'], 'Updated Title')
        self.assertEqual(res.data['category'], 'Writ Petition')
        self.assertEqual(res.data['court_id'], self.court_2.id)
        self.assertEqual(res.data['court_name'], 'SYS-34 District Court')
        self.assertEqual(res.data['narrative'], 'Updated narrative.')
        self.assertEqual(res.data['urgency'], CaseUrgency.URGENT)
        self.assertEqual(res.data['status'], CaseStatus.OPEN)
        self.assertEqual(res.data['case_no'], 'CV-2026-8801')
        self.assertEqual(res.data['lawyer_id'], str(self.lawyer_1.user_id))
        self.assertEqual(res.data['client_id'], str(self.own_client.user_id))

    def test_patch_validation_errors_and_clearing_court(self):
        case = Case.objects.create(
            case_no='CV-2026-8802',
            title='Keep Me',
            category='Civil Suit',
            court=self.court_1,
            lawyer=self.lawyer_1,
            client=self.own_client,
        )
        url = self._detail_url(case.id)
        self.api.force_authenticate(user=self.lawyer_user_1)

        for field, value in (('title', '   '), ('court_id', 999999), ('urgency', 'whenever')):
            res = self.api.patch(url, {field: value}, format='json')
            self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, msg=field)
            self.assertIn(field, res.data)

        res = self.api.patch(url, {'court_id': None}, format='json')
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.assertIsNone(res.data['court_id'])
        self.assertEqual(res.data['title'], 'Keep Me')

    def test_case_no_uniqueness_and_collision_retry(self):
        self.api.force_authenticate(user=self.lawyer_user_1)
        r1 = self.api.post(self.list_url, {
            'client_id': str(self.own_client.user_id),
            'title': 'Case Alpha',
            'category': 'Civil Suit',
        }, format='json')
        self.assertEqual(r1.status_code, status.HTTP_201_CREATED)
        first_no = r1.data['case_no']

        # Force first attempt to collide with first_no, second attempt succeeds.
        with patch('cases.services.generate_case_no', side_effect=[first_no, 'CV-2026-7777']):
            r2 = self.api.post(self.list_url, {
                'client_id': str(self.own_client.user_id),
                'title': 'Case Beta',
                'category': 'Civil Suit',
            }, format='json')
        self.assertEqual(r2.status_code, status.HTTP_201_CREATED)
        self.assertNotEqual(r2.data['case_no'], first_no)
        self.assertEqual(r2.data['case_no'], 'CV-2026-7777')

    def test_lawyer_my_clients_endpoint(self):
        # Unauthenticated -> 401
        self.assertEqual(self.api.get(self.my_clients_url).status_code, status.HTTP_401_UNAUTHORIZED)

        # Client -> 403
        self.api.force_authenticate(user=self.own_client_user)
        self.assertEqual(self.api.get(self.my_clients_url).status_code, status.HTTP_403_FORBIDDEN)

        # Lawyer 1 sees only own_client
        self.api.force_authenticate(user=self.lawyer_user_1)
        res = self.api.get(self.my_clients_url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data, [{'id': str(self.own_client.user_id), 'name': 'Anisul Test'}])

        # Lawyer 2 sees empty list
        self.api.force_authenticate(user=self.lawyer_user_2)
        self.assertEqual(self.api.get(self.my_clients_url).data, [])
