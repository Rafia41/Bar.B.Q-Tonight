"""Initialize the local SQLite database from existing restaurant JSON files."""

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from models import DeliveryArea, MenuItem, RestaurantTable


BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DB_PATH = DATA_DIR / "restaurant.db"


def load_json(filename):
    """Read a JSON file from the project data directory."""
    path = DATA_DIR / filename
    with path.open("r", encoding="utf-8") as file:
        return json.load(file)


@contextmanager
def get_connection():
    """Open a connection, commit on success and roll back on failure."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")

    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def create_tables():
    """Create database tables without deleting existing records."""
    with get_connection() as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS menu (
            item_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            category TEXT NOT NULL,
            variant TEXT,
            price_pkr INTEGER CHECK (price_pkr > 0),
            description TEXT,
            allergens_json TEXT,
            vegetarian_verified INTEGER
                CHECK (vegetarian_verified IN (0, 1)),
            availability INTEGER CHECK (availability IN (0, 1)),
            source_url TEXT NOT NULL,
            description_source_url TEXT,
            description_scope TEXT,
            price_note TEXT,
            price_verified INTEGER NOT NULL CHECK (price_verified IN (0, 1)),
            demo_orderable INTEGER NOT NULL CHECK (demo_orderable IN (0, 1)),
            CHECK (demo_orderable = 0 OR price_pkr IS NOT NULL)
        );

        CREATE TABLE IF NOT EXISTS delivery_areas (
            name TEXT PRIMARY KEY COLLATE NOCASE,
            fee_pkr INTEGER NOT NULL CHECK (fee_pkr >= 0),
            eta_min_minutes INTEGER NOT NULL CHECK (eta_min_minutes > 0),
            eta_max_minutes INTEGER NOT NULL
                CHECK (eta_max_minutes >= eta_min_minutes)
        );

        CREATE TABLE IF NOT EXISTS restaurant_tables (
            table_id INTEGER PRIMARY KEY,
            seats INTEGER NOT NULL CHECK (seats BETWEEN 1 AND 10),
            location TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS orders (
            order_id TEXT PRIMARY KEY,
            customer_name TEXT NOT NULL,
            phone TEXT NOT NULL,
            area TEXT NOT NULL REFERENCES delivery_areas(name),
            address TEXT NOT NULL,
            subtotal_pkr INTEGER NOT NULL CHECK (subtotal_pkr >= 800),
            delivery_fee_pkr INTEGER NOT NULL CHECK (delivery_fee_pkr >= 0),
            total_pkr INTEGER NOT NULL
                CHECK (total_pkr = subtotal_pkr + delivery_fee_pkr),
            payment_method TEXT NOT NULL DEFAULT 'cash_on_delivery',
            status TEXT NOT NULL DEFAULT 'confirmed'
                CHECK (status IN ('confirmed', 'preparing',
                    'out_for_delivery', 'delivered', 'cancelled')),
            confirmed_at TEXT NOT NULL,
            cancelled_at TEXT,
            delivered_at TEXT
        );

        CREATE TABLE IF NOT EXISTS order_items (
            order_id TEXT NOT NULL REFERENCES orders(order_id),
            item_id TEXT NOT NULL REFERENCES menu(item_id),
            quantity INTEGER NOT NULL CHECK (quantity BETWEEN 1 AND 20),
            unit_price_pkr INTEGER NOT NULL CHECK (unit_price_pkr > 0),
            PRIMARY KEY (order_id, item_id)
        );

        CREATE TABLE IF NOT EXISTS reservations (
            reservation_id TEXT PRIMARY KEY,
            table_id INTEGER NOT NULL REFERENCES restaurant_tables(table_id),
            customer_name TEXT NOT NULL,
            phone TEXT NOT NULL,
            guests INTEGER NOT NULL CHECK (guests BETWEEN 1 AND 10),
            start_at TEXT NOT NULL,
            end_at TEXT NOT NULL CHECK (end_at > start_at),
            status TEXT NOT NULL DEFAULT 'confirmed'
                CHECK (status IN ('confirmed', 'completed', 'cancelled', 'no_show')),
            created_at TEXT NOT NULL,
            cancelled_at TEXT
        );

        CREATE TABLE IF NOT EXISTS complaints (
            complaint_id TEXT PRIMARY KEY,
            order_id TEXT NOT NULL REFERENCES orders(order_id),
            description TEXT NOT NULL CHECK (length(trim(description)) > 0),
            status TEXT NOT NULL DEFAULT 'pending_review'
                CHECK (status IN ('pending_review', 'in_review', 'resolved')),
            created_at TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_reservation_availability
        ON reservations (table_id, status, start_at, end_at);

        CREATE INDEX IF NOT EXISTS idx_complaint_order
        ON complaints (order_id);
        """)


def seed_database():
    """Validate source JSON and insert reference data only.

    UPSERT refreshes existing menu/area/table entries by ID.
    Customer orders, reservations and complaints are not reset.
    """
    menu_data = load_json("menu.json")
    policies = load_json("demo_policies.json")

    if menu_data.get("data_kind") != "official_public_menu_snapshot":
        raise ValueError("Unexpected menu data source.")
    if policies.get("official_restaurant_policy") is not False:
        raise ValueError("Expected explicitly simulated policies.")

    menu = [MenuItem.model_validate(item) for item in menu_data["items"]]
    areas = [DeliveryArea.model_validate(area)
             for area in policies["delivery"]["areas"]]
    tables = [RestaurantTable.model_validate(table)
              for table in policies["tables"]]

    if len({item.item_id for item in menu}) != len(menu):
        raise ValueError("Duplicate menu item IDs in JSON.")

    with get_connection() as conn:
        conn.executemany("""
            INSERT INTO menu (
                item_id, name, category, variant, price_pkr, description,
                allergens_json, vegetarian_verified, availability, source_url,
                description_source_url, description_scope, price_note,
                price_verified, demo_orderable
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(item_id) DO UPDATE SET
                name=excluded.name,
                category=excluded.category,
                variant=excluded.variant,
                price_pkr=excluded.price_pkr,
                description=excluded.description,
                allergens_json=excluded.allergens_json,
                vegetarian_verified=excluded.vegetarian_verified,
                availability=excluded.availability,
                source_url=excluded.source_url,
                description_source_url=excluded.description_source_url,
                description_scope=excluded.description_scope,
                price_note=excluded.price_note,
                price_verified=excluded.price_verified,
                demo_orderable=excluded.demo_orderable
        """, [
            (
                item.item_id, item.name, item.category, item.variant,
                item.price_pkr, item.description,
                json.dumps(item.allergens) if item.allergens is not None else None,
                item.vegetarian_verified, item.availability, item.source_url,
                item.description_source_url, item.description_scope,
                item.price_note, item.price_verified, item.demo_orderable
            )
            for item in menu
        ])

        conn.executemany("""
            INSERT INTO delivery_areas
                (name, fee_pkr, eta_min_minutes, eta_max_minutes)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(name) DO UPDATE SET
                fee_pkr=excluded.fee_pkr,
                eta_min_minutes=excluded.eta_min_minutes,
                eta_max_minutes=excluded.eta_max_minutes
        """, [
            (area.name, area.fee_pkr, area.eta_min_minutes, area.eta_max_minutes)
            for area in areas
        ])

        conn.executemany("""
            INSERT INTO restaurant_tables (table_id, seats, location)
            VALUES (?, ?, ?)
            ON CONFLICT(table_id) DO UPDATE SET
                seats=excluded.seats, location=excluded.location
        """, [(table.table_id, table.seats, table.location) for table in tables])


def get_menu(category=None):
    """Return menu records, optionally filtered by a menu category."""
    with get_connection() as conn:
        if category is None:
            rows = conn.execute("SELECT * FROM menu ORDER BY item_id").fetchall()
        else:
            rows = conn.execute("""
                SELECT * FROM menu
                WHERE category = ? COLLATE NOCASE
                ORDER BY item_id
            """, (category,)).fetchall()

        return [dict(row) for row in rows]


def get_menu_item(item_id):
    """Find one menu record by its generated ID."""
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM menu WHERE item_id = ?", (item_id.upper(),)
        ).fetchone()
        return dict(row) if row else None


def get_delivery_area(name):
    """Return demo delivery rules for a supported area."""
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM delivery_areas WHERE name = ?",
            (name.strip(),)
        ).fetchone()
        return dict(row) if row else None


def initialize_database():
    """Create schema and populate reference data."""
    create_tables()
    seed_database()


def show_database_summary():
    """Verify initialization with simple SQL queries."""
    with get_connection() as conn:
        menu_count = conn.execute("SELECT COUNT(*) FROM menu").fetchone()[0]
        priced_count = conn.execute(
            "SELECT COUNT(*) FROM menu WHERE price_pkr IS NOT NULL"
        ).fetchone()[0]
        area_count = conn.execute(
            "SELECT COUNT(*) FROM delivery_areas"
        ).fetchone()[0]
        table_count, seats = conn.execute(
            "SELECT COUNT(*), SUM(seats) FROM restaurant_tables"
        ).fetchone()

    print("Database initialized successfully.")
    print(f"Database path: {DB_PATH}")
    print(f"Menu records: {menu_count}")
    print(f"Priced menu records: {priced_count}")
    print(f"Demo delivery areas: {area_count}")
    print(f"Demo tables: {table_count}")
    print(f"Total demo seats: {seats}")
    print("All orders, bookings and complaints are local simulations.")


if __name__ == "__main__":
    initialize_database()
    show_database_summary()
