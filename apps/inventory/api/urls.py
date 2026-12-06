from django.urls import path
from apps.inventory.api.views import (
    branch_inventory_list,
    branch_stock_adjust,
    branch_stock_movements,
)

urlpatterns = [
    path("branches/<uuid:branch_id>/", branch_inventory_list, name="branch-inventory"),
    path("branches/<uuid:branch_id>/adjust/", branch_stock_adjust, name="branch-inventory-adjust"),
    path("branches/<uuid:branch_id>/movements/", branch_stock_movements, name="branch-stock-movements"),
]
