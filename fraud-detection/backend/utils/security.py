"""
utils/security.py — JWT, password hashing, rate limiting helpers
"""
import jwt
import bcrypt
import random
import string
from datetime import datetime, timezone, timedelta
from functools import wraps
from flask import request, jsonify, g
from config import Config
from utils.db import query_one, execute

# ── Password helpers ─────────────────────────────────────────

def hash_password(plain: str) -> str:
    return bcrypt.hashpw(plain.encode(), bcrypt.gensalt()).decode()

def verify_password(plain: str, hashed: str) -> bool:
    return bcrypt.checkpw(plain.encode(), hashed.encode())

# ── OTP helpers ──────────────────────────────────────────────

def generate_otp(length=6) -> str:
    return "".join(random.choices(string.digits, k=length))

def create_otp(user_id: int, purpose: str = "LOGIN") -> str:
    """Generate OTP, store in OTP_Logs, return code."""
    code = generate_otp()
    ip     = request.remote_addr or "0.0.0.0"
    device = request.headers.get("User-Agent", "unknown")[:100]
    execute(
        """INSERT INTO OTP_Logs (user_id, otp_code, purpose, ip, device)
           VALUES (%s, %s, %s, %s, %s)""",
        (user_id, code, purpose, ip, device)
    )
    return code

def verify_otp(user_id: int, code: str, purpose: str = "LOGIN") -> bool:
    """Verify latest OTP for user. Returns True if valid."""
    row = query_one(
        """SELECT otp_id, otp_code, sent_time, verified
           FROM OTP_Logs
           WHERE user_id=%s AND purpose=%s
           ORDER BY otp_id DESC LIMIT 1""",
        (user_id, purpose)
    )
    if not row:
        return False
    # Already used
    if row["verified"]:
        return False
    # Expired
    age = (datetime.now() - row["sent_time"]).total_seconds() / 60
    if age > Config.OTP_EXPIRE_MINUTES:
        return False
    # Wrong code
    if row["otp_code"] != code:
        execute(
            "UPDATE Users SET failed_otp_count = failed_otp_count + 1 WHERE user_id=%s",
            (user_id,)
        )
        return False
    # Mark verified
    execute("UPDATE OTP_Logs SET verified=TRUE WHERE otp_id=%s", (row["otp_id"],))
    execute("UPDATE Users SET failed_otp_count=0 WHERE user_id=%s", (user_id,))
    return True

# ── JWT helpers ──────────────────────────────────────────────

def create_token(payload: dict, expires_delta: timedelta = None) -> str:
    exp = datetime.now(timezone.utc) + (expires_delta or Config.JWT_ACCESS_EXPIRES)
    payload = {**payload, "exp": exp, "iat": datetime.now(timezone.utc)}
    return jwt.encode(payload, Config.JWT_SECRET_KEY, algorithm="HS256")

def decode_token(token: str) -> dict:
    return jwt.decode(token, Config.JWT_SECRET_KEY, algorithms=["HS256"])

# ── Auth decorators ──────────────────────────────────────────

def require_auth(f):
    """Require valid JWT. Sets g.user_id and g.role."""
    @wraps(f)
    def wrapper(*args, **kwargs):
        auth = request.headers.get("Authorization", "")
        if not auth.startswith("Bearer "):
            return jsonify({"error": "Missing token"}), 401
        try:
            payload = decode_token(auth.split(" ")[1])
            g.user_id = payload["user_id"]
            g.role    = payload.get("role", "USER")
        except jwt.ExpiredSignatureError:
            return jsonify({"error": "Token expired"}), 401
        except jwt.InvalidTokenError:
            return jsonify({"error": "Invalid token"}), 401
        return f(*args, **kwargs)
    return wrapper

def require_admin(f):
    """Require JWT with role=ADMIN or SUPER_ADMIN."""
    @wraps(f)
    def wrapper(*args, **kwargs):
        auth = request.headers.get("Authorization", "")
        if not auth.startswith("Bearer "):
            return jsonify({"error": "Missing token"}), 401
        try:
            payload = decode_token(auth.split(" ")[1])
            if payload.get("role") not in ("ADMIN", "SUPER_ADMIN", "ANALYST"):
                return jsonify({"error": "Admin access required"}), 403
            g.admin_id = payload["admin_id"]
            g.role     = payload["role"]
        except jwt.InvalidTokenError:
            return jsonify({"error": "Invalid token"}), 401
        return f(*args, **kwargs)
    return wrapper

# ── IP / device helpers ──────────────────────────────────────

def get_client_ip() -> str:
    return (request.headers.get("X-Forwarded-For") or request.remote_addr or "0.0.0.0").split(",")[0].strip()

def get_device() -> str:
    return request.headers.get("User-Agent", "unknown")[:100]
