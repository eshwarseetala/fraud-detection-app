"""
routes/fraud_engine.py — Fraud Detection endpoints
 POST /api/fraud/detect          ← Core: submit txn → get result
 GET  /api/fraud/result/<txn_id>
 GET  /api/fraud/history
 POST /api/fraud/simulate        ← Demo transaction simulation
"""
from flask import Blueprint, request, jsonify, g
from datetime import datetime

from utils.db import query_one, query_all, execute
from utils.security import require_auth
from services.fraud_engine import analyze_transaction
import json

fraud_bp = Blueprint("fraud", __name__, url_prefix="/api/fraud")


# ── DETECT FRAUD — core endpoint ─────────────────────────────
@fraud_bp.route("/detect", methods=["POST"])
@require_auth
def detect_fraud():
    """
    Accepts a new transaction, persists it, runs full fraud analysis.
    Returns prediction, score, and full explanation.
    """
    data = request.get_json() or {}
    user_id     = g.user_id
    merchant_id = data.get("merchant_id")
    account_id  = data.get("account_id")
    amount      = data.get("amount")
    location    = data.get("location", "Unknown")
    device      = data.get("device",
                  request.headers.get("User-Agent", "Unknown")[:50])

    # Validation
    if not all([merchant_id, account_id, amount]):
        return jsonify({"error": "merchant_id, account_id, amount required"}), 400

    try:
        amount = float(amount)
        if amount <= 0:
            raise ValueError
    except (ValueError, TypeError):
        return jsonify({"error": "amount must be a positive number"}), 400

    # Verify account belongs to user
    acct = query_one(
        "SELECT account_id FROM Bank_Accounts WHERE account_id=%s AND user_id=%s",
        (account_id, user_id)
    )
    if not acct:
        return jsonify({"error": "Invalid account"}), 403

    # Verify merchant exists
    merchant = query_one(
        "SELECT merchant_id, status FROM Merchants WHERE merchant_id=%s",
        (merchant_id,)
    )
    if not merchant:
        return jsonify({"error": "Merchant not found"}), 404

    # Insert transaction
    txn_id = execute(
        """INSERT INTO Transactions
               (user_id, merchant_id, account_id, amount, txn_time, device, location, status)
           VALUES (%s, %s, %s, %s, NOW(), %s, %s, 'PENDING')""",
        (user_id, merchant_id, account_id, amount, device[:50], location)
    )

    # Run fraud engine
    result = analyze_transaction(txn_id)
    return jsonify(result), 200


# ── SIMULATE (demo, no auth) ─────────────────────────────────
@fraud_bp.route("/simulate", methods=["POST"])
def simulate():
    """
    Demo endpoint: simulate a transaction for any user.
    Useful for testing without a login session.
    """
    data = request.get_json() or {}
    user_id     = data.get("user_id", 1)
    merchant_id = data.get("merchant_id", 1)
    account_id  = data.get("account_id", 1)
    amount      = float(data.get("amount", 1000))
    location    = data.get("location", "Chennai")
    device      = data.get("device", "Android")

    txn_id = execute(
        """INSERT INTO Transactions
               (user_id, merchant_id, account_id, amount, txn_time, device, location, status)
           VALUES (%s, %s, %s, %s, NOW(), %s, %s, 'PENDING')""",
        (user_id, merchant_id, account_id, amount, device, location)
    )

    result = analyze_transaction(txn_id)
    return jsonify(result), 200


# ── GET RESULT ────────────────────────────────────────────────
@fraud_bp.route("/result/<int:txn_id>", methods=["GET"])
@require_auth
def get_result(txn_id):
    # Ensure transaction belongs to user
    txn = query_one(
        "SELECT user_id FROM Transactions WHERE txn_id=%s",
        (txn_id,)
    )
    if not txn or txn["user_id"] != g.user_id:
        return jsonify({"error": "Not found"}), 404

    result = query_one(
        """SELECT fr.*, t.amount, t.location, t.device, t.txn_time,
                  m.business_name AS merchant_name
           FROM Fraud_Results fr
           JOIN Transactions t ON fr.txn_id = t.txn_id
           JOIN Merchants m    ON t.merchant_id = m.merchant_id
           WHERE fr.txn_id=%s""",
        (txn_id,)
    )
    if not result:
        return jsonify({"error": "Result not found"}), 404

    # Parse explanation JSON
    if result.get("explanation"):
        try:
            result["explanation"] = json.loads(result["explanation"])
        except Exception:
            pass

    for k in ("checked_at", "txn_time"):
        if result.get(k):
            result[k] = str(result[k])

    return jsonify(result), 200


# ── USER HISTORY ─────────────────────────────────────────────
@fraud_bp.route("/history", methods=["GET"])
@require_auth
def history():
    limit = min(int(request.args.get("limit", 20)), 100)
    rows = query_all(
        """SELECT t.txn_id, t.amount, t.location, t.device, t.txn_time, t.status,
                  m.business_name AS merchant, fr.prediction, fr.fraud_score, fr.probability
           FROM Transactions t
           JOIN Merchants m       ON t.merchant_id = m.merchant_id
           LEFT JOIN Fraud_Results fr ON t.txn_id  = fr.txn_id
           WHERE t.user_id = %s
           ORDER BY t.txn_time DESC
           LIMIT %s""",
        (g.user_id, limit)
    )
    for r in rows:
        if r.get("txn_time"):
            r["txn_time"] = str(r["txn_time"])
    return jsonify(rows), 200
