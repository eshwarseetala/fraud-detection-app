"""
utils/db.py — MySQL connection pool using PyMySQL
"""
import pymysql
import pymysql.cursors
from config import Config

def get_db():
    """Return a new DB connection (use as context manager)."""
    conn = pymysql.connect(
        host=Config.DB_HOST,
        port=Config.DB_PORT,
        user=Config.DB_USER,
        password=Config.DB_PASSWORD,
        database=Config.DB_NAME,
        charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor,
        autocommit=False
    )
    return conn

def query_one(sql, params=()):
    """Execute SQL, return a single row dict or None."""
    with get_db() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchone()

def query_all(sql, params=()):
    """Execute SQL, return list of row dicts."""
    with get_db() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchall()

def execute(sql, params=()):
    """Execute INSERT/UPDATE/DELETE. Return lastrowid."""
    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
        conn.commit()
        return cur.lastrowid
    except Exception as e:
        conn.rollback()
        raise e
    finally:
        conn.close()
