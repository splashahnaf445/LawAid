"""
Tests for case status changes and timeline updates (SYS-37).

Covers:
- Case's lawyer changes the status -> 200, status saved, timeline entry with the right author
- Same or invalid status -> 400; any other move is allowed, including re-opening
- Client and team member write -> 403; another lawyer / client / admin -> 404; no login -> 401
- Internal entries are hidden from the client and never notify them; visible ones do
- author / case in the body are ignored
- Posting an update and PATCH case (SYS-34) never change the status
"""
from decimal import Decimal
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from accounts.models import AccountStatus, ClientProfile, User, UserRole
from cases.models import Case, CaseStatus, CaseTeamMember, CaseUpdate
from lawyers.models import LawyerProfile, VerificationStatus
from notifications.models import Notification

PASSWORD = 'LawAid@123'


class CaseStatusAndUpdateTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.lawyer = cls._user('lawyer', UserRole.LAWYER)
        cls.other_lawyer = cls._user('otherlawyer', UserRole.LAWYER)
        cls.team_lawyer = cls._user('team', UserRole.LAWYER)
        cls.client_user = cls._user('client', UserRole.CLIENT)
        cls.other_client = cls._user('otherclient', UserRole.CLIENT)
        cls.admin = cls._user('admin', UserRole.ADMIN)
        cls.case = Case.objects.create(
            case_no='SYS37-0001', title='Status Test Case', category='Civil Suit',
            lawyer_id=cls.lawyer.id, client_id=cls.client_user.id,
        )
        cls.other_case = Case.objects.create(
            case_no='SYS37-0002', title='Other Case', category='Civil Suit',
            lawyer_id=cls.lawyer.id, client_id=cls.other_client.id,
        )
        CaseTeamMember.objects.create(case=cls.case, user=cls.team_lawyer, team_role='associate')

    @classmethod
    def _user(cls, name, role):
        user = User.objects.create_user(
            email=f'{name}.sys37@example.com', full_name=f'{name.title()} Test',
            password=PASSWORD, role=role, status=AccountStatus.ACTIVE,
        )
        if role == UserRole.LAWYER:
            LawyerProfile.objects.create(
                user=user, bar_council_no=f'SYS37-{name}', consultation_fee=Decimal('1000.00'),
                verification_status=VerificationStatus.APPROVED, verified_at=timezone.now(),
            )
        elif role == UserRole.CLIENT:
            ClientProfile.objects.create(user=user)
        return user

    def setUp(self):
        self.api = APIClient()
        self.status_url, self.updates_url, self.detail_url = (
            reverse(name, kwargs={'case_id': self.case.id})
            for name in ('case-status', 'case-updates', 'case-detail')
        )

    def _post(self, url, user=None, **body):
        self.api.force_authenticate(user=user or self.lawyer)
        return self.api.post(url, body, format='json')

    def _status(self):
        return Case.objects.get(pk=self.case.pk).status

    def _notifications(self):
        return Notification.objects.filter(user=self.client_user)

    # ---- status --------------------------------------------------------

    def test_lawyer_changes_status_and_timeline_records_it(self):
        res = self._post(
            self.status_url, status=CaseStatus.IN_PROGRESS, note='First hearing is listed.',
            author_id=str(self.client_user.id),
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.assertEqual(res.data['id'], str(self.case.id))
        self.assertEqual(res.data['status'], CaseStatus.IN_PROGRESS)
        self.assertEqual(self._status(), CaseStatus.IN_PROGRESS)

        entry = CaseUpdate.objects.get(case=self.case)
        self.assertEqual(entry.author_id, self.lawyer.id)
        self.assertTrue(entry.is_client_visible)
        self.assertEqual(entry.message, 'Status changed from Open to In Progress.\nFirst hearing is listed.')

        note = self._notifications().get()
        self.assertEqual(note.kind, 'case_status_changed')
        self.assertEqual((note.entity_type, note.entity_id), ('case', self.case.id))
        self.assertIn('SYS37-0001', note.title)
        self.assertIn('Status changed from Open to In Progress.', note.body)

        # The client sees the new status and the entry.
        self.api.force_authenticate(user=self.client_user)
        self.assertEqual(self.api.get(self.detail_url).data['status'], CaseStatus.IN_PROGRESS)
        self.assertEqual([u['id'] for u in self.api.get(self.updates_url).data], [str(entry.id)])

    def test_internal_status_change_does_not_notify_client(self):
        res = self._post(self.status_url, status=CaseStatus.PENDING_REVIEW, is_client_visible=False)
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        entry = CaseUpdate.objects.get(case=self.case)
        self.assertFalse(entry.is_client_visible)
        self.assertEqual(entry.message, 'Status changed from Open to Pending Review.')
        self.assertFalse(self._notifications().exists())
        self.api.force_authenticate(user=self.client_user)
        self.assertEqual(self.api.get(self.updates_url).data, [])

    def test_same_invalid_or_missing_status_rejected(self):
        for body in (
            {'status': CaseStatus.OPEN},
            {'status': 'won'},
            {'status': None},
            {'note': 'No status'},
        ):
            res = self._post(self.status_url, **body)
            self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, msg=body)
            self.assertIn('status', res.data)
        self.assertEqual(self._status(), CaseStatus.OPEN)
        self.assertFalse(CaseUpdate.objects.filter(case=self.case).exists())
        self.assertFalse(self._notifications().exists())

    def test_finished_case_can_be_reopened(self):
        for new_status in (CaseStatus.DISPOSED, CaseStatus.CLOSED, CaseStatus.OPEN):
            res = self._post(self.status_url, status=new_status)
            self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
            self.assertEqual(self._status(), new_status)
        self.assertEqual(CaseUpdate.objects.filter(case=self.case).count(), 3)

    def test_status_and_timeline_entry_are_saved_together(self):
        self.api.raise_request_exception = False
        with patch('cases.services.create_notification', side_effect=RuntimeError('boom')):
            res = self._post(self.status_url, status=CaseStatus.CLOSED)
        self.assertEqual(res.status_code, status.HTTP_500_INTERNAL_SERVER_ERROR)
        self.assertEqual(self._status(), CaseStatus.OPEN)
        self.assertFalse(CaseUpdate.objects.filter(case=self.case).exists())

    # ---- timeline updates ----------------------------------------------

    def test_updates_visibility_author_and_notifications(self):
        visible = self._post(
            self.updates_url, message='Affidavit filed.',
            # Spoofed fields are ignored:
            author_id=str(self.client_user.id), author=str(self.client_user.id),
            case_id=str(self.other_case.id), status=CaseStatus.CLOSED,
        )
        self.assertEqual(visible.status_code, status.HTTP_201_CREATED, visible.data)
        self.assertEqual(visible.data['author_id'], str(self.lawyer.id))
        self.assertEqual(visible.data['case_id'], str(self.case.id))
        self.assertTrue(visible.data['is_client_visible'])

        internal = self._post(self.updates_url, message='Weak point: 2019 record.', is_client_visible=False)
        self.assertEqual(internal.status_code, status.HTTP_201_CREATED, internal.data)

        # Only the visible entry notifies the client, and neither changes the status.
        note = self._notifications().get()
        self.assertEqual(note.kind, 'case_update')
        self.assertEqual(note.body, 'Affidavit filed.')
        self.assertEqual(self._status(), CaseStatus.OPEN)

        # Newest first; the client does not get the internal entry.
        for user, expected in (
            (self.lawyer, [internal.data['id'], visible.data['id']]),
            (self.team_lawyer, [internal.data['id'], visible.data['id']]),
            (self.client_user, [visible.data['id']]),
        ):
            self.api.force_authenticate(user=user)
            self.assertEqual([u['id'] for u in self.api.get(self.updates_url).data], expected)

    def test_update_message_required(self):
        for body in ({}, {'message': '   '}, {'message': 'x' * 5001}):
            res = self._post(self.updates_url, **body)
            self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
            self.assertIn('message', res.data)

    # ---- permissions ---------------------------------------------------

    def test_write_permissions(self):
        requests = (
            (self.status_url, {'status': CaseStatus.CLOSED}),
            (self.updates_url, {'message': 'Hack'}),
        )
        for user, expected in (
            (self.client_user, status.HTTP_403_FORBIDDEN),
            (self.team_lawyer, status.HTTP_403_FORBIDDEN),
            (self.other_lawyer, status.HTTP_404_NOT_FOUND),
            (self.other_client, status.HTTP_404_NOT_FOUND),
            (self.admin, status.HTTP_404_NOT_FOUND),
        ):
            for url, body in requests:
                with self.subTest(user=user.email, url=url):
                    self.assertEqual(self._post(url, user, **body).status_code, expected)
        self.api.force_authenticate(user=None)
        for url, body in requests:
            self.assertEqual(self.api.post(url, body, format='json').status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(self._status(), CaseStatus.OPEN)
        self.assertFalse(CaseUpdate.objects.filter(case=self.case).exists())

    def test_patch_case_cannot_change_status(self):
        self.api.force_authenticate(user=self.lawyer)
        res = self.api.patch(self.detail_url, {'title': 'Renamed', 'status': CaseStatus.CLOSED}, format='json')
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.assertEqual(res.data['title'], 'Renamed')
        self.assertEqual(self._status(), CaseStatus.OPEN)
        self.assertFalse(CaseUpdate.objects.filter(case=self.case).exists())
