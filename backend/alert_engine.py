"""
Alerts and Notification Engine.
Detects low stock, stockouts, demand surges, and expiration risks.
Includes deduplication so unresolved issues do not flood the notifications table.
"""

import sqlite3
from datetime import datetime, timedelta

def scan_and_generate_alerts(conn: sqlite3.Connection) -> list[dict]:
    """
    Scans entire product database and demand forecasts to generate alerts.
    Does not duplicate unread alerts for the same product and alert_type.
    """
    cursor = conn.cursor()
    now_iso = datetime.now().isoformat()
    today_str = datetime.now().strftime("%Y-%m-%d")
    expiry_threshold_str = (datetime.now() + timedelta(days=7)).strftime("%Y-%m-%d")
    
    generated_alerts = []
    
    # 1. Check for Out-of-stock and Low-stock
    cursor.execute(
        """
        SELECT id, sku, name, current_stock, min_stock, expiry_date
        FROM products
        """
    )
    products = cursor.fetchall()
    
    for prod in products:
        p_id = prod["id"]
        stock = prod["current_stock"]
        min_stk = prod["min_stock"]
        
        # Check Out of Stock
        if stock == 0:
            _create_alert_if_not_exists(
                conn, p_id, "out_of_stock", "critical",
                f"Stockout: {prod['name']}",
                f"{prod['name']} (SKU: {prod['sku']}) is completely out of stock! Immediate reorder required.",
                now_iso, generated_alerts
            )
        # Check Low Stock
        elif stock <= min_stk:
            _create_alert_if_not_exists(
                conn, p_id, "low_stock", "warning",
                f"Low Stock: {prod['name']}",
                f"{prod['name']} (SKU: {prod['sku']}) has only {stock} units remaining (below threshold of {min_stk}).",
                now_iso, generated_alerts
            )
            
        # Check Expiry Date approaching within 7 days
        if prod["expiry_date"] and prod["expiry_date"] <= expiry_threshold_str:
            _create_alert_if_not_exists(
                conn, p_id, "expiry_warning", "warning",
                f"Approaching Expiry: {prod['name']}",
                f"{prod['name']} (SKU: {prod['sku']}) expires on {prod['expiry_date']}. Consider promotional clearance.",
                now_iso, generated_alerts
            )
            
    # 2. Check for High Demand Shortage from latest 7-day demand forecasts
    cursor.execute(
        """
        SELECT df.product_id, p.name, p.sku, p.current_stock, SUM(df.predicted_quantity) AS next_7d_demand
        FROM demand_forecasts df
        JOIN products p ON df.product_id = p.id
        WHERE df.forecast_period_days = 7
        GROUP BY df.product_id
        HAVING next_7d_demand > p.current_stock
        """
    )
    shortage_rows = cursor.fetchall()
    for row in shortage_rows:
        deficit = round(row["next_7d_demand"] - row["current_stock"])
        _create_alert_if_not_exists(
            conn, row["product_id"], "high_demand_shortage", "critical",
            f"Forecasted Shortage: {row['name']}",
            f"Predicted 7-day demand ({round(row['next_7d_demand'])} units) exceeds current stock ({row['current_stock']} units) by {deficit} units.",
            now_iso, generated_alerts
        )
        
    conn.commit()
    return generated_alerts

def _create_alert_if_not_exists(conn: sqlite3.Connection, product_id: int, alert_type: str, severity: str, title: str, message: str, now_iso: str, alert_list: list):
    """Inserts alert only if an unread alert of the same type for this product does not already exist."""
    cursor = conn.cursor()
    cursor.execute(
        """
        SELECT id FROM notifications
        WHERE product_id = ? AND alert_type = ? AND is_read = 0
        LIMIT 1
        """,
        (product_id, alert_type)
    )
    existing = cursor.fetchone()
    if not existing:
        cursor.execute(
            """
            INSERT INTO notifications (product_id, alert_type, severity, title, message, is_read, created_at)
            VALUES (?, ?, ?, ?, ?, 0, ?)
            """,
            (product_id, alert_type, severity, title, message, now_iso)
        )
        alert_list.append({
            "id": cursor.lastrowid,
            "product_id": product_id,
            "alert_type": alert_type,
            "severity": severity,
            "title": title,
            "message": message
        })

def mark_notification_read(conn: sqlite3.Connection, notif_id: int) -> bool:
    """Marks a single alert as read."""
    cursor = conn.cursor()
    cursor.execute("UPDATE notifications SET is_read = 1 WHERE id = ?", (notif_id,))
    conn.commit()
    return cursor.rowcount > 0

def mark_all_notifications_read(conn: sqlite3.Connection) -> int:
    """Marks all unread alerts as read."""
    cursor = conn.cursor()
    cursor.execute("UPDATE notifications SET is_read = 1 WHERE is_read = 0")
    conn.commit()
    return cursor.rowcount

def get_active_notifications(conn: sqlite3.Connection, unread_only: bool = False) -> list[dict]:
    """Fetches notifications with product information."""
    cursor = conn.cursor()
    query = """
        SELECT n.id, n.product_id, n.alert_type, n.severity, n.title, n.message, n.is_read, n.created_at,
               p.name AS product_name, p.sku AS product_sku
        FROM notifications n
        LEFT JOIN products p ON n.product_id = p.id
    """
    if unread_only:
        query += " WHERE n.is_read = 0"
    query += " ORDER BY n.id DESC LIMIT 100"
    
    cursor.execute(query)
    rows = cursor.fetchall()
    return [dict(r) for r in rows]
