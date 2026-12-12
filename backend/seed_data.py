"""
Demonstration dataset generator.
Generates 60 days of realistic daily retail sales for 10 everyday products
commonly sold in local grocery and kirana stores.
Priced in Indian Rupees (₹).
Explicitly labeled: SIMULATED DEMONSTRATION DATA.
"""

import math
import random
import sqlite3
from datetime import datetime, timedelta
import os
import csv
from .database import get_db_connection, init_db
from .auth import create_user
from .ml_engine import train_and_evaluate_product, generate_demand_forecast
from .recommendation_engine import generate_all_recommendations
from .alert_engine import scan_and_generate_alerts

def seed_database(conn: sqlite3.Connection = None, num_days: int = 60):
    """Populates database with 10 everyday grocery products and 60 days of retail sales in INR (₹)."""
    should_close = False
    if conn is None:
        init_db()
        conn = get_db_connection()
        should_close = True
        
    cursor = conn.cursor()
    
    # 1. Create Default Users (Admin and Staff)
    cursor.execute("SELECT COUNT(*) AS cnt FROM users")
    if cursor.fetchone()["cnt"] == 0:
        create_user(conn, "admin", "admin@supermarket.com", "admin123", "Store Manager (Admin)", "admin")
        create_user(conn, "staff", "staff@supermarket.com", "staff123", "Cashier Counter (Staff)", "staff")
        print("Created default admin and staff accounts.")
        
    cursor.execute("SELECT id FROM users WHERE role = 'admin' LIMIT 1")
    admin_id = cursor.fetchone()["id"]
    
    # 2. Daily Kirana / Grocery Categories
    categories = [
        ("Dairy", "Fresh milk, curd, paneer, and butter"),
        ("Groceries & Staples", "Atta, rice, dal, and everyday grains"),
        ("Beverages", "Packaged water, tea, and everyday drinks"),
        ("Snacks & Bakery", "Biscuits, cookies, and packaged snacks"),
        ("Cooking Essentials", "Edible oils, sugar, and salt"),
        ("Personal Care", "Bathing soaps, toothpastes, and detergents")
    ]
    cat_map = {}
    for name, desc in categories:
        cursor.execute("SELECT id FROM categories WHERE name = ?", (name,))
        row = cursor.fetchone()
        if row:
            cat_map[name] = row["id"]
        else:
            cursor.execute("INSERT INTO categories (name, description, created_at) VALUES (?, ?, ?)",
                           (name, desc, datetime.now().isoformat()))
            cat_map[name] = cursor.lastrowid
            
    # 3. Local Suppliers & Distributors (with lead times in days)
    suppliers = [
        ("Amul Dairy Cooperative", "Ramesh Patel", "orders@amuldairy.in", "+91-98200-11223", "GIDC Estate, Anand", 2),
        ("Shreeram Grain & Dal Wholesalers", "Suresh Gupta", "sales@shreeramtraders.in", "+91-98100-44556", "APMC Grain Market, Navi Mumbai", 3),
        ("Bisleri Water Depot", "Kiran Verma", "supply@bisleribev.in", "+91-98300-77889", "MIDC Industrial Area, Pune", 2),
        ("Parle Products Agency", "Anand Kulkarni", "b2b@parledistributors.in", "+91-98400-33445", "Parle Depot, Vile Parle, Mumbai", 3),
        ("Fortune Cooking Oils & Spices", "Manish Shah", "dispatch@fortuneagri.in", "+91-98500-66778", "Cotton Green Depot, Mumbai", 4)
    ]
    sup_map = {}
    for name, c_name, email, phone, addr, lead_time in suppliers:
        cursor.execute("SELECT id FROM suppliers WHERE name = ?", (name,))
        row = cursor.fetchone()
        if row:
            sup_map[name] = row["id"]
        else:
            cursor.execute(
                """
                INSERT INTO suppliers (name, contact_name, email, phone, address, lead_time_days, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (name, c_name, email, phone, addr, lead_time, datetime.now().isoformat())
            )
            sup_map[name] = cursor.lastrowid
            
    # 4. Exactly 10 Everyday Daily-Use Products (Priced realistically in Indian Rupees ₹)
    now_iso = datetime.now().isoformat()
    now_dt = datetime.now()
    expiry_soon = (now_dt + timedelta(days=4)).strftime("%Y-%m-%d")
    expiry_far = (now_dt + timedelta(days=90)).strftime("%Y-%m-%d")
    
    # Format: (SKU, Name, Category, Price ₹, Cost ₹, Stock, Min, Safety, Supplier, LeadTime, Expiry, DailyVelocity)
    products_def = [
        ("SKU-MLK-01", "Fresh Cow Milk 1L Pouch", "Dairy", 64.0, 52.0, 8, 20, 25, "Amul Dairy Cooperative", 2, expiry_soon, 28), # LOW STOCK!
        ("SKU-RIC-01", "Premium Basmati Rice 1kg", "Groceries & Staples", 110.0, 90.0, 45, 15, 20, "Shreeram Grain & Dal Wholesalers", 3, None, 14),
        ("SKU-WTR-01", "Packaged Mineral Water 1L Bottle", "Beverages", 20.0, 14.0, 0, 25, 30, "Bisleri Water Depot", 2, None, 35), # OUT OF STOCK!
        ("SKU-BIS-01", "Glucose Biscuits 250g Family Pack", "Snacks & Bakery", 30.0, 24.0, 60, 20, 25, "Parle Products Agency", 3, expiry_far, 26),
        ("SKU-ATA-01", "Chakki Fresh Whole Wheat Atta 5kg", "Groceries & Staples", 220.0, 185.0, 32, 10, 15, "Shreeram Grain & Dal Wholesalers", 3, None, 8),
        ("SKU-OIL-01", "Refined Sunflower Cooking Oil 1L", "Cooking Essentials", 145.0, 125.0, 28, 12, 16, "Fortune Cooking Oils & Spices", 4, None, 10),
        ("SKU-DAL-01", "Unpolished Toor Dal 1kg", "Groceries & Staples", 160.0, 135.0, 36, 12, 18, "Shreeram Grain & Dal Wholesalers", 3, None, 11),
        ("SKU-SGR-01", "Refined Pure White Sugar 1kg", "Cooking Essentials", 45.0, 38.0, 55, 20, 25, "Shreeram Grain & Dal Wholesalers", 3, None, 19),
        ("SKU-TEA-01", "Premium CTC Masala Tea 250g", "Beverages", 120.0, 95.0, 30, 10, 15, "Bisleri Water Depot", 2, expiry_far, 12),
        ("SKU-SOP-01", "Herbal Neem Bathing Soap 125g", "Personal Care", 40.0, 30.0, 48, 15, 20, "Parle Products Agency", 3, None, 15)
    ]
    
    prod_id_map = {}
    base_velocities = {}
    
    for sku, name, cat_name, price, cost, stock, min_stk, safety, sup_name, lead_time, expiry, base_v in products_def:
        cursor.execute("SELECT id FROM products WHERE sku = ?", (sku,))
        row = cursor.fetchone()
        if row:
            p_id = row["id"]
            # Update price, cost, stock to new ₹ values
            cursor.execute(
                """
                UPDATE products
                SET name = ?, category_id = ?, selling_price = ?, purchase_cost = ?,
                    current_stock = ?, min_stock = ?, safety_stock = ?,
                    supplier_lead_time_days = ?, expiry_date = ?, updated_at = ?
                WHERE id = ?
                """,
                (name, cat_map[cat_name], price, cost, stock, min_stk, safety, lead_time, expiry, now_iso, p_id)
            )
        else:
            cursor.execute(
                """
                INSERT INTO products (
                    sku, name, category_id, description, selling_price, purchase_cost,
                    current_stock, min_stock, safety_stock, supplier_id,
                    supplier_lead_time_days, expiry_date, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    sku, name, cat_map[cat_name], f"Everyday kirana essential: {name}",
                    price, cost, stock, min_stk, safety, sup_map[sup_name],
                    lead_time, expiry, now_iso, now_iso
                )
            )
            p_id = cursor.lastrowid
            
            # Initial inventory transaction
            cursor.execute(
                """
                INSERT INTO inventory_transactions (
                    product_id, user_id, transaction_type, quantity_change,
                    previous_stock, new_stock, reference_id, notes, timestamp
                )
                VALUES (?, ?, 'initial_stock', ?, 0, ?, 'INITIAL-INR', 'Opening store inventory balance', ?)
                """,
                (p_id, admin_id, stock, stock, now_iso)
            )
            
        prod_id_map[sku] = (p_id, price)
        base_velocities[p_id] = (base_v, price)
        
    conn.commit()
    
    # 5. Check if sales records already exist
    cursor.execute("SELECT COUNT(*) AS cnt FROM sales")
    existing_sales_count = cursor.fetchone()["cnt"]
    
    if existing_sales_count < 55:
        cursor.execute("DELETE FROM sale_items")
        cursor.execute("DELETE FROM sales")
        conn.commit()
        print(f"Generating clean {num_days}-day daily retail sales history in Indian Rupees (₹)...")
        random.seed(42) # Deterministic realistic seed
        
        start_date = now_dt - timedelta(days=num_days)
        sale_counter = 1
        
        for day_offset in range(num_days):
            current_day = start_date + timedelta(days=day_offset)
            date_str = current_day.strftime("%Y-%m-%d")
            dow = current_day.weekday() # 0 = Monday, 6 = Sunday
            day_num = current_day.day
            
            # Weekend grocery shopping bump (Sat +30%, Sun +25%)
            if dow == 5:
                dow_mult = 1.30
            elif dow == 6:
                dow_mult = 1.25
            else:
                dow_mult = 0.95
                
            # Month-start grocery stocking cycle (Days 1 to 5 +20%)
            salary_mult = 1.20 if day_num <= 5 else 1.0
            
            daily_invoice = f"INV-{current_day.strftime('%Y%m%d')}-{sale_counter:04d}"
            sale_counter += 1
            
            day_total = 0.0
            day_items = []
            
            for p_id, (base_v, unit_price) in base_velocities.items():
                is_promo = 1 if (random.random() < 0.06) else 0
                promo_mult = 1.35 if is_promo else 1.0
                
                expected_q = base_v * dow_mult * salary_mult * promo_mult
                actual_qty = max(1, int(round(random.gauss(expected_q, max(1.2, expected_q * 0.12)))))
                
                effective_price = round(unit_price * 0.95, 2) if is_promo else unit_price
                subtotal = round(actual_qty * effective_price, 2)
                day_total += subtotal
                
                day_items.append((p_id, actual_qty, effective_price, subtotal))
                
            cursor.execute(
                """
                INSERT INTO sales (invoice_number, user_id, customer_name, total_amount, sale_date, notes, created_at)
                VALUES (?, ?, 'Daily Store Customer', ?, ?, 'Daily grocery sale transaction (₹)', ?)
                """,
                (daily_invoice, admin_id, round(day_total, 2), date_str, current_day.isoformat())
            )
            s_id = cursor.lastrowid
            
            for p_id, qty, prc, subtot in day_items:
                cursor.execute(
                    """
                    INSERT INTO sale_items (sale_id, product_id, quantity, unit_price, subtotal)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (s_id, p_id, qty, prc, subtot)
                )
                
        conn.commit()
        print(f"Generated {num_days} days of clean daily sales records.")
        
    # 6. Train ML Models for the 10 products
    print(f"Training ML models on {num_days}-day chronological sales and auto-predicting thresholds...")
    cursor.execute("SELECT id FROM products")
    all_prods = cursor.fetchall()
    for p in all_prods:
        train_and_evaluate_product(conn, p["id"])
        generate_demand_forecast(conn, p["id"], horizon_days=7)
        
    # 7. Generate Purchase Recommendations
    print("Generating intelligent purchase recommendations...")
    generate_all_recommendations(conn)
    
    # 8. Generate Alerts & Notifications
    print("Scanning and generating stock alerts...")
    scan_and_generate_alerts(conn)
    
    # 9. Create Sample CSV Template file in INR
    create_sample_csv_template()
    
    if should_close:
        conn.close()
    print("10-Product INR (₹) database setup and ML pipeline completed successfully!")

def create_sample_csv_template():
    """Generates sample CSV for sales import in Indian Rupees (₹)."""
    template_path = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "data", "sample_sales_template.csv"
    )
    os.makedirs(os.path.dirname(template_path), exist_ok=True)
    
    rows = [
        ["date", "sku", "product_name", "quantity", "selling_price", "is_promoted"],
        ["2026-11-01", "SKU-MLK-01", "Fresh Cow Milk 1L Pouch", "32", "64.00", "0"],
        ["2026-11-01", "SKU-RIC-01", "Premium Basmati Rice 1kg", "15", "110.00", "0"],
        ["2026-11-01", "SKU-BIS-01", "Glucose Biscuits 250g Family Pack", "28", "30.00", "0"],
        ["2026-11-02", "SKU-WTR-01", "Packaged Mineral Water 1L Bottle", "40", "20.00", "0"],
        ["2026-11-02", "SKU-ATA-01", "Chakki Fresh Whole Wheat Atta 5kg", "9", "220.00", "0"],
        ["2026-11-02", "SKU-OIL-01", "Refined Sunflower Cooking Oil 1L", "12", "145.00", "0"],
        ["2026-11-03", "SKU-DAL-01", "Unpolished Toor Dal 1kg", "14", "160.00", "0"],
        ["2026-11-03", "SKU-SGR-01", "Refined Pure White Sugar 1kg", "22", "45.00", "0"]
    ]
    with open(template_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerows(rows)

if __name__ == "__main__":
    seed_database()
