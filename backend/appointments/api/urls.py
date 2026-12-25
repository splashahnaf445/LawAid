"""
URL patterns for Appointments & Availability API.
Mounted in config/urls.py under BOTH `/api/` (legacy/OpenAPI docs) and `/api/v1/` (versioned prefix).
"""
from django.urls import path

from .views import (
    AppointmentCancelView,
    AppointmentDetailView,
    AppointmentHistoryView,
    AppointmentListCreateView,
    LawyerOpenSlotsView,
)

# Mounted at api/appointments/ and api/v1/appointments/
appointment_urlpatterns = [
    path('', AppointmentListCreateView.as_view(), name='appointments-list-create'),
    path('<uuid:appointment_id>/', AppointmentDetailView.as_view(), name='appointments-detail'),
    path('<uuid:appointment_id>/cancel/', AppointmentCancelView.as_view(), name='appointments-cancel'),
    path('<uuid:appointment_id>/history/', AppointmentHistoryView.as_view(), name='appointments-history'),
]

# Mounted at api/lawyers/<uuid:lawyer_id>/slots/ and api/v1/lawyers/<uuid:lawyer_id>/slots/
slot_urlpatterns = [
    path('<uuid:lawyer_id>/slots/', LawyerOpenSlotsView.as_view(), name='lawyer-open-slots'),
]

urlpatterns = appointment_urlpatterns
