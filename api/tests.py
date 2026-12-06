from datetime import date, timedelta
from decimal import Decimal
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from apps.audit.models import AuditLog
from apps.inventory.models import BranchInventory, InventoryLoss, StockBatch, StockMovement
from apps.permissions.models import Role
from apps.sales.models import Receipt, Sale


class MultiTenantSaaSPhase1Tests(APITestCase):
    def _register_company(self, email, company_name, branch_name="Ikeja Branch"):
        resp = self.client.post(
            "/api/v1/auth/register/",
            {
                "owner_name": "Ada Lovelace",
                "email": email,
                "phone_number": "+2348000000001",
                "password": "StrongPassword123!",
                "company_name": company_name,
                "business_category": "Supermarket",
                "country": "Nigeria",
                "branch_name": branch_name,
                "branch_address": "10 Allen Avenue",
            },
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.data)
        return resp.data

    def _auth(self, access_token):
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access_token}")

    def test_schema_and_docs_available(self):
        schema_resp = self.client.get("/api/schema/")
        self.assertEqual(schema_resp.status_code, status.HTTP_200_OK)
        docs_resp = self.client.get("/api/docs/")
        self.assertEqual(docs_resp.status_code, status.HTTP_200_OK)

    def test_owner_registration_company_bugfix_and_tenant_isolation(self):
        comp_a = self._register_company("ceo_a@example.com", "Alpha Mart", "Ikeja")
        comp_b = self._register_company("ceo_b@example.com", "Beta Mart", "Awka")

        # Verify GET /api/v1/companies/ works (fixed company_memberships bug)
        self._auth(comp_a["access"])
        list_resp = self.client.get("/api/v1/companies/")
        self.assertEqual(list_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(len(list_resp.data), 1)
        self.assertEqual(list_resp.data[0]["company"]["name"], "Alpha Mart")

        # Company B CEO cannot access Company A branches, dashboard, or audit logs
        self._auth(comp_b["access"])
        branch_a_id = comp_a["initial_branch"]["id"]
        company_a_id = comp_a["company"]["id"]

        self.assertEqual(
            self.client.get(f"/api/v1/branches/{branch_a_id}/").status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.get(f"/api/v1/companies/{company_a_id}/dashboard/").status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.get(f"/api/v1/audit/companies/{company_a_id}/logs/").status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_end_to_end_rbac_catalog_inventory_pos_receipt_and_dashboard(self):
        comp = self._register_company("owner@example.com", "Lagos Superstore", "Ikeja")
        company_id = comp["company"]["id"]
        ikeja_id = comp["initial_branch"]["id"]
        self._auth(comp["access"])

        # Create second branch (Lekki) via /api/v1/branches/
        lekki_resp = self.client.post(
            "/api/v1/branches/",
            {"company": company_id, "name": "Lekki", "address": "Admiralty Way"},
            format="json",
        )
        self.assertEqual(lekki_resp.status_code, status.HTTP_201_CREATED, lekki_resp.data)
        lekki_id = lekki_resp.data["id"]

        # Create a Category & Product with barcode
        cat_resp = self.client.post(
            f"/api/v1/catalog/companies/{company_id}/categories/",
            {"name": "Beverages"},
            format="json",
        )
        self.assertEqual(cat_resp.status_code, status.HTTP_201_CREATED)

        prod_resp = self.client.post(
            f"/api/v1/catalog/companies/{company_id}/products/",
            {
                "category": cat_resp.data["id"],
                "name": "Coca-Cola 50cl",
                "sku": "COKE-50",
                "unit_of_measurement": "pcs",
                "purchase_price": "200.00",
                "selling_price": "350.00",
                "min_stock_level": "5.000",
                "barcode": "5449000000996",
            },
            format="json",
        )
        self.assertEqual(prod_resp.status_code, status.HTTP_201_CREATED, prod_resp.data)
        product_id = prod_resp.data["id"]

        # Duplicate barcode in same company must be rejected
        dup_prod = self.client.post(
            f"/api/v1/catalog/companies/{company_id}/products/",
            {
                "name": "Fake Coke",
                "selling_price": "300.00",
                "barcode": "5449000000996",
            },
            format="json",
        )
        self.assertEqual(dup_prod.status_code, status.HTTP_400_BAD_REQUEST)

        # Generate internal barcode
        gen_bc = self.client.post(
            f"/api/v1/catalog/companies/{company_id}/products/{product_id}/generate-barcode/",
            {},
            format="json",
        )
        self.assertEqual(gen_bc.status_code, status.HTTP_201_CREATED)
        self.assertTrue(gen_bc.data["is_internal"])

        # Receive 20 units into Ikeja Branch
        recv_resp = self.client.post(
            f"/api/v1/inventory/branches/{ikeja_id}/adjust/",
            {
                "product_id": product_id,
                "quantity_delta": "20.000",
                "movement_type": "purchase",
                "reference": "PO-1001",
                "reason": "Opening stock",
            },
            format="json",
        )
        self.assertEqual(recv_resp.status_code, status.HTTP_200_OK, recv_resp.data)
        self.assertEqual(Decimal(recv_resp.data["quantity"]), Decimal("20.000"))

        # Invite a Cashier assigned ONLY to Ikeja
        cashier_role = Role.objects.get(company_id=company_id, name="Cashier")
        invite_resp = self.client.post(
            f"/api/v1/companies/{company_id}/employees/invite/",
            {
                "email": "cashier1@example.com",
                "full_name": "John Cashier",
                "password": "CashierPassword123!",
                "role_id": cashier_role.id,
                "branch_ids": [ikeja_id],
            },
            format="json",
        )
        self.assertEqual(invite_resp.status_code, status.HTTP_201_CREATED, invite_resp.data)
        cashier_membership_id = invite_resp.data["id"]

        # Log in as Cashier
        self.client.credentials()
        cashier_login = self.client.post(
            "/api/v1/auth/login/",
            {"email": "cashier1@example.com", "password": "CashierPassword123!"},
            format="json",
        )
        self.assertEqual(cashier_login.status_code, status.HTTP_200_OK)
        cashier_access = cashier_login.data["access"]
        cashier_refresh = cashier_login.data["refresh"]
        self._auth(cashier_access)

        # Cashier cannot change product price or access Lekki branch
        self.assertEqual(
            self.client.patch(
                f"/api/v1/catalog/companies/{company_id}/products/{product_id}/",
                {"selling_price": "999.00"},
                format="json",
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.get(f"/api/v1/inventory/branches/{lekki_id}/").status_code,
            status.HTTP_403_FORBIDDEN,
        )

        # Cashier looks up barcode at Ikeja (must NOT deduct stock)
        lookup = self.client.get(
            f"/api/v1/catalog/branches/{ikeja_id}/barcode-lookup/?code=5449000000996"
        )
        self.assertEqual(lookup.status_code, status.HTTP_200_OK)
        self.assertEqual(Decimal(lookup.data["available_quantity"]), Decimal("20.000"))

        # Cashier cannot apply unauthorized discount
        disc_checkout = self.client.post(
            f"/api/v1/sales/branches/{ikeja_id}/checkout/",
            {
                "items": [{"product_id": product_id, "quantity": "2.000", "discount_amount": "50.00"}],
                "payments": [{"method": "cash", "amount": "650.00"}],
            },
            format="json",
        )
        self.assertEqual(disc_checkout.status_code, status.HTTP_403_FORBIDDEN)

        # Cashier completes valid split-payment checkout with idempotency_key
        checkout_payload = {
            "items": [{"product_id": product_id, "quantity": "3.000"}],
            "payments": [
                {"method": "cash", "amount": "550.00"},
                {"method": "pos_terminal", "amount": "500.00", "reference": "POS-REF-1"},
            ],
            "customer_name": "Walk-in Customer",
            "idempotency_key": "txn-ikeja-001",
        }
        sale_resp = self.client.post(
            f"/api/v1/sales/branches/{ikeja_id}/checkout/",
            checkout_payload,
            format="json",
        )
        self.assertEqual(sale_resp.status_code, status.HTTP_201_CREATED, sale_resp.data)
        self.assertEqual(Decimal(sale_resp.data["total_amount"]), Decimal("1050.00"))
        receipt_number = sale_resp.data["receipt"]["receipt_number"]
        verify_token = sale_resp.data["receipt"]["verification_token"]

        # Re-submitting same idempotency_key must not deduct stock twice
        dup_sale = self.client.post(
            f"/api/v1/sales/branches/{ikeja_id}/checkout/",
            checkout_payload,
            format="json",
        )
        self.assertEqual(dup_sale.status_code, status.HTTP_200_OK)
        self.assertEqual(Sale.objects.filter(branch_id=ikeja_id).count(), 1)

        inv = BranchInventory.objects.get(branch_id=ikeja_id, product_id=product_id)
        self.assertEqual(inv.quantity, Decimal("17.000"))
        self.assertEqual(StockMovement.objects.filter(branch_id=ikeja_id).count(), 2)

        # Reprint increments reprint_count without touching stock or sales
        reprint = self.client.post(f"/api/v1/sales/receipts/{receipt_number}/reprint/")
        self.assertEqual(reprint.status_code, status.HTTP_200_OK)
        self.assertTrue(reprint.data["is_reprint"])
        self.assertEqual(reprint.data["reprint_count"], 1)

        # Public receipt verification works unauthenticated without leaking customer phone/name
        self.client.credentials()
        verify_resp = self.client.get(f"/api/v1/sales/public/receipts/verify/{verify_token}/")
        self.assertEqual(verify_resp.status_code, status.HTTP_200_OK)
        self.assertTrue(verify_resp.data["valid"])
        self.assertNotIn("customer_name", verify_resp.data)

        # Owner suspends Cashier -> refresh token blacklisted, login blocked, historical sale preserved
        self._auth(comp["access"])
        suspend_resp = self.client.post(
            f"/api/v1/companies/{company_id}/employees/{cashier_membership_id}/suspend/"
        )
        self.assertEqual(suspend_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(suspend_resp.data["status"], "suspended")

        # Cashier refresh token must fail
        refresh_attempt = self.client.post(
            "/api/token/refresh/", {"refresh": cashier_refresh}, format="json"
        )
        self.assertEqual(refresh_attempt.status_code, status.HTTP_401_UNAUTHORIZED)

        # Cashier login blocked while suspended
        blocked_login = self.client.post(
            "/api/v1/auth/login/",
            {"email": "cashier1@example.com", "password": "CashierPassword123!"},
            format="json",
        )
        self.assertEqual(blocked_login.status_code, status.HTTP_400_BAD_REQUEST)

        # CEO Dashboard & Branch Report & Branding & Audit Logs
        dash = self.client.get(f"/api/v1/companies/{company_id}/dashboard/")
        self.assertEqual(dash.status_code, status.HTTP_200_OK)
        self.assertEqual(Decimal(dash.data["total_company_revenue"]), Decimal("1050.00"))
        self.assertEqual(Decimal(dash.data["estimated_gross_profit"]), Decimal("450.00"))

        branch_rep = self.client.get(f"/api/v1/branches/{ikeja_id}/reports/summary/")
        self.assertEqual(branch_rep.status_code, status.HTTP_200_OK)
        self.assertEqual(branch_rep.data["all_time_sales"]["sales_count"], 1)

        branding_patch = self.client.patch(
            f"/api/v1/branding/companies/{company_id}/",
            {"primary_color": "#0EA5E9", "receipt_footer": "Visit again!"},
            format="json",
        )
        self.assertEqual(branding_patch.status_code, status.HTTP_200_OK)
        self.assertEqual(branding_patch.data["primary_color"], "#0EA5E9")

        appearance = self.client.put(
            "/api/v1/branding/me/appearance/",
            {"theme_mode": "dark"},
            format="json",
        )
        self.assertEqual(appearance.status_code, status.HTTP_200_OK)
        self.assertEqual(appearance.data["theme_mode"], "dark")

        logs = self.client.get(f"/api/v1/audit/companies/{company_id}/logs/")
        self.assertEqual(logs.status_code, status.HTTP_200_OK)
        self.assertGreaterEqual(AuditLog.objects.filter(company_id=company_id).count(), 5)
        self.assertEqual(Receipt.objects.count(), 1)

    def test_phase2_batches_fefo_transfers_purchasing_returns_shifts_and_csv(self):
        comp = self._register_company("phase2@example.com", "Phase2 Pharmacy", "Ikeja")
        company_id = comp["company"]["id"]
        ikeja_id = comp["initial_branch"]["id"]
        self._auth(comp["access"])

        lekki_resp = self.client.post(
            "/api/v1/branches/",
            {"company": company_id, "name": "Lekki", "address": "Lekki Phase 1"},
            format="json",
        )
        self.assertEqual(lekki_resp.status_code, status.HTTP_201_CREATED)
        lekki_id = lekki_resp.data["id"]

        # CSV Import Preview & Commit
        csv_data = (
            "name,sku,barcode,unit_of_measurement,purchase_price,selling_price,min_stock_level\n"
            "Paracetamol,PARA-1,111222333,packs,100.00,200.00,5.000\n"
            "Vitamin C,VITC-1,444555666,packs,150.00,300.00,5.000\n"
        )
        prev_resp = self.client.post(
            f"/api/v1/catalog/companies/{company_id}/products/import/?preview=true",
            {"csv_content": csv_data},
            format="json",
        )
        self.assertEqual(prev_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(prev_resp.data["valid_count"], 2)

        commit_resp = self.client.post(
            f"/api/v1/catalog/companies/{company_id}/products/import/?preview=false",
            {"csv_content": csv_data},
            format="json",
        )
        self.assertEqual(commit_resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(commit_resp.data["created_count"], 2)

        # Export CSV
        exp_resp = self.client.get(f"/api/v1/catalog/companies/{company_id}/products/export/")
        self.assertEqual(exp_resp.status_code, status.HTTP_200_OK)
        self.assertIn(b"Paracetamol", exp_resp.content)

        products = self.client.get(f"/api/v1/catalog/companies/{company_id}/products/").data
        para_id = next(p["id"] for p in products if p["name"] == "Paracetamol")

        # Price change logs ProductPriceHistory
        self.client.patch(
            f"/api/v1/catalog/companies/{company_id}/products/{para_id}/",
            {"selling_price": "250.00", "price_change_reason": "Supplier increase"},
            format="json",
        )
        ph_resp = self.client.get(
            f"/api/v1/purchasing/companies/{company_id}/products/{para_id}/price-history/"
        )
        self.assertEqual(ph_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(len(ph_resp.data), 1)

        # Create Supplier & Purchase Order, then receive into batch
        sup_resp = self.client.post(
            f"/api/v1/purchasing/companies/{company_id}/suppliers/",
            {"name": "MedSupply Ltd", "phone_number": "+2348011112222"},
            format="json",
        )
        self.assertEqual(sup_resp.status_code, status.HTTP_201_CREATED)
        supplier_id = sup_resp.data["id"]

        po_resp = self.client.post(
            f"/api/v1/purchasing/branches/{ikeja_id}/orders/",
            {
                "supplier_id": supplier_id,
                "items": [{"product_id": para_id, "ordered_qty": "10.000", "unit_cost": "100.00"}],
            },
            format="json",
        )
        self.assertEqual(po_resp.status_code, status.HTTP_201_CREATED)
        po_id = po_resp.data["id"]
        po_item_id = po_resp.data["items"][0]["id"]

        soon_date = (timezone.localdate() + timedelta(days=10)).isoformat()
        later_date = (timezone.localdate() + timedelta(days=90)).isoformat()

        recv_po = self.client.post(
            f"/api/v1/purchasing/orders/{po_id}/receive/",
            {
                "items": [
                    {
                        "po_item_id": po_item_id,
                        "received_qty": "10.000",
                        "batch_number": "BATCH-LATER",
                        "expiration_date": later_date,
                    }
                ]
            },
            format="json",
        )
        self.assertEqual(recv_po.status_code, status.HTTP_200_OK)
        self.assertEqual(recv_po.data["status"], "received")

        # Receive an earlier-expiring batch + an expired batch
        self.client.post(
            f"/api/v1/inventory/branches/{ikeja_id}/batches/",
            {
                "product_id": para_id,
                "batch_number": "BATCH-SOON",
                "quantity": "3.000",
                "expiration_date": soon_date,
            },
            format="json",
        )
        expired_date = (timezone.localdate() - timedelta(days=2)).isoformat()
        self.client.post(
            f"/api/v1/inventory/branches/{ikeja_id}/batches/",
            {
                "product_id": para_id,
                "batch_number": "BATCH-EXPIRED",
                "quantity": "2.000",
                "expiration_date": expired_date,
            },
            format="json",
        )

        # Expiring products dashboard shows RED and YELLOW
        exp_dash = self.client.get(
            f"/api/v1/inventory/branches/{ikeja_id}/expiring-products/?warning_days=30"
        )
        self.assertEqual(exp_dash.status_code, status.HTTP_200_OK)
        colors = [item["color_indicator"] for item in exp_dash.data]
        self.assertIn("RED", colors)
        self.assertIn("YELLOW", colors)

        # Expiration alerts + snooze
        alerts_resp = self.client.get(f"/api/v1/inventory/branches/{ikeja_id}/expiration-alerts/")
        self.assertEqual(alerts_resp.status_code, status.HTTP_200_OK)
        self.assertGreaterEqual(len(alerts_resp.data), 2)
        snooze_resp = self.client.post(
            f"/api/v1/inventory/alerts/{alerts_resp.data[0]['id']}/snooze/",
            {"hours": 12},
            format="json",
        )
        self.assertEqual(snooze_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(snooze_resp.data["status"], "snoozed")

        # Open Cashier Shift, Register Customer, Sell 4 units -> FEFO deducts 3 from BATCH-SOON and 1 from BATCH-LATER
        shift_resp = self.client.post(
            f"/api/v1/sales/branches/{ikeja_id}/shifts/open/",
            {"opening_cash": "500.00"},
            format="json",
        )
        self.assertEqual(shift_resp.status_code, status.HTTP_201_CREATED)
        shift_id = shift_resp.data["id"]

        cust_resp = self.client.post(
            f"/api/v1/sales/companies/{company_id}/customers/",
            {"name": "Chidi Obi", "phone_number": "08012345678"},
            format="json",
        )
        self.assertEqual(cust_resp.status_code, status.HTTP_201_CREATED)
        cust_id = cust_resp.data["id"]

        sale_resp = self.client.post(
            f"/api/v1/sales/branches/{ikeja_id}/checkout/",
            {
                "customer_id": cust_id,
                "items": [{"product_id": para_id, "quantity": "4.000"}],
                "payments": [{"method": "cash", "amount": "1000.00"}],
            },
            format="json",
        )
        self.assertEqual(sale_resp.status_code, status.HTTP_201_CREATED, sale_resp.data)
        sale_id = sale_resp.data["id"]

        self.assertEqual(
            StockBatch.objects.get(branch_id=ikeja_id, batch_number="BATCH-SOON").quantity,
            Decimal("0.000"),
        )
        self.assertEqual(
            StockBatch.objects.get(branch_id=ikeja_id, batch_number="BATCH-LATER").quantity,
            Decimal("9.000"),
        )

        # Damaged return does NOT return to sellable stock; creates InventoryLoss instead
        inv_before = BranchInventory.objects.get(branch_id=ikeja_id, product_id=para_id).quantity
        ret_resp = self.client.post(
            f"/api/v1/sales/branches/{ikeja_id}/returns/",
            {
                "sale_id": sale_id,
                "product_id": para_id,
                "quantity": "1.000",
                "condition": "damaged",
                "return_to_stock": True,
                "refund_amount": "250.00",
                "refund_method": "cash",
                "reason": "Crushed pack",
            },
            format="json",
        )
        self.assertEqual(ret_resp.status_code, status.HTTP_201_CREATED, ret_resp.data)
        self.assertFalse(ret_resp.data["return_to_stock"])
        self.assertEqual(
            BranchInventory.objects.get(branch_id=ikeja_id, product_id=para_id).quantity,
            inv_before,
        )
        self.assertEqual(InventoryLoss.objects.filter(branch_id=ikeja_id).count(), 1)

        # Close shift -> expected_cash = 500 + 1000 - 250 = 1250.00
        close_resp = self.client.post(
            f"/api/v1/sales/shifts/{shift_id}/close/",
            {"actual_cash": "1250.00"},
            format="json",
        )
        self.assertEqual(close_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(Decimal(close_resp.data["expected_cash"]), Decimal("1250.00"))
        self.assertEqual(Decimal(close_resp.data["discrepancy"]), Decimal("0.00"))

        # Branch-to-branch transfer: Ikeja -> Lekki (2 units)
        trf_resp = self.client.post(
            f"/api/v1/inventory/companies/{company_id}/transfers/",
            {
                "from_branch_id": ikeja_id,
                "to_branch_id": lekki_id,
                "items": [{"product_id": para_id, "requested_qty": "2.000"}],
            },
            format="json",
        )
        self.assertEqual(trf_resp.status_code, status.HTTP_201_CREATED)
        trf_id = trf_resp.data["id"]
        trf_item_id = trf_resp.data["items"][0]["id"]

        self.assertEqual(
            self.client.post(f"/api/v1/inventory/transfers/{trf_id}/approve/").status_code,
            status.HTTP_200_OK,
        )
        self.assertEqual(
            self.client.post(f"/api/v1/inventory/transfers/{trf_id}/dispatch/").status_code,
            status.HTTP_200_OK,
        )
        recv_trf = self.client.post(
            f"/api/v1/inventory/transfers/{trf_id}/receive/",
            {"items": [{"transfer_item_id": trf_item_id, "received_qty": "2.000"}]},
            format="json",
        )
        self.assertEqual(recv_trf.status_code, status.HTTP_200_OK)
        self.assertEqual(recv_trf.data["status"], "completed")
        self.assertEqual(
            BranchInventory.objects.get(branch_id=lekki_id, product_id=para_id).quantity,
            Decimal("2.000"),
        )

        # Employee device registration & revocation
        dev_resp = self.client.post(
            "/api/v1/auth/devices/",
            {"device_name": "CEO Phone", "device_identifier": "DEV-001", "device_type": "mobile"},
            format="json",
        )
        self.assertEqual(dev_resp.status_code, status.HTTP_201_CREATED)
        rev_resp = self.client.post(f"/api/v1/auth/devices/{dev_resp.data['id']}/revoke/")
        self.assertEqual(rev_resp.status_code, status.HTTP_200_OK)
        self.assertFalse(rev_resp.data["is_active"])
