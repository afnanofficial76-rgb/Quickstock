"""
Core API Router and Request Handler for AI-Based Inventory Management System.
Implements complete REST API for:
Auth, Products, Inventory, Sales, Purchases, Suppliers, Machine Learning Forecasting,
Purchase Recommendations, Alerts, Analytics, and CSV Import/Export.
"""

import json
import sqlite3
import csv
import hashlib
import io
import re
import secrets
import threading
import time
import urllib.parse
from datetime import datetime, timedelta
from http import HTTPStatus

from .database import get_db_connection
from .auth import (
    create_user, create_user_with_hash, verify_user_credentials,
    create_session_for_user, invalidate_user_sessions,
    login_user, get_current_user, logout_user, verify_password, hash_password
)
from .ml_engine import (
    train_and_evaluate_product, generate_demand_forecast,
    get_product_daily_sales
)
from .recommendation_engine import (
    calculate_product_recommendation, generate_all_recommendations,
    approve_recommendation, reject_recommendation
)
from .alert_engine import (
    scan_and_generate_alerts, mark_notification_read,
    mark_all_notifications_read, get_active_notifications
)
from .payment_gateway import RazorpayGateway, RazorpayGatewayError
from .otp_service import OtpService, OtpDeliveryError

def parse_query_params(query_string: str) -> dict:
    """Parses URL query string into dictionary."""
    if not query_string:
        return {}
    params = urllib.parse.parse_qs(query_string)
    return {k: v[0] if len(v) == 1 else v for k, v in params.items()}

def json_response(data, status: int = 200, headers: dict = None) -> tuple[int, list[tuple[str, str]], bytes]:
    """Formats standard JSON HTTP response."""
    body = json.dumps(data, default=str).encode("utf-8")
    resp_headers = [
        ("Content-Type", "application/json"),
        ("Content-Length", str(len(body))),
        ("Access-Control-Allow-Origin", "*"),
        ("Access-Control-Allow-Methods", "GET, POST, PUT, DELETE, OPTIONS"),
        ("Access-Control-Allow-Headers", "Content-Type, Authorization")
    ]
    if headers:
        for k, v in headers.items():
            resp_headers.append((k, v))
    return status, resp_headers, body

def error_response(message: str, status: int = 400) -> tuple[int, list[tuple[str, str]], bytes]:
    """Formats standard error JSON response."""
    return json_response({"error": message, "success": False}, status=status)

def csv_response(filename: str, rows: list[list[str]]) -> tuple[int, list[tuple[str, str]], bytes]:
    """Generates downloadable CSV file response."""
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerows(rows)
    csv_bytes = output.getvalue().encode("utf-8")
    headers = [
        ("Content-Type", "text/csv; charset=utf-8"),
        ("Content-Disposition", f'attachment; filename="{filename}"'),
        ("Content-Length", str(len(csv_bytes))),
        ("Access-Control-Allow-Origin", "*")
    ]
    return 200, headers, csv_bytes

class APIRouter:
    def __init__(self, db_path=None, payment_gateway=None, otp_service=None):
        self.db_path = db_path
        self.payment_gateway = payment_gateway or RazorpayGateway()
        self.otp_service = otp_service or OtpService()
        self._rate_limit_lock = threading.Lock()
        self._auth_attempts = {}

    def get_conn(self):
        return get_db_connection(self.db_path) if self.db_path else get_db_connection()

    @staticmethod
    def _get_header(headers: dict, name: str) -> str:
        target = name.lower()
        for k, v in (headers or {}).items():
            if str(k).lower() == target:
                return str(v)
        return ""

    def _get_client_ip(self, headers: dict) -> str:
        xff = self._get_header(headers, "X-Forwarded-For").strip()
        if xff:
            return xff.split(",")[0].strip()
        real_ip = self._get_header(headers, "X-Real-IP").strip()
        return real_ip or "local"

    def _is_rate_limited(self, bucket_key: str, max_attempts: int = 8, window_sec: int = 60) -> bool:
        now = time.time()
        cutoff = now - window_sec
        with self._rate_limit_lock:
            hits = [ts for ts in self._auth_attempts.get(bucket_key, []) if ts >= cutoff]
            self._auth_attempts[bucket_key] = hits
            return len(hits) >= max_attempts

    def _record_rate_limit_hit(self, bucket_key: str, window_sec: int = 60):
        now = time.time()
        cutoff = now - window_sec
        with self._rate_limit_lock:
            hits = [ts for ts in self._auth_attempts.get(bucket_key, []) if ts >= cutoff]
            hits.append(now)
            self._auth_attempts[bucket_key] = hits

    def _clear_rate_limit(self, bucket_key: str):
        with self._rate_limit_lock:
            self._auth_attempts.pop(bucket_key, None)

    def authenticate_request(self, conn, headers: dict) -> dict | None:
        """Extracts Bearer token and verifies active session."""
        auth_header = headers.get("authorization") or headers.get("Authorization") or ""
        if auth_header.startswith("Bearer "):
            token = auth_header[7:].strip()
            return get_current_user(conn, token)
        return None

    def handle(self, method: str, path: str, query_params: dict, headers: dict, body_bytes: bytes):
        """Dispatches HTTP request to appropriate API controller."""
        if method == "OPTIONS":
            return json_response({"status": "ok"}, 200)

        # Ensure clean path and parse query if included in path
        parsed_url = urllib.parse.urlparse(path)
        path = parsed_url.path
        if parsed_url.query:
            embedded_query = parse_query_params(parsed_url.query)
            query_params = {**embedded_query, **query_params}

        conn = self.get_conn()
        try:
            # Parse body JSON if present
            body = {}
            if body_bytes and method in ("POST", "PUT"):
                content_type = headers.get("content-type") or headers.get("Content-Type") or ""
                if "application/json" in content_type:
                    try:
                        body = json.loads(body_bytes.decode("utf-8"))
                    except Exception:
                        return error_response("Malformed JSON body in request", 400)
                elif "text/csv" in content_type:
                    body = {"raw_csv": body_bytes.decode("utf-8", errors="replace")}

            current_user = self.authenticate_request(conn, headers)

            # Public Auth & Customer Storefront Routes
            if path in ("/api/auth/otp-config", "/api/store/auth/otp-config") and method == "GET":
                return json_response({"success": True, **self.otp_service.get_public_config()})
            elif path == "/api/auth/otp/request" and method == "POST":
                return self.request_otp_challenge(conn, body, portal="staff", headers=headers)
            elif path == "/api/auth/otp/verify" and method == "POST":
                return self.verify_otp_challenge(conn, body, portal="staff", headers=headers)
            elif path == "/api/auth/otp/resend" and method == "POST":
                return self.resend_otp_challenge(conn, body, portal="staff", headers=headers)
            elif path == "/api/auth/otp/reset-password" and method == "POST":
                return self.reset_password_with_otp(conn, body, portal="staff", headers=headers)
            elif path == "/api/store/auth/otp/request" and method == "POST":
                return self.request_otp_challenge(conn, body, portal="customer", headers=headers)
            elif path == "/api/store/auth/otp/verify" and method == "POST":
                return self.verify_otp_challenge(conn, body, portal="customer", headers=headers)
            elif path == "/api/store/auth/otp/resend" and method == "POST":
                return self.resend_otp_challenge(conn, body, portal="customer", headers=headers)
            elif path == "/api/store/auth/otp/reset-password" and method == "POST":
                return self.reset_password_with_otp(conn, body, portal="customer", headers=headers)
            elif path == "/api/auth/login" and method == "POST":
                return self.auth_login(conn, body, headers)
            elif path == "/api/auth/register" and method == "POST":
                return self.auth_register(conn, body, current_user, headers)
            elif path == "/api/auth/forgot-password" and method == "POST":
                return self.auth_forgot_password(conn, body, headers)
            elif path == "/api/store/auth/register" and method == "POST":
                return self.customer_register(conn, body, headers)
            elif path == "/api/store/auth/login" and method == "POST":
                return self.customer_login(conn, body, headers)
            elif path == "/api/store/auth/logout" and method == "POST":
                token = (self._get_header(headers, "Authorization"))[7:].strip() if self._get_header(headers, "Authorization").startswith("Bearer ") else ""
                if token:
                    logout_user(conn, token)
                return json_response({"success": True, "message": "Signed out successfully"})
            elif path == "/api/store/auth/me" and method == "GET":
                if not current_user:
                    return error_response("Customer sign-in required.", 401)
                if current_user.get("role") != "customer":
                    return error_response("Forbidden: Customer account required.", 403)
                return json_response({"success": True, "customer": self._serialize_customer_profile(current_user)})
            elif path == "/api/store/profile" and method == "GET":
                return self.get_customer_profile(conn, current_user)
            elif path == "/api/store/profile" and method == "PUT":
                return self.update_customer_profile(conn, current_user, body)
            elif path == "/api/import/template" and method == "GET":
                return self.get_csv_template()
            elif path == "/api/store/products" and method == "GET":
                return self.list_store_products(conn, query_params)
            elif path == "/api/store/categories" and method == "GET":
                return self.list_store_categories(conn)
            elif path == "/api/store/payment-config" and method == "GET":
                return self.get_store_payment_config(conn)
            elif path == "/api/store/orders/my" and method == "GET":
                return self.list_my_customer_orders(conn, current_user)
            elif path == "/api/store/orders/claim" and method == "POST":
                return self.claim_guest_order(conn, current_user, body)
            elif path == "/api/store/orders" and method == "POST":
                return self.place_customer_order(conn, body, current_user)
            elif path.startswith("/api/store/orders/") and path.endswith("/verify-payment") and method == "POST":
                parts = path.strip("/").split("/")
                if len(parts) == 5:
                    return self.verify_customer_upi_payment(conn, parts[3], body, query_params, current_user)
                return error_response("Invalid order path", 400)
            elif path.startswith("/api/store/orders/") and path.endswith("/payment-failed") and method == "POST":
                parts = path.strip("/").split("/")
                if len(parts) == 5:
                    return self.record_customer_payment_failed(conn, parts[3], body, query_params, current_user)
                return error_response("Invalid order path", 400)
            elif path.startswith("/api/store/orders/") and path.endswith("/retry-payment") and method == "POST":
                parts = path.strip("/").split("/")
                if len(parts) == 5:
                    return self.retry_customer_upi_payment(conn, parts[3], body, query_params, current_user)
                return error_response("Invalid order path", 400)
            elif path.startswith("/api/store/orders/") and path.endswith("/sync-payment") and method == "POST":
                parts = path.strip("/").split("/")
                if len(parts) == 5:
                    return self.sync_customer_upi_payment(conn, parts[3], body, query_params, current_user)
                return error_response("Invalid order path", 400)
            elif path.startswith("/api/store/orders/") and method == "GET":
                order_num = path[len("/api/store/orders/"):].strip("/")
                return self.get_customer_order_status(conn, order_num, query_params, current_user)
            elif path == "/api/webhooks/razorpay" and method == "POST":
                return self.handle_razorpay_webhook(conn, headers, body_bytes)

            # Protected Routes (Require active user session)
            if not current_user:
                return error_response("Authentication required. Please log in.", 401)

            # Auth Actions
            if path == "/api/auth/me" and method == "GET":
                return json_response({"user": current_user, "success": True})
            elif path == "/api/auth/logout" and method == "POST":
                token = (headers.get("authorization") or "")[7:].strip()
                logout_user(conn, token)
                return json_response({"success": True, "message": "Logged out successfully"})
            elif path == "/api/auth/change-password" and method == "POST":
                return self.auth_change_password(conn, current_user, body)

            # Enforce Staff / Admin role authorization for all store management & business APIs
            if current_user.get("role") not in ("admin", "staff"):
                return error_response("Forbidden: Shop owner or staff authorization required", 403)

            # Dashboard
            elif path == "/api/dashboard" and method == "GET":
                return self.get_dashboard_data(conn)

            # Products CRUD
            elif path == "/api/products" and method == "GET":
                return self.list_products(conn, query_params)
            elif path.startswith("/api/products/") and method == "GET":
                prod_id = int(path.split("/")[-1])
                return self.get_product_detail(conn, prod_id)
            elif path == "/api/products" and method == "POST":
                return self.create_product(conn, current_user, body)
            elif path.startswith("/api/products/") and method == "PUT":
                prod_id = int(path.split("/")[-1])
                return self.update_product(conn, current_user, prod_id, body)
            elif path.startswith("/api/products/") and method == "DELETE":
                prod_id = int(path.split("/")[-1])
                return self.delete_product(conn, current_user, prod_id)

            # Categories & Suppliers
            elif path == "/api/categories" and method == "GET":
                return self.list_categories(conn)
            elif path == "/api/categories" and method == "POST":
                return self.create_category(conn, current_user, body)
            elif path == "/api/suppliers" and method == "GET":
                return self.list_suppliers(conn)
            elif path.startswith("/api/suppliers/") and method == "GET":
                sup_id = int(path.split("/")[-1])
                return self.get_supplier(conn, sup_id)
            elif path == "/api/suppliers" and method == "POST":
                return self.create_supplier(conn, current_user, body)
            elif path.startswith("/api/suppliers/") and method == "PUT":
                sup_id = int(path.split("/")[-1])
                return self.update_supplier(conn, current_user, sup_id, body)
            elif path.startswith("/api/suppliers/") and method == "DELETE":
                sup_id = int(path.split("/")[-1])
                return self.delete_supplier(conn, current_user, sup_id)

            # Inventory Operations
            elif path == "/api/inventory" and method == "GET":
                return self.get_inventory_overview(conn, query_params)
            elif path == "/api/inventory/adjust" and method == "POST":
                return self.adjust_inventory(conn, current_user, body)
            elif path == "/api/inventory/transactions" and method == "GET":
                return self.list_inventory_transactions(conn, query_params)

            # Sales Operations
            elif path == "/api/sales" and method == "GET":
                return self.list_sales(conn, query_params)
            elif path == "/api/sales" and method == "POST":
                return self.create_sale(conn, current_user, body)
            elif path.startswith("/api/sales/") and method == "GET":
                sale_id = int(path.split("/")[-1])
                return self.get_sale_receipt(conn, sale_id)

            # Customer Online Order Management (Staff & Admin)
            elif path == "/api/orders" and method == "GET":
                return self.list_staff_orders(conn, current_user, query_params)
            elif path.startswith("/api/orders/") and path.endswith("/status") and method in ("PUT", "POST"):
                parts = path.strip("/").split("/")
                if len(parts) == 4 and parts[2].isdigit():
                    return self.update_order_status(conn, current_user, int(parts[2]), body)
                return error_response("Invalid order ID", 400)
            elif path.startswith("/api/orders/") and method == "GET":
                parts = path.strip("/").split("/")
                if len(parts) == 3 and parts[2].isdigit():
                    return self.get_staff_order_detail(conn, current_user, int(parts[2]))
                return error_response("Invalid order ID", 400)

            # Purchases Operations
            elif path == "/api/purchases" and method == "GET":
                return self.list_purchases(conn, query_params)
            elif path == "/api/purchases" and method == "POST":
                return self.create_purchase(conn, current_user, body)
            elif path.startswith("/api/purchases/") and path.endswith("/receive") and method == "POST":
                pur_id = int(path.split("/")[-2])
                return self.receive_purchase(conn, current_user, pur_id)
            elif path.startswith("/api/purchases/") and path.endswith("/cancel") and method == "POST":
                pur_id = int(path.split("/")[-2])
                return self.cancel_purchase(conn, current_user, pur_id)

            # Machine Learning Demand Forecasting
            elif path == "/api/forecasting/products" and method == "GET":
                return self.list_forecasting_products(conn)
            elif path == "/api/forecasting/ai-thresholds" and method == "GET":
                return self.get_ai_thresholds_overview(conn)
            elif path.startswith("/api/forecasting/predict/") and method == "GET":
                prod_id = int(path.split("/")[-1])
                horizon = int(query_params.get("horizon", 7))
                return self.get_product_forecast(conn, prod_id, horizon)
            elif path.startswith("/api/forecasting/train/") and method == "POST":
                prod_id = int(path.split("/")[-1])
                return self.train_product_model(conn, current_user, prod_id)
            elif path == "/api/forecasting/train-all" and method == "POST":
                return self.train_all_models(conn, current_user)

            # Purchase Recommendations
            elif path == "/api/recommendations" and method == "GET":
                return self.list_recommendations(conn)
            elif path.startswith("/api/recommendations/") and path.endswith("/approve") and method == "POST":
                rec_id = int(path.split("/")[-2])
                return self.approve_purchase_rec(conn, current_user, rec_id, body)
            elif path.startswith("/api/recommendations/") and path.endswith("/reject") and method == "POST":
                rec_id = int(path.split("/")[-2])
                return self.reject_purchase_rec(conn, current_user, rec_id, body)
            elif path == "/api/recommendations/recalculate" and method == "POST":
                return self.recalculate_all_recommendations(conn, current_user)

            # Alerts & Notifications
            elif path == "/api/notifications" and method == "GET":
                unread = query_params.get("unread") == "true"
                return json_response({"notifications": get_active_notifications(conn, unread), "success": True})
            elif path.startswith("/api/notifications/") and path.endswith("/read") and method == "POST":
                notif_id = int(path.split("/")[-2])
                mark_notification_read(conn, notif_id)
                return json_response({"success": True})
            elif path == "/api/notifications/read-all" and method == "POST":
                cnt = mark_all_notifications_read(conn)
                return json_response({"success": True, "marked_count": cnt})
            elif path == "/api/notifications/scan" and method == "POST":
                alerts = scan_and_generate_alerts(conn)
                return json_response({"success": True, "generated_alerts": alerts})

            # Analytics & Reporting
            elif path == "/api/analytics/overview" and method == "GET":
                return self.get_analytics_overview(conn, query_params)
            elif path == "/api/analytics/export/sales-csv" and method == "GET":
                return self.export_sales_csv(conn)
            elif path == "/api/analytics/export/inventory-csv" and method == "GET":
                return self.export_inventory_csv(conn)
            elif path == "/api/analytics/export/forecasts-csv" and method == "GET":
                return self.export_forecasts_csv(conn)

            # CSV Sales Import
            elif path == "/api/import/sales-csv" and method == "POST":
                return self.import_sales_csv(conn, current_user, body)

            # Shop Payment Settings (UPI Configuration)
            elif path == "/api/settings/payment" and method == "GET":
                return self.get_payment_settings(conn, current_user)
            elif path == "/api/settings/payment" and method in ("PUT", "POST"):
                return self.update_payment_settings(conn, current_user, body)

            return error_response(f"API endpoint '{method} {path}' not found", 404)
        except Exception as e:
            return error_response(f"Internal server error: {str(e)}", 500)
        finally:
            conn.close()

    # ==========================================
    # Controller Implementations
    # ==========================================

    def auth_login(self, conn, body: dict, headers: dict = None):
        username = body.get("username") or body.get("email") or ""
        password = body.get("password") or ""
        if not username or not password:
            return error_response("Username/email and password are required")
        ip = self._get_client_ip(headers or {})
        rate_key = f"staff_login:{ip}:{username.strip().lower()}"
        if self._is_rate_limited(rate_key, max_attempts=8, window_sec=60):
            return error_response("Too many failed login attempts. Please wait a minute before trying again.", 429)
        try:
            user_info = verify_user_credentials(conn, username, password)
            if user_info.get("role") == "customer":
                self._record_rate_limit_hit(rate_key, window_sec=60)
                return error_response(
                    "Customer accounts cannot access the Shop Owner / Staff Portal. Please sign in at the Online Shop.",
                    403
                )
            self._clear_rate_limit(rate_key)
            if self.otp_service.is_configured():
                preferred_ch = (body.get("channel") or "").strip().lower() or None
                channel, target = self._resolve_user_otp_target(user_info, preferred_ch)
                if not channel or not target:
                    return error_response(
                        "Cannot send OTP because this staff account has no email/phone matching the configured OTP provider.",
                        400
                    )
                chal = self._create_and_send_otp_challenge(
                    conn,
                    purpose="staff_login",
                    portal="staff",
                    channel=channel,
                    recipient=target,
                    user_id=user_info["id"],
                    purpose_label="Staff Sign In",
                    ip=ip
                )
                return json_response({
                    "success": True,
                    "otp_required": True,
                    **chal,
                    "message": f"Enter the 6-digit verification code sent via {channel.upper()}."
                })
            res = create_session_for_user(conn, user_info["id"])
            return json_response({"success": True, **res})
        except OtpDeliveryError as otp_err:
            return error_response(otp_err.message, otp_err.status_code)
        except ValueError as e:
            self._record_rate_limit_hit(rate_key, window_sec=60)
            return error_response(str(e), 401)

    def auth_register(self, conn, body: dict, current_user: dict = None, headers: dict = None):
        username = body.get("username", "").strip()
        email = body.get("email", "").strip()
        password = body.get("password", "")
        full_name = body.get("full_name", "").strip()
        role = body.get("role", "staff").strip().lower()

        ip = self._get_client_ip(headers or {})
        reg_key = f"auth_reg:{ip}"
        if self._is_rate_limited(reg_key, max_attempts=15, window_sec=60):
            return error_response("Too many registration attempts. Please try again shortly.", 429)
        self._record_rate_limit_hit(reg_key, window_sec=60)

        if not username or not email or not password or not full_name:
            return error_response("All fields are required (username, email, password, full_name)")
        if role == "admin" and (not current_user or current_user.get("role") != "admin"):
            return error_response("Forbidden: Store Manager (Admin) accounts require administrator authorization.", 403)
        try:
            user = create_user(conn, username, email, password, full_name, role)
            login_res = login_user(conn, username, password)
            return json_response({"success": True, "message": "Registered successfully", **login_res}, 201)
        except ValueError as e:
            return error_response(str(e), 400)

    def auth_change_password(self, conn, user: dict, body: dict):
        old_pwd = body.get("old_password", "")
        new_pwd = body.get("new_password", "")
        if len(new_pwd) < 6:
            return error_response("New password must be at least 6 characters")
        cursor = conn.cursor()
        cursor.execute("SELECT password_hash, salt FROM users WHERE id = ?", (user["id"],))
        u = cursor.fetchone()
        if not verify_password(old_pwd, u["password_hash"], u["salt"]):
            return error_response("Current password incorrect", 400)
        new_hash, new_salt = hash_password(new_pwd)
        cursor.execute("UPDATE users SET password_hash = ?, salt = ? WHERE id = ?", (new_hash, new_salt, user["id"]))
        conn.commit()
        return json_response({"success": True, "message": "Password changed successfully"})

    def auth_forgot_password(self, conn, body: dict, headers: dict = None):
        if not self.otp_service.is_configured():
            return error_response(
                "Password reset requires OTP verification, and no email (SMTP) or SMS (Twilio) provider is configured on the server yet.",
                503
            )
        return error_response(
            "Password reset requires verified OTP confirmation. Request a code via OTP first before resetting your password.",
            400
        )

    # ==========================================
    # OTP Authentication & Password Reset Controllers
    # ==========================================

    def _resolve_user_otp_target(self, user_dict: dict, preferred_channel: str = None) -> tuple[str | None, str | None]:
        email_ok = self.otp_service.is_email_configured() and bool((user_dict.get("email") or "").strip())
        sms_ok = self.otp_service.is_sms_configured() and bool((user_dict.get("phone") or "").strip())
        if preferred_channel == "sms":
            if sms_ok:
                return "sms", user_dict["phone"].strip()
            if self.otp_service.is_sms_configured():
                return None, None
        elif preferred_channel == "email":
            if email_ok:
                return "email", user_dict["email"].strip().lower()
            if self.otp_service.is_email_configured():
                return None, None
        if email_ok:
            return "email", user_dict["email"].strip().lower()
        if sms_ok:
            return "sms", user_dict["phone"].strip()
        return None, None

    def _create_and_send_otp_challenge(
        self,
        conn,
        purpose: str,
        portal: str,
        channel: str,
        recipient: str,
        user_id: int | None,
        purpose_label: str,
        ip: str,
        pending_payload: dict | None = None,
        is_dummy: bool = False,
    ) -> dict:
        if not self.otp_service.is_configured():
            raise OtpDeliveryError(
                "No OTP delivery provider (SMTP Email or Twilio SMS) is configured on the server.",
                503
            )
        if channel == "email" and not self.otp_service.is_email_configured():
            raise OtpDeliveryError(
                "Email OTP delivery is not configured on the server. Set SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD, and SMTP_FROM_EMAIL.",
                503
            )
        if channel == "sms" and not self.otp_service.is_sms_configured():
            raise OtpDeliveryError(
                "SMS OTP delivery is not configured on the server. Set TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, and TWILIO_FROM_NUMBER.",
                503
            )

        ip_bucket = f"otp_req_ip:{ip}"
        if self._is_rate_limited(ip_bucket, max_attempts=12, window_sec=600):
            raise OtpDeliveryError("Too many OTP requests from this network. Please wait before trying again.", 429)

        norm_recipient = recipient.strip().lower() if channel == "email" else recipient.strip()
        now = datetime.now()
        now_iso = now.isoformat()
        expires_iso = (now + timedelta(seconds=self.otp_service.OTP_EXPIRY_SECONDS)).isoformat()

        # Check per-recipient resend cooldown (unless first attempt)
        cursor = conn.cursor()
        cooldown_cutoff = (now - timedelta(seconds=self.otp_service.RESEND_COOLDOWN_SECONDS)).isoformat()
        cursor.execute(
            """
            SELECT last_sent_at FROM otp_challenges
            WHERE recipient = ? AND purpose = ? AND portal = ? AND used_at IS NULL AND last_sent_at > ?
            ORDER BY id DESC LIMIT 1
            """,
            (norm_recipient, purpose, portal, cooldown_cutoff)
        )
        recent = cursor.fetchone()
        if recent:
            elapsed = (now - datetime.fromisoformat(recent["last_sent_at"])).total_seconds()
            retry_after = max(1, int(self.otp_service.RESEND_COOLDOWN_SECONDS - elapsed))
            raise OtpDeliveryError(f"Please wait {retry_after} seconds before requesting another verification code.", 429)

        challenge_token = secrets.token_urlsafe(24)
        if is_dummy:
            # Cryptographically unmatchable dummy digest (prevents account enumeration)
            otp_hash, otp_salt = OtpService.hash_otp(secrets.token_hex(16))
        else:
            code = OtpService.generate_otp_code()
            otp_hash, otp_salt = OtpService.hash_otp(code)
            self.otp_service.send_otp(channel, recipient.strip(), code, purpose_label)

        self._record_rate_limit_hit(ip_bucket, window_sec=600)

        # Invalidate any older unused challenges for the same recipient + purpose
        cursor.execute(
            """
            UPDATE otp_challenges SET used_at = ?
            WHERE recipient = ? AND purpose = ? AND portal = ? AND used_at IS NULL
            """,
            (now_iso, norm_recipient, purpose, portal)
        )
        cursor.execute(
            """
            INSERT INTO otp_challenges (
                challenge_token, purpose, portal, channel, recipient, user_id,
                otp_hash, otp_salt, pending_payload_json,
                attempts, max_attempts, resend_count, last_sent_at, expires_at, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, 0, ?, ?, ?)
            """,
            (
                challenge_token, purpose, portal, channel, norm_recipient, user_id,
                otp_hash, otp_salt,
                json.dumps(pending_payload) if pending_payload else None,
                self.otp_service.MAX_VERIFY_ATTEMPTS,
                now_iso, expires_iso, now_iso
            )
        )
        conn.commit()
        return {
            "challenge_token": challenge_token,
            "channel": channel,
            "expires_in_seconds": self.otp_service.OTP_EXPIRY_SECONDS,
            "resend_after_seconds": self.otp_service.RESEND_COOLDOWN_SECONDS
        }

    def request_otp_challenge(self, conn, body: dict, portal: str, headers: dict = None):
        if not isinstance(body, dict):
            return error_response("Invalid OTP request payload.", 400)
        if not self.otp_service.is_configured():
            return error_response(
                "OTP delivery is not configured on the server yet. Configure SMTP Email or Twilio SMS environment variables in .env.",
                503
            )

        purpose = (body.get("purpose") or ("customer_login" if portal == "customer" else "staff_login")).strip().lower()
        allowed_purposes = ("customer_login", "password_reset") if portal == "customer" else ("staff_login", "password_reset")
        if purpose not in allowed_purposes:
            return error_response("Invalid OTP purpose for this portal.", 400)

        raw_ident = (body.get("identity") or body.get("email") or body.get("phone") or "").strip()
        if not raw_ident:
            return error_response("Please enter your registered email address or mobile number.", 400)

        preferred_ch = (body.get("channel") or "").strip().lower() or None
        ip = self._get_client_ip(headers or {})

        # Determine channel & normalized identifier cleanly without revealing existence
        norm_phone = self._normalize_indian_phone(raw_ident)
        is_email_like = "@" in raw_ident
        if preferred_ch == "sms" or (not is_email_like and norm_phone):
            channel = "sms"
            recipient_lookup = norm_phone or raw_ident
        else:
            channel = preferred_ch if preferred_ch in ("email", "sms") else ("email" if self.otp_service.is_email_configured() else "sms")
            recipient_lookup = raw_ident.lower()

        if channel == "email" and not self.otp_service.is_email_configured():
            return error_response("Email OTP delivery is not configured on the server.", 503)
        if channel == "sms" and not self.otp_service.is_sms_configured():
            return error_response("SMS OTP delivery is not configured on the server.", 503)

        cursor = conn.cursor()
        eligible_roles = ("customer",) if portal == "customer" else ("admin", "staff")
        if norm_phone:
            cursor.execute(
                "SELECT id, username, email, phone, role FROM users WHERE phone = ? OR LOWER(email) = ? OR LOWER(username) = ?",
                (norm_phone, raw_ident.lower(), raw_ident.lower())
            )
        else:
            cursor.execute(
                "SELECT id, username, email, phone, role FROM users WHERE LOWER(email) = ? OR LOWER(username) = ?",
                (raw_ident.lower(), raw_ident.lower())
            )
        user_row = cursor.fetchone()

        is_eligible = bool(user_row and user_row["role"] in eligible_roles)
        actual_recipient = recipient_lookup
        if is_eligible:
            user_dict = {"email": user_row["email"], "phone": user_row["phone"] or ""}
            resolved_ch, resolved_target = self._resolve_user_otp_target(user_dict, channel)
            if not resolved_ch or not resolved_target:
                is_eligible = False
            else:
                channel = resolved_ch
                actual_recipient = resolved_target

        purpose_label = "Password Reset" if purpose == "password_reset" else ("Customer Sign In" if portal == "customer" else "Staff Sign In")
        try:
            chal = self._create_and_send_otp_challenge(
                conn,
                purpose=purpose,
                portal=portal,
                channel=channel,
                recipient=actual_recipient,
                user_id=user_row["id"] if is_eligible else None,
                purpose_label=purpose_label,
                ip=ip,
                is_dummy=not is_eligible
            )
            return json_response({
                "success": True,
                "otp_sent": True,
                **chal,
                "message": "If an eligible account matches your details, a 6-digit verification code has been sent."
            })
        except OtpDeliveryError as otp_err:
            return error_response(otp_err.message, otp_err.status_code)

    def resend_otp_challenge(self, conn, body: dict, portal: str, headers: dict = None):
        if not isinstance(body, dict):
            return error_response("Invalid resend payload.", 400)
        if not self.otp_service.is_configured():
            return error_response("OTP delivery provider is not configured on the server.", 503)

        challenge_token = (body.get("challenge_token") or "").strip()
        if not challenge_token:
            return error_response("Missing OTP challenge token.", 400)

        ip = self._get_client_ip(headers or {})
        ip_bucket = f"otp_req_ip:{ip}"
        if self._is_rate_limited(ip_bucket, max_attempts=12, window_sec=600):
            return error_response("Too many OTP requests. Please wait before trying again.", 429)

        cursor = conn.cursor()
        cursor.execute(
            "SELECT * FROM otp_challenges WHERE challenge_token = ? AND portal = ?",
            (challenge_token, portal)
        )
        row = cursor.fetchone()
        if not row or row["used_at"] is not None:
            return error_response("This verification session is no longer active. Please start again.", 400)
        if row["resend_count"] >= self.otp_service.MAX_RESENDS:
            return error_response("Maximum code resend limit reached. Please start a new sign-in or reset request.", 429)

        now = datetime.now()
        last_sent = datetime.fromisoformat(row["last_sent_at"])
        elapsed = (now - last_sent).total_seconds()
        if elapsed < self.otp_service.RESEND_COOLDOWN_SECONDS:
            retry_after = max(1, int(self.otp_service.RESEND_COOLDOWN_SECONDS - elapsed))
            return json_response({
                "success": False,
                "error": f"Please wait {retry_after} seconds before resending.",
                "retry_after_seconds": retry_after
            }, 429)

        is_dummy = row["user_id"] is None and not row["pending_payload_json"]
        if is_dummy:
            otp_hash, otp_salt = OtpService.hash_otp(secrets.token_hex(16))
        else:
            code = OtpService.generate_otp_code()
            otp_hash, otp_salt = OtpService.hash_otp(code)
            purpose_label = (
                "Password Reset" if row["purpose"] == "password_reset"
                else "Account Verification" if row["purpose"] == "customer_register"
                else ("Customer Sign In" if portal == "customer" else "Staff Sign In")
            )
            try:
                self.otp_service.send_otp(row["channel"], row["recipient"], code, purpose_label)
            except OtpDeliveryError as otp_err:
                return error_response(otp_err.message, otp_err.status_code)

        self._record_rate_limit_hit(ip_bucket, window_sec=600)
        now_iso = now.isoformat()
        new_expires = (now + timedelta(seconds=self.otp_service.OTP_EXPIRY_SECONDS)).isoformat()
        cursor.execute(
            """
            UPDATE otp_challenges
            SET otp_hash = ?, otp_salt = ?, attempts = 0, resend_count = resend_count + 1,
                last_sent_at = ?, expires_at = ?
            WHERE id = ? AND used_at IS NULL
            """,
            (otp_hash, otp_salt, now_iso, new_expires, row["id"])
        )
        conn.commit()
        return json_response({
            "success": True,
            "challenge_token": challenge_token,
            "channel": row["channel"],
            "expires_in_seconds": self.otp_service.OTP_EXPIRY_SECONDS,
            "resend_after_seconds": self.otp_service.RESEND_COOLDOWN_SECONDS,
            "message": "If an eligible account matches your details, a new verification code has been sent."
        })

    def _verify_and_consume_otp_tx(self, conn, challenge_token: str, code: str, portal: str, headers: dict = None, expected_purposes: tuple = None):
        """Must be called with clean connection; begins transaction, validates OTP atomically, and leaves transaction open on success."""
        ip = self._get_client_ip(headers or {})
        ver_bucket = f"otp_ver_ip:{ip}"
        if self._is_rate_limited(ver_bucket, max_attempts=20, window_sec=300):
            return None, error_response("Too many OTP verification attempts. Please wait a few minutes.", 429)

        clean_code = (code or "").strip()
        if not challenge_token or not re.match(r"^\d{6}$", clean_code):
            self._record_rate_limit_hit(ver_bucket, window_sec=300)
            return None, error_response("Please enter a valid 6-digit verification code.", 400)

        if not conn.in_transaction:
            conn.execute("BEGIN IMMEDIATE")
        cur = conn.cursor()
        cur.execute(
            "SELECT * FROM otp_challenges WHERE challenge_token = ? AND portal = ?",
            (challenge_token, portal)
        )
        row = cur.fetchone()
        if not row or (expected_purposes and row["purpose"] not in expected_purposes):
            conn.rollback()
            self._record_rate_limit_hit(ver_bucket, window_sec=300)
            return None, error_response("Invalid or expired verification code.", 401)

        if row["used_at"] is not None:
            conn.rollback()
            return None, error_response("This verification code has already been used. Please request a new code.", 400)

        now_iso = datetime.now().isoformat()
        if datetime.fromisoformat(row["expires_at"]) < datetime.now():
            conn.rollback()
            return None, error_response("Verification code has expired. Please request a new code.", 400)

        if row["attempts"] >= row["max_attempts"]:
            conn.rollback()
            return None, error_response("Maximum verification attempts exceeded. Please request a new code.", 429)

        is_dummy = row["user_id"] is None and not row["pending_payload_json"]
        if is_dummy or not OtpService.verify_otp_hash(clean_code, row["otp_hash"], row["otp_salt"]):
            new_attempts = row["attempts"] + 1
            cur.execute("UPDATE otp_challenges SET attempts = ? WHERE id = ?", (new_attempts, row["id"]))
            conn.commit()
            self._record_rate_limit_hit(ver_bucket, window_sec=300)
            if new_attempts >= row["max_attempts"]:
                return None, error_response("Maximum verification attempts exceeded. Please request a new code.", 429)
            return None, error_response("Invalid or expired verification code.", 401)

        cur.execute(
            "UPDATE otp_challenges SET used_at = ? WHERE id = ? AND used_at IS NULL",
            (now_iso, row["id"])
        )
        if cur.rowcount != 1:
            conn.rollback()
            return None, error_response("This verification code has already been used.", 409)

        self._clear_rate_limit(ver_bucket)
        return row, None

    def verify_otp_challenge(self, conn, body: dict, portal: str, headers: dict = None):
        if not isinstance(body, dict):
            return error_response("Invalid verification payload.", 400)
        challenge_token = (body.get("challenge_token") or "").strip()
        code = (body.get("code") or body.get("otp") or "").strip()
        expected = ("customer_login", "customer_register") if portal == "customer" else ("staff_login",)

        try:
            row, err = self._verify_and_consume_otp_tx(conn, challenge_token, code, portal, headers, expected)
            if err:
                return err

            if row["purpose"] == "customer_register":
                pending = json.loads(row["pending_payload_json"] or "{}")
                cur = conn.cursor()
                cur.execute("SELECT id FROM users WHERE LOWER(email) = ?", (pending["email"],))
                if cur.fetchone():
                    conn.rollback()
                    return error_response("An account with this email already exists. Please sign in instead.", 400)

                user_dict = create_user_with_hash(
                    conn,
                    username=pending["username"],
                    email=pending["email"],
                    pwd_hash=pending["password_hash"],
                    salt_hex=pending["salt"],
                    full_name=pending["full_name"],
                    role="customer",
                    phone=pending.get("phone"),
                    delivery_street=pending.get("delivery_street"),
                    delivery_city=pending.get("delivery_city"),
                    delivery_state=pending.get("delivery_state"),
                    delivery_pin_code=pending.get("delivery_pin_code"),
                )
                session_res = create_session_for_user(conn, user_dict["id"])
                return json_response({
                    "success": True,
                    "token": session_res["token"],
                    "expires_at": session_res["expires_at"],
                    "customer": self._serialize_customer_profile(session_res["user"]),
                    "message": "Email/phone verified! Customer account created."
                }, 201)

            # Login OTP verification
            cur = conn.cursor()
            cur.execute("SELECT id, role FROM users WHERE id = ?", (row["user_id"],))
            u = cur.fetchone()
            if not u:
                conn.rollback()
                return error_response("Account not found.", 404)
            if portal == "customer" and u["role"] != "customer":
                conn.rollback()
                return error_response("Forbidden: Use the Owner / Staff Portal for staff accounts.", 403)
            if portal == "staff" and u["role"] not in ("admin", "staff"):
                conn.rollback()
                return error_response("Forbidden: Customer accounts cannot access the Shop Owner / Staff Portal.", 403)

            conn.commit()
            session_res = create_session_for_user(conn, u["id"])
            if portal == "customer":
                return json_response({
                    "success": True,
                    "token": session_res["token"],
                    "expires_at": session_res["expires_at"],
                    "customer": self._serialize_customer_profile(session_res["user"]),
                    "message": f"Welcome back, {session_res['user']['full_name']}!"
                })
            return json_response({"success": True, **session_res, "message": "Signed in securely."})
        except Exception as e:
            if conn.in_transaction:
                conn.rollback()
            return error_response(f"Verification failed: {str(e)}", 500)

    def reset_password_with_otp(self, conn, body: dict, portal: str, headers: dict = None):
        if not isinstance(body, dict):
            return error_response("Invalid password reset payload.", 400)
        if not self.otp_service.is_configured():
            return error_response("OTP delivery provider is not configured on the server.", 503)

        challenge_token = (body.get("challenge_token") or "").strip()
        code = (body.get("code") or body.get("otp") or "").strip()
        new_password = body.get("new_password") or ""
        if not isinstance(new_password, str) or len(new_password) < 6:
            return error_response("New password must be at least 6 characters.", 400)

        try:
            row, err = self._verify_and_consume_otp_tx(conn, challenge_token, code, portal, headers, ("password_reset",))
            if err:
                return err

            cur = conn.cursor()
            cur.execute("SELECT id, role FROM users WHERE id = ?", (row["user_id"],))
            u = cur.fetchone()
            if not u:
                conn.rollback()
                return error_response("Invalid or expired verification code.", 401)
            if portal == "customer" and u["role"] != "customer":
                conn.rollback()
                return error_response("Invalid verification request for this portal.", 403)
            if portal == "staff" and u["role"] not in ("admin", "staff"):
                conn.rollback()
                return error_response("Invalid verification request for this portal.", 403)

            new_hash, new_salt = hash_password(new_password)
            cur.execute("UPDATE users SET password_hash = ?, salt = ? WHERE id = ?", (new_hash, new_salt, u["id"]))
            # Invalidate all other unused password reset challenges & ALL active sessions for this user
            now_iso = datetime.now().isoformat()
            cur.execute(
                "UPDATE otp_challenges SET used_at = ? WHERE user_id = ? AND purpose = 'password_reset' AND used_at IS NULL",
                (now_iso, u["id"])
            )
            invalidate_user_sessions(conn, u["id"])
            conn.commit()
            return json_response({
                "success": True,
                "message": "Password reset successfully. All existing sessions have been signed out; please sign in with your new password."
            })
        except Exception as e:
            if conn.in_transaction:
                conn.rollback()
            return error_response(f"Password reset failed: {str(e)}", 500)

    def get_dashboard_data(self, conn):
        """Aggregates all real metrics from SQLite for dashboard display."""
        cursor = conn.cursor()

        # Summary KPIs
        cursor.execute("SELECT COUNT(*) AS total_products, COALESCE(SUM(current_stock), 0) AS total_units FROM products")
        p_row = cursor.fetchone()
        total_products = p_row["total_products"]
        total_units = p_row["total_units"]

        # Summary KPIs (Revenue and transactions strictly for the last 30 days)
        cursor.execute(
            """
            SELECT COUNT(*) AS total_sales_30d, COALESCE(SUM(total_amount), 0) AS total_revenue_30d
            FROM sales
            WHERE sale_date IN (
                SELECT DISTINCT sale_date FROM sales ORDER BY sale_date DESC LIMIT 30
            )
            """
        )
        s_row = cursor.fetchone()
        total_sales = s_row["total_sales_30d"]
        total_revenue = round(s_row["total_revenue_30d"], 2)

        cursor.execute("SELECT COUNT(*) AS low_stock FROM products WHERE current_stock > 0 AND current_stock <= min_stock")
        low_stock = cursor.fetchone()["low_stock"]

        cursor.execute("SELECT COUNT(*) AS out_of_stock FROM products WHERE current_stock = 0")
        out_of_stock = cursor.fetchone()["out_of_stock"]

        cursor.execute("SELECT COUNT(*) AS reorder_req FROM purchase_recommendations WHERE recommended_quantity > 0 AND status = 'pending'")
        reorder_req = cursor.fetchone()["reorder_req"]

        # Sales Trend (last 30 days)
        cursor.execute(
            """
            SELECT sale_date AS date, ROUND(SUM(total_amount), 2) AS revenue, COUNT(*) AS count
            FROM sales
            GROUP BY sale_date
            ORDER BY sale_date DESC LIMIT 30
            """
        )
        sales_trend = [dict(r) for r in reversed(cursor.fetchall())]

        # Top 5 Selling Products (last 30 days)
        cursor.execute(
            """
            SELECT p.name, p.sku, SUM(si.quantity) AS units_sold, ROUND(SUM(si.subtotal), 2) AS total_sales
            FROM sale_items si
            JOIN sales s ON si.sale_id = s.id
            JOIN products p ON si.product_id = p.id
            WHERE s.sale_date IN (
                SELECT DISTINCT sale_date FROM sales ORDER BY sale_date DESC LIMIT 30
            )
            GROUP BY si.product_id
            ORDER BY units_sold DESC LIMIT 5
            """
        )
        top_selling = [dict(r) for r in cursor.fetchall()]

        # Category Distribution
        cursor.execute(
            """
            SELECT c.name, COUNT(p.id) AS product_count, COALESCE(SUM(p.current_stock), 0) AS stock_count
            FROM categories c
            LEFT JOIN products p ON c.id = p.category_id
            GROUP BY c.id
            """
        )
        category_dist = [dict(r) for r in cursor.fetchall()]

        # Stock Status Breakdown
        cursor.execute(
            """
            SELECT
                SUM(CASE WHEN current_stock = 0 THEN 1 ELSE 0 END) AS out_of_stock,
                SUM(CASE WHEN current_stock > 0 AND current_stock <= min_stock THEN 1 ELSE 0 END) AS low_stock,
                SUM(CASE WHEN current_stock > min_stock THEN 1 ELSE 0 END) AS optimal_stock
            FROM products
            """
        )
        stock_dist = dict(cursor.fetchone())

        # Recent Sales (last 5)
        cursor.execute(
            """
            SELECT invoice_number, customer_name, total_amount, sale_date, created_at
            FROM sales ORDER BY id DESC LIMIT 5
            """
        )
        recent_sales = [dict(r) for r in cursor.fetchall()]

        # Recent Purchases (last 5)
        cursor.execute(
            """
            SELECT p.po_number, s.name AS supplier_name, p.total_cost, p.status, p.order_date
            FROM purchases p
            JOIN suppliers s ON p.supplier_id = s.id
            ORDER BY p.id DESC LIMIT 5
            """
        )
        recent_purchases = [dict(r) for r in cursor.fetchall()]

        # Active Alerts
        active_alerts = get_active_notifications(conn, unread_only=True)[:6]

        return json_response({
            "success": True,
            "kpis": {
                "total_products": total_products,
                "total_inventory_units": total_units,
                "total_sales_revenue": total_revenue,
                "total_sales_transactions": total_sales,
                "revenue_period_days": 30,
                "ml_training_days": 60,
                "low_stock_count": low_stock,
                "out_of_stock_count": out_of_stock,
                "reorder_required_count": reorder_req
            },
            "sales_trend": sales_trend,
            "top_selling": top_selling,
            "category_distribution": category_dist,
            "stock_status": stock_dist,
            "recent_activity": {
                "sales": recent_sales,
                "purchases": recent_purchases,
                "alerts": active_alerts
            }
        })

    def list_products(self, conn, params: dict):
        cursor = conn.cursor()
        query = """
            SELECT p.*, c.name AS category_name, s.name AS supplier_name,
                   (CASE 
                        WHEN p.current_stock = 0 THEN 'Out of Stock'
                        WHEN p.current_stock <= p.min_stock THEN 'Low Stock'
                        ELSE 'In Stock'
                    END) AS stock_status
            FROM products p
            LEFT JOIN categories c ON p.category_id = c.id
            LEFT JOIN suppliers s ON p.supplier_id = s.id
            WHERE 1=1
        """
        bindings = []
        if params.get("category_id"):
            query += " AND p.category_id = ?"
            bindings.append(params["category_id"])

        if params.get("stock_status"):
            st = params["stock_status"]
            if st == "out_of_stock":
                query += " AND p.current_stock = 0"
            elif st == "low_stock":
                query += " AND p.current_stock > 0 AND p.current_stock <= p.min_stock"
            elif st == "in_stock":
                query += " AND p.current_stock > p.min_stock"

        if params.get("search"):
            term = f"%{params['search'].strip()}%"
            query += " AND (p.name LIKE ? OR p.sku LIKE ? OR p.description LIKE ?)"
            bindings.extend([term, term, term])

        # Sorting
        sort_by = params.get("sort", "name")
        order = "DESC" if params.get("order", "asc").lower() == "desc" else "ASC"
        if sort_by in ("price", "selling_price"):
            query += f" ORDER BY p.selling_price {order}"
        elif sort_by in ("stock", "current_stock"):
            query += f" ORDER BY p.current_stock {order}"
        else:
            query += f" ORDER BY p.name {order}"

        cursor.execute(query, bindings)
        rows = [dict(r) for r in cursor.fetchall()]
        return json_response({"products": rows, "count": len(rows), "success": True})

    def get_product_detail(self, conn, prod_id: int):
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT p.*, c.name AS category_name, s.name AS supplier_name, s.phone AS supplier_phone, s.email AS supplier_email
            FROM products p
            LEFT JOIN categories c ON p.category_id = c.id
            LEFT JOIN suppliers s ON p.supplier_id = s.id
            WHERE p.id = ?
            """,
            (prod_id,)
        )
        row = cursor.fetchone()
        if not row:
            return error_response(f"Product {prod_id} not found", 404)
        prod = dict(row)

        # Recent transactions
        cursor.execute(
            """
            SELECT transaction_type, quantity_change, previous_stock, new_stock, reference_id, notes, timestamp
            FROM inventory_transactions
            WHERE product_id = ?
            ORDER BY id DESC LIMIT 10
            """,
            (prod_id,)
        )
        transactions = [dict(t) for t in cursor.fetchall()]
        prod["recent_transactions"] = transactions

        # Recent Sales stats
        cursor.execute(
            """
            SELECT COALESCE(SUM(quantity), 0) AS units_sold, COALESCE(SUM(subtotal), 0) AS revenue
            FROM sale_items
            WHERE product_id = ?
            """,
            (prod_id,)
        )
        sales_summary = dict(cursor.fetchone())
        prod["sales_summary"] = sales_summary

        return json_response({"product": prod, "success": True})

    def create_product(self, conn, user: dict, body: dict):
        if user["role"] != "admin":
            return error_response("Forbidden: Only administrators can add products", 403)

        sku = body.get("sku", "").strip()
        name = body.get("name", "").strip()
        category_id = body.get("category_id")
        price = float(body.get("selling_price", 0))
        cost = float(body.get("purchase_cost", 0))
        stock = int(body.get("current_stock", 0))
        min_stk = int(body.get("min_stock", 10))
        safety = int(body.get("safety_stock", 15))
        supplier_id = body.get("supplier_id")
        lead_time = int(body.get("supplier_lead_time_days", 3))
        expiry = body.get("expiry_date")
        desc = body.get("description", "")

        if not sku or not name or not category_id:
            return error_response("SKU, product name, and category are required")
        if price < 0 or cost < 0 or stock < 0 or min_stk < 0:
            return error_response("Price, cost, and stock values cannot be negative")

        cursor = conn.cursor()
        cursor.execute("SELECT id FROM products WHERE sku = ?", (sku,))
        if cursor.fetchone():
            return error_response(f"Product with SKU '{sku}' already exists", 400)

        now_iso = datetime.now().isoformat()
        cursor.execute(
            """
            INSERT INTO products (
                sku, name, category_id, description, selling_price, purchase_cost,
                current_stock, min_stock, safety_stock, supplier_id,
                supplier_lead_time_days, expiry_date, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (sku, name, category_id, desc, price, cost, stock, min_stk, safety, supplier_id, lead_time, expiry, now_iso, now_iso)
        )
        prod_id = cursor.lastrowid

        # Log initial inventory
        cursor.execute(
            """
            INSERT INTO inventory_transactions (
                product_id, user_id, transaction_type, quantity_change,
                previous_stock, new_stock, reference_id, notes, timestamp
            )
            VALUES (?, ?, 'initial_stock', ?, 0, ?, 'PRODUCT_CREATED', 'Initial inventory on product creation', ?)
            """,
            (prod_id, user["id"], stock, stock, now_iso)
        )
        conn.commit()

        # Update alerts
        scan_and_generate_alerts(conn)
        return json_response({"success": True, "product_id": prod_id, "message": "Product created successfully"}, 201)

    def update_product(self, conn, user: dict, prod_id: int, body: dict):
        if user["role"] != "admin":
            return error_response("Forbidden: Only administrators can edit products", 403)

        cursor = conn.cursor()
        cursor.execute("SELECT * FROM products WHERE id = ?", (prod_id,))
        existing = cursor.fetchone()
        if not existing:
            return error_response(f"Product {prod_id} not found", 404)

        sku = body.get("sku", existing["sku"]).strip()
        name = body.get("name", existing["name"]).strip()
        category_id = body.get("category_id", existing["category_id"])
        desc = body.get("description", existing["description"])
        price = float(body.get("selling_price", existing["selling_price"]))
        cost = float(body.get("purchase_cost", existing["purchase_cost"]))
        min_stk = int(body.get("min_stock", existing["min_stock"]))
        safety = int(body.get("safety_stock", existing["safety_stock"]))
        supplier_id = body.get("supplier_id", existing["supplier_id"])
        lead_time = int(body.get("supplier_lead_time_days", existing["supplier_lead_time_days"]))
        expiry = body.get("expiry_date", existing["expiry_date"])
        now_iso = datetime.now().isoformat()

        # Check SKU collision
        if sku != existing["sku"]:
            cursor.execute("SELECT id FROM products WHERE sku = ? AND id != ?", (sku, prod_id))
            if cursor.fetchone():
                return error_response(f"SKU '{sku}' already belongs to another product", 400)

        cursor.execute(
            """
            UPDATE products
            SET sku = ?, name = ?, category_id = ?, description = ?,
                selling_price = ?, purchase_cost = ?, min_stock = ?, safety_stock = ?,
                supplier_id = ?, supplier_lead_time_days = ?, expiry_date = ?, updated_at = ?
            WHERE id = ?
            """,
            (sku, name, category_id, desc, price, cost, min_stk, safety, supplier_id, lead_time, expiry, now_iso, prod_id)
        )
        conn.commit()
        scan_and_generate_alerts(conn)
        return json_response({"success": True, "message": "Product updated successfully"})

    def delete_product(self, conn, user: dict, prod_id: int):
        if user["role"] != "admin":
            return error_response("Forbidden: Only administrators can delete products", 403)
        cursor = conn.cursor()
        # Clean up related records for referential integrity
        cursor.execute("DELETE FROM inventory_transactions WHERE product_id = ?", (prod_id,))
        cursor.execute("DELETE FROM demand_forecasts WHERE product_id = ?", (prod_id,))
        cursor.execute("DELETE FROM purchase_recommendations WHERE product_id = ?", (prod_id,))
        cursor.execute("DELETE FROM notifications WHERE product_id = ?", (prod_id,))
        cursor.execute("DELETE FROM model_evaluations WHERE product_id = ?", (prod_id,))
        cursor.execute("DELETE FROM products WHERE id = ?", (prod_id,))
        conn.commit()
        return json_response({"success": True, "message": "Product deleted successfully"})

    def list_categories(self, conn):
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM categories ORDER BY name ASC")
        return json_response({"categories": [dict(r) for r in cursor.fetchall()], "success": True})

    def create_category(self, conn, user: dict, body: dict):
        name = body.get("name", "").strip()
        desc = body.get("description", "").strip()
        if not name:
            return error_response("Category name is required")
        cursor = conn.cursor()
        try:
            cursor.execute("INSERT INTO categories (name, description, created_at) VALUES (?, ?, ?)",
                           (name, desc, datetime.now().isoformat()))
            conn.commit()
            return json_response({"success": True, "id": cursor.lastrowid}, 201)
        except sqlite3.IntegrityError:
            return error_response(f"Category '{name}' already exists", 400)

    def list_suppliers(self, conn):
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM suppliers ORDER BY name ASC")
        return json_response({"suppliers": [dict(r) for r in cursor.fetchall()], "success": True})

    def get_supplier(self, conn, sup_id: int):
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM suppliers WHERE id = ?", (sup_id,))
        row = cursor.fetchone()
        if not row:
            return error_response(f"Supplier {sup_id} not found", 404)
        return json_response({"supplier": dict(row), "success": True})

    def create_supplier(self, conn, user: dict, body: dict):
        if user["role"] != "admin":
            return error_response("Admin role required to manage suppliers", 403)
        name = body.get("name", "").strip()
        c_name = body.get("contact_name", "").strip()
        email = body.get("email", "").strip()
        phone = body.get("phone", "").strip()
        addr = body.get("address", "").strip()
        lead_time = int(body.get("lead_time_days", 3))
        if not name:
            return error_response("Supplier name is required")
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO suppliers (name, contact_name, email, phone, address, lead_time_days, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (name, c_name, email, phone, addr, lead_time, datetime.now().isoformat())
        )
        conn.commit()
        return json_response({"success": True, "id": cursor.lastrowid}, 201)

    def update_supplier(self, conn, user: dict, sup_id: int, body: dict):
        if user["role"] != "admin":
            return error_response("Admin role required", 403)
        cursor = conn.cursor()
        cursor.execute(
            """
            UPDATE suppliers
            SET name = ?, contact_name = ?, email = ?, phone = ?, address = ?, lead_time_days = ?
            WHERE id = ?
            """,
            (
                body.get("name"), body.get("contact_name"), body.get("email"),
                body.get("phone"), body.get("address"), int(body.get("lead_time_days", 3)), sup_id
            )
        )
        conn.commit()
        return json_response({"success": True, "message": "Supplier updated"})

    def delete_supplier(self, conn, user: dict, sup_id: int):
        if user["role"] != "admin":
            return error_response("Admin role required", 403)
        cursor = conn.cursor()
        cursor.execute("DELETE FROM suppliers WHERE id = ?", (sup_id,))
        conn.commit()
        return json_response({"success": True, "message": "Supplier deleted"})

    # ==========================================
    # Inventory Operations
    # ==========================================

    def get_inventory_overview(self, conn, params: dict):
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT p.id, p.sku, p.name, c.name AS category_name, p.current_stock,
                   p.min_stock, p.safety_stock, p.purchase_cost, p.selling_price,
                   ROUND(p.current_stock * p.purchase_cost, 2) AS stock_cost_value,
                   ROUND(p.current_stock * p.selling_price, 2) AS stock_retail_value,
                   (CASE 
                        WHEN p.current_stock = 0 THEN 'OUT_OF_STOCK'
                        WHEN p.current_stock <= p.min_stock THEN 'LOW_STOCK'
                        ELSE 'IN_STOCK'
                    END) AS stock_level_status
            FROM products p
            LEFT JOIN categories c ON p.category_id = c.id
            ORDER BY p.current_stock ASC
            """
        )
        items = [dict(r) for r in cursor.fetchall()]
        total_cost_val = round(sum(i["stock_cost_value"] for i in items), 2)
        total_retail_val = round(sum(i["stock_retail_value"] for i in items), 2)
        return json_response({
            "inventory": items,
            "valuation": {
                "total_cost_value": total_cost_val,
                "total_retail_value": total_retail_val,
                "potential_profit": round(total_retail_val - total_cost_val, 2)
            },
            "success": True
        })

    def adjust_inventory(self, conn, user: dict, body: dict):
        """Manual stock adjustments (additions, damage, audit corrections)."""
        product_id = int(body.get("product_id", 0))
        qty_change = int(body.get("quantity_change", 0))
        tx_type = body.get("transaction_type", "manual_addition")
        notes = body.get("notes", "Manual adjustment")

        if qty_change == 0:
            return error_response("Quantity change cannot be 0")

        cursor = conn.cursor()
        cursor.execute("SELECT id, name, sku, current_stock FROM products WHERE id = ?", (product_id,))
        prod = cursor.fetchone()
        if not prod:
            return error_response("Product not found", 404)

        prev_stock = prod["current_stock"]
        new_stock = prev_stock + qty_change

        if new_stock < 0:
            return error_response(f"Cannot adjust stock: Resulting stock ({new_stock}) would be negative", 400)

        now_iso = datetime.now().isoformat()

        # Database Transaction
        try:
            cursor.execute("UPDATE products SET current_stock = ?, updated_at = ? WHERE id = ?", (new_stock, now_iso, product_id))
            cursor.execute(
                """
                INSERT INTO inventory_transactions (
                    product_id, user_id, transaction_type, quantity_change,
                    previous_stock, new_stock, reference_id, notes, timestamp
                )
                VALUES (?, ?, ?, ?, ?, ?, 'MANUAL-ADJ', ?, ?)
                """,
                (product_id, user["id"], tx_type, qty_change, prev_stock, new_stock, notes, now_iso)
            )
            conn.commit()
            scan_and_generate_alerts(conn)
            return json_response({
                "success": True,
                "product_id": product_id,
                "product_name": prod["name"],
                "previous_stock": prev_stock,
                "new_stock": new_stock,
                "message": f"Stock updated from {prev_stock} to {new_stock}"
            })
        except Exception as e:
            conn.rollback()
            return error_response(f"Transaction failed: {str(e)}", 500)

    def list_inventory_transactions(self, conn, params: dict):
        cursor = conn.cursor()
        query = """
            SELECT it.*, p.name AS product_name, p.sku AS product_sku, u.full_name AS performed_by
            FROM inventory_transactions it
            JOIN products p ON it.product_id = p.id
            LEFT JOIN users u ON it.user_id = u.id
            WHERE 1=1
        """
        bindings = []
        if params.get("product_id"):
            query += " AND it.product_id = ?"
            bindings.append(params["product_id"])
        if params.get("type"):
            query += " AND it.transaction_type = ?"
            bindings.append(params["type"])

        query += " ORDER BY it.id DESC LIMIT 100"
        cursor.execute(query, bindings)
        return json_response({"transactions": [dict(r) for r in cursor.fetchall()], "success": True})

    # ==========================================
    # Sales Management
    # ==========================================

    def create_sale(self, conn, user: dict, body: dict):
        """
        Records a sale transaction.
        Checks stock availability, deducts inventory atomically,
        creates inventory audit transactions, and refreshes alerts.
        """
        items = body.get("items", []) # [{product_id, quantity}]
        customer_name = body.get("customer_name", "Walk-in Customer").strip() or "Walk-in Customer"
        notes = body.get("notes", "")

        if not items:
            return error_response("Sale must contain at least one item", 400)

        cursor = conn.cursor()
        now = datetime.now()
        now_iso = now.isoformat()
        date_str = now.strftime("%Y-%m-%d")
        invoice_num = f"INV-{now.strftime('%Y%m%d%H%M%S')}-{user['id']:02d}"

        # 1. Validate all items and stock levels
        validated_items = []
        total_amount = 0.0

        for item in items:
            p_id = int(item.get("product_id", 0))
            qty = int(item.get("quantity", 0))
            if qty <= 0:
                return error_response("Quantity must be greater than zero", 400)

            cursor.execute("SELECT id, name, sku, current_stock, selling_price FROM products WHERE id = ?", (p_id,))
            prod = cursor.fetchone()
            if not prod:
                return error_response(f"Product ID {p_id} not found", 404)

            if prod["current_stock"] < qty:
                return error_response(
                    f"Insufficient stock for '{prod['name']}'. Requested: {qty}, Available: {prod['current_stock']}",
                    400
                )

            unit_price = float(item.get("unit_price", prod["selling_price"]))
            subtotal = round(qty * unit_price, 2)
            total_amount += subtotal

            validated_items.append({
                "product_id": p_id,
                "product_name": prod["name"],
                "sku": prod["sku"],
                "quantity": qty,
                "unit_price": unit_price,
                "subtotal": subtotal,
                "current_stock": prod["current_stock"]
            })

        # 2. Atomic Database Transaction
        try:
            # Insert Sale
            cursor.execute(
                """
                INSERT INTO sales (invoice_number, user_id, customer_name, total_amount, sale_date, notes, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (invoice_num, user["id"], customer_name, round(total_amount, 2), date_str, notes, now_iso)
            )
            sale_id = cursor.lastrowid

            # Insert Sale Items and Deduct Stock
            for v in validated_items:
                cursor.execute(
                    """
                    INSERT INTO sale_items (sale_id, product_id, quantity, unit_price, subtotal)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (sale_id, v["product_id"], v["quantity"], v["unit_price"], v["subtotal"])
                )

                new_stock = v["current_stock"] - v["quantity"]
                cursor.execute("UPDATE products SET current_stock = ?, updated_at = ? WHERE id = ?", (new_stock, now_iso, v["product_id"]))

                cursor.execute(
                    """
                    INSERT INTO inventory_transactions (
                        product_id, user_id, transaction_type, quantity_change,
                        previous_stock, new_stock, reference_id, notes, timestamp
                    )
                    VALUES (?, ?, 'sale', ?, ?, ?, ?, ?, ?)
                    """,
                    (v["product_id"], user["id"], -v["quantity"], v["current_stock"], new_stock, invoice_num, f"Sale to {customer_name}", now_iso)
                )

            conn.commit()

            # Refresh Alerts
            scan_and_generate_alerts(conn)

            return json_response({
                "success": True,
                "sale_id": sale_id,
                "invoice_number": invoice_num,
                "total_amount": round(total_amount, 2),
                "sale_date": date_str,
                "items_count": len(validated_items),
                "message": "Sale completed successfully and stock deducted."
            }, 201)
        except Exception as e:
            conn.rollback()
            return error_response(f"Sale recording failed: {str(e)}", 500)

    def list_sales(self, conn, params: dict):
        cursor = conn.cursor()
        query = """
            SELECT s.*, u.full_name AS cashier_name, COUNT(si.id) AS total_items
            FROM sales s
            LEFT JOIN users u ON s.user_id = u.id
            LEFT JOIN sale_items si ON s.id = si.sale_id
            WHERE 1=1
        """
        bindings = []
        if params.get("search"):
            term = f"%{params['search'].strip()}%"
            query += " AND (s.invoice_number LIKE ? OR s.customer_name LIKE ?)"
            bindings.extend([term, term])
        if params.get("date"):
            query += " AND s.sale_date = ?"
            bindings.append(params["date"])

        query += " GROUP BY s.id ORDER BY s.id DESC LIMIT 100"
        cursor.execute(query, bindings)
        return json_response({"sales": [dict(r) for r in cursor.fetchall()], "success": True})

    def get_sale_receipt(self, conn, sale_id: int):
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT s.*, u.full_name AS cashier_name
            FROM sales s
            LEFT JOIN users u ON s.user_id = u.id
            WHERE s.id = ?
            """,
            (sale_id,)
        )
        sale = cursor.fetchone()
        if not sale:
            return error_response("Sale record not found", 404)
        sale_data = dict(sale)

        cursor.execute(
            """
            SELECT si.*, p.name AS product_name, p.sku
            FROM sale_items si
            JOIN products p ON si.product_id = p.id
            WHERE si.sale_id = ?
            """,
            (sale_id,)
        )
        sale_data["items"] = [dict(r) for r in cursor.fetchall()]
        return json_response({"sale": sale_data, "success": True})

    # ==========================================
    # Purchase Management
    # ==========================================

    def create_purchase(self, conn, user: dict, body: dict):
        if user["role"] != "admin":
            return error_response("Admin role required to create purchase orders", 403)

        supplier_id = int(body.get("supplier_id", 0))
        items = body.get("items", []) # [{product_id, quantity, unit_cost}]
        notes = body.get("notes", "")

        if not supplier_id or not items:
            return error_response("Supplier and at least one item are required", 400)

        cursor = conn.cursor()
        now = datetime.now()
        now_iso = now.isoformat()
        po_num = f"PO-{now.strftime('%Y%m%d%H%M%S')}"

        cursor.execute("SELECT lead_time_days FROM suppliers WHERE id = ?", (supplier_id,))
        sup = cursor.fetchone()
        lead_time = sup["lead_time_days"] if sup else 3
        expected_delivery = (now + timedelta(days=lead_time)).strftime("%Y-%m-%d")

        total_cost = 0.0
        val_items = []
        for it in items:
            p_id = int(it.get("product_id", 0))
            qty = int(it.get("quantity", 0))
            cost = float(it.get("unit_cost", 0))
            if qty <= 0 or cost < 0:
                return error_response("Quantity must be positive and cost non-negative", 400)
            subtotal = round(qty * cost, 2)
            total_cost += subtotal
            val_items.append((p_id, qty, cost, subtotal))

        try:
            cursor.execute(
                """
                INSERT INTO purchases (po_number, supplier_id, user_id, status, total_cost, order_date, expected_delivery_date, notes, created_at)
                VALUES (?, ?, ?, 'pending', ?, ?, ?, ?, ?)
                """,
                (po_num, supplier_id, user["id"], round(total_cost, 2), now.strftime("%Y-%m-%d"), expected_delivery, notes, now_iso)
            )
            pur_id = cursor.lastrowid

            for p_id, qty, cost, subtot in val_items:
                cursor.execute(
                    """
                    INSERT INTO purchase_items (purchase_id, product_id, quantity, unit_cost, subtotal)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (pur_id, p_id, qty, cost, subtot)
                )

            conn.commit()
            return json_response({"success": True, "purchase_id": pur_id, "po_number": po_num, "message": "Purchase order created"}, 201)
        except Exception as e:
            conn.rollback()
            return error_response(f"Purchase order creation failed: {str(e)}", 500)

    def list_purchases(self, conn, params: dict):
        cursor = conn.cursor()
        query = """
            SELECT p.*, s.name AS supplier_name, u.full_name AS created_by_name, COUNT(pi.id) AS item_count
            FROM purchases p
            JOIN suppliers s ON p.supplier_id = s.id
            LEFT JOIN users u ON p.user_id = u.id
            LEFT JOIN purchase_items pi ON p.id = pi.purchase_id
            WHERE 1=1
        """
        bindings = []
        if params.get("status"):
            query += " AND p.status = ?"
            bindings.append(params["status"])

        query += " GROUP BY p.id ORDER BY p.id DESC LIMIT 100"
        cursor.execute(query, bindings)
        return json_response({"purchases": [dict(r) for r in cursor.fetchall()], "success": True})

    def receive_purchase(self, conn, user: dict, pur_id: int):
        """Marks purchase order received: increments inventory, logs transaction."""
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM purchases WHERE id = ?", (pur_id,))
        pur = cursor.fetchone()
        if not pur:
            return error_response("Purchase order not found", 404)
        if pur["status"] == "completed":
            return error_response("Purchase order has already been received", 400)

        now_iso = datetime.now().isoformat()
        cursor.execute("SELECT * FROM purchase_items WHERE purchase_id = ?", (pur_id,))
        items = cursor.fetchall()

        try:
            for item in items:
                p_id = item["product_id"]
                qty = item["quantity"]

                cursor.execute("SELECT current_stock FROM products WHERE id = ?", (p_id,))
                cur_stk = cursor.fetchone()["current_stock"]
                new_stk = cur_stk + qty

                cursor.execute("UPDATE products SET current_stock = ?, updated_at = ? WHERE id = ?", (new_stk, now_iso, p_id))

                cursor.execute(
                    """
                    INSERT INTO inventory_transactions (
                        product_id, user_id, transaction_type, quantity_change,
                        previous_stock, new_stock, reference_id, notes, timestamp
                    )
                    VALUES (?, ?, 'purchase_receipt', ?, ?, ?, ?, 'Received goods from PO', ?)
                    """,
                    (p_id, user["id"], qty, cur_stk, new_stk, pur["po_number"], now_iso)
                )

            cursor.execute(
                "UPDATE purchases SET status = 'completed', received_date = ? WHERE id = ?",
                (now_iso, pur_id)
            )
            conn.commit()
            scan_and_generate_alerts(conn)
            return json_response({"success": True, "message": f"Purchase order {pur['po_number']} received and stock updated."})
        except Exception as e:
            conn.rollback()
            return error_response(f"Receiving purchase failed: {str(e)}", 500)

    def cancel_purchase(self, conn, user: dict, pur_id: int):
        cursor = conn.cursor()
        cursor.execute("UPDATE purchases SET status = 'cancelled' WHERE id = ? AND status = 'pending'", (pur_id,))
        conn.commit()
        return json_response({"success": True, "message": "Purchase order cancelled"})

    # ==========================================
    # Machine Learning Demand Forecasting
    # ==========================================

    def list_forecasting_products(self, conn):
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT p.id, p.sku, p.name, c.name AS category_name, p.current_stock,
                   p.min_stock, p.safety_stock,
                   COALESCE(p.ai_min_stock, p.min_stock) AS ai_min_stock,
                   COALESCE(p.ai_safety_stock, p.safety_stock) AS ai_safety_stock,
                   COALESCE(p.ai_demand_sigma, 0) AS ai_demand_sigma,
                   COALESCE(p.ai_lead_time_demand, 0) AS ai_lead_time_demand,
                   COALESCE(p.supplier_lead_time_days, s.lead_time_days, 3) AS lead_time_days,
                   s.name AS supplier_name,
                   me.model_name, me.mae, me.rmse, me.r2_score, me.baseline_mae, me.baseline_rmse, me.trained_at
            FROM products p
            LEFT JOIN categories c ON p.category_id = c.id
            LEFT JOIN suppliers s ON p.supplier_id = s.id
            LEFT JOIN (
                SELECT m1.* FROM model_evaluations m1
                JOIN (SELECT product_id, MAX(id) as max_id FROM model_evaluations GROUP BY product_id) m2
                ON m1.id = m2.max_id
            ) me ON p.id = me.product_id
            ORDER BY p.name ASC
            """
        )
        return json_response({"products": [dict(r) for r in cursor.fetchall()], "success": True})

    def get_ai_thresholds_overview(self, conn):
        """Returns all AI-derived safety buffers and minimum reorder thresholds for all products."""
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT p.id, p.sku, p.name, c.name AS category_name, p.current_stock,
                   p.min_stock, p.safety_stock,
                   COALESCE(p.ai_min_stock, p.min_stock) AS ai_min_stock,
                   COALESCE(p.ai_safety_stock, p.safety_stock) AS ai_safety_stock,
                   COALESCE(p.ai_demand_sigma, 0) AS ai_demand_sigma,
                   COALESCE(p.ai_lead_time_demand, 0) AS ai_lead_time_demand,
                   COALESCE(p.supplier_lead_time_days, s.lead_time_days, 3) AS lead_time_days,
                   s.name AS supplier_name,
                   me.mae, me.rmse, me.r2_score, me.training_samples, me.trained_at
            FROM products p
            LEFT JOIN categories c ON p.category_id = c.id
            LEFT JOIN suppliers s ON p.supplier_id = s.id
            LEFT JOIN (
                SELECT m1.* FROM model_evaluations m1
                JOIN (SELECT product_id, MAX(id) as max_id FROM model_evaluations GROUP BY product_id) m2
                ON m1.id = m2.max_id
            ) me ON p.id = me.product_id
            ORDER BY p.name ASC
            """
        )
        return json_response({
            "success": True,
            "thresholds": [dict(r) for r in cursor.fetchall()],
            "methodology": {
                "training_dataset": "60 days of historical daily retail sales",
                "service_level": "95% cycle-service level (Z = 1.65)",
                "safety_stock_formula": "SS_AI = ⌈1.65 × σ_D × √L⌉ (where σ_D is demand std dev, L is vendor lead time)",
                "min_reorder_point_formula": "ROP_AI = ⌈Lead Time Forecast Demand + SS_AI⌉",
                "purpose": "Completely eliminates manual threshold guesswork by allowing the ML model to dynamically learn customer volatility and set optimal stock minimums."
            }
        })

    def get_product_forecast(self, conn, prod_id: int, horizon: int):
        res = generate_demand_forecast(conn, prod_id, horizon_days=horizon)
        if not res["success"]:
            return json_response(res, 200)
        return json_response(res)

    def train_product_model(self, conn, user: dict, prod_id: int):
        if user["role"] != "admin":
            return error_response("Admin role required to trigger ML model training", 403)
        res = train_and_evaluate_product(conn, prod_id)
        if res["success"]:
            generate_demand_forecast(conn, prod_id, 7)
            calculate_product_recommendation(conn, prod_id)
            scan_and_generate_alerts(conn)
        return json_response(res)

    def train_all_models(self, conn, user: dict):
        if user["role"] != "admin":
            return error_response("Admin role required to train all models", 403)
        cursor = conn.cursor()
        cursor.execute("SELECT id FROM products")
        prods = cursor.fetchall()
        results = []
        for p in prods:
            r = train_and_evaluate_product(conn, p["id"])
            if r["success"]:
                generate_demand_forecast(conn, p["id"], 7)
                calculate_product_recommendation(conn, p["id"])
            results.append(r)
        scan_and_generate_alerts(conn)
        return json_response({"success": True, "results": results, "trained_count": sum(1 for r in results if r.get("success"))})

    # ==========================================
    # Purchase Recommendations
    # ==========================================

    def list_recommendations(self, conn):
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT pr.*, 
                   ROUND(pr.forecasted_demand + pr.safety_stock, 1) AS target_stock,
                   p.name AS product_name, p.sku, p.purchase_cost,
                   s.name AS supplier_name, s.lead_time_days AS sup_lead_time
            FROM purchase_recommendations pr
            JOIN products p ON pr.product_id = p.id
            LEFT JOIN suppliers s ON p.supplier_id = s.id
            ORDER BY pr.recommended_quantity DESC, pr.current_stock ASC
            """
        )
        recs = [dict(r) for r in cursor.fetchall()]
        return json_response({"recommendations": recs, "success": True})

    def approve_purchase_rec(self, conn, user: dict, rec_id: int, body: dict):
        if user["role"] != "admin":
            return error_response("Only administrators can approve purchase recommendations", 403)
        approved_qty = body.get("approved_quantity")
        if approved_qty is not None:
            approved_qty = int(approved_qty)
        try:
            res = approve_recommendation(conn, rec_id, user["id"], approved_qty)
            return json_response(res)
        except ValueError as e:
            return error_response(str(e), 400)

    def reject_purchase_rec(self, conn, user: dict, rec_id: int, body: dict):
        if user["role"] != "admin":
            return error_response("Only administrators can reject recommendations", 403)
        reason = body.get("reason", "Rejected by administrator")
        res = reject_recommendation(conn, rec_id, user["id"], reason)
        return json_response(res)

    def recalculate_all_recommendations(self, conn, user: dict):
        recs = generate_all_recommendations(conn)
        scan_and_generate_alerts(conn)
        return json_response({"success": True, "count": len(recs), "recommendations": recs})

    # ==========================================
    # Analytics & Reports
    # ==========================================

    def get_analytics_overview(self, conn, params: dict):
        cursor = conn.cursor()

        # Monthly Revenue & Volume
        cursor.execute(
            """
            SELECT strftime('%Y-%m', sale_date) AS month,
                   ROUND(SUM(total_amount), 2) AS revenue,
                   COUNT(*) AS transaction_count
            FROM sales
            GROUP BY strftime('%Y-%m', sale_date)
            ORDER BY month ASC
            """
        )
        monthly_sales = [dict(r) for r in cursor.fetchall()]

        # Top 10 revenue products
        cursor.execute(
            """
            SELECT p.name, p.sku, c.name AS category,
                   SUM(si.quantity) AS units_sold,
                   ROUND(SUM(si.subtotal), 2) AS total_revenue,
                   ROUND(SUM(si.quantity * p.purchase_cost), 2) AS total_cogs,
                   ROUND(SUM(si.subtotal) - SUM(si.quantity * p.purchase_cost), 2) AS gross_profit
            FROM sale_items si
            JOIN products p ON si.product_id = p.id
            JOIN categories c ON p.category_id = c.id
            GROUP BY si.product_id
            ORDER BY total_revenue DESC LIMIT 10
            """
        )
        top_products = [dict(r) for r in cursor.fetchall()]

        # Slow moving products (least sold in last 90 days)
        cursor.execute(
            """
            SELECT p.id, p.name, p.sku, p.current_stock, COALESCE(SUM(si.quantity), 0) AS total_sold_90d
            FROM products p
            LEFT JOIN sale_items si ON p.id = si.product_id
            LEFT JOIN sales s ON si.sale_id = s.id AND s.sale_date >= date('now', '-90 days')
            GROUP BY p.id
            ORDER BY total_sold_90d ASC, p.current_stock DESC LIMIT 5
            """
        )
        slow_moving = [dict(r) for r in cursor.fetchall()]

        # Category performance
        cursor.execute(
            """
            SELECT c.name AS category_name,
                   COUNT(DISTINCT p.id) AS product_count,
                   COALESCE(SUM(si.quantity), 0) AS units_sold,
                   ROUND(COALESCE(SUM(si.subtotal), 0), 2) AS total_revenue
            FROM categories c
            LEFT JOIN products p ON c.id = p.category_id
            LEFT JOIN sale_items si ON p.id = si.product_id
            GROUP BY c.id
            ORDER BY total_revenue DESC
            """
        )
        category_perf = [dict(r) for r in cursor.fetchall()]

        return json_response({
            "monthly_sales": monthly_sales,
            "top_products": top_products,
            "slow_moving": slow_moving,
            "category_performance": category_perf,
            "success": True
        })

    def export_sales_csv(self, conn):
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT s.invoice_number, s.sale_date, s.customer_name, p.sku, p.name AS product_name,
                   si.quantity, si.unit_price, si.subtotal
            FROM sale_items si
            JOIN sales s ON si.sale_id = s.id
            JOIN products p ON si.product_id = p.id
            ORDER BY s.sale_date DESC, s.id DESC LIMIT 1000
            """
        )
        rows = [["Invoice Number", "Date", "Customer", "Product SKU", "Product Name", "Quantity", "Unit Price", "Subtotal"]]
        for r in cursor.fetchall():
            rows.append([r[0], r[1], r[2], r[3], r[4], str(r[5]), f"{r[6]:.2f}", f"{r[7]:.2f}"])
        return csv_response("sales_report_export.csv", rows)

    def export_inventory_csv(self, conn):
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT p.sku, p.name, c.name, p.current_stock, p.min_stock, p.safety_stock,
                   p.purchase_cost, p.selling_price,
                   ROUND(p.current_stock * p.purchase_cost, 2),
                   ROUND(p.current_stock * p.selling_price, 2)
            FROM products p
            LEFT JOIN categories c ON p.category_id = c.id
            ORDER BY p.name ASC
            """
        )
        rows = [["SKU", "Product Name", "Category", "Current Stock", "Min Stock", "Safety Stock", "Unit Cost", "Unit Price", "Cost Value", "Retail Value"]]
        for r in cursor.fetchall():
            rows.append([r[0], r[1], r[2], str(r[3]), str(r[4]), str(r[5]), f"{r[6]:.2f}", f"{r[7]:.2f}", f"{r[8]:.2f}", f"{r[9]:.2f}"])
        return csv_response("inventory_valuation_export.csv", rows)

    def export_forecasts_csv(self, conn):
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT p.sku, p.name, df.forecast_period_days, df.forecast_date, df.predicted_quantity, df.model_name, df.generated_at
            FROM demand_forecasts df
            JOIN products p ON df.product_id = p.id
            ORDER BY df.forecast_date ASC
            """
        )
        rows = [["SKU", "Product Name", "Horizon (Days)", "Forecast Date", "Predicted Quantity", "Model", "Generated At"]]
        for r in cursor.fetchall():
            rows.append([r[0], r[1], str(r[2]), r[3], str(r[4]), r[5], r[6]])
        return csv_response("demand_forecasts_export.csv", rows)

    # ==========================================
    # CSV Sales Import & Validation
    # ==========================================

    def get_csv_template(self):
        rows = [
            ["date", "sku", "product_name", "quantity", "selling_price", "is_promoted"],
            ["2026-11-01", "SKU-MLK-01", "Fresh Cow Milk 1L Pouch", "30", "64.00", "0"],
            ["2026-11-01", "SKU-RIC-01", "Premium Basmati Rice 1kg", "14", "110.00", "0"],
            ["2026-11-02", "SKU-BIS-01", "Glucose Biscuits 250g Family Pack", "25", "30.00", "0"]
        ]
        return csv_response("sales_import_template_inr.csv", rows)

    def import_sales_csv(self, conn, user: dict, body: dict):
        """
        Validates and imports sales CSV.
        Checks:
        1. Required header columns: date, sku, quantity, selling_price
        2. Valid date format (YYYY-MM-DD)
        3. Valid product SKU existence
        4. Positive integer quantity and non-negative price
        """
        if user["role"] != "admin":
            return error_response("Admin role required to import historical sales data", 403)

        raw_csv = body.get("raw_csv", "")
        if not raw_csv:
            return error_response("No CSV data provided", 400)

        f = io.StringIO(raw_csv.strip())
        reader = csv.reader(f)
        try:
            header = next(reader)
        except StopIteration:
            return error_response("Empty CSV file", 400)

        # Normalize header
        header = [h.strip().lower() for h in header]
        required = ["date", "sku", "quantity", "selling_price"]
        for req in required:
            if req not in header:
                return error_response(f"Missing required CSV header: '{req}'. Required headers: {', '.join(required)}", 400)

        date_idx = header.index("date")
        sku_idx = header.index("sku")
        qty_idx = header.index("quantity")
        price_idx = header.index("selling_price")

        cursor = conn.cursor()
        cursor.execute("SELECT id, sku, name FROM products")
        prods = {r["sku"]: r["id"] for r in cursor.fetchall()}

        valid_rows = []
        errors = []
        line_num = 1

        for row in reader:
            line_num += 1
            if not row or not any(row):
                continue
            if len(row) < len(header):
                errors.append(f"Line {line_num}: Column count mismatch")
                continue

            date_val = row[date_idx].strip()
            sku_val = row[sku_idx].strip()
            qty_val = row[qty_idx].strip()
            price_val = row[price_idx].strip()

            # Date check
            try:
                datetime.strptime(date_val, "%Y-%m-%d")
            except ValueError:
                errors.append(f"Line {line_num}: Invalid date format '{date_val}'. Expected YYYY-MM-DD.")
                continue

            # SKU check
            if sku_val not in prods:
                errors.append(f"Line {line_num}: Product SKU '{sku_val}' not found in database.")
                continue

            # Quantity check
            try:
                qty_int = int(qty_val)
                if qty_int <= 0:
                    errors.append(f"Line {line_num}: Quantity must be positive integer (got {qty_val}).")
                    continue
            except ValueError:
                errors.append(f"Line {line_num}: Invalid quantity '{qty_val}'. Must be integer.")
                continue

            # Price check
            try:
                price_flt = float(price_val)
                if price_flt < 0:
                    errors.append(f"Line {line_num}: Price cannot be negative (got {price_val}).")
                    continue
            except ValueError:
                errors.append(f"Line {line_num}: Invalid price '{price_val}'.")
                continue

            valid_rows.append((date_val, prods[sku_val], qty_int, price_flt))

        if not valid_rows:
            return error_response(f"No valid rows found in CSV. Errors: {'; '.join(errors[:5])}", 400)

        # Batch insert valid rows grouped by date
        now_iso = datetime.now().isoformat()
        dates_grouped = {}
        for d, p_id, q, pr in valid_rows:
            dates_grouped.setdefault(d, []).append((p_id, q, pr))

        inserted_sales = 0
        inserted_items = 0

        for d, items in dates_grouped.items():
            inv_num = f"CSV-IMP-{d.replace('-', '')}-{datetime.now().strftime('%f')[:4]}"
            total = sum(q * pr for _, q, pr in items)
            cursor.execute(
                """
                INSERT INTO sales (invoice_number, user_id, customer_name, total_amount, sale_date, notes, created_at)
                VALUES (?, ?, 'CSV Imported Sales', ?, ?, 'Batch imported sales data', ?)
                """,
                (inv_num, user["id"], round(total, 2), d, now_iso)
            )
            s_id = cursor.lastrowid
            inserted_sales += 1

            for p_id, q, pr in items:
                cursor.execute(
                    """
                    INSERT INTO sale_items (sale_id, product_id, quantity, unit_price, subtotal)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (s_id, p_id, q, pr, round(q * pr, 2))
                )
                inserted_items += 1

        conn.commit()

        return json_response({
            "success": True,
            "imported_sales": inserted_sales,
            "imported_items": inserted_items,
            "total_rows_processed": line_num - 1,
            "errors": errors[:20],
            "message": f"Successfully imported {inserted_items} items across {inserted_sales} daily records."
        })

    # ==========================================
    # Customer Online Storefront & Order Management
    # ==========================================

    VALID_ORDER_STATUSES = ("pending", "confirmed", "processing", "ready", "completed", "cancelled")
    VALID_PAYMENT_METHODS = ("cod", "upi")
    VALID_PAYMENT_STATUSES = ("PENDING", "PROCESSING", "PAID", "FAILED", "CANCELLED", "REFUNDED")

    def _normalize_indian_phone(self, raw_phone) -> str | None:
        """Validates and normalizes an Indian 10-digit mobile number."""
        if not isinstance(raw_phone, str):
            return None
        cleaned = re.sub(r"[\s\-()]+", "", raw_phone.strip())
        if cleaned.startswith("+91"):
            cleaned = cleaned[3:]
        elif cleaned.startswith("91") and len(cleaned) == 12:
            cleaned = cleaned[2:]
        elif cleaned.startswith("0") and len(cleaned) == 11:
            cleaned = cleaned[1:]
        if not re.match(r"^[6-9]\d{9}$", cleaned):
            return None
        return cleaned

    def _get_payment_config(self, conn=None) -> dict:
        """Returns safe public Razorpay gateway configuration (NEVER exposes secrets)."""
        cfg = self.payment_gateway.get_public_config()
        cfg["webhook_configured"] = self.payment_gateway.is_webhook_configured()
        return cfg

    def _build_razorpay_checkout_payload(self, order: dict) -> dict | None:
        if order.get("payment_method") != "upi" or not order.get("razorpay_order_id"):
            return None
        if not self.payment_gateway.is_configured():
            return None
        return {
            "key_id": self.payment_gateway.key_id,
            "razorpay_order_id": order["razorpay_order_id"],
            "amount": int(round(float(order["total_amount"]) * 100)),
            "currency": "INR",
            "name": "Quickstock",
            "description": f"Order {order['order_number']}",
            "order_number": order["order_number"],
            "prefill": {
                "name": order.get("customer_name") or "",
                "contact": order.get("customer_phone") or ""
            }
        }

    def get_store_payment_config(self, conn):
        """Public endpoint returning Razorpay gateway readiness & public Key ID only."""
        cfg = self.payment_gateway.get_public_config()
        return json_response({"success": True, **cfg})

    def get_payment_settings(self, conn, user: dict):
        if user.get("role") not in ("admin", "staff"):
            return error_response("Forbidden", 403)
        return json_response({"success": True, **self._get_payment_config(conn)})

    def update_payment_settings(self, conn, user: dict, body: dict):
        if user.get("role") != "admin":
            return error_response("Forbidden: Only store administrators can inspect or update payment settings.", 403)
        return error_response(
            "Razorpay credentials must be configured securely via backend environment variables "
            "(RAZORPAY_KEY_ID, RAZORPAY_KEY_SECRET, RAZORPAY_WEBHOOK_SECRET) and are never stored in browser-submitted settings.",
            400
        )

    def _serialize_order(self, conn, order_row, include_tracking_token: bool = False) -> dict:
        order = dict(order_row)
        if not include_tracking_token:
            order.pop("tracking_token", None)
        # Normalize any pre-migration status strings gracefully
        pm_status = order.get("payment_status")
        if pm_status in ("pay_on_delivery", "payment_pending", None, ""):
            if order.get("status") == "cancelled":
                order["payment_status"] = "CANCELLED"
            elif order.get("payment_method"):
                order["payment_status"] = "PENDING"
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT id, product_id, product_name, sku, quantity, unit_price, subtotal
            FROM customer_order_items
            WHERE order_id = ?
            ORDER BY id ASC
            """,
            (order["id"],)
        )
        order["items"] = [dict(r) for r in cursor.fetchall()]
        return order

    def _record_payment_event(
        self, conn, order_id: int | None, event_key: str, event_type: str,
        rzp_order_id: str | None, rzp_payment_id: str | None, status: str | None, payload: dict | None
    ) -> bool:
        """Inserts idempotent payment event row. Returns False if event_key already processed."""
        cursor = conn.cursor()
        try:
            cursor.execute(
                """
                INSERT INTO payment_events (
                    order_id, event_key, event_type, razorpay_order_id,
                    razorpay_payment_id, status, payload_json, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    order_id, event_key, event_type, rzp_order_id, rzp_payment_id,
                    status, json.dumps(payload or {}, default=str), datetime.now().isoformat()
                )
            )
            return True
        except sqlite3.IntegrityError:
            return False

    def _apply_verified_gateway_payment(self, conn, order_row, gw_payment: dict, event_source: str) -> tuple[dict, bool]:
        """
        Reconciles an internal UPI order against a verified Razorpay payment object.
        Must be called inside an active transaction. Never downgrades PAID/REFUNDED orders.
        Returns (updated_order_dict, changed_bool).
        """
        order_id = order_row["id"]
        expected_paise = int(round(float(order_row["total_amount"]) * 100))
        gw_amount = int(gw_payment.get("amount", 0) or 0)
        gw_currency = (gw_payment.get("currency") or "").upper()
        gw_order_id = gw_payment.get("order_id") or ""
        gw_payment_id = gw_payment.get("id") or ""
        gw_status = (gw_payment.get("status") or "").lower()

        if order_row["razorpay_order_id"] and gw_order_id and gw_order_id != order_row["razorpay_order_id"]:
            raise RazorpayGatewayError("Payment does not belong to this order.", 400)
        if gw_amount != expected_paise or gw_currency != "INR":
            raise RazorpayGatewayError("Payment amount or currency mismatch with order total.", 400)

        current_pm_status = (order_row["payment_status"] or "PENDING").upper()
        if current_pm_status in ("PAID", "REFUNDED"):
            return self._serialize_order(conn, order_row, include_tracking_token=False), False

        now_iso = datetime.now().isoformat()
        cursor = conn.cursor()

        if gw_status == "captured":
            new_order_status = "confirmed" if order_row["status"] == "pending" else order_row["status"]
            cursor.execute(
                """
                UPDATE customer_orders
                SET payment_status = 'PAID',
                    razorpay_payment_id = ?,
                    payment_failure_reason = NULL,
                    paid_at = COALESCE(paid_at, ?),
                    status = ?,
                    updated_at = ?
                WHERE id = ? AND COALESCE(payment_status, 'PENDING') NOT IN ('PAID', 'REFUNDED')
                """,
                (gw_payment_id, now_iso, new_order_status, now_iso, order_id)
            )
            self._record_payment_event(
                conn, order_id,
                event_key=f"paid:{gw_payment_id}",
                event_type=event_source,
                rzp_order_id=gw_order_id,
                rzp_payment_id=gw_payment_id,
                status="PAID",
                payload=gw_payment
            )
            cursor.execute("SELECT * FROM customer_orders WHERE id = ?", (order_id,))
            return self._serialize_order(conn, cursor.fetchone(), include_tracking_token=False), True

        if gw_status in ("authorized", "created"):
            if current_pm_status != "PROCESSING":
                cursor.execute(
                    """
                    UPDATE customer_orders
                    SET payment_status = 'PROCESSING',
                        razorpay_payment_id = COALESCE(?, razorpay_payment_id),
                        updated_at = ?
                    WHERE id = ? AND COALESCE(payment_status, 'PENDING') NOT IN ('PAID', 'REFUNDED', 'CANCELLED')
                    """,
                    (gw_payment_id or None, now_iso, order_id)
                )
            cursor.execute("SELECT * FROM customer_orders WHERE id = ?", (order_id,))
            return self._serialize_order(conn, cursor.fetchone(), include_tracking_token=False), True

        if gw_status == "failed":
            err_desc = gw_payment.get("error_description") or gw_payment.get("error_reason") or "Payment failed at UPI provider."
            cursor.execute(
                """
                UPDATE customer_orders
                SET payment_status = 'FAILED',
                    razorpay_payment_id = COALESCE(?, razorpay_payment_id),
                    payment_failure_reason = ?,
                    updated_at = ?
                WHERE id = ? AND COALESCE(payment_status, 'PENDING') NOT IN ('PAID', 'REFUNDED', 'CANCELLED')
                """,
                (gw_payment_id or None, str(err_desc)[:300], now_iso, order_id)
            )
            cursor.execute("SELECT * FROM customer_orders WHERE id = ?", (order_id,))
            return self._serialize_order(conn, cursor.fetchone(), include_tracking_token=False), True

        return self._serialize_order(conn, order_row, include_tracking_token=False), False

    def list_store_products(self, conn, params: dict):
        """Public catalog: returns only in-stock shop products with safe public fields."""
        cursor = conn.cursor()
        query = """
            SELECT p.id, p.sku, p.name, p.category_id, c.name AS category_name,
                   p.description, p.selling_price, p.current_stock, p.expiry_date,
                   (CASE
                        WHEN p.current_stock <= p.min_stock THEN 'Low Stock'
                        ELSE 'In Stock'
                    END) AS stock_status
            FROM products p
            LEFT JOIN categories c ON p.category_id = c.id
            WHERE p.current_stock > 0
        """
        bindings = []

        if params.get("category_id"):
            try:
                cat_id = int(params["category_id"])
                query += " AND p.category_id = ?"
                bindings.append(cat_id)
            except (TypeError, ValueError):
                return error_response("Invalid category filter", 400)

        if params.get("search"):
            term = f"%{params['search'].strip()}%"
            query += " AND (p.name LIKE ? OR p.sku LIKE ? OR p.description LIKE ?)"
            bindings.extend([term, term, term])

        sort_by = params.get("sort", "name")
        order = "DESC" if params.get("order", "asc").lower() == "desc" else "ASC"
        if sort_by in ("price", "selling_price"):
            query += f" ORDER BY p.selling_price {order}, p.name ASC"
        else:
            query += f" ORDER BY p.name {order}"

        cursor.execute(query, bindings)
        rows = [dict(r) for r in cursor.fetchall()]
        return json_response({"products": rows, "count": len(rows), "success": True})

    def list_store_categories(self, conn):
        """Public categories that currently have at least one available product."""
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT c.id, c.name, c.description, COUNT(p.id) AS available_products
            FROM categories c
            JOIN products p ON p.category_id = c.id AND p.current_stock > 0
            GROUP BY c.id
            ORDER BY c.name ASC
            """
        )
        return json_response({"categories": [dict(r) for r in cursor.fetchall()], "success": True})

    # ==========================================
    # Customer Account & Profile Controllers
    # ==========================================

    def _serialize_customer_profile(self, user: dict) -> dict:
        return {
            "id": user["id"],
            "email": user["email"],
            "full_name": user["full_name"],
            "role": user["role"],
            "phone": user.get("phone") or "",
            "delivery_street": user.get("delivery_street") or "",
            "delivery_city": user.get("delivery_city") or "",
            "delivery_state": user.get("delivery_state") or "",
            "delivery_pin_code": user.get("delivery_pin_code") or "",
            "created_at": user.get("created_at") or ""
        }

    def customer_register(self, conn, body: dict, headers: dict = None):
        if not isinstance(body, dict):
            return error_response("Invalid registration payload.", 400)

        ip = self._get_client_ip(headers or {})
        reg_key = f"cust_reg:{ip}"
        if self._is_rate_limited(reg_key, max_attempts=15, window_sec=60):
            return error_response("Too many registration attempts. Please wait a minute and try again.", 429)
        self._record_rate_limit_hit(reg_key, window_sec=60)

        raw_name = body.get("full_name")
        if not isinstance(raw_name, str) or len(raw_name.strip()) < 2 or len(raw_name.strip()) > 100:
            return error_response("Please enter your full name (2 to 100 characters).", 400)
        full_name = raw_name.strip()

        raw_email = body.get("email")
        email = raw_email.strip().lower() if isinstance(raw_email, str) else ""
        if not email or len(email) > 150 or not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
            return error_response("Please enter a valid email address.", 400)

        password = body.get("password") or ""
        if not isinstance(password, str) or len(password) < 6:
            return error_response("Password must be at least 6 characters.", 400)

        raw_phone = (body.get("phone") or "").strip() if isinstance(body.get("phone"), str) else ""
        phone = None
        if raw_phone:
            phone = self._normalize_indian_phone(raw_phone)
            if not phone:
                return error_response("Please enter a valid 10-digit Indian mobile number (starting with 6-9).", 400)

        addr, addr_err = self._validate_optional_profile_address(body)
        if addr_err:
            return error_response(addr_err, 400)

        cursor = conn.cursor()
        cursor.execute("SELECT id FROM users WHERE LOWER(email) = ?", (email,))
        existing_user = cursor.fetchone()

        email_prefix = re.sub(r"[^a-z0-9]", "", email.split("@")[0])[:16] or "shopper"
        username = f"cust_{email_prefix}_{secrets.token_hex(3)}"

        # When an OTP delivery provider is configured, require single-use OTP verification before activating account
        if self.otp_service.is_configured():
            preferred_ch = (body.get("channel") or "").strip().lower() or None
            if preferred_ch == "sms" and phone and self.otp_service.is_sms_configured():
                channel = "sms"
                recipient = phone
            elif self.otp_service.is_email_configured():
                channel = "email"
                recipient = email
            elif phone and self.otp_service.is_sms_configured():
                channel = "sms"
                recipient = phone
            else:
                return error_response(
                    "Provide a contact matching a configured OTP channel (email or Indian mobile number).",
                    400
                )

            pwd_hash, salt_hex = hash_password(password)
            pending_payload = {
                "username": username,
                "email": email,
                "password_hash": pwd_hash,
                "salt": salt_hex,
                "full_name": full_name,
                "phone": phone,
                "delivery_street": addr["delivery_street"],
                "delivery_city": addr["delivery_city"],
                "delivery_state": addr["delivery_state"],
                "delivery_pin_code": addr["delivery_pin_code"],
            }
            try:
                chal = self._create_and_send_otp_challenge(
                    conn,
                    purpose="customer_register",
                    portal="customer",
                    channel=channel,
                    recipient=recipient,
                    user_id=None,
                    purpose_label="Account Registration",
                    ip=ip,
                    pending_payload=None if existing_user else pending_payload,
                    is_dummy=bool(existing_user),
                )
                return json_response({
                    "success": True,
                    "otp_required": True,
                    **chal,
                    "message": "If this email is eligible for registration, a 6-digit verification code has been sent."
                }, 202)
            except OtpDeliveryError as otp_err:
                return error_response(otp_err.message, otp_err.status_code)

        if existing_user:
            return error_response("An account with this email already exists. Please sign in instead.", 400)

        try:
            create_user(
                conn,
                username=username,
                email=email,
                password=password,
                full_name=full_name,
                role="customer",
                phone=phone,
                delivery_street=addr["delivery_street"],
                delivery_city=addr["delivery_city"],
                delivery_state=addr["delivery_state"],
                delivery_pin_code=addr["delivery_pin_code"],
            )
            login_res = login_user(conn, email, password)
            return json_response({
                "success": True,
                "token": login_res["token"],
                "expires_at": login_res["expires_at"],
                "customer": self._serialize_customer_profile(login_res["user"]),
                "message": "Customer account created! Welcome to Quickstock."
            }, 201)
        except ValueError as e:
            return error_response(str(e), 400)

    def customer_login(self, conn, body: dict, headers: dict = None):
        if not isinstance(body, dict):
            return error_response("Invalid login payload.", 400)

        ident = (body.get("email") or body.get("username") or "").strip()
        password = body.get("password") or ""
        if not ident or not password:
            return error_response("Email and password are required.", 400)

        ip = self._get_client_ip(headers or {})
        rate_key = f"cust_login:{ip}:{ident.lower()}"
        if self._is_rate_limited(rate_key, max_attempts=8, window_sec=60):
            return error_response("Too many failed sign-in attempts. Please wait a minute and try again.", 429)

        try:
            user_info = verify_user_credentials(conn, ident, password)
            if user_info.get("role") != "customer":
                self._record_rate_limit_hit(rate_key, window_sec=60)
                return error_response(
                    "This account belongs to Shop Owner / Staff. Please sign in at the Owner / Staff Portal.",
                    403
                )
            self._clear_rate_limit(rate_key)
            if self.otp_service.is_configured():
                preferred_ch = (body.get("channel") or "").strip().lower() or None
                channel, target = self._resolve_user_otp_target(user_info, preferred_ch)
                if not channel or not target:
                    return error_response(
                        "Cannot send OTP because your customer profile lacks a contact matching the configured OTP provider.",
                        400
                    )
                chal = self._create_and_send_otp_challenge(
                    conn,
                    purpose="customer_login",
                    portal="customer",
                    channel=channel,
                    recipient=target,
                    user_id=user_info["id"],
                    purpose_label="Customer Sign In",
                    ip=ip
                )
                return json_response({
                    "success": True,
                    "otp_required": True,
                    **chal,
                    "message": f"Enter the 6-digit verification code sent via {channel.upper()}."
                })

            res = create_session_for_user(conn, user_info["id"])
            return json_response({
                "success": True,
                "token": res["token"],
                "expires_at": res["expires_at"],
                "customer": self._serialize_customer_profile(res["user"]),
                "message": f"Welcome back, {res['user']['full_name']}!"
            })
        except OtpDeliveryError as otp_err:
            return error_response(otp_err.message, otp_err.status_code)
        except ValueError:
            self._record_rate_limit_hit(rate_key, window_sec=60)
            return error_response("Invalid email or password.", 401)

    def _validate_optional_profile_address(self, body: dict) -> tuple[dict | None, str | None]:
        def _clean(key):
            val = body.get(key)
            return val.strip() if isinstance(val, str) else ""

        street = _clean("delivery_street")
        city = _clean("delivery_city")
        state = _clean("delivery_state")
        pin = _clean("delivery_pin_code")

        if street and (len(street) < 5 or len(street) > 200):
            return None, "Delivery street / locality must be 5 to 200 characters."
        if city and (len(city) < 2 or len(city) > 80):
            return None, "City must be 2 to 80 characters."
        if state and (len(state) < 2 or len(state) > 80):
            return None, "State must be 2 to 80 characters."
        if pin and not re.match(r"^[1-9]\d{5}$", pin):
            return None, "PIN code must be a valid 6-digit Indian PIN code (e.g. 400001)."

        return {
            "delivery_street": street or None,
            "delivery_city": city or None,
            "delivery_state": state or None,
            "delivery_pin_code": pin or None,
        }, None

    def get_customer_profile(self, conn, current_user: dict | None):
        if not current_user:
            return error_response("Customer sign-in required.", 401)
        if current_user.get("role") != "customer":
            return error_response("Forbidden: Customer account required.", 403)
        return json_response({"success": True, "profile": self._serialize_customer_profile(current_user)})

    def update_customer_profile(self, conn, current_user: dict | None, body: dict):
        if not current_user:
            return error_response("Customer sign-in required.", 401)
        if current_user.get("role") != "customer":
            return error_response("Forbidden: Customer account required.", 403)
        if not isinstance(body, dict):
            return error_response("Invalid profile update payload.", 400)

        raw_name = body.get("full_name")
        if not isinstance(raw_name, str) or len(raw_name.strip()) < 2 or len(raw_name.strip()) > 100:
            return error_response("Full name must be 2 to 100 characters.", 400)
        full_name = raw_name.strip()

        raw_phone = body.get("phone")
        phone_str = raw_phone.strip() if isinstance(raw_phone, str) else ""
        phone = None
        if phone_str:
            phone = self._normalize_indian_phone(phone_str)
            if not phone:
                return error_response("Please enter a valid 10-digit Indian mobile number (starting with 6-9).", 400)

        addr, addr_err = self._validate_optional_profile_address(body)
        if addr_err:
            return error_response(addr_err, 400)

        cursor = conn.cursor()
        cursor.execute(
            """
            UPDATE users
            SET full_name = ?, phone = ?, delivery_street = ?, delivery_city = ?, delivery_state = ?, delivery_pin_code = ?
            WHERE id = ? AND role = 'customer'
            """,
            (
                full_name, phone,
                addr["delivery_street"], addr["delivery_city"], addr["delivery_state"], addr["delivery_pin_code"],
                current_user["id"]
            )
        )
        conn.commit()
        cursor.execute(
            """
            SELECT id, username, email, full_name, role, phone, delivery_street, delivery_city, delivery_state, delivery_pin_code, created_at
            FROM users WHERE id = ?
            """,
            (current_user["id"],)
        )
        row = cursor.fetchone()
        updated = {
            "id": row["id"], "username": row["username"], "email": row["email"],
            "full_name": row["full_name"], "role": row["role"],
            "phone": row["phone"] or "", "delivery_street": row["delivery_street"] or "",
            "delivery_city": row["delivery_city"] or "", "delivery_state": row["delivery_state"] or "",
            "delivery_pin_code": row["delivery_pin_code"] or "", "created_at": row["created_at"]
        }
        return json_response({
            "success": True,
            "profile": self._serialize_customer_profile(updated),
            "message": "Profile updated successfully."
        })

    def list_my_customer_orders(self, conn, current_user: dict | None):
        if not current_user:
            return error_response("Customer sign-in required to view account order history.", 401)
        if current_user.get("role") != "customer":
            return error_response("Forbidden: Customer account required.", 403)

        cursor = conn.cursor()
        cursor.execute(
            "SELECT * FROM customer_orders WHERE customer_user_id = ? ORDER BY id DESC LIMIT 100",
            (current_user["id"],)
        )
        rows = cursor.fetchall()
        orders = []
        for row in rows:
            pm_status = (row["payment_status"] or "PENDING").upper()
            if (
                row["payment_method"] == "upi"
                and pm_status in ("PENDING", "PROCESSING", "FAILED")
                and row["razorpay_order_id"]
                and row["status"] != "cancelled"
                and self.payment_gateway.is_configured()
            ):
                try:
                    payments = self.payment_gateway.fetch_order_payments(row["razorpay_order_id"])
                    best = self._pick_authoritative_payment(payments)
                    if best:
                        if not conn.in_transaction:
                            conn.execute("BEGIN IMMEDIATE")
                        cur = conn.cursor()
                        cur.execute("SELECT * FROM customer_orders WHERE id = ?", (row["id"],))
                        fresh = cur.fetchone()
                        self._apply_verified_gateway_payment(conn, fresh, best, event_source="auto_my_orders_sync")
                        conn.commit()
                        cur.execute("SELECT * FROM customer_orders WHERE id = ?", (row["id"],))
                        row = cur.fetchone()
                except RazorpayGatewayError:
                    if conn.in_transaction:
                        conn.rollback()
                except Exception:
                    if conn.in_transaction:
                        conn.rollback()
            orders.append(self._serialize_order(conn, row, include_tracking_token=True))

        return json_response({
            "success": True,
            "orders": orders,
            "payment_info": self._get_payment_config(conn)
        })

    def claim_guest_order(self, conn, current_user: dict | None, body: dict):
        """Associates an unclaimed guest order to a signed-in customer ONLY after cryptographic tracking_token verification."""
        if not current_user:
            return error_response("Customer sign-in required.", 401)
        if current_user.get("role") != "customer":
            return error_response("Forbidden: Customer account required.", 403)
        if not isinstance(body, dict):
            return error_response("Invalid claim payload.", 400)

        order_number = (body.get("order_number") or "").strip()
        tracking_token = (body.get("tracking_token") or body.get("token") or "").strip()
        if not order_number or not tracking_token:
            return error_response("Order number and tracking code are required to link a guest order.", 400)

        cursor = conn.cursor()
        try:
            if not conn.in_transaction:
                conn.execute("BEGIN IMMEDIATE")
            cursor.execute("SELECT * FROM customer_orders WHERE order_number = ?", (order_number,))
            row = cursor.fetchone()
            if not row or not secrets.compare_digest(row["tracking_token"], tracking_token):
                conn.rollback()
                return error_response("Order not found or invalid tracking code.", 404)

            existing_owner = row["customer_user_id"] if "customer_user_id" in row.keys() else None
            if existing_owner is not None:
                if existing_owner == current_user["id"]:
                    order_data = self._serialize_order(conn, row, include_tracking_token=True)
                    conn.rollback()
                    return json_response({
                        "success": True,
                        "already_claimed": True,
                        "order": order_data,
                        "message": f"Order {order_number} is already in your order history."
                    })
                conn.rollback()
                return error_response("This order is already linked to another customer account.", 403)

            now_iso = datetime.now().isoformat()
            cursor.execute(
                """
                UPDATE customer_orders
                SET customer_user_id = ?, updated_at = ?
                WHERE id = ? AND customer_user_id IS NULL
                """,
                (current_user["id"], now_iso, row["id"])
            )
            if cursor.rowcount != 1:
                conn.rollback()
                return error_response("Could not claim order due to a concurrent update.", 409)
            conn.commit()
            cursor.execute("SELECT * FROM customer_orders WHERE id = ?", (row["id"],))
            updated = self._serialize_order(conn, cursor.fetchone(), include_tracking_token=True)
            return json_response({
                "success": True,
                "order": updated,
                "message": f"Guest order {order_number} has been linked to your account!"
            })
        except Exception as e:
            if conn.in_transaction:
                conn.rollback()
            return error_response(f"Failed to link guest order: {str(e)}", 500)

    def place_customer_order(self, conn, body: dict, current_user: dict = None):
        """
        Validates customer checkout input, checks stock atomically under BEGIN IMMEDIATE,
        prevents duplicate submissions via idempotency_key, deducts inventory once,
        records 'sale' inventory_transactions, and refreshes stock alerts.
        """
        if not isinstance(body, dict):
            return error_response("Invalid order payload", 400)

        raw_name = body.get("customer_name")
        if not isinstance(raw_name, str) or len(raw_name.strip()) < 2 or len(raw_name.strip()) > 100:
            return error_response("Please enter your full name (2 to 100 characters).", 400)
        customer_name = raw_name.strip()

        customer_phone = self._normalize_indian_phone(body.get("customer_phone"))
        if not customer_phone:
            return error_response("Please enter a valid 10-digit Indian mobile number (starting with 6-9).", 400)

        raw_street = body.get("delivery_street")
        if not isinstance(raw_street, str) or len(raw_street.strip()) < 5 or len(raw_street.strip()) > 200:
            return error_response("Please enter your street / house no. and locality (5 to 200 characters).", 400)
        delivery_street = raw_street.strip()

        raw_city = body.get("delivery_city")
        if not isinstance(raw_city, str) or len(raw_city.strip()) < 2 or len(raw_city.strip()) > 80:
            return error_response("Please enter a valid city (2 to 80 characters).", 400)
        delivery_city = raw_city.strip()

        raw_state = body.get("delivery_state")
        if not isinstance(raw_state, str) or len(raw_state.strip()) < 2 or len(raw_state.strip()) > 80:
            return error_response("Please enter a valid state (2 to 80 characters).", 400)
        delivery_state = raw_state.strip()

        raw_pin = body.get("delivery_pin_code")
        if not isinstance(raw_pin, str) or not re.match(r"^[1-9]\d{5}$", raw_pin.strip()):
            return error_response("Please enter a valid 6-digit Indian PIN code (e.g. 400001).", 400)
        delivery_pin_code = raw_pin.strip()

        raw_pay = body.get("payment_method")
        payment_method = raw_pay.strip().lower() if isinstance(raw_pay, str) else ""
        if payment_method not in self.VALID_PAYMENT_METHODS:
            return error_response("Please select a payment method: Cash on Delivery (COD) or UPI.", 400)
        if payment_method == "upi" and not self.payment_gateway.is_configured():
            return error_response(
                "UPI payment gateway is not configured on the server (missing Razorpay credentials). "
                "Please choose Cash on Delivery (COD) or configure RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET.",
                503
            )
        payment_status = "PENDING"

        raw_notes = body.get("notes", "")
        if raw_notes is None:
            raw_notes = ""
        if not isinstance(raw_notes, str) or len(raw_notes.strip()) > 500:
            return error_response("Order notes must be 500 characters or fewer.", 400)
        notes = raw_notes.strip()

        raw_idem = body.get("idempotency_key")
        idempotency_key = None
        if raw_idem is not None:
            if not isinstance(raw_idem, str) or not raw_idem.strip() or len(raw_idem.strip()) > 120:
                return error_response("Invalid idempotency key.", 400)
            idempotency_key = raw_idem.strip()

        raw_items = body.get("items")
        if not isinstance(raw_items, list) or len(raw_items) == 0:
            return error_response("Your cart is empty. Add at least one product before ordering.", 400)

        # Aggregate quantities by product_id to prevent duplicate-line stock bypass
        aggregated_qty = {}
        for item in raw_items:
            if not isinstance(item, dict):
                return error_response("Invalid cart item entry.", 400)
            raw_pid = item.get("product_id")
            raw_qty = item.get("quantity")
            if isinstance(raw_pid, bool) or isinstance(raw_qty, bool):
                return error_response("Invalid product or quantity.", 400)
            try:
                pid = int(raw_pid)
                qty = int(raw_qty)
            except (TypeError, ValueError):
                return error_response("Product ID and quantity must be valid integers.", 400)
            if pid <= 0 or qty <= 0:
                return error_response("Product quantity must be at least 1.", 400)
            aggregated_qty[pid] = aggregated_qty.get(pid, 0) + qty

        customer_user_id = (
            current_user["id"]
            if current_user and current_user.get("role") == "customer"
            else None
        )
        save_to_profile = bool(body.get("save_to_profile")) and customer_user_id is not None

        now = datetime.now()
        now_iso = now.isoformat()
        date_str = now.strftime("%Y-%m-%d")
        order_number = f"ORD-{now.strftime('%Y%m%d%H%M%S')}-{secrets.token_hex(2).upper()}"
        tracking_token = secrets.token_hex(16)

        cursor = conn.cursor()
        try:
            if not conn.in_transaction:
                conn.execute("BEGIN IMMEDIATE")

            # Duplicate-submission guard
            if idempotency_key:
                cursor.execute("SELECT * FROM customer_orders WHERE idempotency_key = ?", (idempotency_key,))
                existing = cursor.fetchone()
                if existing:
                    existing_owner = existing["customer_user_id"] if "customer_user_id" in existing.keys() else None
                    if existing_owner is not None and (not current_user or current_user.get("id") != existing_owner):
                        conn.rollback()
                        return error_response("Order key conflict. Please retry checkout.", 409)
                    order_data = self._serialize_order(conn, existing, include_tracking_token=True)
                    payment_info = self._get_payment_config(conn) if order_data.get("payment_method") == "upi" else None
                    razorpay_payload = self._build_razorpay_checkout_payload(order_data)
                    conn.rollback()
                    return json_response({
                        "success": True,
                        "duplicate_prevented": True,
                        "order": order_data,
                        "payment_info": payment_info,
                        "razorpay": razorpay_payload,
                        "message": f"Order {order_data['order_number']} was already submitted."
                    }, 200)

            validated_items = []
            subtotal_amount = 0.0

            for pid in sorted(aggregated_qty.keys()):
                qty = aggregated_qty[pid]
                cursor.execute(
                    "SELECT id, sku, name, selling_price, current_stock FROM products WHERE id = ?",
                    (pid,)
                )
                prod = cursor.fetchone()
                if not prod:
                    conn.rollback()
                    return error_response(f"Product ID {pid} is no longer available.", 404)
                if prod["current_stock"] <= 0:
                    conn.rollback()
                    return error_response(f"'{prod['name']}' is currently out of stock.", 400)
                if prod["current_stock"] < qty:
                    conn.rollback()
                    return error_response(
                        f"Insufficient stock for '{prod['name']}'. Requested: {qty}, Available: {prod['current_stock']}.",
                        400
                    )

                unit_price = round(float(prod["selling_price"]), 2)
                line_subtotal = round(qty * unit_price, 2)
                subtotal_amount = round(subtotal_amount + line_subtotal, 2)

                validated_items.append({
                    "product_id": pid,
                    "product_name": prod["name"],
                    "sku": prod["sku"],
                    "quantity": qty,
                    "unit_price": unit_price,
                    "subtotal": line_subtotal,
                    "previous_stock": prod["current_stock"]
                })

            total_amount = round(subtotal_amount, 2)
            razorpay_order_id = None

            if payment_method == "upi":
                rzp_order = self.payment_gateway.create_order(
                    amount_inr=total_amount,
                    receipt=order_number,
                    notes={"order_number": order_number, "customer_name": customer_name}
                )
                razorpay_order_id = rzp_order.get("id")
                if not razorpay_order_id:
                    conn.rollback()
                    return error_response("Payment gateway did not return an order ID. Please try again.", 502)

            cursor.execute(
                """
                INSERT INTO customer_orders (
                    order_number, tracking_token, idempotency_key, customer_user_id,
                    customer_name, customer_phone, delivery_street, delivery_city, delivery_state, delivery_pin_code,
                    payment_method, payment_status, razorpay_order_id, notes,
                    status, subtotal_amount, total_amount, stock_deducted,
                    order_date, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?, 1, ?, ?, ?)
                """,
                (
                    order_number, tracking_token, idempotency_key, customer_user_id,
                    customer_name, customer_phone, delivery_street, delivery_city, delivery_state, delivery_pin_code,
                    payment_method, payment_status, razorpay_order_id, notes,
                    subtotal_amount, total_amount, date_str, now_iso, now_iso
                )
            )
            order_id = cursor.lastrowid

            if save_to_profile:
                cursor.execute(
                    """
                    UPDATE users
                    SET full_name = ?, phone = ?, delivery_street = ?, delivery_city = ?, delivery_state = ?, delivery_pin_code = ?
                    WHERE id = ? AND role = 'customer'
                    """,
                    (customer_name, customer_phone, delivery_street, delivery_city, delivery_state, delivery_pin_code, customer_user_id)
                )

            for item in validated_items:
                # Guarded atomic stock decrement
                cursor.execute(
                    """
                    UPDATE products
                    SET current_stock = current_stock - ?, updated_at = ?
                    WHERE id = ? AND current_stock >= ?
                    """,
                    (item["quantity"], now_iso, item["product_id"], item["quantity"])
                )
                if cursor.rowcount != 1:
                    conn.rollback()
                    return error_response(
                        f"Stock changed for '{item['product_name']}' while placing your order. Please review your cart.",
                        409
                    )

                new_stock = item["previous_stock"] - item["quantity"]

                cursor.execute(
                    """
                    INSERT INTO customer_order_items (
                        order_id, product_id, product_name, sku, quantity, unit_price, subtotal
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        order_id, item["product_id"], item["product_name"], item["sku"],
                        item["quantity"], item["unit_price"], item["subtotal"]
                    )
                )

                cursor.execute(
                    """
                    INSERT INTO inventory_transactions (
                        product_id, user_id, transaction_type, quantity_change,
                        previous_stock, new_stock, reference_id, notes, timestamp
                    )
                    VALUES (?, NULL, 'sale', ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        item["product_id"], -item["quantity"], item["previous_stock"],
                        new_stock, order_number,
                        f"Online order {order_number} placed by {customer_name}", now_iso
                    )
                )

            if payment_method == "upi":
                self._record_payment_event(
                    conn, order_id,
                    event_key=f"order_created:{razorpay_order_id}",
                    event_type="razorpay_order_created",
                    rzp_order_id=razorpay_order_id,
                    rzp_payment_id=None,
                    status="PENDING",
                    payload={"order_number": order_number, "amount_inr": total_amount}
                )

            conn.commit()
            scan_and_generate_alerts(conn)

            cursor.execute("SELECT * FROM customer_orders WHERE id = ?", (order_id,))
            created_order = self._serialize_order(conn, cursor.fetchone(), include_tracking_token=True)
            payment_info = self._get_payment_config(conn) if created_order.get("payment_method") == "upi" else None
            razorpay_payload = self._build_razorpay_checkout_payload(created_order)
            updated_profile = None
            if save_to_profile and customer_user_id is not None:
                cursor.execute(
                    """
                    SELECT id, username, email, full_name, role, phone, delivery_street, delivery_city, delivery_state, delivery_pin_code, created_at
                    FROM users WHERE id = ?
                    """,
                    (customer_user_id,)
                )
                prow = cursor.fetchone()
                if prow:
                    updated_profile = self._serialize_customer_profile({
                        "id": prow["id"], "username": prow["username"], "email": prow["email"],
                        "full_name": prow["full_name"], "role": prow["role"],
                        "phone": prow["phone"] or "", "delivery_street": prow["delivery_street"] or "",
                        "delivery_city": prow["delivery_city"] or "", "delivery_state": prow["delivery_state"] or "",
                        "delivery_pin_code": prow["delivery_pin_code"] or "", "created_at": prow["created_at"]
                    })

            return json_response({
                "success": True,
                "order": created_order,
                "payment_info": payment_info,
                "razorpay": razorpay_payload,
                "profile": updated_profile,
                "message": (
                    f"Order {order_number} created. Complete UPI payment via Razorpay to confirm."
                    if payment_method == "upi"
                    else f"Order {order_number} placed successfully!"
                )
            }, 201)
        except RazorpayGatewayError as gw_err:
            conn.rollback()
            return error_response(gw_err.message, gw_err.status_code)
        except sqlite3.IntegrityError:
            conn.rollback()
            if idempotency_key:
                cursor.execute("SELECT * FROM customer_orders WHERE idempotency_key = ?", (idempotency_key,))
                existing = cursor.fetchone()
                if existing:
                    order_data = self._serialize_order(conn, existing, include_tracking_token=True)
                    payment_info = self._get_payment_config(conn) if order_data.get("payment_method") == "upi" else None
                    razorpay_payload = self._build_razorpay_checkout_payload(order_data)
                    return json_response({
                        "success": True,
                        "duplicate_prevented": True,
                        "order": order_data,
                        "payment_info": payment_info,
                        "razorpay": razorpay_payload,
                        "message": f"Order {existing['order_number']} was already submitted."
                    }, 200)
            return error_response("Order could not be placed due to a conflict. Please try again.", 409)
        except Exception as e:
            conn.rollback()
            return error_response(f"Order placement failed: {str(e)}", 500)

    def _authorize_order_token(self, conn, order_number: str, body: dict, params: dict, current_user: dict = None):
        token = ((body or {}).get("token") or (params or {}).get("token") or "").strip()
        if not order_number:
            return None, error_response("Order number is required.", 400)
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM customer_orders WHERE order_number = ?", (order_number.strip(),))
        row = cursor.fetchone()
        if not row:
            return None, error_response("Order not found or invalid tracking code.", 404)

        owner_id = row["customer_user_id"] if "customer_user_id" in row.keys() else None
        if owner_id is not None:
            if current_user is not None:
                if current_user.get("role") == "customer" and current_user.get("id") == owner_id:
                    return row, None
                return None, error_response("Forbidden: You do not have permission to access another customer's order.", 403)
            # Signed-out fallback only with exact cryptographic tracking_token
            if token and secrets.compare_digest(row["tracking_token"], token):
                return row, None
            return None, error_response("Sign in to your customer account or provide a valid tracking code.", 401 if not token else 404)

        # Guest order (customer_user_id IS NULL): strictly require matching tracking_token
        if not token:
            return None, error_response("Order number and tracking code are required.", 400)
        if not secrets.compare_digest(row["tracking_token"], token):
            return None, error_response("Order not found or invalid tracking code.", 404)
        return row, None

    def get_customer_order_status(self, conn, order_number: str, params: dict, current_user: dict = None):
        """Returns a single order's status and summary when authorized by customer ownership or tracking_token."""
        row, err = self._authorize_order_token(conn, order_number, {}, params, current_user)
        if err:
            return err

        # Auto-reconcile pending/processing UPI orders with Razorpay on refresh if configured
        pm_status = (row["payment_status"] or "PENDING").upper()
        if (
            row["payment_method"] == "upi"
            and pm_status in ("PENDING", "PROCESSING", "FAILED")
            and row["razorpay_order_id"]
            and row["status"] != "cancelled"
            and self.payment_gateway.is_configured()
        ):
            try:
                payments = self.payment_gateway.fetch_order_payments(row["razorpay_order_id"])
                best = self._pick_authoritative_payment(payments)
                if best:
                    if not conn.in_transaction:
                        conn.execute("BEGIN IMMEDIATE")
                    cur = conn.cursor()
                    cur.execute("SELECT * FROM customer_orders WHERE id = ?", (row["id"],))
                    fresh = cur.fetchone()
                    self._apply_verified_gateway_payment(conn, fresh, best, event_source="auto_status_sync")
                    conn.commit()
                    cur.execute("SELECT * FROM customer_orders WHERE id = ?", (row["id"],))
                    row = cur.fetchone()
            except RazorpayGatewayError:
                if conn.in_transaction:
                    conn.rollback()
            except Exception:
                if conn.in_transaction:
                    conn.rollback()

        order = self._serialize_order(conn, row, include_tracking_token=False)
        payment_info = self._get_payment_config(conn) if order.get("payment_method") == "upi" else None
        razorpay_payload = (
            self._build_razorpay_checkout_payload(order)
            if order.get("payment_method") == "upi" and order.get("payment_status") in ("PENDING", "FAILED")
            else None
        )
        return json_response({
            "success": True,
            "order": order,
            "payment_info": payment_info,
            "razorpay": razorpay_payload
        })

    def _pick_authoritative_payment(self, payments: list[dict]) -> dict | None:
        if not payments:
            return None
        priority = {"captured": 4, "authorized": 3, "created": 2, "failed": 1}
        ranked = sorted(
            payments,
            key=lambda p: (priority.get((p.get("status") or "").lower(), 0), int(p.get("created_at") or 0)),
            reverse=True
        )
        return ranked[0] if ranked else None

    def verify_customer_upi_payment(self, conn, order_number: str, body: dict, params: dict, current_user: dict = None):
        """Server-side Razorpay signature + gateway payment verification (idempotent)."""
        row, err = self._authorize_order_token(conn, order_number, body, params, current_user)
        if err:
            return err

        if (row["payment_method"] or "") != "upi":
            return error_response("Only UPI orders require Razorpay payment verification.", 400)
        if row["status"] == "cancelled" or (row["payment_status"] or "").upper() == "CANCELLED":
            return error_response("This order has been cancelled and cannot be paid.", 400)

        current_pm = (row["payment_status"] or "PENDING").upper()
        if current_pm == "PAID":
            order_data = self._serialize_order(conn, row, include_tracking_token=False)
            return json_response({
                "success": True,
                "already_paid": True,
                "order": order_data,
                "message": f"Payment for order {order_data['order_number']} is already verified as PAID."
            })

        rzp_order_id = (body.get("razorpay_order_id") or "").strip()
        rzp_payment_id = (body.get("razorpay_payment_id") or "").strip()
        rzp_signature = (body.get("razorpay_signature") or "").strip()
        if not rzp_order_id or not rzp_payment_id or not rzp_signature:
            return error_response("Missing Razorpay payment verification fields.", 400)

        if row["razorpay_order_id"] and rzp_order_id != row["razorpay_order_id"]:
            return error_response("Payment order ID does not match this Quickstock order.", 400)

        if not self.payment_gateway.is_configured():
            return error_response("Razorpay gateway credentials are missing on the server.", 503)

        try:
            sig_ok = self.payment_gateway.verify_payment_signature(rzp_order_id, rzp_payment_id, rzp_signature)
        except RazorpayGatewayError:
            sig_ok = False
        if not sig_ok:
            return error_response(
                "Payment verification failed: invalid payment signature. Order was not marked paid.",
                400
            )

        try:
            gw_payment = self.payment_gateway.fetch_payment(rzp_payment_id)
            if not conn.in_transaction:
                conn.execute("BEGIN IMMEDIATE")
            cur = conn.cursor()
            cur.execute("SELECT * FROM customer_orders WHERE id = ?", (row["id"],))
            fresh = cur.fetchone()
            updated_order, _ = self._apply_verified_gateway_payment(
                conn, fresh, gw_payment, event_source="checkout_verify"
            )
            conn.commit()
        except RazorpayGatewayError as gw_err:
            if conn.in_transaction:
                conn.rollback()
            return error_response(gw_err.message, gw_err.status_code)
        except Exception as e:
            if conn.in_transaction:
                conn.rollback()
            return error_response(f"Failed to verify payment: {str(e)}", 500)

        pm = updated_order.get("payment_status")
        msg = (
            f"UPI payment confirmed for order {updated_order['order_number']}."
            if pm == "PAID"
            else (
                "Payment is still processing with your UPI bank/app. Refresh shortly or check My Orders."
                if pm == "PROCESSING"
                else f"Payment status is {pm}."
            )
        )
        return json_response({"success": True, "order": updated_order, "message": msg})

    def record_customer_payment_failed(self, conn, order_number: str, body: dict, params: dict, current_user: dict = None):
        """Records a gateway checkout failure or user dismissal safely without downgrading PAID orders."""
        row, err = self._authorize_order_token(conn, order_number, body, params, current_user)
        if err:
            return err
        if (row["payment_method"] or "") != "upi":
            return error_response("Not a UPI order.", 400)

        reason = (body.get("reason") or body.get("error_description") or "Payment failed or was cancelled during checkout.").strip()
        rzp_payment_id = (body.get("razorpay_payment_id") or "").strip() or None
        action = (body.get("action") or "failed").strip().lower()

        try:
            if not conn.in_transaction:
                conn.execute("BEGIN IMMEDIATE")
            cur = conn.cursor()
            cur.execute("SELECT * FROM customer_orders WHERE id = ?", (row["id"],))
            fresh = cur.fetchone()
            current_pm = (fresh["payment_status"] or "PENDING").upper()
            if current_pm in ("PAID", "REFUNDED", "CANCELLED"):
                order_data = self._serialize_order(conn, fresh, include_tracking_token=False)
                conn.rollback()
                return json_response({"success": True, "order": order_data, "unchanged": True})

            new_pm_status = "PENDING" if action == "dismissed" and current_pm == "PENDING" else "FAILED"
            now_iso = datetime.now().isoformat()
            cur.execute(
                """
                UPDATE customer_orders
                SET payment_status = ?,
                    razorpay_payment_id = COALESCE(?, razorpay_payment_id),
                    payment_failure_reason = ?,
                    updated_at = ?
                WHERE id = ? AND COALESCE(payment_status, 'PENDING') NOT IN ('PAID', 'REFUNDED', 'CANCELLED')
                """,
                (new_pm_status, rzp_payment_id, reason[:300], now_iso, fresh["id"])
            )
            self._record_payment_event(
                conn, fresh["id"],
                event_key=f"client_{action}:{fresh['id']}:{rzp_payment_id or now_iso}",
                event_type=f"checkout_{action}",
                rzp_order_id=fresh["razorpay_order_id"],
                rzp_payment_id=rzp_payment_id,
                status=new_pm_status,
                payload={"reason": reason}
            )
            conn.commit()
            cur.execute("SELECT * FROM customer_orders WHERE id = ?", (fresh["id"],))
            updated = self._serialize_order(conn, cur.fetchone(), include_tracking_token=False)
            return json_response({"success": True, "order": updated, "message": reason})
        except Exception as e:
            if conn.in_transaction:
                conn.rollback()
            return error_response(f"Failed to record payment status: {str(e)}", 500)

    def retry_customer_upi_payment(self, conn, order_number: str, body: dict, params: dict, current_user: dict = None):
        """Creates a new Razorpay order for an unpaid UPI order WITHOUT creating duplicate internal orders."""
        row, err = self._authorize_order_token(conn, order_number, body, params, current_user)
        if err:
            return err
        if (row["payment_method"] or "") != "upi":
            return error_response("Only UPI orders support online payment retry.", 400)
        if row["status"] == "cancelled" or (row["payment_status"] or "").upper() in ("CANCELLED", "REFUNDED"):
            return error_response("Cancelled or refunded orders cannot be retried.", 400)
        if not self.payment_gateway.is_configured():
            return error_response("Razorpay gateway credentials are missing on the server.", 503)

        try:
            if not conn.in_transaction:
                conn.execute("BEGIN IMMEDIATE")
            cur = conn.cursor()
            cur.execute("SELECT * FROM customer_orders WHERE id = ?", (row["id"],))
            fresh = cur.fetchone()
            current_pm = (fresh["payment_status"] or "PENDING").upper()

            if current_pm == "PAID":
                order_data = self._serialize_order(conn, fresh, include_tracking_token=False)
                conn.rollback()
                return json_response({
                    "success": True,
                    "already_paid": True,
                    "order": order_data,
                    "message": f"Order {order_data['order_number']} is already paid."
                })

            # Check existing Razorpay order first to prevent double-charging delayed payments
            if fresh["razorpay_order_id"]:
                existing_payments = self.payment_gateway.fetch_order_payments(fresh["razorpay_order_id"])
                best = self._pick_authoritative_payment(existing_payments)
                if best and (best.get("status") or "").lower() in ("captured", "authorized", "created"):
                    updated_order, _ = self._apply_verified_gateway_payment(
                        conn, fresh, best, event_source="retry_precheck"
                    )
                    conn.commit()
                    if updated_order.get("payment_status") == "PAID":
                        return json_response({
                            "success": True,
                            "already_paid": True,
                            "order": updated_order,
                            "message": f"Payment was already captured for order {updated_order['order_number']}."
                        })
                    if updated_order.get("payment_status") == "PROCESSING":
                        return json_response({
                            "success": True,
                            "processing": True,
                            "order": updated_order,
                            "message": "A payment attempt is already processing with your UPI provider. Please wait before retrying."
                        })

            receipt = f"{fresh['order_number']}-R{int(time.time())}"[:40]
            new_rzp = self.payment_gateway.create_order(
                amount_inr=float(fresh["total_amount"]),
                receipt=receipt,
                notes={"order_number": fresh["order_number"], "retry": "true"}
            )
            new_rzp_id = new_rzp.get("id")
            if not new_rzp_id:
                conn.rollback()
                return error_response("Payment gateway did not return a new order ID.", 502)

            now_iso = datetime.now().isoformat()
            cur.execute(
                """
                UPDATE customer_orders
                SET razorpay_order_id = ?,
                    payment_status = 'PENDING',
                    payment_failure_reason = NULL,
                    updated_at = ?
                WHERE id = ?
                """,
                (new_rzp_id, now_iso, fresh["id"])
            )
            self._record_payment_event(
                conn, fresh["id"],
                event_key=f"retry_order:{new_rzp_id}",
                event_type="razorpay_retry_order_created",
                rzp_order_id=new_rzp_id,
                rzp_payment_id=None,
                status="PENDING",
                payload={"order_number": fresh["order_number"]}
            )
            conn.commit()
            cur.execute("SELECT * FROM customer_orders WHERE id = ?", (fresh["id"],))
            updated = self._serialize_order(conn, cur.fetchone(), include_tracking_token=False)
            return json_response({
                "success": True,
                "order": updated,
                "payment_info": self._get_payment_config(conn),
                "razorpay": self._build_razorpay_checkout_payload(updated),
                "message": f"Ready to retry UPI payment for {updated['order_number']}."
            })
        except RazorpayGatewayError as gw_err:
            if conn.in_transaction:
                conn.rollback()
            return error_response(gw_err.message, gw_err.status_code)
        except Exception as e:
            if conn.in_transaction:
                conn.rollback()
            return error_response(f"Failed to initialize retry payment: {str(e)}", 500)

    def sync_customer_upi_payment(self, conn, order_number: str, body: dict, params: dict, current_user: dict = None):
        """Synchronizes UPI order payment status directly with Razorpay API."""
        row, err = self._authorize_order_token(conn, order_number, body, params, current_user)
        if err:
            return err
        if (row["payment_method"] or "") != "upi":
            return error_response("Only UPI orders sync with Razorpay.", 400)
        if not row["razorpay_order_id"]:
            return error_response("No Razorpay order ID found for this order.", 400)
        if not self.payment_gateway.is_configured():
            return error_response("Razorpay gateway credentials are missing on the server.", 503)

        try:
            payments = self.payment_gateway.fetch_order_payments(row["razorpay_order_id"])
            best = self._pick_authoritative_payment(payments)
            if not best:
                order_data = self._serialize_order(conn, row, include_tracking_token=False)
                return json_response({
                    "success": True,
                    "order": order_data,
                    "message": "No completed payment found yet on Razorpay."
                })

            if not conn.in_transaction:
                conn.execute("BEGIN IMMEDIATE")
            cur = conn.cursor()
            cur.execute("SELECT * FROM customer_orders WHERE id = ?", (row["id"],))
            fresh = cur.fetchone()
            updated_order, _ = self._apply_verified_gateway_payment(
                conn, fresh, best, event_source="manual_sync"
            )
            conn.commit()
            return json_response({
                "success": True,
                "order": updated_order,
                "payment_info": self._get_payment_config(conn),
                "message": f"Payment status synced: {updated_order.get('payment_status')}."
            })
        except RazorpayGatewayError as gw_err:
            if conn.in_transaction:
                conn.rollback()
            return error_response(gw_err.message, gw_err.status_code)
        except Exception as e:
            if conn.in_transaction:
                conn.rollback()
            return error_response(f"Failed to sync payment status: {str(e)}", 500)

    def handle_razorpay_webhook(self, conn, headers: dict, body_bytes: bytes):
        """Verified & idempotent Razorpay webhook listener for payment & refund events."""
        if not self.payment_gateway.is_webhook_configured():
            return error_response("Razorpay webhook secret is not configured on the server.", 503)

        signature = self._get_header(headers, "X-Razorpay-Signature").strip()
        raw_body = body_bytes.decode("utf-8", errors="replace") if body_bytes else ""
        try:
            sig_ok = bool(signature) and self.payment_gateway.verify_webhook_signature(raw_body, signature)
        except RazorpayGatewayError:
            sig_ok = False
        if not sig_ok:
            return error_response("Invalid Razorpay webhook signature.", 401)

        try:
            payload = json.loads(raw_body)
        except Exception:
            return error_response("Invalid JSON payload in webhook.", 400)

        event_type = (payload.get("event") or "").strip()
        event_id = self._get_header(headers, "X-Razorpay-Event-Id").strip()
        payment_entity = (((payload.get("payload") or {}).get("payment") or {}).get("entity") or {})
        order_entity = (((payload.get("payload") or {}).get("order") or {}).get("entity") or {})
        refund_entity = (((payload.get("payload") or {}).get("refund") or {}).get("entity") or {})

        rzp_payment_id = payment_entity.get("id") or refund_entity.get("payment_id") or ""
        rzp_order_id = payment_entity.get("order_id") or order_entity.get("id") or ""
        event_key = (
            f"wh:{event_id}"
            if event_id
            else f"wh:{event_type}:{rzp_payment_id or rzp_order_id}:{hashlib.sha256(body_bytes or b'').hexdigest()[:20]}"
        )

        try:
            if not conn.in_transaction:
                conn.execute("BEGIN IMMEDIATE")
            cur = conn.cursor()
            cur.execute("SELECT id FROM payment_events WHERE event_key = ?", (event_key,))
            if cur.fetchone():
                conn.rollback()
                return json_response({"success": True, "duplicate": True, "message": "Webhook event already processed."})

            order_row = None
            if rzp_order_id:
                cur.execute("SELECT * FROM customer_orders WHERE razorpay_order_id = ?", (rzp_order_id,))
                order_row = cur.fetchone()
            if not order_row and rzp_payment_id:
                cur.execute("SELECT * FROM customer_orders WHERE razorpay_payment_id = ?", (rzp_payment_id,))
                order_row = cur.fetchone()

            if not order_row:
                self._record_payment_event(
                    conn, None, event_key=event_key, event_type=event_type or "webhook",
                    rzp_order_id=rzp_order_id or None, rzp_payment_id=rzp_payment_id or None,
                    status="IGNORED_NO_ORDER", payload=payload
                )
                conn.commit()
                return json_response({"success": True, "ignored": True, "message": "No matching internal order found."})

            if event_type in ("payment.captured", "payment.authorized", "payment.failed", "order.paid"):
                authoritative_payment = payment_entity
                if self.payment_gateway.is_configured():
                    if rzp_payment_id:
                        authoritative_payment = self.payment_gateway.fetch_payment(rzp_payment_id)
                    elif rzp_order_id:
                        payments = self.payment_gateway.fetch_order_payments(rzp_order_id)
                        picked = self._pick_authoritative_payment(payments)
                        if picked:
                            authoritative_payment = picked
                if not authoritative_payment:
                    conn.rollback()
                    return error_response("Webhook payload missing payment details.", 400)

                updated_order, _ = self._apply_verified_gateway_payment(
                    conn, order_row, authoritative_payment, event_source=f"webhook:{event_type}"
                )
                self._record_payment_event(
                    conn, order_row["id"], event_key=event_key, event_type=event_type,
                    rzp_order_id=rzp_order_id or order_row["razorpay_order_id"],
                    rzp_payment_id=authoritative_payment.get("id") or rzp_payment_id or None,
                    status=updated_order.get("payment_status"), payload=payload
                )
                conn.commit()
                return json_response({
                    "success": True,
                    "processed": True,
                    "order_number": updated_order["order_number"],
                    "payment_status": updated_order["payment_status"]
                })

            if event_type in ("refund.processed", "refund.created"):
                refund_id = refund_entity.get("id")
                now_iso = datetime.now().isoformat()
                cur.execute(
                    """
                    UPDATE customer_orders
                    SET payment_status = 'REFUNDED',
                        razorpay_refund_id = COALESCE(?, razorpay_refund_id),
                        updated_at = ?
                    WHERE id = ?
                    """,
                    (refund_id, now_iso, order_row["id"])
                )
                self._record_payment_event(
                    conn, order_row["id"], event_key=event_key, event_type=event_type,
                    rzp_order_id=order_row["razorpay_order_id"], rzp_payment_id=rzp_payment_id or None,
                    status="REFUNDED", payload=payload
                )
                conn.commit()
                return json_response({"success": True, "processed": True, "payment_status": "REFUNDED"})

            self._record_payment_event(
                conn, order_row["id"], event_key=event_key, event_type=event_type or "webhook_other",
                rzp_order_id=rzp_order_id or None, rzp_payment_id=rzp_payment_id or None,
                status=order_row["payment_status"], payload=payload
            )
            conn.commit()
            return json_response({"success": True, "ignored": True, "event": event_type})
        except RazorpayGatewayError as gw_err:
            if conn.in_transaction:
                conn.rollback()
            return error_response(gw_err.message, gw_err.status_code)
        except Exception as e:
            if conn.in_transaction:
                conn.rollback()
            return error_response(f"Webhook processing failed: {str(e)}", 500)

    def list_staff_orders(self, conn, user: dict, params: dict):
        """Authenticated shop staff/admin view of all incoming online orders."""
        if user.get("role") not in ("admin", "staff"):
            return error_response("Forbidden: Shop staff authorization required", 403)

        cursor = conn.cursor()
        query = """
            SELECT co.*, u.full_name AS updated_by_name
            FROM customer_orders co
            LEFT JOIN users u ON co.updated_by = u.id
            WHERE 1=1
        """
        bindings = []

        status_filter = (params.get("status") or "").strip().lower()
        if status_filter and status_filter in self.VALID_ORDER_STATUSES:
            query += " AND co.status = ?"
            bindings.append(status_filter)

        payment_status_filter = (params.get("payment_status") or "").strip().upper()
        if payment_status_filter and payment_status_filter in self.VALID_PAYMENT_STATUSES:
            if payment_status_filter == "PENDING":
                query += " AND UPPER(COALESCE(co.payment_status, 'PENDING')) IN ('PENDING', 'PAY_ON_DELIVERY', 'PAYMENT_PENDING')"
            else:
                query += " AND UPPER(COALESCE(co.payment_status, '')) = ?"
                bindings.append(payment_status_filter)

        search = (params.get("search") or "").strip()
        if search:
            term = f"%{search}%"
            query += " AND (co.order_number LIKE ? OR co.customer_name LIKE ? OR COALESCE(co.razorpay_payment_id, '') LIKE ?)"
            bindings.extend([term, term, term])

        query += " ORDER BY co.id DESC LIMIT 100"
        cursor.execute(query, bindings)
        order_rows = cursor.fetchall()
        orders = [self._serialize_order(conn, r, include_tracking_token=False) for r in order_rows]

        cursor.execute(
            """
            SELECT status, COUNT(*) AS cnt
            FROM customer_orders
            GROUP BY status
            """
        )
        counts = {s: 0 for s in self.VALID_ORDER_STATUSES}
        for r in cursor.fetchall():
            counts[r["status"]] = r["cnt"]

        cursor.execute(
            """
            SELECT
                CASE
                    WHEN UPPER(COALESCE(payment_status, '')) IN ('PENDING', 'PROCESSING', 'PAID', 'FAILED', 'CANCELLED', 'REFUNDED')
                        THEN UPPER(payment_status)
                    WHEN status = 'cancelled' THEN 'CANCELLED'
                    ELSE 'PENDING'
                END AS norm_pm_status,
                COUNT(*) AS cnt
            FROM customer_orders
            GROUP BY norm_pm_status
            """
        )
        pm_counts = {ps: 0 for ps in self.VALID_PAYMENT_STATUSES}
        for r in cursor.fetchall():
            if r["norm_pm_status"] in pm_counts:
                pm_counts[r["norm_pm_status"]] = r["cnt"]

        return json_response({
            "success": True,
            "orders": orders,
            "status_counts": counts,
            "payment_status_counts": pm_counts,
            "pending_count": counts["pending"]
        })

    def get_staff_order_detail(self, conn, user: dict, order_id: int):
        if user.get("role") not in ("admin", "staff"):
            return error_response("Forbidden: Shop staff authorization required", 403)

        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT co.*, u.full_name AS updated_by_name
            FROM customer_orders co
            LEFT JOIN users u ON co.updated_by = u.id
            WHERE co.id = ?
            """,
            (order_id,)
        )
        row = cursor.fetchone()
        if not row:
            return error_response("Order not found", 404)
        return json_response({"success": True, "order": self._serialize_order(conn, row, include_tracking_token=False)})

    def update_order_status(self, conn, user: dict, order_id: int, body: dict):
        """
        Updates online order status (pending/confirmed/processing/ready/completed/cancelled).
        Ensures stock is never deducted multiple times and restores stock ONLY if previously deducted.
        Records completed online orders in sales history without double-deducting inventory.
        """
        if user.get("role") not in ("admin", "staff"):
            return error_response("Forbidden: Shop staff authorization required", 403)

        new_status = (body.get("status") or "").strip().lower()
        if new_status not in self.VALID_ORDER_STATUSES:
            return error_response(
                f"Invalid order status. Allowed statuses: {', '.join(self.VALID_ORDER_STATUSES)}",
                400
            )

        now = datetime.now()
        now_iso = now.isoformat()
        today_str = now.strftime("%Y-%m-%d")
        cursor = conn.cursor()

        try:
            if not conn.in_transaction:
                conn.execute("BEGIN IMMEDIATE")

            cursor.execute("SELECT * FROM customer_orders WHERE id = ?", (order_id,))
            order = cursor.fetchone()
            if not order:
                conn.rollback()
                return error_response("Order not found", 404)

            current_status = order["status"]
            if new_status == current_status:
                order_data = self._serialize_order(conn, order, include_tracking_token=False)
                conn.rollback()
                return json_response({
                    "success": True,
                    "order": order_data,
                    "message": f"Order {order['order_number']} is already {new_status}."
                })

            if current_status == "cancelled":
                conn.rollback()
                return error_response("Cancelled orders cannot be updated further.", 400)

            if current_status == "completed":
                conn.rollback()
                return error_response("Completed orders cannot be modified.", 400)

            cursor.execute("SELECT * FROM customer_order_items WHERE order_id = ? ORDER BY product_id ASC", (order_id,))
            items = cursor.fetchall()
            stock_changed = False
            stock_deducted_flag = order["stock_deducted"]
            sale_id = order["sale_id"]
            pm_method = (order["payment_method"] or "").lower()
            current_pm_status = (order["payment_status"] or "PENDING").upper()
            if current_pm_status in ("PAY_ON_DELIVERY", "PAYMENT_PENDING", ""):
                current_pm_status = "PENDING"
            next_pm_status = current_pm_status
            rzp_refund_id = order["razorpay_refund_id"] if "razorpay_refund_id" in order.keys() else None
            paid_at_val = order["paid_at"] if "paid_at" in order.keys() else None

            if new_status == "cancelled":
                if pm_method == "upi" and current_pm_status == "PAID":
                    if not order["razorpay_payment_id"]:
                        conn.rollback()
                        return error_response("Cannot refund PAID UPI order without payment transaction ID.", 400)
                    if not self.payment_gateway.is_configured():
                        conn.rollback()
                        return error_response(
                            "Cannot refund PAID UPI order because Razorpay gateway credentials are not configured.",
                            503
                        )
                    refund = self.payment_gateway.refund_payment(
                        order["razorpay_payment_id"],
                        amount_paise=int(round(float(order["total_amount"]) * 100)),
                        notes={"order_number": order["order_number"], "cancelled_by": user["full_name"]}
                    )
                    rzp_refund_id = refund.get("id") or rzp_refund_id
                    next_pm_status = "REFUNDED"
                    self._record_payment_event(
                        conn, order_id,
                        event_key=f"refund:{order_id}:{rzp_refund_id or now_iso}",
                        event_type="staff_cancel_refund",
                        rzp_order_id=order["razorpay_order_id"],
                        rzp_payment_id=order["razorpay_payment_id"],
                        status="REFUNDED",
                        payload=refund
                    )
                elif current_pm_status != "REFUNDED":
                    next_pm_status = "CANCELLED"

                # Restore stock ONLY if it was previously deducted for this order
                if stock_deducted_flag == 1:
                    for it in items:
                        cursor.execute("SELECT current_stock FROM products WHERE id = ?", (it["product_id"],))
                        prod = cursor.fetchone()
                        if prod:
                            prev_stk = prod["current_stock"]
                            new_stk = prev_stk + it["quantity"]
                            cursor.execute(
                                "UPDATE products SET current_stock = current_stock + ?, updated_at = ? WHERE id = ?",
                                (it["quantity"], now_iso, it["product_id"])
                            )
                            cursor.execute(
                                """
                                INSERT INTO inventory_transactions (
                                    product_id, user_id, transaction_type, quantity_change,
                                    previous_stock, new_stock, reference_id, notes, timestamp
                                )
                                VALUES (?, ?, 'return', ?, ?, ?, ?, ?, ?)
                                """,
                                (
                                    it["product_id"], user["id"], it["quantity"], prev_stk, new_stk,
                                    order["order_number"],
                                    f"Stock restored on cancellation of online order {order['order_number']}",
                                    now_iso
                                )
                            )
                    stock_deducted_flag = 0
                    stock_changed = True
            else:
                if new_status == "completed" and pm_method == "upi" and current_pm_status != "PAID":
                    conn.rollback()
                    return error_response(
                        "Cannot mark a UPI order as Completed until payment is verified as PAID.",
                        400
                    )

                # Never deduct twice; if for any reason stock wasn't deducted yet, deduct once safely
                if stock_deducted_flag == 0:
                    for it in items:
                        cursor.execute("SELECT name, current_stock FROM products WHERE id = ?", (it["product_id"],))
                        prod = cursor.fetchone()
                        if not prod or prod["current_stock"] < it["quantity"]:
                            conn.rollback()
                            return error_response(f"Insufficient stock to fulfill '{it['product_name']}'.", 400)

                    for it in items:
                        cursor.execute("SELECT current_stock FROM products WHERE id = ?", (it["product_id"],))
                        prev_stk = cursor.fetchone()["current_stock"]
                        cursor.execute(
                            "UPDATE products SET current_stock = current_stock - ?, updated_at = ? WHERE id = ? AND current_stock >= ?",
                            (it["quantity"], now_iso, it["product_id"], it["quantity"])
                        )
                        if cursor.rowcount != 1:
                            conn.rollback()
                            return error_response(f"Insufficient stock for '{it['product_name']}'.", 409)
                        cursor.execute(
                            """
                            INSERT INTO inventory_transactions (
                                product_id, user_id, transaction_type, quantity_change,
                                previous_stock, new_stock, reference_id, notes, timestamp
                            )
                            VALUES (?, ?, 'sale', ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                it["product_id"], user["id"], -it["quantity"], prev_stk,
                                prev_stk - it["quantity"], order["order_number"],
                                f"Online order {order['order_number']} fulfilled by {user['full_name']}",
                                now_iso
                            )
                        )
                    stock_deducted_flag = 1
                    stock_changed = True

                if new_status == "completed" and pm_method == "cod":
                    next_pm_status = "PAID"
                    paid_at_val = paid_at_val or now_iso

                # Record in sales & sale_items on completion (idempotently via sale_id IS NULL)
                if new_status == "completed" and sale_id is None:
                    pm_tag = (order["payment_method"] or "").upper()
                    sale_note_parts = ["Completed online order"]
                    if pm_tag:
                        sale_note_parts.append(f"[{pm_tag}]")
                    if order["notes"]:
                        sale_note_parts.append(f"({order['notes']})")
                    cursor.execute(
                        """
                        INSERT INTO sales (invoice_number, user_id, customer_name, total_amount, sale_date, notes, created_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            order["order_number"], user["id"], order["customer_name"],
                            order["total_amount"], today_str,
                            " ".join(sale_note_parts),
                            now_iso
                        )
                    )
                    sale_id = cursor.lastrowid
                    for it in items:
                        cursor.execute(
                            """
                            INSERT INTO sale_items (sale_id, product_id, quantity, unit_price, subtotal)
                            VALUES (?, ?, ?, ?, ?)
                            """,
                            (sale_id, it["product_id"], it["quantity"], it["unit_price"], it["subtotal"])
                        )

            cursor.execute(
                """
                UPDATE customer_orders
                SET status = ?, payment_status = ?, razorpay_refund_id = ?, paid_at = ?,
                    stock_deducted = ?, sale_id = ?, updated_by = ?, updated_at = ?
                WHERE id = ?
                """,
                (new_status, next_pm_status, rzp_refund_id, paid_at_val, stock_deducted_flag, sale_id, user["id"], now_iso, order_id)
            )
            conn.commit()

            if stock_changed:
                scan_and_generate_alerts(conn)

            cursor.execute(
                """
                SELECT co.*, u.full_name AS updated_by_name
                FROM customer_orders co
                LEFT JOIN users u ON co.updated_by = u.id
                WHERE co.id = ?
                """,
                (order_id,)
            )
            updated_order = self._serialize_order(conn, cursor.fetchone(), include_tracking_token=False)
            return json_response({
                "success": True,
                "order": updated_order,
                "message": f"Order {order['order_number']} updated to {new_status.capitalize()}."
            })
        except RazorpayGatewayError as gw_err:
            conn.rollback()
            return error_response(gw_err.message, gw_err.status_code)
        except Exception as e:
            conn.rollback()
            return error_response(f"Failed to update order status: {str(e)}", 500)
