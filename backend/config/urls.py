from django.contrib import admin
from django.urls import path, include
from django.http import JsonResponse
from rest_framework_simplejwt.views import TokenRefreshView
from accounts.views import CustomTokenObtainPairView
from appointments.api.urls import appointment_urlpatterns, slot_urlpatterns

def api_root(request):
    return JsonResponse({
        "system": "LawAid Backend Judicial API",
        "version": "2.0.0",
        "modules": {
            "auth": "/api/auth/",
            "lawyers": "/api/lawyers/",
            "appointments": "/api/appointments/",
            "appointments_v1": "/api/v1/appointments/",
            "lawyer_slots_v1": "/api/v1/lawyers/<lawyer_id>/slots/",
        },
        "status": "online"
    })

urlpatterns = [
    path('', api_root, name='api-root'),
    path('admin/', admin.site.urls),

    # JWT Authentication
    path('api/auth/token/', CustomTokenObtainPairView.as_view(), name='token_obtain_pair'),
    path('api/auth/token/refresh/', TokenRefreshView.as_view(), name='token_refresh'),

    # Modular Domain Apps (/api/)
    path('api/auth/', include('accounts.urls')),
    path('api/lawyers/', include((slot_urlpatterns, 'slots_api'), namespace='slots')),
    path('api/lawyers/', include('lawyers.urls')),
    path('api/reference/', include('lawyers.reference_urls')),
    path('api/appointments/', include((appointment_urlpatterns, 'appointments_api'), namespace='appointments')),

    # Versioned API prefix (/api/v1/) for Appointments & Availability
    path('api/v1/lawyers/', include((slot_urlpatterns, 'slots_api'), namespace='slots_v1')),
    path('api/v1/appointments/', include((appointment_urlpatterns, 'appointments_api'), namespace='appointments_v1')),
]
