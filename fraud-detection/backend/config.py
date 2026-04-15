"""
config.py — Central configuration for Fraud Detection System
"""
import os
from datetime import timedelta

class Config:
    # ── Database ──────────────────────────────────────────────
    DB_HOST     = os.getenv("DB_HOST",     "localhost")
    DB_PORT     = int(os.getenv("DB_PORT", "3306"))
    DB_NAME     = os.getenv("DB_NAME",     "FraudDetectionSystem")
    DB_USER     = os.getenv("DB_USER",     "root")
    DB_PASSWORD = os.getenv("DB_PASSWORD", "Admin123")

    # ── JWT ───────────────────────────────────────────────────
    JWT_SECRET_KEY      = os.getenv("JWT_SECRET_KEY", "CHANGE_ME_IN_PRODUCTION_32CHARS!")
    JWT_ACCESS_EXPIRES  = timedelta(hours=8)
    JWT_REFRESH_EXPIRES = timedelta(days=7)

    # ── App ───────────────────────────────────────────────────
    DEBUG        = os.getenv("FLASK_DEBUG", "false").lower() == "true"
    FRONTEND_URL = os.getenv("FRONTEND_URL", "http://localhost:5000")

    # ── OTP ───────────────────────────────────────────────────
    OTP_EXPIRE_MINUTES    = 5
    OTP_MAX_FAILS         = 3   # block after 3 failures

    # ── Fraud thresholds ──────────────────────────────────────
    FRAUD_SCORE_FRAUD      = 71
    FRAUD_SCORE_SUSPICIOUS = 31
