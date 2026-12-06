import uuid
from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.password_validation import validate_password
from django.db import transaction
from rest_framework import serializers
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.models import EmployeeDevice
from apps.audit.services import log_audit
from apps.branches.models import Branch, Membership as BranchMembership
from apps.branding.models import CompanyBranding, UserAppearancePreference
from apps.companies.models import Company, Membership as CompanyMembership
from apps.permissions.services import provision_company_roles

User = get_user_model()


class UserProfileSerializer(serializers.ModelSerializer):
    theme_mode = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ["id", "username", "email", "first_name", "last_name", "phone_number", "theme_mode"]
        read_only_fields = ["id", "username", "email"]

    def get_theme_mode(self, obj):
        pref = getattr(obj, "appearance_preference", None)
        return pref.theme_mode if pref else UserAppearancePreference.ThemeMode.SYSTEM


class RegisterOwnerSerializer(serializers.Serializer):
    owner_name = serializers.CharField(max_length=150)
    email = serializers.EmailField()
    phone_number = serializers.CharField(max_length=20, required=False, allow_blank=True, default="")
    password = serializers.CharField(write_only=True, min_length=8)
    company_name = serializers.CharField(max_length=255)
    business_category = serializers.CharField(max_length=100)
    country = serializers.CharField(max_length=100, required=False, allow_blank=True, default="")
    branch_name = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")
    branch_address = serializers.CharField(required=False, allow_blank=True, default="")

    def validate_email(self, value):
        normalized = value.strip().lower()
        if User.objects.filter(email__iexact=normalized).exists():
            raise serializers.ValidationError("A user with this email already exists.")
        return normalized

    def validate_password(self, value):
        validate_password(value)
        return value

    @transaction.atomic
    def create(self, validated_data):
        name_parts = validated_data["owner_name"].strip().split(None, 1)
        first_name = name_parts[0]
        last_name = name_parts[1] if len(name_parts) > 1 else ""

        email = validated_data["email"]
        base_username = email.split("@")[0][:120]
        username = base_username
        if User.objects.filter(username=username).exists():
            username = f"{base_username}_{uuid.uuid4().hex[:6]}"

        user = User.objects.create_user(
            username=username,
            email=email,
            password=validated_data["password"],
            first_name=first_name,
            last_name=last_name,
            phone_number=validated_data.get("phone_number", ""),
        )
        UserAppearancePreference.objects.create(user=user)

        company = Company.objects.create(
            name=validated_data["company_name"].strip(),
            business_category=validated_data["business_category"].strip(),
            country=validated_data.get("country", "").strip() or " ",
        )
        CompanyMembership.objects.create(
            user=user,
            company=company,
            is_owner=True,
            status=CompanyMembership.Status.ACTIVE,
        )
        provision_company_roles(company)
        CompanyBranding.objects.create(
            company=company,
            contact_email=email,
            contact_phone=validated_data.get("phone_number", ""),
        )

        initial_branch = None
        if validated_data.get("branch_name", "").strip():
            initial_branch = Branch.objects.create(
                company=company,
                name=validated_data["branch_name"].strip(),
                address=validated_data.get("branch_address", "").strip() or "Main Location",
            )

        log_audit(
            company=company,
            branch=initial_branch,
            user=user,
            action="company.registered",
            target_model="Company",
            target_id=company.id,
            metadata={"company_name": company.name, "business_category": company.business_category},
        )

        refresh = RefreshToken.for_user(user)
        return {
            "user": user,
            "company": company,
            "initial_branch": initial_branch,
            "access": str(refresh.access_token),
            "refresh": str(refresh),
        }


class LoginSerializer(serializers.Serializer):
    email = serializers.CharField()
    password = serializers.CharField(write_only=True)

    def validate(self, attrs):
        identifier = attrs["email"].strip()
        password = attrs["password"]

        user = User.objects.filter(email__iexact=identifier).first()
        if not user:
            user = User.objects.filter(username=identifier).first()

        if not user:
            raise serializers.ValidationError("Invalid credentials.")

        authenticated = authenticate(username=user.username, password=password)
        if not authenticated:
            raise serializers.ValidationError("Invalid credentials.")
        if not authenticated.is_active:
            raise serializers.ValidationError("This account is disabled.")

        memberships = CompanyMembership.objects.filter(user=authenticated)
        if memberships.exists() and not memberships.filter(status=CompanyMembership.Status.ACTIVE).exists():
            raise serializers.ValidationError("Your account access has been suspended. Contact your administrator.")

        attrs["user"] = authenticated
        return attrs


class LogoutSerializer(serializers.Serializer):
    refresh = serializers.CharField()


class PasswordResetRequestSerializer(serializers.Serializer):
    email = serializers.EmailField()


class PasswordResetConfirmSerializer(serializers.Serializer):
    uid = serializers.CharField()
    token = serializers.CharField()
    new_password = serializers.CharField(write_only=True, min_length=8)

    def validate_new_password(self, value):
        validate_password(value)
        return value


class EmployeeDeviceSerializer(serializers.ModelSerializer):
    class Meta:
        model = EmployeeDevice
        fields = [
            "id",
            "device_name",
            "device_identifier",
            "device_type",
            "is_active",
            "last_login_at",
            "created_at",
        ]
        read_only_fields = ["id", "is_active", "last_login_at", "created_at"]


def build_user_context(user) -> dict:
    """Return user profile plus active company memberships and branch assignments."""
    memberships = (
        CompanyMembership.objects.select_related("company", "role")
        .prefetch_related("role__permissions")
        .filter(user=user, status=CompanyMembership.Status.ACTIVE)
    )
    company_list = []
    for m in memberships:
        branch_assignments = (
            BranchMembership.objects.select_related("branch", "role")
            .prefetch_related("role__permissions")
            .filter(
                membership=m,
                is_active=True,
                branch__company_id=m.company_id,
                role__company_id=m.company_id,
                role__scope="branch",
            )
        )
        branches = [
            {
                "branch_id": str(bm.branch.id),
                "branch_name": bm.branch.name,
                "is_active": bm.branch.is_active,
                "role": bm.role.name,
                "permissions": list(bm.role.permissions.values_list("codename", flat=True)),
            }
            for bm in branch_assignments
        ]
        company_permissions = []
        company_role_name = None
        if m.role and m.role.company_id == m.company_id and m.role.scope == "company":
            company_role_name = m.role.name
            company_permissions = list(m.role.permissions.values_list("codename", flat=True))

        company_list.append(
            {
                "membership_id": m.id,
                "company_id": str(m.company.id),
                "company_name": m.company.name,
                "is_owner": m.is_owner,
                "company_role": company_role_name,
                "company_permissions": company_permissions,
                "status": m.status,
                "branches": branches,
            }
        )
    return {
        "user": UserProfileSerializer(user).data,
        "companies": company_list,
    }
