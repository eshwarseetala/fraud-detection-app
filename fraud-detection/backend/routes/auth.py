from flask import Blueprint, request, jsonify, g
from datetime import datetime

from utils.db import query_one, execute
from utils.security import (
    hash_password,
    create_otp,
    create_token,
    require_auth,
    get_client_ip,
    get_device
)
from config import Config

auth_bp = Blueprint("auth", __name__, url_prefix="/api/auth")


@auth_bp.route("/register", methods=["POST"])
def register():
    data = request.get_json() or {}
    name     = data.get("name", "").strip()
    email    = data.get("email", "").strip().lower()
    mobile   = data.get("mobile", "").strip()
    password = data.get("password", "")

    if not all([name, email, mobile, password]):
        return jsonify({"error": "All fields required"}), 400

    existing = query_one("SELECT user_id FROM Users WHERE email=%s", (email,))
    if existing:
        return jsonify({"error": "Email already registered"}), 409

    user_id = execute(
        """INSERT INTO Users (name, email, mobile, status, password_hash, created_at)
           VALUES (%s, %s, %s, 'ACTIVE', %s, NOW())""",
        (name, email, mobile, hash_password(password))
    )

    execute(
        """INSERT INTO Behavior_Logs (user_id, usual_location, usual_amount_range, last_updated)
           VALUES (%s, 'Unknown', '0-5000', NOW())""",
        (user_id,)
    )

    return jsonify({"message": "Registered successfully", "user_id": user_id}), 201


@auth_bp.route("/send-otp", methods=["POST"])
def send_otp():
    data  = request.get_json() or {}
    email = data.get("email", "").strip().lower()

    if not email:
        return jsonify({"error": "Email required"}), 400

    user = query_one(
        "SELECT user_id, name, status, failed_otp_count FROM Users WHERE email=%s",
        (email,)
    )
    if not user:
        return jsonify({"error": "User not found"}), 404
    if user["status"] == "BLOCKED":
        return jsonify({"error": "Account blocked. Contact support."}), 403

    otp = create_otp(user["user_id"], purpose="LoGIN")

    return jsonify({
        "message": f"OTP sent to {email}",
        "user_id": user["user_id"],
        "otp": otp,
        "expires_in_minutes": Config.OTP_EXPIRE_MINUTES
    }), 200


@auth_bp.route("/verify-otp", methods=["POST"])
def login_verify_otp():
    data     = request.get_json() or {}
    user_id  = data.get("user_id")
    code     = data.get("otp", "").strip()

    if not user_id or not code:
        return jsonify({"error": "user_id and otp required"}), 400

    user = query_one("SELECT * FROM Users WHERE user_id=%s", (user_id,))
    if not user:
        return jsonify({"error": "User not found"}), 404

    ip     = get_client_ip()
    device = get_device()
    flags  = _detect_login_fraud(user, ip, device)

    execute(
        """UPDATE Users SET last_login=%s, last_ip=%s, last_device=%s WHERE user_id=%s""",
        (datetime.now(), ip, device[:100], user_id)
    )

    token = create_token({
        "user_id": user["user_id"],
        "email":   user["email"],
        "role":    "USER"
    })

    return jsonify({
        "token": token,
        "user": {
            "user_id": user["user_id"],
            "name":    user["name"],
            "email":   user["email"]
        },
        "login_flags": flags
    }), 200


@auth_bp.route("/admin/login", methods=["POST"])
def admin_login():
    data  = request.get_json() or {}
    email = data.get("email", "").strip().lower()

    admin = query_one("SELECT * FROM Admins WHERE email=%s", (email,))
    if not admin:
        return jsonify({"error": "Invalid credentials"}), 401

    token = create_token({
        "admin_id": admin["admin_id"],
        "email":    admin["email"],
        "role":     admin["role"]
    })

    return jsonify({
        "token": token,
        "admin": {
            "admin_id": admin["admin_id"],
            "name":     admin["name"],
            "role":     admin["role"]
        }
    }), 200


@auth_bp.route("/me", methods=["GET"])
@require_auth
def me():
    user = query_one(
        "SELECT user_id, name, email, mobile, status, created_at, last_login FROM Users WHERE user_id=%s",
        (g.user_id,)
    )
    if not user:
        return jsonify({"error": "Not found"}), 404
    for k in ("created_at", "last_login"):
        if user.get(k):
            user[k] = str(user[k])
    return jsonify(user), 200


def _detect_login_fraud(user, ip, device):
    flags = []
    last_ip  = user.get("last_ip")
    last_dev = user.get("last_device")

    if last_ip and last_ip != ip:
        flags.append({"type": "NEW_IP", "detail": f"Login from new IP: {ip}"})

    if last_dev and last_dev.lower() not in device.lower():
        flags.append({"type": "NEW_DEVICE", "detail": f"Login from new device"})

    fails = query_one(
        """SELECT COUNT(*) AS cnt FROM OTP_Logs
           WHERE user_id=%s AND verified=FALSE AND sent_time >= NOW() - INTERVAL 1 HOUR""",
        (user["user_id"],)
    )
    if fails and int(fails["cnt"]) >= 2:
        flags.append({"type": "BRUTE_FORCE", "detail": f"{fails['cnt']} failed OTP attempts"})

    return flags
