"""
services/fraud_engine.py
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
HYBRID FRAUD DETECTION ENGINE
  A. Rule-Based Detection
  B. Risk Scoring (0–100)
  C. Explanation Engine (WHY + FROM WHERE)
  D. DB persistence to Features & Fraud_Results
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
"""
import json
from datetime import datetime
from utils.db import query_one, query_all, execute
from config import Config


# ─── SCORE WEIGHTS ───────────────────────────────────────────
W_AMOUNT    = 30   # amount > 2× avg
W_LOCATION  = 25   # geo anomaly / unusual location
W_DEVICE    = 15   # device mismatch
W_FREQUENCY = 20   # frequency spike
W_MERCHANT  = 10   # HIGH risk merchant


# ─── MAIN ENTRY POINT ────────────────────────────────────────

def analyze_transaction(txn_id: int) -> dict:
    """
    Full fraud analysis pipeline for a given txn_id.
    Returns a dict with: prediction, fraud_score, probability, explanation
    """
    txn  = _fetch_transaction(txn_id)
    if not txn:
        return {"error": "Transaction not found"}

    features = _extract_features(txn)
    score, reasons, sources = _calculate_score(txn, features)
    prediction = _classify(score)
    action     = _decide_action(prediction)
    explanation = _build_explanation(txn, features, reasons, sources, score)

    # Persist features
    _save_features(txn_id, features)

    # Persist fraud result
    _save_result(txn_id, prediction, score, action, explanation)

    # Update transaction status
    new_status = {
        "GENUINE":    "APPROVED",
        "SUSPICIOUS": "FLAGGED",
        "FRAUD":      "BLOCKED"
    }[prediction]
    execute("UPDATE Transactions SET status=%s WHERE txn_id=%s", (new_status, txn_id))

    return {
        "txn_id":      txn_id,
        "prediction":  prediction,
        "fraud_score": score,
        "probability": round(score / 100, 2),
        "action":      action,
        "explanation": explanation
    }


# ─── DATA FETCHING ───────────────────────────────────────────

def _fetch_transaction(txn_id: int) -> dict:
    return query_one(
        """SELECT t.*, m.risk_level AS merchant_risk, m.category AS merchant_category,
                  m.business_name AS merchant_name,
                  bl.usual_location, bl.usual_amount_range, bl.usual_device, bl.avg_txn_per_day,
                  u.last_device AS known_device, u.last_location AS known_location,
                  u.failed_otp_count
           FROM Transactions t
           JOIN Merchants m       ON t.merchant_id = m.merchant_id
           JOIN Users u           ON t.user_id     = u.user_id
           LEFT JOIN Behavior_Logs bl ON t.user_id = bl.user_id
           WHERE t.txn_id = %s""",
        (txn_id,)
    )


def _get_user_avg_amount(user_id: int) -> float:
    """Average transaction amount for the user (last 30 days)."""
    row = query_one(
        """SELECT COALESCE(AVG(amount), 0) AS avg_amt
           FROM Transactions
           WHERE user_id=%s AND txn_time >= NOW() - INTERVAL 30 DAY""",
        (user_id,)
    )
    return float(row["avg_amt"]) if row else 0.0


def _get_user_txn_frequency(user_id: int) -> int:
    """Number of transactions in last 1 hour."""
    row = query_one(
        """SELECT COUNT(*) AS cnt FROM Transactions
           WHERE user_id=%s AND txn_time >= NOW() - INTERVAL 1 HOUR""",
        (user_id,)
    )
    return int(row["cnt"]) if row else 0


# ─── FEATURE EXTRACTION ──────────────────────────────────────

def _extract_features(txn: dict) -> dict:
    avg_amount  = _get_user_avg_amount(txn["user_id"])
    frequency   = _get_user_txn_frequency(txn["user_id"])
    geo_dist    = _estimate_geo_distance(txn.get("usual_location", ""), txn.get("location", ""))
    time_risk   = _assess_time_risk(txn.get("txn_time"))

    return {
        "avg_amount":  avg_amount,
        "frequency":   frequency,
        "geo_distance": geo_dist,
        "time_risk":   time_risk
    }


def _estimate_geo_distance(usual: str, current: str) -> float:
    """
    Simplified geo-distance using known Indian city pairs.
    Returns approximate km distance. 0 if same location.
    """
    if not usual or not current:
        return 0.0

    CITY_COORDS = {
        "chennai":   (13.08, 80.27),
        "bangalore": (12.97, 77.59),
        "bengaluru": (12.97, 77.59),
        "mumbai":    (19.07, 72.87),
        "delhi":     (28.67, 77.22),
        "hyderabad": (17.38, 78.48),
        "kolkata":   (22.57, 88.36),
        "pune":      (18.52, 73.85),
        "moscow":    (55.75, 37.61),
        "london":    (51.51, -0.12),
        "dubai":     (25.20, 55.27),
    }

    u = CITY_COORDS.get(usual.lower().strip())
    c = CITY_COORDS.get(current.lower().strip())
    if not u or not c:
        # unknown city → assume moderate distance if different names
        return 500.0 if usual.lower().strip() != current.lower().strip() else 0.0

    # Haversine approximation (simplified)
    from math import radians, cos, sin, asin, sqrt
    lat1, lon1 = radians(u[0]), radians(u[1])
    lat2, lon2 = radians(c[0]), radians(c[1])
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    a = sin(dlat/2)**2 + cos(lat1)*cos(lat2)*sin(dlon/2)**2
    return round(6371 * 2 * asin(sqrt(a)), 1)


def _assess_time_risk(txn_time) -> str:
    if not txn_time:
        return "LOW"
    hour = txn_time.hour if hasattr(txn_time, "hour") else datetime.now().hour
    if 0 <= hour < 5:
        return "HIGH"    # midnight–5am
    if 22 <= hour < 24:
        return "MEDIUM"
    return "LOW"


# ─── SCORING ENGINE ──────────────────────────────────────────

def _calculate_score(txn: dict, features: dict):
    """
    Returns (score: int, reasons: list[str], sources: list[str])
    """
    score   = 0
    reasons = []
    sources = []
    amount  = float(txn.get("amount", 0))

    # ── Amount anomaly (+30) ─────────────────────────────────
    avg = features["avg_amount"]
    if avg > 0 and amount > 2 * avg:
        multiplier = round(amount / avg, 1)
        score += W_AMOUNT
        reasons.append(f"Amount ₹{amount:,.0f} is {multiplier}× your avg ₹{avg:,.0f}")
        sources.append("Transaction Amount")
    elif avg == 0 and amount > 10000:
        score += 15
        reasons.append(f"First-time large transaction: ₹{amount:,.0f}")
        sources.append("Transaction Amount")

    # ── Location anomaly (+25) ───────────────────────────────
    geo = features["geo_distance"]
    usual_loc = txn.get("usual_location", "").lower()
    curr_loc  = txn.get("location", "").lower()
    if geo > 200:
        score += W_LOCATION
        reasons.append(
            f"Transaction from {txn.get('location')} ({geo:.0f} km from usual {txn.get('usual_location')})"
        )
        sources.append(f"Location: {txn.get('location')}")
    elif usual_loc and curr_loc and usual_loc != curr_loc:
        score += 10
        reasons.append(f"Unusual location: {txn.get('location')} (normally: {txn.get('usual_location')})")
        sources.append(f"Location: {txn.get('location')}")

    # ── Device mismatch (+15) ────────────────────────────────
    usual_dev = (txn.get("usual_device") or "").lower()
    curr_dev  = (txn.get("device") or "").lower()
    known_dev = (txn.get("known_device") or "").lower()
    if usual_dev and curr_dev and usual_dev not in curr_dev:
        score += W_DEVICE
        reasons.append(f"New/unknown device: {txn.get('device')} (usual: {txn.get('usual_device')})")
        sources.append(f"Device: {txn.get('device')}")

    # ── Frequency spike (+20) ────────────────────────────────
    freq = features["frequency"]
    avg_per_day = float(txn.get("avg_txn_per_day") or 0)
    hourly_limit = max(3, avg_per_day / 4)  # expected per-hour
    if freq > hourly_limit * 2:
        score += W_FREQUENCY
        reasons.append(f"{freq} transactions in last hour (normal: ~{hourly_limit:.0f}/hr)")
        sources.append("Transaction Frequency")

    # ── Risky merchant (+10) ─────────────────────────────────
    if txn.get("merchant_risk") == "HIGH":
        score += W_MERCHANT
        reasons.append(f"High-risk merchant: {txn.get('merchant_name')} ({txn.get('merchant_category')})")
        sources.append(f"Merchant: {txn.get('merchant_name')}")

    # ── Night transaction boost ──────────────────────────────
    if features["time_risk"] == "HIGH":
        score = min(score + 5, 100)
        reasons.append("Transaction at unusual hour (midnight–5am)")

    # ── Blocked merchant ─────────────────────────────────────
    if txn.get("merchant_status") == "BLOCKED":
        score = min(score + 20, 100)
        reasons.append("Merchant is currently BLOCKED")

    return min(score, 100), reasons, sources


def _classify(score: int) -> str:
    if score >= Config.FRAUD_SCORE_FRAUD:
        return "FRAUD"
    if score >= Config.FRAUD_SCORE_SUSPICIOUS:
        return "SUSPICIOUS"
    return "GENUINE"


def _decide_action(prediction: str) -> str:
    return {
        "GENUINE":    "APPROVED",
        "SUSPICIOUS": "FLAGGED_FOR_REVIEW",
        "FRAUD":      "TRANSACTION_BLOCKED"
    }[prediction]


# ─── EXPLANATION ENGINE ──────────────────────────────────────

def _build_explanation(txn, features, reasons, sources, score) -> str:
    """
    Returns JSON string explaining HOW and FROM WHERE the fraud occurred.
    """
    prediction = _classify(score)

    explanation = {
        "summary":    _summary_text(prediction, reasons),
        "how":        reasons if reasons else ["No anomalies detected"],
        "from_where": sources if sources else ["No suspicious source"],
        "risk_factors": {
            "amount_anomaly":   float(txn["amount"]) > 2 * features["avg_amount"] if features["avg_amount"] else False,
            "location_anomaly": features["geo_distance"] > 200,
            "device_mismatch":  bool(
                txn.get("usual_device") and
                txn.get("device") and
                txn["usual_device"].lower() not in txn["device"].lower()
            ),
            "high_frequency":   features["frequency"] > 5,
            "risky_merchant":   txn.get("merchant_risk") == "HIGH",
            "night_time":       features["time_risk"] == "HIGH"
        },
        "transaction_context": {
            "amount":          float(txn["amount"]),
            "avg_amount":      features["avg_amount"],
            "location":        txn.get("location"),
            "usual_location":  txn.get("usual_location"),
            "device":          txn.get("device"),
            "usual_device":    txn.get("usual_device"),
            "merchant":        txn.get("merchant_name"),
            "merchant_risk":   txn.get("merchant_risk"),
            "geo_distance_km": features["geo_distance"],
            "time_risk":       features["time_risk"]
        }
    }
    return json.dumps(explanation)


def _summary_text(prediction: str, reasons: list) -> str:
    if prediction == "FRAUD":
        return f"HIGH RISK: {len(reasons)} fraud indicator(s) detected. Transaction blocked."
    if prediction == "SUSPICIOUS":
        return f"MEDIUM RISK: {len(reasons)} suspicious pattern(s) found. Manual review required."
    return "LOW RISK: Transaction appears normal. Approved."


# ─── DB PERSISTENCE ──────────────────────────────────────────

def _save_features(txn_id: int, features: dict):
    # Upsert (delete + insert) to avoid duplicates
    execute("DELETE FROM Features WHERE txn_id=%s", (txn_id,))
    execute(
        """INSERT INTO Features (txn_id, frequency, avg_amount, geo_distance, time_risk)
           VALUES (%s, %s, %s, %s, %s)""",
        (txn_id, features["frequency"], features["avg_amount"],
         features["geo_distance"], features["time_risk"])
    )


def _save_result(txn_id: int, prediction: str, score: int, action: str, explanation: str):
    execute("DELETE FROM Fraud_Results WHERE txn_id=%s", (txn_id,))
    execute(
        """INSERT INTO Fraud_Results
               (txn_id, prediction, probability, action_taken, fraud_score, explanation)
           VALUES (%s, %s, %s, %s, %s, %s)""",
        (txn_id, prediction, round(score/100, 2), action, score, explanation)
    )
