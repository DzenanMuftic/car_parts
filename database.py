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
        CREATE TABLE IF NOT EXISTS car_brands (
            id   INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE
        );

        CREATE TABLE IF NOT EXISTS car_models (
            id    INTEGER PRIMARY KEY AUTOINCREMENT,
            brand TEXT NOT NULL,
            name  TEXT NOT NULL,
            UNIQUE(brand, name)
        );

        CREATE TABLE IF NOT EXISTS car_year_ranges (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            brand      TEXT NOT NULL,
            model      TEXT NOT NULL,
            year_range TEXT NOT NULL,
            silux_id   INTEGER,
            UNIQUE(brand, model, year_range)
        );

        CREATE TABLE IF NOT EXISTS fuels (
            id    INTEGER PRIMARY KEY AUTOINCREMENT,
            value TEXT NOT NULL UNIQUE,
            label TEXT NOT NULL
        );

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


def init_car_data():
    """Seed car_brands / car_models / car_year_ranges / fuels from local files.
    Uses silux_cars.json (already on disk) and FUEL_TYPES from car_data — zero
    live HTTP calls to silux.hr."""
    from car_data import SILUX_CARS, FUEL_TYPES  # imported here to avoid circular imports

    conn = get_connection()

    # Only seed when empty
    brand_count = conn.execute("SELECT COUNT(*) FROM car_brands").fetchone()[0]
    if brand_count == 0:
        for brand_raw, models in SILUX_CARS.items():
            brand = brand_raw.strip()
            conn.execute("INSERT OR IGNORE INTO car_brands (name) VALUES (?)", (brand,))
            for model_raw, year_ranges in models.items():
                model = model_raw.strip()
                conn.execute(
                    "INSERT OR IGNORE INTO car_models (brand, name) VALUES (?,?)",
                    (brand, model),
                )
                # Some entries are directly an int silux_id (no year-range level)
                if isinstance(year_ranges, int):
                    conn.execute(
                        "INSERT OR IGNORE INTO car_year_ranges "
                        "(brand, model, year_range, silux_id) VALUES (?,?,?,?)",
                        (brand, model, "", year_ranges),
                    )
                elif isinstance(year_ranges, dict):
                    for yr_raw, sid in year_ranges.items():
                        conn.execute(
                            "INSERT OR IGNORE INTO car_year_ranges "
                            "(brand, model, year_range, silux_id) VALUES (?,?,?,?)",
                            (brand, model, yr_raw.strip(), sid),
                        )

    fuel_count = conn.execute("SELECT COUNT(*) FROM fuels").fetchone()[0]
    if fuel_count == 0:
        for f in FUEL_TYPES:
            conn.execute(
                "INSERT OR IGNORE INTO fuels (value, label) VALUES (?,?)",
                (f["value"], f["label"]),
            )

    conn.commit()
    conn.close()


def get_brands() -> list:
    conn = get_connection()
    rows = conn.execute("SELECT name FROM car_brands ORDER BY name").fetchall()
    conn.close()
    return [r["name"] for r in rows]


def get_models(brand: str) -> list:
    conn = get_connection()
    rows = conn.execute(
        "SELECT DISTINCT name FROM car_models WHERE brand = ? ORDER BY name",
        (brand,),
    ).fetchall()
    conn.close()
    return [r["name"] for r in rows]


def get_year_ranges(brand: str, model: str) -> list:
    conn = get_connection()
    rows = conn.execute(
        "SELECT year_range FROM car_year_ranges "
        "WHERE brand = ? AND model = ? ORDER BY year_range DESC",
        (brand, model),
    ).fetchall()
    conn.close()
    return [r["year_range"] for r in rows]


def get_fuels() -> list:
    conn = get_connection()
    rows = conn.execute("SELECT value, label FROM fuels ORDER BY id").fetchall()
    conn.close()
    return [dict(r) for r in rows]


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
