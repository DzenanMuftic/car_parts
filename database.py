"""SQLite database operations for the car parts shop."""

import sqlite3
import json
import os
from datetime import datetime

DB_PATH = os.path.join(os.path.dirname(__file__), "car_parts.db")


def get_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    """Initialize database schema."""
    conn = get_connection()
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS orders (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at  TEXT    NOT NULL DEFAULT (datetime('now')),
            status      TEXT    NOT NULL DEFAULT 'pending',
            part_name   TEXT    NOT NULL,
            part_url    TEXT,
            part_image  TEXT,
            car_brand   TEXT,
            car_model   TEXT,
            car_year    TEXT,
            fuel_type   TEXT,
            original_price  REAL,
            final_price     REAL,
            currency        TEXT DEFAULT 'KM',
            customer_name   TEXT,
            customer_email  TEXT,
            customer_phone  TEXT,
            notes       TEXT
        );

        CREATE TABLE IF NOT EXISTS search_log (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            searched_at TEXT    NOT NULL DEFAULT (datetime('now')),
            brand       TEXT,
            model       TEXT,
            year        TEXT,
            fuel_type   TEXT,
            part_name   TEXT,
            results_count INTEGER DEFAULT 0
        );
    """)
    conn.commit()
    conn.close()


def save_order(data: dict) -> int:
    """Save a new order and return the order ID."""
    conn = get_connection()
    cursor = conn.execute(
        """
        INSERT INTO orders
            (part_name, part_url, part_image, car_brand, car_model, car_year,
             fuel_type, original_price, final_price, currency,
             customer_name, customer_email, customer_phone, notes)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """,
        (
            data.get("part_name", ""),
            data.get("part_url", ""),
            data.get("part_image", ""),
            data.get("car_brand", ""),
            data.get("car_model", ""),
            data.get("car_year", ""),
            data.get("fuel_type", ""),
            data.get("original_price"),
            data.get("final_price"),
            data.get("currency", "KM"),
            data.get("customer_name", ""),
            data.get("customer_email", ""),
            data.get("customer_phone", ""),
            data.get("notes", ""),
        ),
    )
    conn.commit()
    order_id = cursor.lastrowid
    conn.close()
    return order_id


def get_orders() -> list:
    """Return all orders, newest first."""
    conn = get_connection()
    rows = conn.execute(
        "SELECT * FROM orders ORDER BY created_at DESC"
    ).fetchall()
    conn.close()
    return [dict(row) for row in rows]


def get_order(order_id: int) -> dict | None:
    conn = get_connection()
    row = conn.execute(
        "SELECT * FROM orders WHERE id = ?", (order_id,)
    ).fetchone()
    conn.close()
    return dict(row) if row else None


def update_order_status(order_id: int, status: str):
    conn = get_connection()
    conn.execute(
        "UPDATE orders SET status = ? WHERE id = ?", (status, order_id)
    )
    conn.commit()
    conn.close()


def log_search(brand: str, model: str, year: str, fuel_type: str,
               part_name: str, results_count: int):
    conn = get_connection()
    conn.execute(
        """INSERT INTO search_log (brand, model, year, fuel_type, part_name, results_count)
           VALUES (?,?,?,?,?,?)""",
        (brand, model, year, fuel_type, part_name, results_count),
    )
    conn.commit()
    conn.close()
