"""
Machine Learning Demand Forecasting Module.
Implements:
1. Feature extraction from daily sales: lag features, rolling statistics, calendar indicators, price & promotions.
2. Chronological train/test split (no future data leakage).
3. Baseline Forecasting Model (7-day Moving Average).
4. Genuine Multi-variate Machine Learning Model (L2 Regularized Ridge Regression with Standardized Features).
5. Comprehensive evaluation (MAE, RMSE, R² score, comparison against baseline).
6. Multi-step recursive forecasting for 7, 14, and 30-day planning horizons.
7. Model persistence and evaluation metrics storage.
"""

import math
import json
import sqlite3
from datetime import datetime, timedelta

# ==========================================
# Pure Python Linear Algebra Utilities
# ==========================================

def matrix_transpose(matrix: list[list[float]]) -> list[list[float]]:
    """Transposes an m x n matrix to n x m."""
    if not matrix or not matrix[0]:
        return []
    rows = len(matrix)
    cols = len(matrix[0])
    return [[matrix[r][c] for r in range(rows)] for c in range(cols)]

def matrix_multiply(a: list[list[float]], b: list[list[float]]) -> list[list[float]]:
    """Multiplies m x k matrix A by k x n matrix B."""
    rows_a = len(a)
    cols_a = len(a[0])
    rows_b = len(b)
    cols_b = len(b[0])
    if cols_a != rows_b:
        raise ValueError(f"Incompatible dimensions for multiplication: {rows_a}x{cols_a} and {rows_b}x{cols_b}")
    
    result = [[0.0] * cols_b for _ in range(rows_a)]
    for i in range(rows_a):
        for k in range(cols_a):
            aik = a[i][k]
            if aik != 0:
                for j in range(cols_b):
                    result[i][j] += aik * b[k][j]
    return result

def matrix_vector_multiply(matrix: list[list[float]], vector: list[float]) -> list[float]:
    """Multiplies m x n matrix by n x 1 vector."""
    rows = len(matrix)
    cols = len(matrix[0])
    if cols != len(vector):
        raise ValueError(f"Matrix cols ({cols}) != Vector length ({len(vector)})")
    return [sum(matrix[r][c] * vector[c] for c in range(cols)) for r in range(rows)]

def invert_matrix_gauss_jordan(matrix: list[list[float]]) -> list[list[float]]:
    """
    Computes inverse of square matrix using Gauss-Jordan elimination
    with partial pivoting for numerical stability.
    """
    n = len(matrix)
    for row in matrix:
        if len(row) != n:
            raise ValueError("Matrix must be square for inversion")
    
    # Augmented matrix [A | I]
    augmented = [
        [float(matrix[i][j]) for j in range(n)] + [1.0 if i == j else 0.0 for j in range(n)]
        for i in range(n)
    ]
    
    for i in range(n):
        # Partial pivoting
        max_row = i
        max_val = abs(augmented[i][i])
        for r in range(i + 1, n):
            if abs(augmented[r][i]) > max_val:
                max_val = abs(augmented[r][i])
                max_row = r
        
        if max_val < 1e-12:
            raise ValueError("Matrix is singular or near-singular, cannot invert")
        
        if max_row != i:
            augmented[i], augmented[max_row] = augmented[max_row], augmented[i]
        
        # Scale pivot row
        pivot = augmented[i][i]
        for c in range(2 * n):
            augmented[i][c] /= pivot
        
        # Eliminate column in other rows
        for r in range(n):
            if r != i:
                factor = augmented[r][i]
                if abs(factor) > 1e-14:
                    for c in range(2 * n):
                        augmented[r][c] -= factor * augmented[i][c]
    
    # Extract right side
    inverse = [[augmented[i][j + n] for j in range(n)] for i in range(n)]
    return inverse

# ==========================================
# Feature Engineering & Dataset Preparation
# ==========================================

FEATURE_NAMES = [
    "sales_lag_1",
    "sales_lag_7",
    "rolling_mean_7",
    "rolling_mean_30",
    "day_of_week",
    "is_weekend",
    "month",
    "selling_price",
    "is_promoted"
]

def extract_sales_features_for_product(daily_records: list[dict]) -> tuple[list[list[float]], list[float], list[float], list[str]]:
    """
    Given sorted chronological daily records [{'date', 'quantity', 'price', 'is_promoted'}]:
    Generates feature vectors, actual targets, baseline predictions (7-day MA), and dates.
    Requires at least 31 records for 30-day rolling lookback.
    """
    if len(daily_records) < 14:
        return [], [], [], []
    
    X = []
    y = []
    baseline_preds = []
    dates = []
    
    # Map index to record
    n = len(daily_records)
    for t in range(7, n):
        # Lag 1
        lag_1 = float(daily_records[t - 1]['quantity'])
        
        # Lag 7 (or fallback to oldest available if t < 7)
        lag_7 = float(daily_records[t - 7]['quantity']) if t >= 7 else lag_1
        
        # 7-day rolling mean
        window_7 = [float(daily_records[t - i]['quantity']) for i in range(1, min(t + 1, 8))]
        roll_7 = sum(window_7) / len(window_7)
        
        # 30-day rolling mean
        window_30 = [float(daily_records[t - i]['quantity']) for i in range(1, min(t + 1, 31))]
        roll_30 = sum(window_30) / len(window_30)
        
        # Calendar features
        dt = datetime.strptime(daily_records[t]['date'], "%Y-%m-%d")
        dow = dt.weekday() # 0 = Monday, 6 = Sunday
        is_wknd = 1.0 if dow in (5, 6) else 0.0
        month = float(dt.month)
        
        price = float(daily_records[t].get('price', 0.0))
        is_promo = float(daily_records[t].get('is_promoted', 0.0))
        
        feat_vector = [
            lag_1,
            lag_7,
            roll_7,
            roll_30,
            float(dow),
            is_wknd,
            month,
            price,
            is_promo
        ]
        
        target = float(daily_records[t]['quantity'])
        
        X.append(feat_vector)
        y.append(target)
        baseline_preds.append(roll_7)
        dates.append(daily_records[t]['date'])
        
    return X, y, baseline_preds, dates

# ==========================================
# Ridge Regression Machine Learning Model
# ==========================================

class RidgeRegressionModel:
    """
    Multivariate Linear Regression with L2 Regularization and Feature Standardization.
    Prevents overfitting on collinear lag features.
    """
    def __init__(self, alpha: float = 1.0):
        self.alpha = alpha
        self.weights: list[float] = []
        self.bias: float = 0.0
        self.feature_means: list[float] = []
        self.feature_stds: list[float] = []
        self.feature_names: list[str] = FEATURE_NAMES
        self.is_trained: bool = False

    def fit(self, X: list[list[float]], y: list[float]):
        if not X or not y or len(X) != len(y):
            raise ValueError("Training dataset is empty or mismatched")
        
        n_samples = len(X)
        n_features = len(X[0])
        
        # Calculate feature means and stds for standardization
        self.feature_means = [sum(X[i][j] for i in range(n_samples)) / n_samples for j in range(n_features)]
        self.feature_stds = []
        for j in range(n_features):
            variance = sum((X[i][j] - self.feature_means[j]) ** 2 for i in range(n_samples)) / n_samples
            std = math.sqrt(variance)
            self.feature_stds.append(std if std > 1e-6 else 1.0)
            
        # Standardize X
        X_scaled = [
            [(X[i][j] - self.feature_means[j]) / self.feature_stds[j] for j in range(n_features)]
            for i in range(n_samples)
        ]
        
        # Add intercept column (1.0) to feature matrix: size n_samples x (n_features + 1)
        X_design = [[1.0] + X_scaled[i] for i in range(n_samples)]
        
        # Compute (X^T * X + lambda * I)
        XT = matrix_transpose(X_design)
        XTX = matrix_multiply(XT, X_design)
        
        # Add L2 penalty to diagonal (excluding intercept at index 0)
        p = n_features + 1
        for j in range(1, p):
            XTX[j][j] += self.alpha
            
        # Invert regularized matrix
        XTX_inv = invert_matrix_gauss_jordan(XTX)
        
        # Compute X^T * y
        XTy = matrix_vector_multiply(XT, y)
        
        # w = (X^T * X + lambda * I)^(-1) * (X^T * y)
        w_all = matrix_vector_multiply(XTX_inv, XTy)
        
        self.bias = w_all[0]
        self.weights = w_all[1:]
        self.is_trained = True

    def predict_one(self, x: list[float]) -> float:
        """Predicts target for a single unscaled feature vector."""
        if not self.is_trained:
            raise RuntimeError("Model has not been trained yet")
        scaled_x = [(x[j] - self.feature_means[j]) / self.feature_stds[j] for j in range(len(x))]
        pred = self.bias + sum(self.weights[j] * scaled_x[j] for j in range(len(scaled_x)))
        return max(0.0, pred) # Demand cannot be negative

    def predict(self, X: list[list[float]]) -> list[float]:
        return [self.predict_one(x) for x in X]

    def get_feature_importances(self) -> dict[str, float]:
        """Returns relative absolute importance of each feature in percentage."""
        if not self.is_trained:
            return {}
        total = sum(abs(w) for w in self.weights)
        if total < 1e-9:
            return {name: 100.0 / len(self.feature_names) for name in self.feature_names}
        return {
            self.feature_names[i]: round((abs(self.weights[i]) / total) * 100, 2)
            for i in range(len(self.feature_names))
        }

# ==========================================
# Metrics Calculation
# ==========================================

def calculate_metrics(y_true: list[float], y_pred: list[float]) -> dict:
    """Calculates MAE, RMSE, and R² score."""
    if not y_true or len(y_true) != len(y_pred):
        return {"mae": 0.0, "rmse": 0.0, "r2": 0.0}
    
    n = len(y_true)
    mae = sum(abs(y_true[i] - y_pred[i]) for i in range(n)) / n
    mse = sum((y_true[i] - y_pred[i]) ** 2 for i in range(n)) / n
    rmse = math.sqrt(mse)
    
    mean_y = sum(y_true) / n
    ss_tot = sum((y_true[i] - mean_y) ** 2 for i in range(n))
    ss_res = sum((y_true[i] - y_pred[i]) ** 2 for i in range(n))
    r2 = 1.0 - (ss_res / ss_tot) if ss_tot > 1e-9 else 0.0
    
    return {
        "mae": round(mae, 3),
        "rmse": round(rmse, 3),
        "r2": round(r2, 3)
    }

# ==========================================
# Orchestrated Training & Multi-Step Forecasting
# ==========================================

def get_product_daily_sales(conn: sqlite3.Connection, product_id: int) -> list[dict]:
    """
    Fetches chronological daily sales records for a product, combining sales & sale_items.
    """
    cursor = conn.cursor()
    cursor.execute(
        """
        SELECT 
            s.sale_date AS date,
            SUM(si.quantity) AS quantity,
            AVG(si.unit_price) AS price,
            0 AS is_promoted
        FROM sale_items si
        JOIN sales s ON si.sale_id = s.id
        WHERE si.product_id = ?
        GROUP BY s.sale_date
        ORDER BY s.sale_date ASC
        """,
        (product_id,)
    )
    rows = cursor.fetchall()
    return [{"date": r["date"], "quantity": r["quantity"], "price": r["price"], "is_promoted": r["is_promoted"]} for r in rows]

def compute_ai_inventory_parameters(conn: sqlite3.Connection, product_id: int, model=None, daily_records=None) -> dict:
    """
    Automatically calculates Dynamic Safety Stock (SS) and Minimum Reorder Point (ROP)
    directly by analyzing past sales history, demand standard deviation (sigma),
    vendor lead time (L), and model forecast error.
    Formula:
        SS_AI = max(2, ceil(1.65 * sigma_D * sqrt(L)))  [95% service level protection against stockouts]
        Lead_Time_Demand = sum(predicted demand over supplier lead time L)
        ROP_AI = ceil(Lead_Time_Demand + SS_AI)
    Updates products table automatically with the ML-derived thresholds, eliminating manual guesswork.
    """
    cursor = conn.cursor()
    cursor.execute("""
        SELECT p.id, p.name, p.sku, p.selling_price, p.supplier_lead_time_days,
               s.lead_time_days AS sup_lead_time
        FROM products p
        LEFT JOIN suppliers s ON p.supplier_id = s.id
        WHERE p.id = ?
    """, (product_id,))
    prod = cursor.fetchone()
    if not prod:
        return {}

    if daily_records is None:
        daily_records = get_product_daily_sales(conn, product_id)

    if not daily_records:
        return {}

    lead_time = prod["supplier_lead_time_days"] or prod["sup_lead_time"] or 3
    quantities = [float(r["quantity"]) for r in daily_records]
    n_days = len(quantities)
    mean_d = sum(quantities) / n_days
    var_d = sum((q - mean_d) ** 2 for q in quantities) / n_days
    sigma_d = math.sqrt(var_d)

    # 95% cycle-service level Z-score (standard inventory replenishment factor)
    z_score = 1.65
    ai_safety_stock = max(2, int(math.ceil(z_score * sigma_d * math.sqrt(lead_time))))

    # Forecast demand across lead time days using Ridge regression model if provided
    lead_time_forecast = 0.0
    if model and hasattr(model, "predict_one") and len(daily_records) >= 7:
        sim_recs = list(daily_records)
        last_dt = datetime.strptime(sim_recs[-1]["date"], "%Y-%m-%d")
        for step in range(1, lead_time + 1):
            t_dt = last_dt + timedelta(days=step)
            lag_1 = float(sim_recs[-1]["quantity"])
            lag_7 = float(sim_recs[-7]["quantity"]) if len(sim_recs) >= 7 else lag_1
            r_7 = sum(float(r["quantity"]) for r in sim_recs[-7:]) / min(len(sim_recs), 7)
            r_30 = sum(float(r["quantity"]) for r in sim_recs[-30:]) / min(len(sim_recs), 30)
            dow = t_dt.weekday()
            is_wk = 1.0 if dow in (5, 6) else 0.0
            mo = float(t_dt.month)
            f_vec = [lag_1, lag_7, r_7, r_30, float(dow), is_wk, mo, float(prod["selling_price"]), 0.0]
            p_step = max(0.0, model.predict_one(f_vec))
            lead_time_forecast += p_step
            sim_recs.append({"date": t_dt.strftime("%Y-%m-%d"), "quantity": p_step, "price": prod["selling_price"], "is_promoted": 0})
    else:
        lead_time_forecast = mean_d * lead_time

    lead_time_demand = round(lead_time_forecast, 1)
    ai_min_stock = max(1, int(math.ceil(lead_time_demand + ai_safety_stock)))

    # Automatically set in database so manual input is never needed
    now_iso = datetime.now().isoformat()
    cursor.execute("""
        UPDATE products
        SET min_stock = ?,
            safety_stock = ?,
            ai_min_stock = ?,
            ai_safety_stock = ?,
            ai_lead_time_demand = ?,
            ai_demand_sigma = ?,
            updated_at = ?
        WHERE id = ?
    """, (ai_min_stock, ai_safety_stock, ai_min_stock, ai_safety_stock, lead_time_demand, round(sigma_d, 2), now_iso, product_id))
    conn.commit()

    return {
        "product_id": product_id,
        "product_name": prod["name"],
        "historical_days_analyzed": n_days,
        "mean_daily_sales": round(mean_d, 2),
        "demand_std_dev": round(sigma_d, 2),
        "vendor_lead_time_days": lead_time,
        "service_level_z": z_score,
        "service_level_pct": 95,
        "ai_safety_stock": ai_safety_stock,
        "ai_lead_time_demand": lead_time_demand,
        "ai_min_stock": ai_min_stock,
        "formula_safety_stock": f"⌈1.65 × {sigma_d:.2f} × √{lead_time}⌉ = {ai_safety_stock} units",
        "formula_min_reorder_point": f"⌈{lead_time_demand} + {ai_safety_stock}⌉ = {ai_min_stock} units"
    }

def train_and_evaluate_product(conn: sqlite3.Connection, product_id: int) -> dict:
    """
    Trains ML model for a product using strictly chronological 80/20 train/test split.
    Compares against 7-day Moving Average baseline.
    Saves evaluation to database and returns evaluation results.
    """
    cursor = conn.cursor()
    cursor.execute("SELECT id, name, sku, selling_price FROM products WHERE id = ?", (product_id,))
    prod = cursor.fetchone()
    if not prod:
        raise ValueError(f"Product {product_id} not found")
        
    daily_records = get_product_daily_sales(conn, product_id)
    
    if len(daily_records) < 14:
        return {
            "success": False,
            "product_id": product_id,
            "product_name": prod["name"],
            "message": f"Insufficient historical sales data ({len(daily_records)} days). Minimum 14 daily sales records required for reliable Machine Learning forecasting.",
            "samples_available": len(daily_records)
        }
        
    X, y, baseline_preds, dates = extract_sales_features_for_product(daily_records)
    if len(X) < 8:
        return {
            "success": False,
            "product_id": product_id,
            "product_name": prod["name"],
            "message": "Not enough feature points after lag transformation. Need additional sales history.",
            "samples_available": len(daily_records)
        }
        
    # Chronological Split: 80% train, 20% test
    split_idx = int(len(X) * 0.8)
    if split_idx >= len(X):
        split_idx = len(X) - 2
    if split_idx < 4:
        split_idx = 4
        
    X_train, y_train = X[:split_idx], y[:split_idx]
    X_test, y_test = X[split_idx:], y[split_idx:]
    baseline_test = baseline_preds[split_idx:]
    
    # Train Ridge Regression ML model
    model = RidgeRegressionModel(alpha=2.0)
    model.fit(X_train, y_train)
    
    # Test predictions
    ml_test_preds = model.predict(X_test)
    
    # Evaluation Metrics
    ml_metrics = calculate_metrics(y_test, ml_test_preds)
    base_metrics = calculate_metrics(y_test, baseline_test)
    importances = model.get_feature_importances()
    
    now_iso = datetime.now().isoformat()
    model_name = "Ridge Regression (Lag + Rolling + Seasonality)"
    
    # Save evaluation into database
    cursor.execute(
        """
        INSERT INTO model_evaluations (
            product_id, model_name, training_samples, test_samples,
            mae, rmse, r2_score, baseline_mae, baseline_rmse, trained_at, feature_importance
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            product_id,
            model_name,
            len(X_train),
            len(X_test),
            ml_metrics["mae"],
            ml_metrics["rmse"],
            ml_metrics["r2"],
            base_metrics["mae"],
            base_metrics["rmse"],
            now_iso,
            json.dumps(importances)
        )
    )
    conn.commit()
    
    # Automatically calculate AI-driven dynamic safety stock and min reorder point
    ai_params = compute_ai_inventory_parameters(conn, product_id, model=model, daily_records=daily_records)

    return {
        "success": True,
        "product_id": product_id,
        "product_name": prod["name"],
        "sku": prod["sku"],
        "model_name": model_name,
        "training_samples": len(X_train),
        "test_samples": len(X_test),
        "ml_mae": ml_metrics["mae"],
        "ml_rmse": ml_metrics["rmse"],
        "ml_r2": ml_metrics["r2"],
        "baseline_mae": base_metrics["mae"],
        "baseline_rmse": base_metrics["rmse"],
        "improvement_pct": round(max(0.0, ((base_metrics["mae"] - ml_metrics["mae"]) / (base_metrics["mae"] + 1e-6)) * 100), 1),
        "feature_importance": importances,
        "ai_inventory_parameters": ai_params,
        "trained_at": now_iso
    }

def generate_demand_forecast(conn: sqlite3.Connection, product_id: int, horizon_days: int = 7) -> dict:
    """
    Generates multi-step recursive demand forecast for 7, 14, or 30 days.
    Simulates recursive feature generation where predicted t feeds into lag features of t+1.
    Saves forecast records into demand_forecasts table.
    """
    if horizon_days not in (7, 14, 30):
        horizon_days = 7
        
    cursor = conn.cursor()
    cursor.execute("SELECT id, name, sku, selling_price, current_stock FROM products WHERE id = ?", (product_id,))
    prod = cursor.fetchone()
    if not prod:
        raise ValueError(f"Product {product_id} not found")
        
    daily_records = get_product_daily_sales(conn, product_id)
    if len(daily_records) < 14:
        return {
            "success": False,
            "product_id": product_id,
            "product_name": prod["name"],
            "message": f"Cannot generate reliable forecast: Insufficient historical sales data ({len(daily_records)} days, minimum 14 required)."
        }
        
    # Prepare features and train on all available history
    X, y, _, _ = extract_sales_features_for_product(daily_records)
    model = RidgeRegressionModel(alpha=1.5)
    model.fit(X, y)
    
    # Starting state for recursive simulation
    sim_records = list(daily_records)
    last_dt = datetime.strptime(sim_records[-1]["date"], "%Y-%m-%d")
    
    forecast_points = []
    now_iso = datetime.now().isoformat()
    
    # Delete prior forecasts for this product and horizon
    cursor.execute("DELETE FROM demand_forecasts WHERE product_id = ? AND forecast_period_days = ?", (product_id, horizon_days))
    
    total_forecasted_demand = 0.0
    
    for step in range(1, horizon_days + 1):
        target_date = last_dt + timedelta(days=step)
        target_date_str = target_date.strftime("%Y-%m-%d")
        
        # Compute dynamic lag and rolling features from sim_records
        lag_1 = float(sim_records[-1]["quantity"])
        lag_7 = float(sim_records[-7]["quantity"]) if len(sim_records) >= 7 else lag_1
        
        recent_7 = [float(r["quantity"]) for r in sim_records[-7:]]
        roll_7 = sum(recent_7) / len(recent_7)
        
        recent_30 = [float(r["quantity"]) for r in sim_records[-30:]]
        roll_30 = sum(recent_30) / len(recent_30)
        
        dow = target_date.weekday()
        is_wknd = 1.0 if dow in (5, 6) else 0.0
        month = float(target_date.month)
        
        feat = [
            lag_1,
            lag_7,
            roll_7,
            roll_30,
            float(dow),
            is_wknd,
            month,
            float(prod["selling_price"]),
            0.0 # promo
        ]
        
        pred_qty = round(model.predict_one(feat), 2)
        total_forecasted_demand += pred_qty
        
        forecast_points.append({
            "date": target_date_str,
            "predicted_quantity": pred_qty,
            "day_of_week": target_date.strftime("%A")
        })
        
        # Save to demand_forecasts table
        cursor.execute(
            """
            INSERT INTO demand_forecasts (product_id, forecast_date, forecast_period_days, predicted_quantity, model_name, generated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (product_id, target_date_str, horizon_days, pred_qty, "Ridge Regression", now_iso)
        )
        
        # Feed prediction back into simulation history for step + 1
        sim_records.append({
            "date": target_date_str,
            "quantity": pred_qty,
            "price": prod["selling_price"],
            "is_promoted": 0
        })
        
    conn.commit()
    
    # Retrieve latest model evaluation for this product
    cursor.execute(
        """
        SELECT mae, rmse, r2_score, baseline_mae, baseline_rmse, trained_at
        FROM model_evaluations
        WHERE product_id = ?
        ORDER BY id DESC LIMIT 1
        """,
        (product_id,)
    )
    eval_row = cursor.fetchone()
    eval_data = dict(eval_row) if eval_row else {
        "mae": "N/A", "rmse": "N/A", "r2_score": "N/A", "baseline_mae": "N/A"
    }
    
    # Last 14 days historical for chart comparison
    recent_history = daily_records[-14:] if len(daily_records) >= 14 else daily_records
    
    return {
        "success": True,
        "product_id": product_id,
        "product_name": prod["name"],
        "sku": prod["sku"],
        "current_stock": prod["current_stock"],
        "horizon_days": horizon_days,
        "total_forecasted_demand": round(total_forecasted_demand, 1),
        "daily_average_demand": round(total_forecasted_demand / horizon_days, 1),
        "forecast_points": forecast_points,
        "recent_history": recent_history,
        "evaluation": eval_data,
        "generated_at": now_iso
    }
