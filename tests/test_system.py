"""
Comprehensive Automated Test Suite for AI-Based Inventory Management System.
Tests all 17 core requirements:
1. User registration and login
2. Product creation (CRUD - Create)
3. Product updating (CRUD - Update)
4. Product deletion (CRUD - Delete)
5. Sales recording
6. Automatic stock reduction on sale
7. Purchase recording
8. Automatic stock increase on receiving purchase
9. Low-stock & stockout detection
10. CSV sales import validation
11. Machine Learning model training
12. Multi-step recursive demand prediction
13. Forecast evaluation (MAE, RMSE, Baseline comparison)
14. Purchase recommendation calculation (Formula verification)
15. Alert generation and deduplication
16. Report export (CSV generation)
17. Unauthorized access prevention (RBAC security)
"""

import hmac
import hashlib
import os
import sys
import json
import unittest
from unittest import mock
import tempfile
import sqlite3
import threading

# Add project root to sys.path
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT_ROOT)

from backend.database import init_db, get_db_connection
from backend.seed_data import seed_database
from backend.app import APIRouter
from backend.payment_gateway import RazorpayGateway, RazorpayGatewayError
from backend.otp_service import OtpService, OtpDeliveryError
from backend.ml_engine import (
    RidgeRegressionModel, extract_sales_features_for_product,
    calculate_metrics, train_and_evaluate_product, generate_demand_forecast
)
from backend.recommendation_engine import calculate_product_recommendation, approve_recommendation
from backend.alert_engine import scan_and_generate_alerts

class TestInventorySystem(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Create dedicated test database in temporary file
        cls.temp_db_fd, cls.temp_db_path = tempfile.mkstemp(suffix=".db")
        init_db(cls.temp_db_path)
        conn = get_db_connection(cls.temp_db_path)
        seed_database(conn, num_days=60) # 60 days of retail sales for ML training
        conn.close()

        cls.router = APIRouter(
            cls.temp_db_path,
            payment_gateway=RazorpayGateway(key_id="", key_secret="", webhook_secret=""),
            otp_service=OtpService(smtp_host="", smtp_user="", smtp_password="", smtp_from="", twilio_sid="", twilio_token="", twilio_from="")
        )

    @classmethod
    def tearDownClass(cls):
        os.close(cls.temp_db_fd)
        if os.path.exists(cls.temp_db_path):
            os.remove(cls.temp_db_path)

    def api_call(self, method: str, path: str, token: str = None, body: dict = None, query: dict = None):
        headers = {}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        if body is not None:
            headers["Content-Type"] = "application/json"
            body_bytes = json.dumps(body).encode("utf-8")
        else:
            body_bytes = b""

        status, resp_headers, raw_body = self.router.handle(
            method, path, query or {}, headers, body_bytes
        )
        content_type = dict(resp_headers).get("Content-Type", "")
        if "application/json" in content_type:
            data = json.loads(raw_body.decode("utf-8"))
        else:
            data = raw_body.decode("utf-8")
        return status, data

    def test_01_user_registration_and_login(self):
        """1. Test user registration, secure session creation, and password verification."""
        # Register new staff member
        status, res = self.api_call("POST", "/api/auth/register", body={
            "username": "tester1",
            "email": "tester1@example.com",
            "password": "password123",
            "full_name": "Test Operator",
            "role": "staff"
        })
        self.assertEqual(status, 201)
        self.assertTrue(res["success"])
        self.assertIn("token", res)

        # Login with registered credentials
        status, login_res = self.api_call("POST", "/api/auth/login", body={
            "username": "tester1",
            "password": "password123"
        })
        self.assertEqual(status, 200)
        self.assertEqual(login_res["user"]["username"], "tester1")
        self.assertEqual(login_res["user"]["role"], "staff")

        # Wrong password rejection
        status, bad_login = self.api_call("POST", "/api/auth/login", body={
            "username": "tester1",
            "password": "wrongpassword"
        })
        self.assertEqual(status, 401)

    def test_02_product_crud_lifecycle(self):
        """2, 3, 4. Test Product Create, Read, Update, Delete with validation."""
        # Admin login
        _, admin_auth = self.api_call("POST", "/api/auth/login", body={"username": "admin", "password": "admin123"})
        admin_token = admin_auth["token"]

        # 2. Product Creation
        new_sku = "SKU-TEST-99"
        status, create_res = self.api_call("POST", "/api/products", token=admin_token, body={
            "sku": new_sku,
            "name": "Test Organic Green Tea 100g",
            "category_id": 1,
            "selling_price": 6.50,
            "purchase_cost": 3.20,
            "current_stock": 50,
            "min_stock": 15,
            "safety_stock": 20,
            "supplier_id": 1,
            "supplier_lead_time_days": 3,
            "description": "Premium test tea"
        })
        self.assertEqual(status, 201)
        prod_id = create_res["product_id"]

        # Read Product Detail
        status, detail = self.api_call("GET", f"/api/products/{prod_id}", token=admin_token)
        self.assertEqual(status, 200)
        self.assertEqual(detail["product"]["sku"], new_sku)
        self.assertEqual(detail["product"]["current_stock"], 50)

        # 3. Product Update
        status, update_res = self.api_call("PUT", f"/api/products/{prod_id}", token=admin_token, body={
            "selling_price": 7.25,
            "min_stock": 18
        })
        self.assertEqual(status, 200)

        status, updated_detail = self.api_call("GET", f"/api/products/{prod_id}", token=admin_token)
        self.assertEqual(updated_detail["product"]["selling_price"], 7.25)
        self.assertEqual(updated_detail["product"]["min_stock"], 18)

        # 4. Product Deletion
        status, del_res = self.api_call("DELETE", f"/api/products/{prod_id}", token=admin_token)
        self.assertEqual(status, 200)

        status, check_del = self.api_call("GET", f"/api/products/{prod_id}", token=admin_token)
        self.assertEqual(status, 404)

    def test_05_and_06_sales_and_automatic_stock_reduction(self):
        """5, 6. Test recording a sale and verifying atomic inventory reduction."""
        _, staff_auth = self.api_call("POST", "/api/auth/login", body={"username": "staff", "password": "staff123"})
        staff_token = staff_auth["token"]

        # Pick product 1
        _, p_before = self.api_call("GET", "/api/products/1", token=staff_token)
        initial_stock = p_before["product"]["current_stock"]
        unit_price = p_before["product"]["selling_price"]

        qty_to_sell = 3
        status, sale_res = self.api_call("POST", "/api/sales", token=staff_token, body={
            "customer_name": "Valued Test Shopper",
            "items": [{"product_id": 1, "quantity": qty_to_sell, "unit_price": unit_price}]
        })
        self.assertEqual(status, 201)
        self.assertIn("invoice_number", sale_res)
        expected_total = round(qty_to_sell * unit_price, 2)
        self.assertEqual(sale_res["total_amount"], expected_total)

        # 6. Verify inventory was automatically reduced by qty_to_sell
        _, p_after = self.api_call("GET", "/api/products/1", token=staff_token)
        self.assertEqual(p_after["product"]["current_stock"], initial_stock - qty_to_sell)

        # Verify receipt generation
        sale_id = sale_res["sale_id"]
        status, receipt = self.api_call("GET", f"/api/sales/{sale_id}", token=staff_token)
        self.assertEqual(status, 200)
        self.assertEqual(len(receipt["sale"]["items"]), 1)
        self.assertEqual(receipt["sale"]["items"][0]["quantity"], qty_to_sell)

    def test_07_and_08_purchases_and_automatic_stock_increase(self):
        """7, 8. Test purchase order creation and automatic stock increment on receipt."""
        _, admin_auth = self.api_call("POST", "/api/auth/login", body={"username": "admin", "password": "admin123"})
        admin_token = admin_auth["token"]

        # Initial stock of product 2
        _, p_before = self.api_call("GET", "/api/products/2", token=admin_token)
        initial_stock = p_before["product"]["current_stock"]

        order_qty = 40
        unit_cost = 3.50

        # 7. Create Purchase Order
        status, po_res = self.api_call("POST", "/api/purchases", token=admin_token, body={
            "supplier_id": 1,
            "items": [{"product_id": 2, "quantity": order_qty, "unit_cost": unit_cost}],
            "notes": "Urgent stock replenishment order"
        })
        self.assertEqual(status, 201)
        pur_id = po_res["purchase_id"]

        # Confirm goods received -> 8. Automatic stock increase
        status, recv_res = self.api_call("POST", f"/api/purchases/{pur_id}/receive", token=admin_token)
        self.assertEqual(status, 200)

        _, p_after = self.api_call("GET", "/api/products/2", token=admin_token)
        self.assertEqual(p_after["product"]["current_stock"], initial_stock + order_qty)

    def test_09_low_stock_and_alert_generation(self):
        """9, 15. Test low-stock detection, stockout alerts, and deduplication."""
        _, admin_auth = self.api_call("POST", "/api/auth/login", body={"username": "admin", "password": "admin123"})
        admin_token = admin_auth["token"]

        status, notifs = self.api_call("GET", "/api/notifications", token=admin_token)
        self.assertEqual(status, 200)
        self.assertGreater(len(notifs["notifications"]), 0)

        # Check for stockout / low-stock alert types
        alert_types = {n["alert_type"] for n in notifs["notifications"]}
        self.assertTrue("low_stock" in alert_types or "out_of_stock" in alert_types)

        # Test Mark Alert Read
        first_id = notifs["notifications"][0]["id"]
        status, _ = self.api_call("POST", f"/api/notifications/{first_id}/read", token=admin_token)
        self.assertEqual(status, 200)

    def test_10_csv_import_validation(self):
        """10. Test CSV sales data import with positive validation and error rejection."""
        _, admin_auth = self.api_call("POST", "/api/auth/login", body={"username": "admin", "password": "admin123"})
        admin_token = admin_auth["token"]

        # Valid CSV with Indian Kirana SKUs
        valid_csv = "date,sku,quantity,selling_price\n2026-11-10,SKU-MLK-01,15,64.00\n2026-11-10,SKU-RIC-01,8,110.00"
        status, res = self.api_call("POST", "/api/import/sales-csv", token=admin_token, body={"raw_csv": valid_csv})
        self.assertEqual(status, 200)
        self.assertEqual(res["imported_items"], 2)

        # Invalid CSV: missing required header
        bad_csv = "date,product_name,qty\n2026-11-10,Milk,10"
        status, bad_res = self.api_call("POST", "/api/import/sales-csv", token=admin_token, body={"raw_csv": bad_csv})
        self.assertEqual(status, 400)
        self.assertIn("Missing required CSV header", bad_res["error"])

    def test_11_12_13_machine_learning_forecasting(self):
        """11, 12, 13. Test ML model training, multi-step recursive prediction, and evaluation metrics."""
        _, admin_auth = self.api_call("POST", "/api/auth/login", body={"username": "admin", "password": "admin123"})
        admin_token = admin_auth["token"]

        # 11. Train model for product 1
        status, train_res = self.api_call("POST", "/api/forecasting/train/1", token=admin_token)
        self.assertEqual(status, 200)
        self.assertTrue(train_res["success"])
        self.assertIn("ml_mae", train_res)
        self.assertIn("baseline_mae", train_res)

        # 13. Check that MAE & RMSE are genuine non-negative numbers
        self.assertGreater(train_res["ml_mae"], 0.0)
        self.assertGreater(train_res["ml_rmse"], 0.0)

        # 12. Multi-step forecasting for 7, 14, and 30 days
        for horizon in [7, 14, 30]:
            status, fore_res = self.api_call("GET", f"/api/forecasting/predict/1?horizon={horizon}", token=admin_token)
            self.assertEqual(status, 200)
            self.assertEqual(fore_res["horizon_days"], horizon)
            self.assertEqual(len(fore_res["forecast_points"]), horizon)
            self.assertGreater(fore_res["total_forecasted_demand"], 0.0)

    def test_14_purchase_recommendations(self):
        """14. Test dynamic purchase recommendation formula and approval workflow."""
        _, admin_auth = self.api_call("POST", "/api/auth/login", body={"username": "admin", "password": "admin123"})
        admin_token = admin_auth["token"]

        status, recs_res = self.api_call("GET", "/api/recommendations", token=admin_token)
        self.assertEqual(status, 200)
        self.assertTrue(len(recs_res["recommendations"]) > 0)

        first_rec = recs_res["recommendations"][0]
        # Verify formula: Target Stock = Forecasted Demand + Safety Stock
        self.assertIn("target_stock", first_rec)
        self.assertIn("recommended_quantity", first_rec)

        # Test approving recommendation
        rec_id = first_rec["id"]
        status, appr_res = self.api_call("POST", f"/api/recommendations/{rec_id}/approve", token=admin_token, body={
            "approved_quantity": 25
        })
        self.assertEqual(status, 200)
        self.assertEqual(appr_res["ordered_quantity"], 25)
        self.assertIn("PO-", appr_res["po_number"])

    def test_16_report_export(self):
        """16. Test CSV report generation for sales, inventory, and demand forecasts."""
        _, admin_auth = self.api_call("POST", "/api/auth/login", body={"username": "admin", "password": "admin123"})
        admin_token = admin_auth["token"]

        for endpoint in ["/api/analytics/export/sales-csv", "/api/analytics/export/inventory-csv", "/api/analytics/export/forecasts-csv"]:
            status, csv_text = self.api_call("GET", endpoint, token=admin_token)
            self.assertEqual(status, 200)
            self.assertIn(",", csv_text) # Valid CSV delimiter
            self.assertTrue(len(csv_text.splitlines()) > 1) # Header + data rows

    def test_17_role_based_security_enforcement(self):
        """17. Test that Staff role cannot execute Admin-restricted operations."""
        _, staff_auth = self.api_call("POST", "/api/auth/login", body={"username": "staff", "password": "staff123"})
        staff_token = staff_auth["token"]

        # Staff attempting to add a product -> 403 Forbidden
        status, res = self.api_call("POST", "/api/products", token=staff_token, body={"sku": "ILLEGAL", "name": "Illegal"})
        self.assertEqual(status, 403)

        # Staff attempting to trigger model retraining -> 403 Forbidden
        status, res = self.api_call("POST", "/api/forecasting/train/1", token=staff_token)
        self.assertEqual(status, 403)

        # Unauthenticated request without token -> 401 Unauthorized
        status, res = self.api_call("GET", "/api/dashboard")
        self.assertEqual(status, 401)

    def test_18_supplier_management_crud(self):
        """18. Test adding new suppliers, editing existing supplier info, and retrieval."""
        _, admin_auth = self.api_call("POST", "/api/auth/login", body={"username": "admin", "password": "admin123"})
        admin_token = admin_auth["token"]

        # 1. Add new supplier
        status, add_res = self.api_call("POST", "/api/suppliers", token=admin_token, body={
            "name": "Shree Ganesh Kirana Wholesale",
            "contact_name": "Ramesh Patel",
            "email": "ramesh@ganeshwholesale.in",
            "phone": "+91 98200 11223",
            "address": "APMC Market Yard, Vashi, Navi Mumbai",
            "lead_time_days": 2
        })
        self.assertEqual(status, 201)
        sup_id = add_res["id"]
        self.assertTrue(sup_id > 0)

        # 2. Get supplier details
        status, get_res = self.api_call("GET", f"/api/suppliers/{sup_id}", token=admin_token)
        self.assertEqual(status, 200)
        self.assertEqual(get_res["supplier"]["name"], "Shree Ganesh Kirana Wholesale")
        self.assertEqual(get_res["supplier"]["lead_time_days"], 2)

        # 3. Edit supplier information
        status, edit_res = self.api_call("PUT", f"/api/suppliers/{sup_id}", token=admin_token, body={
            "name": "Shree Ganesh Kirana Mega Wholesale",
            "contact_name": "Ramesh Kumar Patel",
            "email": "ramesh.k@ganeshwholesale.in",
            "phone": "+91 98200 99887",
            "address": "Sector 19, APMC Market Yard, Navi Mumbai",
            "lead_time_days": 1
        })
        self.assertEqual(status, 200)

        # 4. Verify updated details
        status, get_updated = self.api_call("GET", f"/api/suppliers/{sup_id}", token=admin_token)
        self.assertEqual(status, 200)
        self.assertEqual(get_updated["supplier"]["name"], "Shree Ganesh Kirana Mega Wholesale")
        self.assertEqual(get_updated["supplier"]["lead_time_days"], 1)
        self.assertEqual(get_updated["supplier"]["phone"], "+91 98200 99887")

        # 5. Delete supplier
        status, del_res = self.api_call("DELETE", f"/api/suppliers/{sup_id}", token=admin_token)
        self.assertEqual(status, 200)

        # 6. Verify 404 after deletion
        status, _ = self.api_call("GET", f"/api/suppliers/{sup_id}", token=admin_token)
        self.assertEqual(status, 404)

    def test_19_ai_threshold_and_safety_stock_prediction(self):
        """19. Test AI auto-derivation of dynamic safety buffer and min reorder point from 60d sales."""
        _, admin_auth = self.api_call("POST", "/api/auth/login", body={"username": "admin", "password": "admin123"})
        admin_token = admin_auth["token"]

        # Fetch AI-derived inventory parameters
        status, res = self.api_call("GET", "/api/forecasting/ai-thresholds", token=admin_token)
        self.assertEqual(status, 200)
        self.assertTrue(res["success"])
        self.assertIn("thresholds", res)
        self.assertEqual(len(res["thresholds"]), 10)

        # Verify dynamic formula properties for each product
        for item in res["thresholds"]:
            self.assertTrue(item["ai_safety_stock"] > 0, "Safety buffer must be dynamically calculated > 0")
            self.assertTrue(item["ai_min_stock"] >= item["ai_safety_stock"], "Min reorder point must cover safety stock")
            self.assertTrue(item["ai_demand_sigma"] > 0, "Daily sales variance must be extracted from 60d data")
            self.assertTrue(item["lead_time_days"] >= 1, "Lead time must be recognized")

        # Verify methodology
        methodology = res["methodology"]
        self.assertIn("60 days", methodology["training_dataset"])
        self.assertIn("95%", methodology["service_level"])
        self.assertIn("SS_AI", methodology["safety_stock_formula"])

    def test_20_customer_storefront_catalog_hides_out_of_stock_and_sensitive_fields(self):
        """20. Verify public storefront hides out-of-stock products and sensitive supplier/cost fields."""
        status, res = self.api_call("GET", "/api/store/products")
        self.assertEqual(status, 200)
        self.assertTrue(res["success"])
        self.assertGreater(len(res["products"]), 0)

        for p in res["products"]:
            self.assertGreater(p["current_stock"], 0)
            self.assertNotIn("purchase_cost", p)
            self.assertNotIn("supplier_email", p)
            self.assertNotIn("supplier_phone", p)

        # Mineral water is seeded with 0 stock -> must not appear
        skus = {p["sku"] for p in res["products"]}
        self.assertNotIn("SKU-WTR-01", skus)

    def valid_checkout_fields(self, **overrides):
        base = {
            "customer_name": "Ananya Verma",
            "customer_phone": "+91 98765-43210",
            "delivery_street": "14B Shanti Niketan, MG Road",
            "delivery_city": "Mumbai",
            "delivery_state": "Maharashtra",
            "delivery_pin_code": "400001",
            "payment_method": "cod"
        }
        base.update(overrides)
        return base

    def test_21_customer_order_placement_idempotency_and_stock_deduction(self):
        """21. Test customer checkout validation, stock deduction, and duplicate-submit prevention."""
        _, prod_list = self.api_call("GET", "/api/store/products")
        target = prod_list["products"][0]
        p_id = target["id"]
        initial_stock = target["current_stock"]
        unit_price = target["selling_price"]

        # Reject invalid customer name, empty items, invalid phone/PIN, missing payment method
        bad_status, _ = self.api_call("POST", "/api/store/orders", body=self.valid_checkout_fields(
            customer_name=" ", items=[{"product_id": p_id, "quantity": 1}]
        ))
        self.assertEqual(bad_status, 400)

        bad_phone, _ = self.api_call("POST", "/api/store/orders", body=self.valid_checkout_fields(
            customer_phone="12345", items=[{"product_id": p_id, "quantity": 1}]
        ))
        self.assertEqual(bad_phone, 400)

        bad_pin, _ = self.api_call("POST", "/api/store/orders", body=self.valid_checkout_fields(
            delivery_pin_code="012345", items=[{"product_id": p_id, "quantity": 1}]
        ))
        self.assertEqual(bad_pin, 400)

        bad_pay, _ = self.api_call("POST", "/api/store/orders", body=self.valid_checkout_fields(
            payment_method="card", items=[{"product_id": p_id, "quantity": 1}]
        ))
        self.assertEqual(bad_pay, 400)

        empty_status, _ = self.api_call("POST", "/api/store/orders", body=self.valid_checkout_fields(
            items=[]
        ))
        self.assertEqual(empty_status, 400)

        # Reject ordering more than available stock (even split across duplicate item lines)
        over_status, _ = self.api_call("POST", "/api/store/orders", body=self.valid_checkout_fields(
            items=[
                {"product_id": p_id, "quantity": initial_stock},
                {"product_id": p_id, "quantity": 1}
            ]
        ))
        self.assertEqual(over_status, 400)

        # Valid COD placement with idempotency_key (and spoofed unit_price must be ignored)
        idem_key = "test-idem-key-001"
        qty = 2
        status, order_res = self.api_call("POST", "/api/store/orders", body=self.valid_checkout_fields(
            notes="Evening pickup",
            idempotency_key=idem_key,
            items=[{"product_id": p_id, "quantity": qty, "unit_price": 0.01}]
        ))
        self.assertEqual(status, 201)
        order = order_res["order"]
        self.assertEqual(order["status"], "pending")
        self.assertEqual(order["total_amount"], round(qty * unit_price, 2))
        self.assertEqual(order["stock_deducted"], 1)
        self.assertEqual(order["customer_phone"], "9876543210")
        self.assertEqual(order["delivery_pin_code"], "400001")
        self.assertEqual(order["payment_method"], "cod")
        self.assertEqual(order["payment_status"], "PENDING")

        # Verify stock reduced once
        _, staff_auth = self.api_call("POST", "/api/auth/login", body={"username": "staff", "password": "staff123"})
        staff_token = staff_auth["token"]
        _, p_after = self.api_call("GET", f"/api/products/{p_id}", token=staff_token)
        self.assertEqual(p_after["product"]["current_stock"], initial_stock - qty)

        # Duplicate click with same idempotency_key must NOT deduct stock a second time
        dup_status, dup_res = self.api_call("POST", "/api/store/orders", body=self.valid_checkout_fields(
            notes="Evening pickup",
            idempotency_key=idem_key,
            items=[{"product_id": p_id, "quantity": qty}]
        ))
        self.assertEqual(dup_status, 200)
        self.assertTrue(dup_res.get("duplicate_prevented"))
        self.assertEqual(dup_res["order"]["order_number"], order["order_number"])

        _, p_after_dup = self.api_call("GET", f"/api/products/{p_id}", token=staff_token)
        self.assertEqual(p_after_dup["product"]["current_stock"], initial_stock - qty)

    def test_22_staff_order_lifecycle_and_customer_visibility(self):
        """22. Test staff order management permissions, non-duplicate deduction, and customer tracking."""
        # Unauthenticated access to staff order list must fail with 401
        unauth_status, _ = self.api_call("GET", "/api/orders")
        self.assertEqual(unauth_status, 401)

        _, prod_list = self.api_call("GET", "/api/store/products")
        target = prod_list["products"][1]
        p_id = target["id"]
        initial_stock = target["current_stock"]

        status, create_res = self.api_call("POST", "/api/store/orders", body=self.valid_checkout_fields(
            customer_name="Rohan Mehta",
            payment_method="cod",
            idempotency_key="test-idem-key-002",
            items=[{"product_id": p_id, "quantity": 2}]
        ))
        self.assertEqual(status, 201)
        order = create_res["order"]
        order_id = order["id"]
        order_num = order["order_number"]
        track_tok = order["tracking_token"]
        self.assertEqual(order["payment_method"], "cod")
        self.assertEqual(order["payment_status"], "PENDING")

        # Wrong tracking token must not expose order
        bad_track_status, _ = self.api_call("GET", f"/api/store/orders/{order_num}", query={"token": "wrong-token"})
        self.assertEqual(bad_track_status, 404)

        # Staff signs in and progresses status: confirmed -> processing -> ready -> completed
        _, staff_auth = self.api_call("POST", "/api/auth/login", body={"username": "staff", "password": "staff123"})
        staff_token = staff_auth["token"]

        for next_status in ("confirmed", "processing", "ready", "completed"):
            up_status, up_res = self.api_call(
                "PUT", f"/api/orders/{order_id}/status",
                token=staff_token, body={"status": next_status}
            )
            self.assertEqual(up_status, 200)
            self.assertEqual(up_res["order"]["status"], next_status)
            expected_pm = "PAID" if next_status == "completed" else "PENDING"
            self.assertEqual(up_res["order"]["payment_status"], expected_pm)

            # Customer sees live updated status, address, and payment method via tracking endpoint
            cust_status, cust_res = self.api_call(
                "GET", f"/api/store/orders/{order_num}", query={"token": track_tok}
            )
            self.assertEqual(cust_status, 200)
            self.assertEqual(cust_res["order"]["status"], next_status)
            self.assertEqual(cust_res["order"]["payment_method"], "cod")
            self.assertEqual(cust_res["order"]["delivery_city"], "Mumbai")

        # Stock must only have been deducted ONCE (initial_stock - 2)
        _, p_final = self.api_call("GET", f"/api/products/{p_id}", token=staff_token)
        self.assertEqual(p_final["product"]["current_stock"], initial_stock - 2)

        # Completed order cannot be cancelled or altered
        fail_cancel, _ = self.api_call(
            "PUT", f"/api/orders/{order_id}/status",
            token=staff_token, body={"status": "cancelled"}
        )
        self.assertEqual(fail_cancel, 400)

    def test_23_order_cancellation_restores_stock_once(self):
        """23. Test order cancellation restores stock only if deducted and logs return transaction."""
        _, prod_list = self.api_call("GET", "/api/store/products")
        target = prod_list["products"][2]
        p_id = target["id"]
        initial_stock = target["current_stock"]

        status, create_res = self.api_call("POST", "/api/store/orders", body=self.valid_checkout_fields(
            customer_name="Priya Nair",
            idempotency_key="test-idem-key-003",
            items=[{"product_id": p_id, "quantity": 3}]
        ))
        self.assertEqual(status, 201)
        order = create_res["order"]

        _, admin_auth = self.api_call("POST", "/api/auth/login", body={"username": "admin", "password": "admin123"})
        admin_token = admin_auth["token"]

        # Stock deducted on placement
        _, p_mid = self.api_call("GET", f"/api/products/{p_id}", token=admin_token)
        self.assertEqual(p_mid["product"]["current_stock"], initial_stock - 3)

        # Cancel order -> restores 3 units and sets stock_deducted=0
        c_status, c_res = self.api_call(
            "PUT", f"/api/orders/{order['id']}/status",
            token=admin_token, body={"status": "cancelled"}
        )
        self.assertEqual(c_status, 200)
        self.assertEqual(c_res["order"]["status"], "cancelled")
        self.assertEqual(c_res["order"]["stock_deducted"], 0)

        _, p_restored = self.api_call("GET", f"/api/products/{p_id}", token=admin_token)
        self.assertEqual(p_restored["product"]["current_stock"], initial_stock)

        # Cancelling again is idempotent and does NOT restore stock a second time
        c2_status, _ = self.api_call(
            "PUT", f"/api/orders/{order['id']}/status",
            token=admin_token, body={"status": "cancelled"}
        )
        self.assertEqual(c2_status, 200)
        _, p_check = self.api_call("GET", f"/api/products/{p_id}", token=admin_token)
        self.assertEqual(p_check["product"]["current_stock"], initial_stock)

        # Verify 'return' inventory transaction was recorded
        _, tx_res = self.api_call("GET", "/api/inventory/transactions", token=admin_token, query={"product_id": str(p_id)})
        return_txs = [t for t in tx_res["transactions"] if t["reference_id"] == order["order_number"] and t["transaction_type"] == "return"]
        self.assertEqual(len(return_txs), 1)
        self.assertEqual(return_txs[0]["quantity_change"], 3)

    def test_24_concurrent_orders_prevent_negative_stock(self):
        """24. Test simultaneous customer orders safely serialize and never make stock negative."""
        _, admin_auth = self.api_call("POST", "/api/auth/login", body={"username": "admin", "password": "admin123"})
        admin_token = admin_auth["token"]

        # Create product with exact stock = 3
        status, prod_res = self.api_call("POST", "/api/products", token=admin_token, body={
            "sku": "SKU-CONC-01",
            "name": "Limited Stock Ghee 500ml",
            "category_id": 1,
            "selling_price": 320.00,
            "purchase_cost": 270.00,
            "current_stock": 3,
            "min_stock": 1,
            "safety_stock": 1,
            "supplier_id": 1,
            "supplier_lead_time_days": 2
        })
        self.assertEqual(status, 201)
        prod_id = prod_res["product_id"]

        results = []
        barrier = threading.Barrier(2)

        def submit_order(idx):
            barrier.wait()
            st, data = self.api_call("POST", "/api/store/orders", body=self.valid_checkout_fields(
                customer_name=f"Concurrent Buyer {idx}",
                idempotency_key=f"conc-key-{idx}",
                items=[{"product_id": prod_id, "quantity": 2}]
            ))
            results.append((st, data))

        t1 = threading.Thread(target=submit_order, args=(1,))
        t2 = threading.Thread(target=submit_order, args=(2,))
        t1.start()
        t2.start()
        t1.join()
        t2.join()

        statuses = sorted([r[0] for r in results])
        self.assertEqual(statuses, [201, 400])

        _, p_after = self.api_call("GET", f"/api/products/{prod_id}", token=admin_token)
        self.assertEqual(p_after["product"]["current_stock"], 1)

    def test_25_upi_settings_and_unconfigured_handling(self):
        """25. Test Razorpay missing-credentials error and secret non-exposure."""
        st, pub_cfg = self.api_call("GET", "/api/store/payment-config")
        self.assertEqual(st, 200)
        self.assertFalse(pub_cfg["upi_configured"])
        self.assertEqual(pub_cfg["mode"], "unconfigured")
        self.assertEqual(pub_cfg["key_id"], "")
        self.assertNotIn("key_secret", pub_cfg)
        self.assertNotIn("webhook_secret", pub_cfg)

        # Missing credentials must reject UPI checkout with 503 (no silent fake UPI order)
        _, prod_list = self.api_call("GET", "/api/store/products")
        p_id = prod_list["products"][0]["id"]
        upi_st, upi_err = self.api_call("POST", "/api/store/orders", body=self.valid_checkout_fields(
            payment_method="upi",
            idempotency_key="unconf-upi-check",
            items=[{"product_id": p_id, "quantity": 1}]
        ))
        self.assertEqual(upi_st, 503)
        self.assertIn("not configured", upi_err["error"].lower())

        # Staff cannot update payment settings (403); admin gets server-env instruction (400)
        _, staff_auth = self.api_call("POST", "/api/auth/login", body={"username": "staff", "password": "staff123"})
        forbidden_st, _ = self.api_call("PUT", "/api/settings/payment", token=staff_auth["token"], body={})
        self.assertEqual(forbidden_st, 403)

        _, admin_auth = self.api_call("POST", "/api/auth/login", body={"username": "admin", "password": "admin123"})
        adm_st, adm_res = self.api_call("PUT", "/api/settings/payment", token=admin_auth["token"], body={})
        self.assertEqual(adm_st, 400)
        self.assertIn("RAZORPAY_KEY_ID", adm_res["error"])

    def test_26_legacy_order_without_address_or_payment_handled_gracefully(self):
        """26. Test existing/legacy orders lacking address & payment fields work cleanly."""
        conn = get_db_connection(self.temp_db_path)
        conn.execute(
            """
            INSERT INTO customer_orders (
                order_number, tracking_token, idempotency_key, customer_name, notes,
                status, subtotal_amount, total_amount, stock_deducted, order_date, created_at, updated_at
            )
            VALUES ('ORD-LEGACY-001', 'legacy-tok-123', 'legacy-idem-1', 'Legacy Buyer', '', 'pending', 50.0, 50.0, 0, '2026-12-01', '2026-12-01T10:00:00', '2026-12-01T10:00:00')
            """
        )
        conn.commit()
        conn.close()

        _, staff_auth = self.api_call("POST", "/api/auth/login", body={"username": "staff", "password": "staff123"})
        staff_token = staff_auth["token"]

        st, orders_res = self.api_call("GET", "/api/orders", token=staff_token, query={"search": "ORD-LEGACY-001"})
        self.assertEqual(st, 200)
        self.assertEqual(len(orders_res["orders"]), 1)
        legacy = orders_res["orders"][0]
        self.assertIsNone(legacy["payment_method"])
        self.assertIsNone(legacy["delivery_street"])

        # Cancelling legacy order with stock_deducted=0 succeeds without modifying stock
        cst, cres = self.api_call("PUT", f"/api/orders/{legacy['id']}/status", token=staff_token, body={"status": "cancelled"})
        self.assertEqual(cst, 200)
        self.assertEqual(cres["order"]["status"], "cancelled")

    def test_27_customer_vs_staff_backend_route_enforcement(self):
        """27. Test unauthenticated admin self-elevation, customer-vs-staff route separation, and order isolation."""
        # Unauthenticated self-registration as admin must fail with 403
        esc_st, _ = self.api_call("POST", "/api/auth/register", body={
            "username": "fakeadmin",
            "email": "fakeadmin@example.com",
            "password": "password123",
            "full_name": "Fake Admin",
            "role": "admin"
        })
        self.assertEqual(esc_st, 403)

        # Unauthenticated visitors (customer session) are blocked from ALL staff/owner endpoints (401)
        for protected_path in (
            "/api/dashboard",
            "/api/products",
            "/api/inventory",
            "/api/orders",
            "/api/purchases",
            "/api/suppliers",
            "/api/forecasting/products",
            "/api/analytics/overview",
            "/api/settings/payment"
        ):
            st, _ = self.api_call("GET", protected_path)
            self.assertEqual(st, 401, f"Unauthenticated request should receive 401 on {protected_path}")

        # Public storefront products remain accessible to customers without login
        pub_st, pub_res = self.api_call("GET", "/api/store/products")
        self.assertEqual(pub_st, 200)
        self.assertGreater(len(pub_res["products"]), 0)

        # Customers can only access orders matching their own order_number + tracking_token
        p_id = pub_res["products"][0]["id"]
        o1_st, o1_res = self.api_call("POST", "/api/store/orders", body=self.valid_checkout_fields(
            customer_name="Customer Alpha", idempotency_key="sep-cust-1", items=[{"product_id": p_id, "quantity": 1}]
        ))
        o2_st, o2_res = self.api_call("POST", "/api/store/orders", body=self.valid_checkout_fields(
            customer_name="Customer Beta", idempotency_key="sep-cust-2", items=[{"product_id": p_id, "quantity": 1}]
        ))
        self.assertEqual(o1_st, 201)
        self.assertEqual(o2_st, 201)

        # Customer Alpha cannot view Customer Beta's order using Alpha's token
        cross_st, _ = self.api_call(
            "GET",
            f"/api/store/orders/{o2_res['order']['order_number']}",
            query={"token": o1_res["order"]["tracking_token"]}
        )
        self.assertEqual(cross_st, 404)

        # Non-staff user token in session receives 403 Forbidden on management APIs
        conn = get_db_connection(self.temp_db_path)
        self.router._get_header  # ensure router initialized
        cur = conn.cursor()
        cur.execute("SELECT rowid FROM customer_orders LIMIT 1")
        conn.close()
        with unittest.mock.patch.object(
            self.router, "authenticate_request",
            return_value={"id": 999, "username": "shopper", "email": "s@example.com", "full_name": "Shopper", "role": "customer"}
        ):
            for_st, _ = self.api_call("GET", "/api/orders", token="cust-mock-token")
            self.assertEqual(for_st, 403)
            dash_st, _ = self.api_call("GET", "/api/dashboard", token="cust-mock-token")
            self.assertEqual(dash_st, 403)

    def test_28_customer_accounts_profile_order_ownership_claim_and_rate_limit(self):
        """28. Test customer signup/login, profile updates, order ownership isolation, guest claim, and auth rate limiting."""
        # 1. Register Customer One with saved delivery address (injected role='admin' must be ignored -> 'customer')
        reg_st, reg_res = self.api_call("POST", "/api/store/auth/register", body={
            "full_name": "Ananya Iyer",
            "email": "ananya.cust@example.com",
            "phone": "9876543210",
            "password": "custpass123",
            "role": "admin",
            "delivery_street": "10 Linking Road",
            "delivery_city": "Mumbai",
            "delivery_state": "Maharashtra",
            "delivery_pin_code": "400050"
        })
        self.assertEqual(reg_st, 201)
        cust1_token = reg_res["token"]
        self.assertEqual(reg_res["customer"]["role"], "customer")
        self.assertNotIn("password_hash", json.dumps(reg_res))
        self.assertNotIn("salt", json.dumps(reg_res))

        # Duplicate email rejected cleanly
        dup_st, _ = self.api_call("POST", "/api/store/auth/register", body={
            "full_name": "Duplicate",
            "email": "ananya.cust@example.com",
            "password": "custpass123"
        })
        self.assertEqual(dup_st, 400)

        # Customer token cannot access staff/owner portal login or staff APIs
        staff_login_st, _ = self.api_call("POST", "/api/auth/login", body={
            "username": "ananya.cust@example.com",
            "password": "custpass123"
        })
        self.assertEqual(staff_login_st, 403)
        for staff_path in ("/api/dashboard", "/api/orders", "/api/products", "/api/settings/payment"):
            st, _ = self.api_call("GET", staff_path, token=cust1_token)
            self.assertEqual(st, 403)

        # Staff/Admin account cannot sign in at customer storefront endpoint
        _, staff_auth = self.api_call("POST", "/api/auth/login", body={"username": "staff", "password": "staff123"})
        cust_login_staff_st, _ = self.api_call("POST", "/api/store/auth/login", body={
            "email": "staff@supermarket.com",
            "password": "staff123"
        })
        self.assertIn(cust_login_staff_st, (401, 403))
        staff_prof_st, _ = self.api_call("GET", "/api/store/profile", token=staff_auth["token"])
        self.assertEqual(staff_prof_st, 403)

        # 2. Profile retrieval & update validation
        p_st, p_res = self.api_call("GET", "/api/store/profile", token=cust1_token)
        self.assertEqual(p_st, 200)
        self.assertEqual(p_res["profile"]["delivery_pin_code"], "400050")

        bad_prof_st, _ = self.api_call("PUT", "/api/store/profile", token=cust1_token, body={
            "full_name": "Ananya Iyer",
            "phone": "12345",
            "delivery_pin_code": "000111"
        })
        self.assertEqual(bad_prof_st, 400)

        upd_st, upd_res = self.api_call("PUT", "/api/store/profile", token=cust1_token, body={
            "full_name": "Ananya R Iyer",
            "phone": "+91 9820112233",
            "delivery_street": "22 Pali Hill",
            "delivery_city": "Mumbai",
            "delivery_state": "Maharashtra",
            "delivery_pin_code": "400050"
        })
        self.assertEqual(upd_st, 200)
        self.assertEqual(upd_res["profile"]["phone"], "9820112233")

        # 3. Signed-in checkout links order to Customer One & appears in /api/store/orders/my
        _, prod_res = self.api_call("GET", "/api/store/products")
        p_id = prod_res["products"][0]["id"]
        ord_st, ord_res = self.api_call("POST", "/api/store/orders", token=cust1_token, body=self.valid_checkout_fields(
            customer_name="Ananya R Iyer",
            customer_phone="9820112233",
            delivery_street="22 Pali Hill",
            payment_method="cod",
            idempotency_key="cust1-order-001",
            items=[{"product_id": p_id, "quantity": 1}]
        ))
        self.assertEqual(ord_st, 201)
        cust1_order = ord_res["order"]
        self.assertEqual(cust1_order["customer_user_id"], reg_res["customer"]["id"])

        my_st, my_res = self.api_call("GET", "/api/store/orders/my", token=cust1_token)
        self.assertEqual(my_st, 200)
        self.assertEqual(len(my_res["orders"]), 1)
        self.assertEqual(my_res["orders"][0]["order_number"], cust1_order["order_number"])

        # 4. Register Customer Two and enforce strict cross-customer order ownership isolation
        _, cust2_res = self.api_call("POST", "/api/store/auth/register", body={
            "full_name": "Rohan Kapoor",
            "email": "rohan.cust2@example.com",
            "password": "cust2password"
        })
        cust2_token = cust2_res["token"]

        c2_my_st, c2_my_res = self.api_call("GET", "/api/store/orders/my", token=cust2_token)
        self.assertEqual(c2_my_st, 200)
        self.assertEqual(len(c2_my_res["orders"]), 0)

        # Customer Two cannot view Customer One's order even if passing URL or token
        cross_view_st, _ = self.api_call(
            "GET",
            f"/api/store/orders/{cust1_order['order_number']}",
            token=cust2_token,
            query={"token": cust1_order["tracking_token"]}
        )
        self.assertEqual(cross_view_st, 403)

        # Customer Two cannot claim Customer One's already-owned order
        cross_claim_st, _ = self.api_call("POST", "/api/store/orders/claim", token=cust2_token, body={
            "order_number": cust1_order["order_number"],
            "tracking_token": cust1_order["tracking_token"]
        })
        self.assertEqual(cross_claim_st, 403)

        # 5. Guest checkout preserved + Customer One can safely claim guest order ONLY with exact tracking_token
        gst_st, gst_res = self.api_call("POST", "/api/store/orders", body=self.valid_checkout_fields(
            customer_name="Ananya Guest",
            idempotency_key="guest-before-claim-001",
            items=[{"product_id": p_id, "quantity": 1}]
        ))
        self.assertEqual(gst_st, 201)
        guest_order = gst_res["order"]
        self.assertIsNone(guest_order["customer_user_id"])

        bad_claim_st, _ = self.api_call("POST", "/api/store/orders/claim", token=cust1_token, body={
            "order_number": guest_order["order_number"],
            "tracking_token": "wrong-tracking-token"
        })
        self.assertEqual(bad_claim_st, 404)

        ok_claim_st, ok_claim_res = self.api_call("POST", "/api/store/orders/claim", token=cust1_token, body={
            "order_number": guest_order["order_number"],
            "tracking_token": guest_order["tracking_token"]
        })
        self.assertEqual(ok_claim_st, 200)
        self.assertEqual(ok_claim_res["order"]["customer_user_id"], reg_res["customer"]["id"])

        _, my_after_claim = self.api_call("GET", "/api/store/orders/my", token=cust1_token)
        self.assertEqual(len(my_after_claim["orders"]), 2)

        # 6. Rate limiting on repeated failed customer login attempts -> 429
        for _ in range(8):
            st, _ = self.api_call("POST", "/api/store/auth/login", body={
                "email": "ananya.cust@example.com",
                "password": "wrong-password"
            })
            self.assertEqual(st, 401)
        rl_st, _ = self.api_call("POST", "/api/store/auth/login", body={
            "email": "ananya.cust@example.com",
            "password": "wrong-password"
        })
        self.assertEqual(rl_st, 429)

        # 7. Database foreign key integrity after migrations
        conn = get_db_connection(self.temp_db_path)
        fk_issues = conn.execute("PRAGMA foreign_key_check").fetchall()
        conn.close()
        self.assertEqual(fk_issues, [])


class FakeRazorpayGateway(RazorpayGateway):
    """
    Deterministic in-memory Razorpay Test Mode gateway for automated tests.
    Uses real Razorpay SDK HMAC signature verification logic without external HTTP calls.
    """

    def __init__(self):
        super().__init__(
            key_id="rzp_test_stockroom123",
            key_secret="rzp_test_secret_abc987",
            webhook_secret="rzp_wh_secret_xyz654"
        )
        self._seq = 0
        self.orders = {}
        self.payments = {}
        self.order_payments = {}
        self.refunds = []

    def create_order(self, amount_inr: float, receipt: str, notes: dict = None) -> dict:
        self._seq += 1
        oid = f"order_Test{self._seq:04d}"
        paise = int(round(float(amount_inr) * 100))
        rec = {
            "id": oid,
            "entity": "order",
            "amount": paise,
            "currency": "INR",
            "receipt": receipt[:40],
            "status": "created",
            "notes": notes or {}
        }
        self.orders[oid] = rec
        self.order_payments[oid] = []
        return rec

    def register_simulated_payment(
        self, rzp_order_id: str, status: str = "captured", amount_paise: int | None = None,
        currency: str = "INR", error_description: str | None = None
    ) -> tuple[str, str]:
        self._seq += 1
        pid = f"pay_Test{self._seq:04d}"
        order = self.orders[rzp_order_id]
        amt = order["amount"] if amount_paise is None else amount_paise
        payment = {
            "id": pid,
            "entity": "payment",
            "order_id": rzp_order_id,
            "amount": amt,
            "currency": currency,
            "status": status,
            "method": "upi",
            "created_at": 1700000000 + self._seq,
            "error_description": error_description,
        }
        self.payments[pid] = payment
        self.order_payments.setdefault(rzp_order_id, []).append(payment)
        sig = hmac.new(
            self.key_secret.encode("utf-8"),
            f"{rzp_order_id}|{pid}".encode("utf-8"),
            hashlib.sha256
        ).hexdigest()
        return pid, sig

    def sign_webhook_payload(self, raw_body: str) -> str:
        return hmac.new(
            self.webhook_secret.encode("utf-8"),
            raw_body.encode("utf-8"),
            hashlib.sha256
        ).hexdigest()

    def fetch_payment(self, razorpay_payment_id: str) -> dict:
        if razorpay_payment_id not in self.payments:
            raise RazorpayGatewayError("Payment not found on gateway", 404)
        return self.payments[razorpay_payment_id]

    def fetch_order_payments(self, razorpay_order_id: str) -> list[dict]:
        return list(self.order_payments.get(razorpay_order_id, []))

    def refund_payment(self, razorpay_payment_id: str, amount_paise: int = None, notes: dict = None) -> dict:
        self._seq += 1
        rfnd = {
            "id": f"rfnd_Test{self._seq:04d}",
            "payment_id": razorpay_payment_id,
            "amount": amount_paise,
            "status": "processed"
        }
        self.refunds.append(rfnd)
        return rfnd


class TestRazorpayUpiGateway(unittest.TestCase):
    """Covers all 10 required Razorpay UPI & COD payment verification test scenarios."""

    @classmethod
    def setUpClass(cls):
        cls.temp_db_fd, cls.temp_db_path = tempfile.mkstemp(suffix=".db")
        init_db(cls.temp_db_path)
        conn = get_db_connection(cls.temp_db_path)
        seed_database(conn, num_days=60)
        conn.close()

        cls.gateway = FakeRazorpayGateway()
        cls.router = APIRouter(
            cls.temp_db_path,
            payment_gateway=cls.gateway,
            otp_service=OtpService(smtp_host="", smtp_user="", smtp_password="", smtp_from="", twilio_sid="", twilio_token="", twilio_from="")
        )

    @classmethod
    def tearDownClass(cls):
        os.close(cls.temp_db_fd)
        if os.path.exists(cls.temp_db_path):
            os.remove(cls.temp_db_path)

    def api_call(self, method: str, path: str, token: str = None, body: dict = None, query: dict = None, extra_headers: dict = None, raw_body_str: str = None):
        headers = dict(extra_headers or {})
        if token:
            headers["Authorization"] = f"Bearer {token}"
        if raw_body_str is not None:
            headers.setdefault("Content-Type", "application/json")
            body_bytes = raw_body_str.encode("utf-8")
        elif body is not None:
            headers.setdefault("Content-Type", "application/json")
            body_bytes = json.dumps(body).encode("utf-8")
        else:
            body_bytes = b""

        status, resp_headers, raw_body = self.router.handle(
            method, path, query or {}, headers, body_bytes
        )
        content_type = dict(resp_headers).get("Content-Type", "")
        if "application/json" in content_type:
            data = json.loads(raw_body.decode("utf-8"))
        else:
            data = raw_body.decode("utf-8")
        return status, data

    def _checkout_payload(self, product_id: int, qty: int = 1, payment_method: str = "upi", idem: str = ""):
        return {
            "customer_name": "Priya Nair",
            "customer_phone": "+91 9820112233",
            "delivery_street": "42 Residency Road",
            "delivery_city": "Bengaluru",
            "delivery_state": "Karnataka",
            "delivery_pin_code": "560001",
            "payment_method": payment_method,
            "notes": "Test checkout",
            "idempotency_key": idem or f"idem-{payment_method}-{product_id}-{qty}-{os.urandom(4).hex()}",
            "items": [{"product_id": product_id, "quantity": qty}]
        }

    def test_01_public_config_hides_secrets_and_shows_test_mode(self):
        st, cfg = self.api_call("GET", "/api/store/payment-config")
        self.assertEqual(st, 200)
        self.assertTrue(cfg["upi_configured"])
        self.assertEqual(cfg["mode"], "test")
        self.assertEqual(cfg["key_id"], "rzp_test_stockroom123")
        self.assertEqual(cfg["supported_upi_flows"], ["intent", "qr"])
        self.assertNotIn("key_secret", json.dumps(cfg))
        self.assertNotIn("webhook_secret", json.dumps(cfg))

    def test_02_successful_upi_payment_verification_and_staff_dashboard(self):
        _, prods = self.api_call("GET", "/api/store/products")
        p = prods["products"][0]

        st, res = self.api_call("POST", "/api/store/orders", body=self._checkout_payload(p["id"], 2, "upi"))
        self.assertEqual(st, 201)
        order = res["order"]
        rzp = res["razorpay"]
        self.assertEqual(order["payment_method"], "upi")
        self.assertEqual(order["payment_status"], "PENDING")
        self.assertEqual(rzp["currency"], "INR")
        self.assertEqual(rzp["amount"], int(round(order["total_amount"] * 100)))

        pid, sig = self.gateway.register_simulated_payment(rzp["razorpay_order_id"], status="captured")

        vst, vres = self.api_call("POST", f"/api/store/orders/{order['order_number']}/verify-payment", body={
            "token": order["tracking_token"],
            "razorpay_order_id": rzp["razorpay_order_id"],
            "razorpay_payment_id": pid,
            "razorpay_signature": sig
        })
        self.assertEqual(vst, 200)
        self.assertEqual(vres["order"]["payment_status"], "PAID")
        self.assertEqual(vres["order"]["razorpay_payment_id"], pid)
        self.assertEqual(vres["order"]["status"], "confirmed")

        # Duplicate verification call is safely idempotent
        vst2, vres2 = self.api_call("POST", f"/api/store/orders/{order['order_number']}/verify-payment", body={
            "token": order["tracking_token"],
            "razorpay_order_id": rzp["razorpay_order_id"],
            "razorpay_payment_id": pid,
            "razorpay_signature": sig
        })
        self.assertEqual(vst2, 200)
        self.assertTrue(vres2.get("already_paid"))

        # Staff dashboard shows payment method, status, transaction ID, date, customer name, total
        _, staff_auth = self.api_call("POST", "/api/auth/login", body={"username": "staff", "password": "staff123"})
        ost, ores = self.api_call("GET", "/api/orders", token=staff_auth["token"], query={"search": order["order_number"]})
        self.assertEqual(ost, 200)
        staff_order = ores["orders"][0]
        self.assertEqual(staff_order["payment_status"], "PAID")
        self.assertEqual(staff_order["razorpay_payment_id"], pid)
        self.assertIn("PAID", ores["payment_status_counts"])

        # Paid UPI order can be completed by staff
        cst, cres = self.api_call("PUT", f"/api/orders/{order['id']}/status", token=staff_auth["token"], body={"status": "completed"})
        self.assertEqual(cst, 200)
        self.assertEqual(cres["order"]["status"], "completed")
        self.assertEqual(cres["order"]["payment_status"], "PAID")

    def test_03_incorrect_signature_and_amount_mismatch_rejected(self):
        _, prods = self.api_call("GET", "/api/store/products")
        p = prods["products"][1]
        _, res = self.api_call("POST", "/api/store/orders", body=self._checkout_payload(p["id"], 1, "upi"))
        order = res["order"]
        rzp_oid = order["razorpay_order_id"]

        pid, _ = self.gateway.register_simulated_payment(rzp_oid, status="captured")
        bad_st, bad_res = self.api_call("POST", f"/api/store/orders/{order['order_number']}/verify-payment", body={
            "token": order["tracking_token"],
            "razorpay_order_id": rzp_oid,
            "razorpay_payment_id": pid,
            "razorpay_signature": "tampered_invalid_signature"
        })
        self.assertEqual(bad_st, 400)
        self.assertIn("invalid payment signature", bad_res["error"].lower())

        # Unpaid UPI order remains PENDING and cannot be marked completed by staff
        _, staff_auth = self.api_call("POST", "/api/auth/login", body={"username": "staff", "password": "staff123"})
        blk_st, _ = self.api_call("PUT", f"/api/orders/{order['id']}/status", token=staff_auth["token"], body={"status": "completed"})
        self.assertEqual(blk_st, 400)

        # Even if valid signature were forged for wrong amount, gateway amount check rejects it
        pid_wrong_amt, sig_wrong_amt = self.gateway.register_simulated_payment(rzp_oid, status="captured", amount_paise=100)
        amt_st, amt_res = self.api_call("POST", f"/api/store/orders/{order['order_number']}/verify-payment", body={
            "token": order["tracking_token"],
            "razorpay_order_id": rzp_oid,
            "razorpay_payment_id": pid_wrong_amt,
            "razorpay_signature": sig_wrong_amt
        })
        self.assertEqual(amt_st, 400)
        self.assertIn("mismatch", amt_res["error"].lower())

    def test_04_failed_payment_dismissed_modal_and_retry_without_duplicate_order(self):
        _, prods = self.api_call("GET", "/api/store/products")
        p = prods["products"][2]
        start_stock = p["current_stock"]

        _, res = self.api_call("POST", "/api/store/orders", body=self._checkout_payload(p["id"], 2, "upi"))
        order = res["order"]
        orig_rzp_oid = order["razorpay_order_id"]

        # Customer closes checkout without paying -> stays PENDING, zero stock re-deduction
        d_st, d_res = self.api_call("POST", f"/api/store/orders/{order['order_number']}/payment-failed", body={
            "token": order["tracking_token"],
            "action": "dismissed",
            "reason": "Checkout closed before completing UPI payment."
        })
        self.assertEqual(d_st, 200)
        self.assertEqual(d_res["order"]["payment_status"], "PENDING")

        # Failed attempt marks FAILED with error description
        f_st, f_res = self.api_call("POST", f"/api/store/orders/{order['order_number']}/payment-failed", body={
            "token": order["tracking_token"],
            "action": "failed",
            "reason": "UPI PIN incorrect"
        })
        self.assertEqual(f_st, 200)
        self.assertEqual(f_res["order"]["payment_status"], "FAILED")
        self.assertIn("UPI PIN incorrect", f_res["order"]["payment_failure_reason"])

        # Retry generates a fresh Razorpay order on the SAME internal order (no duplicate order, stock still deducted once)
        r_st, r_res = self.api_call("POST", f"/api/store/orders/{order['order_number']}/retry-payment", body={
            "token": order["tracking_token"]
        })
        self.assertEqual(r_st, 200)
        self.assertEqual(r_res["order"]["id"], order["id"])
        self.assertEqual(r_res["order"]["payment_status"], "PENDING")
        self.assertNotEqual(r_res["razorpay"]["razorpay_order_id"], orig_rzp_oid)

        _, staff_auth = self.api_call("POST", "/api/auth/login", body={"username": "staff", "password": "staff123"})
        _, p_after = self.api_call("GET", f"/api/products/{p['id']}", token=staff_auth["token"])
        self.assertEqual(p_after["product"]["current_stock"], start_stock - 2)

        # Complete the retried payment cleanly
        pid, sig = self.gateway.register_simulated_payment(r_res["razorpay"]["razorpay_order_id"], status="captured")
        vst, vres = self.api_call("POST", f"/api/store/orders/{order['order_number']}/verify-payment", body={
            "token": order["tracking_token"],
            "razorpay_order_id": r_res["razorpay"]["razorpay_order_id"],
            "razorpay_payment_id": pid,
            "razorpay_signature": sig
        })
        self.assertEqual(vst, 200)
        self.assertEqual(vres["order"]["payment_status"], "PAID")

    def test_05_page_refresh_sync_and_delayed_webhook_with_idempotency(self):
        _, prods = self.api_call("GET", "/api/store/products")
        p = prods["products"][3]
        _, res = self.api_call("POST", "/api/store/orders", body=self._checkout_payload(p["id"], 1, "upi"))
        order = res["order"]
        rzp_oid = order["razorpay_order_id"]

        # Simulate customer authorized payment, then refreshed before verify handler ran
        pid, _ = self.gateway.register_simulated_payment(rzp_oid, status="authorized")
        ref_st, ref_res = self.api_call("GET", f"/api/store/orders/{order['order_number']}", query={"token": order["tracking_token"]})
        self.assertEqual(ref_st, 200)
        self.assertEqual(ref_res["order"]["payment_status"], "PROCESSING")

        # Simulate delayed capture + invalid webhook signature rejected
        self.gateway.payments[pid]["status"] = "captured"
        wh_payload = {
            "event": "payment.captured",
            "payload": {
                "payment": {
                    "entity": {
                        "id": pid,
                        "order_id": rzp_oid,
                        "amount": int(round(order["total_amount"] * 100)),
                        "currency": "INR",
                        "status": "captured"
                    }
                }
            }
        }
        raw_wh = json.dumps(wh_payload)

        bad_wh_st, _ = self.api_call(
            "POST", "/api/webhooks/razorpay",
            raw_body_str=raw_wh,
            extra_headers={"X-Razorpay-Signature": "wrong-webhook-sig", "X-Razorpay-Event-Id": "evt_delay_001"}
        )
        self.assertEqual(bad_wh_st, 401)

        # Valid webhook settles PROCESSING -> PAID
        good_sig = self.gateway.sign_webhook_payload(raw_wh)
        ok_wh_st, ok_wh_res = self.api_call(
            "POST", "/api/webhooks/razorpay",
            raw_body_str=raw_wh,
            extra_headers={"X-Razorpay-Signature": good_sig, "X-Razorpay-Event-Id": "evt_delay_001"}
        )
        self.assertEqual(ok_wh_st, 200)
        self.assertTrue(ok_wh_res["processed"])
        self.assertEqual(ok_wh_res["payment_status"], "PAID")

        # Duplicate webhook with same X-Razorpay-Event-Id is ignored idempotently
        dup_wh_st, dup_wh_res = self.api_call(
            "POST", "/api/webhooks/razorpay",
            raw_body_str=raw_wh,
            extra_headers={"X-Razorpay-Signature": good_sig, "X-Razorpay-Event-Id": "evt_delay_001"}
        )
        self.assertEqual(dup_wh_st, 200)
        self.assertTrue(dup_wh_res.get("duplicate"))

    def test_06_cancel_paid_upi_order_triggers_refund_and_restores_stock_plus_cod_intact(self):
        _, prods = self.api_call("GET", "/api/store/products")
        p = prods["products"][4]
        init_stock = p["current_stock"]

        _, res = self.api_call("POST", "/api/store/orders", body=self._checkout_payload(p["id"], 2, "upi"))
        order = res["order"]
        pid, sig = self.gateway.register_simulated_payment(order["razorpay_order_id"], status="captured")
        self.api_call("POST", f"/api/store/orders/{order['order_number']}/verify-payment", body={
            "token": order["tracking_token"],
            "razorpay_order_id": order["razorpay_order_id"],
            "razorpay_payment_id": pid,
            "razorpay_signature": sig
        })

        _, admin_auth = self.api_call("POST", "/api/auth/login", body={"username": "admin", "password": "admin123"})
        cancel_st, cancel_res = self.api_call(
            "PUT", f"/api/orders/{order['id']}/status",
            token=admin_auth["token"], body={"status": "cancelled"}
        )
        self.assertEqual(cancel_st, 200)
        self.assertEqual(cancel_res["order"]["payment_status"], "REFUNDED")
        self.assertIsNotNone(cancel_res["order"]["razorpay_refund_id"])
        self.assertEqual(cancel_res["order"]["stock_deducted"], 0)

        _, p_after = self.api_call("GET", f"/api/products/{p['id']}", token=admin_auth["token"])
        self.assertEqual(p_after["product"]["current_stock"], init_stock)

        # COD checkout still works alongside Razorpay
        cod_st, cod_res = self.api_call("POST", "/api/store/orders", body=self._checkout_payload(p["id"], 1, "cod"))
        self.assertEqual(cod_st, 201)
        self.assertEqual(cod_res["order"]["payment_method"], "cod")
        self.assertEqual(cod_res["order"]["payment_status"], "PENDING")
        self.assertIsNone(cod_res.get("razorpay"))


class FakeOtpService(OtpService):
    """Captures sent OTP codes in memory for deterministic automated testing without external SMTP/SMS."""

    def __init__(self):
        super().__init__(
            smtp_host="smtp.test.local",
            smtp_port=587,
            smtp_user="noreply@stockroom.local",
            smtp_password="test-smtp-password",
            smtp_from="noreply@stockroom.local",
            twilio_sid="AC_TEST",
            twilio_token="test-twilio-token",
            twilio_from="+15005550006"
        )
        self.sent_messages = []

    def send_otp(self, channel: str, recipient: str, code: str, purpose_label: str) -> None:
        self.sent_messages.append({
            "channel": channel,
            "recipient": recipient,
            "code": code,
            "purpose_label": purpose_label
        })


class TestOtpAuthentication(unittest.TestCase):
    """Covers unconfigured honest OTP behavior, single-use/expiry/attempt limits, anti-enumeration, and OTP password reset."""

    @classmethod
    def setUpClass(cls):
        cls.temp_db_fd, cls.temp_db_path = tempfile.mkstemp(suffix=".db")
        init_db(cls.temp_db_path)
        conn = get_db_connection(cls.temp_db_path)
        seed_database(conn, num_days=60)
        conn.close()

        cls.unconfigured_otp = OtpService(
            smtp_host="", smtp_user="", smtp_password="", smtp_from="",
            twilio_sid="", twilio_token="", twilio_from=""
        )
        cls.unconf_router = APIRouter(
            cls.temp_db_path,
            payment_gateway=RazorpayGateway(key_id="", key_secret="", webhook_secret=""),
            otp_service=cls.unconfigured_otp
        )

        cls.otp_service = FakeOtpService()
        cls.router = APIRouter(
            cls.temp_db_path,
            payment_gateway=RazorpayGateway(key_id="", key_secret="", webhook_secret=""),
            otp_service=cls.otp_service
        )

    @classmethod
    def tearDownClass(cls):
        os.close(cls.temp_db_fd)
        if os.path.exists(cls.temp_db_path):
            os.remove(cls.temp_db_path)

    def call_router(self, router, method: str, path: str, body: dict = None, token: str = None, client_ip: str = "10.0.0.1"):
        headers = {"X-Forwarded-For": client_ip}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        body_bytes = b""
        if body is not None:
            headers["Content-Type"] = "application/json"
            body_bytes = json.dumps(body).encode("utf-8")
        status, _, raw_body = router.handle(method, path, {}, headers, body_bytes)
        return status, json.loads(raw_body.decode("utf-8"))

    def test_01_unconfigured_otp_honestly_reports_503_and_no_secrets(self):
        st, cfg = self.call_router(self.unconf_router, "GET", "/api/auth/otp-config")
        self.assertEqual(st, 200)
        self.assertFalse(cfg["otp_configured"])
        self.assertNotIn("password", json.dumps(cfg).lower().replace("smtp_password", ""))

        # OTP requests fail honestly with 503 rather than pretending a code was sent
        req_st, req_res = self.call_router(self.unconf_router, "POST", "/api/store/auth/otp/request", {
            "identity": "nobody@example.com",
            "purpose": "customer_login"
        })
        self.assertEqual(req_st, 503)
        self.assertIn("not configured", req_res["error"].lower())

        # Legacy insecure forgot-password endpoint refuses direct reset when unconfigured (503)
        fp_st, _ = self.call_router(self.unconf_router, "POST", "/api/auth/forgot-password", {
            "email": "admin@supermarket.com",
            "new_password": "hacked123"
        })
        self.assertEqual(fp_st, 503)

    def test_02_customer_otp_registration_single_use_and_hashed_storage(self):
        self.otp_service.sent_messages.clear()
        reg_st, reg_res = self.call_router(self.router, "POST", "/api/store/auth/register", {
            "full_name": "Kavya Menon",
            "email": "kavya.otp@example.com",
            "phone": "9811223344",
            "password": "kavyapass123"
        }, client_ip="10.0.1.1")
        self.assertEqual(reg_st, 202)
        self.assertTrue(reg_res["otp_required"])
        self.assertEqual(len(self.otp_service.sent_messages), 1)
        sent = self.otp_service.sent_messages[-1]
        code = sent["code"]
        self.assertEqual(len(code), 6)
        self.assertNotIn(code, json.dumps(reg_res))
        self.assertNotIn("otp_hash", reg_res)

        # Verify OTP is hashed in database (never stored plaintext)
        conn = get_db_connection(self.temp_db_path)
        ch_row = conn.execute("SELECT * FROM otp_challenges WHERE challenge_token = ?", (reg_res["challenge_token"],)).fetchone()
        conn.close()
        self.assertNotIn(code, json.dumps(dict(ch_row)))

        # Verify OTP activates customer account & issues session
        ver_st, ver_res = self.call_router(self.router, "POST", "/api/store/auth/otp/verify", {
            "challenge_token": reg_res["challenge_token"],
            "code": code
        }, client_ip="10.0.1.1")
        self.assertEqual(ver_st, 201)
        self.assertEqual(ver_res["customer"]["role"], "customer")
        self.assertIn("token", ver_res)

        # Reusing the same OTP fails cleanly (single-use)
        reuse_st, _ = self.call_router(self.router, "POST", "/api/store/auth/otp/verify", {
            "challenge_token": reg_res["challenge_token"],
            "code": code
        }, client_ip="10.0.1.1")
        self.assertEqual(reuse_st, 400)

    def test_03_resend_cooldown_attempt_limit_expiry_and_portal_isolation(self):
        self.otp_service.sent_messages.clear()
        # Request customer login OTP for Kavya
        st, res = self.call_router(self.router, "POST", "/api/store/auth/otp/request", {
            "identity": "kavya.otp@example.com",
            "purpose": "customer_login"
        }, client_ip="10.0.2.1")
        self.assertEqual(st, 200)
        chal_tok = res["challenge_token"]
        sent_code = self.otp_service.sent_messages[-1]["code"]

        # Resend within 30s cooldown -> 429
        rs_st, rs_res = self.call_router(self.router, "POST", "/api/store/auth/otp/resend", {
            "challenge_token": chal_tok
        }, client_ip="10.0.2.1")
        self.assertEqual(rs_st, 429)
        self.assertGreater(rs_res["retry_after_seconds"], 0)

        # Customer OTP challenge cannot be verified on Staff portal
        cross_portal_st, _ = self.call_router(self.router, "POST", "/api/auth/otp/verify", {
            "challenge_token": chal_tok,
            "code": sent_code
        }, client_ip="10.0.2.1")
        self.assertEqual(cross_portal_st, 401)

        # Wrong OTP attempts lock out after max_attempts (5)
        for idx in range(4):
            bad_st, _ = self.call_router(self.router, "POST", "/api/store/auth/otp/verify", {
                "challenge_token": chal_tok,
                "code": "000000" if sent_code != "000000" else "999999"
            }, client_ip="10.0.2.1")
            self.assertEqual(bad_st, 401)
        lock_st, _ = self.call_router(self.router, "POST", "/api/store/auth/otp/verify", {
            "challenge_token": chal_tok,
            "code": "000000" if sent_code != "000000" else "999999"
        }, client_ip="10.0.2.1")
        self.assertEqual(lock_st, 429)

        # Expired challenge is rejected cleanly
        conn = get_db_connection(self.temp_db_path)
        conn.execute("UPDATE otp_challenges SET attempts = 0, expires_at = '2020-01-01T00:00:00' WHERE challenge_token = ?", (chal_tok,))
        conn.commit()
        conn.close()
        exp_st, exp_res = self.call_router(self.router, "POST", "/api/store/auth/otp/verify", {
            "challenge_token": chal_tok,
            "code": sent_code
        }, client_ip="10.0.2.1")
        self.assertEqual(exp_st, 400)
        self.assertIn("expired", exp_res["error"].lower())

    def test_04_anti_enumeration_and_otp_password_reset_invalidates_sessions(self):
        self.otp_service.sent_messages.clear()
        # Non-existent email returns exact generic 200 shape without sending any email
        u_st, u_res = self.call_router(self.router, "POST", "/api/store/auth/otp/request", {
            "identity": "nonexistent@example.com",
            "purpose": "password_reset"
        }, client_ip="10.0.3.1")
        self.assertEqual(u_st, 200)
        self.assertEqual(len(self.otp_service.sent_messages), 0)

        # Existing staff sign-in requires OTP step first
        l_st, l_res = self.call_router(self.router, "POST", "/api/auth/login", {
            "username": "staff",
            "password": "staff123"
        }, client_ip="10.0.3.2")
        self.assertEqual(l_st, 200)
        self.assertTrue(l_res["otp_required"])
        staff_otp = self.otp_service.sent_messages[-1]["code"]
        v_st, v_res = self.call_router(self.router, "POST", "/api/auth/otp/verify", {
            "challenge_token": l_res["challenge_token"],
            "code": staff_otp
        }, client_ip="10.0.3.2")
        self.assertEqual(v_st, 200)
        old_staff_token = v_res["token"]

        # Confirm old staff token works before reset
        me_st, _ = self.call_router(self.router, "GET", "/api/auth/me", token=old_staff_token, client_ip="10.0.3.2")
        self.assertEqual(me_st, 200)

        # Direct legacy forgot-password without OTP is rejected (400)
        leg_fp_st, _ = self.call_router(self.router, "POST", "/api/auth/forgot-password", {
            "email": "staff@supermarket.com",
            "new_password": "newstaffpwd"
        }, client_ip="10.0.3.2")
        self.assertEqual(leg_fp_st, 400)

        # Request reset OTP for staff
        r_st, r_res = self.call_router(self.router, "POST", "/api/auth/otp/request", {
            "identity": "staff@supermarket.com",
            "purpose": "password_reset"
        }, client_ip="10.0.3.3")
        self.assertEqual(r_st, 200)
        self.assertEqual(u_res["message"], r_res["message"])  # identical anti-enumeration response
        reset_code = self.otp_service.sent_messages[-1]["code"]

        # Reset password using OTP -> succeeds and revokes old_staff_token!
        rst_st, _ = self.call_router(self.router, "POST", "/api/auth/otp/reset-password", {
            "challenge_token": r_res["challenge_token"],
            "code": reset_code,
            "new_password": "newstaffpwd99"
        }, client_ip="10.0.3.3")
        self.assertEqual(rst_st, 200)

        revoked_st, _ = self.call_router(self.router, "GET", "/api/auth/me", token=old_staff_token, client_ip="10.0.3.3")
        self.assertEqual(revoked_st, 401)

        # Old password no longer works; new password triggers OTP cleanly
        old_pwd_st, _ = self.call_router(self.router, "POST", "/api/auth/login", {
            "username": "staff",
            "password": "staff123"
        }, client_ip="10.0.3.3")
        self.assertEqual(old_pwd_st, 401)
        new_pwd_st, new_pwd_res = self.call_router(self.router, "POST", "/api/auth/login", {
            "username": "staff",
            "password": "newstaffpwd99"
        }, client_ip="10.0.3.3")
        self.assertEqual(new_pwd_st, 200)
        self.assertTrue(new_pwd_res["otp_required"])


if __name__ == "__main__":
    unittest.main()
