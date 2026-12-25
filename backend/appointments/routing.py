"""WebSocket routes (SYS-32)."""
from django.urls import path

from .consumers import ConversationConsumer

websocket_urlpatterns = [
    path('ws/conversations/<uuid:pk>/', ConversationConsumer.as_asgi()),
]
