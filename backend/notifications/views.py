from django.utils import timezone
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import Notification, NotificationStatus
from .serializers import NotificationSerializer


class NotificationViewSet(viewsets.ReadOnlyModelViewSet):
    """Authenticated notification inbox. Every query is scoped to request.user."""
    serializer_class = NotificationSerializer
    permission_classes = (IsAuthenticated,)

    def get_queryset(self):
        return Notification.objects.filter(user=self.request.user).order_by("-created_at")

    @action(detail=False, methods=("get",), url_path="unread-count")
    def unread_count(self, request):
        count = self.get_queryset().filter(read_at__isnull=True).exclude(
            status=NotificationStatus.FAILED
        ).count()
        return Response({"unread_count": count})

    @action(detail=True, methods=("post",), url_path="read")
    def mark_read(self, request, pk=None):
        notification = self.get_object()
        if notification.read_at is None:
            notification.read_at = timezone.now()
            notification.status = NotificationStatus.READ
            notification.save(update_fields=("read_at", "status"))
        return Response(self.get_serializer(notification).data)

    @action(detail=False, methods=("post",), url_path="read-all")
    def mark_all_read(self, request):
        updated = self.get_queryset().filter(read_at__isnull=True).exclude(
            status=NotificationStatus.FAILED
        ).update(read_at=timezone.now(), status=NotificationStatus.READ)
        return Response({"updated": updated}, status=status.HTTP_200_OK)
