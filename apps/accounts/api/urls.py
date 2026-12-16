from django.urls import path
from apps.accounts.api.views import (
    LoginView,
    LogoutView,
    MeView,
    MyDevicesView,
    PasswordResetConfirmView,
    PasswordResetRequestView,
    RegisterOwnerView,
    RevokeDeviceView,
)

urlpatterns = [
    path("register/", RegisterOwnerView.as_view(), name="auth-register"),
    path("login/", LoginView.as_view(), name="auth-login"),
    path("logout/", LogoutView.as_view(), name="auth-logout"),
    path("me/", MeView.as_view(), name="auth-me"),
    path("devices/", MyDevicesView.as_view(), name="auth-devices"),
    path("devices/<uuid:device_id>/revoke/", RevokeDeviceView.as_view(), name="auth-device-revoke"),
    path("password-reset/", PasswordResetRequestView.as_view(), name="auth-password-reset"),
    path("password-reset/confirm/", PasswordResetConfirmView.as_view(), name="auth-password-reset-confirm"),
]
