from django.db import transaction
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework import status

from apps.companies.api.serializer import CompanySerializer, MembershipSerializer
from apps.companies.models import Membership, Company


@api_view(['GET',"POST"])
@permission_classes([IsAuthenticated])
def company(request):
    if request.method == 'POST':
        serializer = CompanySerializer(data=request.data)

        if serializer.is_valid():
            with transaction.atomic():
                company = serializer.save()

                Membership.objects.create(
                    user=request.user,
                    company=company,
                    is_owner=True,
                    status="active"
                )

            return Response(
                CompanySerializer(company).data,
                status=status.HTTP_201_CREATED
            )

        return Response(
            serializer.errors,
            status=status.HTTP_400_BAD_REQUEST
        )

    if request.method == 'GET':
        memberships = memberships = request.user.membership_set.select_related('company').all()
        # companies = Company.objects.filter(
        #     membership__user=request.user
        # )

        return Response(MembershipSerializer(memberships,many=True).data)

