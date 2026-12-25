"""Tests for the chat WebSocket and encrypted attachments (SYS-32)."""
import io
import os
import tempfile
import zipfile
from datetime import timedelta
from unittest.mock import patch

from asgiref.sync import sync_to_async
from channels.testing import WebsocketCommunicator
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from rest_framework import status

from accounts.models import AccountStatus, User
from accounts.tokens import issue_access_token, issue_refresh_token
from appointments import consumers, messaging_services
from appointments.models import Message
from config.asgi import application

from . import test_messages

IN_MEMORY = {'default': {'BACKEND': 'channels.layers.InMemoryChannelLayer'}}
PDF = b'%PDF-1.7\nchat attachment\n%%EOF'


class Helpers(test_messages.MessagingTests):
    """Reuses the users and helpers of the SYS-85 tests, without running those tests again."""

    def setUp(self):
        self.conversation_id, self.url = self._open()


for _name in [n for n in dir(Helpers) if n.startswith('test_')]:
    setattr(Helpers, _name, None)


@override_settings(CHANNEL_LAYERS=IN_MEMORY)
class ChatSocketTests(Helpers):
    def setUp(self):
        super().setUp()
        # channels.testing disables this per socket, but two sockets open at once restore it
        # too early, which would close the connection holding the TestCase transaction.
        patcher = patch('channels.db.close_old_connections', lambda **kwargs: None)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _socket(self, conversation_id=None):
        return WebsocketCommunicator(
            application, f'/ws/conversations/{conversation_id or self.conversation_id}/'
        )

    async def _connect(self, user):
        """An authenticated socket that has received "ready"."""
        socket = self._socket()
        self.assertTrue((await socket.connect())[0])
        token = await sync_to_async(issue_access_token)(user)
        await socket.send_json_to({'type': 'auth', 'token': token})
        self.assertEqual(await socket.receive_json_from(5), {'type': 'ready'})
        return socket

    async def _assert_closed(self, socket, first_message, code):
        self.assertTrue((await socket.connect())[0])
        await socket.send_json_to(first_message)
        closed = await socket.receive_output(5)
        self.assertEqual((closed['type'], closed['code']), ('websocket.close', code))

    def _post_and_commit(self, user, body):
        with self.captureOnCommitCallbacks(execute=True):
            return self._send(user, self.url, body)

    async def test_rest_message_reaches_both_participants_and_is_saved(self):
        lawyer = await self._connect(self.lawyer_user)
        client = await self._connect(self.client_user)

        sent = await sync_to_async(self._post_and_commit)(self.client_user, 'Hello live')
        for socket in (lawyer, client):
            event = await socket.receive_json_from(5)
            self.assertEqual(event, {'type': 'message', 'message': sent})
        self.assertTrue(await Message.objects.filter(pk=sent['id'], body='Hello live').aexists())

        await lawyer.disconnect()
        await client.disconnect()

    async def test_message_is_broadcast_only_after_commit(self):
        lawyer = await self._connect(self.lawyer_user)
        # TestCase never commits, so without running the on_commit hooks nothing may be sent.
        await sync_to_async(self._send)(self.client_user, self.url, 'Not committed')
        self.assertTrue(await lawyer.receive_nothing(0.3))
        await lawyer.disconnect()

    async def test_message_sent_over_the_socket_is_saved_and_broadcast(self):
        lawyer = await self._connect(self.lawyer_user)
        client = await self._connect(self.client_user)
        with patch.object(
            messaging_services.transaction, 'on_commit', lambda callback, robust: callback()
        ):
            await client.send_json_to(
                {'type': 'message', 'body': 'Via socket', 'sender_id': str(self.lawyer_user.id)}
            )
            event = await lawyer.receive_json_from(5)
        self.assertEqual(event['message']['sender_id'], str(self.client_user.id))
        self.assertTrue(
            await Message.objects.filter(pk=event['message']['id'], body='Via socket').aexists()
        )
        await lawyer.disconnect()
        await client.disconnect()

    async def test_bad_socket_input_gets_an_error_and_saves_nothing(self):
        client = await self._connect(self.client_user)
        for data in ({'type': 'message', 'body': '   '}, {'type': 'message'}, {'type': 'other'}, ['x']):
            await client.send_json_to(data)
            self.assertEqual((await client.receive_json_from(5))['type'], 'error')
        await client.send_to(text_data='not json')
        self.assertEqual((await client.receive_json_from(5))['type'], 'error')
        self.assertFalse(
            await Message.objects.filter(conversation_id=self.conversation_id).aexists()
        )
        await client.disconnect()

    async def test_missing_or_wrong_token_is_rejected(self):
        refresh = await sync_to_async(issue_refresh_token)(self.client_user)
        for first_message in (
            {'type': 'auth'},
            {'type': 'auth', 'token': 'nonsense'},
            {'type': 'auth', 'token': refresh},
            {'type': 'message', 'body': 'No token'},
        ):
            await self._assert_closed(
                self._socket(), first_message, consumers.CLOSE_UNAUTHENTICATED
            )
        self.assertFalse(
            await Message.objects.filter(conversation_id=self.conversation_id).aexists()
        )

    async def test_silent_socket_receives_nothing_and_is_closed(self):
        with patch.object(consumers, 'AUTH_TIMEOUT_SECONDS', 0.5):
            socket = self._socket()
            await socket.connect()
            await sync_to_async(self._post_and_commit)(self.client_user, 'Secret')
            closed = await socket.receive_output(5)
        self.assertEqual(closed['type'], 'websocket.close')
        self.assertEqual(closed['code'], consumers.CLOSE_UNAUTHENTICATED)

    async def test_socket_closes_when_the_token_expires(self):
        with override_settings(JWT_ACCESS_LIFETIME=timedelta(seconds=2)):
            socket = await self._connect(self.client_user)
        closed = await socket.receive_output(5)
        self.assertEqual(closed['code'], consumers.CLOSE_UNAUTHENTICATED)

    async def test_non_participants_are_rejected(self):
        for user in (self.other_client, self.other_lawyer, self.admin):
            token = await sync_to_async(issue_access_token)(user)
            await self._assert_closed(
                self._socket(), {'type': 'auth', 'token': token}, consumers.CLOSE_FORBIDDEN
            )
        token = await sync_to_async(issue_access_token)(self.client_user)
        await self._assert_closed(
            self._socket('00000000-0000-7000-8000-000000000000'),
            {'type': 'auth', 'token': token},
            consumers.CLOSE_FORBIDDEN,
        )

    async def test_suspended_user_cannot_send_on_an_open_socket(self):
        client = await self._connect(self.client_user)
        await User.objects.filter(pk=self.client_user.pk).aupdate(status=AccountStatus.SUSPENDED)
        await client.send_json_to({'type': 'message', 'body': 'Still here?'})
        closed = await client.receive_output(5)
        self.assertEqual(closed['code'], consumers.CLOSE_UNAUTHENTICATED)

    def test_message_stays_saved_when_the_broadcast_fails(self):
        with patch.object(messaging_services, '_broadcast', side_effect=OSError('Redis is down')):
            with self.assertLogs('django.test', 'ERROR'):
                sent = self._post_and_commit(self.client_user, 'Kept')
        self.assertTrue(Message.objects.filter(pk=sent['id']).exists())


class AttachmentTests(Helpers):
    def setUp(self):
        super().setUp()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name
        override = override_settings(CHAT_ATTACHMENTS_DIR=self.folder)
        override.enable()
        self.addCleanup(override.disable)

    def _upload(self, name='notes.pdf', content=PDF, user=None, **data):
        data['file'] = SimpleUploadedFile(name, content)
        return self._api(user or self.client_user).post(self.url, data, format='multipart')

    def _files(self):
        return [os.path.join(root, f) for root, _, files in os.walk(self.folder) for f in files]

    @staticmethod
    def _docx():
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, 'w') as archive:
            archive.writestr('[Content_Types].xml', '<Types/>')
            archive.writestr('word/document.xml', '<document/>')
        return buffer.getvalue()

    def test_upload_is_encrypted_and_both_participants_can_download_it(self):
        response = self._upload('চুক্তি final.pdf', body='Please read')
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.content)
        message = response.json()
        url = reverse('message-attachment', args=[self.conversation_id, message['id']])
        self.assertEqual(message['msg_type'], 'file')
        self.assertEqual(message['body'], 'Please read')
        self.assertEqual(message['attachment_name'], 'চুক্তি final.pdf')
        self.assertEqual(message['attachment_url'], url)
        self.assertNotIn('private://', response.content.decode())

        [path] = self._files()
        with open(path, 'rb') as stored:
            encrypted = stored.read()
        self.assertNotIn(b'chat attachment', encrypted)
        self.assertNotIn(b'%PDF', encrypted)

        for user in (self.client_user, self.lawyer_user):
            download = self._api(user).get(url)
            self.assertEqual(download.status_code, status.HTTP_200_OK)
            self.assertEqual(download.content, PDF)
            self.assertEqual(download['Content-Type'], 'application/pdf')
            self.assertEqual(download['Cache-Control'], 'no-store')
            self.assertEqual(download['X-Content-Type-Options'], 'nosniff')
            self.assertTrue(download['Content-Disposition'].startswith('attachment;'))

    def test_every_allowed_type_and_no_text(self):
        for name, content in (
            ('a.jpg', b'\xff\xd8\xff\xe0jpeg'),
            ('a.JPEG', b'\xff\xd8\xff\xe0jpeg'),
            ('a.png', b'\x89PNG\r\n\x1a\npng'),
            ('a.docx', self._docx()),
        ):
            with self.subTest(name=name):
                response = self._upload(name, content)
                self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.content)
                self.assertIsNone(response.json()['body'])

    def test_wrong_type_or_content_is_400(self):
        not_word = io.BytesIO()
        with zipfile.ZipFile(not_word, 'w') as archive:
            archive.writestr('evil.txt', 'x')
        for name, content in (
            ('run.exe', b'MZ'),
            ('page.html', b'<script>'),
            ('noextension', PDF),
            ('fake.pdf', b'MZ not a pdf'),
            ('fake.png', PDF),
            ('fake.docx', not_word.getvalue()),
            ('broken.docx', b'PK\x03\x04broken'),
            ('empty.pdf', b''),
        ):
            with self.subTest(name=name):
                response = self._upload(name, content)
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
                self.assertIn('file', response.json())
        self.assertEqual(self._files(), [])
        self.assertFalse(Message.objects.filter(conversation_id=self.conversation_id).exists())

    @override_settings(CHAT_ATTACHMENT_MAX_MB=1)
    def test_size_limit(self):
        limit = 1024 * 1024
        self.assertEqual(
            self._upload(content=PDF.ljust(limit, b' ')).status_code, status.HTTP_201_CREATED
        )
        self.assertEqual(
            self._upload(content=PDF.ljust(limit + 1, b' ')).status_code, status.HTTP_400_BAD_REQUEST
        )

    def test_outsiders_get_404(self):
        message = self._upload().json()
        for user in (self.other_client, self.other_lawyer, self.admin):
            self.assertEqual(
                self._api(user).get(message['attachment_url']).status_code, status.HTTP_404_NOT_FOUND
            )
            self.assertEqual(self._upload(user=user).status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(len(self._files()), 1)

    def test_message_without_a_stored_file_is_404(self):
        text = self._send(self.client_user, self.url, 'Just text')
        self.assertIsNone(text['attachment_url'])
        # Like the row in db/seed.sql: a reference without a file.
        seeded = Message.objects.create(
            conversation_id=self.conversation_id,
            sender=self.client_user,
            msg_type='file',
            attachment_url='private://chat/eviction-notice-full.pdf',
            attachment_name='eviction-notice-full.pdf',
        )
        for message_id in (text['id'], seeded.id):
            url = reverse('message-attachment', args=[self.conversation_id, message_id])
            self.assertEqual(
                self._api(self.client_user).get(url).status_code, status.HTTP_404_NOT_FOUND
            )

    def test_damaged_file_is_reported(self):
        message = self._upload().json()
        with open(self._files()[0], 'wb') as stored:
            stored.write(b'damaged')
        with self.assertLogs('django.request', 'ERROR'):
            response = self._api(self.client_user).get(message['attachment_url'])
        self.assertEqual(response.status_code, status.HTTP_500_INTERNAL_SERVER_ERROR)

    def test_file_is_removed_when_the_message_cannot_be_saved(self):
        with patch.object(Message, 'save', side_effect=RuntimeError('database error')):
            with self.assertRaises(RuntimeError):
                messaging_services.create_message(
                    self.client_user, self.conversation_id, upload=SimpleUploadedFile('a.pdf', PDF)
                )
        self.assertEqual(self._files(), [])


del Helpers  # abstract: nothing to run on its own
