"""
Razorpay Payment Gateway integration for Stockroom.
Uses the official `razorpay` Python SDK for:
- Server-side Razorpay order creation (INR)
- Payment signature verification (HMAC-SHA256)
- Gateway payment & order status verification
- Webhook signature verification
- Payment refunds on paid order cancellation
"""

import os
import razorpay
import razorpay.errors
import requests


def load_local_env(env_path: str = None) -> None:
    """Loads key=value pairs from project .env without overriding existing os.environ."""
    if env_path is None:
        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        env_path = os.path.join(project_root, ".env")
    if not os.path.isfile(env_path):
        return
    try:
        with open(env_path, "r", encoding="utf-8") as f:
            for raw_line in f:
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, val = line.split("=", 1)
                key = key.strip()
                val = val.strip().strip('"').strip("'")
                if key and key not in os.environ:
                    os.environ[key] = val
    except OSError:
        pass


class RazorpayGatewayError(Exception):
    """Structured payment gateway error carrying an HTTP status code."""

    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


class RazorpayGateway:
    """Thread-safe wrapper around the official Razorpay Python SDK."""

    def __init__(self, key_id: str = None, key_secret: str = None, webhook_secret: str = None):
        load_local_env()
        self._explicit_key_id = key_id
        self._explicit_key_secret = key_secret
        self._explicit_webhook_secret = webhook_secret

    @property
    def key_id(self) -> str:
        val = self._explicit_key_id if self._explicit_key_id is not None else os.environ.get("RAZORPAY_KEY_ID", "")
        return (val or "").strip()

    @property
    def key_secret(self) -> str:
        val = self._explicit_key_secret if self._explicit_key_secret is not None else os.environ.get("RAZORPAY_KEY_SECRET", "")
        return (val or "").strip()

    @property
    def webhook_secret(self) -> str:
        val = self._explicit_webhook_secret if self._explicit_webhook_secret is not None else os.environ.get("RAZORPAY_WEBHOOK_SECRET", "")
        return (val or "").strip()

    def is_configured(self) -> bool:
        return bool(self.key_id and self.key_secret)

    def is_webhook_configured(self) -> bool:
        return bool(self.webhook_secret)

    def get_mode(self) -> str:
        if not self.is_configured():
            return "unconfigured"
        if self.key_id.startswith("rzp_test_"):
            return "test"
        if self.key_id.startswith("rzp_live_"):
            return "live"
        return "configured"

    def get_public_config(self) -> dict:
        configured = self.is_configured()
        mode = self.get_mode()
        if not configured:
            return {
                "gateway": "razorpay",
                "razorpay_configured": False,
                "upi_configured": False,
                "mode": "unconfigured",
                "key_id": "",
                "supported_upi_flows": ["intent", "qr"],
                "message": "Razorpay UPI credentials (RAZORPAY_KEY_ID / RAZORPAY_KEY_SECRET) are not configured on the server."
            }
        return {
            "gateway": "razorpay",
            "razorpay_configured": True,
            "upi_configured": True,
            "mode": mode,
            "key_id": self.key_id,
            "supported_upi_flows": ["intent", "qr"],
            "message": f"Razorpay UPI ready ({mode.upper()} mode)."
        }

    def _get_client(self) -> razorpay.Client:
        if not self.is_configured():
            raise RazorpayGatewayError(
                "UPI payment gateway is not configured on the server. Missing RAZORPAY_KEY_ID or RAZORPAY_KEY_SECRET.",
                status_code=503
            )
        return razorpay.Client(auth=(self.key_id, self.key_secret))

    def _translate_sdk_error(self, err: Exception, action: str) -> RazorpayGatewayError:
        if isinstance(err, razorpay.errors.SignatureVerificationError):
            return RazorpayGatewayError("Payment signature verification failed.", status_code=400)
        if isinstance(err, razorpay.errors.BadRequestError):
            msg = str(err)
            lower = msg.lower()
            if "authentication" in lower or "key" in lower or "unauthorized" in lower:
                return RazorpayGatewayError("Invalid Razorpay API credentials configured on the server.", status_code=502)
            return RazorpayGatewayError(f"Payment gateway rejected {action}: {msg}", status_code=400)
        if isinstance(err, (razorpay.errors.GatewayError, razorpay.errors.ServerError)):
            return RazorpayGatewayError(f"Razorpay gateway temporarily unavailable during {action}. Please try again.", status_code=503)
        if isinstance(err, requests.exceptions.RequestException):
            return RazorpayGatewayError("Network interruption while contacting Razorpay gateway. Please retry.", status_code=503)
        return RazorpayGatewayError(f"Unexpected payment gateway error during {action}: {str(err)}", status_code=502)

    def create_order(self, amount_inr: float, receipt: str, notes: dict = None) -> dict:
        client = self._get_client()
        amount_paise = int(round(float(amount_inr) * 100))
        if amount_paise < 100:
            raise RazorpayGatewayError("Minimum online UPI order amount is ₹1.00.", status_code=400)
        payload = {
            "amount": amount_paise,
            "currency": "INR",
            "receipt": receipt[:40],
            "notes": notes or {}
        }
        try:
            return client.order.create(data=payload)
        except Exception as e:
            raise self._translate_sdk_error(e, "order creation")

    def verify_payment_signature(self, razorpay_order_id: str, razorpay_payment_id: str, razorpay_signature: str) -> bool:
        client = self._get_client()
        if not razorpay_order_id or not razorpay_payment_id or not razorpay_signature:
            raise RazorpayGatewayError("Missing Razorpay payment verification parameters.", status_code=400)
        try:
            return bool(client.utility.verify_payment_signature({
                "razorpay_order_id": razorpay_order_id,
                "razorpay_payment_id": razorpay_payment_id,
                "razorpay_signature": razorpay_signature
            }))
        except Exception as e:
            raise self._translate_sdk_error(e, "signature verification")

    def fetch_payment(self, razorpay_payment_id: str) -> dict:
        client = self._get_client()
        try:
            return client.payment.fetch(razorpay_payment_id)
        except Exception as e:
            raise self._translate_sdk_error(e, "payment verification")

    def fetch_order_payments(self, razorpay_order_id: str) -> list[dict]:
        client = self._get_client()
        try:
            res = client.order.payments(razorpay_order_id)
            if isinstance(res, dict):
                return res.get("items", []) or []
            return []
        except Exception as e:
            raise self._translate_sdk_error(e, "order payment lookup")

    def refund_payment(self, razorpay_payment_id: str, amount_paise: int, notes: dict = None) -> dict:
        client = self._get_client()
        try:
            return client.payment.refund(razorpay_payment_id, {
                "amount": int(amount_paise),
                "notes": notes or {}
            })
        except Exception as e:
            raise self._translate_sdk_error(e, "payment refund")

    def verify_webhook_signature(self, raw_body: str, signature: str) -> bool:
        if not self.is_webhook_configured():
            raise RazorpayGatewayError(
                "Razorpay webhook secret (RAZORPAY_WEBHOOK_SECRET) is not configured on the server.",
                status_code=503
            )
        if not signature:
            raise RazorpayGatewayError("Missing X-Razorpay-Signature header.", status_code=400)
        try:
            utility = razorpay.Utility(None)
            return bool(utility.verify_webhook_signature(raw_body, signature, self.webhook_secret))
        except razorpay.errors.SignatureVerificationError:
            raise RazorpayGatewayError("Invalid Razorpay webhook signature.", status_code=400)
        except Exception as e:
            raise RazorpayGatewayError(f"Webhook signature verification failed: {str(e)}", status_code=400)
