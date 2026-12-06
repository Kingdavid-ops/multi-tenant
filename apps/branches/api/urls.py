from django.urls import path

from apps.branches.api.views import branch

urlpatterns = [
    path("branches", branch,name='branches')
]