# FraudShield — Setup Guide & API Documentation
## Fraud Detection System | Production-Grade Platform

---

## 📁 Folder Structure

```
fraud-detection/
├── backend/
│   ├── app.py                  ← Flask entry point
│   ├── config.py               ← Config (DB, JWT, OTP)
│   ├── requirements.txt
│   ├── routes/
│   │   ├── auth.py             ← Register, OTP, Login, JWT
│   │   ├── fraud_routes.py     ← /detect, /simulate, /history
│   │   └── admin.py            ← Dashboard, Controls, Analytics
│   ├── services/
│   │   └── fraud_engine.py     ← Core hybrid detection engine
│   └── utils/
│       ├── db.py               ← MySQL connection pool
│       └── security.py         ← JWT, bcrypt, OTP helpers
├── frontend/
│   └── index.html              ← Complete SPA (no build needed)
├── sql/
│   ├── 01_schema.sql           ← Database + table creation
│   ├── 02_seed_data.sql        ← Sample data
│   └── 03_analytics.sql        ← All analytics queries
└── docs/
    └── API.md                  ← This file
```

---

## ⚙️ Setup Steps (Mac + VS Code)

### Prerequisites
- Python 3.10+
- MySQL 8.0+
- Node.js (optional, for future React build)
- VS Code

### 1. MySQL Setup

```bash
# Start MySQL
brew services start mysql   # Mac
# or: sudo service mysql start  (Ubuntu)

# Login and create DB
mysql -u root -p
```

```sql
-- Run in MySQL shell:
SOURCE /path/to/fraud-detection/sql/01_schema.sql;
SOURCE /path/to/fraud-detection/sql/02_seed_data.sql;
```

### 2. Backend Setup

```bash
cd fraud-detection/backend

# Create virtual environment
python3 -m venv venv
source venv/bin/activate      # Mac/Linux
# or: venv\Scripts\activate   (Windows)

# Install dependencies
pip install -r requirements.txt

# Create .env file
cat > .env << EOF
DB_HOST=localhost
DB_PORT=3306
DB_NAME=FraudDetectionSystem
DB_USER=root
DB_PASSWORD=yourpassword
JWT_SECRET_KEY=change_me_to_32_char_random_string
FLASK_DEBUG=true
FRONTEND_URL=http://localhost:3000
EOF
```

### 3. Run Backend

```bash
# In /backend directory, with venv active:
python app.py

# Server starts at: http://localhost:5000
# Health check: http://localhost:5000/api/health
```

### 4. Run Frontend

```bash
# Simply open the HTML file in browser:
open fraud-detection/frontend/index.html

# Or serve with Python:
cd fraud-detection/frontend
python3 -m http.server 3000
# Then visit: http://localhost:3000
```

### 5. VS Code Recommended Extensions
- Python (Microsoft)
- Pylance
- REST Client (for API testing)
- MySQL (for DB exploration)

---

## 🔑 Default Credentials

| Role       | Email                      | Password   |
|------------|---------------------------|------------|
| Admin      | admin@fraudsystem.com      | Admin@123  |
| User 1     | venkat@example.com         | Test@123   |
| User 2     | gnane@example.com          | Test@123   |
| User 3     | priya@example.com          | Test@123   |

---

## 📡 API Documentation

### Base URL: `http://localhost:5000/api`

---

### 🔐 Authentication

#### POST /auth/register
Register a new user.
```json
Body: { "name": "John", "email": "john@example.com", "mobile": "9876543210", "password": "Test@123" }
Response: { "message": "Registered successfully", "user_id": 5 }
```

#### POST /auth/send-otp
Send OTP to user email.
```json
Body: { "email": "venkat@example.com" }
Response: { "message": "OTP sent", "user_id": 1, "otp": "123456" }
```

#### POST /auth/verify-otp
Verify OTP and get JWT token.
```json
Body: { "user_id": 1, "otp": "123456", "password": "Test@123" }
Response: {
  "token": "eyJ...",
  "user": { "user_id": 1, "name": "Venkatesh R", "email": "venkat@example.com" },
  "login_flags": []   ← fraud indicators if any
}
```

#### POST /auth/admin/login
Admin direct login (no OTP).
```json
Body: { "email": "admin@fraudsystem.com", "password": "Admin@123" }
Response: { "token": "eyJ...", "admin": { ... } }
```

#### GET /auth/me
Get current user profile. Requires: `Authorization: Bearer <token>`

---

### ⚡ Fraud Detection

#### POST /fraud/detect *(requires user JWT)*
Submit a real transaction for fraud analysis.
```json
Body: {
  "merchant_id": 2,
  "account_id": 1,
  "amount": 50000,
  "location": "Moscow",
  "device": "Windows"
}
Response: {
  "txn_id": 7,
  "prediction": "FRAUD",
  "fraud_score": 90,
  "probability": 0.9,
  "action": "TRANSACTION_BLOCKED",
  "explanation": {
    "summary": "HIGH RISK: 3 fraud indicators detected.",
    "how": ["Amount 24x avg", "Location: Moscow (7500km away)", "Risky merchant"],
    "from_where": ["Transaction Amount", "Location: Moscow", "Merchant: QuickCash ATM"],
    "risk_factors": { "amount_anomaly": true, "location_anomaly": true, ... },
    "transaction_context": { ... }
  }
}
```

#### POST /fraud/simulate *(no auth, demo)*
Simulate without login session.
```json
Body: {
  "user_id": 1, "merchant_id": 2, "account_id": 1,
  "amount": 50000, "location": "Moscow", "device": "Windows"
}
```

#### GET /fraud/result/:txn_id *(requires user JWT)*
Get detailed result with full explanation.

#### GET /fraud/history *(requires user JWT)*
Get user transaction history with fraud results.
```
Query: ?limit=20
```

---

### 📊 Admin APIs *(requires admin JWT)*

#### GET /admin/dashboard/stats
```json
Response: {
  "total_transactions": 150,
  "fraud_count": 12,
  "suspicious_count": 8,
  "genuine_count": 130,
  "blocked_users": 1,
  "total_users": 4,
  "fraud_amount_lost": 245000.00,
  "today_transactions": 6
}
```

#### GET /admin/transactions/live
```
Query: ?limit=50&prediction=FRAUD
```

#### GET /admin/fraud/alerts
Returns all FRAUD and SUSPICIOUS transactions with explanations.

#### GET /admin/analytics/heatmap
Fraud by location with counts and amounts.

#### GET /admin/analytics/devices
Fraud rate broken down by device type.

#### GET /admin/analytics/trends
```
Query: ?days=30
```
Daily fraud/suspicious/total counts.

#### GET /admin/analytics/merchants
Fraud rate per merchant.

#### GET /admin/users
All users with risk scores and fraud history.

#### POST /admin/users/:id/block
Block a user account.

#### POST /admin/users/:id/unblock
Unblock a user (resets failed OTP count).

#### GET /admin/merchants
All merchants.

#### POST /admin/merchants/:id/block
Block a merchant.

#### POST /admin/transactions/:id/reverse
Reverse a BLOCKED or FLAGGED transaction (simulation).

#### GET /admin/otp-logs
Last 100 OTP verification attempts.

---

## 🧠 Fraud Engine — Scoring Logic

| Rule                          | Score Added | Detection           |
|-------------------------------|-------------|---------------------|
| Amount > 2× user avg          | +30         | Features.avg_amount |
| Geo distance > 200 km         | +25         | Transactions.location vs Behavior_Logs.usual_location |
| Device mismatch               | +15         | Transactions.device vs Behavior_Logs.usual_device |
| Frequency spike (>5/hr)       | +20         | COUNT in last 1 hour |
| Risky merchant (HIGH)         | +10         | Merchants.risk_level |
| Night transaction (0am–5am)   | +5          | Transactions.txn_time |

### Classification
| Score  | Prediction  | Action             |
|--------|-------------|--------------------|
| 0–30   | GENUINE     | APPROVED           |
| 31–70  | SUSPICIOUS  | FLAGGED_FOR_REVIEW |
| 71–100 | FRAUD       | TRANSACTION_BLOCKED|

---

## 🔐 Security Features

- **Password Hashing**: bcrypt (cost factor 12)
- **JWT Tokens**: HS256, 8-hour expiry
- **OTP**: 6-digit, 5-minute expiry, single-use
- **Brute Force**: Account locked after 3 failed OTPs
- **Rate Limiting**: 10 req/min on auth, 200/hr default
- **SQL Injection**: PyMySQL parameterized queries
- **CORS**: Restricted to frontend URL only
- **Login Fraud**: New IP, new device, impossible travel detection

---

## 🔄 WebSocket Alternative (Polling)

GET `/api/admin/live-poll` — Poll every 3–5 seconds for live updates.

For full WebSocket support, add `flask-socketio`:
```bash
pip install flask-socketio
```
Then emit events on new fraud detections.
