"""
routes/admin.py — Admin Dashboard endpoints
 GET  /api/admin/dashboard/stats
 GET  /api/admin/transactions/live
 GET  /api/admin/fraud/alerts
 GET  /api/admin/analytics/heatmap
 GET  /api/admin/analytics/devices
 GET  /api/admin/analytics/trends
 GET  /api/admin/analytics/merchants
 GET  /api/admin/users
 GET  /api/admin/users/<id>
 POST /api/admin/users/<id>/block
 POST /api/admin/users/<id>/unblock
 GET  /api/admin/merchants
 POST /api/admin/merchants/<id>/block
 POST /api/admin/merchants/<id>/unblock
 GET  /api/admin/otp-logs
 POST /api/admin/transactions/<id>/reverse
"""
from flask import Blueprint, request, jsonify, g
from utils.db import query_one, query_all, execute
from utils.security import require_admin
import json

admin_bp = Blueprint("admin", __name__, url_prefix="/api/admin")


# ── DASHBOARD STATS ──────────────────────────────────────────
@admin_bp.route("/dashboard/stats", methods=["GET"])
@require_admin
def dashboard_stats():
    total_txns = query_one("SELECT COUNT(*) AS cnt FROM Transactions")
    fraud_count = query_one("SELECT COUNT(*) AS cnt FROM Fraud_Results WHERE prediction='FRAUD'")
    suspicious  = query_one("SELECT COUNT(*) AS cnt FROM Fraud_Results WHERE prediction='SUSPICIOUS'")
    blocked_users = query_one("SELECT COUNT(*) AS cnt FROM Users WHERE status='BLOCKED'")
    total_users   = query_one("SELECT COUNT(*) AS cnt FROM Users")
    fraud_amount  = query_one(
        """SELECT COALESCE(SUM(t.amount),0) AS amt
           FROM Fraud_Results fr
           JOIN Transactions t ON fr.txn_id=t.txn_id
           WHERE fr.prediction='FRAUD'"""
    )
    today_txns = query_one(
        "SELECT COUNT(*) AS cnt FROM Transactions WHERE DATE(txn_time)=CURDATE()"
    )

    return jsonify({
        "total_transactions": total_txns["cnt"],
        "fraud_count":        fraud_count["cnt"],
        "suspicious_count":   suspicious["cnt"],
        "genuine_count":      total_txns["cnt"] - fraud_count["cnt"] - suspicious["cnt"],
        "blocked_users":      blocked_users["cnt"],
        "total_users":        total_users["cnt"],
        "fraud_amount_lost":  float(fraud_amount["amt"]),
        "today_transactions": today_txns["cnt"]
    }), 200


# ── LIVE TRANSACTION STREAM ──────────────────────────────────
@admin_bp.route("/transactions/live", methods=["GET"])
@require_admin
def live_transactions():
    limit = min(int(request.args.get("limit", 50)), 200)
    prediction_filter = request.args.get("prediction")  # optional filter

    sql = """
        SELECT t.txn_id, u.name AS user_name, u.email,
               m.business_name AS merchant, m.risk_level,
               t.amount, t.device, t.location, t.txn_time, t.status,
               fr.prediction, fr.fraud_score, fr.probability, fr.action_taken
        FROM Transactions t
        JOIN Users u          ON t.user_id     = u.user_id
        JOIN Merchants m      ON t.merchant_id = m.merchant_id
        LEFT JOIN Fraud_Results fr ON t.txn_id = fr.txn_id
        {where}
        ORDER BY t.txn_time DESC
        LIMIT %s
    """
    if prediction_filter:
        rows = query_all(
            sql.format(where="WHERE fr.prediction=%s"),
            (prediction_filter.upper(), limit)
        )
    else:
        rows = query_all(sql.format(where=""), (limit,))

    for r in rows:
        if r.get("txn_time"):
            r["txn_time"] = str(r["txn_time"])
    return jsonify(rows), 200


# ── FRAUD ALERTS ─────────────────────────────────────────────
@admin_bp.route("/fraud/alerts", methods=["GET"])
@require_admin
def fraud_alerts():
    rows = query_all(
        """SELECT t.txn_id, u.name, u.email, u.mobile,
                  t.amount, t.location, t.device, t.txn_time,
                  fr.prediction, fr.fraud_score, fr.action_taken, fr.explanation
           FROM Fraud_Results fr
           JOIN Transactions t ON fr.txn_id = t.txn_id
           JOIN Users u        ON t.user_id = u.user_id
           WHERE fr.prediction IN ('FRAUD','SUSPICIOUS')
           ORDER BY fr.checked_at DESC
           LIMIT 100"""
    )
    for r in rows:
        for k in ("txn_time",):
            if r.get(k): r[k] = str(r[k])
        if r.get("explanation"):
            try: r["explanation"] = json.loads(r["explanation"])
            except: pass
    return jsonify(rows), 200


# ── HEATMAP ──────────────────────────────────────────────────
@admin_bp.route("/analytics/heatmap", methods=["GET"])
@require_admin
def heatmap():
    rows = query_all(
        """SELECT t.location,
                  COUNT(*) AS fraud_count,
                  ROUND(SUM(t.amount),2) AS total_amount,
                  ROUND(AVG(fr.probability)*100,1) AS avg_risk
           FROM Fraud_Results fr
           JOIN Transactions t USING(txn_id)
           WHERE fr.prediction IN ('FRAUD','SUSPICIOUS')
           GROUP BY t.location
           ORDER BY fraud_count DESC"""
    )
    return jsonify(rows), 200


# ── DEVICE BREAKDOWN ─────────────────────────────────────────
@admin_bp.route("/analytics/devices", methods=["GET"])
@require_admin
def device_analytics():
    rows = query_all(
        """SELECT t.device,
                  COUNT(*) AS total_txns,
                  SUM(CASE WHEN fr.prediction='FRAUD' THEN 1 ELSE 0 END) AS fraud_count,
                  ROUND(SUM(CASE WHEN fr.prediction='FRAUD' THEN 1 ELSE 0 END)*100.0/COUNT(*),1) AS fraud_rate
           FROM Fraud_Results fr
           JOIN Transactions t USING(txn_id)
           GROUP BY t.device
           ORDER BY fraud_count DESC"""
    )
    return jsonify(rows), 200


# ── TIME-SERIES TRENDS ───────────────────────────────────────
@admin_bp.route("/analytics/trends", methods=["GET"])
@require_admin
def trends():
    days = min(int(request.args.get("days", 30)), 90)
    rows = query_all(
        """SELECT DATE(t.txn_time) AS date,
                  COUNT(*) AS total_txns,
                  SUM(CASE WHEN fr.prediction='FRAUD' THEN 1 ELSE 0 END) AS fraud_count,
                  SUM(CASE WHEN fr.prediction='SUSPICIOUS' THEN 1 ELSE 0 END) AS suspicious_count,
                  ROUND(SUM(t.amount),2) AS total_amount
           FROM Transactions t
           LEFT JOIN Fraud_Results fr ON t.txn_id=fr.txn_id
           WHERE t.txn_time >= NOW() - INTERVAL %s DAY
           GROUP BY DATE(t.txn_time)
           ORDER BY date""",
        (days,)
    )
    for r in rows:
        if r.get("date"): r["date"] = str(r["date"])
    return jsonify(rows), 200


# ── MERCHANT ANALYTICS ───────────────────────────────────────
@admin_bp.route("/analytics/merchants", methods=["GET"])
@require_admin
def merchant_analytics():
    rows = query_all(
        """SELECT m.merchant_id, m.business_name, m.category, m.risk_level, m.status,
                  COUNT(t.txn_id) AS total_txns,
                  SUM(CASE WHEN fr.prediction='FRAUD' THEN 1 ELSE 0 END) AS fraud_count,
                  ROUND(SUM(CASE WHEN fr.prediction='FRAUD' THEN 1 ELSE 0 END)
                        *100.0/NULLIF(COUNT(t.txn_id),0),1) AS fraud_rate_pct,
                  ROUND(SUM(t.amount),2) AS total_amount
           FROM Merchants m
           LEFT JOIN Transactions t   ON m.merchant_id=t.merchant_id
           LEFT JOIN Fraud_Results fr ON t.txn_id=fr.txn_id
           GROUP BY m.merchant_id, m.business_name, m.category, m.risk_level, m.status
           ORDER BY fraud_count DESC"""
    )
    return jsonify(rows), 200


# ── USERS LIST ───────────────────────────────────────────────
@admin_bp.route("/users", methods=["GET"])
@require_admin
def list_users():
    rows = query_all(
        """SELECT u.user_id, u.name, u.email, u.mobile, u.status,
                  u.created_at, u.last_login, u.last_ip,
                  bl.usual_location, bl.usual_device,
                  COUNT(t.txn_id) AS total_txns,
                  SUM(CASE WHEN fr.prediction='FRAUD' THEN 1 ELSE 0 END) AS fraud_txns,
                  ROUND(AVG(fr.fraud_score),0) AS avg_risk_score
           FROM Users u
           LEFT JOIN Behavior_Logs bl  ON u.user_id=bl.user_id
           LEFT JOIN Transactions t    ON u.user_id=t.user_id
           LEFT JOIN Fraud_Results fr  ON t.txn_id=fr.txn_id
           GROUP BY u.user_id, u.name, u.email, u.mobile, u.status,
                    u.created_at, u.last_login, u.last_ip, bl.usual_location, bl.usual_device
           ORDER BY avg_risk_score DESC"""
    )
    for r in rows:
        for k in ("created_at", "last_login"):
            if r.get(k): r[k] = str(r[k])
    return jsonify(rows), 200


# ── USER DETAIL ──────────────────────────────────────────────
@admin_bp.route("/users/<int:user_id>", methods=["GET"])
@require_admin
def user_detail(user_id):
    user = query_one(
        "SELECT user_id, name, email, mobile, status, created_at, last_login, last_ip FROM Users WHERE user_id=%s",
        (user_id,)
    )
    if not user:
        return jsonify({"error": "Not found"}), 404

    for k in ("created_at", "last_login"):
        if user.get(k): user[k] = str(user[k])

    txns = query_all(
        """SELECT t.txn_id, t.amount, t.location, t.device, t.txn_time, t.status,
                  m.business_name, fr.prediction, fr.fraud_score
           FROM Transactions t
           JOIN Merchants m      ON t.merchant_id=m.merchant_id
           LEFT JOIN Fraud_Results fr ON t.txn_id=fr.txn_id
           WHERE t.user_id=%s ORDER BY t.txn_time DESC LIMIT 30""",
        (user_id,)
    )
    for r in txns:
        if r.get("txn_time"): r["txn_time"] = str(r["txn_time"])

    behavior = query_one("SELECT * FROM Behavior_Logs WHERE user_id=%s", (user_id,))
    if behavior and behavior.get("last_updated"):
        behavior["last_updated"] = str(behavior["last_updated"])

    otp_logs = query_all(
        "SELECT * FROM OTP_Logs WHERE user_id=%s ORDER BY sent_time DESC LIMIT 10",
        (user_id,)
    )
    for r in otp_logs:
        if r.get("sent_time"): r["sent_time"] = str(r["sent_time"])

    return jsonify({
        "user":      user,
        "behavior":  behavior,
        "otp_logs":  otp_logs,
        "transactions": txns
    }), 200


# ── BLOCK / UNBLOCK USER ─────────────────────────────────────
@admin_bp.route("/users/<int:user_id>/block", methods=["POST"])
@require_admin
def block_user(user_id):
    execute("UPDATE Users SET status='BLOCKED' WHERE user_id=%s", (user_id,))
    return jsonify({"message": f"User {user_id} blocked"}), 200

@admin_bp.route("/users/<int:user_id>/unblock", methods=["POST"])
@require_admin
def unblock_user(user_id):
    execute("UPDATE Users SET status='ACTIVE', failed_otp_count=0 WHERE user_id=%s", (user_id,))
    return jsonify({"message": f"User {user_id} unblocked"}), 200


# ── MERCHANTS ────────────────────────────────────────────────
@admin_bp.route("/merchants", methods=["GET"])
@require_admin
def list_merchants():
    rows = query_all("SELECT * FROM Merchants ORDER BY merchant_id")
    return jsonify(rows), 200

@admin_bp.route("/merchants/<int:merchant_id>/block", methods=["POST"])
@require_admin
def block_merchant(merchant_id):
    execute("UPDATE Merchants SET status='BLOCKED' WHERE merchant_id=%s", (merchant_id,))
    return jsonify({"message": f"Merchant {merchant_id} blocked"}), 200

@admin_bp.route("/merchants/<int:merchant_id>/unblock", methods=["POST"])
@require_admin
def unblock_merchant(merchant_id):
    execute("UPDATE Merchants SET status='ACTIVE' WHERE merchant_id=%s", (merchant_id,))
    return jsonify({"message": f"Merchant {merchant_id} unblocked"}), 200


# ── OTP LOGS ─────────────────────────────────────────────────
@admin_bp.route("/otp-logs", methods=["GET"])
@require_admin
def otp_logs():
    rows = query_all(
        """SELECT ol.*, u.name, u.email
           FROM OTP_Logs ol
           JOIN Users u ON ol.user_id=u.user_id
           ORDER BY ol.sent_time DESC LIMIT 100"""
    )
    for r in rows:
        if r.get("sent_time"): r["sent_time"] = str(r["sent_time"])
    return jsonify(rows), 200


# ── REVERSE TRANSACTION (simulation) ─────────────────────────
@admin_bp.route("/transactions/<int:txn_id>/reverse", methods=["POST"])
@require_admin
def reverse_transaction(txn_id):
    txn = query_one("SELECT * FROM Transactions WHERE txn_id=%s", (txn_id,))
    if not txn:
        return jsonify({"error": "Transaction not found"}), 404
    if txn["status"] not in ("BLOCKED", "FLAGGED"):
        return jsonify({"error": "Only BLOCKED/FLAGGED transactions can be reversed"}), 400

    execute("UPDATE Transactions SET status='REVERSED' WHERE txn_id=%s", (txn_id,))
    execute(
        "UPDATE Fraud_Results SET action_taken='REVERSED_BY_ADMIN' WHERE txn_id=%s",
        (txn_id,)
    )
    return jsonify({"message": f"Transaction {txn_id} reversed"}), 200
