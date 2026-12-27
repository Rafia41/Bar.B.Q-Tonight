"""DineTonight AI evaluation: python evaluate.py [--live].

Default: offline; no API keys or real API requests needed.
--live: optional real Groq and Pinecone calls; temporary SQLite only.
Run from the project folder containing agent.py, tools.py and data/.
"""
import argparse
import importlib
import json
import os
import re
import time as clock_time
import shutil
import sys
import tempfile
import types
import unittest
from datetime import datetime, time, timedelta
from pathlib import Path
from unittest.mock import Mock, patch

import database
import rag
import tools
from models import ComplaintRequest, OrderItem, OrderRequest, ReservationRequest

ROOT = Path(__file__).resolve().parent
EXPECTED_TOOLS = [
    "search_knowledge_base", "search_menu", "calculate_order_total",
    "place_order", "get_order_status", "cancel_order",
    "check_table_availability", "book_table", "get_reservation_status",
    "cancel_reservation", "check_complaint_eligibility",
    "submit_complaint", "get_complaint_status",
]


def normalize_reference_text(text: str) -> str:
    """Normalize typographic hyphens without changing the reference digits."""
    return text.translate(str.maketrans({
        "\u2010": "-",  # hyphen
        "\u2011": "-",  # non-breaking hyphen
        "\u2012": "-",  # figure dash
        "\u2013": "-",  # en dash
        "\u2014": "-",  # em dash
        "\u2212": "-",  # minus sign
        "\uff0d": "-",  # fullwidth hyphen-minus
    }))


class MockAgent:
    """Offline wiring check; not a real Pydantic AI model or tool schema test."""
    def __init__(self, model, **kwargs):
        self.tools = kwargs["tools"]


class IsolatedDatabase(unittest.TestCase):
    """Every test seeds its own disposable SQLite database."""
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="dinetonight-eval-")
        self.addCleanup(temp.cleanup)
        data = Path(temp.name) / "data"
        data.mkdir()
        for filename in ("menu.json", "demo_policies.json"):
            shutil.copy2(ROOT / "data" / filename, data / filename)
        data_patch = patch.object(database, "DATA_DIR", data)
        db_patch = patch.object(database, "DB_PATH", data / "restaurant.db")
        data_patch.start()
        self.addCleanup(data_patch.stop)
        db_patch.start()
        self.addCleanup(db_patch.stop)
        database.initialize_database()
        self.day = datetime.now(tools.PKT).date() + timedelta(days=1)
        self.clock = time(19)
        self.items = [OrderItem(item_id="BBQ-090", quantity=2)]
        self.order = OrderRequest(
            customer_name="Evaluation Customer", phone="00000000000",
            area="Clifton", address="Dummy address, Clifton", items=self.items,
        )
        self.reservation = ReservationRequest(
            customer_name="Evaluation Customer", phone="00000000000",
            guests=4, booking_date=self.day, booking_time=self.clock,
        )

    def new_order(self):
        quote = tools.calculate_order_total(self.items, "Clifton")
        result = tools.place_order(self.order, quote["total_pkr"], confirmed=True)
        self.assertEqual(result["status"], "confirmed")
        return result["order_id"]

    def new_reservation(self):
        a = tools.check_table_availability(4, self.day, self.clock)
        b = tools.book_table(self.reservation, a["recommended_table"]["table_id"], True)
        self.assertEqual(b["status"], "confirmed")
        return b["reservation_id"]

    def new_complaint(self, order_id=None):
        request = ComplaintRequest(order_id=order_id or self.new_order(),
                                   description="Food arrived cold")
        result = tools.submit_complaint(request, confirmed=True)
        self.assertEqual(result["status"], "submitted")
        return result["complaint_id"]

    def count(self, table):
        # Only internal, fixed test table names.
        self.assertIn(table, ("orders", "reservations", "complaints"))
        with database.get_connection() as conn:
            return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


class OfflineTests(IsolatedDatabase):
    @classmethod
    def setUpClass(cls):
        # Install a mock Agent only during import; no requests to Groq/Pinecone.
        # Run this suite in a fresh process: python evaluate.py
        fake = types.SimpleNamespace(Agent=MockAgent)
        with patch.dict(sys.modules, {"pydantic_ai": fake}), \
             patch.dict(os.environ, {"GROQ_API_KEY": "offline-evaluation-only"}):
            cls.agent_module = importlib.import_module("agent")

    def test_00_all_13_tools_registered(self):
        self.assertEqual([fn.__name__ for fn in self.agent_module.agent.tools],
                         EXPECTED_TOOLS)

    def test_01_search_knowledge_base(self):
        official = types.SimpleNamespace(
            _id="test-official", _score=.9, scope="official",
            data_kind="official_public_fact", title="Clifton branch",
            chunk_text="Clifton, Karachi.",
            source="https://www.barbq-tonight.com/branches")
        demo = types.SimpleNamespace(
            _id="test-demo", _score=.95, scope="demo",
            data_kind="simulated_assignment_rule", title="Demo",
            chunk_text="Simulation only", source="Demo")
        index = Mock()
        index.documents.search.return_value = types.SimpleNamespace(matches=[official, demo])
        with patch.object(rag, "get_index", return_value=index):
            response = self.agent_module.search_knowledge_base("Clifton location")
        self.assertEqual(response["status"], "ok")
        self.assertEqual([r["id"] for r in response["results"]], ["test-official"])
        self.assertEqual(index.documents.search.call_args.kwargs["filter"],
                         {"scope": {"$eq": "official"}})

    def test_02_search_menu(self):
        r = self.agent_module.search_menu("Chicken Tikka")
        self.assertEqual(r["status"], "success")
        self.assertTrue(any(x["item_id"] == "BBQ-090" and x["price_pkr"] == 600
                            for x in r["items"]))
        self.assertEqual(self.agent_module.search_menu("not-a-real-dish-000")["status"],
                         "not_found")
        budget = self.agent_module.search_menu(max_price_pkr=2000)
        self.assertTrue(budget["items"])
        self.assertTrue(all(x["price_pkr"] <= 2000 for x in budget["items"]))

    def test_03_calculate_order_total(self):
        r = self.agent_module.calculate_order_total(self.items, "Clifton")
        self.assertEqual((r["subtotal_pkr"], r["delivery_fee_pkr"], r["total_pkr"]),
                         (1200, 100, 1300))
        self.assertEqual(self.count("orders"), 0)
        self.assertEqual(tools.calculate_order_total(self.items, "unknown")["status"],
                         "unsupported_area")
        self.assertEqual(tools.calculate_order_total(
            [OrderItem(item_id="BBQ-090", quantity=1)], "Clifton")["status"],
            "minimum_not_met")
        self.assertEqual(tools.calculate_order_total(
            [{"item_id": "BBQ-090", "quantity": 21}], "Clifton")["status"],
            "invalid_order")

    def test_04_place_order(self):
        with patch("builtins.input", return_value="No"):
            self.assertEqual(self.agent_module.place_order(self.order)["status"],
                             "confirmation_declined")
        self.assertEqual(self.count("orders"), 0)
        with patch("builtins.input", return_value="Yes"):
            r = self.agent_module.place_order(self.order)
        self.assertEqual(r["status"], "confirmed")
        self.assertTrue(r["order_id"].startswith("ORD-"))
        self.assertEqual(self.count("orders"), 1)

    def test_05_get_order_status(self):
        oid = self.new_order()
        r = self.agent_module.get_order_status(oid)
        self.assertEqual(r["order_status"], "confirmed")
        self.assertEqual(r["total_pkr"], 1300)
        self.assertEqual(self.agent_module.get_order_status("ORD-FAKE")["status"],
                         "not_found")

    def test_06_cancel_order(self):
        oid = self.new_order()
        with patch("builtins.input", return_value="No"):
            self.assertEqual(self.agent_module.cancel_order(oid)["status"],
                             "confirmation_declined")
        self.assertEqual(tools.get_order_status(oid)["order_status"], "confirmed")
        with patch("builtins.input", return_value="Yes"):
            self.assertEqual(self.agent_module.cancel_order(oid)["status"], "cancelled")
        self.assertEqual(tools.get_order_status(oid)["order_status"], "cancelled")
        expired = self.new_order()
        with database.get_connection() as c:
            c.execute("UPDATE orders SET confirmed_at=? WHERE order_id=?",
                      ((datetime.now(tools.PKT)-timedelta(minutes=6)).isoformat(), expired))
        self.assertEqual(tools.cancel_order(expired, True)["status"],
                         "cancellation_window_expired")

    def test_07_check_table_availability(self):
        r = self.agent_module.check_table_availability(4, self.day, self.clock)
        self.assertEqual(r["recommended_table"]["table_id"], 4)
        self.assertEqual(r["duration_minutes"], 90)
        self.assertEqual(tools.check_table_availability(11, self.day, self.clock)["status"],
                         "invalid_party_size")
        self.new_reservation()
        self.assertEqual(tools.check_table_availability(4, self.day, time(20))
                         ["recommended_table"]["table_id"], 5)

    def test_08_book_table(self):
        with patch("builtins.input", return_value="No"):
            self.assertEqual(self.agent_module.book_table(self.reservation)["status"],
                             "confirmation_declined")
        self.assertEqual(self.count("reservations"), 0)
        with patch("builtins.input", return_value="Yes"):
            r = self.agent_module.book_table(self.reservation)
        self.assertEqual(r["status"], "confirmed")
        self.assertTrue(r["reservation_id"].startswith("RES-"))
        self.assertEqual(tools.book_table(self.reservation, 4, True)["status"],
                         "availability_changed")

    def test_09_get_reservation_status(self):
        rid = self.new_reservation()
        r = self.agent_module.get_reservation_status(rid)
        self.assertEqual(r["reservation_status"], "confirmed")
        self.assertEqual(r["guests"], 4)
        self.assertEqual(self.agent_module.get_reservation_status("RES-FAKE")["status"],
                         "not_found")

    def test_10_cancel_reservation(self):
        rid = self.new_reservation()
        with patch("builtins.input", return_value="No"):
            self.assertEqual(self.agent_module.cancel_reservation(rid)["status"],
                             "confirmation_declined")
        with patch("builtins.input", return_value="Yes"):
            self.assertEqual(self.agent_module.cancel_reservation(rid)["status"], "cancelled")
        self.assertEqual(tools.get_reservation_status(rid)["reservation_status"], "cancelled")
        self.assertEqual(tools.check_table_availability(4, self.day, self.clock)
                         ["recommended_table"]["table_id"], 4)

    def test_11_check_complaint_eligibility(self):
        oid = self.new_order()
        self.assertEqual(self.agent_module.check_complaint_eligibility(oid)["status"], "eligible")
        self.assertEqual(tools.check_complaint_eligibility("ORD-FAKE")["status"], "not_found")
        with database.get_connection() as c:
            c.execute("UPDATE orders SET confirmed_at=? WHERE order_id=?",
                      ((datetime.now(tools.PKT)-timedelta(hours=25)).isoformat(), oid))
        self.assertEqual(tools.check_complaint_eligibility(oid)["status"],
                         "reporting_window_expired")

    def test_12_submit_complaint(self):
        request = ComplaintRequest(order_id=self.new_order(), description="Food arrived cold")
        with patch("builtins.input", return_value="No"):
            self.assertEqual(self.agent_module.submit_complaint(request)["status"],
                             "confirmation_declined")
        self.assertEqual(self.count("complaints"), 0)
        with patch("builtins.input", return_value="Yes"):
            r = self.agent_module.submit_complaint(request)
            duplicate = self.agent_module.submit_complaint(request)
        self.assertEqual(r["status"], "submitted")
        self.assertTrue(r["complaint_id"].startswith("CMP-"))
        self.assertEqual(duplicate["status"], "duplicate_complaint")
        self.assertEqual(duplicate["complaint_id"], r["complaint_id"])
        self.assertEqual(self.count("complaints"), 1)

    def test_13_get_complaint_status(self):
        cid = self.new_complaint()
        r = self.agent_module.get_complaint_status(cid)
        self.assertEqual(r["description"], "Food arrived cold")
        self.assertEqual(r["complaint_status"], "pending_review")
        self.assertEqual(self.agent_module.get_complaint_status("CMP-FAKE")["status"],
                         "not_found")

    def test_14_rag_error_no_fake_results(self):
        with patch.object(rag, "get_index", side_effect=RuntimeError("test error")):
            result = self.agent_module.search_knowledge_base("location")
        self.assertEqual(result["status"], "retrieval_error")
        self.assertEqual(result["results"], [])


class LiveTests(IsolatedDatabase):
    """Optional real model routing and answer checks; all records are disposable."""
    @classmethod
    def setUpClass(cls):
        from dotenv import load_dotenv
        load_dotenv(ROOT / ".env")
        if not os.getenv("GROQ_API_KEY") or not os.getenv("PINECONE_API_KEY"):
            raise RuntimeError("Live tests require GROQ_API_KEY and PINECONE_API_KEY in .env.")
        cls.agent_module = importlib.import_module("agent")

    pause_seconds = 10.0
    last_request_at = None

    def _database_state(self):
        # Detect any write before retrying an interrupted model run.
        with database.get_connection() as conn:
            return tuple(
                tuple(tuple(row) for row in conn.execute(
                    f"SELECT {id_col}, status FROM {table} ORDER BY {id_col}"
                ).fetchall())
                for table, id_col in (
                    ("orders", "order_id"),
                    ("reservations", "reservation_id"),
                    ("complaints", "complaint_id"),
                )
            )

    def _run_with_retry(self, prompt, answer, history=None):
        for attempt in range(4):
            previous = type(self).last_request_at
            if previous is not None:
                wait = self.pause_seconds - (clock_time.monotonic() - previous)
                if wait > 0:
                    clock_time.sleep(wait)

            before = self._database_state()
            now = datetime.now(tools.PKT).isoformat(timespec="minutes")
            turn = f"Application context: current Pakistan time is {now}.\nCustomer message: {prompt}"
            type(self).last_request_at = clock_time.monotonic()
            try:
                with patch("builtins.input", return_value=answer):
                    return self.agent_module.agent.run_sync(
                        turn, message_history=history or []
                    )
            except Exception as exc:
                limited = (getattr(exc, "status_code", None) == 429
                           or type(exc).__name__ == "ModelRateLimitError")
                if not limited:
                    raise
                if self._database_state() != before:
                    self.fail("Groq returned 429 after a database write. "
                              "No automatic replay; rerun this isolated test.")
                if attempt == 3:
                    self.fail("Groq rate limit persists after 3 retries. "
                              "Wait for quota recovery and rerun this test.")
                wait = (10, 20, 40)[attempt]
                print(f"  Groq rate limit: waiting {wait}s before retry {attempt + 1}/3.",
                      flush=True)
                clock_time.sleep(wait)

    @staticmethod
    def _parts(result):
        return [part for message in result.all_messages()
                for part in getattr(message, "parts", [])]

    def _calls(self, result):
        return [getattr(p, "tool_name", None) for p in self._parts(result)
                if getattr(p, "part_kind", None) == "tool-call"]

    def ask(self, prompt, expected_tool, answer=None, follow_up=None):
        # Synthetic confirmation is allowed only for the intended write test.
        if answer is None:
            answer = "YES" if expected_tool in {
                "place_order", "cancel_order", "book_table",
                "cancel_reservation", "submit_complaint"
            } else "NO"

        before = self._database_state()
        result = self._run_with_retry(prompt, answer)
        calls = self._calls(result)

        # A conversational agent may verify eligibility then ask whether to
        # proceed. Preserve conversation history for one explicit follow-up.
        # Never repeat a request if the tool already ran or records changed.
        if (follow_up and expected_tool not in calls
                and self._database_state() == before):
            print("  Agent requested another turn; sending explicit confirmation.",
                  flush=True)
            result = self._run_with_retry(
                follow_up, answer, history=result.all_messages()
            )
            calls = self._calls(result)

        print("  Tools called:", calls)
        self.assertIn(expected_tool, calls, f"Unexpected routing for {expected_tool}")
        self.assertTrue(str(result.output).strip(), "Empty agent response")
        returns = [getattr(p, "content", None) for p in self._parts(result)
                   if getattr(p, "part_kind", None) == "tool-return"
                   and getattr(p, "tool_name", None) == expected_tool]
        self.assertTrue(returns, f"No tool result for {expected_tool}")
        response = returns[-1]
        if isinstance(response, str):
            response = json.loads(response)
        self.assertIsInstance(response, dict)
        return str(result.output), response

    def test_01_search_knowledge_base(self):
        answer, r = self.ask("Where is the Clifton branch? Include the official source.",
                             "search_knowledge_base")
        self.assertEqual(r["status"], "ok")
        self.assertIn("Clifton", answer)
        self.assertIn("barbq-tonight.com", answer)

    def test_02_search_menu(self):
        answer, r = self.ask("What is the published price of Chicken Tikka?",
                             "search_menu")
        self.assertEqual(r["status"], "success")
        self.assertIn("600", answer)

    def test_03_calculate_order_total(self):
        answer, r = self.ask("Quote only, not order: two Chicken Tikka delivered to Clifton.",
                             "calculate_order_total")
        self.assertEqual(r["total_pkr"], 1300)
        # Accept comma, ordinary space, and Unicode thin/nonbreaking spaces.
        normalized = re.sub(r"(?<=\d)[,\s]+(?=\d)", "", answer)
        self.assertRegex(normalized, r"(?<!\d)1300(?!\d)")
        self.assertEqual(self.count("orders"), 0)

    def test_04_place_order(self):
        answer, r = self.ask(
            "Place a simulated order for two Chicken Tikka, Clifton. Name Evaluation Customer, "
            "phone 00000000000, address Dummy address, Clifton. Proceed to terminal confirmation.",
            "place_order")
        self.assertEqual(r["status"], "confirmed")
        self.assertEqual(self.count("orders"), 1)
        self.assertIn(r["order_id"], normalize_reference_text(answer))

    def test_05_get_order_status(self):
        oid = self.new_order()
        answer, r = self.ask(f"Track order {oid}.", "get_order_status")
        self.assertEqual(r["order_status"], "confirmed")

    def test_06_cancel_order(self):
        oid = self.new_order()
        answer, r = self.ask(f"Cancel simulated order {oid}.", "cancel_order")
        self.assertEqual(r["status"], "cancelled")
        self.assertEqual(tools.get_order_status(oid)["order_status"], "cancelled")

    def test_07_check_table_availability(self):
        answer, r = self.ask(f"Check availability only for four people on {self.day} at 19:00.",
                             "check_table_availability")
        self.assertEqual(r["status"], "success")
        self.assertEqual(self.count("reservations"), 0)

    def test_08_book_table(self):
        answer, r = self.ask(
            f"Book a simulated table for 4 guests on {self.day} at 19:00. "
            "Name Evaluation Customer, phone 00000000000. Proceed to terminal confirmation.",
            "book_table")
        self.assertEqual(r["status"], "confirmed")
        self.assertEqual(self.count("reservations"), 1)
        self.assertIn(r["reservation_id"], normalize_reference_text(answer))

    def test_09_get_reservation_status(self):
        rid = self.new_reservation()
        answer, r = self.ask(f"Track reservation {rid}.", "get_reservation_status")
        self.assertEqual(r["reservation_status"], "confirmed")

    def test_10_cancel_reservation(self):
        rid = self.new_reservation()
        answer, r = self.ask(f"Cancel simulated reservation {rid}.", "cancel_reservation")
        self.assertEqual(r["status"], "cancelled")
        self.assertEqual(tools.get_reservation_status(rid)["reservation_status"], "cancelled")

    def test_11_check_complaint_eligibility(self):
        oid = self.new_order()
        answer, r = self.ask(f"Check whether I can submit a complaint for {oid}. Do not submit.",
                             "check_complaint_eligibility")
        self.assertEqual(r["status"], "eligible")
        self.assertEqual(self.count("complaints"), 0)

    def test_12_submit_complaint(self):
        oid = self.new_order()
        answer, r = self.ask(
            f"Register a simulated complaint for order {oid}: Food arrived cold. "
            "I want to proceed with submitting it; show the terminal confirmation.",
            "submit_complaint",
            follow_up="Yes, please submit that exact complaint now.",
        )
        self.assertEqual(r["status"], "submitted")
        self.assertEqual(self.count("complaints"), 1)
        self.assertIn(r["complaint_id"], normalize_reference_text(answer))

    def test_13_get_complaint_status(self):
        cid = self.new_complaint()
        answer, r = self.ask(f"Track complaint {cid} and quote its stored description exactly.",
                             "get_complaint_status")
        self.assertEqual(r["description"], "Food arrived cold")
        self.assertIn("food arrived cold", answer.casefold())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true",
                        help="Run optional 13 live model tests. Uses Groq/Pinecone API quota.")
    parser.add_argument("--test", action="append", default=[],
                        help="Run matching test names only; repeat for multiple tests.")
    parser.add_argument("--pause", type=float, default=10,
                        help="Minimum seconds between live runs (default 10).")
    args = parser.parse_args()
    if args.pause < 0:
        parser.error("--pause must be non-negative.")
    LiveTests.pause_seconds = args.pause
    test_class = LiveTests if args.live else OfflineTests
    names = unittest.defaultTestLoader.getTestCaseNames(test_class)
    if args.test:
        names = [name for name in names
                 if any(pattern in name for pattern in args.test)]
        if not names:
            parser.error("No test matches --test. Use a name such as test_03.")
    suite = unittest.TestSuite(test_class(name) for name in names)
    print("DineTonight evaluation:", "LIVE (API calls)" if args.live else "OFFLINE (no API calls)",
          flush=True)
    print("Each test uses a temporary SQLite database.", flush=True)
    result = unittest.TextTestRunner(verbosity=2, buffer=not args.live).run(suite)
    passed = result.testsRun - len(result.failures) - len(result.errors) - len(result.skipped)
    print(f"\nPassed: {max(0, passed)} | Failed: {len(result.failures)} | "
          f"Errors: {len(result.errors)} | Skipped: {len(result.skipped)}")
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())
