from drf_spectacular.utils import extend_schema
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit.services import log_audit
from apps.branding.api.serializer import (
    CompanyBrandingSerializer,
    UserAppearancePreferenceSerializer,
)
from apps.branding.models import CompanyBranding, UserAppearancePreference
from apps.permissions.services import get_company_and_membership, require_company_permission


class CompanyBrandingView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=CompanyBrandingSerializer, tags=["Branding"])
    def get(self, request, company_id):
        company, _ = get_company_and_membership(request.user, company_id)
        branding, _ = CompanyBranding.objects.get_or_create(company=company)
        return Response(CompanyBrandingSerializer(branding).data)

    @extend_schema(request=CompanyBrandingSerializer, responses=CompanyBrandingSerializer, tags=["Branding"])
    def patch(self, request, company_id):
        company, _ = require_company_permission(request.user, company_id, "branding.manage")
        branding, _ = CompanyBranding.objects.get_or_create(company=company)
        serializer = CompanyBrandingSerializer(branding, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        branding = serializer.save()
        log_audit(
            company=company,
            user=request.user,
            action="branding.updated",
            target_model="CompanyBranding",
            target_id=branding.id,
            metadata={"primary_color": branding.primary_color},
        )
        return Response(CompanyBrandingSerializer(branding).data)


class UserAppearanceView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=UserAppearancePreferenceSerializer, tags=["Branding"])
    def get(self, request):
        pref, _ = UserAppearancePreference.objects.get_or_create(user=request.user)
        return Response(UserAppearancePreferenceSerializer(pref).data)

    @extend_schema(
        request=UserAppearancePreferenceSerializer,
        responses=UserAppearancePreferenceSerializer,
        tags=["Branding"],
    )
    def put(self, request):
        return self._update(request, partial=False)

    @extend_schema(
        request=UserAppearancePreferenceSerializer,
        responses=UserAppearancePreferenceSerializer,
        tags=["Branding"],
    )
    def patch(self, request):
        return self._update(request, partial=True)

    def _update(self, request, partial: bool):
        pref, _ = UserAppearancePreference.objects.get_or_create(user=request.user)
        serializer = UserAppearancePreferenceSerializer(pref, data=request.data, partial=partial)
        serializer.is_valid(raise_exception=True)
        pref = serializer.save()
        return Response(UserAppearancePreferenceSerializer(pref).data)
