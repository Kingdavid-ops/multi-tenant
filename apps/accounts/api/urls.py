from django.urls import path
from apps.accounts.api.views import (
    login_view,
    logout_view,
    me,
    password_reset_confirm,
    password_reset_request,
    register_owner,
)

urlpatterns = [
    path("register/", register_owner, name="auth-register"),
    path("login/", login_view, name="auth-login"),
    path("logout/", logout_view, name="auth-logout"),
    path("me/", me, name="auth-me"),
    path("password-reset/", password_reset_request, name="auth-password-reset"),
    path("password-reset/confirm/", password_reset_confirm, name="auth-password-reset-confirm"),
]
