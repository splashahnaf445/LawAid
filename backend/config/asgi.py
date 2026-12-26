import os
from django.core.asgi import get_asgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
django_asgi_app = get_asgi_application()  # sets Django up; must run before the imports below

from channels.routing import ProtocolTypeRouter, URLRouter  # noqa: E402

from appointments.routing import websocket_urlpatterns  # noqa: E402

application = ProtocolTypeRouter({
    'http': django_asgi_app,
    # Each socket authenticates itself with the JWT access token (see appointments/consumers.py).
    'websocket': URLRouter(websocket_urlpatterns),
})
