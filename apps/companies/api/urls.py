from django.urls import path

from apps.companies.api.views import company

urlpatterns = [
    path("company/", company,name='company')
]