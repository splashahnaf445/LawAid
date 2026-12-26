from django.urls import path

from .messaging_views import (
    ConversationListView,
    ConversationMessagesView,
    MessageAttachmentView,
)
from .views import (
    AcceptAppointmentView,
    AcceptRescheduleView,
    AppointmentDetailView,
    AppointmentListCreateView,
    DeclineAppointmentView,
    LawyerMyAppointmentsView,
    LawyerMySlotDetailView,
    LawyerMySlotsView,
    LawyerMyWeeklySlotsView,
    LawyerOpenSlotsView,
    RescheduleAppointmentView,
)

urlpatterns = [
    path('appointments/', AppointmentListCreateView.as_view(), name='appointment-list-create'),
    path('appointments/<uuid:pk>/', AppointmentDetailView.as_view(), name='appointment-detail'),
    path('appointments/<uuid:pk>/accept/', AcceptAppointmentView.as_view(), name='appointment-accept'),
    path('appointments/<uuid:pk>/decline/', DeclineAppointmentView.as_view(), name='appointment-decline'),
    path('appointments/<uuid:pk>/reschedule/', RescheduleAppointmentView.as_view(), name='appointment-reschedule'),
    path('appointments/<uuid:pk>/reschedule/accept/', AcceptRescheduleView.as_view(), name='appointment-reschedule-accept'),
    path('lawyers/me/appointments/', LawyerMyAppointmentsView.as_view(), name='lawyer-my-appointments'),
    path('lawyers/me/slots/', LawyerMySlotsView.as_view(), name='lawyer-my-slots'),
    path('lawyers/me/slots/weekly/', LawyerMyWeeklySlotsView.as_view(), name='lawyer-my-slots-weekly'),
    path('lawyers/me/slots/<uuid:slot_id>/', LawyerMySlotDetailView.as_view(), name='lawyer-my-slot-detail'),
    path('lawyers/<uuid:lawyer_id>/slots/', LawyerOpenSlotsView.as_view(), name='lawyer-open-slots'),
    path('conversations/', ConversationListView.as_view(), name='conversation-list'),
    path('conversations/<uuid:pk>/messages/', ConversationMessagesView.as_view(), name='conversation-messages'),
    path(
        'conversations/<uuid:pk>/messages/<uuid:message_id>/attachment/',
        MessageAttachmentView.as_view(),
        name='message-attachment',
    ),
]
