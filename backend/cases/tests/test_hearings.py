"""
Tests for adding and editing court hearings (SYS-35).

Covers:
- Case's lawyer adds a future hearing -> 201, trigger updates cases.next_hearing_at
- An earlier hearing moves next_hearing_at; held / cancelled / rescheduled moves it on
- Scheduled hearings must be in the future (400); past dates are fine for held / adjourned
- Datetimes without an offset are read as Asia/Dhaka
- Client and team member write -> 403; another lawyer / client / admin -> 404; no login -> 401
- The client is notified when a hearing is added or its date changes, and only then
"""
from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal
import uuid

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from accounts.models import AccountStatus, ClientProfile, User, UserRole
from cases.models import Case, CaseHearing, CaseTeamMember, HearingStatus
from lawyers.models import LawyerProfile, VerificationStatus
from notifications.models import Notification

PASSWORD = 'LawAid@123'


class CaseHearingWriteTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.lawyer = cls._user('lawyer', UserRole.LAWYER)
        cls.other_lawyer = cls._user('otherlawyer', UserRole.LAWYER)
        cls.team_lawyer = cls._user('team', UserRole.LAWYER)
        cls.client_user = cls._user('client', UserRole.CLIENT)
        cls.other_client = cls._user('otherclient', UserRole.CLIENT)
        cls.admin = cls._user('admin', UserRole.ADMIN)

        cls.case = cls._case('SYS35-0001')
        cls.other_case = cls._case('SYS35-0002')
        CaseTeamMember.objects.create(case=cls.case, user=cls.team_lawyer, team_role='associate')

        cls.now = timezone.now().replace(microsecond=0)
        cls.first = CaseHearing.objects.create(
            case=cls.case, hearing_at=cls.now + timedelta(days=10), purpose='First hearing',
        )

    @classmethod
    def _user(cls, name, role):
        user = User.objects.create_user(
            email=f'{name}.sys35@example.com', full_name=f'{name.title()} Test',
            password=PASSWORD, role=role, status=AccountStatus.ACTIVE,
        )
        if role == UserRole.LAWYER:
            LawyerProfile.objects.create(
                user=user, bar_council_no=f'SYS35-{name}', consultation_fee=Decimal('1000.00'),
                verification_status=VerificationStatus.APPROVED, verified_at=timezone.now(),
            )
        elif role == UserRole.CLIENT:
            ClientProfile.objects.create(user=user)
        return user

    @classmethod
    def _case(cls, case_no):
        return Case.objects.create(
            case_no=case_no, title='Hearing Test Case', category='Civil Suit',
            lawyer_id=cls.lawyer.id, client_id=cls.client_user.id,
        )

    def setUp(self):
        self.api = APIClient()
        self.list_url = reverse('case-hearings', kwargs={'case_id': self.case.id})
        self.detail_url = self._detail_url(self.first)

    def _detail_url(self, hearing, case=None):
        return reverse('case-hearing-detail', kwargs={
            'case_id': (case or self.case).id, 'hearing_id': hearing.id,
        })

    def _post(self, user=None, **body):
        self.api.force_authenticate(user=user or self.lawyer)
        return self.api.post(self.list_url, body, format='json')

    def _patch(self, user=None, url=None, **body):
        self.api.force_authenticate(user=user or self.lawyer)
        return self.api.patch(url or self.detail_url, body, format='json')

    def _next_hearing(self):
        return Case.objects.get(pk=self.case.pk).next_hearing_at

    # ---- create -------------------------------------------------------

    def test_lawyer_adds_hearing_and_trigger_updates_next_hearing(self):
        self.assertEqual(self._next_hearing(), self.first.hearing_at)
        earlier = self.now + timedelta(days=3)

        res = self._post(
            hearing_at=earlier.isoformat(), courtroom='Courtroom 7', bench='Bench 07',
            cause_list_item=4, purpose='Injunction application', outcome='',
            case_id=str(self.other_case.id),  # ignored: the case comes from the URL
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        self.assertEqual(res.data['status'], HearingStatus.SCHEDULED)
        self.assertEqual(res.data['case_id'], str(self.case.id))
        self.assertEqual(res.data['courtroom'], 'Courtroom 7')
        self.assertEqual(res.data['cause_list_item'], 4)
        self.assertIsNone(res.data['outcome'])
        self.assertEqual(self._next_hearing(), earlier)

        # A later hearing does not replace the nearest one.
        self.assertEqual(
            self._post(hearing_at=(self.now + timedelta(days=20)).isoformat()).status_code,
            status.HTTP_201_CREATED,
        )
        self.assertEqual(self._next_hearing(), earlier)

        # The case detail (page header) and the client see the new date and hearing.
        self.api.force_authenticate(user=self.client_user)
        detail = self.api.get(reverse('case-detail', kwargs={'case_id': self.case.id}))
        self.assertEqual(datetime.fromisoformat(detail.data['next_hearing_at']), earlier)
        self.assertEqual(self.api.get(self.list_url).data[0]['id'], res.data['id'])

    def test_datetimes_are_asia_dhaka(self):
        res = self._post(hearing_at='2099-01-15T10:30')
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        self.assertEqual(res.data['hearing_at'], '2099-01-15T10:30:00+06:00')
        self.assertEqual(
            CaseHearing.objects.get(pk=res.data['id']).hearing_at,
            datetime(2099, 1, 15, 4, 30, tzinfo=dt_timezone.utc),
        )

    def test_past_date_only_allowed_for_non_scheduled(self):
        past = (self.now - timedelta(days=2)).isoformat()
        for extra in ({}, {'status': HearingStatus.SCHEDULED}):
            res = self._post(hearing_at=past, **extra)
            self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
            self.assertIn('hearing_at', res.data)

        for past_status in (HearingStatus.HELD, HearingStatus.ADJOURNED):
            res = self._post(hearing_at=past, status=past_status, outcome='Recorded late.')
            self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        self.assertEqual(self._next_hearing(), self.first.hearing_at)

    def test_create_field_errors(self):
        future = (self.now + timedelta(days=1)).isoformat()
        for field, body in (
            ('hearing_at', {}),
            ('hearing_at', {'hearing_at': 'soon'}),
            ('status', {'hearing_at': future, 'status': 'postponed'}),
            ('cause_list_item', {'hearing_at': future, 'cause_list_item': 0}),
            ('cause_list_item', {'hearing_at': future, 'cause_list_item': 2147483648}),
        ):
            res = self._post(**body)
            self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, msg=body)
            self.assertIn(field, res.data)
        self.assertEqual(self.case.hearings.count(), 1)

    # ---- update -------------------------------------------------------

    def test_status_and_date_changes_move_next_hearing(self):
        second = CaseHearing.objects.create(case=self.case, hearing_at=self.now + timedelta(days=2))
        third = CaseHearing.objects.create(case=self.case, hearing_at=self.now + timedelta(days=5))
        self.assertEqual(self._next_hearing(), second.hearing_at)

        res = self._patch(url=self._detail_url(second), status=HearingStatus.HELD, outcome='Rule issued.')
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.assertEqual(res.data['status'], HearingStatus.HELD)
        self.assertEqual(res.data['outcome'], 'Rule issued.')
        self.assertEqual(self._next_hearing(), third.hearing_at)

        self.assertEqual(
            self._patch(url=self._detail_url(third), status=HearingStatus.CANCELLED).status_code,
            status.HTTP_200_OK,
        )
        self.assertEqual(self._next_hearing(), self.first.hearing_at)

        moved = self.now + timedelta(days=30)
        self.assertEqual(self._patch(hearing_at=moved.isoformat()).status_code, status.HTTP_200_OK)
        self.assertEqual(self._next_hearing(), moved)

        self.assertEqual(self._patch(status=HearingStatus.ADJOURNED).status_code, status.HTTP_200_OK)
        self.assertIsNone(self._next_hearing())

    def test_patch_schedule_must_be_future_but_notes_stay_editable(self):
        past = self.now - timedelta(days=1)
        res = self._patch(hearing_at=past.isoformat())
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('hearing_at', res.data)

        # Its date has passed and nobody updated the status yet.
        overdue = CaseHearing.objects.create(case=self.case, hearing_at=past)
        url = self._detail_url(overdue)
        self.assertEqual(self._patch(url=url, purpose='Notes').status_code, status.HTTP_200_OK)
        self.assertEqual(self._patch(url=url, status=HearingStatus.HELD).status_code, status.HTTP_200_OK)
        # Back to scheduled needs a new future date.
        res = self._patch(url=url, status=HearingStatus.SCHEDULED)
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('hearing_at', res.data)

    def test_hearing_must_belong_to_the_case_in_the_url(self):
        self.assertEqual(
            self._patch(url=self._detail_url(self.first, case=self.other_case), purpose='x').status_code,
            status.HTTP_404_NOT_FOUND,
        )
        missing = reverse('case-hearing-detail', kwargs={'case_id': self.case.id, 'hearing_id': uuid.uuid4()})
        self.assertEqual(self._patch(url=missing, purpose='x').status_code, status.HTTP_404_NOT_FOUND)

    # ---- permissions ---------------------------------------------------

    def test_write_permissions(self):
        future = (self.now + timedelta(days=4)).isoformat()
        for user, expected in (
            (self.client_user, status.HTTP_403_FORBIDDEN),
            (self.team_lawyer, status.HTTP_403_FORBIDDEN),
            (self.other_lawyer, status.HTTP_404_NOT_FOUND),
            (self.other_client, status.HTTP_404_NOT_FOUND),
            (self.admin, status.HTTP_404_NOT_FOUND),
        ):
            with self.subTest(user=user.email):
                self.assertEqual(self._post(user, hearing_at=future).status_code, expected)
                self.assertEqual(self._patch(user, purpose='Hack').status_code, expected)

        self.api.force_authenticate(user=None)
        for res in (
            self.api.get(self.list_url),
            self.api.post(self.list_url, {'hearing_at': future}, format='json'),
            self.api.patch(self.detail_url, {'purpose': 'Hack'}, format='json'),
        ):
            self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)

        self.assertEqual(self.case.hearings.count(), 1)
        self.first.refresh_from_db()
        self.assertEqual(self.first.purpose, 'First hearing')
        self.assertFalse(Notification.objects.filter(user=self.client_user).exists())

    # ---- notifications -------------------------------------------------

    def test_client_is_notified_when_hearing_added_or_date_changes(self):
        sent = Notification.objects.filter(user=self.client_user, entity_type='hearing').order_by('created_at')

        res = self._post(hearing_at='2099-01-15T10:30', courtroom='Courtroom 7', purpose='Final argument')
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        note = sent.get()
        self.assertEqual(note.user_id, self.client_user.id)
        self.assertEqual(note.kind, 'hearing_added')
        self.assertEqual(str(note.entity_id), res.data['id'])
        for text in ('SYS35-0001', 'Final argument', '15 Jan 2099, 10:30 AM', 'Courtroom 7'):
            self.assertIn(text, note.body)

        # Same date resent, or other fields only: no new notification.
        hearing = CaseHearing.objects.get(pk=res.data['id'])
        url = self._detail_url(hearing)
        self._patch(url=url, hearing_at='2099-01-15T10:30', purpose='Updated')
        self._patch(url=url, status=HearingStatus.HELD)
        self.assertEqual(sent.count(), 1)

        self._patch(url=url, hearing_at='2099-02-01T11:00')
        self.assertEqual(sent.count(), 2)
        changed = sent.get(kind='hearing_date_changed')
        self.assertEqual(changed.user_id, self.client_user.id)
        self.assertIn('01 Feb 2099, 11:00 AM', changed.body)
