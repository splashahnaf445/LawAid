from django.urls import path

from .views import (
    CaseDetailView,
    CaseDocumentDownloadView,
    CaseDocumentListView,
    CaseDocumentVerifyView,
    CaseHearingDetailView,
    CaseHearingListView,
    CaseListView,
    CaseStatusView,
    CaseUpdateListView,
    LawyerMyClientsView,
)

urlpatterns = [
    path('cases/', CaseListView.as_view(), name='case-list'),
    path('cases/<uuid:case_id>/', CaseDetailView.as_view(), name='case-detail'),
    path('cases/<uuid:case_id>/hearings/', CaseHearingListView.as_view(), name='case-hearings'),
    path(
        'cases/<uuid:case_id>/hearings/<uuid:hearing_id>/',
        CaseHearingDetailView.as_view(),
        name='case-hearing-detail',
    ),
    path('cases/<uuid:case_id>/documents/', CaseDocumentListView.as_view(), name='case-documents'),
    path(
        'cases/<uuid:case_id>/documents/<uuid:document_id>/download/',
        CaseDocumentDownloadView.as_view(),
        name='case-document-download',
    ),
    path(
        'cases/<uuid:case_id>/documents/<uuid:document_id>/verify/',
        CaseDocumentVerifyView.as_view(),
        name='case-document-verify',
    ),
    path('cases/<uuid:case_id>/status/', CaseStatusView.as_view(), name='case-status'),
    path('cases/<uuid:case_id>/updates/', CaseUpdateListView.as_view(), name='case-updates'),
    path('lawyers/me/clients/', LawyerMyClientsView.as_view(), name='lawyer-my-clients'),
]
