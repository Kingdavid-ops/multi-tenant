from django.http import JsonResponse
from rest_framework.decorators import api_view


@api_view(['GET'])
def api(request):
    endpoints= [
        'api/token/',
        'api/token/refresh/',
        'company/api/company/',
        'branches/api/branches/',
        'admin/'
    ]

    return JsonResponse(endpoints,safe=False)