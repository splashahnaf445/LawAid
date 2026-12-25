"""
REST API layer for Appointments & Availability.

All API code (permissions, serializers, views, URL routes) is grouped in this folder,
delegating all domain/booking logic to `appointments.services` (SYS-28).
"""
from .urls import appointment_urlpatterns, slot_urlpatterns

__all__ = ['appointment_urlpatterns', 'slot_urlpatterns']
