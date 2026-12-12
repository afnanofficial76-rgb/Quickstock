"""
Authentication and Role-Based Access Control (RBAC) Module.
Uses standard library hashlib with PBKDF2-HMAC-SHA256 for secure password hashing.
"""

import hashlib
import os
import secrets
from datetime import datetime, timedelta
import sqlite3

SALT_BYTES = 16
HASH_ITERATIONS = 100_000
SESSION_EXPIRATION_HOURS = 24

def hash_password(password: str, salt: bytes = None) -> tuple[str, str]:
    """Hashes password using PBKDF2-HMAC-SHA256 with 100k iterations."""
    if salt is None:
        salt = os.urandom(SALT_BYTES)
    pwd_hash = hashlib.pbkdf2_hmac(
        'sha256',
        password.encode('utf-8'),
        salt,
        HASH_ITERATIONS
    )
    return pwd_hash.hex(), salt.hex()

def verify_password(password: str, stored_hash: str, stored_salt_hex: str) -> bool:
    """Verifies a plain-text password against stored PBKDF2 hash and salt."""
    salt = bytes.fromhex(stored_salt_hex)
    pwd_hash = hashlib.pbkdf2_hmac(
        'sha256',
        password.encode('utf-8'),
        salt,
        HASH_ITERATIONS
    )
    return secrets.compare_digest(pwd_hash.hex(), stored_hash)

def create_user(
    conn: sqlite3.Connection, username: str, email: str, password: str,
    full_name: str, role: str = 'staff',
    phone: str = None, delivery_street: str = None,
    delivery_city: str = None, delivery_state: str = None, delivery_pin_code: str = None
) -> dict:
    """Registers a new user with role ('admin', 'staff', or 'customer')."""
    if role not in ('admin', 'staff', 'customer'):
        raise ValueError("Role must be 'admin', 'staff', or 'customer'")

    if len(password) < 6:
        raise ValueError("Password must be at least 6 characters")

    pwd_hash, salt_hex = hash_password(password)
    now_iso = datetime.now().isoformat()

    cursor = conn.cursor()
    try:
        cursor.execute(
            """
            INSERT INTO users (
                username, email, password_hash, salt, full_name, role,
                phone, delivery_street, delivery_city, delivery_state, delivery_pin_code,
                created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                username.strip(), email.strip().lower(), pwd_hash, salt_hex, full_name.strip(), role,
                (phone or "").strip() or None,
                (delivery_street or "").strip() or None,
                (delivery_city or "").strip() or None,
                (delivery_state or "").strip() or None,
                (delivery_pin_code or "").strip() or None,
                now_iso
            )
        )
        user_id = cursor.lastrowid
        conn.commit()
        return {
            "id": user_id,
            "username": username.strip(),
            "email": email.strip().lower(),
            "full_name": full_name.strip(),
            "role": role,
            "phone": (phone or "").strip() or "",
            "delivery_street": (delivery_street or "").strip() or "",
            "delivery_city": (delivery_city or "").strip() or "",
            "delivery_state": (delivery_state or "").strip() or "",
            "delivery_pin_code": (delivery_pin_code or "").strip() or "",
            "created_at": now_iso
        }
    except sqlite3.IntegrityError as e:
        if "users.username" in str(e):
            raise ValueError(f"Username '{username}' already exists")
        elif "users.email" in str(e):
            raise ValueError(f"Email '{email}' already registered")
        raise e

def verify_user_credentials(conn: sqlite3.Connection, username_or_email: str, password: str) -> dict:
    """Verifies username/email and password without creating a session token."""
    cursor = conn.cursor()
    cursor.execute(
        """
        SELECT id, username, email, password_hash, salt, full_name, role,
               phone, delivery_street, delivery_city, delivery_state, delivery_pin_code, created_at
        FROM users
        WHERE username = ? OR LOWER(email) = ?
        """,
        (username_or_email.strip(), username_or_email.strip().lower())
    )
    user = cursor.fetchone()
    if not user or not verify_password(password, user['password_hash'], user['salt']):
        raise ValueError("Invalid username or password")

    return {
        "id": user["id"],
        "username": user["username"],
        "email": user["email"],
        "full_name": user["full_name"],
        "role": user["role"],
        "phone": user["phone"] or "",
        "delivery_street": user["delivery_street"] or "",
        "delivery_city": user["delivery_city"] or "",
        "delivery_state": user["delivery_state"] or "",
        "delivery_pin_code": user["delivery_pin_code"] or "",
        "created_at": user["created_at"]
    }


def login_user(conn: sqlite3.Connection, username_or_email: str, password: str) -> dict:
    """Authenticates credentials and returns a secure session token."""
    cursor = conn.cursor()
    cursor.execute(
        """
        SELECT id, username, email, password_hash, salt, full_name, role,
               phone, delivery_street, delivery_city, delivery_state, delivery_pin_code, created_at
        FROM users
        WHERE username = ? OR LOWER(email) = ?
        """,
        (username_or_email.strip(), username_or_email.strip().lower())
    )
    user = cursor.fetchone()
    if not user:
        raise ValueError("Invalid username or password")
    
    if not verify_password(password, user['password_hash'], user['salt']):
        raise ValueError("Invalid username or password")
    
    token = secrets.token_hex(32)
    now = datetime.now()
    expires_at = (now + timedelta(hours=SESSION_EXPIRATION_HOURS)).isoformat()
    
    cursor.execute(
        """
        INSERT INTO sessions (token, user_id, expires_at, created_at)
        VALUES (?, ?, ?, ?)
        """,
        (token, user['id'], expires_at, now.isoformat())
    )
    conn.commit()
    
    return {
        "token": token,
        "expires_at": expires_at,
        "user": {
            "id": user['id'],
            "username": user['username'],
            "email": user['email'],
            "full_name": user['full_name'],
            "role": user['role'],
            "phone": user['phone'] or "",
            "delivery_street": user['delivery_street'] or "",
            "delivery_city": user['delivery_city'] or "",
            "delivery_state": user['delivery_state'] or "",
            "delivery_pin_code": user['delivery_pin_code'] or "",
            "created_at": user['created_at']
        }
    }

def get_current_user(conn: sqlite3.Connection, token: str) -> dict | None:
    """Retrieves authenticated user given an active session token."""
    if not token:
        return None
    cursor = conn.cursor()
    cursor.execute(
        """
        SELECT u.id, u.username, u.email, u.full_name, u.role,
               u.phone, u.delivery_street, u.delivery_city, u.delivery_state, u.delivery_pin_code,
               u.created_at, s.expires_at
        FROM sessions s
        JOIN users u ON s.user_id = u.id
        WHERE s.token = ?
        """,
        (token,)
    )
    row = cursor.fetchone()
    if not row:
        return None
    
    # Check expiration
    expires_at = datetime.fromisoformat(row['expires_at'])
    if datetime.now() > expires_at:
        # Clean up expired session
        cursor.execute("DELETE FROM sessions WHERE token = ?", (token,))
        conn.commit()
        return None
    
    return {
        "id": row['id'],
        "username": row['username'],
        "email": row['email'],
        "full_name": row['full_name'],
        "role": row['role'],
        "phone": row['phone'] or "",
        "delivery_street": row['delivery_street'] or "",
        "delivery_city": row['delivery_city'] or "",
        "delivery_state": row['delivery_state'] or "",
        "delivery_pin_code": row['delivery_pin_code'] or "",
        "created_at": row['created_at']
    }

def create_user_with_hash(
    conn: sqlite3.Connection, username: str, email: str, pwd_hash: str, salt_hex: str,
    full_name: str, role: str = 'customer',
    phone: str = None, delivery_street: str = None,
    delivery_city: str = None, delivery_state: str = None, delivery_pin_code: str = None
) -> dict:
    """Creates a user directly from pre-hashed password credentials (used after OTP verification)."""
    if role not in ('admin', 'staff', 'customer'):
        raise ValueError("Role must be 'admin', 'staff', or 'customer'")
    now_iso = datetime.now().isoformat()
    cursor = conn.cursor()
    try:
        cursor.execute(
            """
            INSERT INTO users (
                username, email, password_hash, salt, full_name, role,
                phone, delivery_street, delivery_city, delivery_state, delivery_pin_code,
                created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                username.strip(), email.strip().lower(), pwd_hash, salt_hex, full_name.strip(), role,
                (phone or "").strip() or None,
                (delivery_street or "").strip() or None,
                (delivery_city or "").strip() or None,
                (delivery_state or "").strip() or None,
                (delivery_pin_code or "").strip() or None,
                now_iso
            )
        )
        user_id = cursor.lastrowid
        conn.commit()
        return {
            "id": user_id,
            "username": username.strip(),
            "email": email.strip().lower(),
            "full_name": full_name.strip(),
            "role": role,
            "phone": (phone or "").strip() or "",
            "delivery_street": (delivery_street or "").strip() or "",
            "delivery_city": (delivery_city or "").strip() or "",
            "delivery_state": (delivery_state or "").strip() or "",
            "delivery_pin_code": (delivery_pin_code or "").strip() or "",
            "created_at": now_iso
        }
    except sqlite3.IntegrityError as e:
        if "users.username" in str(e):
            raise ValueError(f"Username '{username}' already exists")
        elif "users.email" in str(e):
            raise ValueError(f"Email '{email}' already registered")
        raise e


def create_session_for_user(conn: sqlite3.Connection, user_id: int) -> dict | None:
    """Issues a fresh session token for an already-verified user ID."""
    cursor = conn.cursor()
    cursor.execute(
        """
        SELECT id, username, email, full_name, role,
               phone, delivery_street, delivery_city, delivery_state, delivery_pin_code, created_at
        FROM users WHERE id = ?
        """,
        (user_id,)
    )
    user = cursor.fetchone()
    if not user:
        return None
    token = secrets.token_hex(32)
    now = datetime.now()
    expires_at = (now + timedelta(hours=SESSION_EXPIRATION_HOURS)).isoformat()
    cursor.execute(
        "INSERT INTO sessions (token, user_id, expires_at, created_at) VALUES (?, ?, ?, ?)",
        (token, user["id"], expires_at, now.isoformat())
    )
    conn.commit()
    return {
        "token": token,
        "expires_at": expires_at,
        "user": {
            "id": user["id"],
            "username": user["username"],
            "email": user["email"],
            "full_name": user["full_name"],
            "role": user["role"],
            "phone": user["phone"] or "",
            "delivery_street": user["delivery_street"] or "",
            "delivery_city": user["delivery_city"] or "",
            "delivery_state": user["delivery_state"] or "",
            "delivery_pin_code": user["delivery_pin_code"] or "",
            "created_at": user["created_at"]
        }
    }


def invalidate_user_sessions(conn: sqlite3.Connection, user_id: int) -> int:
    """Invalidates all active session tokens belonging to user_id (e.g. after password reset)."""
    cursor = conn.cursor()
    cursor.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
    return cursor.rowcount


def logout_user(conn: sqlite3.Connection, token: str) -> bool:
    """Terminates session by invalidating the token."""
    cursor = conn.cursor()
    cursor.execute("DELETE FROM sessions WHERE token = ?", (token,))
    conn.commit()
    return True
