"""Role permissions for Appointment API endpoints."""
from rest_framework import permissions

from accounts.models import UserRole


class IsAuthenticatedClient(permissions.BasePermission):
    """Restricts appointment booking to authenticated client accounts."""
    message = 'Only client accounts can book appointments.'

    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated and getattr(user, 'role', None) == UserRole.CLIENT)


class IsAppointmentViewer(permissions.BasePermission):
    """Allows authenticated clients, lawyers, and admins."""
    message = 'You do not have permission to access appointments.'

    def has_permission(self, request, view):
        user = request.user
        if not (user and user.is_authenticated):
            return False
        role = getattr(user, 'role', None)
        return role in (UserRole.CLIENT, UserRole.LAWYER, UserRole.ADMIN) or bool(
            getattr(user, 'is_staff', False) or getattr(user, 'is_superuser', False)
        )
