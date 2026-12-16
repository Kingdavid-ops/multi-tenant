from django.urls import path
from apps.branding.api.views import CompanyBrandingView, UserAppearanceView

urlpatterns = [
    path("companies/<uuid:company_id>/", CompanyBrandingView.as_view(), name="company-branding"),
    path("me/appearance/", UserAppearanceView.as_view(), name="user-appearance"),
]
