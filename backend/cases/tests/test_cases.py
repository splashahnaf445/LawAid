"""
Tests for the cases foundation (SYS-91).

Covers:
- Module imports & exact alignment with db/schema.sql (tables, fields, enums, composite PK)
- No invented fields (description, case_type, primary_court)
- PostgreSQL trigger maintenance of cases.next_hearing_at
- 401 without login on every routed endpoint
- 200 for the case's client, lawyer, and team member
- 404 for a second client and an unrelated lawyer on EVERY case resource
- Client sees only client-visible updates; lawyer sees internal + visible updates
- Document metadata never exposes private file_url
- Write methods (POST/PUT/PATCH/DELETE) return 405
- author/verifier sent in serializer data or requests are ignored
- Only the case's lawyer can verify a document (PermissionDenied / 403 otherwise)
- document_requests_queryset_for_user scopes strictly to accessible cases
"""
from datetime import timedelta
from decimal import Decimal
import importlib

from django.db import IntegrityError, connection
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import PermissionDenied
from rest_framework.test import APIClient

from accounts.models import AccountStatus, ClientProfile, User, UserRole
from cases.models import (
    Case,
    CaseDocument,
    CaseHearing,
    CaseStatus,
    CaseTeamMember,
    CaseUpdate,
    CaseUrgency,
    DocumentRequest,
    DocumentRequestItem,
    DocumentRequestItemPriority,
    DocumentStatus,
    HearingStatus,
    RecipientType,
    RequestStatus,
)
from cases.serializers import (
    CaseDocumentReviewSerializer,
    CaseUpdateCreateSerializer,
)
from cases.services import (
    add_case_update,
    document_requests_queryset_for_user,
    verify_case_document,
)
from lawyers.models import Court, LawyerProfile, PracticeArea, VerificationStatus

PASSWORD = 'LawAid@123'


class CasesModuleAndSchemaTests(TestCase):
    """Ensure cases modules import cleanly and models match db/schema.sql."""

    def test_modules_import(self):
        for mod_name in (
            'cases.models',
            'cases.fields',
            'cases.serializers',
            'cases.services',
            'cases.views',
            'cases.urls',
        ):
            mod = importlib.import_module(mod_name)
            self.assertIsNotNone(mod)

    def test_tables_and_enums_match_schema(self):
        self.assertEqual(Case._meta.db_table, 'cases')
        self.assertEqual(CaseHearing._meta.db_table, 'case_hearings')
        self.assertEqual(CaseTeamMember._meta.db_table, 'case_team_members')
        self.assertEqual(CaseUpdate._meta.db_table, 'case_updates')
        self.assertEqual(CaseDocument._meta.db_table, 'case_documents')
        self.assertEqual(DocumentRequest._meta.db_table, 'document_requests')
        self.assertEqual(DocumentRequestItem._meta.db_table, 'document_request_items')

        # Ensure invented fields are absent and real schema fields exist.
        case_fields = {f.name for f in Case._meta.get_fields()}
        self.assertNotIn('description', case_fields)
        self.assertNotIn('case_type', case_fields)
        self.assertNotIn('primary_court', case_fields)
        for required_field in (
            'case_no', 'title', 'category', 'nature_tag', 'practice_area',
            'court', 'bench', 'jurisdiction', 'lawyer', 'client',
            'opposing_party', 'narrative', 'status', 'urgency',
            'filed_at', 'next_hearing_at', 'disposed_at', 'final_judgment',
            'stamp_fee_bdt', 'created_at', 'updated_at',
        ):
            self.assertIn(required_field, case_fields)

        # CaseTeamMember composite PK has no fake id field.
        tm_field_names = {f.name for f in CaseTeamMember._meta.concrete_fields}
        self.assertNotIn('id', tm_field_names)
        self.assertEqual(CaseTeamMember._meta.pk.field_names, ('case_id', 'user_id'))

        # Enums match db/schema.sql verbatim.
        self.assertEqual(
            list(CaseStatus.values),
            ['open', 'in_progress', 'pending_review', 'disposed', 'closed'],
        )
        self.assertEqual(
            list(CaseUrgency.values),
            ['regular', 'urgent', 'vacation_bench'],
        )
        self.assertEqual(
            list(HearingStatus.values),
            ['scheduled', 'held', 'adjourned', 'cancelled'],
        )
        self.assertEqual(
            list(DocumentStatus.values),
            ['pending_review', 'verified', 'action_required', 'rejected'],
        )
        self.assertEqual(
            list(RecipientType.values),
            ['client', 'lawyer', 'court_registry'],
        )
        self.assertEqual(
            list(RequestStatus.values),
            ['sent', 'partially_fulfilled', 'fulfilled', 'cancelled'],
        )
        self.assertEqual(
            list(DocumentRequestItemPriority.values),
            ['URGENT', 'MANDATORY', 'STANDARD'],
        )


class CasesAPITests(TestCase):
    """Auth, access control, visibility, read-only metadata, and server-set-field tests."""

    def setUp(self):
        self.api = APIClient()
        now = timezone.now()

        self.court, _ = Court.objects.get_or_create(
            name='SYS-91 Test High Court Division',
            defaults={'court_type': 'High Court', 'district': 'Dhaka'},
        )
        self.area, _ = PracticeArea.objects.get_or_create(
            slug='sys91-writ',
            defaults={'name_en': 'Writ & Constitutional', 'name_bn': 'রিট ও সাংবিধানিক'},
        )

        # Client 1 (owner of case 1) and Client 2 (unrelated)
        self.client_user_1 = User.objects.create_user(
            email='client1.sys91@example.com',
            full_name='Client One',
            password=PASSWORD,
            role=UserRole.CLIENT,
            status=AccountStatus.ACTIVE,
        )
        self.client_profile_1 = ClientProfile.objects.create(user=self.client_user_1)

        self.client_user_2 = User.objects.create_user(
            email='client2.sys91@example.com',
            full_name='Client Two',
            password=PASSWORD,
            role=UserRole.CLIENT,
            status=AccountStatus.ACTIVE,
        )
        self.client_profile_2 = ClientProfile.objects.create(user=self.client_user_2)

        # Lawyer 1 (owner of case 1), Lawyer 2 (unrelated), Lawyer 3 (team member on case 1)
        self.lawyer_user_1 = User.objects.create_user(
            email='lawyer1.sys91@example.com',
            full_name='Adv. One',
            password=PASSWORD,
            role=UserRole.LAWYER,
            status=AccountStatus.ACTIVE,
        )
        self.lawyer_profile_1 = LawyerProfile.objects.create(
            user=self.lawyer_user_1,
            bar_council_no='SYS91-1001',
            consultation_fee=Decimal('2000.00'),
            verification_status=VerificationStatus.APPROVED,
            verified_at=now,
        )

        self.lawyer_user_2 = User.objects.create_user(
            email='lawyer2.sys91@example.com',
            full_name='Adv. Two',
            password=PASSWORD,
            role=UserRole.LAWYER,
            status=AccountStatus.ACTIVE,
        )
        self.lawyer_profile_2 = LawyerProfile.objects.create(
            user=self.lawyer_user_2,
            bar_council_no='SYS91-1002',
            consultation_fee=Decimal('2500.00'),
            verification_status=VerificationStatus.APPROVED,
            verified_at=now,
        )

        self.team_user = User.objects.create_user(
            email='team.sys91@example.com',
            full_name='Junior Associate',
            password=PASSWORD,
            role=UserRole.LAWYER,
            status=AccountStatus.ACTIVE,
        )
        self.team_lawyer_profile = LawyerProfile.objects.create(
            user=self.team_user,
            bar_council_no='SYS91-1003',
            consultation_fee=Decimal('1000.00'),
            verification_status=VerificationStatus.APPROVED,
            verified_at=now,
        )

        # Case 1 (Client 1 + Lawyer 1 + team_user)
        self.case_1 = Case.objects.create(
            case_no='SYS91-WP-001',
            title='Metro Housing vs. Land Ministry',
            category='Writ Petition',
            nature_tag='WRIT & LAND DISPUTE',
            practice_area=self.area,
            court=self.court,
            bench='Bench 07',
            jurisdiction='High Court Division',
            lawyer=self.lawyer_profile_1,
            client=self.client_profile_1,
            opposing_party='Ministry of Land',
            narrative='Boundary demarcation dispute.',
            status=CaseStatus.IN_PROGRESS,
            urgency=CaseUrgency.REGULAR,
            stamp_fee_bdt=Decimal('200.00'),
        )

        CaseTeamMember.objects.create(
            case=self.case_1,
            user=self.team_user,
            team_role='associate',
        )

        # Case 2 (Client 2 + Lawyer 2) — used to verify list scoping
        self.case_2 = Case.objects.create(
            case_no='SYS91-CR-002',
            title='State vs. Karim',
            category='Criminal Appeal',
            lawyer=self.lawyer_profile_2,
            client=self.client_profile_2,
            status=CaseStatus.OPEN,
            urgency=CaseUrgency.URGENT,
        )

        # Hearings on Case 1 (trigger updates case_1.next_hearing_at on PostgreSQL)
        self.future_hearing = CaseHearing.objects.create(
            case=self.case_1,
            hearing_at=now + timedelta(days=5),
            bench='Bench 07',
            courtroom='Courtroom 7',
            cause_list_item=12,
            purpose='Injunction hearing',
            status=HearingStatus.SCHEDULED,
        )
        self.later_hearing = CaseHearing.objects.create(
            case=self.case_1,
            hearing_at=now + timedelta(days=15),
            purpose='Final disposal',
            status=HearingStatus.SCHEDULED,
        )
        self.case_1.refresh_from_db()

        # Updates: one visible to client, one internal
        self.visible_update = CaseUpdate.objects.create(
            case=self.case_1,
            author=self.lawyer_user_1,
            message='Affidavit filed at Registry.',
            is_client_visible=True,
        )
        self.internal_update = CaseUpdate.objects.create(
            case=self.case_1,
            author=self.lawyer_user_1,
            message='Internal strategy memo.',
            is_client_visible=False,
        )

        # Document metadata on Case 1
        self.doc_1 = CaseDocument.objects.create(
            case=self.case_1,
            uploaded_by=self.client_user_1,
            title='Counter-affidavit',
            category='Affidavit',
            filed_by_party='Petitioner',
            file_url='/private/encrypted/sys91-doc-1.bin',
            mime_type='application/pdf',
            size_bytes=12345,
            page_count=4,
            status=DocumentStatus.PENDING_REVIEW,
            is_encrypted=True,
        )

        # Document request + item on Case 1
        self.doc_req_1 = DocumentRequest.objects.create(
            requested_by=self.lawyer_profile_1,
            recipient_type=RecipientType.CLIENT,
            recipient_user=self.client_user_1,
            recipient_name='Client One',
            case=self.case_1,
            status=RequestStatus.SENT,
            channels='sms,whatsapp',
        )
        self.doc_req_item_1 = DocumentRequestItem.objects.create(
            request=self.doc_req_1,
            label='Original deed copy',
            priority=DocumentRequestItemPriority.URGENT,
        )

        # Document request on Case 2
        self.doc_req_2 = DocumentRequest.objects.create(
            requested_by=self.lawyer_profile_2,
            recipient_type=RecipientType.CLIENT,
            recipient_user=self.client_user_2,
            recipient_name='Client Two',
            case=self.case_2,
            status=RequestStatus.SENT,
            channels='email',
        )

        self.urls = {
            'list': reverse('case-list'),
            'detail': reverse('case-detail', kwargs={'case_id': self.case_1.id}),
            'hearings': reverse('case-hearings', kwargs={'case_id': self.case_1.id}),
            'documents': reverse('case-documents', kwargs={'case_id': self.case_1.id}),
            'updates': reverse('case-updates', kwargs={'case_id': self.case_1.id}),
        }

    def test_unauthenticated_returns_401_everywhere(self):
        for name, url in self.urls.items():
            res = self.api.get(url)
            self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED, msg=f"{name} should return 401")

    def test_client_lawyer_and_team_member_get_200_everywhere(self):
        for label, user in (
            ('client', self.client_user_1),
            ('lawyer', self.lawyer_user_1),
            ('team_member', self.team_user),
        ):
            self.api.force_authenticate(user=user)
            for name, url in self.urls.items():
                res = self.api.get(url)
                self.assertEqual(res.status_code, status.HTTP_200_OK, msg=f"{label} on {name} failed: {res.data}")

    def test_list_scopes_to_own_cases_and_includes_next_hearing_at(self):
        self.api.force_authenticate(user=self.client_user_1)
        res = self.api.get(self.urls['list'])
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data['count'], 1)
        row = res.data['results'][0]
        self.assertEqual(row['id'], str(self.case_1.id))
        self.assertEqual(row['case_no'], 'SYS91-WP-001')
        self.assertEqual(row['court_name'], 'SYS-91 Test High Court Division')
        self.assertIn('Adv. One', row['lawyer_name'])
        self.assertIn('next_hearing_at', row)
        if connection.vendor == 'postgresql':
            self.assertIsNotNone(row['next_hearing_at'])

        # Detail endpoint also includes display names.
        detail_res = self.api.get(self.urls['detail'])
        self.assertEqual(detail_res.status_code, status.HTTP_200_OK)
        self.assertEqual(detail_res.data['court_name'], 'SYS-91 Test High Court Division')
        self.assertIn('Adv. One', detail_res.data['lawyer_name'])

        # Status and search filters
        self.assertEqual(self.api.get(self.urls['list'], {'status': 'in_progress'}).data['count'], 1)
        self.assertEqual(self.api.get(self.urls['list'], {'status': 'closed'}).data['count'], 0)
        self.assertEqual(
            self.api.get(self.urls['list'], {'status': 'bogus'}).status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        self.assertEqual(self.api.get(self.urls['list'], {'q': 'Metro'}).data['count'], 1)
        self.assertEqual(self.api.get(self.urls['list'], {'q': 'Karim'}).data['count'], 0)

    def test_unrelated_client_and_lawyer_get_404_on_every_case_resource(self):
        protected = ('detail', 'hearings', 'documents', 'updates')
        for label, user in (
            ('client_2', self.client_user_2),
            ('lawyer_2', self.lawyer_user_2),
        ):
            self.api.force_authenticate(user=user)
            for name in protected:
                res = self.api.get(self.urls[name])
                self.assertEqual(
                    res.status_code,
                    status.HTTP_404_NOT_FOUND,
                    msg=f"{label} should get 404 on {name}, got {res.status_code}",
                )

    def test_client_sees_only_client_visible_updates(self):
        self.api.force_authenticate(user=self.client_user_1)
        res = self.api.get(self.urls['updates'])
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res.data), 1)
        self.assertEqual(res.data[0]['id'], str(self.visible_update.id))
        self.assertTrue(res.data[0]['is_client_visible'])

        self.api.force_authenticate(user=self.lawyer_user_1)
        res_lawyer = self.api.get(self.urls['updates'])
        self.assertEqual(res_lawyer.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res_lawyer.data), 2)

        self.api.force_authenticate(user=self.team_user)
        res_team = self.api.get(self.urls['updates'])
        self.assertEqual(res_team.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res_team.data), 2)

    def test_hearings_ordered_and_documents_hide_file_url(self):
        self.api.force_authenticate(user=self.client_user_1)
        h_res = self.api.get(self.urls['hearings'])
        self.assertEqual(h_res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(h_res.data), 2)
        self.assertEqual(h_res.data[0]['id'], str(self.future_hearing.id))
        self.assertEqual(h_res.data[1]['id'], str(self.later_hearing.id))

        d_res = self.api.get(self.urls['documents'])
        self.assertEqual(d_res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(d_res.data), 1)
        doc_data = d_res.data[0]
        self.assertEqual(doc_data['id'], str(self.doc_1.id))
        self.assertNotIn('file_url', doc_data)
        self.assertEqual(doc_data['uploaded_by'], str(self.client_user_1.id))

    def test_write_methods_return_405(self):
        self.api.force_authenticate(user=self.lawyer_user_1)
        # POST /api/v1/cases/ and PATCH /api/v1/cases/<id>/ are implemented in SYS-34,
        # POST /api/v1/cases/<id>/hearings/ in SYS-35,
        # POST /api/v1/cases/<id>/updates/ in SYS-37,
        # POST /api/v1/cases/<id>/documents/ in SYS-36.
        disallowed = {
            'list': ('put', 'patch', 'delete'),
            'detail': ('post', 'put', 'delete'),
            'hearings': ('put', 'patch', 'delete'),
            'documents': ('put', 'patch', 'delete'),
            'updates': ('put', 'patch', 'delete'),
        }
        for name, methods in disallowed.items():
            url = self.urls[name]
            for method in methods:
                res = getattr(self.api, method)(url, {'title': 'nope'}, format='json')
                self.assertEqual(
                    res.status_code,
                    status.HTTP_405_METHOD_NOT_ALLOWED,
                    msg=f"{method.upper()} on {name} should return 405, got {res.status_code}",
                )

    def test_author_and_verifier_from_request_are_ignored(self):
        # Update serializer drops spoofed author_id and case_id.
        update_ser = CaseUpdateCreateSerializer(data={
            'message': 'Checked with bench clerk.',
            'is_client_visible': True,
            'author_id': str(self.client_user_2.id),
            'case_id': str(self.case_2.id),
        })
        self.assertTrue(update_ser.is_valid(), update_ser.errors)
        self.assertNotIn('author_id', update_ser.validated_data)
        self.assertNotIn('author', update_ser.validated_data)
        self.assertNotIn('case_id', update_ser.validated_data)

        created = add_case_update(
            self.case_1,
            self.lawyer_user_1,
            message=update_ser.validated_data['message'],
            is_client_visible=update_ser.validated_data['is_client_visible'],
        )
        self.assertEqual(created.author_id, self.lawyer_user_1.id)
        self.assertEqual(created.case_id, self.case_1.id)

        # Document review serializer drops spoofed verified_by / verified_at / uploaded_by.
        rev_ser = CaseDocumentReviewSerializer(data={
            'status': DocumentStatus.VERIFIED,
            'review_note': 'Looks valid.',
            'verified_by': str(self.client_user_2.id),
            'verified_at': timezone.now().isoformat(),
            'uploaded_by': str(self.lawyer_user_2.id),
        })
        self.assertTrue(rev_ser.is_valid(), rev_ser.errors)
        self.assertNotIn('verified_by', rev_ser.validated_data)
        self.assertNotIn('verified_at', rev_ser.validated_data)
        self.assertNotIn('uploaded_by', rev_ser.validated_data)

        # Only the case's lawyer may verify (403 PermissionDenied otherwise).
        for non_owner in (self.client_user_1, self.lawyer_user_2, self.team_user):
            with self.assertRaises(PermissionDenied):
                verify_case_document(self.doc_1, non_owner, review_note='Attempt')

        self.doc_1.refresh_from_db()
        self.assertEqual(self.doc_1.status, DocumentStatus.PENDING_REVIEW)
        self.assertIsNone(self.doc_1.verified_by_id)

        # Case's lawyer succeeds and verified_by is set server-side.
        verified = verify_case_document(self.doc_1, self.lawyer_user_1, review_note='Verified in chamber.')
        self.assertEqual(verified.status, DocumentStatus.VERIFIED)
        self.assertEqual(verified.verified_by_id, self.lawyer_user_1.id)
        self.assertIsNotNone(verified.verified_at)
        self.assertEqual(verified.review_note, 'Verified in chamber.')

        # Serializer returns UUID strings for uploaded_by and verified_by (not User.__str__).
        self.api.force_authenticate(user=self.client_user_1)
        doc_res = self.api.get(self.urls['documents'])
        self.assertEqual(doc_res.status_code, status.HTTP_200_OK)
        self.assertEqual(doc_res.data[0]['uploaded_by'], str(self.client_user_1.id))
        self.assertEqual(doc_res.data[0]['verified_by'], str(self.lawyer_user_1.id))

    def test_next_hearing_trigger_updates_on_cancel(self):
        if connection.vendor != 'postgresql':
            self.skipTest('PostgreSQL trigger test')
        self.assertEqual(self.case_1.next_hearing_at, self.future_hearing.hearing_at)
        self.future_hearing.status = HearingStatus.CANCELLED
        self.future_hearing.save(update_fields=['status'])
        self.case_1.refresh_from_db()
        self.assertEqual(self.case_1.next_hearing_at, self.later_hearing.hearing_at)

    def test_document_requests_scoped_and_composite_pk_enforced(self):
        reqs_client1 = list(document_requests_queryset_for_user(self.client_user_1))
        self.assertEqual([r.id for r in reqs_client1], [self.doc_req_1.id])
        self.assertEqual(reqs_client1[0].get_channels_list(), ['sms', 'whatsapp'])
        self.assertEqual(reqs_client1[0].items.count(), 1)

        reqs_client2 = list(document_requests_queryset_for_user(self.client_user_2))
        self.assertEqual([r.id for r in reqs_client2], [self.doc_req_2.id])

        # Duplicate composite PK (case_id, user_id) must fail.
        with self.assertRaises(IntegrityError):
            from django.db import transaction
            with transaction.atomic():
                CaseTeamMember.objects.create(
                    case=self.case_1,
                    user=self.team_user,
                    team_role='duplicate',
                )
