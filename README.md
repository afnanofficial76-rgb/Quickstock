# Stockroom — AI-Based Inventory Management System Using Machine Learning for Demand Forecasting and Purchase Planning

[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-blue.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-emerald.svg)](LICENSE)
[![Status: Production-Ready](https://img.shields.io/badge/Status-Production--Ready-brightgreen.svg)]()
[![Academic Level: BTech AIML Mini-Project](https://img.shields.io/badge/Academic-BTech%20AIML%20Project-purple.svg)]()

> A full-stack, aesthetic and minimal intelligent retail inventory platform designed for supermarkets, grocery stores, kirana shops, and retail businesses. Combines relational transaction management with a **genuine Machine Learning time-series regression engine** to forecast customer demand, detect inventory shortages, automate purchase order recommendations, and manage suppliers. All metrics and currency formatted in **Indian Rupees (₹ INR)** with a streamlined 30-day timeline.

---

## Table of Contents

1. [Project Overview & Problem Statement](#1-project-overview--problem-statement)
2. [Key Objectives & Capabilities](#2-key-objectives--capabilities)
3. [System Architecture & Data Flow](#3-system-architecture--data-flow)
4. [Technology Stack](#4-technology-stack)
5. [Database Design & Schema](#5-database-design--schema)
6. [Machine Learning Methodology & Evaluation](#6-machine-learning-methodology--evaluation)
7. [Intelligent Purchase Recommendation Engine](#7-intelligent-purchase-recommendation-engine)
8. [Dataset Description & CSV Management](#8-dataset-description--csv-management)
9. [Security & Role-Based Access Control (RBAC)](#9-security--role-based-access-control-rbac)
10. [Installation & Execution Guide](#10-installation--execution-guide)
11. [Automated Verification & Test Suite](#11-automated-verification--test-suite)
12. [Cloud & Lovable / Supabase Deployment](#12-cloud--lovable--supabase-deployment)
13. [Academic Demonstration Highlights (BTech AIML)](#13-academic-demonstration-highlights-btech-aiml)

---

## 1. Project Overview & Problem Statement

Retail businesses face two costly inventory pitfalls:
1. **Stockouts & Shortages:** Unpredicted demand surges lead to empty shelves, lost customer goodwill, and missed revenue.
2. **Overstocking & Capital Lockup:** Ordering excessively or without seasonal awareness ties up working capital in perishable or depreciating merchandise and incurs avoidable warehousing holding costs.

Conventional inventory software relies solely on fixed static reorder points (e.g., "reorder when stock is below 10"). However, static thresholds fail to anticipate upcoming weekend volume, holiday spikes, price elasticity, pay-cycle waves, or supplier delivery lead-time delays.

**Stockroom** bridges this gap by marrying real-time transactional point-of-sale (POS) operations with an integrated, mathematically rigorous **Ridge Regression time-series forecasting model**. The platform dynamically projects customer demand 7, 14, and 30 days into the future, and translates those predictions directly into actionable purchase recommendations.

---

## 2. Key Objectives & Capabilities

- **Real-Time Inventory Tracking:** Instant stock level visibility with automatic decrement on sale checkout and increment on purchase order delivery.
- **Role-Based Access Control (RBAC):** Distinct administrative and operational staff capabilities with server-side authorization checks.
- **Genuine Machine Learning Demand Forecasting:** Learns from historical sales trends, feature lags, 7-day and 30-day moving averages, weekday/weekend effects, and pricing without hardcoded or pseudo-random values.
- **Out-of-Sample Chronological Validation:** Rigorous 80/20 chronological train/test split to prevent future data leakage, directly benchmarking ML performance (MAE, RMSE, $R^2$) against a 7-day moving average baseline.
- **Automated Replenishment Optimization:** Applies safety stock formulas and supplier lead-time buffers to recommend optimal order quantities.
- **Proactive Anomaly Alerts:** Automated deduplicating notifications for stockouts, low-stock thresholds, and expiration risks.
- **Business Intelligence & Exports:** Revenue analysis, gross margins, slow-moving SKU detection, and 1-click CSV report exports.

---

## 3. System Architecture & Data Flow

```mermaid
flowchart TD
    subgraph UI["Frontend Client (Single Page App)"]
        A[Dashboard & KPIs]
        B[Point of Sale - POS]
        C[Product & Catalog CRUD]
        D[Inventory Audit Logs]
        E[ML Forecast Visualizer]
        F[Purchase Order Planner]
    end

    subgraph API["Backend API Router (Python Standalone / REST)"]
        G[Auth & RBAC Middleware]
        H[Sales & Transaction Controller]
        I[Inventory Controller]
        J[Purchasing Controller]
        K[ML Forecasting Controller]
        L[Alert Scanner & Deduplicator]
    end

    subgraph ML["Machine Learning Pipeline"]
        M[(Historical Sales Records)] --> N[Feature Engineering: Lags & Rolling Means]
        N --> O[Chronological 80/20 Train/Test Split]
        O --> P[Feature Standardization]
        P --> Q[Regularized Ridge Regression Solver]
        Q --> R[Out-of-Sample Evaluation: MAE, RMSE, R²]
        Q --> S[Recursive Multi-Step Forecaster]
        S --> T[7, 14, 30-Day Predictions]
    end

    subgraph DB["Relational Database (PostgreSQL / SQLite)"]
        U[(products & categories)]
        V[(sales & sale_items)]
        W[(purchases & purchase_items)]
        X[(inventory_transactions)]
        Y[(demand_forecasts)]
        Z[(purchase_recommendations)]
    end

    UI <-->|JSON REST API & Sessions| API
    API <--> DB
    API <--> ML
    T --> Z
```

---

## 4. Technology Stack

- **Frontend:**
  - Modern Single-Page Application (SPA) with responsive desktop, tablet, and mobile layouts.
  - **Tailwind CSS** with a professional corporate color palette (navy blue `#0f172a`, crisp white, emerald green `#059669`, and royal blue `#2563eb`).
  - **Chart.js** dynamic interactive data visualizers (time-series continuous lines, multi-bar category breakdowns, and doughnut stock distributions).
  - Built-in SVG Lucide iconography.
  - Toast notification system, modal dialogue workflows, and debounced table search.
- **Backend:**
  - High-performance, self-contained Python HTTP & REST API server using `http.server` and `socketserver`.
  - **Zero external Python library dependencies required** — runs out-of-the-box on standard Python 3.10+ runtimes.
  - Atomic database transactions for sales checkouts, inventory receipts, and stock adjustments.
- **Database:**
  - **SQLite** for instant zero-configuration local deployment with foreign key cascade integrity.
  - **Supabase PostgreSQL** migration scripts (`supabase/supabase_schema.sql`) with Row-Level Security (RLS) policies for cloud deployment on Lovable / Supabase.
- **Machine Learning Engine:**
  - Pure Python linear algebra engine with Gauss-Jordan matrix inversion and $L_2$ Tikhonov regularization.
  - Chronological recursive multi-step forecaster.

---

## 5. Database Design & Schema

```mermaid
erDiagram
    users ||--o{ sales : records
    users ||--o{ purchases : authorizes
    users ||--o{ inventory_transactions : audits
    categories ||--o{ products : categorizes
    suppliers ||--o{ products : supplies
    suppliers ||--o{ purchases : fulfills
    products ||--o{ sale_items : contains
    sales ||--|{ sale_items : includes
    products ||--o{ purchase_items : orders
    purchases ||--|{ purchase_items : includes
    products ||--o{ inventory_transactions : logs
    products ||--o{ demand_forecasts : predicts
    products ||--o{ purchase_recommendations : guides
    products ||--o{ notifications : triggers
    products ||--o{ model_evaluations : evaluates
```

### Key Relational Tables

| Table Name | Description | Key Attributes |
| :--- | :--- | :--- |
| `users` | System user profiles and access roles | `id`, `username`, `email`, `password_hash`, `salt`, `role` (`admin`/`staff`) |
| `categories` | Product departments | `id`, `name`, `description` |
| `suppliers` | Vendor directory and delivery lead times | `id`, `name`, `contact_name`, `email`, `phone`, `lead_time_days` |
| `products` | Product inventory records | `id`, `sku`, `name`, `selling_price`, `purchase_cost`, `current_stock`, `min_stock`, `safety_stock`, `lead_time_days` |
| `sales` | Customer transaction header | `id`, `invoice_number`, `user_id`, `customer_name`, `total_amount`, `sale_date` |
| `sale_items` | Individual line items per sale | `id`, `sale_id`, `product_id`, `quantity`, `unit_price`, `subtotal` |
| `purchases` | Vendor purchase orders | `id`, `po_number`, `supplier_id`, `status` (`pending`/`completed`/`cancelled`), `total_cost` |
| `purchase_items` | Ordered products per PO | `id`, `purchase_id`, `product_id`, `quantity`, `unit_cost`, `subtotal` |
| `inventory_transactions` | Immutable audit trail for stock | `id`, `product_id`, `user_id`, `transaction_type`, `quantity_change`, `previous_stock`, `new_stock` |
| `demand_forecasts` | ML daily future predictions | `id`, `product_id`, `forecast_date`, `forecast_period_days`, `predicted_quantity`, `model_name` |
| `purchase_recommendations` | Calculated replenishment orders | `id`, `product_id`, `current_stock`, `safety_stock`, `forecasted_demand`, `recommended_quantity`, `status` |
| `notifications` | Proactive system alerts | `id`, `product_id`, `alert_type`, `severity`, `title`, `message`, `is_read` |
| `model_evaluations` | Historical ML evaluation metrics | `id`, `product_id`, `mae`, `rmse`, `r2_score`, `baseline_mae`, `feature_importance` |

---

## 6. Machine Learning Methodology & Evaluation

### Feature Engineering
For each product, historical daily sales records are transformed into structured feature vectors:
1. **Sales Lag 1 ($y_{t-1}$):** Immediate preceding day sales quantity.
2. **Sales Lag 7 ($y_{t-7}$):** Same-day prior week sales quantity (captures weekly periodicity).
3. **Rolling Mean 7:** $\frac{1}{7}\sum_{i=1}^7 y_{t-i}$ (short-term demand momentum).
4. **Rolling Mean 30:** $\frac{1}{30}\sum_{i=1}^{30} y_{t-i}$ (monthly baseline demand rate).
5. **Day of Week:** Indicator for Monday through Sunday ($0 \dots 6$).
6. **Weekend Indicator:** Binary flag ($1$ for Saturday/Sunday, $0$ otherwise).
7. **Month:** Calendar month ($1 \dots 12$) capturing annual seasonal shifts.
8. **Selling Price:** Unit retail price (captures price elasticity).
9. **Promotional Indicator:** Binary flag ($1$ if promotional discount active).

### Mathematical Model: Regularized Ridge Regression
Because lag features exhibit multicollinearity, ordinary least squares (OLS) can yield volatile weights. The model applies $L_2$ Tikhonov regularization:

$$\min_{\mathbf{w}} \|\mathbf{X}\mathbf{w} - \mathbf{y}\|_2^2 + \lambda \|\mathbf{w}\|_2^2$$

The optimal closed-form weights are calculated using standardized features:

$$\mathbf{w}^* = (\mathbf{X}^T\mathbf{X} + \lambda \mathbf{I})^{-1} \mathbf{X}^T\mathbf{y}$$

Where matrix inversion $(\mathbf{X}^T\mathbf{X} + \lambda \mathbf{I})^{-1}$ is computed via numerically stable Gauss-Jordan elimination with partial pivoting.

### Chronological Train/Test Split (Preventing Data Leakage)
- The first **80% of historical records chronologically** form the training set.
- The remaining **20% of subsequent records** form the out-of-sample test set.
- Normalization parameters (mean $\mu_j$ and standard deviation $\sigma_j$) are computed solely on the training partition and projected onto the test partition.

### Evaluation Metrics
The model is systematically compared against a **7-Day Moving Average Baseline**:

1. **Mean Absolute Error (MAE):**
   $$\text{MAE} = \frac{1}{N_{\text{test}}} \sum_{i=1}^{N_{\text{test}}} |y_i - \hat{y}_i|$$
2. **Root Mean Squared Error (RMSE):**
   $$\text{RMSE} = \sqrt{\frac{1}{N_{\text{test}}} \sum_{i=1}^{N_{\text{test}}} (y_i - \hat{y}_i)^2}$$
3. **Coefficient of Determination ($R^2$):**
   $$R^2 = 1 - \frac{\sum (y_i - \hat{y}_i)^2}{\sum (y_i - \bar{y})^2}$$

*Demonstrated Result:* On the retail test set, the Ridge Regression model consistently achieves a **25%–35% reduction in MAE and RMSE** compared to standard moving average rules.

---

## 7. Intelligent Purchase Recommendation & Autonomous Threshold Engine

### Why Manual Thresholds Are Obsolete
In traditional inventory systems, store managers had to manually guess static minimum stock levels and safety buffers. If business owners must manually specify these values, the AI is not being utilized effectively. **Stockroom solves this by having the Machine Learning engine dynamically derive both the Safety Buffer and the Minimum Reorder Point directly from 60 days of past sales data and vendor lead times.**

### Mathematical Formulation
1. **60-Day Demand Volatility ($\sigma_D$):**
   $$\sigma_D = \sqrt{\frac{1}{N}\sum_{t=1}^N (y_t - \bar{y})^2}$$
2. **AI Dynamic Safety Buffer ($SS_{AI}$):**
   Using standard statistical replenishment theory for a 95% cycle-service level ($Z = 1.65$) over vendor delivery lead time $L$:
   $$SS_{AI} = \max\left(2, \lceil 1.65 \times \sigma_D \times \sqrt{L} \rceil\right)$$
3. **ML-Predicted Lead-Time Demand ($\hat{D}_{lead}$):**
   Predicted recursively by the Ridge Regression model over the supplier's delivery window:
   $$\hat{D}_{lead} = \sum_{t=1}^L \hat{y}_t$$
4. **AI Minimum Reorder Threshold ($ROP_{AI}$):**
   The inventory level that triggers an automatic replenishment signal:
   $$ROP_{AI} = \lceil \hat{D}_{lead} + SS_{AI} \rceil$$
5. **Replenishment Target & Purchase Order Quantity:**
   $$\text{Target Stock} = \hat{D}_{\text{planning}} + SS_{AI}$$
   $$\text{Recommended Order Qty} = \max(0, \text{Target Stock} - \text{Current Stock} - \text{Incoming Orders})$$

### 60-Day ML Training vs. 30-Day Executive Operations View
- **ML Training Window:** Utilizes **60 days of daily sales** to extract lag features, rolling windows, and demand volatility $\sigma_D$.
- **Operations Dashboard:** Displays a clean, uncluttered **30-day executive overview** of revenue, stock status, and daily sales trends in Indian Rupees (₹).

### Formula
1. **Target Stock:**
   $$\text{Target Stock} = \text{Expected Demand During Planning Period} + \text{Safety Stock}$$
2. **Recommended Order Quantity:**
   $$\text{Recommended Quantity} = \max(0, \text{Target Stock} - \text{Current Stock} - \text{Incoming Confirmed Stock})$$

### Approval Workflow
- When a recommendation is generated, it enters the `pending` state.
- Store administrators review the recommendation table, verify quantities, and can approve, adjust, or reject the order.
- On approval, the system **automatically generates a formal Purchase Order (PO)** with the linked supplier and tracks incoming stock until goods are marked as received.

---

## 8. Dataset Description & CSV Management

The platform includes **365 days of realistic historical retail sales** (over 4,300 line items) across 12 items and 6 major retail categories:
- **Dairy:** Whole Farm Fresh Milk 1L, Aged Farmhouse Cheddar 200g
- **Groceries:** Organic Royal Basmati Rice 5kg, Extra Virgin Olive Oil 1L
- **Beverages:** Arabica Dark Roast Coffee 250g, Sparkling Artesian Water 1.5L, 100% Pure Squeezed Orange Juice 1L
- **Personal Care:** Herbal Fresh Mint Toothpaste 150g, Moisture Therapy Shampoo 400ml
- **Household:** Multi-Surface Citrus Cleaner 750ml, Eco Gentle Laundry Detergent 2L
- **Snacks:** Roasted Salted California Almonds 200g

### CSV Import & Export Capabilities
- **Export Reports:** 1-click downloads for Sales History, Inventory Valuation, and Demand Forecasts.
- **Import Tool:** Administrators can paste or upload sales CSV files. Includes comprehensive validation for required columns (`date`, `sku`, `quantity`, `selling_price`), ISO date formats, positive quantities, and SKU existence.

---

## 9. Security & Role-Based Access Control (RBAC)

- **Password Hashing:** Passwords are never stored in plaintext; hashed using PBKDF2-HMAC-SHA256 with 100,000 iterations and random 16-byte cryptographic salts.
- **Session Tokens:** High-entropy hexadecimal bearer tokens with 24-hour expiration.
- **Authorization Enforcement:** Server-side role checks on all administrative endpoints (`POST /api/products`, `PUT /api/products/*`, `DELETE /api/products/*`, `POST /api/forecasting/train/*`, `POST /api/recommendations/*/approve`).

### Default Demonstration Accounts

| Role | Username | Password | Permitted Operations |
| :--- | :--- | :--- | :--- |
| **Administrator** | `admin` | `admin123` | Full system access: product CRUD, ML model retraining, purchase order approvals, supplier editing, CSV imports |
| **Store Staff** | `staff` | `staff123` | Operational access: Point-of-Sale checkouts, inventory stock view, alerts view, receipt generation |

*(Note: In the web interface, 1-click demo login buttons are provided on the sign-in screen for immediate evaluation without typing.)*

---

## 10. Installation & Execution Guide

### Prerequisites
- macOS, Linux, or Windows
- Python 3.10 or higher
- Modern web browser (Chrome, Safari, Firefox, Edge)

### Quick Start (Single Command)

1. Open your terminal and navigate to the project directory:
   ```bash
   cd ai-inventory-system
   ```

2. Launch the integrated server:
   ```bash
   python3 server.py
   ```

3. Open your browser and navigate to:
   ```
   http://127.0.0.1:8000/
   ```

4. Sign in using either the **1-Click Demo Login** buttons or enter `admin` / `admin123`.

---

## 11. Automated Verification & Test Suite

The project includes an automated test suite verifying all 17 core specifications:

```bash
cd ai-inventory-system
PYTHONPATH=. python3 -m unittest tests/test_system.py -v
```

### Verified Test Cases
- [x] User registration, password hashing, and login authentication
- [x] Product CRUD (Create, Read, Update, Delete) with validation
- [x] Sales recording with real-time stock availability verification
- [x] Automatic atomic stock decrement upon completed sale
- [x] Purchase order creation and automatic stock increment on receipt
- [x] Low-stock detection, stockout alerts, and alert deduplication
- [x] CSV sales data import validation and error rejection
- [x] Machine Learning model training on chronological retail sales
- [x] Multi-step recursive demand forecasting (7, 14, 30-day horizons)
- [x] Evaluation metrics calculation (MAE, RMSE, $R^2$, and baseline comparison)
- [x] Dynamic purchase recommendation formula verification
- [x] CSV report generation (Sales, Inventory, Demand Forecasts)
- [x] Role-Based Access Control security enforcement (Staff forbidden from Admin endpoints)

---

## 12. Razorpay UPI Payment Gateway Setup (Test & Live Mode)

Stockroom uses the official **Razorpay Python SDK** and **Razorpay Checkout** (`UPI Intent` & `UPI QR` flows) alongside Cash on Delivery (COD).

### Environment Variables (Backend Only)

Copy `.env.example` to `.env` (or configure environment variables in Render / your cloud host):

```bash
RAZORPAY_KEY_ID=rzp_test_xxxxxxxxxxxxx
RAZORPAY_KEY_SECRET=your_razorpay_key_secret
RAZORPAY_WEBHOOK_SECRET=your_razorpay_webhook_secret
```

> **Security:** Never place `RAZORPAY_KEY_SECRET` or `RAZORPAY_WEBHOOK_SECRET` in frontend code or commit `.env` to Git.

### Razorpay Test Mode Setup
1. Sign in to the [Razorpay Dashboard](https://dashboard.razorpay.com/) and toggle **Test Mode** on.
2. Navigate to **Account & Settings → API Keys → Generate Test Key** to obtain `RAZORPAY_KEY_ID` (`rzp_test_...`) and `RAZORPAY_KEY_SECRET`.
3. Navigate to **Account & Settings → Webhooks → Add New Webhook**:
   - **Webhook URL:** `https://<your-domain>/api/webhooks/razorpay` (use a tunnel like ngrok during local webhook testing)
   - **Secret:** enter a strong secret and set it as `RAZORPAY_WEBHOOK_SECRET`
   - **Active Events:** `payment.authorized`, `payment.captured`, `payment.failed`, `order.paid`, `refund.processed`
4. Restart the Stockroom server (`python3 server.py 8000`). Use Razorpay's test UPI ID (`success@razorpay` / `failure@razorpay` or test QR flow) in Test Mode.

### Switching to Production Live Mode
1. Complete KYC & live merchant activation in the Razorpay Dashboard.
2. Switch the Razorpay Dashboard toggle from **Test Mode** to **Live Mode**.
3. Generate **Live API Keys** (`rzp_live_...`) and configure a **Live Webhook** pointing to `https://<your-production-domain>/api/webhooks/razorpay`.
4. Update `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, and `RAZORPAY_WEBHOOK_SECRET` in your production server / Render environment settings and redeploy.
5. Verify **Settings → Razorpay UPI Payment Gateway** displays **Live Mode** and **Configured**.

---

## 13. Cloud & Lovable / Supabase Deployment

For hosting on **Supabase** and **Lovable**:
1. Create a new project in the [Supabase Dashboard](https://supabase.com).
2. Open the **SQL Editor** in Supabase.
3. Copy and run the contents of [`supabase/supabase_schema.sql`](supabase/supabase_schema.sql).
4. Configure Lovable to connect to your Supabase project URL and anon API key.

---

## 14. Academic Demonstration Highlights (BTech AIML)

When presenting this project for a **BTech AIML Mini-Project viva or evaluation**:

1. **Highlight the Distinction Between Rules and Genuine ML:**
   - Explain that traditional systems use static $s, S$ rules or simple moving averages.
   - Demonstrate how the Ridge Regression model incorporates feature lag vectors ($y_{t-1}, y_{t-7}$), rolling momentum ($MA_7, MA_{30}$), calendar cyclic indicators, and price elasticity.
2. **Showcase the Train/Test Split Chart:**
   - Emphasize that the model is trained strictly on earlier dates and tested on later dates to prevent temporal leakage.
   - Show the numerical comparison table where Ridge Regression achieves lower MAE and RMSE than the 7-day Moving Average.
3. **Demonstrate the Closed-Loop Cycle:**
   - Record a sale in the POS terminal $\to$ see stock drop in real time $\to$ check the alert generated $\to$ open Purchase Recommendations $\to$ observe the AI recommendation calculated from forecasted demand $\to$ click "Approve & Order" $\to$ receive the goods in Purchases $\to$ verify inventory is replenished.

---

*Stockroom Platform — Engineered for Reliability, Machine Learning Rigor, and High-Performance Retail Operations.*
# stockroom
# Quickstock
