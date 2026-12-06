from django.contrib import admin
from django.urls import path, include
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView, SpectacularRedocView

from rest_framework_simplejwt.views import (
    TokenObtainPairView,
    TokenRefreshView,
)


urlpatterns = [
    path('admin/', admin.site.urls),
    path('api/token/', TokenObtainPairView.as_view(), name='token_obtain_pair'),
    path('api/token/refresh/', TokenRefreshView.as_view(), name='token_refresh'),

    # OpenAPI / Swagger Documentation
    path('api/schema/', SpectacularAPIView.as_view(), name='schema'),
    path('api/docs/', SpectacularSwaggerView.as_view(url_name='schema'), name='swagger-ui'),
    path('api/redoc/', SpectacularRedocView.as_view(url_name='schema'), name='redoc'),

    # Existing legacy prefixes (kept for compatibility)
    path("company/api/", include('apps.companies.api.urls')),
    path("branches/api/", include('apps.branches.api.urls')),
    path("api/", include('api.urls')),

    # Versioned v1 APIs
    path("api/v1/auth/", include('apps.accounts.api.urls')),
    path("api/v1/companies/", include('apps.companies.api.urls')),
    path("api/v1/branches/", include('apps.branches.api.urls')),
    path("api/v1/permissions/", include('apps.permissions.api.urls')),
    path("api/v1/catalog/", include('apps.catalog.api.urls')),
    path("api/v1/inventory/", include('apps.inventory.api.urls')),
    path("api/v1/sales/", include('apps.sales.api.urls')),
    path("api/v1/audit/", include('apps.audit.api.urls')),
    path("api/v1/branding/", include('apps.branding.api.urls')),
]
