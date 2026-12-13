
# test_suite.py
# Comprehensive isolated tests for Bale Store Bot
# Python 3.9 compatible
#
# IMPORTANT:
# All database mutations happen in temporary copies.
# The original store.db is never used for test writes.

import os
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch
import uuid

import db


def make_backup(source_path, backup_path):
    """Create a consistent SQLite backup."""
    source = sqlite3.connect(str(source_path))
    target = sqlite3.connect(str(backup_path))
    try:
        source.backup(target)
    finally:
        target.close()
        source.close()


class StoreBotTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.original_db = Path(db.DB)

        if not cls.original_db.exists():
            raise RuntimeError(
                "Database file not found: {}".format(cls.original_db)
            )

        cls.temp_root = tempfile.TemporaryDirectory(
            prefix="bale_store_tests_"
        )
        cls.root = Path(cls.temp_root.name)
        cls.backup_db = cls.root / "baseline.db"

        make_backup(cls.original_db, cls.backup_db)

    @classmethod
    def tearDownClass(cls):
        cls.temp_root.cleanup()

    def setUp(self):
        self.test_db = self.root / (
            "test_{}.db".format(uuid.uuid4().hex)
        )

        shutil.copy2(self.backup_db, self.test_db)

        test_db_path = self.test_db

        @contextmanager
        def isolated_connect():
            con = sqlite3.connect(
                str(test_db_path),
                timeout=20
            )
            con.row_factory = sqlite3.Row
            con.execute("PRAGMA foreign_keys = ON")
            con.execute("PRAGMA busy_timeout = 20000")

            try:
                yield con
                con.commit()
            except Exception:
                con.rollback()
                raise
            finally:
                con.close()

        self.connect_patch = patch.object(
            db,
            "connect",
            isolated_connect
        )
        self.connect_patch.start()

        # Run migrations only against the temporary copy.
        db.init_db()

        self.user_id = 987654321
        self.other_user_id = 987654322

    def tearDown(self):
        self.connect_patch.stop()

        for suffix in ("", "-wal", "-shm"):
            candidate = Path(str(self.test_db) + suffix)
            if candidate.exists():
                try:
                    candidate.unlink()
                except OSError:
                    pass

    def create_product(self, price=100000, stock=10):
        title = "TEST_PRODUCT_" + uuid.uuid4().hex[:10]
        variant_title = "TEST_VARIANT"

        product_id = db.add_product(
            title,
            variant_title,
            price,
            stock,
            "Temporary automated test product"
        )

        variants = db.get_variants(product_id)

        self.assertTrue(variants)
        variant_id = variants[0]["id"]

        return product_id, variant_id

    def query_one(self, sql, params=()):
        with db.connect() as con:
            return con.execute(sql, params).fetchone()

    # -------------------------------------------------
    # Database integrity
    # -------------------------------------------------

    def test_database_integrity(self):
        result = self.query_one("PRAGMA quick_check")
        self.assertEqual(result[0], "ok")

    def test_foreign_keys_enabled(self):
        with db.connect() as con:
            result = con.execute(
                "PRAGMA foreign_keys"
            ).fetchone()[0]

        self.assertEqual(result, 1)

    # -------------------------------------------------
    # Product tests
    # -------------------------------------------------

    def test_add_product(self):
        product_id, variant_id = self.create_product()

        product = db.get_product(product_id)
        variant = db.get_variant(variant_id)

        self.assertIsNotNone(product)
        self.assertIsNotNone(variant)

    def test_add_product_rejects_empty_title(self):
        with self.assertRaises(ValueError):
            db.add_product("", "Black", 1000, 5)

    def test_add_product_rejects_negative_price(self):
        with self.assertRaises(ValueError):
            db.add_product(
                "Invalid product",
                "Black",
                -1,
                5
            )

    def test_add_product_rejects_negative_stock(self):
        with self.assertRaises(ValueError):
            db.add_product(
                "Invalid product",
                "Black",
                1000,
                -1
            )

    # -------------------------------------------------
    # Cart tests
    # -------------------------------------------------

    def test_add_cart(self):
        product_id, variant_id = self.create_product(
            price=250000,
            stock=10
        )

        result = db.add_cart(
            self.user_id,
            variant_id,
            2
        )

        self.assertTrue(result)

        items = db.cart(self.user_id)

        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["quantity"], 2)
        self.assertEqual(items[0]["line_total"], 500000)

    def test_cart_accumulates_quantity(self):
        _, variant_id = self.create_product(stock=10)

        db.add_cart(self.user_id, variant_id, 2)
        db.add_cart(self.user_id, variant_id, 3)

        items = db.cart(self.user_id)

        self.assertEqual(items[0]["quantity"], 5)

    def test_cart_rejects_zero_quantity(self):
        _, variant_id = self.create_product()

        with self.assertRaises(ValueError):
            db.add_cart(self.user_id, variant_id, 0)

    def test_cart_rejects_negative_quantity(self):
        _, variant_id = self.create_product()

        with self.assertRaises(ValueError):
            db.add_cart(self.user_id, variant_id, -2)

    def test_cart_rejects_quantity_above_stock(self):
        _, variant_id = self.create_product(stock=3)

        with self.assertRaises(ValueError):
            db.add_cart(self.user_id, variant_id, 4)

    def test_clear_cart(self):
        _, variant_id = self.create_product()

        db.add_cart(self.user_id, variant_id, 2)
        db.clear_cart(self.user_id)

        self.assertEqual(db.cart(self.user_id), [])

    # -------------------------------------------------
    # Order tests
    # -------------------------------------------------

    def test_create_order_calculates_totals(self):
        _, variant_id = self.create_product(
            price=250000,
            stock=10
        )

        db.add_cart(self.user_id, variant_id, 2)

        order_info = {
            "recipient_name": "Test Customer",
            "phone": "09120000000",
            "postal_code": "1234567890",
            "address": "Temporary test address",
            "shipping_method": "post",
            "shipping_cost": 50000
        }

        order_id = db.create_order(
            self.user_id,
            order_info
        )

        order = db.get_order(order_id)

        self.assertIsNotNone(order)
        self.assertEqual(order["total"], 500000)
        self.assertEqual(order["shipping_cost"], 50000)
        self.assertEqual(order["final_total"], 550000)

        variant = db.get_variant(variant_id)
        self.assertEqual(variant["stock"], 8)

        self.assertEqual(db.cart(self.user_id), [])

        items = db.get_order_items(order_id)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["quantity"], 2)

    def test_create_order_rejects_empty_cart(self):
        with self.assertRaises(ValueError):
            db.create_order(
                self.user_id,
                {
                    "recipient_name": "Test",
                    "phone": "09120000000",
                    "postal_code": "1234567890",
                    "address": "Test address",
                    "shipping_method": "post"
                }
            )

    def test_create_order_rejects_negative_shipping_cost(self):
        _, variant_id = self.create_product()
        db.add_cart(self.user_id, variant_id, 1)

        with self.assertRaises(ValueError):
            db.create_order(
                self.user_id,
                {
                    "recipient_name": "Test",
                    "phone": "09120000000",
                    "postal_code": "1234567890",
                    "address": "Test address",
                    "shipping_method": "post",
                    "shipping_cost": -100
                }
            )

    def test_order_failure_does_not_reduce_stock(self):
        _, variant_id = self.create_product(stock=3)

        # Insert an invalid cart quantity directly into the
        # temporary database to test create_order validation.
        with db.connect() as con:
            con.execute(
                """
                INSERT INTO carts (user_id, variant_id, quantity)
                VALUES (?, ?, ?)
                """,
                (self.user_id, variant_id, 5)
            )

        before = db.get_variant(variant_id)["stock"]

        with self.assertRaises(ValueError):
            db.create_order(
                self.user_id,
                {
                    "recipient_name": "Test",
                    "phone": "09120000000",
                    "postal_code": "1234567890",
                    "address": "Test address",
                    "shipping_method": "post"
                }
            )

        after = db.get_variant(variant_id)["stock"]

        self.assertEqual(before, after)

        # Failed order should not be created.
        with db.connect() as con:
            count = con.execute(
                "SELECT COUNT(*) FROM orders WHERE user_id=?",
                (self.user_id,)
            ).fetchone()[0]

        self.assertEqual(count, 0)

    # -------------------------------------------------
    # Payment receipt tests
    # -------------------------------------------------

    def create_order_for_receipt(self):
        _, variant_id = self.create_product(stock=10)

        db.add_cart(self.user_id, variant_id, 2)

        order_id = db.create_order(
            self.user_id,
            {
                "recipient_name": "Test Customer",
                "phone": "09120000000",
                "postal_code": "1234567890",
                "address": "Temporary test address",
                "shipping_method": "post",
                "shipping_cost": 0
            }
        )

        return order_id, variant_id

    def test_receipt_rejects_empty_file_id(self):
        order_id, _ = self.create_order_for_receipt()

        result = db.submit_receipt(
            order_id,
            self.user_id,
            ""
        )

        self.assertFalse(result)

    def test_receipt_rejects_wrong_user(self):
        order_id, _ = self.create_order_for_receipt()

        result = db.submit_receipt(
            order_id,
            self.other_user_id,
            "temporary-file-id"
        )

        self.assertFalse(result)

    def test_receipt_submission(self):
        order_id, _ = self.create_order_for_receipt()

        result = db.submit_receipt(
            order_id,
            self.user_id,
            "temporary-file-id"
        )

        self.assertTrue(result)

        order = db.get_order(order_id)
        self.assertEqual(order["payment_status"], "review")

    def test_same_receipt_does_not_create_duplicate_row(self):
        order_id, _ = self.create_order_for_receipt()

        db.submit_receipt(
            order_id,
            self.user_id,
            "same-file-id"
        )

        db.submit_receipt(
            order_id,
            self.user_id,
            "same-file-id"
        )

        with db.connect() as con:
            count = con.execute(
                """
                SELECT COUNT(*)
                FROM payment_receipts
                WHERE order_id=? AND file_id=?
                """,
                (order_id, "same-file-id")
            ).fetchone()[0]

        self.assertEqual(count, 1)

    def test_approve_order(self):
        order_id, _ = self.create_order_for_receipt()

        db.submit_receipt(
            order_id,
            self.user_id,
            "approval-file-id"
        )

        result = db.approve_order(order_id)

        self.assertTrue(result)

        order = db.get_order(order_id)

        self.assertEqual(order["payment_status"], "approved")
        self.assertEqual(order["status"], "processing")

        second_result = db.approve_order(order_id)
        self.assertFalse(second_result)

    def test_reject_order_restores_stock_once(self):
        order_id, variant_id = self.create_order_for_receipt()

        stock_after_order = db.get_variant(variant_id)["stock"]
        self.assertEqual(stock_after_order, 8)

        db.submit_receipt(
            order_id,
            self.user_id,
            "rejection-file-id"
        )

        result = db.reject_order(order_id)
        self.assertTrue(result)

        stock_after_rejection = db.get_variant(
            variant_id
        )["stock"]

        self.assertEqual(stock_after_rejection, 10)

        second_result = db.reject_order(order_id)
        self.assertFalse(second_result)

        stock_after_second_attempt = db.get_variant(
            variant_id
        )["stock"]

        self.assertEqual(stock_after_second_attempt, 10)

    # -------------------------------------------------
    # Admin security tests
    # -------------------------------------------------

    def test_admin_failed_login_lock_after_three_attempts(self):
        fake_time = 1800000000

        with patch.object(
            db.time,
            "time",
            return_value=fake_time
        ):
            first = db.failed_admin_login(self.user_id)
            second = db.failed_admin_login(self.user_id)
            third = db.failed_admin_login(self.user_id)

        self.assertFalse(first["locked"])
        self.assertFalse(second["locked"])
        self.assertTrue(third["locked"])

        self.assertEqual(
            third["locked_until"],
            fake_time + 1200
        )

    def test_admin_lock_expires(self):
        fake_time = 1800000000

        with patch.object(
            db.time,
            "time",
            return_value=fake_time
        ):
            db.failed_admin_login(self.user_id)
            db.failed_admin_login(self.user_id)
            result = db.failed_admin_login(self.user_id)

        self.assertTrue(result["locked"])

        with patch.object(
            db.time,
            "time",
            return_value=fake_time + 1201
        ):
            result_after_expiry = db.failed_admin_login(
                self.user_id
            )

        self.assertFalse(result_after_expiry["locked"])

    def test_admin_session_expires(self):
        fake_time = 1800000000

        with patch.object(
            db.time,
            "time",
            return_value=fake_time
        ):
            db.admin_login_ok(self.user_id)

            self.assertTrue(
                db.admin_session_valid(self.user_id)
            )

        with patch.object(
            db.time,
            "time",
            return_value=fake_time + 1201
        ):
            self.assertFalse(
                db.admin_session_valid(self.user_id)
            )

    def test_admin_logout_invalidates_session(self):
        fake_time = 1800000000

        with patch.object(
            db.time,
            "time",
            return_value=fake_time
        ):
            db.admin_login_ok(self.user_id)
            self.assertTrue(
                db.admin_session_valid(self.user_id)
            )

            db.admin_logout(self.user_id)

            self.assertFalse(
                db.admin_session_valid(self.user_id)
            )

    # -------------------------------------------------
    # State and settings tests
    # -------------------------------------------------

    def test_user_state_round_trip(self):
        payload = {
            "product_id": 123,
            "step": "quantity"
        }

        db.set_state(
            self.user_id,
            "test_state",
            payload
        )

        state = db.get_state(self.user_id)

        self.assertEqual(state["state"], "test_state")
        self.assertEqual(state["payload"], payload)

    def test_clear_user_state(self):
        db.set_state(
            self.user_id,
            "test_state",
            {"step": 1}
        )

        db.clear_state(self.user_id)

        state = db.get_state(self.user_id)

        self.assertIsNone(state)

    def test_settings_round_trip(self):
        key = "test_setting_" + uuid.uuid4().hex

        db.set_setting(key, "test-value")

        self.assertEqual(
            db.get_setting(key),
            "test-value"
        )

    # -------------------------------------------------
    # Application utility tests
    # -------------------------------------------------

    def test_positive_integer_parser(self):
        import app

        valid_values = [
            ("1", 1),
            ("25", 25),
            ("۱۲", 12),
            ("١٥", 15)
        ]

        invalid_values = [
            "",
            "0",
            "-1",
            "1.5",
            "abc",
            "12x"
        ]

        for value, expected in valid_values:
            with self.subTest(value=value):
                self.assertEqual(
                    app.parse_positive_int(value),
                    expected
                )

        for value in invalid_values:
            with self.subTest(value=value):
                self.assertIsNone(
                    app.parse_positive_int(value)
                )


if __name__ == "__main__":
    unittest.main(verbosity=2)