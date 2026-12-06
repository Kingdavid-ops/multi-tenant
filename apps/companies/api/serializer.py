from rest_framework import serializers
from apps.companies.models import Company,Membership

class CompanySerializer(serializers.ModelSerializer):
    class Meta:
        model = Company
        fields = "__all__"

class MembershipSerializer(serializers.ModelSerializer):
    company = CompanySerializer(read_only=True)
    class Meta:
        model = Membership
        fields = "__all__"