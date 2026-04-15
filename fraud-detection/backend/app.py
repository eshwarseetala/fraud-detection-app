"""
app.py — Flask Application Entry Point
Fraud Detection System — Production Backend
"""
import os
from flask import Flask, jsonify, send_from_directory
from flask_cors import CORS
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address

from config import Config
from routes.auth        import auth_bp
from routes.fraud_routes import fraud_bp
from routes.admin       import admin_bp

app = Flask(__name__)
app.config.from_object(Config)

# ── CORS ──────────────────────────────────────────────────────
CORS(app, origins="*", supports_credentials=True)

# ── RATE LIMITER ─────────────────────────────────────────────
limiter = Limiter(
    app=app,
    key_func=get_remote_address,
    default_limits=["200 per hour", "50 per minute"],
    storage_uri="memory://"
)

# Apply stricter limits to auth endpoints
limiter.limit("10 per minute")(auth_bp)
limiter.limit("30 per minute")(fraud_bp)

# ── BLUEPRINTS ────────────────────────────────────────────────
app.register_blueprint(auth_bp)
app.register_blueprint(fraud_bp)
app.register_blueprint(admin_bp)

# ── HEALTH CHECK ─────────────────────────────────────────────
@app.route("/api/health", methods=["GET"])
def health():
    return jsonify({"status": "ok", "service": "FraudDetectionSystem"}), 200

@app.route("/test", methods=["GET"])
def test():
    return jsonify({"message": "Server is running", "frontend_dir": frontend_dir})

# ── FRONTEND ROUTES ──────────────────────────────────────────
frontend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "frontend"))

@app.route("/", methods=["GET"])
def serve_index():
    try:
        return send_from_directory(frontend_dir, "index.html")
    except Exception as e:
        return jsonify({"error": str(e), "path": frontend_dir}), 500

@app.route("/index.html", methods=["GET"])
def serve_index_alt():
    try:
        return send_from_directory(frontend_dir, "index.html")
    except Exception as e:
        return jsonify({"error": str(e), "path": frontend_dir}), 500

# ── ERROR HANDLERS ───────────────────────────────────────────
@app.errorhandler(404)
def not_found(e):
    return jsonify({"error": "Endpoint not found"}), 404

@app.errorhandler(405)
def method_not_allowed(e):
    return jsonify({"error": "Method not allowed"}), 405

@app.errorhandler(429)
def rate_limited(e):
    return jsonify({"error": "Rate limit exceeded. Please slow down."}), 429

@app.errorhandler(500)
def server_error(e):
    return jsonify({"error": str(e)}), 500

# ── WEBSOCKET-STYLE POLLING ENDPOINT ─────────────────────────
# (For real WebSockets, add flask-socketio)
@app.route("/api/admin/live-poll", methods=["GET"])
def live_poll():
    """
    Frontend can poll this every 3s for live updates.
    Returns latest 5 transactions + any new fraud alerts.
    """
    from utils.db import query_all
    latest = query_all(
        """SELECT t.txn_id, u.name, t.amount, t.location, t.txn_time,
                  fr.prediction, fr.fraud_score
           FROM Transactions t
           JOIN Users u ON t.user_id=u.user_id
           LEFT JOIN Fraud_Results fr ON t.txn_id=fr.txn_id
           ORDER BY t.txn_time DESC LIMIT 5"""
    )
    for r in latest:
        if r.get("txn_time"): r["txn_time"] = str(r["txn_time"])
    return jsonify({"transactions": latest}), 200


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=Config.DEBUG)
