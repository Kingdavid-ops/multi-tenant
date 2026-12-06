from django.urls import path
from apps.sales.api.views import (
    branch_sales_list,
    pos_checkout,
    public_receipt_verify,
    receipt_detail,
    receipt_reprint,
    sale_detail,
)

urlpatterns = [
    path("branches/<uuid:branch_id>/checkout/", pos_checkout, name="pos-checkout"),
    path("branches/<uuid:branch_id>/", branch_sales_list, name="branch-sales-list"),
    path("<uuid:sale_id>/", sale_detail, name="sale-detail"),
    path("receipts/<str:receipt_number>/", receipt_detail, name="receipt-detail"),
    path("receipts/<str:receipt_number>/reprint/", receipt_reprint, name="receipt-reprint"),
    path("public/receipts/verify/<str:verification_token>/", public_receipt_verify, name="receipt-public-verify"),
]
