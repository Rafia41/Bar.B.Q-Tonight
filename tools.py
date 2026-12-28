"""DineTonight AI: local, simulated order tools, not a restaurant integration."""

import argparse
import json
import secrets
import re
import unicodedata
from datetime import date, datetime, time, timedelta, timezone

from pydantic import ValidationError

from database import get_connection, get_menu
from models import OrderItem, OrderRequest, ReservationRequest, ComplaintRequest

CANCELLATION_WINDOW_MINUTES = 5  # Local demo rule only.
MINIMUM_SUBTOTAL = 800  # Existing local database CHECK; not a restaurant policy.
PKT = timezone(timedelta(hours=5))
RESERVATION_DURATION_MINUTES = 90
MAX_ADVANCE_DAYS = 30
RESERVATION_CANCEL_HOURS = 2
COMPLAINT_REPORT_HOURS = 24
COMPLAINT_REVIEW_WORKING_DAYS = 2
RESERVATION_NOTE = "Local classroom simulation only; not actual restaurant availability or policy."
DEMO_NOTE = (
    "Local classroom simulation only. Published menu prices are used as "
    "demo unit prices; actual SST, fees and availability are unverified."
)


def _menu_key(value):
    """Normalize common spellings, punctuation and spacing without guessing dishes."""
    value = unicodedata.normalize("NFKC", str(value or "")).casefold()
    value = re.sub(
        r"\bbar[\W_]*b[\W_]*q\b|\bbarbeque\b|\bbarbecue\b|\bb[\W_]*b[\W_]*q\b",
        "bbq", value
    )
    value = re.sub(r"\b(?:kebabs?|kababs?|kabobs?)\b", "kabab", value)
    value = re.sub(r"\bplatters\b", "platter", value)
    value = re.sub(r"\btikkas\b", "tikka", value)
    return " ".join(re.findall(r"\w+", value.replace("_", " ")))


def search_menu(query: str = "", max_price_pkr: int | None = None) -> dict:
    """Search stored menu by dish, category or budget; supports BBQ aliases."""
    key = _menu_key(query)
    words = set(key.split())
    ranked = []

    for item in get_menu():
        name = _menu_key(item["name"])
        variant = _menu_key(item.get("variant"))
        category = _menu_key(item["category"])
        dish_words = set(f"{name} {variant}".split())
        searchable = dish_words | set(category.split())

        if words and not words.issubset(searchable):
            continue

        if key and key in (name, f"{name} {variant}".strip()):
            rank = 0
        elif words.issubset(dish_words):
            rank = 1
        else:
            rank = 2

        result = {
            "item_id": item["item_id"],
            "name": item["name"],
            "category": item["category"],
            "price_pkr": item["price_pkr"],
            "source": item["source_url"],
        }
        # Keep verified descriptions and variants available without adding nulls
        # to every result; preserve any qualifications from the saved source.
        for field in ("variant", "description", "description_source_url",
                      "description_scope", "price_note"):
            if item.get(field):
                result[field] = item[field]
        ranked.append((rank, result))

    # Exact dish matches take priority (including multiple priced variants).
    # Apply budget AFTER this selection to avoid substituting another dish
    # simply because the exact requested one exceeds the requested budget.
    if key and any(rank == 0 for rank, _ in ranked):
        ranked = [(rank, item) for rank, item in ranked if rank == 0]
    ranked.sort(key=lambda row: row[0])

    results = [
        item for _, item in ranked
        if max_price_pkr is None or (
            item["price_pkr"] is not None and item["price_pkr"] <= max_price_pkr
        )
    ]
    return {
        "status": "success" if results else "not_found",
        "total_results": len(results),
        "items": results,
        "note": "Published menu snapshot; live availability unverified.",
    }


def direct_menu_reply(prompt: str) -> str | None:
    """Answer unambiguous read-only menu requests directly from SQLite.

    Return None for transactional, conversational, ambiguous or unsupported
    questions so the normal Pydantic AI agent can handle them.
    """
    query = _menu_key(prompt)
    if not query or re.search(
        r"\b(order|buy|book|reserve|cancel|complaint|refund|track|status|"
        r"delivery|address|phone|allergy|allergen|without|confirm|chahiye)\b",
        query,
    ):
        return None

    # Strip only known read-only request phrases, not arbitrary words.
    query = re.sub(
        r"^(?:please\s+)?(?:show me|show|list all|list|tell me about|"
        r"tell me|what is the price of|what is|what are|how much is|"
        r"price of|do you have|do you serve)\s+", "", query
    )
    query = re.sub(r"^(?:all|the)\s+", "", query)
    query = re.sub(
        r"\s+(?:options|items|menu|prices?|ki prices?|dikhao|"
        r"batao|kya hai|kya hain|available)$", "", query
    )
    if not query:
        return None

    aliases = {
        "dessert": "desserts", "sweet": "desserts", "sweets": "desserts",
        "meetha": "desserts", "meethay": "desserts",
        "drinks": "beverages", "beverage": "beverages",
        "starters": "appetizers", "appetizer": "appetizers",
        "seafood": "seafood specialities",
        "bbq platter": "bbq special platter",
        "bbq dishes": "bbq dishes",
        "bbq specialities": "bbq specialities",
        "tandoor": "from our tandoor",
    }
    query = aliases.get(query, query)

    menu = get_menu()
    # Use a true category match before dish matching. Never infer that a
    # category is empty from a RAG top-k selection.
    category = next(
        (item["category"] for item in menu
         if _menu_key(item["category"]) == query), None
    )
    known_name = any(
        query in (_menu_key(item["name"]),
                  _menu_key(f"{item['name']} {item.get('variant') or ''}"))
        for item in menu
    )
    # These are unambiguous browse terms, not orders or requests to mutate data.
    browse_terms = {"platter", "bbq", "kabab", "seekh kabab", "soup",
                    "salad", "naan", "tikka", "steak"}
    if category is None and not known_name and query not in browse_terms:
        return None
    if category is not None:
        items = [item for item in menu if item["category"] == category]
    else:
        items = search_menu(query)["items"]
    if not items:
        return None

    def cell(value):
        value = " ".join(str(value or "").splitlines())
        return re.sub(r"([\\|*_<>])", r"\\\1", value)

    def price(item):
        amount = item.get("price_pkr")
        return f"{amount:,}" if amount is not None else "Not published"

    heading = category or (items[0]["name"] if len(items) == 1 else "Matching dishes")
    lines = [
        f"**{cell(heading)}**",
        "",
        "| Dish | Price (PKR) |",
        "| :--- | ---: |",
    ]
    for item in items:
        name = cell(item["name"])
        if item.get("variant"):
            name += f" ({cell(item['variant'])})"
        lines.append(f"| {name} | {price(item)} |")
    if len(items) == 1 and items[0].get("description"):
        lines += ["", cell(items[0]["description"])]
        if items[0].get("description_scope"):
            lines += [cell(items[0]["description_scope"])]
    sources = list(dict.fromkeys(
        url for item in items
        for url in (item.get("source_url") or item.get("source"),
                    item.get("description_source_url") if len(items) == 1 else None)
        if url and url.startswith("https://www.barbq-tonight.com/")
    ))
    lines += ["", f"**{len(items)}** listed dish(es)." if len(items) > 1 else "",
              "Published prices exclude applicable SST. Live availability is unverified."]
    if sources:
        lines += ["", " · ".join(
            f"[Menu source {i + 1}]({url})" for i, url in enumerate(sources)
        )]
    lines += ["", "Would you like to order an item?"]
    return "\n".join(lines)


def _quote(conn, items: list[OrderItem], area: str) -> dict:
    """Calculate with authoritative local DB prices using one connection."""
    if not items:
        return {"status": "invalid_order", "message": "Select at least one item."}

    ids = [item.item_id.upper() for item in items]
    if len(ids) != len(set(ids)):
        return {"status": "invalid_order", "message": "Combine duplicate item IDs."}

    delivery = conn.execute(
        "SELECT * FROM delivery_areas WHERE name = ? COLLATE NOCASE",
        (area.strip(),),
    ).fetchone()

    if delivery is None:
        return {"status": "unsupported_area",
                "message": "Area is not configured in the local demo."}

    lines = []
    subtotal = 0
    for item in items:
        row = conn.execute(
            "SELECT * FROM menu WHERE item_id = ?", (item.item_id.upper(),)
        ).fetchone()

        if row is None:
            return {"status": "item_not_found", "item_id": item.item_id}
        if (not row["demo_orderable"] or not row["price_verified"]
                or row["price_pkr"] is None or row["availability"] == 0):
            return {"status": "item_not_orderable", "item_id": item.item_id}

        unit_price = row["price_pkr"]
        line_total = unit_price * item.quantity
        subtotal += line_total
        lines.append({
            "item_id": row["item_id"],
            "name": row["name"],
            "quantity": item.quantity,
            "unit_price_pkr": unit_price,
            "line_total_pkr": line_total,
        })

    delivery_fee = delivery["fee_pkr"]
    return {
        "status": "success" if subtotal >= MINIMUM_SUBTOTAL else "minimum_not_met",
        "items": lines,
        "area": delivery["name"],
        "subtotal_pkr": subtotal,
        "delivery_fee_pkr": delivery_fee,
        "total_pkr": subtotal + delivery_fee,
        "minimum_subtotal_pkr": MINIMUM_SUBTOTAL,
        "payment_method": "cash_on_delivery",
        "note": DEMO_NOTE,
    }


def calculate_order_total(items: list[OrderItem], area: str) -> dict:
    """Return a simulated quote without placing or saving an order."""
    try:
        validated = [OrderItem.model_validate(item) for item in items]
    except (ValidationError, TypeError):
        return {"status": "invalid_order", "message": "Check item IDs and quantities."}

    with get_connection() as conn:
        return _quote(conn, validated, area)


REFERENCE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
REFERENCE_LENGTH = 8
REFERENCE_TABLES = {
    "ORD": ("orders", "order_id"),
    "RES": ("reservations", "reservation_id"),
    "CMP": ("complaints", "complaint_id"),
}


def _new_reference_id(conn, prefix: str) -> str:
    """Generate a short, readable reference inside the caller's write transaction."""
    # Only the fixed table/column pairs above may be interpolated into SQL.
    table, column = REFERENCE_TABLES[prefix]
    for _ in range(32):
        reference = prefix + "-" + "".join(
            secrets.choice(REFERENCE_ALPHABET) for _ in range(REFERENCE_LENGTH)
        )
        if conn.execute(f"SELECT 1 FROM {table} WHERE {column} = ?", (reference,)).fetchone() is None:
            return reference
    raise RuntimeError("Could not generate a unique reference.")


def place_order(
    order: OrderRequest,
    expected_total_pkr: int,
    confirmed: bool = False,
) -> dict:
    """Save a local demo order only after the caller explicitly confirms its details.

    The calling application must obtain real user confirmation of items,
    total and address. This boolean alone cannot establish user consent.
    """
    if confirmed is not True:
        return {"status": "confirmation_required",
                "message": "Confirm items, total and delivery address first."}

    if type(expected_total_pkr) is not int or expected_total_pkr <= 0:
        return {"status": "invalid_total"}

    try:
        order = OrderRequest.model_validate(order)
    except ValidationError:
        return {"status": "invalid_order", "message": "Check the order details."}

    # Both inserts are part of one SQLite transaction. The connection context
    # commits on success or rolls back on an exception.
    with get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        quote = _quote(conn, order.items, order.area)

        if quote["status"] != "success":
            return quote

        if quote["total_pkr"] != expected_total_pkr:
            return {"status": "total_changed", "quote": quote,
                    "message": "Present the updated quote and confirm again."}

        order_id = _new_reference_id(conn, "ORD")
        confirmed_at = datetime.now(PKT).isoformat(timespec="seconds")

        conn.execute("""
            INSERT INTO orders (
                order_id, customer_name, phone, area, address,
                subtotal_pkr, delivery_fee_pkr, total_pkr,
                payment_method, status, confirmed_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            order_id, order.customer_name, order.phone, quote["area"],
            order.address, quote["subtotal_pkr"], quote["delivery_fee_pkr"],
            quote["total_pkr"], "cash_on_delivery", "confirmed", confirmed_at,
        ))

        conn.executemany("""
            INSERT INTO order_items (
                order_id, item_id, quantity, unit_price_pkr
            ) VALUES (?, ?, ?, ?)
        """, [
            (order_id, line["item_id"], line["quantity"], line["unit_price_pkr"])
            for line in quote["items"]
        ])

    # Returned only after the transaction commits successfully.
    return {
        "status": "confirmed",
        "order_id": order_id,
        "items": quote["items"],
        "subtotal_pkr": quote["subtotal_pkr"],
        "delivery_fee_pkr": quote["delivery_fee_pkr"],
        "total_pkr": quote["total_pkr"],
        "payment_method": "cash_on_delivery",
        "confirmed_at": confirmed_at,
        "note": "Simulated order saved locally. No actual restaurant order placed.",
    }


def get_order_status(order_id: str) -> dict:
    """Retrieve a local demo order by ID, without returning customer PII."""
    order_id = order_id.strip().upper()
    with get_connection() as conn:
        order = conn.execute("""
            SELECT order_id, status, subtotal_pkr, delivery_fee_pkr,
                   total_pkr, confirmed_at, cancelled_at, delivered_at
            FROM orders WHERE order_id = ?
        """, (order_id,)).fetchone()

        if order is None:
            return {"status": "not_found", "message": "Order ID not found."}

        rows = conn.execute("""
            SELECT oi.item_id, m.name, oi.quantity, oi.unit_price_pkr
            FROM order_items AS oi
            JOIN menu AS m ON m.item_id = oi.item_id
            WHERE oi.order_id = ?
            ORDER BY oi.item_id
        """, (order_id,)).fetchall()

    return {
        "status": "success",
        "order_id": order["order_id"],
        "order_status": order["status"],
        "items": [dict(row) for row in rows],
        "subtotal_pkr": order["subtotal_pkr"],
        "delivery_fee_pkr": order["delivery_fee_pkr"],
        "total_pkr": order["total_pkr"],
        "confirmed_at": order["confirmed_at"],
        "cancelled_at": order["cancelled_at"],
        "delivered_at": order["delivered_at"],
        "note": "Local simulated order status only.",
    }


def cancel_order(order_id: str, confirmed: bool = False) -> dict:
    """Cancel a confirmed local demo order within five minutes of placement.

    The calling application must obtain explicit user consent before calling
    with confirmed=True. This flag is not itself evidence of consent.
    """
    order_id = order_id.strip().upper()

    if confirmed is not True:
        return {"status": "confirmation_required",
                "message": "Confirm that you want to cancel this order."}

    with get_connection() as conn:
        # Lock before reading to prevent another writer changing the status.
        conn.execute("BEGIN IMMEDIATE")
        order = conn.execute("""
            SELECT status, confirmed_at, cancelled_at
            FROM orders WHERE order_id = ?
        """, (order_id,)).fetchone()

        if order is None:
            return {"status": "not_found", "message": "Order ID not found."}

        if order["status"] == "cancelled":
            return {"status": "already_cancelled", "order_id": order_id,
                    "cancelled_at": order["cancelled_at"]}

        if order["status"] != "confirmed":
            return {"status": "not_eligible", "order_id": order_id,
                    "order_status": order["status"],
                    "message": "Only confirmed demo orders can be cancelled."}

        try:
            created = datetime.fromisoformat(order["confirmed_at"])
            if created.tzinfo is None:
                raise ValueError("Missing timezone")
            now = datetime.now(PKT)
            elapsed = now - created
        except (ValueError, TypeError):
            return {"status": "invalid_timestamp",
                    "message": "Order confirmation time cannot be verified."}

        if elapsed < timedelta(0):
            return {"status": "invalid_timestamp",
                    "message": "Order confirmation time is in the future."}

        if elapsed > timedelta(minutes=CANCELLATION_WINDOW_MINUTES):
            return {"status": "cancellation_window_expired",
                    "order_id": order_id,
                    "message": "The local five-minute cancellation window has expired."}

        cancelled_at = now.isoformat(timespec="seconds")

        conn.execute("""
            UPDATE orders
            SET status = 'cancelled', cancelled_at = ?
            WHERE order_id = ? AND status = 'confirmed'
        """, (cancelled_at, order_id))

    return {
        "status": "cancelled",
        "order_id": order_id,
        "cancelled_at": cancelled_at,
        "note": "Local demo order cancelled. No real restaurant action taken.",
    }


# ------------------ TABLE RESERVATION TOOLS ------------------


def _reservation_slot(guests: int, booking_date: date, booking_time: time) -> dict:
    """Validate local demo party size, date and full booking interval."""
    if type(guests) is not int or not 1 <= guests <= 10:
        return {"status": "invalid_party_size", "message": "Demo bookings allow 1 to 10 guests."}

    if (type(booking_date) is not date or not isinstance(booking_time, time)
            or booking_time.tzinfo is not None or booking_time.second
            or booking_time.microsecond):
        return {"status": "invalid_time",
                "message": "Use a date and Pakistan local time in HH:MM format."}

    now = datetime.now(PKT)
    start = datetime.combine(booking_date, booking_time, tzinfo=PKT)
    end = start + timedelta(minutes=RESERVATION_DURATION_MINUTES)

    if start <= now:
        return {"status": "past_time", "message": "Choose a future time."}
    if booking_date > now.date() + timedelta(days=MAX_ADVANCE_DAYS):
        return {"status": "too_far_in_advance",
                "message": "Local demo bookings allow up to 30 calendar days in advance."}

    # These are local demo scheduling settings, NOT published restaurant hours.
    opening = time(14, 0) if booking_date.weekday() == 4 else time(12, 0)
    closing = datetime.combine(booking_date, time(23, 0), tzinfo=PKT)
    if booking_time < opening or end > closing:
        return {
            "status": "outside_demo_hours",
            "message": "The complete 90-minute booking must fit the local demo hours.",
            "demo_open": opening.strftime("%H:%M"),
            "last_start": "21:30",
            "note": RESERVATION_NOTE,
        }

    return {
        "status": "success",
        "guests": guests,
        "start_at": start.isoformat(timespec="seconds"),
        "end_at": end.isoformat(timespec="seconds"),
    }


def _available_tables(conn, slot: dict) -> list[dict]:
    """Find fitting tables without an overlapping confirmed reservation."""
    rows = conn.execute("""
        SELECT t.table_id, t.seats, t.location
        FROM restaurant_tables AS t
        WHERE t.seats >= ?
          AND NOT EXISTS (
              SELECT 1 FROM reservations AS r
              WHERE r.table_id = t.table_id
                AND r.status = 'confirmed'
                AND r.start_at < ?
                AND r.end_at > ?
          )
        ORDER BY t.seats, t.table_id
    """, (slot["guests"], slot["end_at"], slot["start_at"])).fetchall()
    return [dict(row) for row in rows]


def check_table_availability(guests: int, booking_date: date, booking_time: time) -> dict:
    """Check demo table availability; dates are YYYY-MM-DD, times HH:MM in PKT."""
    slot = _reservation_slot(guests, booking_date, booking_time)
    if slot["status"] != "success":
        return slot
    with get_connection() as conn:
        tables = _available_tables(conn, slot)

    if not tables:
        return {**slot, "status": "unavailable", "available_tables": [],
                "message": "No fitting demo table for this interval.", "note": RESERVATION_NOTE}
    return {
        **slot,
        "available_tables": tables,
        "recommended_table": tables[0],
        "duration_minutes": RESERVATION_DURATION_MINUTES,
        "booking_fee_pkr": 0,
        "note": RESERVATION_NOTE,
    }


def book_table(reservation: ReservationRequest, expected_table_id: int,
               confirmed: bool = False) -> dict:
    """Book the exact reviewed, fitting available table after explicit confirmation."""
    if confirmed is not True:
        return {"status": "confirmation_required",
                "message": "Confirm the date, time, guests and table first."}
    if type(expected_table_id) is not int or expected_table_id <= 0:
        return {"status": "invalid_table", "message": "Review the available table first."}
    try:
        reservation = ReservationRequest.model_validate(reservation)
    except ValidationError:
        return {"status": "invalid_reservation",
                "message": "Check customer details, party size, date and time."}

    with get_connection() as conn:
        # Recheck under a write lock so competing bookings cannot overlap.
        conn.execute("BEGIN IMMEDIATE")
        slot = _reservation_slot(reservation.guests, reservation.booking_date,
                                 reservation.booking_time)
        if slot["status"] != "success":
            return slot
        tables = _available_tables(conn, slot)
        if not tables:
            return {"status": "unavailable", "message": "No fitting demo table remains."}
        # The explicitly reviewed table may be any available table that fits.
        # Never silently substitute a different table when the selected one is taken.
        table = next((t for t in tables if t["table_id"] == expected_table_id), None)
        if table is None:
            return {"status": "availability_changed", "recommended_table": tables[0],
                    "message": "The selected table is no longer available for this party and time. Choose and confirm another table."}

        reservation_id = _new_reference_id(conn, "RES")
        created_at = datetime.now(PKT).isoformat(timespec="seconds")
        conn.execute("""
            INSERT INTO reservations (
                reservation_id, table_id, customer_name, phone, guests,
                start_at, end_at, status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 'confirmed', ?)
        """, (reservation_id, table["table_id"], reservation.customer_name,
              reservation.phone, reservation.guests, slot["start_at"],
              slot["end_at"], created_at))

    return {
        "status": "confirmed", "reservation_id": reservation_id,
        "table": table, "guests": reservation.guests,
        "start_at": slot["start_at"], "end_at": slot["end_at"],
        "booking_fee_pkr": 0, "created_at": created_at,
        "note": RESERVATION_NOTE,
    }


def get_reservation_status(reservation_id: str) -> dict:
    """Look up a local reservation without exposing name or phone."""
    reservation_id = reservation_id.strip().upper()
    with get_connection() as conn:
        row = conn.execute("""
            SELECT r.reservation_id, r.status AS reservation_status,
                   r.guests, r.start_at, r.end_at, r.created_at, r.cancelled_at,
                   t.table_id, t.seats, t.location
            FROM reservations AS r
            JOIN restaurant_tables AS t ON t.table_id = r.table_id
            WHERE r.reservation_id = ?
        """, (reservation_id,)).fetchone()
    if row is None:
        return {"status": "not_found", "message": "Reservation ID not found."}
    return {"status": "success", **dict(row), "note": RESERVATION_NOTE}


def cancel_reservation(reservation_id: str, confirmed: bool = False) -> dict:
    """Cancel a local confirmed booking at least two hours before its start."""
    reservation_id = reservation_id.strip().upper()
    if confirmed is not True:
        return {"status": "confirmation_required",
                "message": "Confirm that you want to cancel this reservation."}

    with get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("""
            SELECT status, start_at, cancelled_at
            FROM reservations WHERE reservation_id = ?
        """, (reservation_id,)).fetchone()
        if row is None:
            return {"status": "not_found", "message": "Reservation ID not found."}
        if row["status"] == "cancelled":
            return {"status": "already_cancelled", "reservation_id": reservation_id,
                    "cancelled_at": row["cancelled_at"]}
        if row["status"] != "confirmed":
            return {"status": "not_eligible", "reservation_status": row["status"]}
        try:
            start = datetime.fromisoformat(row["start_at"])
            if start.tzinfo is None:
                raise ValueError("Missing timezone")
        except (ValueError, TypeError):
            return {"status": "invalid_timestamp", "message": "Cannot verify booking time."}

        now = datetime.now(PKT)
        if start - now < timedelta(hours=RESERVATION_CANCEL_HOURS):
            return {"status": "cancellation_window_expired",
                    "message": "Local demo cancellation requires at least two hours' notice."}

        cancelled_at = now.isoformat(timespec="seconds")
        conn.execute("""
            UPDATE reservations SET status = 'cancelled', cancelled_at = ?
            WHERE reservation_id = ? AND status = 'confirmed'
        """, (cancelled_at, reservation_id))

    return {"status": "cancelled", "reservation_id": reservation_id,
            "cancelled_at": cancelled_at, "note": RESERVATION_NOTE}


# ------------------ COMPLAINT MANAGEMENT TOOLS ------------------

COMPLAINT_NOTE = (
    "Local classroom simulation only. No real restaurant complaint or "
    "refund request is submitted. Manager review target: two working days."
)


def _complaint_eligibility(conn, order_id: str, now: datetime) -> dict:
    """Check the referenced order and the local 24-hour reporting window."""
    order = conn.execute("""
        SELECT order_id, status, confirmed_at, delivered_at
        FROM orders WHERE order_id = ?
    """, (order_id,)).fetchone()
    if order is None:
        return {"status": "not_found", "message": "Order ID not found."}

    # Use delivery time when recorded. Orders without a delivery timestamp
    # use confirmation time for this classroom demonstration.
    reference_field = "delivered_at" if order["delivered_at"] else "confirmed_at"
    try:
        reference = datetime.fromisoformat(order[reference_field])
        if reference.tzinfo is None:
            raise ValueError("Missing timezone")
        reference = reference.astimezone(PKT)
    except (ValueError, TypeError):
        return {"status": "invalid_timestamp",
                "message": "Cannot verify the order reporting time."}

    if reference > now:
        return {"status": "invalid_timestamp",
                "message": "The order reporting time is in the future."}

    deadline = reference + timedelta(hours=COMPLAINT_REPORT_HOURS)
    details = {
        "order_id": order["order_id"], "order_status": order["status"],
        "reference_field": reference_field,
        "report_deadline": deadline.isoformat(timespec="seconds"),
        "note": COMPLAINT_NOTE,
    }
    if now > deadline:
        return {"status": "reporting_window_expired", **details,
                "message": "The local 24-hour complaint reporting window has expired."}

    return {"status": "eligible", **details}


def check_complaint_eligibility(order_id: str) -> dict:
    """Check if an existing local order is within the complaint reporting window."""
    order_id = order_id.strip().upper()
    with get_connection() as conn:
        return _complaint_eligibility(conn, order_id, datetime.now(PKT))


def _normalized_complaint(text: str) -> str:
    """Normalize case and whitespace for exact-duplicate detection."""
    return " ".join(text.split()).casefold()


def submit_complaint(complaint: ComplaintRequest, confirmed: bool = False) -> dict:
    """Save a customer-confirmed complaint for simulated manager review."""
    if confirmed is not True:
        return {"status": "confirmation_required",
                "message": "Confirm the order ID and complaint description first."}

    try:
        complaint = ComplaintRequest.model_validate(complaint)
    except ValidationError:
        return {"status": "invalid_complaint",
                "message": "A valid order ID and non-empty description are required."}

    order_id = complaint.order_id.strip().upper()
    description = complaint.description.strip()
    normalized = _normalized_complaint(description)

    with get_connection() as conn:
        # Validate, detect exact duplicate, and insert in one transaction.
        conn.execute("BEGIN IMMEDIATE")
        eligibility = _complaint_eligibility(conn, order_id, datetime.now(PKT))
        if eligibility["status"] != "eligible":
            return eligibility

        rows = conn.execute("""
            SELECT complaint_id, description, status FROM complaints
            WHERE order_id = ?
        """, (order_id,)).fetchall()
        for row in rows:
            if _normalized_complaint(row["description"]) == normalized:
                return {"status": "duplicate_complaint",
                        "complaint_id": row["complaint_id"],
                        "complaint_status": row["status"],
                        "message": "This same complaint is already recorded.",
                        "note": COMPLAINT_NOTE}

        complaint_id = _new_reference_id(conn, "CMP")
        created_at = datetime.now(PKT).isoformat(timespec="seconds")
        conn.execute("""
            INSERT INTO complaints (
                complaint_id, order_id, description, status, created_at
            ) VALUES (?, ?, ?, 'pending_review', ?)
        """, (complaint_id, order_id, description, created_at))

    return {
        "status": "submitted",
        "complaint_id": complaint_id,
        "order_id": order_id,
        "complaint_status": "pending_review",
        "description": description,
        "created_at": created_at,
        "manager_review_target_working_days": COMPLAINT_REVIEW_WORKING_DAYS,
        "note": COMPLAINT_NOTE,
    }


def get_complaint_status(complaint_id: str) -> dict:
    """Track a local complaint by ID, including the recorded complaint description."""
    complaint_id = complaint_id.strip().upper()
    with get_connection() as conn:
        row = conn.execute("""
            SELECT complaint_id, order_id, description, status AS complaint_status, created_at
            FROM complaints WHERE complaint_id = ?
        """, (complaint_id,)).fetchone()
    if row is None:
        return {"status": "not_found", "message": "Complaint ID not found."}

    return {
        "status": "success",
        **dict(row),
        "manager_review_target_working_days": COMPLAINT_REVIEW_WORKING_DAYS,
        "note": COMPLAINT_NOTE,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Test the local order, reservation and complaint tools.")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--status", metavar="ORDER_ID", help="Look up a demo order.")
    group.add_argument("--cancel", metavar="ORDER_ID", help="Cancel an eligible demo order.")
    group.add_argument("--demo-order", action="store_true",
                        help="Test inserting a simulated order using dummy details.")
    group.add_argument("--check-table", nargs=3, metavar=("GUESTS", "DATE", "TIME"),
                       help="Check local demo table availability.")
    group.add_argument("--book-table", nargs=3, metavar=("GUESTS", "DATE", "TIME"),
                       help="Book with dummy details after confirmation.")
    group.add_argument("--reservation-status", metavar="RESERVATION_ID",
                       help="Track a local demo reservation.")
    group.add_argument("--cancel-reservation", metavar="RESERVATION_ID",
                       help="Cancel an eligible local demo reservation.")
    group.add_argument("--check-complaint", metavar="ORDER_ID",
                       help="Check demo complaint eligibility.")
    group.add_argument("--submit-complaint", nargs=2, metavar=("ORDER_ID", "DESCRIPTION"),
                       help="Submit a local complaint after terminal confirmation.")
    group.add_argument("--complaint-status", metavar="COMPLAINT_ID",
                       help="Track a demo complaint.")
    args = parser.parse_args()

    if args.check_complaint:
        print(json.dumps(check_complaint_eligibility(args.check_complaint),
                         indent=2, ensure_ascii=False))
        raise SystemExit(0)

    if args.submit_complaint:
        order_id, description = args.submit_complaint
        try:
            complaint = ComplaintRequest(order_id=order_id, description=description)
        except ValidationError:
            parser.error("Provide a non-empty order ID and complaint description.")
        eligibility = check_complaint_eligibility(complaint.order_id)
        print(json.dumps(eligibility, indent=2, ensure_ascii=False))
        if eligibility["status"] == "eligible":
            print("Order ID:", complaint.order_id)
            print("Complaint:", complaint.description)
            print("This submits only a local demo complaint for manager review.")
            if input("Type YES to submit this demo complaint: ").strip().upper() == "YES":
                result = submit_complaint(complaint, confirmed=True)
                print(json.dumps(result, indent=2, ensure_ascii=False))
            else:
                print("No complaint saved.")
        raise SystemExit(0)

    if args.complaint_status:
        print(json.dumps(get_complaint_status(args.complaint_status),
                         indent=2, ensure_ascii=False))
        raise SystemExit(0)

    if args.check_table or args.book_table:
        values = args.check_table or args.book_table
        try:
            guests = int(values[0])
            booking_date = date.fromisoformat(values[1])
            booking_time = time.fromisoformat(values[2])
        except ValueError:
            parser.error("Use GUESTS YYYY-MM-DD HH:MM, for example 4 2027-01-02 19:00.")

        result = check_table_availability(guests, booking_date, booking_time)
        print(json.dumps(result, indent=2, ensure_ascii=False))
        if args.book_table and result["status"] == "success":
            request = ReservationRequest(
                customer_name="Demo Customer", phone="00000000000",
                guests=guests, booking_date=booking_date, booking_time=booking_time,
            )
            print("Dummy customer: Demo Customer. No real restaurant booking.")
            if input("Type YES to book this demo table: ").strip().upper() == "YES":
                booked = book_table(request, result["recommended_table"]["table_id"],
                                    confirmed=True)
                print(json.dumps(booked, indent=2, ensure_ascii=False))
            else:
                print("No reservation saved.")
        raise SystemExit(0)

    if args.reservation_status:
        print(json.dumps(get_reservation_status(args.reservation_status),
                         indent=2, ensure_ascii=False))
        raise SystemExit(0)

    if args.cancel_reservation:
        result = get_reservation_status(args.cancel_reservation)
        print(json.dumps(result, indent=2, ensure_ascii=False))
        if result["status"] == "success" and result["reservation_status"] == "confirmed":
            if input("Type YES to cancel this demo reservation: ").strip().upper() == "YES":
                result = cancel_reservation(args.cancel_reservation, confirmed=True)
                print(json.dumps(result, indent=2, ensure_ascii=False))
            else:
                print("No reservation cancelled.")
        raise SystemExit(0)

    if args.status:
        print(json.dumps(get_order_status(args.status), indent=2, ensure_ascii=False))
        raise SystemExit(0)

    if args.cancel:
        result = get_order_status(args.cancel)
        print(json.dumps(result, indent=2, ensure_ascii=False))
        if result["status"] == "success" and result["order_status"] == "confirmed":
            answer = input("Type YES to cancel this demo order: ").strip().upper()
            if answer == "YES":
                print(json.dumps(cancel_order(args.cancel, confirmed=True),
                                 indent=2, ensure_ascii=False))
            else:
                print("No order cancelled.")
        else:
            print("No eligible confirmed order found.")
        raise SystemExit(0)

    items = [OrderItem(item_id="BBQ-090", quantity=2)]
    quote = calculate_order_total(items, "Clifton")
    print(json.dumps(quote, indent=2, ensure_ascii=False))

    if args.demo_order and quote["status"] == "success":
        order = OrderRequest(
            customer_name="Demo Customer",
            phone="00000000000",
            area="Clifton",
            address="Demo test address, Clifton",
            items=items,
        )
        print("\nDummy delivery address:", order.address)
        print("This saves a simulated order to your local database only.")
