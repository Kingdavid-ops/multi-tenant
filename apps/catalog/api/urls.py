from django.urls import path
from apps.catalog.api.views import (
    branch_barcode_lookup,
    category_detail,
    category_list_create,
    export_products_csv,
    generate_or_assign_barcode,
    import_products_csv,
    product_detail,
    product_list_create,
)

urlpatterns = [
    path("companies/<uuid:company_id>/categories/", category_list_create, name="catalog-categories"),
    path("companies/<uuid:company_id>/categories/<uuid:category_id>/", category_detail, name="catalog-category-detail"),
    path("companies/<uuid:company_id>/products/", product_list_create, name="catalog-products"),
    path("companies/<uuid:company_id>/products/export/", export_products_csv, name="catalog-products-export"),
    path("companies/<uuid:company_id>/products/import/", import_products_csv, name="catalog-products-import"),
    path("companies/<uuid:company_id>/products/<uuid:product_id>/", product_detail, name="catalog-product-detail"),
    path("companies/<uuid:company_id>/products/<uuid:product_id>/generate-barcode/", generate_or_assign_barcode, name="catalog-product-barcode"),
    path("branches/<uuid:branch_id>/barcode-lookup/", branch_barcode_lookup, name="branch-barcode-lookup"),
]
