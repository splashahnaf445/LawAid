from django.urls import path

from .views import (
    AppointmentDetailView,
    AppointmentListCreateView,
    LawyerMySlotDetailView,
    LawyerMySlotsView,
    LawyerMyWeeklySlotsView,
    LawyerOpenSlotsView,
)

urlpatterns = [
    path('appointments/', AppointmentListCreateView.as_view(), name='appointment-list-create'),
    path('appointments/<uuid:pk>/', AppointmentDetailView.as_view(), name='appointment-detail'),
    path('lawyers/me/slots/', LawyerMySlotsView.as_view(), name='lawyer-my-slots'),
    path('lawyers/me/slots/weekly/', LawyerMyWeeklySlotsView.as_view(), name='lawyer-my-slots-weekly'),
    path('lawyers/me/slots/<uuid:slot_id>/', LawyerMySlotDetailView.as_view(), name='lawyer-my-slot-detail'),
    path('lawyers/<uuid:lawyer_id>/slots/', LawyerOpenSlotsView.as_view(), name='lawyer-open-slots'),
]
