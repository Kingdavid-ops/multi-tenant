from rest_framework import serializers
from apps.branding.models import CompanyBranding, UserAppearancePreference


class CompanyBrandingSerializer(serializers.ModelSerializer):
    class Meta:
        model = CompanyBranding
        fields = [
            "id",
            "company",
            "logo_url",
            "cover_image_url",
            "primary_color",
            "secondary_color",
            "accent_color",
            "background_color",
            "text_color",
            "contact_email",
            "contact_phone",
            "receipt_header",
            "receipt_footer",
            "allow_branch_overrides",
            "updated_at",
        ]
        read_only_fields = ["id", "company", "updated_at"]


class UserAppearancePreferenceSerializer(serializers.ModelSerializer):
    class Meta:
        model = UserAppearancePreference
        fields = ["theme_mode", "updated_at"]
        read_only_fields = ["updated_at"]
