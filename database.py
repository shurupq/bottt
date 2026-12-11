import psycopg2
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import os
DATABASE_URL = os.getenv("DATABASE_URL")

TZ = ZoneInfo("Asia/Novosibirsk")

def get_connection():
    return psycopg2.connect(DATABASE_URL)

def init_db():
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS users (
                    user_id BIGINT PRIMARY KEY,
                    name TEXT
                )
            """)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS pushups (
                    id SERIAL PRIMARY KEY,
                    user_id BIGINT,
                    count INTEGER,
                    created_at TIMESTAMP
                )
            """)
        conn.commit()

def register_user(user_id: int, name: str):
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("""
                INSERT INTO users (user_id, name)
                VALUES (%s, %s)
                ON CONFLICT (user_id) DO UPDATE SET name = EXCLUDED.name
            """, (user_id, name))
        conn.commit()

def get_all_users() -> list[int]:
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("SELECT user_id FROM users")
            return [row[0] for row in cursor.fetchall()]

def add_pushups(user_id: int, count: int):
    now_dt = datetime.now(TZ).replace(tzinfo=None)
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                "INSERT INTO pushups (user_id, count, created_at) VALUES (%s, %s, %s)",
                (user_id, count, now_dt)
            )
        conn.commit()

def get_stats() -> dict:
    now = datetime.now(TZ).replace(tzinfo=None)
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    week_start = now - timedelta(days=7)
    month_start = now - timedelta(days=30)

    periods = {
        "today": today_start,
        "week": week_start,
        "month": month_start,
        "all": datetime(1970, 1, 1)
    }

    result = {}
    with get_connection() as conn:
        with conn.cursor() as cursor:
            for key, start_date in periods.items():
                cursor.execute("""
                    SELECT u.name, COALESCE(SUM(p.count), 0)
                    FROM users u
                    LEFT JOIN pushups p ON u.user_id = p.user_id AND p.created_at >= %s
                    GROUP BY u.user_id, u.name
                    ORDER BY COALESCE(SUM(p.count), 0) DESC
                """, (start_date,))
                result[key] = cursor.fetchall()

    return result
