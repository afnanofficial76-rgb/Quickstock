"""
Intelligent Purchase Recommendation Engine.
Calculates optimal replenishment quantities using ML demand forecasts, supplier lead times,
safety stocks, and current inventory levels.
Includes approval workflow before creating purchase orders.
"""

import sqlite3
import math
from datetime import datetime, timedelta
from .ml_engine import generate_demand_forecast, get_product_daily_sales

def calculate_product_recommendation(conn: sqlite3.Connection, product_id: int) -> dict:
    """
    Computes reorder recommendation for a single product using the formula:
    Target Stock = Expected Demand During Planning Period + Safety Stock
    Recommended Purchase = max(0, Target Stock - Current Stock - Incoming Stock)
    """
    cursor = conn.cursor()
    cursor.execute(
        """
        SELECT 
            p.id, p.sku, p.name, p.selling_price, p.purchase_cost,
            p.current_stock, p.min_stock, p.safety_stock,
            p.supplier_lead_time_days, p.supplier_id,
            s.name AS supplier_name, s.lead_time_days AS sup_lead_time
        FROM products p
        LEFT JOIN suppliers s ON p.supplier_id = s.id
        WHERE p.id = ?
        """,
        (product_id,)
    )
    prod = cursor.fetchone()
    if not prod:
        raise ValueError(f"Product {product_id} not found")
        
    lead_time = prod["supplier_lead_time_days"] or prod["sup_lead_time"] or 3
    # Planning period covers supplier lead time + 3 buffer days (minimum 7 days)
    planning_period = max(7, lead_time + 3)
    
    # Calculate incoming confirmed stock from pending purchases
    cursor.execute(
        """
        SELECT COALESCE(SUM(pi.quantity), 0) AS incoming
        FROM purchase_items pi
        JOIN purchases pur ON pi.purchase_id = pur.id
        WHERE pi.product_id = ? AND pur.status = 'pending'
        """,
        (product_id,)
    )
    incoming_stock = int(cursor.fetchone()["incoming"])
    
    # Generate or fetch ML forecast for planning period
    forecast_result = generate_demand_forecast(conn, product_id, horizon_days=7 if planning_period <= 7 else (14 if planning_period <= 14 else 30))
    
    if forecast_result["success"]:
        # Calculate daily demand rate and expected demand over planning period
        daily_rate = forecast_result["daily_average_demand"]
        expected_demand = round(daily_rate * planning_period, 1)
    else:
        # Fallback to simple historical average if insufficient data for ML model
        sales = get_product_daily_sales(conn, product_id)
        if sales:
            avg_daily = sum(r["quantity"] for r in sales) / len(sales)
            expected_demand = round(avg_daily * planning_period, 1)
        else:
            expected_demand = float(prod["min_stock"])
            
    current_stock = prod["current_stock"]
    safety_stock = prod["safety_stock"]
    
    # Formula:
    # Target Stock = Expected Demand During Planning Period + Safety Stock
    target_stock = round(expected_demand + safety_stock)
    
    # Recommended Purchase Quantity = max(0, Target Stock - Current Stock - Incoming Confirmed Stock)
    recommended_qty = max(0, int(math.ceil(target_stock - current_stock - incoming_stock)))
    
    # Status determination
    if current_stock == 0:
        reorder_status = "CRITICAL_OUT_OF_STOCK"
    elif current_stock < prod["min_stock"]:
        reorder_status = "LOW_STOCK_REORDER"
    elif recommended_qty > 0:
        reorder_status = "REORDER_RECOMMENDED"
    else:
        reorder_status = "STOCK_ADEQUATE"
        
    estimated_cost = round(recommended_qty * prod["purchase_cost"], 2)
    now_iso = datetime.now().isoformat()
    
    # Insert or update recommendation record
    cursor.execute(
        """
        SELECT id FROM purchase_recommendations
        WHERE product_id = ? AND status = 'pending'
        """,
        (product_id,)
    )
    existing = cursor.fetchone()
    
    if existing:
        cursor.execute(
            """
            UPDATE purchase_recommendations
            SET current_stock = ?, lead_time_days = ?, safety_stock = ?,
                forecasted_demand = ?, incoming_stock = ?, recommended_quantity = ?,
                notes = ?, created_at = ?
            WHERE id = ?
            """,
            (
                current_stock, lead_time, safety_stock, expected_demand, incoming_stock,
                recommended_qty, f"Status: {reorder_status}", now_iso, existing["id"]
            )
        )
        rec_id = existing["id"]
    else:
        cursor.execute(
            """
            INSERT INTO purchase_recommendations (
                product_id, current_stock, lead_time_days, safety_stock,
                forecasted_demand, incoming_stock, recommended_quantity, status,
                notes, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?)
            """,
            (
                product_id, current_stock, lead_time, safety_stock,
                expected_demand, incoming_stock, recommended_qty,
                f"Status: {reorder_status}", now_iso
            )
        )
        rec_id = cursor.lastrowid
        
    conn.commit()
    
    return {
        "id": rec_id,
        "product_id": product_id,
        "product_name": prod["name"],
        "sku": prod["sku"],
        "supplier_id": prod["supplier_id"],
        "supplier_name": prod["supplier_name"] or "Default Supplier",
        "current_stock": current_stock,
        "lead_time_days": lead_time,
        "safety_stock": safety_stock,
        "planning_period_days": planning_period,
        "forecasted_demand": expected_demand,
        "incoming_stock": incoming_stock,
        "target_stock": target_stock,
        "recommended_quantity": recommended_qty,
        "purchase_cost": prod["purchase_cost"],
        "estimated_total_cost": estimated_cost,
        "reorder_status": reorder_status,
        "created_at": now_iso
    }

def generate_all_recommendations(conn: sqlite3.Connection) -> list[dict]:
    """Generates recommendations for all active products."""
    cursor = conn.cursor()
    cursor.execute("SELECT id FROM products ORDER BY name ASC")
    products = cursor.fetchall()
    
    recommendations = []
    for p in products:
        rec = calculate_product_recommendation(conn, p["id"])
        recommendations.append(rec)
    return recommendations

def approve_recommendation(conn: sqlite3.Connection, rec_id: int, user_id: int, approved_qty: int = None) -> dict:
    """
    Approves a recommendation, converts it into a pending Purchase Order,
    and updates recommendation status to 'ordered'.
    """
    cursor = conn.cursor()
    cursor.execute(
        """
        SELECT r.*, p.name AS product_name, p.sku, p.purchase_cost, p.supplier_id, p.supplier_lead_time_days
        FROM purchase_recommendations r
        JOIN products p ON r.product_id = p.id
        WHERE r.id = ?
        """,
        (rec_id,)
    )
    rec = cursor.fetchone()
    if not rec:
        raise ValueError(f"Recommendation {rec_id} not found")
        
    qty_to_order = approved_qty if approved_qty is not None and approved_qty > 0 else rec["recommended_quantity"]
    if qty_to_order <= 0:
        raise ValueError("Cannot approve purchase order with 0 quantity")
        
    now = datetime.now()
    now_iso = now.isoformat()
    supplier_id = rec["supplier_id"]
    if not supplier_id:
        # Default to first supplier if none linked
        cursor.execute("SELECT id FROM suppliers LIMIT 1")
        first_sup = cursor.fetchone()
        supplier_id = first_sup["id"] if first_sup else 1
        
    lead_time = rec["supplier_lead_time_days"] or 3
    expected_delivery = (now + timedelta(days=lead_time)).strftime("%Y-%m-%d")
    
    # Generate unique PO number
    po_number = f"PO-{now.strftime('%Y%m%d')}-{rec_id:04d}"
    unit_cost = rec["purchase_cost"]
    total_cost = round(qty_to_order * unit_cost, 2)
    
    # Create Purchase Record
    cursor.execute(
        """
        INSERT INTO purchases (po_number, supplier_id, user_id, status, total_cost, order_date, expected_delivery_date, notes, created_at)
        VALUES (?, ?, ?, 'pending', ?, ?, ?, ?, ?)
        """,
        (
            po_number, supplier_id, user_id, total_cost,
            now.strftime("%Y-%m-%d"), expected_delivery,
            f"Generated from AI Purchase Recommendation #{rec_id}", now_iso
        )
    )
    purchase_id = cursor.lastrowid
    
    # Create Purchase Item
    cursor.execute(
        """
        INSERT INTO purchase_items (purchase_id, product_id, quantity, unit_cost, subtotal)
        VALUES (?, ?, ?, ?, ?)
        """,
        (purchase_id, rec["product_id"], qty_to_order, unit_cost, total_cost)
    )
    
    # Update Recommendation status
    cursor.execute(
        """
        UPDATE purchase_recommendations
        SET status = 'ordered', approved_quantity = ?, reviewed_by = ?, reviewed_at = ?, notes = ?
        WHERE id = ?
        """,
        (qty_to_order, user_id, now_iso, f"Approved & Ordered via {po_number}", rec_id)
    )
    
    conn.commit()
    
    return {
        "success": True,
        "recommendation_id": rec_id,
        "purchase_id": purchase_id,
        "po_number": po_number,
        "ordered_quantity": qty_to_order,
        "total_cost": total_cost,
        "expected_delivery_date": expected_delivery
    }

def reject_recommendation(conn: sqlite3.Connection, rec_id: int, user_id: int, reason: str = "") -> dict:
    """Rejects a recommendation with administrator reason."""
    cursor = conn.cursor()
    now_iso = datetime.now().isoformat()
    cursor.execute(
        """
        UPDATE purchase_recommendations
        SET status = 'rejected', reviewed_by = ?, reviewed_at = ?, notes = ?
        WHERE id = ?
        """,
        (user_id, now_iso, f"Rejected: {reason}", rec_id)
    )
    conn.commit()
    return {"success": True, "recommendation_id": rec_id, "status": "rejected"}
