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
                name TEXT,
                extra_notifications BOOLEAN DEFAULT FALSE
            )
        """)
        # Добавляем колонку в существующую таблицу, если её еще нет
        cursor.execute("""
            ALTER TABLE users
            ADD COLUMN IF NOT EXISTS extra_notifications BOOLEAN DEFAULT FALSE
        """)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS pushups (
                id SERIAL PRIMARY KEY,
                user_id BIGINT,
                count INTEGER,
                created_at TIMESTAMP
            )
        """)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS abs_workouts (
                id SERIAL PRIMARY KEY,
                user_id BIGINT,
                count INTEGER,
                created_at TIMESTAMP
            )
        """)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS biceps_workouts (
                id SERIAL PRIMARY KEY,
                user_id BIGINT,
                weight NUMERIC(6, 2),
                reps INTEGER,
                created_at TIMESTAMP
            )
        """)
        cursor.close()
        conn.commit()

def register_user(user_id: int, name: str):
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO users (user_id, name, extra_notifications)
            VALUES (%s, %s, FALSE)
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

def get_extra_notify_users() -> list[int]:
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT user_id FROM users WHERE extra_notifications = TRUE")
        rows = cursor.fetchall()
        cursor.close()
        return [row[0] for row in rows]

def toggle_extra_notifications(user_id: int) -> bool:
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            UPDATE users
            SET extra_notifications = NOT COALESCE(extra_notifications, FALSE)
            WHERE user_id = %s
            RETURNING extra_notifications
        """, (user_id,))
        new_status = bool(cursor.fetchone()[0])
        cursor.close()
        conn.commit()
        return new_status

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

def add_abs(user_id: int, count: int):
    now_dt = datetime.now(TZ).replace(tzinfo=None)
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO abs_workouts (user_id, count, created_at) VALUES (%s, %s, %s)",
            (user_id, count, now_dt)
        )
        cursor.close()
        conn.commit()

def add_biceps(user_id: int, weight: float, reps: int):
    now_dt = datetime.now(TZ).replace(tzinfo=None)
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO biceps_workouts (user_id, weight, reps, created_at) VALUES (%s, %s, %s, %s)",
            (user_id, weight, reps, now_dt)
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
        cursor.execute("""
            SELECT DATE(created_at) as day, SUM(count) as daily_total
            FROM pushups
            WHERE user_id = %s AND created_at >= %s AND created_at < %s
            GROUP BY DATE(created_at)
            ORDER BY day DESC
        """, (user_id, two_weeks_ago, today_start))
        past_days = cursor.fetchall()

        cursor.execute("""
            SELECT COALESCE(SUM(count), 0)
            FROM pushups
            WHERE user_id = %s AND created_at >= %s
        """, (user_id, today_start))
        today_done = int(cursor.fetchone()[0])
        cursor.close()

    return {
        "past_days": past_days,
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
        cursor.execute("SELECT user_id, name, COALESCE(extra_notifications, FALSE) FROM users")
        users = cursor.fetchall()

        for key, start_date in periods.items():
            period_rows = []
            for user_id, name, extra_enabled in users:
                # 1. Отжимания
                cursor.execute("""
                    SELECT COALESCE(SUM(count), 0)
                    FROM pushups
                    WHERE user_id = %s AND created_at >= %s
                """, (user_id, start_date))
                pushups_total = int(cursor.fetchone()[0])

                abs_total = 0
                biceps_list = []

                # 2. Пресс и бицепс (считаем, только если включены уведомления)
                if extra_enabled:
                    cursor.execute("""
                        SELECT COALESCE(SUM(count), 0)
                        FROM abs_workouts
                        WHERE user_id = %s AND created_at >= %s
                    """, (user_id, start_date))
                    abs_total = int(cursor.fetchone()[0])

                    cursor.execute("""
                        SELECT weight, SUM(reps)
                        FROM biceps_workouts
                        WHERE user_id = %s AND created_at >= %s
                        GROUP BY weight
                        ORDER BY weight DESC
                    """, (user_id, start_date))
                    biceps_list = cursor.fetchall()

                period_rows.append({
                    "name": name,
                    "extra_enabled": bool(extra_enabled),
                    "pushups": pushups_total,
                    "abs": abs_total,
                    "biceps": biceps_list
                })

            # Сортируем по количеству отжиманий
            period_rows.sort(key=lambda x: x["pushups"], reverse=True)
            result[key] = period_rows

        cursor.close()

    return result
