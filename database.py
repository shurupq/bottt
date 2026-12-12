import os
from datetime import datetime, timedelta
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

import pg8000.dbapi

TZ = ZoneInfo("Asia/Novosibirsk")

def get_connection():
    url = urlparse(os.getenv("DATABASE_URL"))
    return pg8000.dbapi.connect(
        user=url.username,
        password=url.password,
        host=url.hostname,
        port=url.port or 5432,
        database=url.path.lstrip("/"),
        ssl_context=True
    )

def init_db():
    with get_connection() as conn:
        cursor = conn.cursor()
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
        cursor.close()
        conn.commit()

def register_user(user_id: int, name: str):
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO users (user_id, name)
            VALUES (%s, %s)
            ON CONFLICT (user_id) DO UPDATE SET name = EXCLUDED.name
        """, (user_id, name))
        cursor.close()
        conn.commit()

def get_all_users() -> list[int]:
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT user_id FROM users")
        rows = cursor.fetchall()
        cursor.close()
        return [row[0] for row in rows]

def add_pushups(user_id: int, count: int):
    now_dt = datetime.now(TZ).replace(tzinfo=None)
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO pushups (user_id, count, created_at) VALUES (%s, %s, %s)",
            (user_id, count, now_dt)
        )
        cursor.close()
        conn.commit()

def get_user_today_total(user_id: int) -> int:
    now = datetime.now(TZ).replace(tzinfo=None)
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT COALESCE(SUM(count), 0)
            FROM pushups
            WHERE user_id = %s AND created_at >= %s
        """, (user_id, today_start))
        total = cursor.fetchone()[0]
        cursor.close()
        return int(total)

def get_user_progression_data(user_id: int) -> dict:
    now = datetime.now(TZ).replace(tzinfo=None)
    two_weeks_ago = now - timedelta(days=14)
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)

    with get_connection() as conn:
        cursor = conn.cursor()
        # Суммируем отжимания по каждому дню за последние 14 дней (не считая сегодня)
        cursor.execute("""
            SELECT DATE(created_at) as day, SUM(count) as daily_total
            FROM pushups
            WHERE user_id = %s AND created_at >= %s AND created_at < %s
            GROUP BY DATE(created_at)
            ORDER BY day DESC
        """, (user_id, two_weeks_ago, today_start))
        past_days = cursor.fetchall()

        # Сколько уже сделано сегодня
        cursor.execute("""
            SELECT COALESCE(SUM(count), 0)
            FROM pushups
            WHERE user_id = %s AND created_at >= %s
        """, (user_id, today_start))
        today_done = int(cursor.fetchone()[0])
        cursor.close()

    return {
        "past_days": past_days,  # список кортежей (дата, сумма_за_день)
        "today_done": today_done
    }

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
        cursor = conn.cursor()
        for key, start_date in periods.items():
            cursor.execute("""
                SELECT u.name, COALESCE(SUM(p.count), 0)
                FROM users u
                LEFT JOIN pushups p ON u.user_id = p.user_id AND p.created_at >= %s
                GROUP BY u.user_id, u.name
                ORDER BY COALESCE(SUM(p.count), 0) DESC
            """, (start_date,))
            result[key] = cursor.fetchall()
        cursor.close()

    return result
