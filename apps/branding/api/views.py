from drf_spectacular.utils import extend_schema
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.audit.services import log_audit
from apps.branding.api.serializer import (
    CompanyBrandingSerializer,
    UserAppearancePreferenceSerializer,
)
from apps.branding.models import CompanyBranding, UserAppearancePreference
from apps.permissions.services import get_company_and_membership, require_company_permission


@extend_schema(methods=["GET"], responses=CompanyBrandingSerializer, tags=["Branding"])
@extend_schema(methods=["PATCH"], request=CompanyBrandingSerializer, responses=CompanyBrandingSerializer, tags=["Branding"])
@api_view(["GET", "PATCH"])
@permission_classes([IsAuthenticated])
def company_branding(request, company_id):
    if request.method == "GET":
        company, _ = get_company_and_membership(request.user, company_id)
        branding, _ = CompanyBranding.objects.get_or_create(company=company)
        return Response(CompanyBrandingSerializer(branding).data)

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


@extend_schema(methods=["GET"], responses=UserAppearancePreferenceSerializer, tags=["Branding"])
@extend_schema(
    methods=["PUT", "PATCH"],
    request=UserAppearancePreferenceSerializer,
    responses=UserAppearancePreferenceSerializer,
    tags=["Branding"],
)
@api_view(["GET", "PUT", "PATCH"])
@permission_classes([IsAuthenticated])
def user_appearance(request):
    pref, _ = UserAppearancePreference.objects.get_or_create(user=request.user)
    if request.method == "GET":
        return Response(UserAppearancePreferenceSerializer(pref).data)

    serializer = UserAppearancePreferenceSerializer(
        pref, data=request.data, partial=(request.method == "PATCH")
    )
    serializer.is_valid(raise_exception=True)
    pref = serializer.save()
    return Response(UserAppearancePreferenceSerializer(pref).data)
