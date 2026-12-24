from django.urls import path

from .views import (
    AppointmentDetailView,
    AppointmentListCreateView,
    LawyerOpenSlotsView,
)

urlpatterns = [
    path('appointments/', AppointmentListCreateView.as_view(), name='appointment-list-create'),
    path('appointments/<uuid:pk>/', AppointmentDetailView.as_view(), name='appointment-detail'),
    path('lawyers/<uuid:lawyer_id>/slots/', LawyerOpenSlotsView.as_view(), name='lawyer-open-slots'),
]
