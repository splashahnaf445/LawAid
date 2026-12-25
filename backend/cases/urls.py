from django.urls import path

from .views import (
    CaseDetailView,
    CaseDocumentListView,
    CaseHearingListView,
    CaseListView,
    CaseUpdateListView,
)

urlpatterns = [
    path('cases/', CaseListView.as_view(), name='case-list'),
    path('cases/<uuid:case_id>/', CaseDetailView.as_view(), name='case-detail'),
    path('cases/<uuid:case_id>/hearings/', CaseHearingListView.as_view(), name='case-hearings'),
    path('cases/<uuid:case_id>/documents/', CaseDocumentListView.as_view(), name='case-documents'),
    path('cases/<uuid:case_id>/updates/', CaseUpdateListView.as_view(), name='case-updates'),
]
