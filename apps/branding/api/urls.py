from django.urls import path
from apps.branding.api.views import company_branding, user_appearance

urlpatterns = [
    path("companies/<uuid:company_id>/", company_branding, name="company-branding"),
    path("me/appearance/", user_appearance, name="user-appearance"),
]
