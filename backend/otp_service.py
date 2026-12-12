"""
OTP Generation, Hashing, and Real Provider Delivery Service (SMTP Email & Twilio SMS).
Never prints OTPs in logs or exposes secrets to frontend responses.
If no delivery provider is configured in environment variables, reports missing configuration honestly.
"""

import hashlib
import hmac
import os
import secrets
import smtplib
import ssl
from email.message import EmailMessage
import requests

from .payment_gateway import load_local_env


class OtpDeliveryError(Exception):
    """Raised when OTP delivery cannot be completed or provider is unconfigured."""

    def __init__(self, message: str, status_code: int = 503):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


class OtpService:
    """Handles cryptographically secure OTP hashing and real Email/SMS delivery."""

    OTP_LENGTH = 6
    OTP_EXPIRY_SECONDS = 300       # 5 minutes
    RESEND_COOLDOWN_SECONDS = 30   # 30 seconds between sends
    MAX_VERIFY_ATTEMPTS = 5
    MAX_RESENDS = 5

    def __init__(
        self,
        smtp_host: str = None,
        smtp_port: int = None,
        smtp_user: str = None,
        smtp_password: str = None,
        smtp_from: str = None,
        smtp_use_tls: bool = None,
        twilio_sid: str = None,
        twilio_token: str = None,
        twilio_from: str = None,
    ):
        load_local_env()
        self._smtp_host = smtp_host
        self._smtp_port = smtp_port
        self._smtp_user = smtp_user
        self._smtp_password = smtp_password
        self._smtp_from = smtp_from
        self._smtp_use_tls = smtp_use_tls
        self._twilio_sid = twilio_sid
        self._twilio_token = twilio_token
        self._twilio_from = twilio_from

    @property
    def smtp_host(self) -> str:
        val = self._smtp_host if self._smtp_host is not None else (os.environ.get("SMTP_HOST") or os.environ.get("OTP_EMAIL_HOST") or "")
        return val.strip()

    @property
    def smtp_port(self) -> int:
        if self._smtp_port is not None:
            return int(self._smtp_port)
        raw = (os.environ.get("SMTP_PORT") or os.environ.get("OTP_EMAIL_PORT") or "587").strip()
        try:
            return int(raw)
        except ValueError:
            return 587

    @property
    def smtp_user(self) -> str:
        val = self._smtp_user if self._smtp_user is not None else (os.environ.get("SMTP_USER") or os.environ.get("OTP_EMAIL_USER") or "")
        return val.strip()

    @property
    def smtp_password(self) -> str:
        val = self._smtp_password if self._smtp_password is not None else (os.environ.get("SMTP_PASSWORD") or os.environ.get("OTP_EMAIL_PASSWORD") or "")
        return val.strip()

    @property
    def smtp_from(self) -> str:
        val = self._smtp_from if self._smtp_from is not None else (os.environ.get("SMTP_FROM_EMAIL") or os.environ.get("OTP_EMAIL_FROM") or self.smtp_user or "")
        return val.strip()

    @property
    def smtp_use_tls(self) -> bool:
        if self._smtp_use_tls is not None:
            return bool(self._smtp_use_tls)
        raw = (os.environ.get("SMTP_USE_TLS") or os.environ.get("OTP_EMAIL_USE_TLS") or "true").strip().lower()
        return raw not in ("0", "false", "no")

    @property
    def twilio_sid(self) -> str:
        val = self._twilio_sid if self._twilio_sid is not None else os.environ.get("TWILIO_ACCOUNT_SID", "")
        return val.strip()

    @property
    def twilio_token(self) -> str:
        val = self._twilio_token if self._twilio_token is not None else os.environ.get("TWILIO_AUTH_TOKEN", "")
        return val.strip()

    @property
    def twilio_from(self) -> str:
        val = self._twilio_from if self._twilio_from is not None else os.environ.get("TWILIO_FROM_NUMBER", "")
        return val.strip()

    def is_email_configured(self) -> bool:
        return bool(self.smtp_host and self.smtp_user and self.smtp_password and self.smtp_from)

    def is_sms_configured(self) -> bool:
        return bool(self.twilio_sid and self.twilio_token and self.twilio_from)

    def is_configured(self) -> bool:
        return self.is_email_configured() or self.is_sms_configured()

    def get_public_config(self) -> dict:
        email_ok = self.is_email_configured()
        sms_ok = self.is_sms_configured()
        configured = email_ok or sms_ok
        channels = []
        if email_ok:
            channels.append("email")
        if sms_ok:
            channels.append("sms")
        missing = []
        if not email_ok:
            missing.extend(["SMTP_HOST", "SMTP_PORT", "SMTP_USER", "SMTP_PASSWORD", "SMTP_FROM_EMAIL"])
        if not sms_ok:
            missing.extend(["TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_FROM_NUMBER"])
        return {
            "otp_configured": configured,
            "channels": {
                "email": email_ok,
                "sms": sms_ok
            },
            "supported_channels": channels,
            "expiry_seconds": self.OTP_EXPIRY_SECONDS,
            "resend_cooldown_seconds": self.RESEND_COOLDOWN_SECONDS,
            "max_attempts": self.MAX_VERIFY_ATTEMPTS,
            "required_env_vars": {
                "email_smtp": ["SMTP_HOST", "SMTP_PORT", "SMTP_USER", "SMTP_PASSWORD", "SMTP_FROM_EMAIL"],
                "sms_twilio": ["TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_FROM_NUMBER"]
            },
            "message": (
                f"OTP delivery ready ({', '.join(c.upper() for c in channels)})."
                if configured
                else "No OTP delivery provider is configured on the server yet. Configure SMTP Email or Twilio SMS environment variables in .env."
            )
        }

    @staticmethod
    def generate_otp_code() -> str:
        return f"{secrets.randbelow(1_000_000):06d}"

    @staticmethod
    def hash_otp(code: str, salt_hex: str = None) -> tuple[str, str]:
        salt = bytes.fromhex(salt_hex) if salt_hex else os.urandom(16)
        digest = hashlib.pbkdf2_hmac("sha256", code.encode("utf-8"), salt, 100_000)
        return digest.hex(), salt.hex()

    @staticmethod
    def verify_otp_hash(code: str, stored_hash: str, stored_salt_hex: str) -> bool:
        try:
            salt = bytes.fromhex(stored_salt_hex)
            digest = hashlib.pbkdf2_hmac("sha256", (code or "").strip().encode("utf-8"), salt, 100_000)
            return hmac.compare_digest(digest.hex(), stored_hash)
        except Exception:
            return False

    def send_otp(self, channel: str, recipient: str, code: str, purpose_label: str) -> None:
        if channel == "email":
            if not self.is_email_configured():
                raise OtpDeliveryError(
                    "Email OTP delivery is not configured on the server. "
                    "Set SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD, and SMTP_FROM_EMAIL in .env.",
                    503
                )
            self._send_email_otp(recipient, code, purpose_label)
            return
        if channel == "sms":
            if not self.is_sms_configured():
                raise OtpDeliveryError(
                    "SMS OTP delivery is not configured on the server. "
                    "Set TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, and TWILIO_FROM_NUMBER in .env.",
                    503
                )
            self._send_sms_otp(recipient, code, purpose_label)
            return
        raise OtpDeliveryError("Unsupported OTP delivery channel. Use 'email' or 'sms'.", 400)

    def _send_email_otp(self, to_email: str, code: str, purpose_label: str) -> None:
        msg = EmailMessage()
        msg["Subject"] = f"Quickstock Verification Code ({purpose_label})"
        msg["From"] = self.smtp_from
        msg["To"] = to_email
        msg.set_content(
            f"Your Quickstock verification code for {purpose_label} is: {code}\n\n"
            f"This code expires in {self.OTP_EXPIRY_SECONDS // 60} minutes and can only be used once.\n"
            "If you did not request this code, please ignore this email."
        )
        try:
            if self.smtp_port == 465:
                ctx = ssl.create_default_context()
                with smtplib.SMTP_SSL(self.smtp_host, self.smtp_port, timeout=15, context=ctx) as server:
                    server.login(self.smtp_user, self.smtp_password)
                    server.send_message(msg)
            else:
                with smtplib.SMTP(self.smtp_host, self.smtp_port, timeout=15) as server:
                    if self.smtp_use_tls:
                        server.starttls(context=ssl.create_default_context())
                    server.login(self.smtp_user, self.smtp_password)
                    server.send_message(msg)
        except Exception:
            raise OtpDeliveryError(
                "Could not send verification email via configured SMTP server. Check SMTP credentials and connectivity.",
                502
            )

    def _send_sms_otp(self, to_phone: str, code: str, purpose_label: str) -> None:
        normalized = to_phone.strip()
        if not normalized.startswith("+"):
            normalized = f"+91{normalized}" if len(normalized) == 10 else f"+{normalized}"
        url = f"https://api.twilio.com/2010-04-01/Accounts/{self.twilio_sid}/Messages.json"
        payload = {
            "To": normalized,
            "From": self.twilio_from,
            "Body": f"Quickstock verification code ({purpose_label}): {code}. Valid for 5 minutes. Do not share."
        }
        try:
            resp = requests.post(url, data=payload, auth=(self.twilio_sid, self.twilio_token), timeout=15)
            if resp.status_code >= 400:
                raise OtpDeliveryError("SMS gateway rejected OTP delivery. Check Twilio credentials and sender number.", 502)
        except OtpDeliveryError:
            raise
        except Exception:
            raise OtpDeliveryError("Could not reach SMS OTP provider. Check network or Twilio configuration.", 502)
