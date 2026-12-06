from django.urls import path
from apps.purchasing.api.views import (
    branch_purchase_orders,
    branch_reorder_suggestions,
    company_suppliers,
    product_price_history,
    receive_purchase_order,
    supplier_detail,
    supplier_payments,
)

urlpatterns = [
    path("companies/<uuid:company_id>/suppliers/", company_suppliers, name="company-suppliers"),
    path("suppliers/<uuid:supplier_id>/", supplier_detail, name="supplier-detail"),
    path("suppliers/<uuid:supplier_id>/payments/", supplier_payments, name="supplier-payments"),
    path("branches/<uuid:branch_id>/orders/", branch_purchase_orders, name="branch-purchase-orders"),
    path("orders/<uuid:po_id>/receive/", receive_purchase_order, name="po-receive"),
    path("companies/<uuid:company_id>/products/<uuid:product_id>/price-history/", product_price_history, name="product-price-history"),
    path("branches/<uuid:branch_id>/reorder-suggestions/", branch_reorder_suggestions, name="branch-reorder-suggestions"),
]
