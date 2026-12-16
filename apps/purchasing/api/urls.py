from django.urls import path
from apps.purchasing.api.views import (
    BranchPurchaseOrdersView,
    BranchReorderSuggestionsView,
    CompanySuppliersView,
    ProductPriceHistoryView,
    ReceivePurchaseOrderView,
    SupplierDetailView,
    SupplierPaymentsView,
)

urlpatterns = [
    path("companies/<uuid:company_id>/suppliers/", CompanySuppliersView.as_view(), name="company-suppliers"),
    path("suppliers/<uuid:supplier_id>/", SupplierDetailView.as_view(), name="supplier-detail"),
    path("suppliers/<uuid:supplier_id>/payments/", SupplierPaymentsView.as_view(), name="supplier-payments"),
    path("branches/<uuid:branch_id>/orders/", BranchPurchaseOrdersView.as_view(), name="branch-purchase-orders"),
    path("orders/<uuid:po_id>/receive/", ReceivePurchaseOrderView.as_view(), name="po-receive"),
    path("companies/<uuid:company_id>/products/<uuid:product_id>/price-history/", ProductPriceHistoryView.as_view(), name="product-price-history"),
    path("branches/<uuid:branch_id>/reorder-suggestions/", BranchReorderSuggestionsView.as_view(), name="branch-reorder-suggestions"),
]
