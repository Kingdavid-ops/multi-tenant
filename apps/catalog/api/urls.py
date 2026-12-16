from django.urls import path
from apps.catalog.api.views import (
    BranchBarcodeLookupView,
    CategoryDetailView,
    CategoryListCreateView,
    ExportProductsCSVView,
    GenerateOrAssignBarcodeView,
    ImportProductsCSVView,
    ProductDetailView,
    ProductListCreateView,
)

urlpatterns = [
    path("companies/<uuid:company_id>/categories/", CategoryListCreateView.as_view(), name="catalog-categories"),
    path("companies/<uuid:company_id>/categories/<uuid:category_id>/", CategoryDetailView.as_view(), name="catalog-category-detail"),
    path("companies/<uuid:company_id>/products/", ProductListCreateView.as_view(), name="catalog-products"),
    path("companies/<uuid:company_id>/products/export/", ExportProductsCSVView.as_view(), name="catalog-products-export"),
    path("companies/<uuid:company_id>/products/import/", ImportProductsCSVView.as_view(), name="catalog-products-import"),
    path("companies/<uuid:company_id>/products/<uuid:product_id>/", ProductDetailView.as_view(), name="catalog-product-detail"),
    path("companies/<uuid:company_id>/products/<uuid:product_id>/generate-barcode/", GenerateOrAssignBarcodeView.as_view(), name="catalog-product-barcode"),
    path("branches/<uuid:branch_id>/barcode-lookup/", BranchBarcodeLookupView.as_view(), name="branch-barcode-lookup"),
]
