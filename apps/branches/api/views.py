from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework import status
from apps.branches.api.serializer import BranchSerializer
from apps.companies.models import  Membership


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def branch(request):
    serializer = BranchSerializer(data=request.data)

    if serializer.is_valid():
        membership = Membership.objects.filter(
            user=request.user,
            company=serializer.validated_data["company"],
            status=Membership.Status.ACTIVE,
            is_owner=True
        ).first()

        if not membership:
            return Response(
                {"detail": "You don't have access to this company."},
                status=status.HTTP_403_FORBIDDEN
            )

        branch = serializer.save()

        return Response(
            BranchSerializer(branch).data,
            status=status.HTTP_201_CREATED
        )

    return Response(
        serializer.errors,
        status=status.HTTP_400_BAD_REQUEST
    )