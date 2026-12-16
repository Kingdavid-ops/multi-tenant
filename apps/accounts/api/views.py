from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.tokens import default_token_generator
from django.core.mail import send_mail
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.api.serializer import (
    EmployeeDeviceSerializer,
    LoginSerializer,
    LogoutSerializer,
    PasswordResetConfirmSerializer,
    PasswordResetRequestSerializer,
    RegisterOwnerSerializer,
    UserProfileSerializer,
    build_user_context,
)
from apps.accounts.models import EmployeeDevice

User = get_user_model()


class RegisterOwnerView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(request=RegisterOwnerSerializer, responses=dict, tags=["Auth"])
    def post(self, request):
        serializer = RegisterOwnerSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        result = serializer.save()

        payload = {
            "access": result["access"],
            "refresh": result["refresh"],
            "user": UserProfileSerializer(result["user"]).data,
            "company": {
                "id": str(result["company"].id),
                "name": result["company"].name,
                "business_category": result["company"].business_category,
                "country": result["company"].country,
            },
        }
        if result["initial_branch"]:
            payload["initial_branch"] = {
                "id": str(result["initial_branch"].id),
                "name": result["initial_branch"].name,
            }
        return Response(payload, status=status.HTTP_201_CREATED)


class LoginView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(request=LoginSerializer, responses=dict, tags=["Auth"])
    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.validated_data["user"]
        refresh = RefreshToken.for_user(user)
        context = build_user_context(user)
        return Response(
            {
                "access": str(refresh.access_token),
                "refresh": str(refresh),
                **context,
            },
            status=status.HTTP_200_OK,
        )


class LogoutView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(request=LogoutSerializer, responses=dict, tags=["Auth"])
    def post(self, request):
        serializer = LogoutSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            token = RefreshToken(serializer.validated_data["refresh"])
            token.blacklist()
        except TokenError:
            return Response({"detail": "Invalid or expired refresh token."}, status=status.HTTP_400_BAD_REQUEST)
        return Response({"detail": "Logged out successfully."}, status=status.HTTP_200_OK)


class MeView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=dict, tags=["Auth"])
    def get(self, request):
        return Response(build_user_context(request.user))

    @extend_schema(request=UserProfileSerializer, responses=UserProfileSerializer, tags=["Auth"])
    def patch(self, request):
        serializer = UserProfileSerializer(request.user, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)


class PasswordResetRequestView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(request=PasswordResetRequestSerializer, responses=dict, tags=["Auth"])
    def post(self, request):
        serializer = PasswordResetRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = User.objects.filter(email__iexact=serializer.validated_data["email"]).first()
        if user:
            uid = urlsafe_base64_encode(force_bytes(user.pk))
            token = default_token_generator.make_token(user)
            send_mail(
                subject="Password Reset Request",
                message=f"Use uid={uid} and token={token} to reset your password.",
                from_email=getattr(settings, "DEFAULT_FROM_EMAIL", "noreply@example.com"),
                recipient_list=[user.email],
                fail_silently=True,
            )
        return Response(
            {"detail": "If an account with that email exists, password reset instructions have been sent."},
            status=status.HTTP_200_OK,
        )


class PasswordResetConfirmView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(request=PasswordResetConfirmSerializer, responses=dict, tags=["Auth"])
    def post(self, request):
        serializer = PasswordResetConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            uid = force_str(urlsafe_base64_decode(serializer.validated_data["uid"]))
            user = User.objects.get(pk=uid)
        except (TypeError, ValueError, OverflowError, User.DoesNotExist):
            return Response({"detail": "Invalid reset link."}, status=status.HTTP_400_BAD_REQUEST)

        if not default_token_generator.check_token(user, serializer.validated_data["token"]):
            return Response({"detail": "Invalid or expired reset token."}, status=status.HTTP_400_BAD_REQUEST)

        user.set_password(serializer.validated_data["new_password"])
        user.save(update_fields=["password"])
        return Response({"detail": "Password has been reset successfully."}, status=status.HTTP_200_OK)


class MyDevicesView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=EmployeeDeviceSerializer(many=True), tags=["Auth & Devices"])
    def get(self, request):
        devices = EmployeeDevice.objects.filter(user=request.user).order_by("-last_login_at")
        return Response(EmployeeDeviceSerializer(devices, many=True).data)

    @extend_schema(request=EmployeeDeviceSerializer, responses=EmployeeDeviceSerializer, tags=["Auth & Devices"])
    def post(self, request):
        serializer = EmployeeDeviceSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        device, _ = EmployeeDevice.objects.update_or_create(
            user=request.user,
            device_identifier=serializer.validated_data["device_identifier"],
            defaults={
                "device_name": serializer.validated_data["device_name"],
                "device_type": serializer.validated_data.get("device_type", EmployeeDevice.DeviceType.MOBILE),
                "is_active": True,
            },
        )
        return Response(EmployeeDeviceSerializer(device).data, status=status.HTTP_201_CREATED)


class RevokeDeviceView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=EmployeeDeviceSerializer, tags=["Auth & Devices"])
    def post(self, request, device_id):
        device = EmployeeDevice.objects.filter(id=device_id, user=request.user).first()
        if not device:
            return Response({"detail": "Device not found."}, status=status.HTTP_404_NOT_FOUND)
        device.is_active = False
        device.save(update_fields=["is_active"])
        return Response(EmployeeDeviceSerializer(device).data)
