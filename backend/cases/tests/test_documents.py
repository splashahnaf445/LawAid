"""
Tests for encrypted case documents: upload, download and review (SYS-36).

Covers:
- Client and lawyer upload (201) and download the same bytes back (200, attachment, no-store)
- The stored file is encrypted, lives in the private folder, and file_url is never returned
- Wrong extension, content that does not match, oversized or missing file -> 400, nothing stored
- Outsiders -> 404 everywhere; no login -> 401; client / team member review -> 403
- uploaded_by / verified_by / status in the request are ignored
- The other party is notified about an upload
"""
import io
import shutil
import tempfile
import zipfile
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from accounts.models import AccountStatus, ClientProfile, User, UserRole
from cases.document_storage import DOCX
from cases.models import Case, CaseDocument, CaseTeamMember, DocumentStatus
from lawyers.models import LawyerProfile, VerificationStatus
from notifications.models import Notification

PASSWORD = 'LawAid@123'
PDF_BYTES = b'%PDF-1.4\n' + b'Confidential affidavit text. ' * 20 + b'\n%%EOF'
PNG_BYTES = b'\x89PNG\r\n\x1a\n' + b'\x00' * 32
JPG_BYTES = b'\xff\xd8\xff\xe0' + b'\x00' * 32


def zip_bytes(*names):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w') as archive:
        for name in names:
            archive.writestr(name, '<xml/>')
    return buffer.getvalue()


DOCX_BYTES = zip_bytes('[Content_Types].xml', 'word/document.xml')


class CaseDocumentTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.lawyer = cls._user('lawyer', UserRole.LAWYER)
        cls.other_lawyer = cls._user('otherlawyer', UserRole.LAWYER)
        cls.team_lawyer = cls._user('team', UserRole.LAWYER)
        cls.client_user = cls._user('client', UserRole.CLIENT)
        cls.other_client = cls._user('otherclient', UserRole.CLIENT)
        cls.admin = cls._user('admin', UserRole.ADMIN)
        cls.case, cls.other_case = (
            Case.objects.create(
                case_no=f'SYS36-000{n}', title='Document Test Case', category='Civil Suit',
                lawyer_id=cls.lawyer.id, client_id=cls.client_user.id,
            ) for n in (1, 2)
        )
        CaseTeamMember.objects.create(case=cls.case, user=cls.team_lawyer, team_role='associate')

    @classmethod
    def _user(cls, name, role):
        user = User.objects.create_user(
            email=f'{name}.sys36@example.com', full_name=f'{name.title()} Test',
            password=PASSWORD, role=role, status=AccountStatus.ACTIVE,
        )
        if role == UserRole.LAWYER:
            LawyerProfile.objects.create(
                user=user, bar_council_no=f'SYS36-{name}', consultation_fee=Decimal('1000.00'),
                verification_status=VerificationStatus.APPROVED, verified_at=timezone.now(),
            )
        elif role == UserRole.CLIENT:
            ClientProfile.objects.create(user=user)
        return user

    def setUp(self):
        self.storage = Path(tempfile.mkdtemp(prefix='lawaid-sys36-'))
        self.addCleanup(shutil.rmtree, self.storage, ignore_errors=True)
        override = override_settings(CASE_DOCUMENTS_DIR=str(self.storage))
        override.enable()
        self.addCleanup(override.disable)
        self.api = APIClient()
        self.list_url = reverse('case-documents', kwargs={'case_id': self.case.id})

    def _url(self, name, document_id, case=None):
        return reverse(name, kwargs={'case_id': (case or self.case).id, 'document_id': document_id})

    def _upload(self, user=None, name='affidavit.pdf', content=PDF_BYTES, **extra):
        self.api.force_authenticate(user=user or self.client_user)
        body = {
            'file': SimpleUploadedFile(name, content, content_type='application/pdf'),
            'category': 'Affidavit', **extra,
        }
        return self.api.post(self.list_url, body, format='multipart')

    def _review(self, document_id, user=None, case=None, **body):
        self.api.force_authenticate(user=user or self.lawyer)
        return self.api.post(self._url('case-document-verify', document_id, case), body, format='json')

    def _stored_files(self):
        return [p for p in self.storage.rglob('*') if p.is_file()]

    # ---- upload and download --------------------------------------------

    def test_client_and_lawyer_upload_and_download(self):
        for uploader, other in (
            (self.client_user, self.lawyer), (self.lawyer, self.client_user),
        ):
            res = self._upload(
                uploader, name='হলফনামা "final".pdf', title='Main affidavit',
                # Spoofed fields are ignored:
                uploaded_by=str(self.other_client.id), verified_by=str(self.lawyer.id),
                status=DocumentStatus.VERIFIED, case_id=str(self.other_case.id),
            )
            self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
            self.assertNotIn('file_url', res.data)
            self.assertEqual(res.data['uploaded_by'], str(uploader.id))
            self.assertEqual(res.data['uploaded_by_name'], uploader.full_name)
            self.assertEqual(res.data['case_id'], str(self.case.id))
            self.assertEqual(res.data['title'], 'Main affidavit')
            self.assertEqual(res.data['file_name'], 'হলফনামা "final".pdf')
            self.assertEqual(res.data['status'], DocumentStatus.PENDING_REVIEW)
            self.assertIsNone(res.data['verified_by'])
            self.assertEqual(res.data['mime_type'], 'application/pdf')
            self.assertEqual(res.data['size_bytes'], len(PDF_BYTES))

            for user in (uploader, other, self.team_lawyer):
                self.api.force_authenticate(user=user)
                file_res = self.api.get(self._url('case-document-download', res.data['id']))
                self.assertEqual(file_res.status_code, status.HTTP_200_OK)
                self.assertEqual(file_res.content, PDF_BYTES)
                self.assertEqual(file_res['Content-Type'], 'application/pdf')
                self.assertEqual(file_res['Cache-Control'], 'no-store')
                self.assertEqual(file_res['X-Content-Type-Options'], 'nosniff')
                self.assertTrue(file_res['Content-Disposition'].startswith('attachment;'))
                self.assertIn('%E0%A6%B9', file_res['Content-Disposition'])

        self.api.force_authenticate(user=self.client_user)
        rows = self.api.get(self.list_url).data
        self.assertEqual([r['uploaded_by_name'] for r in rows], ['Lawyer Test', 'Client Test'])
        self.assertTrue(all('file_url' not in r for r in rows))

    def test_file_on_disk_is_encrypted(self):
        res = self._upload()
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        self.assertEqual(res.data['title'], 'affidavit.pdf')  # defaults to the file name
        (stored,) = self._stored_files()
        self.assertEqual(stored.name, f"{res.data['id']}.enc")
        ciphertext = stored.read_bytes()
        self.assertNotEqual(ciphertext, PDF_BYTES)
        self.assertNotIn(b'Confidential', ciphertext)
        self.assertNotIn(b'%PDF', ciphertext)

        # A tampered file is refused, never returned.
        stored.write_bytes(ciphertext[:-10])
        self.assertEqual(
            self.api.get(self._url('case-document-download', res.data['id'])).status_code,
            status.HTTP_500_INTERNAL_SERVER_ERROR,
        )
        stored.unlink()
        self.assertEqual(
            self.api.get(self._url('case-document-download', res.data['id'])).status_code,
            status.HTTP_404_NOT_FOUND,
        )

    def test_allowed_types(self):
        for name, content, mime in (
            ('scan.png', PNG_BYTES, 'image/png'),
            ('scan.JPG', JPG_BYTES, 'image/jpeg'),
            ('scan.jpeg', JPG_BYTES, 'image/jpeg'),
            ('draft.docx', DOCX_BYTES, DOCX),
        ):
            res = self._upload(name=name, content=content)
            self.assertEqual(res.status_code, status.HTTP_201_CREATED, msg=name)
            self.assertEqual(res.data['mime_type'], mime)

    def test_rejected_files_are_not_stored(self):
        for name, content in (
            ('virus.exe', b'MZ' + b'\x00' * 50),
            ('page.html', b'<script>alert(1)</script>'),
            ('notes.pdf', b'just a renamed text file'),
            ('photo.png', JPG_BYTES),
            ('archive.docx', zip_bytes('readme.txt')),
            ('broken.docx', b'PK\x03\x04 not really a zip'),
            ('noextension', PDF_BYTES),
            ('empty.pdf', b''),
        ):
            res = self._upload(name=name, content=content)
            self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, msg=name)
            self.assertIn('file', res.data)

        with override_settings(CASE_DOCUMENT_MAX_MB=1):
            res = self._upload(content=PDF_BYTES + b'\x00' * 1024 * 1024)
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('maximum size is 1 MB', str(res.data['file']))

        res = self._upload(category='  ')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('category', res.data)
        res = self.api.post(self.list_url, {'category': 'Affidavit'}, format='multipart')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('file', res.data)

        self.assertEqual(self._stored_files(), [])
        self.assertFalse(CaseDocument.objects.filter(case=self.case).exists())

    def test_failed_save_leaves_no_file_behind(self):
        self.api.raise_request_exception = False
        with patch('cases.services.create_notification', side_effect=RuntimeError('boom')):
            res = self._upload()
        self.assertEqual(res.status_code, status.HTTP_500_INTERNAL_SERVER_ERROR)
        self.assertEqual(self._stored_files(), [])
        self.assertFalse(CaseDocument.objects.filter(case=self.case).exists())

    # ---- review ----------------------------------------------------------

    def test_lawyer_verifies_and_rejects(self):
        document_id = self._upload().data['id']
        before = timezone.now()
        res = self._review(
            document_id, status='rejected', note='Page 3 is not readable.',
            verified_by=str(self.client_user.id), verified_at='2001-01-01T00:00:00Z',
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.assertEqual(res.data['status'], DocumentStatus.REJECTED)
        self.assertEqual(res.data['review_note'], 'Page 3 is not readable.')
        self.assertEqual(res.data['verified_by'], str(self.lawyer.id))

        res = self._review(document_id, status='verified')
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        document = CaseDocument.objects.get(pk=document_id)
        self.assertEqual(document.status, DocumentStatus.VERIFIED)
        self.assertEqual(document.verified_by_id, self.lawyer.id)
        self.assertGreaterEqual(document.verified_at, before)
        self.assertIsNone(document.review_note)  # the old rejection note is gone

        for bad in ('verified', 'pending_review', 'approved', None):
            res = self._review(document_id, status=bad)
            self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, msg=bad)
            self.assertIn('status', res.data)

        self.api.force_authenticate(user=self.client_user)
        self.assertEqual(self.api.get(self.list_url).data[0]['status'], DocumentStatus.VERIFIED)

    # ---- permissions -----------------------------------------------------

    def test_permissions(self):
        document_id = self._upload().data['id']
        download_url = self._url('case-document-download', document_id)

        for user in (self.other_client, self.other_lawyer, self.admin):
            with self.subTest(user=user.email):
                self.assertEqual(self._upload(user).status_code, status.HTTP_404_NOT_FOUND)
                self.assertEqual(self.api.get(download_url).status_code, status.HTTP_404_NOT_FOUND)
                self.assertEqual(self.api.get(self.list_url).status_code, status.HTTP_404_NOT_FOUND)
                self.assertEqual(
                    self._review(document_id, user, status='verified').status_code, status.HTTP_404_NOT_FOUND,
                )
        for user in (self.client_user, self.team_lawyer):
            self.assertEqual(
                self._review(document_id, user, status='verified').status_code, status.HTTP_403_FORBIDDEN,
            )
        self.assertEqual(self._upload(self.team_lawyer).status_code, status.HTTP_403_FORBIDDEN)

        # A document is only reachable through its own case.
        self.api.force_authenticate(user=self.lawyer)
        self.assertEqual(
            self.api.get(self._url('case-document-download', document_id, self.other_case)).status_code,
            status.HTTP_404_NOT_FOUND,
        )
        self.assertEqual(
            self._review(document_id, case=self.other_case, status='verified').status_code,
            status.HTTP_404_NOT_FOUND,
        )

        self.api.force_authenticate(user=None)
        for res in (
            self.api.post(self.list_url, {'category': 'x'}, format='multipart'),
            self.api.get(download_url),
            self.api.post(self._url('case-document-verify', document_id), {'status': 'verified'}, format='json'),
        ):
            self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)

        self.assertEqual(CaseDocument.objects.get(pk=document_id).status, DocumentStatus.PENDING_REVIEW)
        self.assertEqual(len(self._stored_files()), 1)

    # ---- notifications ---------------------------------------------------

    def test_other_party_is_notified(self):
        for uploader, recipient in (
            (self.client_user, self.lawyer), (self.lawyer, self.client_user),
        ):
            Notification.objects.filter(user__in=[self.client_user, self.lawyer]).delete()
            res = self._upload(uploader, title='Khatian copy')
            note = Notification.objects.get(user__in=[self.client_user, self.lawyer])
            self.assertEqual(note.user_id, recipient.id)
            self.assertEqual(note.kind, 'case_document_uploaded')
            self.assertEqual(str(note.entity_id), res.data['id'])
            self.assertIn('SYS36-0001', note.title)
            self.assertIn('Khatian copy', note.body)
            self.assertIn(uploader.full_name, note.body)
