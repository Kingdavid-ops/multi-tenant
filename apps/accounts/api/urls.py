from django.urls import path
from apps.accounts.api.views import (
    login_view,
    logout_view,
    me,
    my_devices,
    password_reset_confirm,
    password_reset_request,
    register_owner,
    revoke_device,
)

urlpatterns = [
    path("register/", register_owner, name="auth-register"),
    path("login/", login_view, name="auth-login"),
    path("logout/", logout_view, name="auth-logout"),
    path("me/", me, name="auth-me"),
    path("devices/", my_devices, name="auth-devices"),
    path("devices/<uuid:device_id>/revoke/", revoke_device, name="auth-device-revoke"),
    path("password-reset/", password_reset_request, name="auth-password-reset"),
    path("password-reset/confirm/", password_reset_confirm, name="auth-password-reset-confirm"),
]
