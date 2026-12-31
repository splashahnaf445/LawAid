from django.contrib import admin
from django.urls import path, include
from django.http import JsonResponse
from rest_framework_simplejwt.views import TokenRefreshView
from accounts.views import CustomTokenObtainPairView
from accounts.admin_views import AdminDashboardView, VerificationStatsView
from accounts.admin_views import (
    AdminDashboardView, ClientActionView, ClientDetailView, ClientListView,
)

def api_root(request):
    return JsonResponse({
        "system": "LawAid Backend Judicial API",
        "version": "2.0.0",
        "modules": {
            "auth": "/api/auth/",
            "lawyers": "/api/lawyers/",
        },
        "status": "online"
    })

urlpatterns = [
    path('', api_root, name='api-root'),
    path('admin/', admin.site.urls),
    path('api/admin/dashboard/', AdminDashboardView.as_view()),

    # JWT Authentication
    path('api/auth/token/', CustomTokenObtainPairView.as_view(), name='token_obtain_pair'),
    path('api/auth/token/refresh/', TokenRefreshView.as_view(), name='token_refresh'),

    # Modular Domain Apps
    path('api/auth/', include('accounts.urls')),
    path('api/lawyers/', include('lawyers.urls')),
    path('api/v1/notifications/', include('notifications.urls')),
    path('api/reference/', include('lawyers.reference_urls')),
    path('api/v1/', include('appointments.urls')),
    path('api/v1/', include('cases.urls')),

    path('api/admin/clients/', ClientListView.as_view()),
    path('api/admin/clients/<uuid:pk>/', ClientDetailView.as_view()),
    path('api/admin/clients/<uuid:pk>/<str:action>/', ClientActionView.as_view()),
    path('api/admin/verification-stats/', VerificationStatsView.as_view()),
]
