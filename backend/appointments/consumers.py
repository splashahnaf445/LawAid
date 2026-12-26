"""
Real-time chat socket (SYS-32): ws/conversations/<conversation_id>/

  client -> {"type": "auth", "token": "<access token>"}   must be the first message
  server -> {"type": "ready"}                             authenticated, live from now on
  server -> {"type": "message", "message": {...}}         same shape as the REST Message
  client -> {"type": "message", "body": "..."}            optional; same as the REST POST
  server -> {"type": "error", "errors": {...}}            that message was not saved

The token travels in the first message, not in the URL, because URLs end up in server logs.
Until it has been checked the socket receives nothing. History is never sent here: after
"ready" the client calls GET .../messages/?after=<last id>.
"""
import asyncio
import json
import time

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncWebsocketConsumer
from django.http import Http404

from accounts.tokens import TokenError, authenticate_access_token, decode_token

from .messaging_serializers import MessageCreateSerializer
from .messaging_services import conversations_for, create_message, group_name

CLOSE_UNAUTHENTICATED = 4401  # missing, invalid or expired token: refresh it and reconnect
CLOSE_FORBIDDEN = 4403  # not a participant, or no such conversation
AUTH_TIMEOUT_SECONDS = 10


class ConversationConsumer(AsyncWebsocketConsumer):
    async def connect(self):
        self.conversation_id = self.scope['url_route']['kwargs']['pk']
        self.token = None
        self.group = None
        await self.accept()
        self._close_later(AUTH_TIMEOUT_SECONDS)

    async def disconnect(self, code):
        self.timer.cancel()
        if self.group:
            await self.channel_layer.group_discard(self.group, self.channel_name)

    async def receive(self, text_data=None, bytes_data=None):
        try:
            data = json.loads(text_data or '')
        except ValueError:
            data = None
        if not isinstance(data, dict):
            data = {}

        if self.group is None:
            await self._authenticate(data)
        elif data.get('type') == 'message':
            await self._save_message(data)
        else:
            await self._send_error({'type': ['Unknown message type.']})

    async def chat_message(self, event):
        """A saved message, broadcast by messaging_services.create_message."""
        await self.send(text_data=event['text'])

    # -- helpers --------------------------------------------------------------

    async def _authenticate(self, data):
        token = data.get('token')
        if data.get('type') != 'auth' or not isinstance(token, str):
            return await self.close(CLOSE_UNAUTHENTICATED)
        try:
            is_participant, expires_at = await self._check_access(token)
        except TokenError:
            return await self.close(CLOSE_UNAUTHENTICATED)
        if not is_participant:
            return await self.close(CLOSE_FORBIDDEN)

        self.token = token
        self.group = group_name(self.conversation_id)
        await self.channel_layer.group_add(self.group, self.channel_name)
        self._close_later(expires_at - time.time())  # a socket never outlives its token
        await self.send(text_data=json.dumps({'type': 'ready'}))

    @database_sync_to_async
    def _check_access(self, token):
        user = authenticate_access_token(token)
        is_participant = conversations_for(user).filter(pk=self.conversation_id).exists()
        return is_participant, decode_token(token, 'access')['exp']

    async def _save_message(self, data):
        serializer = MessageCreateSerializer(data=data)
        if not serializer.is_valid():
            return await self._send_error(serializer.errors)
        try:
            await self._create(serializer.validated_data['body'])
        except TokenError:
            await self.close(CLOSE_UNAUTHENTICATED)
        except Http404:
            await self.close(CLOSE_FORBIDDEN)

    @database_sync_to_async
    def _create(self, body):
        # Check the account again: it may have been suspended since the socket opened.
        create_message(authenticate_access_token(self.token), self.conversation_id, body=body)

    async def _send_error(self, errors):
        await self.send(text_data=json.dumps({'type': 'error', 'errors': errors}))

    def _close_later(self, seconds):
        """(Re)start the timer that closes this socket."""
        if getattr(self, 'timer', None):
            self.timer.cancel()

        async def close():
            await asyncio.sleep(max(seconds, 0))
            await self.close(CLOSE_UNAUTHENTICATED)

        self.timer = asyncio.create_task(close())
