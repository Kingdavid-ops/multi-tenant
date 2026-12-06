from django.http import JsonResponse
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny


@api_view(["GET"])
@permission_classes([AllowAny])
def api(request):
    endpoints = {
        "docs": "/api/docs/",
        "schema": "/api/schema/",
        "auth": {
            "register": "/api/v1/auth/register/",
            "login": "/api/v1/auth/login/",
            "logout": "/api/v1/auth/logout/",
            "me": "/api/v1/auth/me/",
            "token": "/api/token/",
            "token_refresh": "/api/token/refresh/",
        },
        "companies": "/api/v1/companies/",
        "branches": "/api/v1/branches/",
        "permissions": "/api/v1/permissions/",
        "catalog": "/api/v1/catalog/",
        "inventory": "/api/v1/inventory/",
        "sales": "/api/v1/sales/",
        "audit": "/api/v1/audit/",
        "branding": "/api/v1/branding/",
    }
    return JsonResponse(endpoints)
