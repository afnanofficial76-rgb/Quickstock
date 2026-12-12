"""
Database initialization, connection handling, and schema setup for
AI-Based Inventory Management System.
"""

import sqlite3
import os
import json
from datetime import datetime

DB_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "inventory_system.db")

SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

-- Users / Profiles
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT UNIQUE NOT NULL,
    email TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    salt TEXT NOT NULL,
    full_name TEXT NOT NULL,
    role TEXT NOT NULL CHECK(role IN ('admin', 'staff', 'customer')),
    phone TEXT,
    delivery_street TEXT,
    delivery_city TEXT,
    delivery_state TEXT,
    delivery_pin_code TEXT,
    created_at TEXT NOT NULL
);

-- User Sessions
CREATE TABLE IF NOT EXISTS sessions (
    token TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires_at TEXT NOT NULL,
    created_at TEXT NOT NULL
);

-- Categories
CREATE TABLE IF NOT EXISTS categories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT UNIQUE NOT NULL,
    description TEXT,
    created_at TEXT NOT NULL
);

-- Suppliers
CREATE TABLE IF NOT EXISTS suppliers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    contact_name TEXT,
    email TEXT,
    phone TEXT,
    address TEXT,
    lead_time_days INTEGER NOT NULL DEFAULT 3 CHECK(lead_time_days >= 1),
    created_at TEXT NOT NULL
);

-- Products
CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sku TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    category_id INTEGER NOT NULL REFERENCES categories(id),
    description TEXT,
    selling_price REAL NOT NULL CHECK(selling_price >= 0),
    purchase_cost REAL NOT NULL CHECK(purchase_cost >= 0),
    current_stock INTEGER NOT NULL DEFAULT 0 CHECK(current_stock >= 0),
    min_stock INTEGER NOT NULL DEFAULT 10 CHECK(min_stock >= 0),
    safety_stock INTEGER NOT NULL DEFAULT 15 CHECK(safety_stock >= 0),
    ai_min_stock INTEGER DEFAULT 10,
    ai_safety_stock INTEGER DEFAULT 15,
    ai_lead_time_demand REAL DEFAULT 0,
    ai_demand_sigma REAL DEFAULT 0,
    supplier_id INTEGER REFERENCES suppliers(id),
    supplier_lead_time_days INTEGER NOT NULL DEFAULT 3 CHECK(supplier_lead_time_days >= 1),
    expiry_date TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- Sales
CREATE TABLE IF NOT EXISTS sales (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    invoice_number TEXT UNIQUE NOT NULL,
    user_id INTEGER REFERENCES users(id),
    customer_name TEXT DEFAULT 'Walk-in Customer',
    total_amount REAL NOT NULL DEFAULT 0 CHECK(total_amount >= 0),
    sale_date TEXT NOT NULL,
    notes TEXT,
    created_at TEXT NOT NULL
);

-- Sale Items
CREATE TABLE IF NOT EXISTS sale_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sale_id INTEGER NOT NULL REFERENCES sales(id) ON DELETE CASCADE,
    product_id INTEGER NOT NULL REFERENCES products(id),
    quantity INTEGER NOT NULL CHECK(quantity > 0),
    unit_price REAL NOT NULL CHECK(unit_price >= 0),
    subtotal REAL NOT NULL CHECK(subtotal >= 0)
);

-- Purchases
CREATE TABLE IF NOT EXISTS purchases (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    po_number TEXT UNIQUE NOT NULL,
    supplier_id INTEGER NOT NULL REFERENCES suppliers(id),
    user_id INTEGER REFERENCES users(id),
    status TEXT NOT NULL CHECK(status IN ('pending', 'completed', 'cancelled')) DEFAULT 'pending',
    total_cost REAL NOT NULL DEFAULT 0 CHECK(total_cost >= 0),
    order_date TEXT NOT NULL,
    expected_delivery_date TEXT,
    received_date TEXT,
    notes TEXT,
    created_at TEXT NOT NULL
);

-- Purchase Items
CREATE TABLE IF NOT EXISTS purchase_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    purchase_id INTEGER NOT NULL REFERENCES purchases(id) ON DELETE CASCADE,
    product_id INTEGER NOT NULL REFERENCES products(id),
    quantity INTEGER NOT NULL CHECK(quantity > 0),
    unit_cost REAL NOT NULL CHECK(unit_cost >= 0),
    subtotal REAL NOT NULL CHECK(subtotal >= 0)
);

-- Inventory Transactions (Stock audit trail)
CREATE TABLE IF NOT EXISTS inventory_transactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    user_id INTEGER REFERENCES users(id),
    transaction_type TEXT NOT NULL CHECK(transaction_type IN (
        'sale', 'purchase_receipt', 'manual_addition', 'manual_reduction', 
        'damage', 'return', 'audit_correction', 'initial_stock'
    )),
    quantity_change INTEGER NOT NULL,
    previous_stock INTEGER NOT NULL,
    new_stock INTEGER NOT NULL,
    reference_id TEXT,
    notes TEXT,
    timestamp TEXT NOT NULL
);

-- Demand Forecasts
CREATE TABLE IF NOT EXISTS demand_forecasts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    forecast_date TEXT NOT NULL,
    forecast_period_days INTEGER NOT NULL,
    predicted_quantity REAL NOT NULL,
    model_name TEXT NOT NULL,
    generated_at TEXT NOT NULL
);

-- Purchase Recommendations
CREATE TABLE IF NOT EXISTS purchase_recommendations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    current_stock INTEGER NOT NULL,
    lead_time_days INTEGER NOT NULL,
    safety_stock INTEGER NOT NULL,
    forecasted_demand REAL NOT NULL,
    incoming_stock INTEGER NOT NULL DEFAULT 0,
    recommended_quantity INTEGER NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('pending', 'approved', 'rejected', 'ordered')) DEFAULT 'pending',
    approved_quantity INTEGER,
    notes TEXT,
    created_at TEXT NOT NULL,
    reviewed_by INTEGER REFERENCES users(id),
    reviewed_at TEXT
);

-- Notifications / Low-Stock Alerts
CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER REFERENCES products(id) ON DELETE CASCADE,
    alert_type TEXT NOT NULL CHECK(alert_type IN (
        'out_of_stock', 'low_stock', 'high_demand_shortage', 'reorder_required', 'expiry_warning'
    )),
    severity TEXT NOT NULL CHECK(severity IN ('critical', 'warning', 'info')),
    title TEXT NOT NULL,
    message TEXT NOT NULL,
    is_read INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

-- Model Evaluation Metrics
CREATE TABLE IF NOT EXISTS model_evaluations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER REFERENCES products(id) ON DELETE CASCADE,
    model_name TEXT NOT NULL,
    training_samples INTEGER NOT NULL,
    test_samples INTEGER NOT NULL,
    mae REAL NOT NULL,
    rmse REAL NOT NULL,
    r2_score REAL,
    baseline_mae REAL NOT NULL,
    baseline_rmse REAL NOT NULL,
    trained_at TEXT NOT NULL,
    feature_importance TEXT
);

-- Customer Online Orders
CREATE TABLE IF NOT EXISTS customer_orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_number TEXT UNIQUE NOT NULL,
    tracking_token TEXT NOT NULL,
    idempotency_key TEXT UNIQUE,
    customer_user_id INTEGER REFERENCES users(id),
    customer_name TEXT NOT NULL,
    customer_phone TEXT,
    delivery_street TEXT,
    delivery_city TEXT,
    delivery_state TEXT,
    delivery_pin_code TEXT,
    payment_method TEXT CHECK(payment_method IN ('cod', 'upi')),
    payment_status TEXT DEFAULT 'PENDING',
    razorpay_order_id TEXT,
    razorpay_payment_id TEXT,
    razorpay_refund_id TEXT,
    payment_failure_reason TEXT,
    paid_at TEXT,
    notes TEXT,
    status TEXT NOT NULL CHECK(status IN (
        'pending', 'confirmed', 'processing', 'ready', 'completed', 'cancelled'
    )) DEFAULT 'pending',
    subtotal_amount REAL NOT NULL DEFAULT 0 CHECK(subtotal_amount >= 0),
    total_amount REAL NOT NULL DEFAULT 0 CHECK(total_amount >= 0),
    stock_deducted INTEGER NOT NULL DEFAULT 0 CHECK(stock_deducted IN (0, 1)),
    sale_id INTEGER REFERENCES sales(id),
    updated_by INTEGER REFERENCES users(id),
    order_date TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- Customer Online Order Items
CREATE TABLE IF NOT EXISTS customer_order_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL REFERENCES customer_orders(id) ON DELETE CASCADE,
    product_id INTEGER NOT NULL REFERENCES products(id),
    product_name TEXT NOT NULL,
    sku TEXT NOT NULL,
    quantity INTEGER NOT NULL CHECK(quantity > 0),
    unit_price REAL NOT NULL CHECK(unit_price >= 0),
    subtotal REAL NOT NULL CHECK(subtotal >= 0)
);

-- Shop Configuration Settings
CREATE TABLE IF NOT EXISTS shop_settings (
    setting_key TEXT PRIMARY KEY,
    setting_value TEXT NOT NULL DEFAULT '',
    updated_by INTEGER REFERENCES users(id),
    updated_at TEXT NOT NULL
);

-- Payment Gateway Events (Idempotency & Audit Log)
CREATE TABLE IF NOT EXISTS payment_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER REFERENCES customer_orders(id) ON DELETE CASCADE,
    event_key TEXT UNIQUE NOT NULL,
    event_type TEXT NOT NULL,
    razorpay_order_id TEXT,
    razorpay_payment_id TEXT,
    status TEXT,
    payload_json TEXT,
    created_at TEXT NOT NULL
);

-- OTP Verification Challenges (Hashed, Expiring, Single-Use)
CREATE TABLE IF NOT EXISTS otp_challenges (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    challenge_token TEXT UNIQUE NOT NULL,
    purpose TEXT NOT NULL CHECK(purpose IN ('customer_login', 'customer_register', 'staff_login', 'password_reset')),
    portal TEXT NOT NULL CHECK(portal IN ('customer', 'staff')),
    channel TEXT NOT NULL CHECK(channel IN ('email', 'sms')),
    recipient TEXT NOT NULL,
    user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
    otp_hash TEXT NOT NULL,
    otp_salt TEXT NOT NULL,
    pending_payload_json TEXT,
    attempts INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER NOT NULL DEFAULT 5,
    resend_count INTEGER NOT NULL DEFAULT 0,
    last_sent_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    used_at TEXT,
    created_at TEXT NOT NULL
);

-- Performance Indexes
CREATE INDEX IF NOT EXISTS idx_products_sku ON products(sku);
CREATE INDEX IF NOT EXISTS idx_products_category ON products(category_id);
CREATE INDEX IF NOT EXISTS idx_sales_date ON sales(sale_date);
CREATE INDEX IF NOT EXISTS idx_sale_items_product ON sale_items(product_id);
CREATE INDEX IF NOT EXISTS idx_inventory_tx_product ON inventory_transactions(product_id);
CREATE INDEX IF NOT EXISTS idx_inventory_tx_time ON inventory_transactions(timestamp);
CREATE INDEX IF NOT EXISTS idx_demand_forecasts_product ON demand_forecasts(product_id, forecast_period_days);
CREATE INDEX IF NOT EXISTS idx_recommendations_status ON purchase_recommendations(status);
CREATE INDEX IF NOT EXISTS idx_notifications_read ON notifications(is_read);
CREATE INDEX IF NOT EXISTS idx_customer_orders_status ON customer_orders(status);
CREATE INDEX IF NOT EXISTS idx_customer_orders_number ON customer_orders(order_number);
CREATE INDEX IF NOT EXISTS idx_customer_order_items_order ON customer_order_items(order_id);
CREATE INDEX IF NOT EXISTS idx_payment_events_order ON payment_events(order_id);
CREATE INDEX IF NOT EXISTS idx_otp_challenges_token ON otp_challenges(challenge_token);
CREATE INDEX IF NOT EXISTS idx_otp_challenges_recipient ON otp_challenges(recipient, purpose);
"""

def get_db_connection(db_path=DB_PATH):
    """Establishes SQLite connection with foreign keys and Row factory."""
    conn = sqlite3.connect(db_path, timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn

def init_db(db_path=DB_PATH):
    """Initializes tables, indexes, and applies schema migrations."""
    conn = get_db_connection(db_path)
    try:
        conn.executescript(SCHEMA_SQL)
        conn.commit()

        # Migrate existing products table if columns are missing
        cursor = conn.cursor()
        new_cols = [
            ("ai_min_stock", "INTEGER DEFAULT 10"),
            ("ai_safety_stock", "INTEGER DEFAULT 15"),
            ("ai_lead_time_demand", "REAL DEFAULT 0"),
            ("ai_demand_sigma", "REAL DEFAULT 0")
        ]
        for col_name, col_type in new_cols:
            try:
                cursor.execute(f"ALTER TABLE products ADD COLUMN {col_name} {col_type}")
            except sqlite3.OperationalError:
                pass # column already exists

        # Migrate existing customer_orders table for delivery address, customer account link & Razorpay payment fields
        order_cols = [
            ("customer_user_id", "INTEGER REFERENCES users(id)"),
            ("customer_phone", "TEXT"),
            ("delivery_street", "TEXT"),
            ("delivery_city", "TEXT"),
            ("delivery_state", "TEXT"),
            ("delivery_pin_code", "TEXT"),
            ("payment_method", "TEXT"),
            ("payment_status", "TEXT"),
            ("razorpay_order_id", "TEXT"),
            ("razorpay_payment_id", "TEXT"),
            ("razorpay_refund_id", "TEXT"),
            ("payment_failure_reason", "TEXT"),
            ("paid_at", "TEXT")
        ]
        for col_name, col_type in order_cols:
            try:
                cursor.execute(f"ALTER TABLE customer_orders ADD COLUMN {col_name} {col_type}")
            except sqlite3.OperationalError:
                pass # column already exists

        # Migrate existing users table to allow 'customer' role and saved customer profile fields
        cursor.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='users'")
        users_ddl_row = cursor.fetchone()
        users_ddl = (users_ddl_row["sql"] if users_ddl_row else "") or ""
        if "'customer'" not in users_ddl:
            conn.commit()
            conn.execute("PRAGMA foreign_keys = OFF")
            try:
                conn.execute("BEGIN")
                conn.execute(
                    """
                    CREATE TABLE users_migrated (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        username TEXT UNIQUE NOT NULL,
                        email TEXT UNIQUE NOT NULL,
                        password_hash TEXT NOT NULL,
                        salt TEXT NOT NULL,
                        full_name TEXT NOT NULL,
                        role TEXT NOT NULL CHECK(role IN ('admin', 'staff', 'customer')),
                        phone TEXT,
                        delivery_street TEXT,
                        delivery_city TEXT,
                        delivery_state TEXT,
                        delivery_pin_code TEXT,
                        created_at TEXT NOT NULL
                    )
                    """
                )
                conn.execute(
                    """
                    INSERT INTO users_migrated (id, username, email, password_hash, salt, full_name, role, created_at)
                    SELECT id, username, email, password_hash, salt, full_name, role, created_at FROM users
                    """
                )
                conn.execute("DROP TABLE users")
                conn.execute("ALTER TABLE users_migrated RENAME TO users")
                conn.commit()
            except Exception:
                if conn.in_transaction:
                    conn.rollback()
                raise
            finally:
                conn.execute("PRAGMA foreign_keys = ON")

        user_profile_cols = [
            ("phone", "TEXT"),
            ("delivery_street", "TEXT"),
            ("delivery_city", "TEXT"),
            ("delivery_state", "TEXT"),
            ("delivery_pin_code", "TEXT")
        ]
        for col_name, col_type in user_profile_cols:
            try:
                cursor.execute(f"ALTER TABLE users ADD COLUMN {col_name} {col_type}")
            except sqlite3.OperationalError:
                pass

        # Create customer order & Razorpay lookup indexes after columns are guaranteed to exist
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_customer_orders_user ON customer_orders(customer_user_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_customer_orders_rzp_order ON customer_orders(razorpay_order_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_customer_orders_rzp_payment ON customer_orders(razorpay_payment_id)")

        # Normalize earlier payment_status values into canonical status set
        cursor.execute("UPDATE customer_orders SET payment_status = 'PENDING' WHERE payment_status IN ('pay_on_delivery', 'payment_pending')")
        conn.commit()
    finally:
        conn.close()

if __name__ == "__main__":
    init_db()
    print(f"Database initialized successfully at {DB_PATH}")
